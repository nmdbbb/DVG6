"""Test endpoint /dimensions và /explore trên database thật.

CI chỉ chạy source_demo (mart rỗng): assertion cấu trúc luôn chạy, assertion cần dữ liệu VAERS thì skip.
"""

from datetime import datetime

import pytest
from sqlalchemy import text

from api import cache
from api.deps import engine
from api.routers import explore as ex
from api.services.query import Filters
from api.tests.conftest import assert_envelope


@pytest.fixture(scope="module")
def has_vaers() -> bool:
    with engine.connect() as conn:
        return conn.execute(text("select exists (select 1 from analytics.mart_report)")).scalar()


def need_vaers(has_vaers: bool) -> None:
    if not has_vaers:
        pytest.skip("analytics.mart_report rỗng (chưa nạp VAERS)")


# ---- chung ----

ENDPOINTS = (
    "/explore/trend",
    "/explore/symptom-frequency",
    "/explore/onset",
    "/explore/outcomes",
    "/explore/cooccurrence",
    "/explore/by-group",
)


def test_explore_requires_login(client):
    assert client.get("/dimensions/sex").status_code == 401
    for path in ENDPOINTS:
        assert client.get(path).status_code == 401, path


def test_doctor_and_admin_can_call(doctor_client, admin_client):
    for c in (doctor_client, admin_client):
        assert c.get("/dimensions/sex").status_code == 200
        for path in ENDPOINTS:
            assert c.get(path).status_code == 200, path


def test_invalid_params_return_422(doctor_client):
    get = doctor_client.get
    assert get("/dimensions/nope").status_code == 422
    assert get("/dimensions/symptom", params={"limit": 0}).status_code == 422
    assert get("/explore/symptom-frequency", params={"top_n": 0}).status_code == 422
    assert get("/explore/symptom-frequency", params={"outcome": "x"}).status_code == 422
    assert get("/explore/symptom-frequency", params={"recv_from": "bad"}).status_code == 422
    assert get("/explore/cooccurrence", params={"top_n": 1}).status_code == 422
    assert get("/explore/cooccurrence", params={"metric": "x"}).status_code == 422
    assert get("/explore/by-group", params={"x": "sex", "y": "sex"}).status_code == 422
    assert get("/explore/by-group", params={"x": "state"}).status_code == 422
    assert get("/explore/outcomes", params={"top_n": 0}).status_code == 422
    assert (
        get("/explore/outcomes", params={"onset_min_days": 5, "onset_max_days": 1}).status_code
        == 422
    )
    assert get("/explore/trend", params={"recv_to": "nope"}).status_code == 422
    r = get(
        "/explore/symptom-frequency", params={"recv_from": "2021-06-01", "recv_to": "2021-01-01"}
    )
    assert r.status_code == 422


# ---- /dimensions/{dim} ----


def test_dimensions_envelope_and_unknown_kept(doctor_client, has_vaers):
    data = assert_envelope(doctor_client.get("/dimensions/sex").json())
    for row in data:
        assert set(row) == {"value", "label", "n_reports"}
    need_vaers(has_vaers)
    assert {"F", "M"} <= {r["value"] for r in data}
    assert "UNKNOWN / UNSPECIFIED" in {r["value"] for r in data}
    ages = assert_envelope(doctor_client.get("/dimensions/age_group").json())
    assert "UNKNOWN" in {r["value"] for r in ages}


def test_dimensions_symptom_search_and_limit(doctor_client, has_vaers):
    need_vaers(has_vaers)
    top = assert_envelope(doctor_client.get("/dimensions/symptom", params={"limit": 5}).json())
    assert len(top) == 5
    counts = [r["n_reports"] for r in top]
    assert counts == sorted(counts, reverse=True)
    found = assert_envelope(
        doctor_client.get("/dimensions/symptom", params={"q": "HEADACHE", "limit": 50}).json()
    )
    assert found and all("headache" in r["value"].lower() for r in found)


