"""Làm nóng cache cho trang Khám phá: tính sẵn các request mặc định ở nền.

Trang gọi /explore/period rồi truyền khoảng ngày tường minh (mặc định: 6 tháng đủ gần nhất) cho mọi endpoint khác.
Hàm này gọi chính các hàm endpoint với đúng tham số mặc định đó, nên khóa cache trùng khóa của request thật.
Chạy lúc khởi động (không chặn startup) và mỗi khi as_of (batch nạp thành công gần nhất) đổi.
Lỗi chỉ được ghi log: warm-up hỏng thì trang vẫn chạy, chỉ chậm hơn ở lần đầu.
"""

from __future__ import annotations

import logging
import os
import threading
import time

from sqlalchemy import Connection

from api.deps import engine
from api.explore_sql import Filters, latest_as_of
from api.routers import explore as ex

log = logging.getLogger("api.warmup")

# Phải khớp tham số mặc định mà web/src/pages/Explore.tsx gửi.
DEFAULT_TOP_N = 10
DEFAULT_A12 = ("age_group", "sex")
POLL_SECONDS = 30
RETRY_SECONDS = 300


def warm_defaults(conn: Connection) -> int:
    """Tính sẵn request mặc định của trang. Trả về số request đã chạy (0 nếu chưa có dữ liệu)."""
    per = ex._periods(conn, Filters())
    if per is None:
        return 0
    f = Filters(recv_from=per["cur_from"], recv_to=per["cur_to"])
    calls = [
        lambda: ex.period(f=Filters(), conn=conn),
        lambda: ex.summary(f=f, conn=conn),
        lambda: ex.trend(f=f, conn=conn),
        lambda: ex.symptom_frequency(top_n=DEFAULT_TOP_N, f=f, conn=conn),
        lambda: ex.onset(f=f, conn=conn),
        lambda: ex.outcomes(
            top_n=DEFAULT_TOP_N, onset_min_days=None, onset_max_days=None, f=f, conn=conn
        ),
        lambda: ex.cooccurrence(top_n=DEFAULT_TOP_N, metric="count", f=f, conn=conn),
        lambda: ex.cooccurrence(top_n=DEFAULT_TOP_N, metric="lift", f=f, conn=conn),
        lambda: ex.by_group(
            x=DEFAULT_A12[0], y=DEFAULT_A12[1], top_n=DEFAULT_TOP_N, f=f, conn=conn
        ),
    ]
    for call in calls:
        call()
    return len(calls)


def _loop(stop: threading.Event) -> None:
    last = None
    while not stop.is_set():
        wait = POLL_SECONDS
        try:
            with engine.connect() as conn:
                as_of = latest_as_of(conn)
                if as_of is not None and as_of != last:
                    t0 = time.monotonic()
                    n = warm_defaults(conn)
                    last = as_of
                    log.info(
                        "warm-up: %d request mặc định trong %.1fs (as_of=%s)",
                        n,
                        time.monotonic() - t0,
                        as_of,
                    )
        except Exception:  # noqa: BLE001 - warm-up không được làm hỏng API
            log.warning("warm-up lỗi, thử lại sau %ds", RETRY_SECONDS, exc_info=True)
            wait = RETRY_SECONDS
        stop.wait(wait)


def start() -> tuple[threading.Thread, threading.Event] | None:
    if os.environ.get("API_WARMUP", "1") == "0":
        return None
    stop = threading.Event()
    t = threading.Thread(target=_loop, args=(stop,), name="explore-warmup", daemon=True)
    t.start()
    return t, stop
