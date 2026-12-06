import psycopg
import pytest

from api.tests.conftest import assert_envelope
from common.db import conninfo


def test_tables_have_comments(admin_client):
    data = assert_envelope(admin_client.get("/catalog/tables").json())
    by_name = {f"{t['schema_name']}.{t['table_name']}": t for t in data}
    for name in ["meta.ingestion_batch", "raw.vaers_data", "core.fct_report"]:
        assert name in by_name
        assert by_name[name]["comment"], f"{name} thiếu COMMENT ON"


def test_ci_fixture_hidden_from_catalog(admin_client):
    """source_demo chỉ là fixture CI: không hiện trong catalog và không mở được cột."""
    data = assert_envelope(admin_client.get("/catalog/tables").json())
    assert "raw.source_demo_records" not in {f"{t['schema_name']}.{t['table_name']}" for t in data}
    assert admin_client.get("/catalog/tables/raw.source_demo_records/columns").status_code == 404


def test_tables_filter_by_schema(admin_client):
    data = assert_envelope(admin_client.get("/catalog/tables", params={"schema": "core"}).json())
    assert data and all(t["schema_name"] == "core" for t in data)


def test_columns_of_fact(admin_client):
    data = assert_envelope(admin_client.get("/catalog/tables/core.fct_report/columns").json())
    cols = {c["column_name"]: c for c in data}
    assert {"report_key", "vaers_id", "received_date_key"} <= set(cols)
    assert cols["report_key"]["comment"]
    assert cols["vaers_id"]["null_rate"] is not None


@pytest.mark.parametrize("name", ["core.does_not_exist", "pg_catalog.pg_class", "fct_report"])
def test_columns_unknown_table_404(admin_client, name):
    assert admin_client.get(f"/catalog/tables/{name}/columns").status_code == 404


def test_api_reader_cannot_read_raw_or_core():
    """Phân quyền là thật: role của API không SELECT được dữ liệu raw/core."""
    with psycopg.connect(conninfo("api_reader")) as conn:
        for table in ["raw.vaers_data", "core.fct_report"]:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(f"select 1 from {table} limit 1")
            conn.rollback()
