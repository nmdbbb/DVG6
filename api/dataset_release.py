"""Phiên bản dữ liệu bác sĩ đang dùng.

Mỗi lần quản trị viên phát hành, `scripts/publish.py` chụp các bảng analytics vào schema
`release_<version>`. Request của bác sĩ đọc bản chụp thay cho analytics trực tiếp:

- header `X-Dataset-Version` = phiên bản bác sĩ đã chọn (web lưu ở trình duyệt);
- không có header, hoặc phiên bản đó đã bị thu hồi/xóa: dùng phiên bản mới nhất còn bản chụp;
- chưa có bản chụp nào: đọc analytics như trước.

Quản trị viên luôn đọc analytics trực tiếp. Câu SQL không phải sửa: trước khi chạy, mọi
`analytics.<bảng có trong bản chụp>` được đổi sang `release_<version>.<bảng>`.
"""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

import anyio
import jwt
from sqlalchemy import Engine, event, text

from api.security import SecretMissing, decode_token

HEADER = "x-dataset-version"
_REFRESH_SECONDS = 10


@dataclass(frozen=True)
class Release:
    version: str
    schema: str
    status: str
    created_at: str
    record_count: int
    quality_pct: float | None
    pattern: re.Pattern[str]


_active: ContextVar[Release | None] = ContextVar("dataset_release", default=None)
_lock = threading.Lock()
_cache: tuple[float, list[Release]] | None = None
_tables: dict[str, re.Pattern[str]] = {}

# Cùng công thức với scripts/publish.py::snapshot_schema.
_RELEASES_SQL = text(
    """
    with r as (
        select version, status, created_at, record_count, quality_pct,
               'release_' || trim(both '_' from regexp_replace(lower(version), '[^a-z0-9]+', '_', 'g'))
                   as schema_name
        from meta.dataset_release
        where status in ('published', 'legacy')
    )
    select r.*, array_agg(c.relname order by c.relname) as tables
    from r
    join pg_namespace n on n.nspname = r.schema_name
    join pg_class c on c.relnamespace = n.oid and c.relkind in ('r', 'p')
    group by r.version, r.status, r.created_at, r.record_count, r.quality_pct, r.schema_name
    order by r.created_at desc
    """
)


def _pattern(schema: str, tables: list[str]) -> re.Pattern[str]:
    key = schema + ":" + ",".join(tables)
    if key not in _tables:
        names = "|".join(re.escape(t) for t in sorted(tables, key=len, reverse=True))
        _tables[key] = re.compile(rf'(?<![\w."])analytics\.({names})\b')
    return _tables[key]


def _load(engine: Engine) -> list[Release]:
    with engine.connect() as conn:
        rows = conn.execute(_RELEASES_SQL).mappings().all()
    return [
        Release(
            version=r["version"],
            schema=r["schema_name"],
            status=r["status"],
            created_at=r["created_at"].isoformat(),
            record_count=int(r["record_count"]),
            quality_pct=float(r["quality_pct"]) if r["quality_pct"] is not None else None,
            pattern=_pattern(r["schema_name"], list(r["tables"])),
        )
        for r in rows
    ]


def releases(engine: Engine) -> list[Release]:
    """Phiên bản còn dùng được (đang phát hành hoặc lỗi thời, có bản chụp), mới nhất trước."""
    global _cache
    now = time.monotonic()
    with _lock:
        if _cache and now - _cache[0] < _REFRESH_SECONDS:
            return _cache[1]
    try:
        found = _load(engine)
    except Exception:  # bảng meta chưa có (DB mới) hoặc DB tạm lỗi: đọc analytics trực tiếp
        found = []
    with _lock:
        _cache = (now, found)
    return found


def resolve(engine: Engine, wanted: str | None) -> Release | None:
    available = releases(engine)
    for release in available:
        if release.version == wanted:
            return release
    return available[0] if available else None


def current() -> Release | None:
    return _active.get()


def current_version() -> str | None:
    release = _active.get()
    return release.version if release else None


@contextmanager
def serving(release: Release | None) -> Iterator[None]:
    """Chạy khối lệnh như request của bác sĩ đang đọc `release` (None: analytics trực tiếp)."""
    token = _active.set(release)
    try:
        yield
    finally:
        _active.reset(token)


def install(engine: Engine) -> None:
    """Đổi `analytics.<bảng>` sang schema bản chụp khi request đang gắn với một phiên bản."""

    @event.listens_for(engine, "before_cursor_execute", retval=True)
    def _rewrite(conn, cursor, statement, parameters, context, executemany):  # noqa: ARG001
        release = _active.get()
        if release is not None:
            statement = release.pattern.sub(rf"{release.schema}.\1", statement)
        return statement, parameters


def _role(headers: dict[bytes, bytes]) -> str | None:
    auth = headers.get(b"authorization", b"").decode("latin-1")
    if not auth.lower().startswith("bearer "):
        return None
    try:
        return decode_token(auth[7:].strip()).get("role")
    except (jwt.PyJWTError, SecretMissing):
        return None


class DatasetReleaseMiddleware:
    """Gắn phiên bản dữ liệu cho request của bác sĩ và trả lại phiên bản đã dùng trong header."""

    def __init__(self, app, engine: Engine) -> None:
        self.app = app
        self.engine = engine

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers") or [])
        release = None
        if _role(headers) == "doctor":
            wanted = headers.get(HEADER.encode(), b"").decode("latin-1").strip() or None
            release = await anyio.to_thread.run_sync(resolve, self.engine, wanted)
        if release is None:
            await self.app(scope, receive, send)
            return

        async def send_with_version(message):
            if message["type"] == "http.response.start":
                message.setdefault("headers", [])
                message["headers"] = [
                    *message["headers"],
                    (HEADER.encode(), release.version.encode()),
                ]
            await send(message)

        token = _active.set(release)
        try:
            await self.app(scope, receive, send_with_version)
        finally:
            _active.reset(token)
