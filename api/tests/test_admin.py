"""Test /admin/* trên database thật.

CI chỉ chạy source_demo (mart VAERS rỗng): assertion cấu trúc luôn chạy, assertion cần báo cáo VAERS thì skip.
"""

import polars as pl
import psycopg
import pytest
from sqlalchemy import text

from api import load_analysis_results as loader
from api.deps import engine
from api.tests.conftest import ADMIN, assert_envelope
from common.db import connect, conninfo

# Hai kỳ cố định (không chồng nhau) để chạy được cả khi mart rỗng.
WINDOW = {
    "from": "2021-07-01",
    "to": "2021-12-31",
    "prev_from": "2021-01-01",
    "prev_to": "2021-06-30",
}
MODEL = "pytest-admin-model"
RETIRED = "pytest-admin-retired"
SECOND = "pytest-admin-second"


@pytest.fixture(scope="module")
def has_vaers() -> bool:
    with engine.connect() as conn:
        return conn.execute(text("select exists (select 1 from analytics.mart_report)")).scalar()


def need_vaers(has_vaers: bool) -> None:
    if not has_vaers:
        pytest.skip("analytics.mart_report rỗng (chưa nạp VAERS)")


# ---- quyền truy cập: mọi endpoint chỉ cho admin ----

GETS = [
    ("/admin/summary", {}),
    ("/admin/batches", {}),
    ("/admin/changes", WINDOW),
    ("/admin/changes/contributors", {**WINDOW, "part": "x"}),
    ("/admin/model/shift", {}),
    ("/admin/model/registry", {}),
    ("/admin/model/decisions", {}),
]


@pytest.mark.parametrize(("path", "params"), GETS)
def test_get_access(client, doctor_client, admin_client, path, params):
    assert client.get(path, params=params).status_code == 401
    assert doctor_client.get(path, params=params).status_code == 403
    r = admin_client.get(path, params=params)
    assert r.status_code == 200, r.text
    assert_envelope(r.json())


def test_post_decision_access(client, doctor_client):
    body = {"model_version": MODEL, "action": "approve"}
    assert client.post("/admin/model/decision", json=body).status_code == 401
    assert doctor_client.post("/admin/model/decision", json=body).status_code == 403


def test_batch_detail_access(client, doctor_client):
    path = "/admin/batches/00000000-0000-0000-0000-000000000000"
    assert client.get(path).status_code == 401
    assert doctor_client.get(path).status_code == 403


# ---- summary ----


def test_summary_structure(admin_client):
    d = assert_envelope(admin_client.get("/admin/summary").json())
    assert {"latest_batch", "quality", "reports", "model"} <= set(d)
    assert d["latest_batch"] is not None, "Cần ít nhất một lô nạp (make ingest)"
    assert d["quality"] is None or d["quality"]["passed"] == (d["quality"]["n_error_failed"] == 0)
    assert d["model"]["shift_alerts"] >= 0


def test_summary_report_flow_adds_up(admin_client, has_vaers):
    need_vaers(has_vaers)
    f = assert_envelope(admin_client.get("/admin/summary").json())["reports"]
    if f["raw_rows"] is None or f["out_of_scope"] is None:
        pytest.skip("chưa profile raw.vaers_data hoặc profile cũ hơn transform")
    assert f["core_reports"] > 0 and f["deduplicated"] >= 0
    assert f["raw_rows"] == f["core_reports"] + f["deduplicated"] + f["out_of_scope"]
    total = f["pct_core"] + f["pct_deduplicated"] + f["pct_out_of_scope"]
    assert total == pytest.approx(100)


# ---- batches ----


def test_batches(admin_client):
    data = assert_envelope(admin_client.get("/admin/batches", params={"limit": 5}).json())
    assert 1 <= len(data) <= 5
    for b in data:
        if b["rows_fetched"] is not None and b["row_count"] is not None:
            assert b["new_rows"] == b["row_count"]
            assert b["duplicates_skipped"] == max(b["rows_fetched"] - b["row_count"], 0)
    started = [b["started_at"] for b in data]
    assert started == sorted(started, reverse=True)
    assert admin_client.get("/admin/batches", params={"limit": 0}).status_code == 422


