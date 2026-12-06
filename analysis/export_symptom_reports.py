"""Export a deterministic report sample from the dashboard warehouse as JSON lines."""
import argparse
import json
from datetime import date

from sqlalchemy import text

from api.deps import engine


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--end", type=date.fromisoformat, required=True)
    parser.add_argument("--size", type=int, default=25_000)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.start > args.end or args.size < 1:
        parser.error("Expected an ordered date range and a positive sample size.")
    params = {"start": args.start, "end": args.end, "size": args.size, "seed": str(args.seed)}
    with engine.connect() as conn:
        conn.exec_driver_sql("set transaction isolation level repeatable read, read only")
        conn.exec_driver_sql("set local statement_timeout = '60s'")
        population = conn.execute(text("""
            select count(*) from analytics.mart_report
            where recvdate between :start and :end
        """), params).scalar_one()
        as_of = conn.execute(text("""
            select max(finished_at) from meta.ingestion_batch where status = 'success'
        """)).scalar_one()
        rows = conn.execute(text("""
            with sampled as materialized (
                select report_key, recvdate, md5(report_key::text || ':' || :seed) as sample_order
                from analytics.mart_report
                where recvdate between :start and :end
                order by sample_order, report_key limit :size
            )
            select r.report_key, r.recvdate, array(
                select s.symptom from analytics.mart_report_symptom s
                where s.report_key = r.report_key order by s.symptom
            ) as symptoms
            from sampled r order by r.sample_order, r.report_key
        """), params)
        print(json.dumps({"start": args.start.isoformat(), "end": args.end.isoformat(),
                          "population": population, "sampling_seed": args.seed,
                          "warehouse_as_of": as_of.isoformat() if as_of else None}))
        for row in rows:
            print(json.dumps([row.report_key, row.recvdate.isoformat(), row.symptoms]))


if __name__ == "__main__":
    main()
