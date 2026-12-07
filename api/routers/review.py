"""Surveillance detail and per-account review records."""

import json
from dataclasses import replace

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError

from api.deps import get_conn, require_role
from api.routers.explore import _periods
from api.schemas.auth import CurrentUser
from api.schemas.common import Envelope, envelope
from api.schemas.doctor_analytics import ReviewIndicators
from api.schemas.review import Review, ReviewCreate, ReviewInsights, ReviewScope, ReviewUpdate
from api.schemas.signals import SignalId, SignalList, SignalMethod, SignalStatus
from api.services.doctor_analytics import capture_evidence
from api.services.query import Filters, fetch_rows, get_filters, latest_as_of, run_cached, where_sql
from api.services.review_scope import ONSET_BANDS, detail_predicates, saved_scope_predicates
from api.services.signals import (
    DISPLAY_LIMIT,
    find_disproportionality,
    find_signal,
    find_signals,
    warehouse_version,
)

router = APIRouter(prefix="/surveillance", tags=["surveillance"])
doctor_view = require_role("doctor", "admin")
doctor = require_role("doctor")
MART = "analytics.mart_report"
REVIEWS = "ops.surveillance_review"
REVIEW_COLUMNS = """
    id, scope, title, note, status, report_keys, reports, warehouse_version,
    warehouse_as_of, revision, updated_at, signal, evidence
"""
STORAGE_UNAVAILABLE = "Kho hồ sơ rà soát chưa được cấu hình để ghi dữ liệu."


def _insights(conn: Connection, f: Filters) -> dict:
    if any(d and not 1900 <= d.year <= 2100 for d in (f.recv_from, f.recv_to)):
        raise HTTPException(422, "Khoảng ngày nhận báo cáo không hợp lệ.")
    per = _periods(conn, f)
    if not per:
        return dict(reports=0, valid_onset_reports=0, onset=[], co_reports=[])
    f = replace(f, recv_from=per["cur_from"], recv_to=per["cur_to"])
    clauses, params = detail_predicates(f)
    where = where_sql(clauses)
    bands = [
        f"count(*) filter (where r.numdays >= {lo}"
        + (f" and r.numdays <= {hi}" if hi is not None else "")
        + f") as band_{i}"
        for i, (lo, hi) in enumerate(ONSET_BANDS.values())
    ]
    counts = (
        conn.execute(
            text(
                f"""
        select count(*) as reports, count(*) filter (where r.numdays >= 0) as valid,
               {", ".join(bands)}
        from {MART} r{where}
    """
            ),
            params,
        )
        .mappings()
        .one()
    )
    pairs = []
    if f.symptom:
        pairs = fetch_rows(
            conn,
            f"""
            with cohort as materialized (select r.report_key from {MART} r{where})
            select s.symptom, count(*) as reports
            from cohort c join analytics.mart_report_symptom s using (report_key)
            where s.symptom <> :symptom
            group by 1 order by 2 desc, 1 limit 8
        """,
            params,
        )
    return dict(
        reports=counts["reports"],
        valid_onset_reports=counts["valid"],
        onset=[
            {"band": band, "reports": counts[f"band_{i}"]} for i, band in enumerate(ONSET_BANDS)
        ],
        co_reports=pairs,
    )


@router.get(
    "/insights", response_model=Envelope[ReviewInsights], dependencies=[Depends(doctor_view)]
)
def insights(f: Filters = Depends(get_filters), conn: Connection = Depends(get_conn)):
    conn.execute(text("set local max_parallel_workers_per_gather = 0"))
    data, as_of = run_cached(
        conn, "surveillance-detail-insights", f, {}, lambda: _insights(conn, f)
    )
    return envelope(data, MART, as_of)


def _signals_page(conn: Connection, f: Filters, method: SignalMethod):
    version = warehouse_version(conn)
    compute = find_disproportionality if method == "disproportionality" else find_signals
    return run_cached(
        conn,
        "surveillance-signals",
        f,
        {"version": version, "method": method},
        lambda: compute(conn, f, version),
    )


def _signal_statuses(conn: Connection, user: CurrentUser, data: SignalList) -> SignalList:
    if user.role != "doctor" or not data.signals:
        return data.model_copy(
            update={
                "signals": data.signals[:DISPLAY_LIMIT],
                "new_total": 0 if not data.signals else None,
            }
        )
    values = dict(
        conn.execute(
            text(
                """
        select signal_id, status from ops.surveillance_signal_status
        where owner = :owner and signal_id = any(:ids)
    """
            ),
            {"owner": user.username, "ids": [item.id for item in data.signals]},
        ).all()
    )
    return data.model_copy(
        update={
            "signals": [
                item.model_copy(update={"status": values.get(item.id, "new")})
                for item in data.signals[:DISPLAY_LIMIT]
            ],
            "new_total": sum(values.get(item.id, "new") == "new" for item in data.signals),
        }
    )