# ---- /explore/trend ----


def test_trend_structure(doctor_client, has_vaers):
    body = doctor_client.get("/explore/trend").json()
    data = body["data"]
    assert set(data) == {
        "current", "previous", "total", "previous_total", "delta", "delta_pct",
        "all_reports", "previous_all_reports", "series",
    }  # fmt: skip
    assert body["meta"]["row_count"] == len(data["series"])
    if not has_vaers:
        assert data["series"] == [] and data["delta_pct"] is None
        return
    cur = [p for p in data["series"] if p["period"] == "current"]
    prev = [p for p in data["series"] if p["period"] == "previous"]
    assert sum(p["n_reports"] for p in cur) == data["total"]
    assert sum(p["n_reports"] for p in prev) == data["previous_total"]
    assert data["delta"] == data["total"] - data["previous_total"]
    assert len(cur) == len(prev) == 6  # mặc định: 6 tháng đủ gần nhất và 6 tháng liền trước
    assert [p["month_index"] for p in cur] == list(range(6))
    assert all(not p["is_partial"] for p in cur + prev)
    if data["previous_total"]:
        expected = 100 * data["delta"] / data["previous_total"]
        assert data["delta_pct"] == pytest.approx(expected, abs=0.001)


def test_trend_custom_range_and_null_delta(doctor_client, has_vaers):
    need_vaers(has_vaers)
    # kỳ trước (2020-10..12) không có dữ liệu -> delta_pct null
    params = {"recv_from": "2021-01-01", "recv_to": "2021-03-31"}
    d = assert_envelope(doctor_client.get("/explore/trend", params=params).json())
    assert d["current"] == {"start": "2021-01-01", "end": "2021-03-31"}
    assert d["previous"] == {"start": "2020-10-01", "end": "2020-12-31"}
    assert d["previous_total"] == 0 and d["delta_pct"] is None
    # kỳ lẻ: cắt giữa tháng -> is_partial, kỳ trước dài bằng số ngày
    params = {"recv_from": "2021-03-15", "recv_to": "2021-04-14", "sex": "F"}
    d = assert_envelope(doctor_client.get("/explore/trend", params=params).json())
    assert d["previous"] == {"start": "2021-02-12", "end": "2021-03-14"}
    assert all(p["is_partial"] for p in d["series"])
    assert d["total"] <= d["all_reports"]


def test_trend_symptom_filters_cohort(doctor_client, has_vaers):
    need_vaers(has_vaers)
    all_ = assert_envelope(doctor_client.get("/explore/trend").json())
    sym = assert_envelope(
        doctor_client.get("/explore/trend", params={"symptom": "Headache"}).json()
    )
    assert 0 < sym["total"] < all_["total"]
    assert sym["all_reports"] == all_["all_reports"]


# ---- A1: /explore/symptom-frequency ----


def test_symptom_frequency_shape_and_denominators(doctor_client, has_vaers):
    data = assert_envelope(doctor_client.get("/explore/symptom-frequency").json())
    for row in data:
        assert set(row) == {"symptom", "manufacturer", "n_reports", "denominator", "pct"}
    need_vaers(has_vaers)
    assert data
    assert {r["manufacturer"] for r in data} <= {"PFIZER-BIONTECH", "MODERNA", "JANSSEN"}
    assert len({r["symptom"] for r in data}) == 10
    for r in data:
        assert 0 < r["n_reports"] <= r["denominator"]
        assert r["pct"] == pytest.approx(100 * r["n_reports"] / r["denominator"], abs=0.001)
    by_maker: dict[str, set[int]] = {}
    for r in data:
        by_maker.setdefault(r["manufacturer"], set()).add(r["denominator"])
    assert all(
        len(v) == 1 for v in by_maker.values()
    )  # mẫu số của một hãng giống nhau ở mọi triệu chứng


