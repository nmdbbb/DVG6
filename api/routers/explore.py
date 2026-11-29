"""Trang Khám phá: bộ lọc dimension và các phân tích báo cáo VAERS (xu hướng, A1, A9-A12).

Chỉ đọc analytics.mart_* (role api_reader). Mọi số là số báo cáo khác nhau, không phải tỷ lệ mắc hay bằng chứng
nhân quả. `recvdate` là ngày VAERS nhận báo cáo; `meta.as_of` là lúc ta nạp batch thành công gần nhất (hai trục khác nhau).

Quy tắc tham số `symptom`:
- /explore/trend: `symptom` lọc tập báo cáo (chỉ báo cáo có triệu chứng này).
- A1, A9, A10, A11, A12: `symptom` chọn triệu chứng được hiển thị; mẫu số vẫn là cả tập báo cáo đang lọc.

Hiệu năng: không có bộ lọc thì A1/A9/A10/A11/A12 đọc bảng tính sẵn (mart_symptom_frequency, mart_symptom_onset,
mart_symptom_outcome, mart_symptom_pairs, mart_symptom_by_group); có bộ lọc thì tính trực tiếp trên mart_report_symptom (count(*) vì
(report_key, symptom) là duy nhất). Kết quả được cache theo (endpoint, tham số, as_of).
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import date, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import Connection, text

from api.cache import cached
from api.deps import get_conn, require_role
from api.explore_sql import (
    OUTCOME_COLUMN,
    OUTCOMES,
    Filters,
    get_filters,
    latest_as_of,
    predicates,
    where_sql,
)
from api.schemas.common import Envelope, envelope
from api.schemas.explore import (
    Cooccurrence,
    DimensionValue,
    GroupCell,
    GroupDim,
    Onset,
    OutcomeCell,
    PeriodInfo,
    Summary,
    SymptomFrequency,
    Trend,
)

router = APIRouter(tags=["explore"], dependencies=[Depends(require_role("doctor", "admin"))])

Dimension = Literal[
    "manufacturer", "product", "age_group", "sex", "symptom", "report_year", "outcome"
]

# Ba nhà sản xuất của run_a1 (OTHER và UNKNOWN bị loại khỏi A1, như notebook).
A1_MANUFACTURERS = ("PFIZER-BIONTECH", "MODERNA", "JANSSEN")

# Biểu thức nhóm của A12 (hằng số, khớp macro trong mart_symptom_by_group.sql). `r` = mart_report, `v` = mart_report_vaccine.
GROUP_EXPR = {
    "product": "v.product",
    "manufacturer": "v.manufacturer",
    "dose_series": "v.dose_series",
    "age_group": "r.age_group",
    "sex": "r.sex",
    "report_year": "r.report_year::text",
}


def _run(conn: Connection, endpoint: str, f: Filters, extra: dict, compute) -> tuple[Any, Any]:
    """Cache theo (endpoint, tham số, as_of). Trả về (data, as_of)."""
    as_of = latest_as_of(conn)
    data = cached(endpoint, {**asdict(f), **extra}, as_of, compute)
    return data, as_of


def _rows(conn: Connection, sql: str, params: dict) -> list[dict]:
    return [dict(r) for r in conn.execute(text(sql), params).mappings().all()]


# ---------------------------------------------------------------- dimensions


@router.get(
    "/dimensions/{dim}",
    response_model=Envelope[list[DimensionValue]],
    summary="Giá trị một dimension cho dropdown",
    description=(
        "Giá trị kèm số báo cáo, từ analytics.mart_dimension_value. UNKNOWN luôn có. "
        "`q` lọc theo chuỗi con (không phân biệt hoa thường); `limit` giới hạn số dòng "
        "(triệu chứng có hàng nghìn giá trị nên sắp theo số báo cáo giảm dần)."
    ),
)
def dimension_values(
    dim: Annotated[Dimension, Path(description="Dimension cần liệt kê.")],
    q: str | None = Query(None, max_length=100, description="Lọc theo chuỗi con của giá trị."),
    limit: int = Query(200, ge=1, le=1000),
    conn: Connection = Depends(get_conn),
):
    def compute():
        return _rows(
            conn,
            """
            select value, label, n_reports
            from analytics.mart_dimension_value
            where dimension = :dim
              and (cast(:q as text) is null or strpos(lower(value), lower(:q)) > 0)
            order by sort_order, n_reports desc, value
            limit :limit
            """,
            {"dim": dim, "q": q, "limit": limit},
        )

    data, as_of = _run(conn, "dimensions", Filters(), {"dim": dim, "q": q, "limit": limit}, compute)
    return envelope(data, "analytics.mart_dimension_value", as_of)


# ---------------------------------------------------------------------- trend


def _month_start(d: date) -> date:
    return d.replace(day=1)


def _add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    return date(d.year + m // 12, m % 12 + 1, 1)


def _month_end(d: date) -> date:
    return _add_months(_month_start(d), 1) - timedelta(days=1)


def _default_range(dmin: date, dmax: date, f: Filters) -> tuple[date, date]:
    """6 tháng đủ gần nhất của dữ liệu; nếu có recv_from/recv_to thì dùng, thiếu một đầu lấy biên dữ liệu."""
    if f.recv_from or f.recv_to:
        return f.recv_from or dmin, f.recv_to or dmax
    last_full = (
        _month_start(dmax) if dmax == _month_end(dmax) else _add_months(_month_start(dmax), -1)
    )
    start = _add_months(last_full, -5)
    if start < _month_start(dmin) or last_full < _month_start(dmin):
        return dmin, dmax  # dữ liệu chưa đủ 6 tháng đủ: dùng toàn bộ
    return start, _month_end(last_full)


def _periods(conn: Connection, f: Filters) -> dict | None:
    """Kỳ hiện tại và kỳ liền trước. Mặc định: 6 tháng đủ gần nhất vs 6 tháng liền trước. None khi chưa có dữ liệu."""
    dmin, dmax = conn.execute(
        text("select min(recvdate), max(recvdate) from analytics.mart_report")
    ).one()
    if dmin is None:
        return None
    cur_from, cur_to = _default_range(dmin, dmax, f)
    if cur_from > cur_to:
        raise HTTPException(422, "recv_from phải nhỏ hơn hoặc bằng recv_to.")
    prev_to = cur_from - timedelta(days=1)
    if cur_from.day == 1 and cur_to == _month_end(cur_to):
        # kỳ gồm các tháng nguyên: kỳ trước là đúng ngần ấy tháng nguyên liền trước (6 tháng -> 6 tháng)
        months = (cur_to.year - cur_from.year) * 12 + cur_to.month - cur_from.month + 1
        prev_from = _add_months(cur_from, -months)
    else:
        length = (cur_to - cur_from).days + 1
        prev_from = prev_to - timedelta(days=length - 1)
    return {
        "dmin": dmin,
        "dmax": dmax,
        "cur_from": cur_from,
        "cur_to": cur_to,
        "prev_from": prev_from,
        "prev_to": prev_to,
    }


def _period_out(per: dict | None) -> dict:
    if per is None:
        return {
            "current": {"start": None, "end": None},
            "previous": {"start": None, "end": None},
            "data_min": None,
            "data_max": None,
        }
    return {
        "current": {"start": per["cur_from"], "end": per["cur_to"]},
        "previous": {"start": per["prev_from"], "end": per["prev_to"]},
        "data_min": per["dmin"],
        "data_max": per["dmax"],
    }


def _trend(conn: Connection, f: Filters) -> dict:
    empty = {
        "current": {"start": None, "end": None},
        "previous": {"start": None, "end": None},
        "total": 0,
        "previous_total": 0,
        "delta": 0,
        "delta_pct": None,
        "all_reports": 0,
        "previous_all_reports": 0,
        "series": [],
    }
    per = _periods(conn, f)
    if per is None:
        return empty
    cur_from, cur_to = per["cur_from"], per["cur_to"]
    prev_from, prev_to, dmax = per["prev_from"], per["prev_to"], per["dmax"]

    # recv_from/recv_to đã thành hai kỳ; các bộ lọc còn lại áp cho cả hai kỳ. symptom lọc tập báo cáo.
    clauses, p = predicates(f.without_range(), "r", symptom_filters_cohort=True)
    p |= {
        "cur_from": cur_from,
        "cur_to": cur_to,
        "prev_from": prev_from,
        "prev_to": prev_to,
        "data_max": dmax,
    }
    periods = """
        periods as (
            select 'current' as period, cast(:cur_from as date) as d_from, cast(:cur_to as date) as d_to
            union all
            select 'previous', cast(:prev_from as date), cast(:prev_to as date)
        )
    """
    series = _rows(
        conn,
        f"""
        with {periods},
        months as (
            select p.period, p.d_from, p.d_to, gs::date as m,
                   (row_number() over (partition by p.period order by gs) - 1)::int as idx
            from periods p
            cross join lateral generate_series(
                date_trunc('month', p.d_from), date_trunc('month', p.d_to), interval '1 month'
            ) as gs
        ),
        counts as (
            select p.period, date_trunc('month', r.recvdate)::date as m, count(*)::bigint as n
            from analytics.mart_report r
            join periods p on r.recvdate between p.d_from and p.d_to
            {where_sql(clauses)}
            group by 1, 2
        )
        select m.period, m.m as recv_month, m.idx as month_index, coalesce(c.n, 0)::bigint as n_reports,
               (m.m < m.d_from
                or (m.m + interval '1 month' - interval '1 day')::date > m.d_to
                or (m.m + interval '1 month' - interval '1 day')::date > cast(:data_max as date)) as is_partial
        from months m
        left join counts c on c.period = m.period and c.m = m.m
        order by (m.period = 'current') desc, m.m
        """,
        p,
    )
    all_counts = dict(
        conn.execute(
            text(
                f"""
                with {periods}
                select p.period, count(*)::bigint
                from analytics.mart_report r join periods p on r.recvdate between p.d_from and p.d_to
                group by 1
                """
            ),
            {k: p[k] for k in ("cur_from", "cur_to", "prev_from", "prev_to")},
        ).all()
    )
    total = sum(s["n_reports"] for s in series if s["period"] == "current")
    previous_total = sum(s["n_reports"] for s in series if s["period"] == "previous")
    return {
        "current": {"start": cur_from, "end": cur_to},
        "previous": {"start": prev_from, "end": prev_to},
        "total": total,
        "previous_total": previous_total,
        "delta": total - previous_total,
        "delta_pct": (
            round(100.0 * (total - previous_total) / previous_total, 3) if previous_total else None
        ),
        "all_reports": all_counts.get("current", 0),
        "previous_all_reports": all_counts.get("previous", 0),
        "series": series,
    }


@router.get(
    "/explore/trend",
    response_model=Envelope[Trend],
    summary="Xu hướng số báo cáo theo tháng nhận (recvdate), so với kỳ liền trước",
    description=(
        "Số báo cáo khác nhau theo tháng `recvdate` (ngày VAERS nhận báo cáo, khác thời điểm ta nạp dữ liệu) cho "
        "kỳ hiện tại và kỳ liền trước có độ dài bằng nhau (kỳ gồm các tháng nguyên thì kỳ trước là đúng ngần ấy tháng nguyên; kỳ lẻ thì bằng số ngày). Mặc định kỳ hiện tại là 6 tháng đủ gần nhất của dữ liệu; "
        "có `recv_from`/`recv_to` thì dùng chúng (thiếu một đầu thì lấy biên dữ liệu). Core chỉ có recvdate năm 2021, "
        "nên không so cùng kỳ năm trước. `delta_pct` là null khi kỳ trước bằng 0; `is_partial` đánh dấu tháng chưa đủ.\n\n"
        "Ở endpoint này `symptom` LỌC TẬP BÁO CÁO (chỉ báo cáo có triệu chứng đó), cùng các bộ lọc còn lại. "
        "`all_reports` là mẫu số: mọi báo cáo trong kỳ, không áp bộ lọc nào ngoài ngày. Số báo cáo, không phải tỷ lệ mắc."
    ),
)
def trend(f: Filters = Depends(get_filters), conn: Connection = Depends(get_conn)):
    data, as_of = _run(conn, "trend", f, {}, lambda: _trend(conn, f))
    env = envelope(data, "analytics.mart_report", as_of)
    env["meta"]["row_count"] = len(data["series"])
    return env


@router.get(
    "/explore/period",
    response_model=Envelope[PeriodInfo],
    summary="Kỳ hiệu lực của trang Khám phá (kỳ hiện tại và kỳ liền trước)",
    description=(
        "Khoảng `recvdate` mà MỌI biểu đồ của trang phải dùng. Mặc định là 6 tháng đủ gần nhất của dữ liệu và 6 tháng "
        "liền trước; có `recv_from`/`recv_to` thì dùng chúng (thiếu một đầu thì lấy biên dữ liệu), kỳ lẻ thì kỳ trước "
        "dài bằng số ngày. Trang gọi endpoint này trước rồi truyền khoảng ngày tường minh cho mọi endpoint khác để "
        "chỉ có một kỳ trên cả trang. `recvdate` là ngày VAERS nhận báo cáo, khác thời điểm ta nạp dữ liệu (`meta.as_of`)."
    ),
)
def period(f: Filters = Depends(get_filters), conn: Connection = Depends(get_conn)):
    data, as_of = _run(
        conn, "period", f.without_other(), {}, lambda: _period_out(_periods(conn, f))
    )
    return envelope(data, "analytics.mart_report", as_of)


def _summary(conn: Connection, f: Filters) -> dict:
    per = _periods(conn, f)
    empty = {
        "period": {"start": None, "end": None},
        "reports": 0,
        "serious_reports": 0,
        "serious_pct": None,
        "hospitalized": 0,
        "er_visit": 0,
        "life_threatening": 0,
        "disability": 0,
        "death": 0,
    }
    if per is None:
        return empty
    clauses, p = predicates(f.without_range(), "r", symptom_filters_cohort=True)
    clauses.insert(0, "r.recvdate between :d_from and :d_to")
    p |= {"d_from": per["cur_from"], "d_to": per["cur_to"]}
    row = (
        conn.execute(
            text(
                f"""
                select count(*)::bigint as reports,
                       count(*) filter (
                           where r.hospital or r.life_threatening or r.disabled or r.died
                       )::bigint as serious_reports,
                       count(*) filter (where r.hospital)::bigint as hospitalized,
                       count(*) filter (where r.er_visit)::bigint as er_visit,
                       count(*) filter (where r.life_threatening)::bigint as life_threatening,
                       count(*) filter (where r.disabled)::bigint as disability,
                       count(*) filter (where r.died)::bigint as death
                from analytics.mart_report r{where_sql(clauses)}
                """
            ),
            p,
        )
        .mappings()
        .one()
    )
    out = dict(row)
    out["period"] = {"start": per["cur_from"], "end": per["cur_to"]}
    out["serious_pct"] = 100.0 * out["serious_reports"] / out["reports"] if out["reports"] else None
    return out


@router.get(
    "/explore/summary",
    response_model=Envelope[Summary],
    summary="Tóm tắt kỳ hiện tại: số báo cáo và % báo cáo nghiêm trọng",
    description=(
        "Số báo cáo khác nhau trong kỳ hiện tại (cùng kỳ với /explore/period) và số báo cáo có ít nhất một cờ nghiêm "
        "trọng. NGHIÊM TRỌNG = nhập viện HOẶC đe dọa tính mạng HOẶC khuyết tật HOẶC tử vong; đi cấp cứu KHÔNG tính. "
        "Mẫu số của `serious_pct` là `reports` (báo cáo trong kỳ theo bộ lọc). Ở endpoint này `symptom` LỌC TẬP BÁO CÁO "
        "(như /explore/trend). Cờ trong báo cáo không phải kết luận nhân quả."
    ),
)
def summary(f: Filters = Depends(get_filters), conn: Connection = Depends(get_conn)):
    data, as_of = _run(conn, "summary", f, {}, lambda: _summary(conn, f))
    return envelope(data, "analytics.mart_report", as_of)


# ------------------------------------------------------------------------- A1


def _a1(conn: Connection, f: Filters, top_n: int, *, fast: bool = True) -> list[dict]:
    if fast and f.unfiltered:
        return _rows(
            conn,
            """
            select symptom, manufacturer, n_reports, denominator, pct
            from analytics.mart_symptom_frequency
            where symptom_rank <= :top_n
            order by symptom, manufacturer
            """,
            {"top_n": top_n},
        )
    cw, cp = predicates(f, "r")
    sw, sp = predicates(f, "s")
    if f.symptom:
        sw.append("s.symptom = :symptom")
        sp["symptom"] = f.symptom
    return _rows(
        conn,
        f"""
        with cohort as (select r.report_key from analytics.mart_report r{where_sql(cw)}),
        rm as (
            select distinct v.report_key, v.manufacturer
            from analytics.mart_report_vaccine v
            join cohort c on c.report_key = v.report_key
            where v.manufacturer = any(:manufacturers)
              and (cast(:manufacturer as text) is null or v.manufacturer = :manufacturer)
        ),
        totals as (select manufacturer, count(*) as total from rm group by manufacturer),
        chosen as (
            select s.symptom_key, s.symptom
            from analytics.mart_report_symptom s{where_sql(sw)}
            group by s.symptom_key, s.symptom
            order by count(*) desc, s.symptom_key
            limit :top_n
        )
        select ch.symptom, rm.manufacturer,
               count(*)::bigint as n_reports,
               t.total::bigint as denominator,
               round(100.0 * count(*) / nullif(t.total, 0), 3)::float8 as pct
        from analytics.mart_report_symptom s
        join chosen ch on ch.symptom_key = s.symptom_key
        join rm on rm.report_key = s.report_key
        join totals t on t.manufacturer = rm.manufacturer
        group by ch.symptom, rm.manufacturer, t.total
        order by ch.symptom, rm.manufacturer
        """,
        {
            **cp,
            **sp,
            "manufacturers": list(A1_MANUFACTURERS),
            "manufacturer": f.manufacturer,
            "top_n": top_n,
        },
    )


@router.get(
    "/explore/symptom-frequency",
    response_model=Envelope[list[SymptomFrequency]],
    summary="A1: triệu chứng thường gặp theo nhà sản xuất",
    description=(
        "Top `top_n` triệu chứng (xếp theo số báo cáo khác nhau trong tập đang lọc) x nhà sản xuất "
        "PFIZER-BIONTECH / MODERNA / JANSSEN (OTHER, UNKNOWN bị loại như run_a1). "
        "Mẫu số mỗi nhà sản xuất = số báo cáo khác nhau có vắc xin của hãng đó trong tập đang lọc; "
        "một báo cáo ghi nhiều hãng được tính ở từng hãng. Đây là số báo cáo, không phải tỷ lệ mắc.\n\n"
        "`symptom` CHỌN TRIỆU CHỨNG ĐƯỢC HIỂN THỊ (thay cho top N); mẫu số vẫn là cả tập đang lọc. "
        "`manufacturer` còn giới hạn các hãng được hiển thị. Không có bộ lọc: đọc mart_symptom_frequency."
    ),
)
def symptom_frequency(
    top_n: int = Query(10, ge=1, le=50),
    f: Filters = Depends(get_filters),
    conn: Connection = Depends(get_conn),
):
    data, as_of = _run(conn, "a1", f, {"top_n": top_n}, lambda: _a1(conn, f, top_n))
    return envelope(data, "analytics.mart_report_symptom", as_of)


# ------------------------------------------------------------------------- A9

_ONSET_COLS = (
    "symptom, report_count, min_days, q1_days, median_days, q3_days, max_days, lower_whisker, upper_whisker, "
    "reports_0_1_day, reports_2_7_days, reports_8_30_days, reports_over_30_days"
)


def _onset_stats(
    conn: Connection, f: Filters, *, only_symptom: bool, fast: bool = True
) -> list[dict]:
    """Thống kê khởi phát: top 5 (only_symptom=False) hoặc đúng `f.symptom` (True). numdays đã loại ngày không hợp lệ."""
    if fast and not only_symptom and f.unfiltered_except_symptom:
        return _rows(
            conn,
            f"select {_ONSET_COLS} from analytics.mart_symptom_onset where symptom_rank <= 5 order by symptom_rank",
            {},
        )
    clauses, p = predicates(f, "s")
    clauses.insert(0, "s.numdays is not null")
    if only_symptom:
        clauses.append("s.symptom = :sel")
        p["sel"] = f.symptom
    p["lim"] = 1 if only_symptom else 5
    return _rows(
        conn,
        f"""
        with v as (
            select s.symptom_key, s.symptom, s.numdays as d
            from analytics.mart_report_symptom s{where_sql(clauses)}
        ),
        chosen as (
            select symptom_key, symptom, count(*)::bigint as report_count
            from v group by symptom_key, symptom
            order by report_count desc, symptom
            limit :lim
        ),
        q as (
            select c.symptom_key, c.symptom, c.report_count,
                   min(v.d) as min_days,
                   percentile_cont(0.25) within group (order by v.d) as q1_days,
                   percentile_cont(0.50) within group (order by v.d) as median_days,
                   percentile_cont(0.75) within group (order by v.d) as q3_days,
                   max(v.d) as max_days,
                   count(*) filter (where v.d between 0 and 1)::bigint as reports_0_1_day,
                   count(*) filter (where v.d between 2 and 7)::bigint as reports_2_7_days,
                   count(*) filter (where v.d between 8 and 30)::bigint as reports_8_30_days,
                   count(*) filter (where v.d > 30)::bigint as reports_over_30_days
            from chosen c join v on v.symptom_key = c.symptom_key
            group by c.symptom_key, c.symptom, c.report_count
        )
        select q.symptom, q.report_count, q.min_days, q.q1_days, q.median_days, q.q3_days, q.max_days,
               min(v.d) filter (where v.d >= q.q1_days - 1.5 * (q.q3_days - q.q1_days)) as lower_whisker,
               max(v.d) filter (where v.d <= q.q3_days + 1.5 * (q.q3_days - q.q1_days)) as upper_whisker,
               q.reports_0_1_day, q.reports_2_7_days, q.reports_8_30_days, q.reports_over_30_days
        from q join v on v.symptom_key = q.symptom_key
        group by q.symptom, q.report_count, q.min_days, q.q1_days, q.median_days, q.q3_days, q.max_days,
                 q.reports_0_1_day, q.reports_2_7_days, q.reports_8_30_days, q.reports_over_30_days
        order by q.report_count desc, q.symptom
        """,
        p,
    )


def _a9(conn: Connection, f: Filters, *, fast: bool = True) -> dict:
    rw, rp = predicates(f, "r")
    cohort, valid = conn.execute(
        text(
            "select count(*), count(*) filter (where r.numdays is not null) "
            f"from analytics.mart_report r{where_sql(rw)}"
        ),
        rp,
    ).one()
    selected = None
    histogram = None
    if f.symptom:
        sel = _onset_stats(conn, f, only_symptom=True)
        selected = sel[0] if sel else None
        hw, hp = predicates(f, "s")
        hw = ["s.numdays is not null", "s.symptom = :sel", *hw]
        hp["sel"] = f.symptom
        histogram = _rows(
            conn,
            "select s.numdays::int as day, count(*)::bigint as n_reports "
            f"from analytics.mart_report_symptom s{where_sql(hw)} group by s.numdays order by s.numdays",
            hp,
        )
    return {
        "cohort_reports": cohort,
        "valid_onset_reports": valid,
        "top": _onset_stats(conn, f, only_symptom=False, fast=fast),
        "selected": selected,
        "histogram": histogram,
    }


@router.get(
    "/explore/onset",
    response_model=Envelope[Onset],
    summary="A9: thời gian từ tiêm đến khởi phát (tứ phân vị) của 5 triệu chứng hàng đầu",
    description=(
        "Với 5 triệu chứng có nhiều báo cáo nhất (trong số báo cáo có ngày tiêm và ngày khởi phát hợp lệ, khởi phát "
        "không trước ngày tiêm): min, Q1, trung vị, Q3, max (percentile_cont trong SQL), râu theo 1,5 IQR và số báo cáo "
        "theo khoảng 0-1, 2-7, 8-30, >30 ngày. Khởi phát tính ở mức báo cáo vì VAERS không có ngày riêng cho từng "
        "triệu chứng. Mẫu số: `cohort_reports` (tập đang lọc) và `valid_onset_reports` (có ngày hợp lệ).\n\n"
        "`symptom` CHỌN TRIỆU CHỨNG ĐƯỢC HIỂN THỊ: trả thêm thống kê và histogram theo từng ngày cho triệu chứng đó; "
        "5 triệu chứng hàng đầu và mẫu số vẫn tính trên cả tập đang lọc. Không có bộ lọc (trừ `symptom`): top 5 đọc mart_symptom_onset. "
        "Số báo cáo, không phải tỷ lệ mắc."
    ),
)
def onset(f: Filters = Depends(get_filters), conn: Connection = Depends(get_conn)):
    data, as_of = _run(conn, "a9", f, {}, lambda: _a9(conn, f))
    env = envelope(data, "analytics.mart_report_symptom", as_of)
    env["meta"]["row_count"] = len(data["top"])
    return env


# ------------------------------------------------------------------------ A10


def _a10(
    conn: Connection,
    f: Filters,
    top_n: int,
    onset_min: int | None,
    onset_max: int | None,
    *,
    fast: bool = True,
) -> list[dict]:
    order = {o: i for i, o in enumerate(OUTCOMES)}
    if fast and f.unfiltered and onset_min is None and onset_max is None:
        rows = _rows(
            conn,
            """
            select symptom, symptom_rank, outcome, n_reports, denominator, pct
            from analytics.mart_symptom_outcome
            where symptom_rank <= :top_n
            """,
            {"top_n": top_n},
        )
        rows.sort(key=lambda r: (r["symptom_rank"], order[r["outcome"]]))
        return rows
    clauses, p = predicates(f, "s")
    if f.symptom:
        clauses.append("s.symptom = :symptom")
        p["symptom"] = f.symptom
    if onset_min is not None:
        clauses.append("s.numdays >= :onset_min")
        p["onset_min"] = onset_min
    if onset_max is not None:
        clauses.append("s.numdays <= :onset_max")
        p["onset_max"] = onset_max
    flags = ", ".join(
        f"count(*) filter (where s.{col})::bigint as {name}" for name, col in OUTCOME_COLUMN.items()
    )
    base = _rows(
        conn,
        f"""
        select s.symptom, count(*)::bigint as denominator, {flags}
        from analytics.mart_report_symptom s{where_sql(clauses)}
        group by s.symptom_key, s.symptom
        order by denominator desc, s.symptom
        limit :top_n
        """,
        {**p, "top_n": top_n},
    )
    cells = []
    for rank, r in enumerate(base, start=1):
        for o in OUTCOMES:
            n = r[o]
            cells.append(
                {
                    "symptom": r["symptom"],
                    "symptom_rank": rank,
                    "outcome": o,
                    "n_reports": n,
                    "denominator": r["denominator"],
                    "pct": 100.0 * n / r["denominator"] if r["denominator"] else None,
                }
            )
    return cells


@router.get(
    "/explore/outcomes",
    response_model=Envelope[list[OutcomeCell]],
    summary="A10: tỷ lệ báo cáo có cờ kết cục theo triệu chứng",
    description=(
        "Với top `top_n` triệu chứng trong tập đang lọc: số báo cáo (a) trên số báo cáo có triệu chứng (b) và % "
        "cho từng cờ nhập viện, cấp cứu, đe dọa tính mạng, tàn tật, tử vong. Mẫu số từng triệu chứng = số báo cáo "
        "khác nhau có triệu chứng đó trong tập đang lọc. `onset_min_days`/`onset_max_days` giới hạn số ngày từ tiêm "
        "đến khởi phát (bỏ qua báo cáo thiếu ngày hợp lệ).\n\n"
        "`symptom` CHỌN TRIỆU CHỨNG ĐƯỢC HIỂN THỊ (chỉ trả triệu chứng đó). `outcome` vẫn lọc tập báo cáo. "
        "Đây là cờ trong báo cáo, không phải kết luận nhân quả. Không có bộ lọc: đọc mart_symptom_outcome."
    ),
)
def outcomes(
    top_n: int = Query(10, ge=1, le=50),
    onset_min_days: int | None = Query(None, ge=0),
    onset_max_days: int | None = Query(None, ge=0),
    f: Filters = Depends(get_filters),
    conn: Connection = Depends(get_conn),
):
    if (
        onset_min_days is not None
        and onset_max_days is not None
        and onset_min_days > onset_max_days
    ):
        raise HTTPException(422, "onset_min_days phải nhỏ hơn hoặc bằng onset_max_days.")
    data, as_of = _run(
        conn,
        "a10",
        f,
        {"top_n": top_n, "onset_min_days": onset_min_days, "onset_max_days": onset_max_days},
        lambda: _a10(conn, f, top_n, onset_min_days, onset_max_days),
    )
    return envelope(data, "analytics.mart_report_symptom", as_of)


# ------------------------------------------------------------------------ A11


def _a11(conn: Connection, f: Filters, top_n: int, metric: str, *, fast: bool = True) -> dict:
    if fast and f.unfiltered:
        pairs = _rows(
            conn,
            """
            select symptom_a, symptom_b, rank_a, rank_b, co_reports, reports_with_a, reports_with_b, total_reports
            from analytics.mart_symptom_pairs where rank_a <= :n and rank_b <= :n
            """,
            {"n": top_n},
        )
        syms: dict[int, tuple[str, int]] = {}
        for r in pairs:
            syms[r["rank_a"]] = (r["symptom_a"], r["reports_with_a"])
            syms[r["rank_b"]] = (r["symptom_b"], r["reports_with_b"])
        co = {(r["rank_a"], r["rank_b"]): r["co_reports"] for r in pairs}
        total = pairs[0]["total_reports"] if pairs else 0
        ranked = sorted(syms.items())
    else:
        sw, sp = predicates(f, "s")
        rw, rp = predicates(f, "r")
        total = conn.execute(
            text(f"select count(*) from analytics.mart_report r{where_sql(rw)}"), rp
        ).scalar()
        rows = _rows(
            conn,
            f"""
            with filtered as (
                select s.report_key, s.symptom_key, s.symptom
                from analytics.mart_report_symptom s{where_sql(sw)}
            ),
            top as (
                select symptom_key, symptom, count(*)::bigint as reports,
                       (row_number() over (order by count(*) desc, symptom_key))::int as rnk
                from filtered group by symptom_key, symptom
                order by reports desc, symptom_key limit :n
            ),
            sel as (select f.report_key, t.rnk from filtered f join top t on t.symptom_key = f.symptom_key)
            select 0 as kind, rnk as ra, 0 as rb, symptom, reports as n from top
            union all
            select 1, a.rnk, b.rnk, null, count(*)::bigint
            from sel a join sel b on b.report_key = a.report_key and b.rnk > a.rnk
            group by a.rnk, b.rnk
            """,
            {**sp, "n": top_n},
        )
        ranked = sorted((r["ra"], (r["symptom"], r["n"])) for r in rows if r["kind"] == 0)
        co = {(r["ra"], r["rb"]): r["n"] for r in rows if r["kind"] == 1}
    cells = []
    for ra, (a, na) in ranked:
        for rb, (b, nb) in ranked:
            if ra == rb:
                n, lift = na, None
            else:
                n = co.get((min(ra, rb), max(ra, rb)), 0)
                support_ab = n / total if total else 0.0
                denom = (na / total) * (nb / total) if total else 0.0
                lift = support_ab / denom if denom > 0 else 0.0
            cells.append(
                {
                    "x": a,
                    "y": b,
                    "co_reports": n,
                    "value": float(n) if metric == "count" else lift,
                    "support": n / total if total else 0.0,
                    "p_y_given_x": n / na if na else None,
                    "lift": lift,
                }
            )
    if f.symptom:
        cells = [c for c in cells if f.symptom in (c["x"], c["y"])]
    return {
        "metric": metric,
        "total_reports": total,
        "symptoms": [{"symptom": s, "rank": i, "n_reports": n} for i, (s, n) in ranked],
        "cells": cells,
    }


@router.get(
    "/explore/cooccurrence",
    response_model=Envelope[Cooccurrence],
    summary="A11: triệu chứng cùng xuất hiện trong một báo cáo (ma trận top N x top N)",
    description=(
        "Ma trận top `top_n` triệu chứng (2-30). `metric=count`: số báo cáo có cả hai (đường chéo: số báo cáo có "
        "triệu chứng); `metric=lift`: lift = support / (support_x * support_y), lớn hơn 1 là cùng xuất hiện nhiều hơn "
        "kỳ vọng nếu độc lập. Mẫu số của support và lift là `total_reports` = số báo cáo khác nhau trong tập đang lọc "
        "(như run_a11). Đây là đồng xuất hiện trong báo cáo, không phải quan hệ nhân quả.\n\n"
        "`symptom` CHỌN TRIỆU CHỨNG ĐƯỢC HIỂN THỊ: chỉ giữ các ô có triệu chứng đó ở hàng hoặc cột (trong top N); "
        "mẫu số vẫn là cả tập đang lọc. Không có bộ lọc: đọc mart_symptom_pairs."
    ),
)
def cooccurrence(
    top_n: int = Query(10, ge=2, le=30),
    metric: Literal["count", "lift"] = Query("count"),
    f: Filters = Depends(get_filters),
    conn: Connection = Depends(get_conn),
):
    data, as_of = _run(
        conn, "a11", f, {"top_n": top_n, "metric": metric}, lambda: _a11(conn, f, top_n, metric)
    )
    env = envelope(
        data,
        "analytics.mart_symptom_pairs" if f.unfiltered else "analytics.mart_report_symptom",
        as_of,
    )
    env["meta"]["row_count"] = len(data["cells"])
    return env


# ------------------------------------------------------------------------ A12


def _a12(
    conn: Connection, f: Filters, x: str, y: str, top_n: int, *, fast: bool = True
) -> list[dict]:
    if fast and f.unfiltered:
        return _rows(
            conn,
            """
            select group_x, group_y, symptom, group_reports, symptom_reports, pct
            from analytics.mart_symptom_by_group
            where dim_x = :x and dim_y = :y and symptom_rank <= :top_n
            order by group_x, group_y, symptom
            """,
            {"x": x, "y": y, "top_n": top_n},
        )
    rw, rp = predicates(f, "r")
    sw, sp = predicates(f, "s")
    if f.symptom:
        sw.append("s.symptom = :symptom")
        sp["symptom"] = f.symptom
    vjoin = ""
    if f.manufacturer:
        vjoin += " and v.manufacturer = :manufacturer"
    if f.product:
        vjoin += " and v.product = :product"
    return _rows(
        conn,
        f"""
        with r as (
            select r.report_key, r.age_group, r.sex, r.report_year
            from analytics.mart_report r{where_sql(rw)}
        ),
        rg as (
            select distinct r.report_key, {GROUP_EXPR[x]} as gx, {GROUP_EXPR[y]} as gy
            from r
            left join analytics.mart_report_vaccine v on v.report_key = r.report_key{vjoin}
        ),
        gc as (select gx, gy, count(*)::bigint as n from rg group by gx, gy),
        chosen as (
            select s.symptom_key, s.symptom
            from analytics.mart_report_symptom s{where_sql(sw)}
            group by s.symptom_key, s.symptom
            order by count(*) desc, s.symptom
            limit :top_n
        ),
        sc as (
            select g.gx, g.gy, s.symptom_key, count(*)::bigint as n
            from rg g
            join analytics.mart_report_symptom s on s.report_key = g.report_key
            join chosen ch on ch.symptom_key = s.symptom_key
            group by g.gx, g.gy, s.symptom_key
        )
        select gc.gx as group_x, gc.gy as group_y, ch.symptom,
               gc.n as group_reports,
               coalesce(sc.n, 0)::bigint as symptom_reports,
               100.0 * coalesce(sc.n, 0) / nullif(gc.n, 0) as pct
        from gc
        cross join chosen ch
        left join sc on sc.gx = gc.gx and sc.gy = gc.gy and sc.symptom_key = ch.symptom_key
        order by gc.gx, gc.gy, ch.symptom
        """,
        {**rp, **sp, "top_n": top_n},
    )


@router.get(
    "/explore/by-group",
    response_model=Envelope[list[GroupCell]],
    summary="A12: % báo cáo có triệu chứng theo hai chiều nhóm",
    description=(
        "Với top `top_n` triệu chứng, % báo cáo của từng nhóm (x, y) có triệu chứng đó, kèm số báo cáo của nhóm "
        "(mẫu số) và số báo cáo có triệu chứng. x và y thuộc product, manufacturer, dose_series, age_group, sex, "
        "report_year và phải khác nhau. Một báo cáo ghi nhiều vắc xin thuộc nhiều nhóm product/manufacturer/dose_series, "
        "nên tổng các nhóm có thể vượt tổng báo cáo. UNKNOWN được giữ. Đây là số báo cáo, không phải tỷ lệ mắc.\n\n"
        "`symptom` CHỌN TRIỆU CHỨNG ĐƯỢC HIỂN THỊ (thay cho top N); mẫu số vẫn là số báo cáo của nhóm trong tập "
        "đang lọc. `manufacturer`/`product` còn giới hạn các nhóm vắc xin được tính. Không có bộ lọc: đọc "
        "mart_symptom_by_group (top_n tối đa 20)."
    ),
)
def by_group(
    x: GroupDim = Query("age_group"),
    y: GroupDim = Query("sex"),
    top_n: int = Query(10, ge=1, le=20),
    f: Filters = Depends(get_filters),
    conn: Connection = Depends(get_conn),
):
    if x == y:
        raise HTTPException(422, "x và y phải là hai chiều khác nhau.")
    data, as_of = _run(
        conn, "a12", f, {"x": x, "y": y, "top_n": top_n}, lambda: _a12(conn, f, x, y, top_n)
    )
    return envelope(
        data,
        "analytics.mart_symptom_by_group" if f.unfiltered else "analytics.mart_report_symptom",
        as_of,
    )
