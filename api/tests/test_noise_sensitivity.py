"""Độ nhạy của báo cáo được chọn trong rà soát noise. Skip khi mart VAERS rỗng (CI chỉ chạy source_demo)."""

import pytest

from api.routers import processing
from api.tests.conftest import assert_envelope
from common.db import connect


def _two_reports_with_symptoms() -> list[tuple[int, list[str]]]:
    with connect("etl_writer") as conn:
        rows = conn.execute(
            """
            select report_key, array_agg(distinct symptom order by symptom)
            from analytics.mart_report_symptom
            group by report_key
            having count(distinct symptom) >= 2
            order by report_key
            limit 2
            """
        ).fetchall()
    return [(int(k), list(s)) for k, s in rows]


@pytest.fixture
def noise_run(monkeypatch):
    reports = _two_reports_with_symptoms()
    if len(reports) < 2:
        pytest.skip("mart_report_symptom rỗng: chưa có dữ liệu VAERS")
    (flagged_key, flagged_symptoms), (normal_key, _) = reports
    state = {
        **processing._noise_state,
        "status": "success",
        "points": [
            {
                "report_key": str(flagged_key),
                "is_flagged": True,
                "rarest_pattern_in_report": f"{flagged_symptoms[0]} + {flagged_symptoms[1]}",
            },
            {
                "report_key": str(normal_key),
                "is_flagged": False,
                "rarest_pattern_in_report": "NO_SYMPTOM",
            },
        ],
    }
    monkeypatch.setattr(processing, "_noise_state", state)
    return flagged_key, normal_key


def _get(client, key):
    return client.get(f"/processing/noise-review/report/{key}/sensitivity")


def test_flagged_report_counts_reconcile(admin_client, noise_run):
    flagged_key, _ = noise_run
    data = assert_envelope(_get(admin_client, flagged_key).json())
    assert data["is_flagged"] is True
    assert data["flagged_reports"] == 1
    assert data["total"]["without_report"] == data["total"]["all"] - 1
    assert data["total"]["without_flagged"] == data["total"]["all"] - 1
    assert len(data["symptoms"]) >= 2
    for m in [*data["symptoms"], data["pair"]]:
        assert m["without_report"] == m["all"] - 1
        # Báo cáo này là báo cáo gắn cờ duy nhất, nên hai cột "bỏ" phải bằng nhau.
        assert m["without_flagged"] == m["without_report"]


def test_unflagged_report_keeps_itself_when_dropping_flagged(admin_client, noise_run):
    _, normal_key = noise_run
    data = assert_envelope(_get(admin_client, normal_key).json())
    assert data["is_flagged"] is False
    assert data["pair"] is None
    for m in data["symptoms"]:
        assert m["without_flagged"] <= m["all"]
        assert m["without_report"] == m["all"] - 1


def test_unknown_report_404(admin_client, noise_run):
    assert _get(admin_client, 999_999_999_999).status_code == 404


def test_requires_finished_run(admin_client, monkeypatch):
    monkeypatch.setattr(
        processing, "_noise_state", {**processing._noise_state, "status": "idle", "points": []}
    )
    assert _get(admin_client, 1).status_code == 409