def test_batches_reloaded_at_only_on_failed(admin_client):
    data = assert_envelope(admin_client.get("/admin/batches", params={"limit": 100}).json())
    for b in data:
        assert "reloaded_at" in b
        if b["status"] != "failed":
            assert b["reloaded_at"] is None
        elif b["reloaded_at"] is not None:
            later = [
                x
                for x in data
                if x["source_name"] == b["source_name"]
                and x["status"] == "success"
                and x["started_at"] > b["started_at"]
            ]
            assert later, "reloaded_at có nhưng không có lô thành công nào sau lô thất bại"


def test_batch_detail(admin_client):
    first = assert_envelope(admin_client.get("/admin/batches", params={"limit": 1}).json())[0]
    d = assert_envelope(admin_client.get(f"/admin/batches/{first['batch_id']}").json())
    assert d["batch_id"] == first["batch_id"]
    assert d["reports_in_mart"] >= 0 and d["duplicates_in_mart"] >= 0
    assert isinstance(d["quality_checks"], list)
    assert admin_client.get("/admin/batches/not-a-uuid").status_code == 422
    missing = admin_client.get("/admin/batches/00000000-0000-0000-0000-000000000000")
    assert missing.status_code == 404


# ---- changes: các phần luôn cộng đúng bằng delta ----


def changes(client, **extra):
    r = client.get("/admin/changes", params={**WINDOW, **extra})
    assert r.status_code == 200, r.text
    return assert_envelope(r.json())


@pytest.mark.parametrize(
    "extra",
    [
        {},
        {"by": "sex"},
        {"view": "source"},
        {"view": "source", "symptom": "Headache"},
        {"by": "sex", "symptom": "Headache"},
    ],
)
def test_changes_parts_sum_to_delta(admin_client, extra):
    d = changes(admin_client, **extra)
    assert d["delta"] == d["current"]["n"] - d["previous"]["n"]
    assert sum(p["delta"] for p in d["parts"]) == d["delta"]
    assert d["complete"] == (not d["incomplete_reasons"])
    assert d["complete"] == all(p["kind"] != "unexplained" for p in d["parts"])
    assert d["scope_note"]
    if d["previous"]["n"] == 0:
        assert d["delta_pct"] is None


def test_changes_validation(admin_client):
    bad = {**WINDOW, "from": "2021-12-31", "to": "2021-07-01"}
    assert admin_client.get("/admin/changes", params=bad).status_code == 422
    assert (
        admin_client.get("/admin/changes", params={**WINDOW, "by": "manufacturer"}).status_code
        == 422
    )
    assert admin_client.get("/admin/changes", params={**WINDOW, "view": "x"}).status_code == 422
    assert admin_client.get("/admin/changes", params={"from": "2021-01-01"}).status_code == 422


def test_changes_drivers(admin_client, has_vaers):
    need_vaers(has_vaers)
    for by in ("age_group", "sex"):
        d = changes(admin_client, by=by)
        assert d["view"] == "drivers" and d["by"] == by and d["complete"] is True
        assert d["delta"] != 0 or d["current"]["n"] == 0
        assert all(p["kind"] == "group" for p in d["parts"])
        mags = [abs(p["delta"]) for p in d["parts"]]
        assert mags == sorted(mags, reverse=True)
        assert len({p["key"] for p in d["parts"]}) == len(d["parts"])
        assert sum(p["current"] for p in d["parts"]) == d["current"]["n"]
        assert sum(p["previous"] for p in d["parts"]) == d["previous"]["n"]


def test_changes_source_view(admin_client, has_vaers):
    need_vaers(has_vaers)
    d = changes(admin_client, view="source")
    assert d["by"] is None and d["complete"] is True
    kinds = [p["kind"] for p in d["parts"]]
    assert "dedup" in kinds and set(kinds) <= {"batch", "dedup"}
    batches = [p for p in d["parts"] if p["kind"] == "batch"]
    assert batches and all(p["source_name"] for p in batches)
    dedup = next(p for p in d["parts"] if p["kind"] == "dedup")
    assert dedup["delta"] == -(dedup["current"] - dedup["previous"])