@router.get("/signals", response_model=Envelope[SignalList])
def signals(
    method: SignalMethod = "temporal",
    f: Filters = Depends(get_filters),
    user: CurrentUser = Depends(doctor_view),
    conn: Connection = Depends(get_conn),
):
    conn.execute(text("set transaction isolation level repeatable read, read only"))
    conn.execute(text("set local max_parallel_workers_per_gather = 0"))
    result, as_of = _signals_page(conn, f, method)
    return envelope(_signal_statuses(conn, user, result), "analytics.mart_report_symptom", as_of)


class SignalStatusUpdate(BaseModel):
    id: SignalId
    scope: ReviewScope
    method: SignalMethod
    status: SignalStatus


def _resolve_signal(
    conn: Connection, scope: ReviewScope, method: SignalMethod, key: str, version: str
):
    if not scope.symptom or scope.co_symptom or scope.onset_band or scope.uc8_version:
        raise HTTPException(422, "Hãy chọn đúng phạm vi báo cáo của tín hiệu.")
    filters = Filters(
        **scope.model_dump(exclude={"co_symptom", "onset_band", "cluster_id", "uc8_version"})
    )
    record = find_signal(conn, filters, method, version, key)
    if record is None:
        raise HTTPException(409, "Tín hiệu đã thay đổi. Mở lại danh sách tín hiệu để kiểm tra.")
    return record


@router.post("/signal-status", response_model=Envelope[SignalStatus])
def update_signal_status(
    body: SignalStatusUpdate,
    user: CurrentUser = Depends(doctor),
    conn: Connection = Depends(get_conn),
):
    conn.execute(text("set transaction isolation level repeatable read"))
    conn.execute(text("set local max_parallel_workers_per_gather = 0"))
    _resolve_signal(conn, body.scope, body.method, body.id, warehouse_version(conn))
    try:
        conn.execute(
            text(
                """
            insert into ops.surveillance_signal_status(owner, signal_id, status)
            values (:owner, :id, :status)
            on conflict (owner, signal_id) do update set status = excluded.status, updated_at = now()
        """
            ),
            {"owner": user.username, "id": body.id, "status": body.status},
        )
        conn.commit()
    except DBAPIError as exc:
        if getattr(exc.orig, "sqlstate", None) == "40001":
            raise HTTPException(
                409, "Có lượt cập nhật đồng thời. Hãy tải lại rồi thử lại."
            ) from exc
        raise
    return envelope(body.status, "ops.surveillance_signal_status")


@router.get("/review-indicators", response_model=Envelope[ReviewIndicators])
def review_indicators(
    f: Filters = Depends(get_filters),
    user: CurrentUser = Depends(doctor),
    conn: Connection = Depends(get_conn),
):
    conn.execute(text("set local max_parallel_workers_per_gather = 0"))
    active = conn.execute(
        text(
            """
        select count(*) from ops.surveillance_review
        where owner = :owner and status in ('reviewing','follow_up')
    """
        ),
        {"owner": user.username},
    ).scalar_one()
    signals, as_of = _signals_page(conn, f, "temporal")
    listed = _signal_statuses(conn, user, signals)
    return envelope(
        dict(
            active=active,
            marked=listed.total if listed.covered else None,
            new=listed.new_total if listed.covered else None,
        ),
        "ops.surveillance_review",
        as_of,
    )


def _require_storage(conn: Connection) -> None:
    if not conn.execute(text("select to_regclass(:name) is not null"), {"name": REVIEWS}).scalar():
        raise HTTPException(503, STORAGE_UNAVAILABLE)


@router.get("/reviews", response_model=Envelope[list[Review]])
def list_reviews(
    offset: int = Query(0, ge=0),
    active: bool = False,
    user: CurrentUser = Depends(doctor),
    conn: Connection = Depends(get_conn),
):
    _require_storage(conn)
    rows = fetch_rows(
        conn,
        f"""
        select {REVIEW_COLUMNS} from {REVIEWS}
        where owner = :owner and (not :active or status in ('reviewing','follow_up'))
        order by updated_at desc, id desc limit 21 offset :offset
    """,
        {"owner": user.username, "offset": offset, "active": active},
    )
    return envelope(rows, REVIEWS)


