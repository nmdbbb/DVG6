"""Kho tệp mô hình hỗ trợ (models/<kind>/): phiên bản, metadata, con trỏ công bố và job train.

Mỗi phiên bản là cặp tệp cùng tên `<version>`: trọng số (`.joblib`), metadata (`.meta.json`) và với phân cụm thêm
kết quả gán cụm (`.json`). `PUBLISHED` ghi phiên bản đang phục vụ bác sĩ; bản train mới chỉ là ứng viên cho tới khi
quản trị viên công bố. Không import thư viện nặng để API, worker UC8 và worker GPU cùng dùng được.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(os.environ.get("VAERS_MODEL_ROOT", Path(__file__).resolve().parents[1] / "models"))
KINDS = ("uc8", "clusters")
VERSION = re.compile(r"[0-9a-f]{16}")
JOB_ID = re.compile(r"[0-9]{8}T[0-9]{6}-(uc8|clusters)-[0-9a-f]{6}")


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def kind_dir(kind: str, root: Path | None = None) -> Path:
    if kind not in KINDS:
        raise ValueError(kind)
    return (root or ROOT) / kind


def jobs_dir(root: Path | None = None) -> Path:
    return (root or ROOT) / "jobs"


def write_json(path: Path, data: dict) -> None:
    """Ghi nguyên tử để tiến trình khác không đọc phải tệp dở."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, delete=False, suffix=".tmp"
    ) as out:
        json.dump(data, out, ensure_ascii=False, indent=2, default=str)
    os.replace(out.name, path)


def read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def versions(kind: str, root: Path | None = None) -> list[str]:
    """Các phiên bản có trọng số, mới nhất trước."""
    folder = kind_dir(kind, root)
    if not folder.is_dir():
        return []
    files = [p for p in folder.glob("*.joblib") if VERSION.fullmatch(p.stem)]
    if kind == "clusters":
        files += [p for p in folder.glob("*.json") if VERSION.fullmatch(p.stem)]
    newest: dict[str, int] = {}
    for p in files:
        newest[p.stem] = max(newest.get(p.stem, 0), p.stat().st_mtime_ns)
    return sorted(newest, key=lambda v: newest[v], reverse=True)


def published(kind: str, root: Path | None = None) -> str | None:
    """PUBLISHED nếu có; không thì bản ghim qua biến môi trường; không thì bản cài sẵn mới nhất."""
    pointer = kind_dir(kind, root) / "PUBLISHED"
    if pointer.is_file():
        value = pointer.read_text(encoding="utf-8").strip()
        if VERSION.fullmatch(value):
            return value
    env = {"uc8": "VAERS_UC8_VERSION", "clusters": "VAERS_CLUSTER_VERSION"}[kind]
    wanted = os.environ.get(env, "").strip()
    if VERSION.fullmatch(wanted):
        return wanted
    # Không có con trỏ: chỉ dùng bản được cài sẵn (không có .meta.json). Bản do job train tạo ra là ứng viên,
    # phải được quản trị viên công bố.
    folder = kind_dir(kind, root)
    found = [v for v in versions(kind, root) if not (folder / f"{v}.meta.json").is_file()]
    return found[0] if found else None


def pin_current(kind: str, root: Path | None = None) -> None:
    """Trước khi thêm ứng viên mới: chốt bản đang phục vụ để bản mới không tự thay thế."""
    pointer = kind_dir(kind, root) / "PUBLISHED"
    current = published(kind, root)
    if current and not pointer.is_file():
        pointer.write_text(current + "\n", encoding="utf-8")


def publish(kind: str, version: str, by: str, root: Path | None = None) -> dict:
    folder = kind_dir(kind, root)
    required = [folder / f"{version}.joblib"] + (
        [folder / f"{version}.json"] if kind == "clusters" else []
    )
    if not VERSION.fullmatch(version) or not all(p.is_file() for p in required):
        raise FileNotFoundError(version)
    previous = published(kind, root)
    tmp = folder / "PUBLISHED.tmp"
    tmp.write_text(version + "\n", encoding="utf-8")
    os.replace(tmp, folder / "PUBLISHED")
    entry = {"version": version, "previous": previous, "published_at": now(), "published_by": by}
    with (folder / "history.jsonl").open("a", encoding="utf-8") as log:
        log.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def history(kind: str, root: Path | None = None) -> list[dict]:
    path = kind_dir(kind, root) / "history.jsonl"
    if not path.is_file():
        return []
    rows = [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    return rows[::-1]


def meta(kind: str, version: str, root: Path | None = None) -> dict:
    return read_json(kind_dir(kind, root) / f"{version}.meta.json") or {
        "version": version,
        "kind": kind,
    }


def finish_job(job_id: str, root: Path | None = None, **changes) -> None:
    """Worker ghi kết quả vào job.json, để job vẫn đúng nếu API khởi động lại giữa chừng."""
    path = jobs_dir(root) / job_id / "job.json"
    job = read_json(path)
    if job:
        write_json(path, {**job, **changes, "finished_at": now()})


# Phiên bản mô hình trang gửi lên (bác sĩ chọn "Dùng tiếp" bản cũ); None = bản đang công bố.
HEADERS = {"uc8": b"x-model-uc8", "clusters": b"x-model-clusters"}
_requested: ContextVar[dict[str, str] | None] = ContextVar("model_versions", default=None)


def requested(kind: str, root: Path | None = None) -> str | None:
    """Bản trang yêu cầu, chỉ khi còn tệp và đã từng được công bố; không thì None (dùng bản đang công bố)."""
    version = (_requested.get() or {}).get(kind)
    if not version or not VERSION.fullmatch(version):
        return None
    folder = kind_dir(kind, root)
    if not (folder / f"{version}.joblib").is_file() and not (folder / f"{version}.json").is_file():
        return None
    past = history(kind, root)
    allowed = (
        {h["version"] for h in past} | {h.get("previous") for h in past} | {published(kind, root)}
    )
    return version if version in allowed else None


def releases(kind: str, root: Path | None = None) -> dict:
    """Các bản bác sĩ được dùng: bản đang công bố và các bản đã công bố trước đó còn tệp."""
    current = published(kind, root)
    folder = kind_dir(kind, root)
    seen: dict[str, str | None] = {}
    for h in history(kind, root):
        seen.setdefault(h["version"], h["published_at"])
        if h.get("previous"):
            seen.setdefault(h["previous"], None)
    if current:
        seen.setdefault(current, None)
    rows = []
    for version, at in seen.items():
        if (folder / f"{version}.joblib").is_file() or (folder / f"{version}.json").is_file():
            m = meta(kind, version)
            rows.append(
                {
                    "version": version,
                    "published_at": at,
                    "trained_at": m.get("trained_at"),
                    "window": m.get("window"),
                }
            )
    return {"published": current, "releases": rows}


class ModelVersionMiddleware:
    """Đọc X-Model-UC8 / X-Model-Clusters vào contextvar cho các service mô hình."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers") or [])
        wanted = {
            k: headers[h].decode("latin-1").strip() for k, h in HEADERS.items() if h in headers
        }
        token = _requested.set(wanted)
        try:
            await self.app(scope, receive, send)
        finally:
            _requested.reset(token)
