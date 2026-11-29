"""Test GET /doctor/symptom-profile trên database thật.

CI chỉ chạy source_demo (mart rỗng): assertion cấu trúc luôn chạy, assertion cần dữ liệu VAERS thì skip.
"""

import pytest
from sqlalchemy import text

from api.deps import engine
from api.tests.conftest import assert_envelope

URL = "/doctor/symptom-profile"
FLAGS = ["hospitalized", "er_visit", "life_threatening", "disability", "death"]
BY = ["manufacturer", "age_group", "sex", "report_year"]


@pytest.fixture(scope="module")
def has_vaers() -> bool:
    with engine.connect() as conn:
        return conn.execute(
            text("select exists (select 1 from analytics.mart_report_symptom)")
        ).scalar()


@pytest.fixture(scope="module")
def top_symptom(has_vaers) -> str:
    if not has_vaers:
        pytest.skip("analytics.mart_report_symptom rỗng (chưa nạp VAERS)")
    with engine.connect() as conn:
        return conn.execute(
            text(
                "select value from analytics.mart_dimension_value where dimension = 'symptom' "
                "order by n_reports desc, value limit 1"
            )
        ).scalar()


def get(client, **params):
    r = client.get(URL, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def check_structure(body: dict):
    d = assert_envelope(body)
    assert {
        "symptom",
        "n",
        "context_reports",
        "small_sample",
        "small_sample_threshold",
        "severity",
        "onset",
        "prevalence_by",
        "prevalence",
        "co_reported",
    } <= set(d)
    assert [f["outcome"] for f in d["severity"]["flags"]] == FLAGS
    assert len(d["onset"]["histogram"]) == d["onset"]["overflow_day"] + 1
    assert len(d["co_reported"]) <= 5
    assert d["small_sample"] == (d["n"] < d["small_sample_threshold"])
    return d


# ---- luôn chạy ----


def test_requires_login(client):
    assert client.get(URL, params={"symptom": "x"}).status_code == 401


def test_doctor_and_admin_allowed(doctor_client, admin_client):
    for c in (doctor_client, admin_client):
        check_structure(get(c, symptom="Triệu chứng không tồn tại"))


def test_missing_or_bad_params_are_422(doctor_client):
    assert doctor_client.get(URL).status_code == 422
    assert doctor_client.get(URL, params={"symptom": ""}).status_code == 422
    assert doctor_client.get(URL, params={"symptom": "x", "by": "outcome"}).status_code == 422


def test_unknown_symptom_gives_empty_profile(doctor_client):
    d = check_structure(get(doctor_client, symptom="Triệu chứng không tồn tại"))
    assert d["n"] == 0 and d["small_sample"] is True
    assert d["severity"]["serious"]["n_reports"] == 0 and d["severity"]["serious"]["pct"] is None
    assert d["onset"]["n_valid"] == 0 and d["onset"]["median_days"] is None
    assert d["co_reported"] == []
    assert all(g["symptom_reports"] == 0 for g in d["prevalence"])


def test_every_by_dimension_works(doctor_client):
    for by in BY:
        d = check_structure(get(doctor_client, symptom="Triệu chứng không tồn tại", by=by))
        assert d["prevalence_by"] == by


# ---- cần dữ liệu VAERS ----


def test_counts_match_dimension_and_explore_summary(doctor_client, top_symptom):
    d = check_structure(get(doctor_client, symptom=top_symptom))
    dims = assert_envelope(
        doctor_client.get("/dimensions/symptom", params={"q": top_symptom, "limit": 5}).json()
    )
    assert d["n"] == next(x["n_reports"] for x in dims if x["value"] == top_symptom)
    # cùng định nghĩa "nghiêm trọng" với /explore/summary (symptom lọc tập báo cáo, toàn bộ khoảng ngày)
    per = assert_envelope(doctor_client.get("/explore/period").json())
    s = assert_envelope(
        doctor_client.get(
            "/explore/summary",
            params={
                "symptom": top_symptom,
                "recv_from": per["data_min"],
                "recv_to": per["data_max"],
            },
        ).json()
    )
    assert d["n"] == s["reports"]
    assert d["severity"]["serious"]["n_reports"] == s["serious_reports"]
    flags = {f["outcome"]: f for f in d["severity"]["flags"]}
    for name in FLAGS:
        assert flags[name]["n_reports"] == s[name]


def test_severity_arithmetic(doctor_client, top_symptom):
    d = get(doctor_client, symptom=top_symptom)["data"]
    sev = d["severity"]
    for f in sev["flags"] + [sev["serious"]]:
        assert f["denominator"] == d["n"]
        assert f["pct"] == pytest.approx(100 * f["n_reports"] / d["n"])
    flags = {f["outcome"]: f["n_reports"] for f in sev["flags"]}
    serious = sev["serious"]["n_reports"]
    not_er = [flags[k] for k in FLAGS if k != "er_visit"]
    assert max(not_er) <= serious <= sum(not_er)


def test_onset(doctor_client, top_symptom):
    on = get(doctor_client, symptom=top_symptom)["data"]["onset"]
    assert on["n_valid"] > 0
    assert sum(b["n_reports"] for b in on["histogram"]) == on["n_valid"]
    assert [b["day"] for b in on["histogram"]] == list(range(on["overflow_day"] + 1))
    assert on["q1_days"] <= on["median_days"] <= on["q3_days"]
    within = sum(b["n_reports"] for b in on["histogram"] if b["day"] <= 7)
    assert on["n_within_7d"] == within
    assert on["pct_within_7d"] == pytest.approx(100 * within / on["n_valid"])


@pytest.mark.parametrize("by", BY)
def test_prevalence(doctor_client, top_symptom, by):
    d = get(doctor_client, symptom=top_symptom, by=by)["data"]
    rows = d["prevalence"]
    assert rows and d["prevalence_by"] == by
    for r in rows:
        assert 0 <= r["symptom_reports"] <= r["group_reports"]
        assert r["pct"] == pytest.approx(100 * r["symptom_reports"] / r["group_reports"])
    if (
        by != "manufacturer"
    ):  # một báo cáo ghi nhiều hãng nên chỉ các chiều còn lại cộng đúng bằng tổng
        assert sum(r["symptom_reports"] for r in rows) == d["n"]
        assert sum(r["group_reports"] for r in rows) == d["context_reports"]
    if by == "report_year":
        assert len(rows) >= 1


def test_context_filters_narrow_the_cohort(doctor_client, top_symptom):
    base = get(doctor_client, symptom=top_symptom)["data"]
    ages = [
        r for r in get(doctor_client, symptom=top_symptom, by="age_group")["data"]["prevalence"]
    ]
    pick = max(ages, key=lambda r: r["symptom_reports"])
    narrowed = get(doctor_client, symptom=top_symptom, age_group=pick["group"])["data"]
    assert narrowed["n"] == pick["symptom_reports"] < base["n"]
    assert narrowed["context_reports"] == pick["group_reports"]
    # chiều đang so sánh bỏ bộ lọc cùng chiều: vẫn thấy mọi nhóm tuổi
    again = get(doctor_client, symptom=top_symptom, age_group=pick["group"], by="age_group")["data"]
    assert len(again["prevalence"]) == len(ages)
    sex = get(doctor_client, symptom=top_symptom, sex="F")["data"]
    assert sex["n"] <= base["n"]


def test_co_reported(doctor_client, top_symptom):
    d = get(doctor_client, symptom=top_symptom)["data"]
    co = d["co_reported"]
    assert 1 <= len(co) <= 5
    assert [c["n_reports"] for c in co] == sorted((c["n_reports"] for c in co), reverse=True)
    for c in co:
        assert c["symptom"] != top_symptom
        assert c["n_reports"] <= d["n"]
        assert c["pct"] == pytest.approx(100 * c["n_reports"] / d["n"])
        assert c["lift"] is None or c["lift"] > 0


def test_small_sample_flag_on_rare_symptom(doctor_client, has_vaers):
    if not has_vaers:
        pytest.skip("analytics.mart_report_symptom rỗng (chưa nạp VAERS)")
    with engine.connect() as conn:
        rare = conn.execute(
            text(
                "select value from analytics.mart_dimension_value where dimension = 'symptom' "
                "and n_reports < 20 order by n_reports desc, value limit 1"
            )
        ).scalar()
    if rare is None:
        pytest.skip("không có triệu chứng nào dưới ngưỡng mẫu nhỏ")
    d = get(doctor_client, symptom=rare)["data"]
    assert d["small_sample"] is True and 0 < d["n"] < d["small_sample_threshold"]
