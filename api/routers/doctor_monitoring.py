"""Publication comparisons and the UC8 retraining review queue."""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import Connection, text

from api.deps import get_conn, require_role
from api.schemas.auth import CurrentUser
from api.schemas.common import Envelope, envelope
from api.schemas.review import ReviewScope
from api.schemas.uc8 import UC8Version
from api.services import uc8
from api.services.query import fetch_rows
from api.services.signals import warehouse_version
from api.services.uc8_release import artifact_digest, same_holdout

router = APIRouter(tags=["doctor-monitoring"])
doctor = require_role("doctor")
doctor_view = require_role("doctor", "admin")
admin = require_role("admin")
REQUESTS = "ops.uc8_retrain_request"
PUBLICATIONS = "ops.warehouse_publication"
REQUEST_COLUMNS = "id, requested_by, requested_at, model_version, publication_id, scope, reason, status, reviewed_by, reviewed_at, review_note"
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class Publication(BaseModel):
    id: UUID
    warehouse_version: str
    as_of: datetime | None
    captured_at: datetime
    quality_run: str
    reports: int


class PublicationContribution(BaseModel):
    report_key: int
    kind: Literal["added", "removed", "changed"]
    previous_batch: UUID | None
    current_batch: UUID | None
    previous_raw_hash: str | None
    current_raw_hash: str | None
    fields: list[str]


class PublicationComparison(BaseModel):
    current: Publication | None
    previous: Publication | None
    previous_reports: int | None = None
    current_reports: int | None = None
    added: int | None = None
    removed: int | None = None
    changed: int | None = None
    examples: list[PublicationContribution] = Field(default_factory=list)


class RequestCreate(BaseModel):
    id: UUID
    version: UC8Version
    scope: ReviewScope
    reason: Reason


class RequestDecision(BaseModel):
    id: UUID
    status: Literal["accepted", "rejected"]
    note: Reason


class RetrainRequest(BaseModel):
    id: UUID
    requested_by: str
    requested_at: datetime
    model_version: UC8Version
    publication_id: UUID | None
    scope: ReviewScope
    reason: str
    status: Literal["requested", "accepted", "rejected"]
    reviewed_by: str | None
    reviewed_at: datetime | None
    review_note: str | None


DIFF = """
    with previous as (
        select * from ops.warehouse_publication_report
        where publication_id=:previous and recvdate between :start and :end
    ), current as (
        select * from ops.warehouse_publication_report
        where publication_id=:current and recvdate between :start and :end
    ), changes as (
        select coalesce(c.report_key,p.report_key) as report_key,
               case when p.report_key is null then 'added'
                    when c.report_key is null then 'removed' else 'changed' end as kind,
               p.batch_id as previous_batch,c.batch_id as current_batch,
               p.raw_report_hash as previous_raw_hash,c.raw_report_hash as current_raw_hash,
               case when p.report_key is null or c.report_key is null then array[]::text[]
               else array_remove(array[
                   case when p.report_fingerprint is distinct from c.report_fingerprint then 'report' end,
                   case when p.symptom_fingerprint is distinct from c.symptom_fingerprint then 'symptoms' end,
                   case when p.vaccine_fingerprint is distinct from c.vaccine_fingerprint then 'vaccines' end,
                   case when p.raw_report_hash is distinct from c.raw_report_hash then 'source_report' end
               ],null) end as fields
        from previous p full join current c using (report_key)
        where p.report_key is null or c.report_key is null
           or (p.report_fingerprint,p.symptom_fingerprint,p.vaccine_fingerprint,p.raw_report_hash)
              is distinct from (c.report_fingerprint,c.symptom_fingerprint,c.vaccine_fingerprint,c.raw_report_hash)
    )
"""