@router.post("/reviews", response_model=Envelope[Review], status_code=201)
def create_review(
    body: ReviewCreate,
    user: CurrentUser = Depends(doctor),
    conn: Connection = Depends(get_conn),
):
    conn.execute(text("set transaction isolation level repeatable read"))
    conn.execute(text("set local max_parallel_workers_per_gather = 0"))
    _require_storage(conn)
    params = {
        **body.model_dump(exclude={"scope", "report_keys", "signal_id", "signal_method"}),
        "owner": user.username,
    }
    saved = (
        conn.execute(
            text(
                f"""
        select {REVIEW_COLUMNS} from {REVIEWS} where id = :id and owner = :owner
    """
            ),
            params,
        )
        .mappings()
        .first()
    )
    if saved:
        return envelope(dict(saved), REVIEWS)

    clauses, bind = saved_scope_predicates(conn, body.scope)
    keys = sorted(set(body.report_keys))
    counts = (
        conn.execute(
            text(
                f"""
        select count(*) as total, count(*) filter (where r.report_key = any(:keys)) as selected
        from {MART} r{where_sql(clauses)}
    """
            ),
            {**bind, "keys": keys},
        )
        .mappings()
        .one()
    )
    if counts["selected"] != len(keys):
        raise HTTPException(422, "Có mã báo cáo nằm ngoài phạm vi đang lưu.")
    version = warehouse_version(conn)
    signal = None
    if body.signal_id:
        if body.scope.cluster_id or body.scope.uc8_version:
            raise HTTPException(422, "Chọn phạm vi từ một nguồn rà soát.")
        signal = _resolve_signal(conn, body.scope, body.signal_method, body.signal_id, version)
        if signal.observed != counts["total"]:
            raise HTTPException(
                409, "Số báo cáo không còn khớp tín hiệu. Hãy kiểm tra lại danh sách."
            )
    evidence = capture_evidence(conn, clauses, bind, body.scope.recv_from, body.scope.recv_to)
    params.update(
        scope=json.dumps(body.scope.model_dump(mode="json"), ensure_ascii=False),
        report_keys=keys,
        reports=counts["total"],
        version=version,
        as_of=latest_as_of(conn),
        signal=signal.model_dump_json() if signal else None,
        evidence=evidence.model_dump_json(),
    )
    try:
        row = (
            conn.execute(
                text(
                    f"""
            insert into {REVIEWS} (id, owner, scope, title, note, status, report_keys, reports,
                                   warehouse_version, warehouse_as_of, signal, evidence)
            values (:id, :owner, cast(:scope as jsonb), :title, :note, :status, :report_keys, :reports,
                    :version, :as_of, cast(:signal as jsonb), cast(:evidence as jsonb))
            on conflict (id) do nothing returning {REVIEW_COLUMNS}
        """
                ),
                params,
            )
            .mappings()
            .first()
        )
        if row and signal:
            conn.execute(
                text(
                    """
                insert into ops.surveillance_signal_status(owner, signal_id, status)
                values (:owner, :signal_id, 'reviewing')
                on conflict (owner, signal_id) do nothing
            """
                ),
                {"owner": user.username, "signal_id": signal.id},
            )
        conn.commit()
    except DBAPIError as exc:
        if getattr(exc.orig, "sqlstate", None) == "40001":
            raise HTTPException(409, "Có lượt lưu đồng thời. Hãy bấm lưu lại.") from exc
        if getattr(exc.orig, "sqlstate", None) in {"25006", "42501"}:
            raise HTTPException(503, STORAGE_UNAVAILABLE) from exc
        raise
    if not row:
        raise HTTPException(409, "Hồ sơ đã được lưu đồng thời. Hãy thử lại.")
    return envelope(dict(row), REVIEWS)


@router.post("/reviews/update", response_model=Envelope[Review])
def update_review(
    body: ReviewUpdate,
    user: CurrentUser = Depends(doctor),
    conn: Connection = Depends(get_conn),
):
    _require_storage(conn)
    params = {**body.model_dump(), "owner": user.username}
    try:
        row = (
            conn.execute(
                text(
                    f"""
            update {REVIEWS}
            set title = :title, note = :note, status = :status,
                revision = revision + 1, updated_at = now()
            where id = :id and owner = :owner and revision = :revision returning {REVIEW_COLUMNS}
        """
                ),
                params,
            )
            .mappings()
            .first()
        )
        if row:
            conn.commit()
            return envelope(dict(row), REVIEWS)
    except DBAPIError as exc:
        if getattr(exc.orig, "sqlstate", None) in {"25006", "42501"}:
            raise HTTPException(503, STORAGE_UNAVAILABLE) from exc
        raise
    owned = conn.execute(
        text(
            f"""
        select 1 from {REVIEWS} where id = :id and owner = :owner
    """
        ),
        params,
    ).scalar()
    if owned:
        raise HTTPException(409, "Hồ sơ đã được thay đổi. Tải lại trước khi lưu tiếp.")
    raise HTTPException(404, "Không tìm thấy hồ sơ.")
