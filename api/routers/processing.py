"""Admin-triggered dbt transform with coarse layer progress for the dashboard."""

from __future__ import annotations

import logging
import os
import subprocess
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Connection, text

from api.deps import engine, get_conn, require_role
from api.schemas.common import envelope
from api.services.noise_review import build_noise_review, build_report_sensitivity
from common.db import assert_local

logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/processing", tags=["processing"], dependencies=[Depends(require_role("admin"))]
)

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="transform")
_lock = Lock()
_future: Future | None = None
_noise_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="noise-review")
_noise_lock = Lock()
_noise_future: Future | None = None
_noise_state: dict = {
    "run_id": None,
    "status": "idle",
    "started_at": None,
    "finished_at": None,
    "settings": None,
    "summary": None,
    "points": [],
    "symptoms": [],
    "notice": "Điểm bất thường chỉ gợi ý rà soát; không tự sửa hoặc loại báo cáo.",
    "error": None,
}
_state: dict = {
    "run_id": None,
    "status": "idle",
    "current_stage": None,
    "started_at": None,
    "finished_at": None,
    "stages": {
        "raw": {"label": "Dữ liệu thô", "status": "pending"},
        "staging": {"label": "Giai đoạn trung gian (Staging)", "status": "pending"},
        "core": {"label": "Biến đổi (Transform)", "status": "pending"},
        "analytics": {"label": "Tạo các bảng phân tích", "status": "pending"},
        "quality": {"label": "Đánh giá chất lượng", "status": "pending"},
    },
    "logs": [],
}

_DBT_STAGES = ("staging", "core", "analytics")
_PROJECT_DIR = Path(os.environ.get("DBT_PROJECT_DIR", "/app/transform"))


class NoiseReviewRequest(BaseModel):
    sample_size: int = Field(default=5_000, ge=100, le=20_000)
    min_prevalence_pct: float = Field(default=0.5, ge=0, le=100)
    max_symptoms: int = Field(default=100, ge=1, le=300)
    k: int = Field(default=10, ge=1, le=100)


