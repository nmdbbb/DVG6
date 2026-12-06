"""Phiên bản dữ liệu của bác sĩ: đổi tên bảng sang bản chụp, và endpoint danh sách phiên bản."""

from api.dataset_release import _pattern
from scripts.publish import snapshot_schema


def test_snapshot_schema_name():
    assert snapshot_schema("v2026.12.06.96394e") == "release_v2026_12_06_96394e"


def test_rewrite_only_snapshot_tables():
    pattern = _pattern("release_x", ["mart_report", "mart_report_symptom"])
    sql = (
        "select * from analytics.mart_report r join analytics.mart_report_symptom s using (report_key) "
        "join analytics.mart_report_detail d using (report_key) join meta.dataset_release m on true"
    )
    out = pattern.sub(r"release_x.\1", sql)
    assert "release_x.mart_report r" in out
    assert "release_x.mart_report_symptom s" in out
    assert "analytics.mart_report_detail" in out  # không có trong bản chụp: đọc trực tiếp
    assert "meta.dataset_release" in out


def test_releases_endpoint_shape(doctor_client):
    res = doctor_client.get("/dataset-releases")
    assert res.status_code == 200
    data = res.json()["data"]
    assert set(data) == {"latest", "serving", "releases"}
    if data["latest"]:
        assert data["serving"] == data["latest"]
        assert res.headers["x-dataset-version"] == data["latest"]
