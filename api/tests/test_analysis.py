"""Test /analysis/* và bộ nạp api.load_analysis_results trên database thật.

CI chỉ chạy source_demo (bảng kết quả rỗng): assertion cấu trúc luôn chạy, assertion cần kết quả thì skip.
"""

import json
from pathlib import Path

import polars as pl
import pytest
from sqlalchemy import text

from api import load_analysis_results as loader
from api.deps import engine
from api.tests.conftest import assert_envelope
from common.db import connect

ENDPOINTS = ("/analysis/association", "/analysis/rules", "/analysis/model")
TEST_VERSION = "pytest-analysis-0"
TEST_MODEL = "pytest-model-0"


def count(table: str) -> int:
    with engine.connect() as conn:
        return conn.execute(text(f"select count(*) from analytics.{table}")).scalar()  # noqa: S608


@pytest.mark.parametrize("path", ENDPOINTS)
def test_requires_login(client, path):
    assert client.get(path).status_code == 401


@pytest.mark.parametrize("path", ENDPOINTS)
def test_doctor_and_admin_can_read(doctor_client, admin_client, path):
    for c in (doctor_client, admin_client):
        r = c.get(path)
        assert r.status_code == 200, r.text
        assert_envelope(r.json())


def test_association(doctor_client):
    r = doctor_client.get("/analysis/association")
    data = assert_envelope(r.json())
    if not data:
        assert r.json()["meta"]["as_of"] is None
        pytest.skip("analytics.analysis_association rỗng (chưa nạp kết quả A3)")
    assert r.json()["meta"]["as_of"] is not None
    assert len({row["analysis_version"] for row in data}) == 1
    for row in data:
        assert 0 <= row["p_value"] <= 1
        assert row["df"] >= 1 and row["n"] > 0
        assert row["cramers_v"] is None or 0 <= row["cramers_v"] <= 1


def test_rules_filters_and_validation(doctor_client):
    r = doctor_client.get("/analysis/rules", params={"limit": 5})
    data = assert_envelope(r.json())
    assert len(data) <= 5
    assert doctor_client.get("/analysis/rules", params={"limit": 0}).status_code == 422
    assert doctor_client.get("/analysis/rules", params={"limit": 501}).status_code == 422
    assert doctor_client.get("/analysis/rules", params={"min_support": 2}).status_code == 422
    assert doctor_client.get("/analysis/rules", params={"min_lift": -1}).status_code == 422
    if not data:
        pytest.skip("analytics.analysis_rules rỗng (chưa nạp kết quả A5)")
    top = data[0]["lift"]
    filtered = assert_envelope(
        doctor_client.get("/analysis/rules", params={"min_lift": top}).json()
    )
    assert filtered and all(row["lift"] >= top for row in filtered)
    assert all(a["lift"] >= b["lift"] for a, b in zip(data, data[1:], strict=False))
    none = assert_envelope(doctor_client.get("/analysis/rules", params={"min_support": 1}).json())
    assert all(row["support"] >= 1 for row in none)


def test_model(doctor_client):
    r = doctor_client.get("/analysis/model")
    data = assert_envelope(r.json())
    if not data:
        pytest.skip("chưa có mô hình active (chờ chốt target với nhóm)")
    assert len(data) == 1 and data[0]["status"] == "active"
    assert all({"metric_name", "metric_value", "n"} <= set(m) for m in data[0]["metrics"])


# ---- bộ nạp: adapter tên cột hiện tại của notebook, file rỗng, ghi DB thật ----


def test_adapter_maps_current_notebook_columns():
    manifest = {
        "analysis_version": "v",
        "as_of": "2026-11-01T00:00:00Z",
        "n_total_reports": 1000,
        "min_support": 0.01,
    }
    a3 = pl.DataFrame(
        {
            "variable_pair": ["manufacturer × symptom profile"],
            "chi_square": [12.5],
            "degrees_freedom": [4],
            "p_value": [0.01],
            "p_adjusted_bonferroni": [0.04],
            "cramers_v": [0.08],
            "reports": [900],
            "min_expected_count": [1.2],
            "expected_cells_below_5": [3],
        }
    )
    row = loader.association_rows(a3, manifest)[0]
    assert row[2:5] == ("manufacturer × symptom profile", "manufacturer", "symptom profile")
    assert row[5:8] == (12.5, 4, 0.01) and row[10] == 900
    a5 = pl.DataFrame(
        {
            "antecedents": ["Pyrexia"],
            "consequents": ["Chills, Headache"],
            "antecedent support": [0.2],
            "consequent support": [0.1],
            "support": [0.05],
            "confidence": [0.6],
            "lift": [2.0],
            "conviction": [float("inf")],
        }
    )
    rule = loader.rules_rows(a5, manifest)[0]
    assert rule[2:4] == ("Pyrexia", "Chills, Headache")
    assert rule[7:9] == (50, 1000)  # n_reports = support x n_total_reports


def test_empty_csv_means_no_rows(tmp_path: Path):
    (tmp_path / "05_association_rules.csv").write_bytes(b"")
    (tmp_path / "03_categorical_independence_tests.csv").write_text(
        "variable_pair,chi_square\n", encoding="utf-8"
    )
    assert loader.read_csv(tmp_path / "05_association_rules.csv").is_empty()
    assert loader.read_csv(tmp_path / "03_categorical_independence_tests.csv").is_empty()
    assert loader.read_csv(tmp_path / "missing.csv").is_empty()


