-- fct_report_symptom. Grain: one row per (report_key, symptom_key).
-- Keep the source row hashes that produced each standardized report-symptom pair.

with latest_symptom_version as (

    select distinct on (s.vaers_id)
        s.vaers_id,
        s.row_hash as raw_row_hash
    from {{ ref('stg_vaers__symptom_rows') }} as s
    inner join {{ ref('fct_report') }} as r
        on r.vaers_id = s.vaers_id
    order by s.vaers_id, s.snapshot_as_of desc, s.last_seen_at desc, s.row_hash

),

latest_symptom_rows as (

    select s.*
    from {{ ref('stg_vaers__symptoms') }} as s
    inner join latest_symptom_version as latest
        on latest.vaers_id = s.vaers_id
       and latest.raw_row_hash = s.raw_row_hash

),

report_symptoms as (

    select
        r.report_key,
        s.raw_row_hash as source_row_hash,
        s.batch_id as source_batch_id,
        regexp_replace(
            regexp_replace(
                regexp_replace(trim(s.symptom_name), '\s+', ' ', 'g'),
                '(?i)^vaccination site\y',
                'Injection site'
            ),
            '(?i)\yvaccination site\y',
            'injection site',
            'g'
        ) as clean_symptom_name
    from {{ ref('fct_report') }} as r
    join latest_symptom_rows as s
        on s.vaers_id = r.vaers_id
    where s.symptom_name is not null
      and trim(s.symptom_name) <> ''

),

mapped_symptoms as (

    select
        rs.report_key,
        coalesce(d.symptom_key, -1)::bigint as symptom_key,
        rs.source_row_hash,
        rs.source_batch_id
    from report_symptoms as rs
    left join {{ ref('dim_symptom') }} as d
        on d.symptom_name = rs.clean_symptom_name
       and d.symptom_key <> -1

)

select
    report_key,
    symptom_key,
    array_agg(distinct source_row_hash order by source_row_hash) as source_row_hashes,
    array_agg(distinct source_batch_id order by source_batch_id) as source_batch_ids
from mapped_symptoms
group by report_key, symptom_key