@router.get(
    "/surveillance/publications",
    response_model=Envelope[PublicationComparison],
    dependencies=[Depends(doctor_view)],
)
def publication_comparison(recv_from: date, recv_to: date, conn: Connection = Depends(get_conn)):
    if recv_from > recv_to:
        raise HTTPException(422, "Khoảng ngày nhận báo cáo không hợp lệ.")
    conn.exec_driver_sql("set transaction isolation level repeatable read, read only")
    conn.exec_driver_sql("set local statement_timeout = '25s'")
    publications = fetch_rows(
        conn,
        """
        select id,warehouse_version,as_of,captured_at,quality_run,reports
        from ops.warehouse_publication order by captured_at desc,id desc limit 2
    """,
        {},
    )
    result = {
        "current": publications[0] if publications else None,
        "previous": publications[1] if len(publications) == 2 else None,
    }
    if len(publications) < 2:
        return envelope(result, PUBLICATIONS)
    params = {
        "previous": publications[1]["id"],
        "current": publications[0]["id"],
        "start": recv_from,
        "end": recv_to,
    }
    counts = (
        conn.execute(
            text(
                DIFF
                + """
        select (select count(*) from previous) as previous_reports,
               (select count(*) from current) as current_reports,
               count(*) filter (where kind='added') as added,
               count(*) filter (where kind='removed') as removed,
               count(*) filter (where kind='changed') as changed
        from changes
    """
            ),
            params,
        )
        .mappings()
        .one()
    )
    examples = (
        fetch_rows(
            conn,
            DIFF
            + """
        select * from changes order by kind,report_key limit 25
    """,
            params,
        )
        if counts["added"] or counts["removed"] or counts["changed"]
        else []
    )
    return envelope({**result, **counts, "examples": examples}, PUBLICATIONS)


@router.get("/surveillance/uc8/requests", response_model=Envelope[list[RetrainRequest]])
def doctor_requests(user: CurrentUser = Depends(doctor), conn: Connection = Depends(get_conn)):
    data = fetch_rows(
        conn,
        f"""
        select {REQUEST_COLUMNS} from {REQUESTS} where requested_by=:actor order by requested_at desc limit 40
    """,
        {"actor": user.username},
    )
    return envelope(data, REQUESTS)


@router.post("/surveillance/uc8/requests", response_model=Envelope[RetrainRequest])
def request_retrain(
    body: RequestCreate, user: CurrentUser = Depends(doctor), conn: Connection = Depends(get_conn)
):
    snapshot = uc8.load(conn)
    if snapshot.metadata["version"] != body.version:
        raise HTTPException(409, "Kết quả UC8 đã đổi. Mở lại trang trước khi gửi đề xuất.")
    if (
        body.scope.uc8_version
        or body.scope.cluster_id
        or body.scope.co_symptom
        or body.scope.onset_band
    ):
        raise HTTPException(422, "Chọn phạm vi từ màn hình theo dõi UC8.")
    parameters = {
        "id": body.id,
        "actor": user.username,
        "version": body.version,
        "scope": body.scope.model_dump_json(),
        "reason": body.reason,
        "warehouse": warehouse_version(conn),
    }
    result = (
        conn.execute(
            text(
                f"""
        insert into {REQUESTS}(id,requested_by,model_version,publication_id,scope,reason)
        values (:id,:actor,:version,(select id from {PUBLICATIONS} where warehouse_version=:warehouse order by captured_at desc limit 1),
                cast(:scope as jsonb),:reason)
        on conflict (id) do nothing returning {REQUEST_COLUMNS}
    """
            ),
            parameters,
        )
        .mappings()
        .first()
    )
    if result is None:
        result = (
            conn.execute(
                text(
                    f"""
            select {REQUEST_COLUMNS} from {REQUESTS} where id=:id and requested_by=:actor
        """
                ),
                parameters,
            )
            .mappings()
            .first()
        )
    if result is None:
        raise HTTPException(409, "Mã đề xuất đã được sử dụng.")
    conn.commit()
    return envelope(dict(result), REQUESTS)


@router.get(
    "/admin/uc8/requests",
    response_model=Envelope[list[RetrainRequest]],
    dependencies=[Depends(admin)],
)
def admin_requests(conn: Connection = Depends(get_conn)):
    data = fetch_rows(
        conn,
        f"""
        select {REQUEST_COLUMNS} from {REQUESTS} order by (status='requested') desc,requested_at desc limit 80
    """,
        {},
    )
    return envelope(data, REQUESTS)


