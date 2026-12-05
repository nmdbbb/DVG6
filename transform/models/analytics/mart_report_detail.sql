-- One published report. Use the original VAERS ID (including leading zeroes)
-- and the same successful VAERSDATA batch as the canonical warehouse row.
select
    r.report_key,
    c.vaers_id as source_id,
    c.vax_date,
    c.onset_date,
    c.hospdays,
    nullif(trim(d."SYMPTOM_TEXT"), '') as narrative,
    nullif(trim(d."LAB_DATA"), '') as lab_data,
    nullif(trim(d."RECOVD"), '') as recovery_code,
    d."VAERS_ID" is not null as has_source_report,
    coalesce(v.vaccines, '[]'::jsonb) as vaccines
from {{ ref('mart_report') }} r
join {{ ref('fct_report') }} c on c.report_key = r.report_key and c.batch_id = r.batch_id
left join lateral (
    select d."VAERS_ID", d."SYMPTOM_TEXT", d."LAB_DATA", d."RECOVD"
    from {{ source('raw', 'vaers_data') }} d
    where d."VAERS_ID" = c.vaers_id and d._batch_id = c.batch_id
    order by d._ingested_at desc, d._row_hash
    limit 1
) d on true
left join lateral (
    select jsonb_agg(jsonb_build_object(
        'type', nullif(trim(x."VAX_TYPE"), ''),
        'product', nullif(trim(x."VAX_NAME"), ''),
        'manufacturer', nullif(trim(x."VAX_MANU"), ''),
        'lot', nullif(trim(x."VAX_LOT"), ''),
        'dose', nullif(trim(x."VAX_DOSE_SERIES"), ''),
        'route', nullif(trim(x."VAX_ROUTE"), ''),
        'site', nullif(trim(x."VAX_SITE"), '')
    ) order by x."ORDER", x._row_hash) as vaccines
    from (
        select distinct on (coalesce(nullif(trim(v."ORDER"), ''), v._row_hash))
            v."ORDER", v."VAX_TYPE", v."VAX_NAME", v."VAX_MANU", v."VAX_LOT",
            v."VAX_DOSE_SERIES", v."VAX_ROUTE", v."VAX_SITE", v._row_hash
        from {{ source('raw', 'vaers_vax') }} v
        join {{ source('meta', 'ingestion_batch') }} b on b.batch_id = v._batch_id
        where v."VAERS_ID" = c.vaers_id and b.status = 'success'
        order by coalesce(nullif(trim(v."ORDER"), ''), v._row_hash), v._ingested_at desc, v._row_hash
    ) x
) v on true