def test_load_writes_tables_and_is_idempotent(tmp_path: Path):
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {
                "analysis_version": TEST_VERSION,
                "as_of": "2000-01-01T00:00:00Z",
                "n_total_reports": 200,
                "min_support": 0.01,
            }
        ),
        encoding="utf-8",
    )
    pl.DataFrame(
        {
            "variable_pair": ["gender × symptom profile"],
            "chi_square": [3.0],
            "degrees_freedom": [2],
            "p_value": [0.2],
            "p_adjusted_bonferroni": [0.8],
            "cramers_v": [0.01],
            "reports": [150],
            "min_expected_count": [6.0],
            "expected_cells_below_5": [0],
        }
    ).write_csv(tmp_path / "03_categorical_independence_tests.csv")
    pl.DataFrame(
        {
            "antecedents": ["A"],
            "consequents": ["B"],
            "support": [0.1],
            "confidence": [0.7],
            "lift": [1.5],
        }
    ).write_csv(tmp_path / "05_association_rules.csv")
    pl.DataFrame(
        {
            "model_version": [TEST_MODEL],
            "status": ["candidate"],
            "target": ["pytest"],
            "trained_at": ["2000-01-01T00:00:00Z"],
            "train_window": ["2000-01-01..2000-01-31"],
        }
    ).write_csv(tmp_path / "model_registry.csv")
    pl.DataFrame(
        {
            "model_version": [TEST_MODEL],
            "metric_name": ["pr_auc"],
            "metric_value": [0.5],
            "n": [100],
            "threshold": [None],
            "eval_window": ["2000-02-01..2000-02-28"],
        }
    ).write_csv(tmp_path / "model_metrics.csv")
    try:
        for _ in range(2):  # chạy hai lần: không nhân đôi dòng
            assert loader.run(tmp_path) == 0
        with connect("admin") as conn:
            q = lambda sql: conn.execute(sql, (TEST_VERSION,)).fetchone()[0]  # noqa: E731
            assert (
                q("select count(*) from analytics.analysis_association where analysis_version = %s")
                == 1
            )
            assert (
                q("select n_reports from analytics.analysis_rules where analysis_version = %s")
                == 20
            )
            assert (
                conn.execute(
                    "select count(*) from analytics.model_metrics where model_version = %s",
                    (TEST_MODEL,),
                ).fetchone()[0]
                == 1
            )
    finally:
        with connect("admin", autocommit=True) as conn:
            conn.execute(
                "delete from analytics.analysis_association where analysis_version = %s",
                (TEST_VERSION,),
            )
            conn.execute(
                "delete from analytics.analysis_rules where analysis_version = %s", (TEST_VERSION,)
            )
            conn.execute(
                "delete from analytics.model_registry where model_version = %s", (TEST_MODEL,)
            )


def test_loader_requires_manifest(tmp_path: Path):
    (tmp_path / "05_association_rules.csv").write_text(
        "antecedents,consequents,support,confidence,lift\n"
    )
    with pytest.raises(loader.LoadError, match="manifest.json"):
        loader.run(tmp_path)


def test_api_reader_cannot_write_results():
    import psycopg

    from common.db import conninfo

    with (
        psycopg.connect(conninfo("api_reader")) as conn,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        conn.execute("delete from analytics.analysis_rules")


def test_model_endpoint_with_active_model(admin_client, tmp_path: Path):
    """Nạp tạm một mô hình active (chỉ khi chưa có mô hình thật) rồi kiểm tra response đầy đủ.

    Dùng quản trị viên: bác sĩ đọc bản chụp của phiên bản phát hành, không thấy bản ghi vừa nạp."""
    if count("model_registry") and admin_client.get("/analysis/model").json()["data"]:
        pytest.skip("đã có mô hình active thật; không ghi đè")
    pl.DataFrame(
        {
            "model_version": [TEST_MODEL],
            "status": ["active"],
            "target": ["pytest"],
            "trained_at": ["2000-01-01T00:00:00Z"],
            "train_window": ["2000-01-01..2000-01-31"],
        }
    ).write_csv(tmp_path / "model_registry.csv")
    pl.DataFrame(
        {
            "model_version": [TEST_MODEL] * 2,
            "metric_name": ["pr_auc", "f1"],
            "metric_value": [0.5, 0.4],
            "n": [100, 100],
            "threshold": [None, 0.3],
            "eval_window": ["2000-02-01..2000-02-28"] * 2,
        }
    ).write_csv(tmp_path / "model_metrics.csv")
    try:
        assert loader.run(tmp_path) == 0
        r = admin_client.get("/analysis/model")
        data = assert_envelope(r.json())
        assert [d["model_version"] for d in data] == [TEST_MODEL]
        assert {m["metric_name"] for m in data[0]["metrics"]} == {"pr_auc", "f1"}
        assert r.json()["meta"]["as_of"] is not None
    finally:
        with connect("admin", autocommit=True) as conn:
            conn.execute(
                "delete from analytics.model_registry where model_version = %s", (TEST_MODEL,)
            )