def test_changes_symptom_filter_narrows(admin_client, has_vaers):
    need_vaers(has_vaers)
    everything = changes(admin_client)
    one = changes(admin_client, symptom="Headache")
    assert 0 < one["current"]["n"] < everything["current"]["n"]
    assert one["symptom"] == "Headache"


def contributors(client, **extra):
    r = client.get("/admin/changes/contributors", params={**WINDOW, **extra})
    assert r.status_code == 200, r.text
    return assert_envelope(r.json())


def test_contributors_empty_structure(admin_client):
    d = contributors(admin_client, part="UNKNOWN")
    assert {"total", "limit", "offset", "items"} <= set(d)
    assert d["total"] >= len(d["items"])
    assert contributors(admin_client, view="source", part="unexplained")["items"] == []


def test_contributors_match_parts_both_views(admin_client, has_vaers):
    need_vaers(has_vaers)
    drivers = changes(admin_client)
    part = next(p for p in drivers["parts"] if p["current"] + p["previous"] > 0)
    c = contributors(admin_client, part=part["key"], limit=5)
    assert c["total"] == part["current"] + part["previous"]
    assert len(c["items"]) == min(5, c["total"])
    assert all(i["kind"] == "report" and i["group"] == part["key"] for i in c["items"])
    assert all(i["period"] in ("current", "previous") for i in c["items"])

    source = changes(admin_client, view="source")
    for p in source["parts"]:
        total = contributors(admin_client, view="source", part=p["key"], limit=1)["total"]
        assert total == p["current"] + p["previous"], p["key"]
    dedup = contributors(admin_client, view="source", part="dedup", limit=3)
    assert all(i["kind"] == "duplicate_removed" and i["kept_report_key"] for i in dedup["items"])


def test_contributors_paginate_without_overlap(admin_client, has_vaers):
    need_vaers(has_vaers)
    part = changes(admin_client)["parts"][0]["key"]
    one = contributors(admin_client, part=part, limit=4, offset=0)
    two = contributors(admin_client, part=part, limit=4, offset=4)
    keys = [i["report_key"] for i in one["items"] + two["items"]]
    assert len(keys) == len(set(keys))
    assert (
        admin_client.get(
            "/admin/changes/contributors", params={**WINDOW, "part": part, "limit": 501}
        ).status_code
        == 422
    )


# ---- mô hình: nạp mô hình tạm bằng bộ nạp thật rồi dọn ----


@pytest.fixture
def temp_models(tmp_path):
    pl.DataFrame(
        {
            "model_version": [MODEL, RETIRED, SECOND],
            "status": ["candidate", "retired", "candidate"],
            "target": ["pytest"] * 3,
            "trained_at": ["2000-01-01T00:00:00Z"] * 3,
            "train_window": ["2000-01-01..2000-01-31"] * 3,
        }
    ).write_csv(tmp_path / "model_registry.csv")
    pl.DataFrame(
        {
            "model_version": [MODEL, MODEL],
            "metric_name": ["pr_auc", "f1"],
            "metric_value": [0.5, 0.4],
            "n": [100, 100],
            "threshold": [None, 0.3],
            "eval_window": ["2000-02-01..2000-02-28"] * 2,
        }
    ).write_csv(tmp_path / "model_metrics.csv")
    pl.DataFrame(
        {
            "model_version": [MODEL, MODEL],
            "feature": ["age_group", "sex"],
            "psi": [0.31, 0.02],
            "unknown_rate": [0.1, None],
            "n_baseline": [1000, 1000],
            "n_current": [500, 500],
            "baseline_window": ["2000-01-01..2000-01-31"] * 2,
            "current_window": ["2000-02-01..2000-02-28"] * 2,
            "alert": [True, False],
        }
    ).write_csv(tmp_path / "model_shift.csv")
    assert loader.run(tmp_path) == 0
    yield
    with connect("admin", autocommit=True) as conn:
        conn.execute("delete from ops.model_decision where model_version like 'pytest-admin-%'")
        conn.execute(
            "delete from analytics.model_registry where model_version like 'pytest-admin-%'"
        )