@router.post("/admin/uc8/requests/decision", response_model=Envelope[RetrainRequest])
def review_request(
    body: RequestDecision, user: CurrentUser = Depends(admin), conn: Connection = Depends(get_conn)
):
    row = (
        conn.execute(
            text(
                f"""
        update {REQUESTS} set status=:status, reviewed_at=now(),reviewed_by=:actor,review_note=:note
        where id=:id and status='requested' returning {REQUEST_COLUMNS}
    """
            ),
            {**body.model_dump(), "actor": user.username},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(409, "Đề xuất không còn chờ xem xét.")
    conn.commit()
    return envelope(dict(row), REQUESTS)


class ReleaseIn(BaseModel):
    action: Literal["promote", "rollback"]
    from_version: UC8Version
    to_version: UC8Version
    note: Reason


class ReleaseEntry(ReleaseIn):
    release_id: int
    acted_by: str
    acted_at: datetime


class ReleaseCandidate(BaseModel):
    model_version: UC8Version
    request_id: UUID
    approved: bool


class ReleaseView(BaseModel):
    serving: UC8Version
    rollback: UC8Version | None
    candidates: list[ReleaseCandidate]
    history: list[ReleaseEntry]


@router.get(
    "/admin/uc8/releases", response_model=Envelope[ReleaseView], dependencies=[Depends(admin)]
)
def releases(conn: Connection = Depends(get_conn)):
    active = uc8.load(conn).metadata["version"]
    history = fetch_rows(
        conn, "select * from ops.uc8_release order by release_id desc limit 30", {}
    )
    candidates = fetch_rows(
        conn,
        """
        select c.model_version,c.request_id,coalesce(d.action='approve',false) approved
        from ops.uc8_candidate c left join ops.model_decision d using (model_version)
        where c.model_version<>:active order by c.registered_at desc limit 30
    """,
        {"active": active},
    )
    previous = (
        history[0]["from_version"] if history and history[0]["to_version"] == active else None
    )
    return envelope(
        {"serving": active, "rollback": previous, "candidates": candidates, "history": history},
        "ops.uc8_release",
    )


@router.post("/admin/uc8/releases", response_model=Envelope[ReleaseEntry])
def release(
    body: ReleaseIn, user: CurrentUser = Depends(admin), conn: Connection = Depends(get_conn)
):
    conn.exec_driver_sql("select pg_advisory_xact_lock(768365105)")
    active = uc8.load(conn)
    if body.from_version != active.metadata["version"] or body.to_version == body.from_version:
        raise HTTPException(409, "Phiên bản đang phục vụ đã đổi. Hãy tải lại trang.")
    previous = conn.exec_driver_sql(
        "select from_version from ops.uc8_release order by release_id desc limit 1"
    ).scalar()
    if body.action == "rollback" and previous != body.to_version:
        raise HTTPException(409, "Chỉ có thể khôi phục phiên bản vừa phục vụ trước đó.")
    if body.action == "promote":
        registered = conn.execute(
            text(
                """
            select c.artifact_sha256 from ops.uc8_candidate c join ops.model_decision d using (model_version)
            where c.model_version=:version and d.action='approve'
        """
            ),
            {"version": body.to_version},
        ).scalar()
        if registered is None:
            raise HTTPException(
                409, "Ứng viên cần được đăng ký và duyệt trước khi đưa vào sử dụng."
            )
        try:
            if artifact_digest(uc8.SNAPSHOT_DIR, body.to_version) != registered:
                raise HTTPException(409, "Gói ứng viên đã đổi kể từ lần đăng ký.")
        except FileNotFoundError:
            raise HTTPException(409, "Gói ứng viên chưa có trên máy chủ.") from None

    candidate = uc8.load(conn, body.to_version)
    if not same_holdout(active, candidate):
        raise HTTPException(
            409, "Hai phiên bản cần khớp báo cáo, ngày nhận và nhãn trong tập kiểm định."
        )
    result = (
        conn.execute(
            text(
                """
        insert into ops.uc8_release (from_version,to_version,action,acted_by,note)
        values (:from_version,:to_version,:action,:actor,:note) returning *
    """
            ),
            {**body.model_dump(), "actor": user.username},
        )
        .mappings()
        .one()
    )
    conn.commit()
    return envelope(dict(result), "ops.uc8_release")
