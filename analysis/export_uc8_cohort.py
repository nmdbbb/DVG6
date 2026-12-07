"""Export one row per canonical VAERS report for the offline UC8 study."""

import argparse
import csv
import json
import sys
from datetime import date

from sqlalchemy import text

from api.deps import engine

# Exclude directly outcome-coded terms before counting the remaining terms.
DIRECT_OUTCOME = (
    r"\m(death|died|dead|fatal|fatality|hospitali[sz]ation|hospitali[sz]ed|hospital admission|"
    r"hospital stay|inpatient|life[- ]threatening|permanent disabilit(y|ies)|disability|disabled|"
    r"birth defect|congenital anomal(y|ies)|emergency (room|department|visit)|intensive care|ICU)\M"
)

EXPORT = """
with vaccine as (
    select report_key,
           case count(distinct manufacturer) filter (where manufacturer <> 'UNKNOWN')
               when 0 then 'UNKNOWN'
               when 1 then max(manufacturer) filter (where manufacturer <> 'UNKNOWN')
               else 'MULTIPLE'
           end as manufacturer,
           case count(distinct dose_group) filter (where dose_group <> 'UNKNOWN')
               when 0 then 'UNKNOWN'
               when 1 then max(dose_group) filter (where dose_group <> 'UNKNOWN')
               else 'MULTIPLE'
           end as dose
    from (
        select report_key, manufacturer,
               case
                   when trim(dose_series) in ('1', '2', '3') then trim(dose_series)
                   when trim(dose_series) ~ '^[4-9]$|^[1-9][0-9]+$' then '4+'
                   else 'UNKNOWN'
               end as dose_group
        from analytics.mart_surveillance_vaccine_traits
        where vaccine_type = 'COVID19'
    ) rows
    group by report_key
), terms as (
    select report_key,
           count(*) filter (where symptom !~* :direct_outcome) as symptom_count,
           count(*) filter (where symptom ~* :direct_outcome) as removed_term_count
    from analytics.mart_report_symptom
    group by report_key
)
select r.report_key, r.recvdate, r.age_group, r.sex,
       coalesce(v.manufacturer, 'UNKNOWN') as manufacturer,
       coalesce(v.dose, 'UNKNOWN') as dose,
       case when d.onset_date <= r.recvdate then r.numdays end as onset_days,
       coalesce(d.onset_date > r.recvdate, false)::int as onset_after_received,
       coalesce(t.symptom_count, 0) as symptom_count,
       coalesce(t.removed_term_count, 0) as removed_term_count,
       r.hospital::int + 2 * r.life_threatening::int + 4 * r.disabled::int + 8 * r.died::int as core_outcome_mask
from analytics.mart_report r
left join analytics.mart_report_detail d using (report_key)
left join vaccine v using (report_key)
left join terms t using (report_key)
where r.recvdate between :start and :end
order by r.report_key
"""


def write_cohort(conn, start, end, stream) -> int:
    """Ghi cohort (CSV) cho khoảng ngày nhận [start, end]; trả số báo cáo."""
    result = conn.execution_options(yield_per=20_000).execute(
        text(EXPORT), {"direct_outcome": DIRECT_OUTCOME, "start": start, "end": end}
    )
    writer = csv.writer(stream)
    writer.writerow(result.keys())
    count = 0
    for row in result:
        writer.writerow(row)
        count += 1
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=date.fromisoformat, default=date(2021, 1, 1))
    parser.add_argument("--end", type=date.fromisoformat, default=date(2021, 12, 31))
    args = parser.parse_args()
    with engine.connect() as conn:
        conn.exec_driver_sql("set transaction isolation level repeatable read, read only")
        conn.exec_driver_sql("set local statement_timeout = '180s'")
        batches = (
            conn.execute(
                text(
                    """
            select distinct r.batch_id, b.source_name, b.finished_at
            from analytics.mart_report r join meta.ingestion_batch b on b.batch_id = r.batch_id
            where r.recvdate between :start and :end
        """
                ),
                {"start": args.start, "end": args.end},
            )
            .mappings()
            .all()
        )
        print(
            json.dumps(
                {
                    "source_batches": [dict(row) for row in batches],
                    "term_exclusion": DIRECT_OUTCOME,
                },
                default=str,
            ),
            file=sys.stderr,
        )
        write_cohort(conn, args.start, args.end, sys.stdout)


if __name__ == "__main__":
    main()
