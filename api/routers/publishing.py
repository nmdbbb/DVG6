"""Admin release registry for the dataset served to the doctor-facing app."""

from __future__ import annotations

import os
import subprocess
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from uuid import uuid4

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Connection, text

from api.deps import engine, get_conn, require_role
from api.schemas.common import envelope

router = APIRouter(
    prefix="/publishing",
    tags=["publishing"],
    dependencies=[Depends(require_role("admin"))],
)
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="dataset-publish")
_job_lock = Lock()
_job_future: Future | None = None
_job: dict = {
    "status": "idle",
    "version": None,
    "started_at": None,
    "finished_at": None,
    "logs": [],
}


class RevokeRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


def _latest_quality(conn: Connection):
    return (
        conn.execute(
            text(
                """
            with latest as (
                select run_id
                from meta.quality_run
                group by run_id
                order by max(ran_at) desc
                limit 1
            )
            select q.run_id,
                   max(q.ran_at) as ran_at,
                   count(*)::int as n_checks,
                   count(*) filter (where q.passed)::int as n_passed,
                   count(*) filter (where not q.passed and q.severity = 'error')::int as n_error_failed,
                   count(*) filter (where not q.passed and q.severity = 'warning')::int as n_warning_failed
            from meta.quality_run q join latest l using (run_id)
            group by q.run_id
            """
            )
        )
        .mappings()
        .first()
    )


@router.get("/releases")
def releases(conn: Connection = Depends(get_conn)):
    rows = (
        conn.execute(
            text(
                """
            select version, quality_pct, status, record_count, quality_run_id,
                   created_at, revoked_at, revoked_reason
            from meta.dataset_release
            order by created_at desc, release_id desc
            """
            )
        )
        .mappings()
        .all()
    )
    latest = _latest_quality(conn)
    quality_basis = "passed_checks_over_total_checks"
    latest_batch_at = conn.execute(
        text("select max(finished_at) from meta.ingestion_batch where status = 'success'")
    ).scalar_one_or_none()
    payload = {
        "releases": [dict(row) for row in rows],
        "latest_quality": dict(latest) if latest else None,
        "latest_successful_ingestion_at": latest_batch_at,
        "quality_basis": quality_basis,
        "publish_job": dict(_job),
    }
    return envelope(
        payload, "meta.dataset_release, meta.quality_run", latest["ran_at"] if latest else None
    )


def _run_publish(version: str, previous_version: str | None) -> None:
    global _job_future
    now = datetime.now(UTC).isoformat()
    with _job_lock:
        _job.update({"status": "running", "started_at": now, "finished_at": None, "logs": []})
    try:
        process = subprocess.run(
            [os.environ.get("PYTHON", "python"), "-m", "scripts.publish"],
            cwd=Path(__file__).resolve().parents[2],
            env={**os.environ, "PUBLISH_VERSION": version},
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60 * 60,
        )
        output = (process.stdout + "\n" + process.stderr).strip()
        logs = output.splitlines()[-200:]
        if process.returncode:
            with engine.begin() as conn:
                conn.execute(
                    text("delete from meta.dataset_release where version = :version"),
                    {"version": version},
                )
                if previous_version:
                    conn.execute(
                        text(
                            "update meta.dataset_release set status = 'published' where version = :version and status = 'legacy'"
                        ),
                        {"version": previous_version},
                    )
            with _job_lock:
                _job.update(
                    {"status": "failed", "finished_at": datetime.now(UTC).isoformat(), "logs": logs}
                )
            return
        with _job_lock:
            _job.update(
                {"status": "success", "finished_at": datetime.now(UTC).isoformat(), "logs": logs}
            )
    except Exception as exc:
        try:
            with engine.begin() as conn:
                conn.execute(
                    text("delete from meta.dataset_release where version = :version"),
                    {"version": version},
                )
                if previous_version:
                    conn.execute(
                        text(
                            "update meta.dataset_release set status = 'published' where version = :version and status = 'legacy'"
                        ),
                        {"version": previous_version},
                    )
        finally:
            with _job_lock:
                _job.update(
                    {
                        "status": "failed",
                        "finished_at": datetime.now(UTC).isoformat(),
                        "logs": [f"{type(exc).__name__}: {exc}"],
                    }
                )
    finally:
        with _job_lock:
            _job_future = None


@router.get("/status")
def publish_status():
    with _job_lock:
        return envelope(
            dict(_job),
            "dashboard dataset publishing job",
            _job.get("finished_at") or _job.get("started_at"),
        )


