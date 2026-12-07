"""Bộ lọc, truy vấn và cache dùng chung của các endpoint /explore và /doctor.

Mọi giá trị đi qua bind parameter; chỉ tên cột lấy từ bảng ánh xạ cố định bên dưới, không từ người dùng.
Các cột lọc (recvdate, age_group, sex, cờ kết cục, numdays) có ở cả analytics.mart_report (bí danh r)
và analytics.mart_report_symptom (bí danh s) nên cùng một bộ mệnh đề dùng được cho cả hai, không cần join.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime
from typing import Any, Literal

from fastapi import HTTPException, Query
from sqlalchemy import Connection, text

from api.cache import cached

Outcome = Literal["hospitalized", "er_visit", "life_threatening", "disability", "death"]
Severity = Literal["serious", "other"]
Recovery = Literal["Y", "N", "UNKNOWN"]
VACCINE_FILTERS = ("manufacturer", "product", "vaccine_type", "dose_series", "lot")
VACCINE_MART = "analytics.mart_report_vaccine"
VACCINE_TRAITS = "analytics.mart_surveillance_vaccine_traits"
REPORT_TRAITS = "analytics.mart_surveillance_report_traits"
OUTCOMES: tuple[str, ...] = ("hospitalized", "er_visit", "life_threatening", "disability", "death")

# giá trị lọc -> cột cờ (hằng số, không đến từ người dùng)
OUTCOME_COLUMN = {
    "hospitalized": "hospital",
    "er_visit": "er_visit",
    "life_threatening": "life_threatening",
    "disability": "disabled",
    "death": "died",
}


@dataclass(frozen=True)
class Filters:
    recv_from: date | None = None
    recv_to: date | None = None
    manufacturer: str | None = None
    product: str | None = None
    age_group: str | None = None
    sex: str | None = None
    symptom: str | None = None
    outcome: Outcome | None = None
    vaccine_type: str | None = None
    dose_series: str | None = None
    lot: str | None = None
    state_code: str | None = None
    severity: Severity | None = None
    recovery: Recovery | None = None
    exclude_product: str | None = None

    @property
    def unfiltered(self) -> bool:
        """Không bộ lọc nào: được phép dùng bảng tính sẵn (đường nhanh)."""
        return all(v is None for v in self.__dict__.values())

    @property
    def unfiltered_except_symptom(self) -> bool:
        """Như `unfiltered` nhưng cho phép `symptom` (A9: symptom chỉ chọn thêm phần hiển thị, top 5 không đổi)."""
        return replace(self, symptom=None).unfiltered

    def without_other(self) -> Filters:
        """Chỉ giữ khoảng ngày (khóa cache của /explore/period không phụ thuộc bộ lọc khác)."""
        return Filters(recv_from=self.recv_from, recv_to=self.recv_to)

    def without_range(self) -> Filters:
        return replace(self, recv_from=None, recv_to=None)


def get_filters(
    recv_from: date | None = Query(
        None, description="Ngày nhận báo cáo (recvdate) từ, gồm cả ngày này."
    ),
    recv_to: date | None = Query(
        None, description="Ngày nhận báo cáo (recvdate) đến, gồm cả ngày này."
    ),
    manufacturer: str | None = Query(
        None, max_length=100, description="PFIZER-BIONTECH, MODERNA, JANSSEN, OTHER, UNKNOWN."
    ),
    product: str | None = Query(None, max_length=200, description="Tên sản phẩm vắc xin."),
    age_group: str | None = Query(None, max_length=20, description="Nhóm tuổi, gồm UNKNOWN."),
    sex: str | None = Query(None, max_length=40, description="F, M hoặc 'UNKNOWN / UNSPECIFIED'."),
    symptom: str | None = Query(
        None, max_length=300, description="Tên triệu chứng chuẩn (khớp chính xác)."
    ),
    outcome: Outcome | None = Query(None, description="Chỉ báo cáo có kết cục này."),
    vaccine_type: str | None = Query(None, max_length=20),
    dose_series: str | None = Query(None, max_length=40),
    lot: str | None = Query(None, max_length=100),
    state_code: str | None = Query(None, max_length=12),
    severity: Severity | None = None,
    recovery: Recovery | None = None,
    exclude_product: str | None = Query(None, max_length=200),
) -> Filters:
    if recv_from and recv_to and recv_from > recv_to:
        raise HTTPException(422, "recv_from phải nhỏ hơn hoặc bằng recv_to.")
    if product and exclude_product:
        raise HTTPException(422, "Chọn một sản phẩm hoặc nhóm sản phẩm đối chiếu.")
    return Filters(
        recv_from,
        recv_to,
        manufacturer,
        product,
        age_group,
        sex,
        symptom,
        outcome,
        vaccine_type,
        dose_series,
        lot,
        state_code,
        severity,
        recovery,
        exclude_product,
    )


def vaccine_clauses(f: Filters, alias: str) -> tuple[list[str], dict]:
    params = {key: getattr(f, key) for key in VACCINE_FILTERS if getattr(f, key)}
    return [f"{alias}.{key} = :{key}" for key in params], params


def vaccine_relation(f: Filters, group: str | None = None) -> str:
    details = (
        f.vaccine_type,
        f.dose_series,
        f.lot,
        group in ("vaccine_type", "dose_series", "lot"),
    )
    return VACCINE_TRAITS if any(details) else VACCINE_MART


def known_product(alias: str) -> str:
    return (
        f"upper({alias}.product) <> 'UNKNOWN' and strpos(upper({alias}.product), '(UNKNOWN)') = 0"
    )


def serious_flag(alias: str) -> str:
    return f"({alias}.hospital or {alias}.life_threatening or {alias}.disabled or {alias}.died)"


def predicates(
    f: Filters, alias: str, *, symptom_filters_cohort: bool = False
) -> tuple[list[str], dict]:
    """Các mệnh đề WHERE (nối bằng AND) trên bảng có bí danh `alias` (r hoặc s) và tham số bind.

    symptom_filters_cohort=True (chỉ /explore/trend): symptom lọc tập báo cáo.
    False: symptom chọn triệu chứng được hiển thị; mẫu số vẫn là cả tập đang lọc.
    """
    where: list[str] = []
    p: dict = {}
    if f.recv_from:
        where.append(f"{alias}.recvdate >= :recv_from")
        p["recv_from"] = f.recv_from
    if f.recv_to:
        where.append(f"{alias}.recvdate <= :recv_to")
        p["recv_to"] = f.recv_to
    conditions, vaccine_params = vaccine_clauses(f, "v")
    if conditions or f.exclude_product:
        where.append(
            f"exists (select 1 from {vaccine_relation(f)} v where "
            + " and ".join(
                [
                    f"v.report_key = {alias}.report_key",
                    *conditions,
                    *([known_product("v")] if f.exclude_product else []),
                ]
            )
            + ")"
        )
        p.update(vaccine_params)
    if f.exclude_product:
        where.append(
            f"not exists (select 1 from {vaccine_relation(f)} v where "
            + " and ".join(
                [f"v.report_key = {alias}.report_key", *conditions, "v.product = :exclude_product"]
            )
            + ")"
        )
        p["exclude_product"] = f.exclude_product
    traits = {key: getattr(f, key) for key in ("state_code", "recovery") if getattr(f, key)}
    if traits:
        conditions = " and ".join(f"t.{key} = :{key}" for key in traits)
        where.append(
            f"exists (select 1 from {REPORT_TRAITS} t where t.report_key = {alias}.report_key and {conditions})"
        )
        p.update(traits)
    if f.severity:
        where.append(
            serious_flag(alias) if f.severity == "serious" else f"not {serious_flag(alias)}"
        )
    if f.age_group:
        where.append(f"{alias}.age_group = :age_group")
        p["age_group"] = f.age_group
    if f.sex:
        where.append(f"{alias}.sex = :sex")
        p["sex"] = f.sex
    if f.symptom and symptom_filters_cohort:
        where.append(
            "exists (select 1 from analytics.mart_report_symptom sy "
            f"where sy.report_key = {alias}.report_key and sy.symptom = :symptom)"
        )
        p["symptom"] = f.symptom
    if f.outcome:
        where.append(f"{alias}.{OUTCOME_COLUMN[f.outcome]}")  # tên cột từ hằng số OUTCOME_COLUMN
    return where, p


def where_sql(clauses: list[str]) -> str:
    return (" where " + " and ".join(clauses)) if clauses else ""


def latest_as_of(conn: Connection) -> datetime | None:
    """Thời điểm batch nạp thành công gần nhất (khác recvdate: ngày VAERS nhận báo cáo)."""
    return conn.execute(
        text("select max(finished_at) from meta.ingestion_batch where status = 'success'")
    ).scalar()


def run_cached(
    conn: Connection, endpoint: str, f: Filters, extra: dict, compute: Callable[[], Any]
) -> tuple[Any, datetime | None]:
    """Cache theo (endpoint, tham số, as_of). Trả về (data, as_of)."""
    as_of = latest_as_of(conn)
    data = cached(endpoint, {**asdict(f), **extra}, as_of, compute)
    return data, as_of


def fetch_rows(conn: Connection, sql: str, params: dict) -> list[dict]:
    return [dict(r) for r in conn.execute(text(sql), params).mappings().all()]
