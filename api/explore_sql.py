"""Bộ lọc dùng chung của các endpoint /explore: dựng mệnh đề WHERE trên analytics.mart_report.

Mọi giá trị đi qua bind parameter; chỉ tên cột lấy từ bảng ánh xạ cố định bên dưới, không từ người dùng.
Mẫu số luôn là count(distinct report_key).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from fastapi import HTTPException, Query
from sqlalchemy import Connection, text

Outcome = Literal["hospitalized", "er_visit", "life_threatening", "disability", "death"]

# giá trị lọc -> cột cờ trong analytics.mart_report (hằng số, không đến từ người dùng)
OUTCOME_COLUMN = {
    "hospitalized": "hospital",
    "er_visit": "er_visit",
    "life_threatening": "life_threatening",
    "disability": "disabled",
    "death": "died",
}


@dataclass
class Filters:
    recv_from: date | None
    recv_to: date | None
    manufacturer: str | None
    product: str | None
    age_group: str | None
    sex: str | None
    symptom: str | None
    outcome: Outcome | None


def get_filters(
    recv_from: date | None = Query(None, description="Ngày nhận báo cáo (recvdate) từ, gồm cả ngày này."),
    recv_to: date | None = Query(None, description="Ngày nhận báo cáo (recvdate) đến, gồm cả ngày này."),
    manufacturer: str | None = Query(None, max_length=100, description="PFIZER-BIONTECH, MODERNA, JANSSEN, OTHER, UNKNOWN."),
    product: str | None = Query(None, max_length=200, description="Tên sản phẩm vắc xin."),
    age_group: str | None = Query(None, max_length=20, description="Nhóm tuổi, gồm UNKNOWN."),
    sex: str | None = Query(None, max_length=40, description="F, M hoặc 'UNKNOWN / UNSPECIFIED'."),
    symptom: str | None = Query(None, max_length=300, description="Tên triệu chứng chuẩn (khớp chính xác)."),
    outcome: Outcome | None = Query(None, description="Chỉ báo cáo có kết cục này."),
) -> Filters:
    if recv_from and recv_to and recv_from > recv_to:
        raise HTTPException(422, "recv_from phải nhỏ hơn hoặc bằng recv_to.")
    return Filters(recv_from, recv_to, manufacturer, product, age_group, sex, symptom, outcome)


def cohort_sql(f: Filters, *, symptom_filters_cohort: bool) -> tuple[str, dict]:
    """Trả về (câu SELECT report_key, tham số). Bí danh bảng báo cáo là `r`.

    symptom_filters_cohort=True (trend): symptom lọc tập báo cáo.
    False (A1/A9/A10/A11/A12): symptom chọn triệu chứng hiển thị, mẫu số vẫn là cả tập đang lọc.
    """
    where: list[str] = []
    p: dict = {}
    if f.recv_from:
        where.append("r.recvdate >= :recv_from")
        p["recv_from"] = f.recv_from
    if f.recv_to:
        where.append("r.recvdate <= :recv_to")
        p["recv_to"] = f.recv_to
    if f.manufacturer or f.product:
        vax = ["v.report_key = r.report_key"]
        if f.manufacturer:
            vax.append("v.manufacturer = :manufacturer")
            p["manufacturer"] = f.manufacturer
        if f.product:
            vax.append("v.product = :product")
            p["product"] = f.product
        where.append(
            "exists (select 1 from analytics.mart_report_vaccine v where " + " and ".join(vax) + ")"
        )
    if f.age_group:
        where.append("r.age_group = :age_group")
        p["age_group"] = f.age_group
    if f.sex:
        where.append("r.sex = :sex")
        p["sex"] = f.sex
    if f.symptom and symptom_filters_cohort:
        where.append(
            "exists (select 1 from analytics.mart_report_symptom s "
            "where s.report_key = r.report_key and s.symptom = :symptom)"
        )
        p["symptom"] = f.symptom
    if f.outcome:
        where.append(f"r.{OUTCOME_COLUMN[f.outcome]}")  # tên cột từ hằng số OUTCOME_COLUMN
    sql = "select r.report_key from analytics.mart_report r"
    if where:
        sql += " where " + " and ".join(where)
    return sql, p


def latest_as_of(conn: Connection) -> datetime | None:
    """Thời điểm batch nạp thành công gần nhất (khác recvdate: ngày VAERS nhận báo cáo)."""
    return conn.execute(
        text("select max(finished_at) from meta.ingestion_batch where status = 'success'")
    ).scalar()