def test_symptom_frequency_filters(doctor_client, has_vaers):
    need_vaers(has_vaers)
    get = doctor_client.get
    base = assert_envelope(get("/explore/symptom-frequency").json())
    first = base[0]["symptom"]
    one = assert_envelope(
        get(
            "/explore/symptom-frequency", params={"symptom": first, "manufacturer": "MODERNA"}
        ).json()
    )
    assert [(r["symptom"], r["manufacturer"]) for r in one] == [(first, "MODERNA")]
    moderna_total = next(r for r in base if r["manufacturer"] == "MODERNA")["denominator"]
    assert one[0]["denominator"] == moderna_total  # symptom chỉ chọn hiển thị, mẫu số không đổi
    params = {"recv_from": "2021-07-01", "recv_to": "2021-12-31", "sex": "F", "top_n": 3}
    sub = assert_envelope(get("/explore/symptom-frequency", params=params).json())
    assert len({r["symptom"] for r in sub}) <= 3
    assert all(r["denominator"] < moderna_total for r in sub if r["manufacturer"] == "MODERNA")
    assert get("/explore/symptom-frequency", params={"age_group": "UNKNOWN"}).status_code == 200


# ---- A9: /explore/onset ----


def test_onset(doctor_client, has_vaers):
    data = assert_envelope(doctor_client.get("/explore/onset").json())
    assert set(data) == {"cohort_reports", "valid_onset_reports", "top", "selected", "histogram"}
    assert data["histogram"] is None
    need_vaers(has_vaers)
    assert 0 < data["valid_onset_reports"] <= data["cohort_reports"]
    assert 1 <= len(data["top"]) <= 5
    for t in data["top"]:
        assert (
            0 <= t["min_days"] <= t["q1_days"] <= t["median_days"] <= t["q3_days"] <= t["max_days"]
        )
        buckets = (
            t["reports_0_1_day"]
            + t["reports_2_7_days"]
            + t["reports_8_30_days"]
            + t["reports_over_30_days"]
        )
        assert buckets == t["report_count"]
    counts = [t["report_count"] for t in data["top"]]
    assert counts == sorted(counts, reverse=True)


def test_onset_selected_symptom_histogram(doctor_client, has_vaers):
    need_vaers(has_vaers)
    base = assert_envelope(doctor_client.get("/explore/onset").json())
    sym = base["top"][0]["symptom"]
    d = assert_envelope(doctor_client.get("/explore/onset", params={"symptom": sym}).json())
    assert d["selected"]["symptom"] == sym
    assert sum(b["n_reports"] for b in d["histogram"]) == d["selected"]["report_count"]
    assert d["top"] == base["top"]  # symptom chỉ chọn hiển thị, top 5 không đổi
    none = assert_envelope(
        doctor_client.get("/explore/onset", params={"symptom": "no such symptom"}).json()
    )
    assert none["selected"] is None and none["histogram"] == []


# ---- A10: /explore/outcomes ----


def test_outcomes(doctor_client, has_vaers):
    data = assert_envelope(doctor_client.get("/explore/outcomes").json())
    for c in data:
        assert set(c) == {"symptom", "symptom_rank", "outcome", "n_reports", "denominator", "pct"}
    need_vaers(has_vaers)
    assert len({c["symptom"] for c in data}) == 10 and len(data) == 50
    for c in data:
        assert 0 <= c["n_reports"] <= c["denominator"]
        assert c["pct"] == pytest.approx(100 * c["n_reports"] / c["denominator"], abs=1e-6)
    first = [c["outcome"] for c in data[:5]]
    assert first == ["hospitalized", "er_visit", "life_threatening", "disability", "death"]


