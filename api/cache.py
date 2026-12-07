"""Cache TTL nhỏ trong tiến trình cho các endpoint /explore.

Khóa gồm (endpoint, tham số đã chuẩn hóa, as_of). as_of là batch nạp thành công gần nhất, nên có batch mới
thì khóa đổi và mọi kết quả cũ tự bị bỏ qua, không cần xóa tay. Mỗi worker có cache riêng (đủ cho demo).

Single-flight: nhiều request cùng khóa đang tính (vd. trang mở đúng lúc warm-up chạy) chỉ tính một lần,
các request còn lại đợi kết quả thay vì chạy lại truy vấn nặng.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, is_dataclass
from datetime import date, datetime
from typing import Any

from api.dataset_release import current_version

TTL_SECONDS = 600
MAX_ITEMS = 256
WAIT_SECONDS = 60

_lock = threading.Lock()
_store: dict[str, tuple[float, Any]] = {}
_inflight: dict[str, threading.Event] = {}


def _norm(v: Any) -> Any:
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


def make_key(endpoint: str, params: Any, as_of: datetime | None) -> str:
    """Tham số None bị bỏ để `?sex=` và không có `sex` cho cùng một khóa."""
    d = asdict(params) if is_dataclass(params) else dict(params)
    clean = {k: _norm(v) for k, v in d.items() if v is not None}
    # Bác sĩ đọc bản chụp theo phiên bản phát hành: mỗi phiên bản một khóa riêng.
    return json.dumps(
        [endpoint, clean, _norm(as_of), current_version()], sort_keys=True, default=str
    )


def _fresh(key: str, now: float) -> tuple[bool, Any]:
    hit = _store.get(key)
    if hit and now - hit[0] < TTL_SECONDS:
        return True, hit[1]
    return False, None


def cached(endpoint: str, params: Any, as_of: datetime | None, compute: Callable[[], Any]) -> Any:
    key = make_key(endpoint, params, as_of)
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        with _lock:
            ok, value = _fresh(key, time.monotonic())
            if ok:
                return value
            waiting = _inflight.get(key)
            if waiting is None or time.monotonic() > deadline:
                mine = threading.Event()
                _inflight[key] = mine
                break
        waiting.wait(timeout=WAIT_SECONDS)  # có request khác đang tính cùng khóa
    try:
        value = compute()  # ngoài khóa: truy vấn chậm không chặn request khác
        with _lock:
            if len(_store) >= MAX_ITEMS:
                for k in sorted(_store, key=lambda k: _store[k][0])[: MAX_ITEMS // 4]:
                    del _store[k]
            _store[key] = (time.monotonic(), value)
        return value
    finally:
        with _lock:
            if _inflight.get(key) is mine:
                del _inflight[key]
        mine.set()


def size() -> int:
    with _lock:
        return len(_store)


def clear() -> None:
    with _lock:
        _store.clear()