def _run_noise_review(run_id: str, settings: NoiseReviewRequest) -> None:
    global _noise_future
    try:
        with engine.connect() as conn:
            result = build_noise_review(conn, **settings.model_dump())
        with _noise_lock:
            _noise_state.update(result)
            _noise_state["finished_at"] = _now()
            _noise_state["run_id"] = run_id
    except Exception as exc:
        logger.exception("Noise review failed")
        with _noise_lock:
            _noise_state.update(
                {
                    "status": "failed",
                    "finished_at": _now(),
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
    finally:
        with _noise_lock:
            _noise_future = None


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _log(message: str) -> None:
    with _lock:
        _state["logs"].append({"at": _now(), "message": message})
        _state["logs"] = _state["logs"][-500:]


def transform_is_running() -> bool:
    with _lock:
        return _state["status"] == "running"


def _run_transform() -> None:
    global _future
    try:
        with _lock:
            _state["status"] = "running"
            _state["started_at"] = _now()
            _state["finished_at"] = None
            _state["current_stage"] = "staging"
            _state["stages"]["raw"]["status"] = "success"
        _log("Using the existing raw layer as the transform input.")
        _log("Raw layer is ready.")

        for stage in _DBT_STAGES:
            with _lock:
                _state["current_stage"] = stage
                _state["stages"][stage]["status"] = "running"
            _log(f"Starting dbt models in models/{stage}.")
            command = ["dbt", "run", "--select", f"path:models/{stage}"]
            process = subprocess.Popen(
                command,
                cwd=_PROJECT_DIR,
                env=os.environ.copy(),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            assert process.stdout is not None
            for line in process.stdout:
                message = line.rstrip()
                if message:
                    _log(message)
            return_code = process.wait()
            if return_code != 0:
                with _lock:
                    _state["stages"][stage]["status"] = "failed"
                    _state["status"] = "failed"
                    _state["finished_at"] = _now()
                _log(
                    f"dbt failed in {stage} with exit code {return_code}; later stages were stopped."
                )
                return
            with _lock:
                _state["stages"][stage]["status"] = "success"
            _log(f"Completed models/{stage} successfully.")

        with _lock:
            _state["current_stage"] = "quality"
            _state["stages"]["quality"]["status"] = "running"
        _log("Starting data quality assessment.")
        app_dir = Path(__file__).resolve().parents[2]
        process = subprocess.Popen(
            ["python", "-m", "quality.runner", "--with-dbt"],
            cwd=app_dir,
            env=os.environ.copy(),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        assert process.stdout is not None
        for line in process.stdout:
            message = line.rstrip()
            if message:
                _log(message)
        quality_return_code = process.wait()
        if quality_return_code != 0:
            with _lock:
                _state["stages"]["quality"]["status"] = "failed"
                _state["status"] = "failed"
                _state["finished_at"] = _now()
            _log(
                f"Data quality assessment failed with exit code {quality_return_code}; publishing is not allowed."
            )
            return
        with _lock:
            _state["stages"]["quality"]["status"] = "success"
            _state["status"] = "success"
            _state["current_stage"] = None
            _state["finished_at"] = _now()
        _log("Transform completed successfully.")
    except Exception as exc:
        logger.exception("Dashboard transform failed")
        with _lock:
            current = _state.get("current_stage")
            if current in _state["stages"]:
                _state["stages"][current]["status"] = "failed"
            _state["status"] = "failed"
            _state["finished_at"] = _now()
        _log(f"Transform runner error: {type(exc).__name__}: {exc}")
    finally:
        with _lock:
            _future = None


@router.get("/transform")
def transform_status():
    with _lock:
        snapshot = {
            **_state,
            "stages": {key: dict(value) for key, value in _state["stages"].items()},
            "logs": list(_state["logs"]),
        }
    return envelope(
        snapshot, "dashboard transform runner", snapshot["finished_at"] or snapshot["started_at"]
    )


@router.post("/transform", status_code=202)
def start_transform(conn: Connection = Depends(get_conn)):
    global _future
    if os.environ.get("API_DATABASE_URL", "").strip():
        raise HTTPException(
            409, "Dashboard transforms are enabled only for the local PostgreSQL warehouse."
        )
    try:
        assert_local("dashboard transform")
    except SystemExit as exc:
        raise HTTPException(409, str(exc)) from exc

    with _lock:
        if _future is not None and not _future.done():
            raise HTTPException(409, "A transform is already running.")
        active_ingestion = conn.execute(
            text("select count(*) from meta.ingestion_batch where status = 'running'")
        ).scalar_one()
        if active_ingestion:
            raise HTTPException(409, "Wait for the active ingestion batch before transforming.")
        if not any((_PROJECT_DIR / "models" / stage).is_dir() for stage in _DBT_STAGES):
            raise HTTPException(
                503, f"dbt project model folders were not found under {_PROJECT_DIR}."
            )

        _state.update(
            {
                "run_id": str(uuid4()),
                "status": "running",
                "current_stage": "raw",
                "started_at": _now(),
                "finished_at": None,
                "logs": [],
                "stages": {
                    "raw": {"label": "Dữ liệu thô", "status": "running"},
                    "staging": {"label": "Giai đoạn trung gian (Staging)", "status": "pending"},
                    "core": {"label": "Biến đổi (Transform)", "status": "pending"},
                    "analytics": {"label": "Tạo các bảng phân tích", "status": "pending"},
                    "quality": {"label": "Đánh giá chất lượng", "status": "pending"},
                },
            }
        )
        _future = _executor.submit(_run_transform)
        run_id = _state["run_id"]
    return envelope({"accepted": True, "run_id": run_id}, "dashboard transform runner")


@router.get("/noise-review")
def noise_review_status():
    with _noise_lock:
        snapshot = dict(_noise_state)
        snapshot["points"] = list(_noise_state["points"])
        snapshot["symptoms"] = list(_noise_state["symptoms"])
    return envelope(snapshot, "noise review", snapshot["finished_at"] or snapshot["started_at"])


@router.get("/noise-review/report/{report_key}")
def noise_review_report_detail(report_key: int, conn: Connection = Depends(get_conn)):
    row = (
        conn.execute(
            text(
                """
            select r.report_key, r.recvdate,
                   coalesce(array_agg(distinct s.symptom order by s.symptom)
                       filter (where s.symptom is not null), '{}') as symptoms
            from analytics.mart_report r
            left join analytics.mart_report_symptom s on s.report_key = r.report_key
            where r.report_key = :report_key
            group by r.report_key, r.recvdate
            """
            ),
            {"report_key": report_key},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(404, "Không tìm thấy báo cáo trong dữ liệu analytics hiện tại.")
    return envelope(dict(row), "noise review report detail")


@router.get("/noise-review/report/{report_key}/sensitivity")
def noise_review_report_sensitivity(report_key: int, conn: Connection = Depends(get_conn)):
    """Độ nhạy của các chỉ số báo cáo này tham gia: giữ tất cả, bỏ báo cáo này, bỏ mọi báo cáo gắn cờ."""
    with _noise_lock:
        if _noise_state["status"] != "success":
            raise HTTPException(409, "Chưa có kết quả rà soát noise.")
        points = list(_noise_state["points"])
    flagged = [int(p["report_key"]) for p in points if p["is_flagged"]]
    point = next((p for p in points if int(p["report_key"]) == report_key), None)
    try:
        data = build_report_sensitivity(
            conn, report_key, flagged, point["rarest_pattern_in_report"] if point else None
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    return envelope(data, "analytics.mart_report, analytics.mart_report_symptom, noise review")


@router.post("/noise-review", status_code=202)
def start_noise_review(
    request: NoiseReviewRequest,
    conn: Connection = Depends(get_conn),
):
    global _noise_future
    if transform_is_running():
        raise HTTPException(
            409, "Hãy đợi transform và đánh giá chất lượng hoàn tất trước khi rà soát noise."
        )
    active_ingestion = conn.execute(
        text("select count(*) from meta.ingestion_batch where status = 'running'")
    ).scalar_one()
    if active_ingestion:
        raise HTTPException(409, "Hãy đợi ingestion hoàn tất trước khi rà soát noise.")
    if not conn.execute(text("select to_regclass('analytics.mart_report_symptom')")).scalar_one():
        raise HTTPException(503, "Chưa có analytics.mart_report_symptom; hãy chạy transform trước.")

    with _noise_lock:
        if _noise_future is not None and not _noise_future.done():
            raise HTTPException(409, "Một lượt rà soát noise đang chạy.")
        run_id = str(uuid4())
        _noise_state.update(
            {
                "run_id": run_id,
                "status": "running",
                "started_at": _now(),
                "finished_at": None,
                "settings": request.model_dump(),
                "summary": None,
                "points": [],
                "symptoms": [],
                "error": None,
            }
        )
        _noise_future = _noise_executor.submit(_run_noise_review, run_id, request)
    return envelope({"accepted": True, "run_id": run_id}, "noise review")