def test_outcomes_filters(doctor_client, has_vaers):
    need_vaers(has_vaers)
    get = doctor_client.get
    one = assert_envelope(
        get("/explore/outcomes", params={"symptom": "Headache", "sex": "F"}).json()
    )
    assert {c["symptom"] for c in one} == {"Headache"} and len(one) == 5
    died = assert_envelope(get("/explore/outcomes", params={"outcome": "death", "top_n": 3}).json())
    assert all(
        c["pct"] == 100.0 for c in died if c["outcome"] == "death"
    )  # cohort chỉ gồm báo cáo tử vong
    ranged = assert_envelope(
        get("/explore/outcomes", params={"onset_min_days": 0, "onset_max_days": 1}).json()
    )
    assert ranged


# ---- A11: /explore/cooccurrence ----


def test_cooccurrence(doctor_client, has_vaers):
    d = assert_envelope(doctor_client.get("/explore/cooccurrence", params={"top_n": 5}).json())
    assert set(d) == {"metric", "total_reports", "symptoms", "cells"}
    need_vaers(has_vaers)
    assert len(d["symptoms"]) == 5 and len(d["cells"]) == 25
    n = {s["symptom"]: s["n_reports"] for s in d["symptoms"]}
    cell = {(c["x"], c["y"]): c for c in d["cells"]}
    for (x, y), c in cell.items():
        assert c["co_reports"] == cell[(y, x)]["co_reports"]  # đối xứng
        if x == y:
            assert c["co_reports"] == n[x] and c["lift"] is None
        else:
            assert c["co_reports"] <= min(n[x], n[y])
            assert c["support"] == pytest.approx(c["co_reports"] / d["total_reports"])
    lift = assert_envelope(
        doctor_client.get("/explore/cooccurrence", params={"top_n": 5, "metric": "lift"}).json()
    )
    assert all(c["value"] is None for c in lift["cells"] if c["x"] == c["y"])


def test_cooccurrence_symptom_selects_cells(doctor_client, has_vaers):
    need_vaers(has_vaers)
    get = doctor_client.get
    base = assert_envelope(get("/explore/cooccurrence", params={"top_n": 5}).json())
    sym = base["symptoms"][0]["symptom"]
    d = assert_envelope(get("/explore/cooccurrence", params={"top_n": 5, "symptom": sym}).json())
    assert d["total_reports"] == base["total_reports"]  # mẫu số không đổi
    assert d["cells"] and all(sym in (c["x"], c["y"]) for c in d["cells"])


# ---- A12: /explore/by-group ----


def test_by_group(doctor_client, has_vaers):
    data = assert_envelope(doctor_client.get("/explore/by-group").json())
    for c in data:
        assert set(c) == {
            "group_x",
            "group_y",
            "symptom",
            "group_reports",
            "symptom_reports",
            "pct",
        }
    need_vaers(has_vaers)
    assert len({c["symptom"] for c in data}) == 10
    for c in data:
        assert c["symptom_reports"] <= c["group_reports"]
        if c["group_reports"]:
            assert c["pct"] == pytest.approx(
                100 * c["symptom_reports"] / c["group_reports"], abs=1e-6
            )
    assert "UNKNOWN / UNSPECIFIED" in {c["group_y"] for c in data}  # UNKNOWN vẫn chọn được
    size: dict[tuple, set] = {}
    for c in data:
        size.setdefault((c["group_x"], c["group_y"]), set()).add(c["group_reports"])
    assert all(len(v) == 1 for v in size.values())  # mẫu số của nhóm giống nhau ở mọi triệu chứng


def test_by_group_dims_and_symptom(doctor_client, has_vaers):
    need_vaers(has_vaers)
    params = {"x": "manufacturer", "y": "dose_series", "symptom": "Headache", "sex": "F"}
    d = assert_envelope(doctor_client.get("/explore/by-group", params=params).json())
    assert {c["symptom"] for c in d} == {"Headache"}
    assert {c["group_x"] for c in d} <= {
        "PFIZER-BIONTECH",
        "MODERNA",
        "JANSSEN",
        "OTHER",
        "UNKNOWN",
    }


