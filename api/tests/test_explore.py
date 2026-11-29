"""Test endpoint /dimensions và /explore trên database thật.

CI chỉ chạy source_demo (mart rỗng): assertion cấu trúc luôn chạy, assertion cần dữ liệu VAERS thì skip.
"""

import pytest
from sqlalchemy import text

from api.deps import engine
from api.tests.conftest import assert_envelope


@pytest.fixture(scope="module")
def has_vaers() -> bool:
    with engine.connect() as conn:
        return conn.execute(text("select exists (select 1 from analytics.mart_report)")).scalar()


def need_vaers(has_vaers: bool) -> None:
    if not has_vaers:
        pytest.skip("analytics.mart_report rỗng (chưa nạp VAERS)")


# ---- chung ----


def test_explore_requires_login(client):
    assert client.get("/dimensions/sex").status_code == 401
    assert client.get("/explore/symptom-frequency").status_code == 401


def test_doctor_and_admin_can_call(doctor_client, admin_client):
    for c in (doctor_client, admin_client):
        assert c.get("/dimensions/sex").status_code == 200
        assert c.get("/explore/symptom-frequency").status_code == 200


def test_invalid_params_return_422(doctor_client):
    assert doctor_client.get("/dimensions/nope").status_code == 422
    assert doctor_client.get("/dimensions/symptom", params={"limit": 0}).status_code == 422
    assert doctor_client.get("/explore/symptom-frequency", params={"top_n": 0}).status_code == 422
    assert doctor_client.get("/explore/symptom-frequency", params={"outcome": "x"}).status_code == 422
    assert doctor_client.get("/explore/symptom-frequency", params={"recv_from": "bad"}).status_code == 422
    r = doctor_client.get(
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
    # mẫu số của một hãng giống nhau ở mọi triệu chứng
    by_maker: dict[str, set[int]] = {}
    for r in data:
        by_maker.setdefault(r["manufacturer"], set()).add(r["denominator"])
    assert all(len(v) == 1 for v in by_maker.values())


def test_symptom_frequency_filters(doctor_client, has_vaers):
    need_vaers(has_vaers)
    base = assert_envelope(doctor_client.get("/explore/symptom-frequency").json())
    first = base[0]["symptom"]
    one = assert_envelope(
        doctor_client.get(
            "/explore/symptom-frequency", params={"symptom": first, "manufacturer": "MODERNA"}
        ).json()
    )
    assert [(r["symptom"], r["manufacturer"]) for r in one] == [(first, "MODERNA")]
    moderna_total = next(r for r in base if r["manufacturer"] == "MODERNA")["denominator"]
    assert one[0]["denominator"] == moderna_total  # symptom chỉ chọn hiển thị, mẫu số không đổi
    sub = assert_envelope(
        doctor_client.get(
            "/explore/symptom-frequency",
            params={"recv_from": "2021-07-01", "recv_to": "2021-12-31", "sex": "F", "top_n": 3},
        ).json()
    )
    assert len({r["symptom"] for r in sub}) <= 3
    assert all(r["denominator"] < moderna_total * 10 for r in sub)
    unknown = doctor_client.get("/explore/symptom-frequency", params={"age_group": "UNKNOWN"})
    assert unknown.status_code == 200
