"""Job train lại mô hình hỗ trợ: API xuất dữ liệu kho vào models/jobs/<id>/, worker train và lưu ứng viên.

Trạng thái job nằm trong `job.json` (queued → exporting → training → succeeded | failed) để API, worker và lần
tải lại trang cùng đọc. Mỗi loại mô hình chỉ chạy một job một lúc. Job không đổi bản đang công bố.
"""

from __future__ import annotations

import os
import secrets
import threading
from datetime import UTC, date, datetime

import httpx
from fastapi import HTTPException

from analysis.export_symptom_reports import write_sample
from analysis.export_uc8_cohort import write_cohort
from api import model_store
from api.deps import engine

ACTIVE = ("queued", "exporting", "training")
WORKERS = {
    "uc8": ("VAERS_UC8_WORKER_URL", "VAERS_UC8_WORKER_TOKEN", "worker UC8"),
    "clusters": ("VAERS_CLUSTER_WORKER_URL", "VAERS_CLUSTER_WORKER_TOKEN", "worker GPU phân cụm"),
}
_lock = threading.Lock()


def jobs() -> list[dict]:
    folder = model_store.jobs_dir()
    if not folder.is_dir():
        return []
    rows = [model_store.read_json(p / "job.json") for p in folder.iterdir() if p.is_dir()]
    return sorted((r for r in rows if r), key=lambda r: r["created_at"], reverse=True)


def _update(job: dict, **changes) -> dict:
    job.update(changes)
    model_store.write_json(model_store.jobs_dir() / job["id"] / "job.json", job)
    return job


def _export(job: dict) -> int:
    folder = model_store.jobs_dir() / job["id"]
    start, end = date.fromisoformat(job["start"]), date.fromisoformat(job["end"])
    with engine.connect() as conn:
        conn.exec_driver_sql("set transaction isolation level repeatable read, read only")
        conn.exec_driver_sql("set local statement_timeout = '600s'")
        if job["kind"] == "uc8":
            with (folder / "cohort.csv").open("w", encoding="utf-8", newline="") as out:
                return write_cohort(conn, start, end, out)
        with (folder / "sample.jsonl").open("w", encoding="utf-8") as out:
            return write_sample(conn, start, end, job["sample_size"], 42, out)


def _train(job: dict) -> dict:
    url_env, token_env, name = WORKERS[job["kind"]]
    endpoint = os.environ.get(url_env, "").rstrip("/")
    token = os.environ.get(token_env, "")
    if not endpoint or not token:
        raise RuntimeError(f"Chưa cấu hình {name} ({url_env}, {token_env}).")
    try:
        reply = httpx.post(
            f"{endpoint}/train",
            json={"job": job["id"]},
            headers={"Authorization": f"Bearer {token}"},
            timeout=httpx.Timeout(3600, connect=5),
            trust_env=False,
        )
    except httpx.ConnectError as exc:
        raise RuntimeError(f"Không kết nối được {name}. Hãy khởi động worker.") from exc
    except httpx.HTTPError as exc:
        raise RuntimeError(f"{name} không phản hồi: {exc}") from exc
    if reply.is_error:
        try:
            detail = reply.json().get("detail")
        except ValueError:
            detail = None
        raise RuntimeError(
            detail if isinstance(detail, str) else f"{name} lỗi {reply.status_code}."
        )
    return reply.json()


def _run(job: dict) -> None:
    try:
        _update(job, state="exporting")
        rows = _export(job)
        _update(job, state="training", exported=rows)
        meta = _train(job)
        current = model_store.read_json(model_store.jobs_dir() / job["id"] / "job.json") or job
        _update(current, state="succeeded", version=meta["version"], finished_at=model_store.now())
    except Exception as exc:  # noqa: BLE001 - mọi lỗi đều phải ghi vào job để quản trị viên thấy
        current = model_store.read_json(model_store.jobs_dir() / job["id"] / "job.json") or job
        _update(
            current,
            state="failed",
            error=current.get("error") or str(exc) or type(exc).__name__,
            finished_at=model_store.now(),
        )


def start(kind: str, start_date: date, end_date: date, sample_size: int, by: str) -> dict:
    if start_date > end_date:
        raise HTTPException(422, "Ngày bắt đầu cần trước hoặc trùng ngày kết thúc.")
    with _lock:
        if any(j["kind"] == kind and j["state"] in ACTIVE for j in jobs()):
            raise HTTPException(409, "Đang có một job train cùng loại mô hình.")
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
        job = {
            "id": f"{stamp}-{kind}-{secrets.token_hex(3)}",
            "kind": kind,
            "start": start_date.isoformat(),
            "end": end_date.isoformat(),
            "sample_size": sample_size,
            "state": "queued",
            "created_at": model_store.now(),
            "created_by": by,
        }
        _update(job)
    threading.Thread(target=_run, args=(job,), daemon=True, name=f"train-{job['id']}").start()
    return job


def recover() -> None:
    """Khi API khởi động lại (vd. --reload) job đang chạy bị cắt: đánh dấu thất bại thay vì treo mãi."""
    for job in jobs():
        # "training" để worker tự ghi kết quả; chỉ phần do API làm (xuất dữ liệu) mới bị cắt ngang.
        if job["state"] in ("queued", "exporting"):
            _update(
                job,
                state="failed",
                error="API khởi động lại khi job đang chạy.",
                finished_at=model_store.now(),
            )