# ---- đường nhanh (bảng tính sẵn) khớp đường tính trực tiếp ----


@pytest.fixture()
def conn():
    with engine.connect() as c:
        yield c


def test_fast_path_matches_live_a1(conn, has_vaers):
    need_vaers(has_vaers)
    for n in (3, 10):
        assert ex._a1(conn, Filters(), n, fast=True) == ex._a1(conn, Filters(), n, fast=False)


def test_fast_path_matches_live_a9(conn, has_vaers):
    need_vaers(has_vaers)
    fast = ex._a9(conn, Filters(), fast=True)
    live = ex._a9(conn, Filters(), fast=False)
    assert len(fast["top"]) == len(live["top"]) > 0
    for a, b in zip(fast["top"], live["top"], strict=True):
        for k, v in b.items():
            assert float(a[k]) == pytest.approx(float(v)) if k != "symptom" else a[k] == v


def test_fast_path_matches_live_a10(conn, has_vaers):
    need_vaers(has_vaers)
    fast = ex._a10(conn, Filters(), 10, None, None, fast=True)
    live = ex._a10(conn, Filters(), 10, None, None, fast=False)
    assert len(fast) == len(live) == 50
    for a, b in zip(fast, live, strict=True):
        keys = ("symptom", "outcome", "n_reports", "denominator")
        assert [a[k] for k in keys] == [b[k] for k in keys]
        assert float(a["pct"]) == pytest.approx(float(b["pct"]), abs=1e-9)


def test_fast_path_matches_live_a11(conn, has_vaers):
    need_vaers(has_vaers)
    fast = ex._a11(conn, Filters(), 8, "lift", fast=True)
    live = ex._a11(conn, Filters(), 8, "lift", fast=False)
    assert fast["total_reports"] == live["total_reports"] and fast["symptoms"] == live["symptoms"]
    for a, b in zip(fast["cells"], live["cells"], strict=True):
        assert (a["x"], a["y"], a["co_reports"]) == (b["x"], b["y"], b["co_reports"])
        if a["lift"] is None:
            assert b["lift"] is None
        else:
            assert a["lift"] == pytest.approx(b["lift"])


@pytest.mark.parametrize(
    "x,y", [("age_group", "sex"), ("product", "dose_series"), ("manufacturer", "report_year")]
)
def test_fast_path_matches_live_a12(conn, has_vaers, x, y):
    need_vaers(has_vaers)
    fast = ex._a12(conn, Filters(), x, y, 5, fast=True)
    live = ex._a12(conn, Filters(), x, y, 5, fast=False)
    assert len(fast) == len(live) > 0
    keys = ("group_x", "group_y", "symptom", "group_reports", "symptom_reports")
    for a, b in zip(fast, live, strict=True):
        assert [a[k] for k in keys] == [b[k] for k in keys]
        assert float(a["pct"]) == pytest.approx(float(b["pct"]), abs=1e-9)


# ---- cache ----


def test_cache_key_changes_with_as_of_and_ignores_none():
    t1, t2 = datetime(2026, 1, 1), datetime(2026, 1, 2)
    base = cache.make_key("a1", {"top_n": 10, "sex": None}, t1)
    assert base == cache.make_key("a1", {"top_n": 10}, t1)
    assert base != cache.make_key("a1", {"top_n": 10}, t2)  # batch mới -> khóa mới
    assert base != cache.make_key("a1", {"top_n": 11}, t1)


def test_cache_hits_until_as_of_changes():
    cache.clear()
    calls: list[int] = []
    t1, t2 = datetime(2026, 1, 1), datetime(2026, 1, 2)

    def compute():
        calls.append(1)
        return len(calls)

    assert cache.cached("x", {"p": 1}, t1, compute) == 1
    assert cache.cached("x", {"p": 1}, t1, compute) == 1
    assert cache.cached("x", {"p": 1}, t2, compute) == 2
    assert len(calls) == 2
