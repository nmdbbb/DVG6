"""Sức khỏe pipeline: nguồn, lô nạp, kết quả quality, số dòng từng tầng. Đọc schema meta."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Connection, text

from api.deps import get_conn, require_role
from api.schemas.common import Envelope, envelope
from api.schemas.meta import Batch, LayerTable, QualityCheck, QualityRun, Source
from api.services.ops import batch_rows, layer_rows, quality_run_rows
from api.services.quality_assessment import (
    add_check_detail,
    assessed_table_for_check,
    dimension_for_check,
)

router = APIRouter(prefix="/meta", tags=["meta"], dependencies=[Depends(require_role("admin"))])


@router.get("/sources", response_model=Envelope[list[Source]])
def sources(conn: Connection = Depends(get_conn)):
    rows = (
        conn.execute(
            text(
                """
            select s.source_name, s.description, s.url, s.license, s.update_frequency, s.owner,
                   count(b.batch_id)                                          as batch_count,
                   coalesce(sum(b.row_count) filter (where b.status = 'success'), 0) as total_rows,
                   max(b.started_at)                                          as last_batch_at,
                   (array_agg(b.status order by b.started_at desc))[1]        as last_status
            from meta.source s
            left join meta.ingestion_batch b using (source_name)
            group by s.source_name
            order by s.source_name
            """
            )
        )
        .mappings()
        .all()
    )
    as_of = max((r["last_batch_at"] for r in rows if r["last_batch_at"]), default=None)
    return envelope([dict(r) for r in rows], "meta.source, meta.ingestion_batch", as_of)


@router.get("/batches", response_model=Envelope[list[Batch]])
def batches(
    source: str | None = Query(None, description="Lọc theo tên nguồn."),
    status: Literal["running", "success", "failed"] | None = Query(None),
    mode: Literal["live", "mock"] | None = Query(None, description="Lọc theo đường lấy dữ liệu."),
    limit: int = Query(100, ge=1, le=1000),
    conn: Connection = Depends(get_conn),
):
    rows = batch_rows(conn, source=source, status=status, mode=mode, limit=limit)
    as_of = rows[0]["started_at"] if rows else None
    return envelope(rows, "meta.ingestion_batch", as_of)


@router.get("/quality", response_model=Envelope[list[QualityCheck]])
def quality(
    status: Literal["all", "failed", "passed"] = Query("all"),
    run_id: str | None = Query(None, description="Mặc định: lần chạy mới nhất."),
    conn: Connection = Depends(get_conn),
):
    rows = (
        conn.execute(
            text(
                """
            with target as (
                select coalesce(
                    cast(:run_id as uuid),
                    (select run_id from meta.quality_run order by ran_at desc limit 1)
                ) as run_id
            )
            select q.run_id, q.check_name, q.check_source, q.severity, q.passed,
                   q.observed_value, q.threshold, q.message, q.ran_at
            from meta.quality_run q join target t using (run_id)
            where :status = 'all' or (:status = 'failed') = not q.passed
            order by q.passed, q.severity, q.check_name
            """
            ),
            {"run_id": run_id, "status": status},
        )
        .mappings()
        .all()
    )
    as_of = rows[0]["ran_at"] if rows else None
    return envelope([dict(r) for r in rows], "meta.quality_run", as_of)


@router.get("/quality/runs", response_model=Envelope[list[QualityRun]])
def quality_runs(limit: int = Query(30, ge=1, le=500), conn: Connection = Depends(get_conn)):
    rows = quality_run_rows(conn, limit)
    as_of = rows[0]["ran_at"] if rows else None
    return envelope([dict(r) for r in rows], "meta.quality_run", as_of)


@router.get("/quality/assessment")
def quality_assessment(conn: Connection = Depends(get_conn)):
    """Latest quality run, its batch association, same-run profiles, and dimension-ready checks."""
    run = (
        conn.execute(
            text(
                """
                with latest as (
                    select run_id
                    from meta.quality_run
                    group by run_id
                    order by max(ran_at) desc
                    limit 1
                )
                select q.run_id, min(q.ran_at) as ran_at,
                       count(*) as n_checks,
                       count(*) filter (where q.passed) as n_passed,
                       count(*) filter (where not q.passed and q.severity = 'error') as n_error_failed,
                       count(*) filter (where not q.passed and q.severity = 'warning') as n_warning_failed,
                       max(q.batch_id::text) as batch_id
                from meta.quality_run q join latest l using (run_id)
                group by q.run_id
                """
            )
        )
        .mappings()
        .first()
    )
    if run is None:
        return envelope(
            {
                "run": None,
                "assessed_batch": None,
                "latest_successful_batch": None,
                "checks": [],
                "tables": [],
            },
            "meta.quality_run, meta.ingestion_batch, meta.table_profile, meta.column_profile",
        )

    run_data = dict(run)
    checks = [
        dict(row)
        for row in conn.execute(
            text(
                """
                select check_name, check_source, severity, passed, observed_value,
                       threshold, message, ran_at
                from meta.quality_run
                where run_id = :run_id
                order by passed, severity, check_name
                """
            ),
            {"run_id": run_data["run_id"]},
        ).mappings()
    ]

    assessed_batch = None
    if run_data["batch_id"]:
        assessed_batch = (
            conn.execute(
                text(
                    """
                select batch_id, source_name, source_mode, started_at, finished_at,
                       status, rows_fetched, row_count
                from meta.ingestion_batch where batch_id = cast(:batch_id as uuid)
                """
                ),
                {"batch_id": run_data["batch_id"]},
            )
            .mappings()
            .first()
        )

    latest_batch = (
        conn.execute(
            text(
                """
            select batch_id, source_name, source_mode, started_at, finished_at,
                   status, rows_fetched, row_count
            from meta.ingestion_batch
            where status = 'success'
            order by finished_at desc nulls last
            limit 1
            """
            )
        )
        .mappings()
        .first()
    )

    profile_rows = [
        dict(row)
        for row in conn.execute(
            text(
                """
                select t.schema_name, t.table_name, t.row_count, t.profiled_at,
                       c.column_name, c.null_count, c.null_rate
                from meta.table_profile t
                left join meta.column_profile c
                  on c.run_id = t.run_id
                 and c.schema_name = t.schema_name
                 and c.table_name = t.table_name
                where t.run_id = :run_id
                  and t.schema_name in ('raw', 'staging', 'core', 'analytics')
                order by array_position(array['raw','staging','core','analytics'], t.schema_name),
                         t.table_name, c.column_name
                """
            ),
            {"run_id": run_data["run_id"]},
        ).mappings()
    ]

    tables_by_name: dict[str, dict] = {}
    for row in profile_rows:
        name = f"{row['schema_name']}.{row['table_name']}"
        table = tables_by_name.setdefault(
            name,
            {
                "schema_name": row["schema_name"],
                "table_name": row["table_name"],
                "row_count": row["row_count"],
                "profiled_at": row["profiled_at"],
                "columns": [],
            },
        )
        if row["column_name"] is not None:
            table["columns"].append(
                {
                    "column_name": row["column_name"],
                    "null_count": row["null_count"],
                    "null_rate": row["null_rate"],
                }
            )

    tables = list(tables_by_name.values())
    table_rows = {name: row["row_count"] for name, row in tables_by_name.items()}
    table_names = list(table_rows)
    for check in checks:
        check["dimension"] = dimension_for_check(check["check_name"], check["check_source"])
        check["assessed_table"] = assessed_table_for_check(
            check["check_name"], check["check_source"], table_names
        )
        add_check_detail(check, table_rows)

    payload = {
        "run": run_data,
        "assessed_batch": dict(assessed_batch) if assessed_batch else None,
        "latest_successful_batch": dict(latest_batch) if latest_batch else None,
        "checks": checks,
        "tables": tables,
    }
    return envelope(
        payload,
        "meta.quality_run, meta.ingestion_batch, meta.table_profile, meta.column_profile",
        run_data["ran_at"],
    )


@router.get("/layers", response_model=Envelope[list[LayerTable]])
def layers(conn: Connection = Depends(get_conn)):
    """Số dòng từng bảng ở mỗi tầng, theo lần profile mới nhất (quality.runner ghi)."""
    rows = layer_rows(conn)
    as_of = rows[0]["profiled_at"] if rows else None
    return envelope([dict(r) for r in rows], "meta.table_profile", as_of)
