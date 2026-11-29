"""Cache TTL nhỏ trong tiến trình cho các endpoint /explore.

Khóa gồm (endpoint, tham số đã chuẩn hóa, as_of). as_of là batch nạp thành công gần nhất, nên có batch mới
thì khóa đổi và mọi kết quả cũ tự bị bỏ qua, không cần xóa tay. Mỗi worker có cache riêng (đủ cho demo).
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, is_dataclass
from datetime import date, datetime
from typing import Any

TTL_SECONDS = 300
MAX_ITEMS = 256

_lock = threading.Lock()
_store: dict[str, tuple[float, Any]] = {}


def _norm(v: Any) -> Any:
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


def make_key(endpoint: str, params: Any, as_of: datetime | None) -> str:
    """Tham số None bị bỏ để `?sex=` và không có `sex` cho cùng một khóa."""
    d = asdict(params) if is_dataclass(params) else dict(params)
    clean = {k: _norm(v) for k, v in d.items() if v is not None}
    return json.dumps([endpoint, clean, _norm(as_of)], sort_keys=True, default=str)


def cached(endpoint: str, params: Any, as_of: datetime | None, compute: Callable[[], Any]) -> Any:
    key = make_key(endpoint, params, as_of)
    now = time.monotonic()
    with _lock:
        hit = _store.get(key)
        if hit and now - hit[0] < TTL_SECONDS:
            return hit[1]
    value = compute()  # ngoài khóa: truy vấn chậm không chặn request khác
    with _lock:
        if len(_store) >= MAX_ITEMS:
            for k in sorted(_store, key=lambda k: _store[k][0])[: MAX_ITEMS // 4]:
                del _store[k]
        _store[key] = (now, value)
    return value


def clear() -> None:
    with _lock:
        _store.clear()
