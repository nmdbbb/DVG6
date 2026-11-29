"""Test phần phục vụ trang Khám phá: kỳ hiệu lực, tóm tắt, warm-up cache, single-flight.

CI chỉ chạy source_demo (mart rỗng): assertion cấu trúc luôn chạy, assertion cần dữ liệu VAERS thì skip.
"""

import threading
import time
from datetime import date, timedelta

import pytest
from sqlalchemy import text

from api import cache, warmup
from api.deps import engine
from api.routers import explore as ex
from api.tests.conftest import assert_envelope


@pytest.fixture(scope="module")
def has_vaers() -> bool:
    with engine.connect() as conn:
        return conn.execute(text("select exists (select 1 from analytics.mart_report)")).scalar()


def need_vaers(has_vaers: bool) -> None:
    if not has_vaers:
        pytest.skip("analytics.mart_report rỗng (chưa nạp VAERS)")


# ---- /explore/period ----


def test_period_structure(doctor_client, has_vaers):
    d = assert_envelope(doctor_client.get("/explore/period").json())
    assert set(d) == {"current", "previous", "data_min", "data_max"}
    if not has_vaers:
        assert d["current"] == {"start": None, "end": None}
        return
    cur_start, cur_end = date.fromisoformat(d["current"]["start"]), date.fromisoformat(
        d["current"]["end"]
    )
    prev_end = date.fromisoformat(d["previous"]["end"])
    assert prev_end == cur_start - timedelta(days=1)
    assert (
        date.fromisoformat(d["data_min"])
        <= cur_start
        <= cur_end
        <= date.fromisoformat(d["data_max"])
    )


def test_period_matches_trend_and_explicit_range(doctor_client, has_vaers):
    need_vaers(has_vaers)
    per = assert_envelope(doctor_client.get("/explore/period").json())
    trend = assert_envelope(doctor_client.get("/explore/trend").json())
    assert per["current"] == trend["current"] and per["previous"] == trend["previous"]
    explicit = {"recv_from": per["current"]["start"], "recv_to": per["current"]["end"]}
    again = assert_envelope(doctor_client.get("/explore/period", params=explicit).json())
    assert again["current"] == per["current"] and again["previous"] == per["previous"]
    odd = assert_envelope(
        doctor_client.get(
            "/explore/period", params={"recv_from": "2021-03-15", "recv_to": "2021-04-14"}
        ).json()
    )
    assert odd["previous"] == {"start": "2021-02-12", "end": "2021-03-14"}


def test_period_invalid_range_is_422(doctor_client):
    r = doctor_client.get(
        "/explore/period", params={"recv_from": "2021-06-01", "recv_to": "2021-01-01"}
    )
    assert r.status_code == 422


# ---- /explore/summary ----


def test_summary_structure(doctor_client, has_vaers):
    body = doctor_client.get("/explore/summary").json()
    d = assert_envelope(body)
    assert set(d) == {
        "period", "reports", "serious_reports", "serious_pct",
        "hospitalized", "er_visit", "life_threatening", "disability", "death",
    }  # fmt: skip
    if not has_vaers:
        assert d["reports"] == 0 and d["serious_pct"] is None


def test_summary_serious_definition_and_consistency(doctor_client, has_vaers):
    need_vaers(has_vaers)
    s = assert_envelope(doctor_client.get("/explore/summary").json())
    t = assert_envelope(doctor_client.get("/explore/trend").json())
    assert s["reports"] == t["total"] and s["period"] == t["current"]  # cùng kỳ, cùng mẫu số
    four = [s["hospitalized"], s["life_threatening"], s["disability"], s["death"]]
    assert max(four) <= s["serious_reports"] <= sum(four)  # hợp của 4 cờ; er_visit không tính
    assert s["serious_pct"] == pytest.approx(100 * s["serious_reports"] / s["reports"])
    # lọc theo cờ death: mọi báo cáo còn lại đều nghiêm trọng
    d = assert_envelope(doctor_client.get("/explore/summary", params={"outcome": "death"}).json())
    assert (
        d["reports"]
        and d["serious_reports"] == d["reports"]
        and d["serious_pct"] == pytest.approx(100.0)
    )


def test_summary_symptom_filters_cohort(doctor_client, has_vaers):
    need_vaers(has_vaers)
    all_ = assert_envelope(doctor_client.get("/explore/summary").json())
    sym = assert_envelope(
        doctor_client.get("/explore/summary", params={"symptom": "Headache"}).json()
    )
    assert 0 < sym["reports"] < all_["reports"]
    trend = assert_envelope(
        doctor_client.get("/explore/trend", params={"symptom": "Headache"}).json()
    )
    assert sym["reports"] == trend["total"]


# ---- warm-up ----


def test_warmup_populates_cache_for_page_requests(doctor_client, has_vaers, monkeypatch):
    need_vaers(has_vaers)
    cache.clear()
    with engine.connect() as conn:
        n = warmup.warm_defaults(conn)
    assert n == 9 and cache.size() >= 9

    per = assert_envelope(doctor_client.get("/explore/period").json())["current"]
    rng = {"recv_from": per["start"], "recv_to": per["end"]}

    # từ giờ mọi truy vấn nặng bị cấm: request mặc định của trang phải trúng cache
    def boom(*a, **k):
        raise AssertionError("request mặc định phải trúng cache warm-up")

    for name in ("_summary", "_trend", "_a1", "_a9", "_a10", "_a11", "_a12"):
        monkeypatch.setattr(ex, name, boom)
    get = doctor_client.get
    for path, extra in (
        ("/explore/summary", {}),
        ("/explore/trend", {}),
        ("/explore/symptom-frequency", {"top_n": 10}),
        ("/explore/onset", {}),
        ("/explore/outcomes", {"top_n": 10}),
        ("/explore/cooccurrence", {"top_n": 10, "metric": "count"}),
        ("/explore/cooccurrence", {"top_n": 10, "metric": "lift"}),
        ("/explore/by-group", {"x": "age_group", "y": "sex", "top_n": 10}),
    ):
        r = get(path, params={**rng, **extra})
        assert r.status_code == 200, (path, r.text[:200])


def test_warmup_without_data_returns_zero_or_runs(has_vaers):
    with engine.connect() as conn:
        n = warmup.warm_defaults(conn)
    assert n == (9 if has_vaers else 0)


# ---- single-flight ----


def test_cache_single_flight_computes_once():
    cache.clear()
    calls: list[int] = []

    def slow():
        calls.append(1)
        time.sleep(0.3)
        return "ok"

    results: list[str] = []
    threads = [
        threading.Thread(target=lambda: results.append(cache.cached("sf", {"a": 1}, None, slow)))
        for _ in range(4)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results == ["ok"] * 4 and len(calls) == 1


def test_cache_failure_does_not_poison_key():
    cache.clear()

    def bad():
        raise RuntimeError("x")

    with pytest.raises(RuntimeError):
        cache.cached("fail", {}, None, bad)
    assert cache.cached("fail", {}, None, lambda: 7) == 7