def test_model_shift_reads_alert_from_data(admin_client, temp_models):
    rows = assert_envelope(
        admin_client.get("/admin/model/shift", params={"model_version": MODEL}).json()
    )
    assert [r["feature"] for r in rows] == ["age_group", "sex"]  # PSI giảm dần
    assert [r["alert"] for r in rows] == [True, False]
    other = assert_envelope(
        admin_client.get("/admin/model/shift", params={"model_version": "none"}).json()
    )
    assert other == []


def test_registry_lists_candidates_with_metrics(admin_client, temp_models):
    rows = assert_envelope(admin_client.get("/admin/model/registry").json())
    mine = next(r for r in rows if r["model_version"] == MODEL)
    assert mine["status"] == "candidate" and mine["decision"] is None
    assert {m["metric_name"] for m in mine["metrics"]} == {"pr_auc", "f1"}


def test_decision_validation(admin_client, temp_models):
    post = admin_client.post
    assert (
        post(
            "/admin/model/decision", json={"model_version": MODEL, "action": "promote"}
        ).status_code
        == 422
    )
    assert post("/admin/model/decision", json={"action": "approve"}).status_code == 422
    assert (
        post(
            "/admin/model/decision",
            json={"model_version": "pytest-admin-none", "action": "approve"},
        ).status_code
        == 404
    )
    retired = post("/admin/model/decision", json={"model_version": RETIRED, "action": "approve"})
    assert retired.status_code == 409 and "candidate" in retired.json()["detail"]


def test_decision_records_only_and_is_final(admin_client, temp_models):
    r = admin_client.post(
        "/admin/model/decision",
        json={"model_version": MODEL, "action": "approve", "note": "  ổn  "},
    )
    assert r.status_code == 201, r.text
    d = assert_envelope(r.json())
    assert d["decided_by"] == ADMIN["username"] and d["action"] == "approve" and d["note"] == "ổn"
    # chỉ ghi lại: mô hình vẫn là candidate, không có mô hình nào bị promote
    reg = assert_envelope(admin_client.get("/admin/model/registry").json())
    mine = next(x for x in reg if x["model_version"] == MODEL)
    assert mine["status"] == "candidate" and mine["decision"]["decision_id"] == d["decision_id"]
    history = assert_envelope(admin_client.get("/admin/model/decisions").json())
    assert any(h["decision_id"] == d["decision_id"] for h in history)
    again = admin_client.post(
        "/admin/model/decision", json={"model_version": MODEL, "action": "reject"}
    )
    assert again.status_code == 409


def test_decision_on_read_only_database_gives_clear_vietnamese_error(admin_client, temp_models):
    def set_read_only(on: bool):
        with connect("admin", autocommit=True) as conn:
            if on:
                conn.execute("alter role api_reader set default_transaction_read_only = on")
            else:
                conn.execute("alter role api_reader reset default_transaction_read_only")
        engine.dispose()  # kết nối mới mới nhận cấu hình role

    set_read_only(True)
    try:
        r = admin_client.post(
            "/admin/model/decision", json={"model_version": SECOND, "action": "reject"}
        )
        assert r.status_code == 503
        assert "chỉ đọc" in r.json()["detail"]
        # các endpoint đọc vẫn chạy
        assert admin_client.get("/admin/model/decisions").status_code == 200
    finally:
        set_read_only(False)
    with connect("admin") as conn:
        n = conn.execute(
            "select count(*) from ops.model_decision where model_version = %s", (SECOND,)
        ).fetchone()[0]
    assert n == 0


def test_api_reader_cannot_alter_decisions():
    with psycopg.connect(conninfo("api_reader")) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("update ops.model_decision set note = 'x'")
    with psycopg.connect(conninfo("api_reader")) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("delete from ops.model_decision")
