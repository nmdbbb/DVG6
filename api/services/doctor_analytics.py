from datetime import date, timedelta

from sqlalchemy import Connection

from api.schemas.doctor_analytics import CohortEvidence
from api.services.query import OUTCOME_COLUMN, fetch_rows, where_sql


def capture_evidence(
    conn: Connection, clauses: list[str], params: dict, start: date, end: date
) -> CohortEvidence:
    flags = ", ".join(
        f"count(*) filter (where r.{column}) as {outcome}"
        for outcome, column in OUTCOME_COLUMN.items()
    )
    rows = fetch_rows(
        conn,
        f"""
        select date_trunc('week', r.recvdate)::date as monday, count(*) as reports, {flags}
        from analytics.mart_report r{where_sql(clauses)}
        group by 1 order by 1
    """,
        params,
    )
    return CohortEvidence(
        reports=sum(row["reports"] for row in rows),
        weeks=[
            {
                "start": max(row["monday"], start),
                "end": min(row["monday"] + timedelta(days=6), end),
                "reports": row["reports"],
            }
            for row in rows
        ],
        outcomes=[
            {"outcome": outcome, "reports": sum(row[outcome] for row in rows)}
            for outcome in OUTCOME_COLUMN
        ],
    )
