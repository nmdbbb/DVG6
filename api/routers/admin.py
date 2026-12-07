"""Trung tâm vận hành dữ liệu (chỉ vai trò admin): tóm tắt, lô nạp, giải thích thay đổi số báo cáo, theo dõi mô hình.

Chỉ đọc analytics + meta (role api_reader). Ngoại lệ duy nhất cần ghi: POST /admin/model/decision chèn một dòng vào
ops.model_decision; nó chỉ GHI LẠI quyết định, không promote mô hình. Khi cơ sở dữ liệu chỉ đọc (kho Neon) hoặc thiếu bảng
ops, việc ghi trả 503 kèm thông báo tiếng Việt; các endpoint đọc vẫn chạy.

recvdate (ngày VAERS nhận báo cáo) khác meta.ingestion_batch.started_at/finished_at (lúc ta nạp dữ liệu).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Annotated, Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError

from api.cache import cached
from api.deps import get_conn, require_role
from api.schemas.admin import (
    AdminBatch,
    AdminBatchDetail,
    AdminSummary,
    ChangeExplanation,
    ContributorPage,
    Decision,
    DecisionIn,
    RegistryModel,
    ShiftRow,
)
from api.schemas.auth import CurrentUser
from api.schemas.common import Envelope, envelope
from api.services import uc8
from api.services.ops import batch_rows, layer_rows, quality_run_rows
from api.services.query import fetch_rows, latest_as_of
from api.services.uc8_release import TARGET as UC8_TARGET

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_role("admin"))])

SCOPE_NOTE = (
    "Giải thích chênh lệch số báo cáo giữa hai kỳ theo ngày VAERS nhận (recvdate). Đây không phải thay đổi của kho giữa hai "
    "lần nạp (chưa có snapshot các lần publish trước) và không nêu nguyên nhân y khoa."
)
UNKNOWN_BATCH = "none"
READ_ONLY_MESSAGE = (
    "Cơ sở dữ liệu hiện chỉ đọc hoặc chưa có bảng ops.model_decision nên chưa ghi được quyết định. "
    "Quyết định chỉ ghi được trên PostgreSQL local hoặc máy chủ demo đã chạy make migrate."
)

# Cột nhóm của view drivers (hằng số; `by` đã được Literal giới hạn). Hai nhóm này loại trừ nhau trong một báo cáo nên các phần
# cộng đúng bằng delta. KHÔNG dùng manufacturer: một báo cáo có thể ghi nhiều hãng nên các phần không cộng lại bằng delta.
DRIVER_COLUMN = {"age_group": "s.age_group", "sex": "s.sex"}


# ---------------------------------------------------------------------------- summary


def _scalar(conn: Connection, sql: str, params: dict | None = None):
    return conn.execute(text(sql), params or {}).scalar()


def _pct(n: int | None, d: int | None) -> float | None:
    return 100.0 * n / d if n is not None and d else None


def _report_flow(conn: Connection) -> dict:
    raw = next(
        (
            r
            for r in layer_rows(conn)
            if (r["schema_name"], r["table_name"]) == ("raw", "vaers_data")
        ),
        None,
    )
    core = _scalar(conn, "select count(*) from analytics.mart_report")
    dup = _scalar(conn, "select count(*) from analytics.mart_report_duplicate")
    raw_rows = raw["row_count"] if raw else None
    out = raw_rows - core - dup if raw_rows is not None else None
    if out is not None and out < 0:  # profile cũ hơn transform: không đối soát được
        out = None
    return {
        "raw_rows": raw_rows,
        "core_reports": core,
        "deduplicated": dup,
        "out_of_scope": out,
        "pct_out_of_scope": _pct(out, raw_rows),
        "pct_deduplicated": _pct(dup, raw_rows),
        "pct_core": _pct(core, raw_rows),
        "raw_profiled_at": raw["profiled_at"] if raw else None,
    }


def _model_summary(conn: Connection) -> dict:
    row = (
        conn.execute(
            text(
                "select model_version, target from analytics.model_registry where status = 'active'"
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        return {
            "active_model_version": None,
            "target": None,
            "shift_alerts": 0,
            "current_window": None,
        }
    window = _scalar(
        conn,
        "select max(current_window) from analytics.model_shift where model_version = :v",
        {"v": row["model_version"]},
    )
    alerts = (
        _scalar(
            conn,
            "select count(*) from analytics.model_shift "
            "where model_version = :v and current_window = :w and alert",
            {"v": row["model_version"], "w": window},
        )
        if window
        else 0
    )
    return {
        "active_model_version": row["model_version"],
        "target": row["target"],
        "shift_alerts": alerts,
        "current_window": window,
    }


@router.get(
    "/summary",
    response_model=Envelope[AdminSummary],
    summary="Tóm tắt vận hành: lô gần nhất, cổng chất lượng, dòng chảy báo cáo, mô hình",
    description=(
        "Dòng chảy báo cáo: raw_rows (profile của raw.vaers_data) = core_reports + deduplicated + out_of_scope. `out_of_scope` "
        "là báo cáo ngoài phạm vi nghiên cứu (năm, loại vắc xin, không có triệu chứng), không phải dữ liệu xấu; "
        "`deduplicated` là báo cáo trong phạm vi bị loại vì trùng lặp (rule_version 1)."
    ),
)
def summary(conn: Connection = Depends(get_conn)):
    batches = batch_rows(conn, limit=1)
    runs = quality_run_rows(conn, 1)
    quality = None
    if runs:
        quality = {**runs[0], "passed": runs[0]["n_error_failed"] == 0}
    data = {
        "latest_batch": batches[0] if batches else None,
        "quality": quality,
        "reports": _report_flow(conn),
        "model": _model_summary(conn),
    }
    return envelope(data, "meta.ingestion_batch, meta.quality_run, analytics.*", latest_as_of(conn))


# ---------------------------------------------------------------------------- batches


def _with_counts(row: dict) -> dict:
    fetched, new = row["rows_fetched"], row["row_count"]
    skipped = max(fetched - new, 0) if fetched is not None and new is not None else None
    return {**row, "new_rows": new, "duplicates_skipped": skipped}


@router.get(
    "/batches",
    response_model=Envelope[list[AdminBatch]],
    summary="Lô nạp gần nhất (mới nhất trước)",
)
def batches(limit: int = Query(50, ge=1, le=500), conn: Connection = Depends(get_conn)):
    rows = [_with_counts(r) for r in batch_rows(conn, limit=limit)]
    return envelope(rows, "meta.ingestion_batch", rows[0]["started_at"] if rows else None)


@router.get(
    "/batches/{batch_id}",
    response_model=Envelope[AdminBatchDetail],
    summary="Chi tiết một lô nạp",
)
def batch_detail(batch_id: UUID, conn: Connection = Depends(get_conn)):
    rows = batch_rows(conn, batch_id=batch_id, limit=1)
    if not rows:
        raise HTTPException(404, f"Không có lô nạp {batch_id}.")
    params = _scalar(
        conn, "select params from meta.ingestion_batch where batch_id = :b", {"b": str(batch_id)}
    )
    checks = fetch_rows(
        conn,
        "select check_name, severity, passed, message from meta.quality_run "
        "where batch_id = :b order by passed, severity, check_name",
        {"b": str(batch_id)},
    )
    data = {
        **_with_counts(rows[0]),
        "params": params,
        "reports_in_mart": _scalar(
            conn,
            "select count(*) from analytics.mart_report where batch_id = :b",
            {"b": str(batch_id)},
        ),
        "duplicates_in_mart": _scalar(
            conn,
            "select count(*) from analytics.mart_report_duplicate where batch_id = :b",
            {"b": str(batch_id)},
        ),
        "quality_checks": checks,
    }
    return envelope(data, "meta.ingestion_batch, meta.quality_run", rows[0]["started_at"])


# ---------------------------------------------------------------------------- changes


@dataclass(frozen=True)
class Window:
    """Hai kỳ so sánh theo recvdate; cả bốn đầu mút bao gồm."""

    cur_from: date
    cur_to: date
    prev_from: date
    prev_to: date

    def params(self) -> dict:
        return {
            "cf": self.cur_from,
            "ct": self.cur_to,
            "pf": self.prev_from,
            "pt": self.prev_to,
        }


def get_window(
    date_from: Annotated[date, Query(alias="from", description="Kỳ hiện tại từ (recvdate).")],
    date_to: Annotated[date, Query(alias="to", description="Kỳ hiện tại đến (recvdate).")],
    prev_from: Annotated[date, Query(description="Kỳ so sánh từ (recvdate).")],
    prev_to: Annotated[date, Query(description="Kỳ so sánh đến (recvdate).")],
) -> Window:
    if date_from > date_to or prev_from > prev_to:
        raise HTTPException(
            422, "Đầu mút bắt đầu của mỗi kỳ phải nhỏ hơn hoặc bằng đầu mút kết thúc."
        )
    return Window(date_from, date_to, prev_from, prev_to)


IN_CUR = "s.recvdate between :cf and :ct"
IN_PREV = "s.recvdate between :pf and :pt"
IN_EITHER = f"(({IN_CUR}) or ({IN_PREV}))"


def _report_base(symptom: str | None) -> tuple[str, list[str], str, dict]:
    """(FROM, WHERE, biểu thức batch_id, tham số). Bí danh s có recvdate, age_group, sex, report_key.

    Có symptom: báo cáo có triệu chứng đó (mart_report_symptom có đúng một dòng mỗi cặp), lấy batch_id qua mart_report r.
    """
    if symptom:
        return (
            "analytics.mart_report_symptom s join analytics.mart_report r on r.report_key = s.report_key",
            ["s.symptom = :symptom"],
            "r.batch_id",
            {"symptom": symptom},
        )
    return "analytics.mart_report s", [], "s.batch_id", {}


def _dup_base(symptom: str | None) -> tuple[str, list[str], dict]:
    """Báo cáo trùng bị loại, bí danh s. Theo quy tắc, báo cáo trùng có cùng tập triệu chứng với báo cáo được giữ."""
    if symptom:
        return (
            "analytics.mart_report_duplicate s join analytics.mart_report_symptom ks "
            "on ks.report_key = s.kept_report_key and ks.symptom = :symptom",
            [],
            {"symptom": symptom},
        )
    return "analytics.mart_report_duplicate s", [], {}


def _where(clauses: list[str]) -> str:
    return " where " + " and ".join(clauses) if clauses else ""


def _period_counts(conn: Connection, w: Window, symptom: str | None) -> tuple[int, int]:
    frm, where, _, extra = _report_base(symptom)
    row = conn.execute(
        text(
            f"select count(*) filter (where {IN_CUR}) as cur, count(*) filter (where {IN_PREV}) as prev "
            f"from {frm}{_where([*where, IN_EITHER])}"
        ),
        {**w.params(), **extra},
    ).one()
    return row.cur, row.prev


def _batch_meta(conn: Connection, ids: list[str]) -> dict[str, dict]:
    if not ids:
        return {}
    rows = fetch_rows(
        conn,
        "select batch_id::text as batch_id, source_name, source_mode, status from meta.ingestion_batch "
        "where batch_id::text = any(:ids)",
        {"ids": ids},
    )
    return {r["batch_id"]: r for r in rows}


def _drivers(conn: Connection, w: Window, symptom: str | None, by: str) -> list[dict]:
    frm, where, _, extra = _report_base(symptom)
    col = DRIVER_COLUMN[by]
    rows = fetch_rows(
        conn,
        f"select {col} as grp, count(*) filter (where {IN_CUR})::int as cur, "
        f"count(*) filter (where {IN_PREV})::int as prev "
        f"from {frm}{_where([*where, IN_EITHER])} group by 1",
        {**w.params(), **extra},
    )
    parts = [
        {
            "key": r["grp"],
            "kind": "group",
            "label": r["grp"],
            "delta": r["cur"] - r["prev"],
            "current": r["cur"],
            "previous": r["prev"],
        }
        for r in rows
    ]
    parts.sort(key=lambda p: (-abs(p["delta"]), p["key"]))
    return parts


def _source_parts(conn: Connection, w: Window, symptom: str | None) -> list[dict]:
    frm, where, bcol, extra = _report_base(symptom)
    reports = {
        r["b"]: r
        for r in fetch_rows(
            conn,
            f"select {bcol}::text as b, count(*) filter (where {IN_CUR})::int as cur, "
            f"count(*) filter (where {IN_PREV})::int as prev "
            f"from {frm}{_where([*where, IN_EITHER])} group by 1",
            {**w.params(), **extra},
        )
    }
    dfrm, dwhere, dextra = _dup_base(symptom)
    dups = {
        r["b"]: r
        for r in fetch_rows(
            conn,
            f"select s.batch_id::text as b, count(*) filter (where {IN_CUR})::int as cur, "
            f"count(*) filter (where {IN_PREV})::int as prev "
            f"from {dfrm}{_where([*dwhere, IN_EITHER])} group by 1",
            {**w.params(), **dextra},
        )
    }
    meta = _batch_meta(conn, [b for b in {*reports, *dups} if b])
    zero = {"cur": 0, "prev": 0}
    parts = []
    for b in {*reports, *dups}:
        rep, dup = reports.get(b, zero), dups.get(b, zero)
        # Số báo cáo hợp lệ nhận được (trước khử trùng lặp) của lô này, kỳ nay trừ kỳ trước.
        gross_cur, gross_prev = rep["cur"] + dup["cur"], rep["prev"] + dup["prev"]
        m = meta.get(b) if b else None
        parts.append(
            {
                "key": b or UNKNOWN_BATCH,
                "kind": "batch",
                "label": f"{m['source_name']} ({m['source_mode']})" if m else "Không rõ lô",
                "delta": gross_cur - gross_prev,
                "current": gross_cur,
                "previous": gross_prev,
                "source_name": m["source_name"] if m else None,
                "source_mode": m["source_mode"] if m else None,
                "batch_status": m["status"] if m else None,
            }
        )
    parts.sort(key=lambda p: (-abs(p["delta"]), p["key"]))
    dup_cur, dup_prev = sum(d["cur"] for d in dups.values()), sum(d["prev"] for d in dups.values())
    parts.append(
        {
            "key": "dedup",
            "kind": "dedup",
            "label": "Loại do trùng lặp",
            "delta": -(dup_cur - dup_prev),
            "current": dup_cur,
            "previous": dup_prev,
        }
    )
    return parts


def _explain(conn: Connection, w: Window, symptom: str | None, view: str, by: str | None) -> dict:
    cur_n, prev_n = _period_counts(conn, w, symptom)
    delta = cur_n - prev_n
    parts = _drivers(conn, w, symptom, by) if view == "drivers" else _source_parts(conn, w, symptom)
    residual = delta - sum(p["delta"] for p in parts)
    reasons: list[str] = []
    if residual != 0:
        reasons.append(
            f"Còn {abs(residual):,} báo cáo ({'tăng' if residual > 0 else 'giảm'}) chưa đối soát được về các phần ở trên.".replace(
                ",", "."
            )
        )
        parts.append(
            {
                "key": "unexplained",
                "kind": "unexplained",
                "label": "Chưa giải thích",
                "delta": residual,
                "current": None,
                "previous": None,
            }
        )
    return {
        "metric": "report_count",
        "view": view,
        "by": by if view == "drivers" else None,
        "symptom": symptom,
        "current": {"start": w.cur_from, "end": w.cur_to, "n": cur_n},
        "previous": {"start": w.prev_from, "end": w.prev_to, "n": prev_n},
        "delta": delta,
        "delta_pct": 100.0 * delta / prev_n if prev_n else None,
        "complete": residual == 0,
        "incomplete_reasons": reasons,
        "scope_note": SCOPE_NOTE,
        "parts": parts,
    }


@router.get(
    "/changes",
    response_model=Envelope[ChangeExplanation],
    summary="Vì sao số báo cáo thay đổi giữa hai kỳ (theo ngày VAERS nhận)?",
    description=(
        "Chênh lệch số báo cáo khác nhau giữa kỳ hiện tại và kỳ so sánh, tách thành các phần cộng lại đúng bằng delta; phần không "
        "đối soát được là 'chưa giải thích' và `complete` = false.\n\n"
        "`view=drivers` (mặc định): theo nhóm loại trừ nhau `by` = age_group hoặc sex (UNKNOWN được giữ); mỗi phần = số báo cáo "
        "kỳ này trừ kỳ trước của nhóm, xếp theo giá trị tuyệt đối giảm dần. KHÔNG dùng manufacturer làm chiều giải thích vì một báo "
        "cáo có thể ghi nhiều hãng, nên các phần sẽ không cộng lại bằng delta.\n\n"
        "`view=source`: theo lô nạp (`batch_id` của báo cáo) cộng một phần 'loại do trùng lặp' (mart_report_duplicate) cộng "
        "'chưa giải thích'; mỗi phần lô là chênh lệch số báo cáo hợp lệ nhận được trước khử trùng lặp.\n\n"
        "`symptom` giới hạn ở báo cáo có triệu chứng đó. Giải thích này nói về số báo cáo, không nêu nguyên nhân y khoa, và không "
        "phải thay đổi của kho giữa hai lần nạp."
    ),
)
def changes(
    metric: Literal["report_count"] = "report_count",
    view: Literal["drivers", "source"] = "drivers",
    by: Literal["age_group", "sex"] = "age_group",
    symptom: Annotated[str | None, Query(max_length=300)] = None,
    w: Window = Depends(get_window),
    conn: Connection = Depends(get_conn),
):
    symptom = symptom or None
    as_of = latest_as_of(conn)
    key = {**w.params(), "metric": metric, "view": view, "by": by, "symptom": symptom}
    data = cached("admin_changes", key, as_of, lambda: _explain(conn, w, symptom, view, by))
    return envelope(data, "analytics.mart_report, analytics.mart_report_duplicate", as_of)


def _contributor_sql(
    w: Window, symptom: str | None, view: str, by: str, part: str
) -> tuple[str, dict]:
    """UNION các báo cáo (và báo cáo trùng bị loại) thuộc một phần của giải thích. Tên cột từ hằng số, giá trị qua bind."""
    params = {**w.params(), "part": part}
    period = f"case when {IN_CUR} then 'current' else 'previous' end"
    parts_sql: list[str] = []

    if view == "drivers":
        frm, where, bcol, extra = _report_base(symptom)
        params |= extra
        parts_sql.append(
            f"select s.report_key, {bcol} as batch_id, s.recvdate, {period} as period, 'report' as kind, "
            f"cast(null as bigint) as kept_report_key, {DRIVER_COLUMN[by]} as grp "
            f"from {frm}{_where([*where, IN_EITHER, f'{DRIVER_COLUMN[by]} = :part'])}"
        )
    else:
        if part == "unexplained":
            return "", params  # phần dư không có danh sách báo cáo
        if part != "dedup":
            frm, where, bcol, extra = _report_base(symptom)
            params |= extra
            batch_pred = f"{bcol} is null" if part == UNKNOWN_BATCH else f"{bcol}::text = :part"
            parts_sql.append(
                f"select s.report_key, {bcol} as batch_id, s.recvdate, {period} as period, 'report' as kind, "
                f"cast(null as bigint) as kept_report_key, cast(null as text) as grp "
                f"from {frm}{_where([*where, IN_EITHER, batch_pred])}"
            )
        dfrm, dwhere, dextra = _dup_base(symptom)
        params |= dextra
        dup_where = [*dwhere, IN_EITHER]
        if part not in ("dedup",):
            dup_where.append(
                "s.batch_id is null" if part == UNKNOWN_BATCH else "s.batch_id::text = :part"
            )
        parts_sql.append(
            f"select s.report_key, s.batch_id, s.recvdate, {period} as period, 'duplicate_removed' as kind, "
            f"s.kept_report_key, cast(null as text) as grp "
            f"from {dfrm}{_where(dup_where)}"
        )
    return " union all ".join(parts_sql), params


@router.get(
    "/changes/contributors",
    response_model=Envelope[ContributorPage],
    summary="Báo cáo đóng góp vào một phần của giải thích (phân trang)",
    description=(
        "Cùng tham số với /admin/changes, thêm `part` (giá trị nhóm ở view drivers; batch_id, 'none', 'dedup' hoặc 'unexplained' "
        "ở view source) cùng `limit`/`offset`. Phần 'unexplained' không có danh sách. Sắp theo ngày nhận giảm dần."
    ),
)
def contributors(
    part: Annotated[str, Query(min_length=1, max_length=100)],
    view: Literal["drivers", "source"] = "drivers",
    by: Literal["age_group", "sex"] = "age_group",
    symptom: Annotated[str | None, Query(max_length=300)] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    w: Window = Depends(get_window),
    conn: Connection = Depends(get_conn),
):
    symptom = symptom or None
    union, params = _contributor_sql(w, symptom, view, by, part)
    if not union:
        return envelope(
            {"total": 0, "limit": limit, "offset": offset, "items": []},
            "analytics.mart_report",
            latest_as_of(conn),
        )
    total = conn.execute(text(f"select count(*) from ({union}) u"), params).scalar()
    rows = fetch_rows(
        conn,
        f'select report_key, batch_id, recvdate, period, kind, kept_report_key, grp as "group" from ({union}) u '
        f"order by recvdate desc, report_key limit :limit offset :offset",
        {**params, "limit": limit, "offset": offset},
    )
    data = {"total": total, "limit": limit, "offset": offset, "items": rows}
    return envelope(
        data, "analytics.mart_report, analytics.mart_report_duplicate", latest_as_of(conn)
    )


# ---------------------------------------------------------------------------- model


@router.get(
    "/model/shift",
    response_model=Envelope[list[ShiftRow]],
    summary="Lệch phân phối đặc trưng (PSI) của một mô hình",
    description=(
        "Đọc analytics.model_shift cho `model_version` (mặc định: mô hình active; chưa có thì trả danh sách rỗng). `alert` lấy "
        "từ dữ liệu do nhóm mô hình hiệu chỉnh, API không đặt ngưỡng riêng. Sắp theo PSI giảm dần."
    ),
)
def model_shift(
    model_version: Annotated[str | None, Query(max_length=200)] = None,
    conn: Connection = Depends(get_conn),
):
    rows = fetch_rows(
        conn,
        """
        select s.model_version, s.feature, s.psi, s.unknown_rate, s.n_baseline, s.n_current,
               s.baseline_window, s.current_window, s.alert
        from analytics.model_shift s
        where s.model_version = coalesce(
            cast(:mv as text), (select model_version from analytics.model_registry where status = 'active')
        )
        order by s.current_window desc, s.psi desc, s.feature
        """,
        {"mv": model_version or uc8.released_version(conn)},
    )
    return envelope(rows, "analytics.model_shift")


def _decision_table_exists(conn: Connection) -> bool:
    return bool(_scalar(conn, "select to_regclass('ops.model_decision') is not null"))


DECISION_COLUMNS = "decision_id, model_version, action, note, decided_by, decided_at"


def _decisions(conn: Connection) -> list[dict]:
    if not _decision_table_exists(conn):
        return []  # kho chỉ đọc (Neon) không có schema ops
    return fetch_rows(
        conn,
        f"select {DECISION_COLUMNS} from ops.model_decision order by decided_at desc, decision_id desc",
        {},
    )


@router.get(
    "/model/registry",
    response_model=Envelope[list[RegistryModel]],
    summary="Các phiên bản mô hình kèm metric và quyết định đã ghi",
)
def model_registry(conn: Connection = Depends(get_conn)):
    models = fetch_rows(
        conn,
        "select model_version, status, target, trained_at, train_window from analytics.model_registry "
        "order by (status = 'active') desc, trained_at desc, model_version",
        {},
    )
    metrics = fetch_rows(
        conn,
        "select model_version, metric_name, metric_value, n, threshold, eval_window "
        "from analytics.model_metrics order by metric_name",
        {},
    )
    decisions = {d["model_version"]: d for d in _decisions(conn)}
    out = []
    release = uc8.released_version(conn)
    for m in models:
        if release and m["target"] == UC8_TARGET:
            status = "active" if m["model_version"] == release else m["status"]
            if status == "active" and m["model_version"] != release:
                status = "retired"
            m = {**m, "status": status}
        out.append(
            {
                **m,
                "metrics": [
                    {k: v for k, v in x.items() if k != "model_version"}
                    for x in metrics
                    if x["model_version"] == m["model_version"]
                ],
                "decision": decisions.get(m["model_version"]),
            }
        )
    return envelope(out, "analytics.model_registry", out[0]["trained_at"] if out else None)


@router.get(
    "/model/decisions",
    response_model=Envelope[list[Decision]],
    summary="Lịch sử quyết định duyệt/từ chối mô hình (mới nhất trước)",
)
def model_decisions(conn: Connection = Depends(get_conn)):
    rows = _decisions(conn)
    return envelope(rows, "ops.model_decision", rows[0]["decided_at"] if rows else None)


@router.post(
    "/model/decision",
    response_model=Envelope[Decision],
    status_code=201,
    summary="Ghi quyết định duyệt hoặc từ chối một mô hình candidate",
    description=(
        "CHỈ GHI LẠI quyết định (người quyết định lấy từ token, thời điểm do máy chủ đặt); không promote mô hình và không đổi "
        "analytics.model_registry. Chỉ candidate mới được quyết định (409 nếu mô hình không phải candidate hoặc đã có quyết định). "
        "Cơ sở dữ liệu chỉ đọc trả 503 kèm thông báo tiếng Việt."
    ),
)
def decide(
    body: DecisionIn,
    user: Annotated[CurrentUser, Depends(require_role("admin"))],
    conn: Connection = Depends(get_conn),
):
    status = _scalar(
        conn,
        "select status from analytics.model_registry where model_version = :v",
        {"v": body.model_version},
    )
    if status is None:
        raise HTTPException(404, f"Không có mô hình {body.model_version} trong danh sách mô hình.")
    if status != "candidate":
        raise HTTPException(
            409,
            f"Chỉ mô hình ở trạng thái candidate mới được duyệt hoặc từ chối (hiện là {status}).",
        )
    note = (body.note or "").strip() or None
    try:
        row = (
            conn.execute(
                text(
                    "insert into ops.model_decision (model_version, action, note, decided_by) "
                    "values (:v, :a, :n, :u) returning " + DECISION_COLUMNS
                ),
                {"v": body.model_version, "a": body.action, "n": note, "u": user.username},
            )
            .mappings()
            .one()
        )
        conn.commit()
    except DBAPIError as exc:
        conn.rollback()
        orig = exc.orig
        if isinstance(orig, psycopg.errors.UniqueViolation):
            raise HTTPException(
                409,
                f"Mô hình {body.model_version} đã có quyết định; mỗi candidate chỉ quyết định một lần.",
            ) from None
        if isinstance(
            orig,
            (
                psycopg.errors.ReadOnlySqlTransaction,
                psycopg.errors.InsufficientPrivilege,
                psycopg.errors.UndefinedTable,
                psycopg.OperationalError,
            ),
        ):
            raise HTTPException(503, READ_ONLY_MESSAGE) from None
        raise
    return envelope(dict(row), "ops.model_decision", row["decided_at"])
