{{ config(materialized='table', indexes=[
    {'columns': ['report_key'], 'unique': True}, {'columns': ['state_code']}
], post_hook='analyze {{ this }}') }}

select
    r.report_key,
    coalesce(s.state_code, 'UNKNOWN') as state_code,
    case upper(trim(d."RECOVD")) when 'Y' then 'Y' when 'N' then 'N' else 'UNKNOWN' end as recovery,
    nullif(trim(d."LAB_DATA"), '') is not null as has_lab,
    nullif(trim(d."SYMPTOM_TEXT"), '') is not null as has_narrative
from {{ ref('fct_report') }} r
left join {{ ref('dim_state') }} s on s.state_key = r.state_key
left join lateral (
    select d."RECOVD", d."LAB_DATA", d."SYMPTOM_TEXT"
    from {{ source('raw', 'vaers_data') }} d
    where d."VAERS_ID" = r.vaers_id and d._batch_id = r.batch_id
    order by d._ingested_at desc, d._row_hash
    limit 1
) d on true
