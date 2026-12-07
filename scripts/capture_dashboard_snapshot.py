"""Record a quality-checked publication and report-level fingerprints in the local warehouse."""

import json
from uuid import NAMESPACE_URL, uuid5

import psycopg
from psycopg.rows import dict_row

from common.db import assert_local, conninfo


def capture(dsn: str) -> dict:
    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        conn.execute("set transaction isolation level repeatable read")
        conn.execute("set local max_parallel_workers_per_gather = 0")
        conn.execute("set local statement_timeout = '180s'")
        quality = conn.execute(
            """
            select run_id::text as id, max(ran_at) as ran_at,
                   count(*) filter (where not passed and severity='error') as errors
            from meta.quality_run group by run_id order by max(ran_at) desc limit 1
        """
        ).fetchone()
        source = conn.execute(
            """
            select count(*) as reports, array_agg(distinct r.batch_id order by r.batch_id) as batches,
                   max(b.finished_at) as as_of,
                   concat_ws(':', pg_relation_filenode('analytics.mart_report'::regclass),
                                  pg_relation_filenode('analytics.mart_report_symptom'::regclass),
                                  pg_relation_filenode('analytics.mart_report_vaccine'::regclass)) as version
            from analytics.mart_report r join meta.ingestion_batch b on b.batch_id=r.batch_id
        """
        ).fetchone()
        if (
            not quality
            or quality["errors"]
            or not source["reports"]
            or source["as_of"] > quality["ran_at"]
        ):
            raise RuntimeError(
                "Cần lần kiểm tra chất lượng thành công sau batch nguồn trước khi chụp snapshot."
            )
        identity = json.dumps([source["version"], source["batches"], quality["id"]], default=str)
        publication_id = uuid5(NAMESPACE_URL, "dvg6:surveillance:" + identity)
        created = conn.execute(
            """
            insert into ops.warehouse_publication (id, warehouse_version, as_of, quality_run, source_batches, reports)
            values (%(id)s, %(version)s, %(as_of)s, %(quality)s, %(batches)s, %(reports)s)
            on conflict (id) do nothing returning id
        """,
            {**source, "id": publication_id, "quality": quality["id"]},
        ).fetchone()
        if created:
            result = conn.execute(
                """
                with symptoms as (
                    select report_key, md5(jsonb_agg(symptom order by symptom)::text) fingerprint
                    from analytics.mart_report_symptom group by report_key
                ), vaccines as (
                    select report_key, md5(jsonb_agg(jsonb_build_array(manufacturer,product,dose_series)
                        order by manufacturer,product,dose_series)::text) fingerprint
                    from analytics.mart_report_vaccine group by report_key
                ), raw_versions as (
                    select distinct on (d."VAERS_ID",d._batch_id) d."VAERS_ID" as vaers_id, d._batch_id, d._row_hash
                    from raw.vaers_data d
                    where d._batch_id=any(%(batches)s)
                    order by d."VAERS_ID",d._batch_id,d._ingested_at desc,d._row_hash
                )
                insert into ops.warehouse_publication_report (
                    publication_id,report_key,recvdate,batch_id,raw_report_hash,
                    report_fingerprint,symptom_fingerprint,vaccine_fingerprint)
                select %(id)s,r.report_key,r.recvdate,r.batch_id,raw_version._row_hash,
                       md5((to_jsonb(r) - 'batch_id')::text),s.fingerprint,v.fingerprint
                from analytics.mart_report r
                join core.fct_report c on c.report_key=r.report_key and c.batch_id=r.batch_id
                left join symptoms s on s.report_key=r.report_key
                left join vaccines v on v.report_key=r.report_key
                left join raw_versions raw_version on raw_version.vaers_id=c.vaers_id
                    and raw_version._batch_id=c.batch_id
            """,
                {"id": publication_id, "batches": source["batches"]},
            )
            if result.rowcount != source["reports"]:
                raise RuntimeError("Số dòng snapshot khác tổng số báo cáo đã công bố.")
    return {
        "publication_id": str(publication_id),
        "reports": source["reports"],
        "created": bool(created),
    }


if __name__ == "__main__":
    assert_local("capture dashboard snapshot")
    print(json.dumps(capture(conninfo("etl_writer"))))
