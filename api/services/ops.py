"""Truy vấn vận hành dùng chung của /meta và /admin: lô nạp, lần chạy quality, số dòng từng tầng. Chỉ đọc schema meta."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import Connection, text

BATCH_SQL = """
    select batch_id, source_name, source_mode, started_at, finished_at, status, rows_fetched,
           row_count, bytes, error_message,
           extract(epoch from finished_at - started_at)::float as duration_seconds,
           case when b.status = 'failed' then (
               select min(s.finished_at) from meta.ingestion_batch s
               where s.source_name = b.source_name and s.status = 'success'
                 and s.started_at > b.started_at
           ) end as reloaded_at
    from meta.ingestion_batch b
    where (cast(:source as text) is null or source_name = :source)
      and (cast(:status as text) is null or status = :status)
      and (cast(:mode as text) is null or source_mode = :mode)
      and (cast(:batch_id as uuid) is null or batch_id = :batch_id)
    order by started_at desc
    limit :limit
"""

QUALITY_RUNS_SQL = """
    select run_id, min(ran_at) as ran_at, count(*) as n_checks,
           count(*) filter (where passed) as n_passed,
           count(*) filter (where not passed and severity = 'error')   as n_error_failed,
           count(*) filter (where not passed and severity = 'warning') as n_warning_failed
    from meta.quality_run
    group by run_id
    order by ran_at desc
    limit :limit
"""

LAYER_SQL = """
    select schema_name, table_name, row_count, profiled_at
    from meta.table_profile
    where run_id = (select run_id from meta.table_profile order by profiled_at desc limit 1)
    order by array_position(array['raw','staging','core','analytics','meta'], schema_name),
             table_name
"""


def batch_rows(
    conn: Connection,
    *,
    source: str | None = None,
    status: str | None = None,
    mode: str | None = None,
    batch_id: UUID | None = None,
    limit: int = 100,
) -> list[dict]:
    params = {
        "source": source,
        "status": status,
        "mode": mode,
        "batch_id": str(batch_id) if batch_id else None,
        "limit": limit,
    }
    return [dict(r) for r in conn.execute(text(BATCH_SQL), params).mappings().all()]


def quality_run_rows(conn: Connection, limit: int = 30) -> list[dict]:
    return [dict(r) for r in conn.execute(text(QUALITY_RUNS_SQL), {"limit": limit}).mappings()]


def layer_rows(conn: Connection) -> list[dict]:
    """Số dòng từng bảng ở mỗi tầng, theo lần profile mới nhất (quality.runner ghi)."""
    return [dict(r) for r in conn.execute(text(LAYER_SQL)).mappings().all()]