@router.post("/releases", status_code=202)
def publish_release(conn: Connection = Depends(get_conn)):
    """Publish the local warehouse using the established make publish script, then track its release."""
    global _job_future
    if os.environ.get("API_DATABASE_URL", "").strip():
        raise HTTPException(
            409, "Phát hành chỉ được khởi chạy từ dashboard kết nối với warehouse local."
        )
    if not os.environ.get("SHARED_DATABASE_URL", "").strip():
        raise HTTPException(503, "Chưa cấu hình SHARED_DATABASE_URL cho kho phục vụ bác sĩ.")

    with _job_lock:
        if _job_future is not None and not _job_future.done():
            raise HTTPException(409, "Đang có một lần phát hành dữ liệu chạy.")

    quality = _latest_quality(conn)
    if quality is None or quality["n_checks"] == 0:
        raise HTTPException(409, "Chưa có lần đánh giá chất lượng để tạo phiên bản phát hành.")
    if quality["n_error_failed"]:
        raise HTTPException(
            409,
            "Không thể phát hành: lần đánh giá chất lượng gần nhất còn kiểm tra mức lỗi chưa đạt.",
        )
    latest_batch_at = conn.execute(
        text("select max(finished_at) from meta.ingestion_batch where status = 'success'")
    ).scalar_one_or_none()
    if latest_batch_at and latest_batch_at > quality["ran_at"]:
        raise HTTPException(
            409,
            "Có lô nạp mới hơn lần đánh giá chất lượng. Chạy lại transform và quality trước khi phát hành.",
        )

    row_count = conn.execute(
        text("select count(*) from analytics.mart_report")
    ).scalar_one_or_none()
    if row_count is None:
        raise HTTPException(409, "Không tìm thấy analytics.mart_report để phát hành.")

    day_prefix = "v" + datetime.now(UTC).strftime("%Y.%m.%d")
    version = f"{day_prefix}.{uuid4().hex[:6]}"
    quality_pct = round(100 * quality["n_passed"] / quality["n_checks"], 2)
    previous = conn.execute(
        text("select version from meta.dataset_release where status = 'published' limit 1")
    ).scalar_one_or_none()
    conn.execute(
        text("update meta.dataset_release set status = 'legacy' where status = 'published'")
    )
    conn.execute(
        text(
            """
            insert into meta.dataset_release
                (version, status, quality_pct, quality_run_id, record_count)
            values (:version, 'published', :quality_pct, :quality_run_id, :record_count)
            """
        ),
        {
            "version": version,
            "quality_pct": quality_pct,
            "quality_run_id": quality["run_id"],
            "record_count": row_count,
        },
    )
    conn.commit()
    with _job_lock:
        _job.update(
            {
                "status": "queued",
                "version": version,
                "started_at": None,
                "finished_at": None,
                "logs": [],
            }
        )
        _job_future = _executor.submit(_run_publish, version, previous)
    return envelope(
        {
            "version": version,
            "status": "queued",
            "quality_pct": quality_pct,
            "record_count": row_count,
        },
        "meta.dataset_release",
    )


@router.post("/releases/{version}/revoke")
def revoke_release(version: str, body: RevokeRequest, conn: Connection = Depends(get_conn)):
    if os.environ.get("API_DATABASE_URL", "").strip():
        raise HTTPException(
            409, "Thu hồi phiên bản cần thao tác từ dashboard kết nối với warehouse local."
        )
    target = os.environ.get("SHARED_DATABASE_URL", "").strip()
    if not target:
        raise HTTPException(
            503, "Chưa cấu hình SHARED_DATABASE_URL để thu hồi bản đang phục vụ bác sĩ."
        )
    exists = conn.execute(
        text(
            "select 1 from meta.dataset_release where version = :version and status = 'published'"
        ),
        {"version": version},
    ).first()
    if not exists:
        raise HTTPException(409, "Chỉ có thể thu hồi phiên bản đang được phát hành.")
    try:
        with psycopg.connect(target) as shared_conn:
            shared = shared_conn.execute(
                """
                update meta.dataset_release
                set status = 'revoked', revoked_at = now(), revoked_reason = %s
                where version = %s and status = 'published'
                """,
                (body.reason.strip(), version),
            )
            if shared.rowcount == 0:
                raise HTTPException(
                    409, "Phiên bản chưa có trên kho phục vụ bác sĩ hoặc đã được đổi trạng thái."
                )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            502, f"Không thể đồng bộ thu hồi lên kho phục vụ bác sĩ: {type(exc).__name__}."
        ) from exc
    result = conn.execute(
        text(
            """
            update meta.dataset_release
            set status = 'revoked', revoked_at = now(), revoked_reason = :reason
            where version = :version and status = 'published'
            """
        ),
        {"version": version, "reason": body.reason.strip()},
    )
    if result.rowcount == 0:
        conn.rollback()
        raise HTTPException(409, "Chỉ có thể thu hồi phiên bản đang được phát hành.")
    conn.commit()
    return envelope({"version": version, "status": "revoked"}, "meta.dataset_release")
