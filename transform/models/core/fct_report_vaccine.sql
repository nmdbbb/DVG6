-- fct_report_vaccine. Grain: one row per (report_key, vaccine_key, dose_series).
-- Keep source row hashes that produced each standardized report-vaccine pair.

with latest_vaccine_row as (

    select *
    from (
        select
            v.*,
            row_number() over (
                partition by v.vaers_id, coalesce(v.vax_order::text, v.row_hash)
                order by v.snapshot_as_of desc, v.last_seen_at desc, v.row_hash
            ) as version_rank
        from {{ ref('stg_vaers__vax') }} as v
        inner join {{ ref('fct_report') }} as r
            on r.vaers_id = v.vaers_id
    ) as ranked
    where version_rank = 1

),

report_vaccines as (

    select
        r.report_key,
        v.row_hash as source_row_hash,
        v.batch_id as source_batch_id,
        coalesce(v.vax_type, 'UNKNOWN') as vax_type,
        case
            when v.vax_manu like '%PFIZER%' or v.vax_manu like '%BIONTECH%' then 'PFIZER-BIONTECH'
            when v.vax_manu like '%MODERNA%' then 'MODERNA'
            when v.vax_manu like '%JANSSEN%' or v.vax_manu like '%JOHNSON%' then 'JANSSEN'
            else 'OTHER'
        end as vax_manu,
        coalesce(v.vax_name, 'UNKNOWN') as vax_name,
        case
            when v.vax_dose_series in ('UNK', 'UNKNOWN', '') then null
            else v.vax_dose_series
        end as dose_series
    from {{ ref('fct_report') }} as r
    join latest_vaccine_row as v
        on v.vaers_id = r.vaers_id
    where v.vax_type = 'COVID19'

),

mapped_vaccines as (

    select
        rv.report_key,
        coalesce(d.vaccine_key, -1)::bigint as vaccine_key,
        rv.dose_series,
        rv.source_row_hash,
        rv.source_batch_id
    from report_vaccines as rv
    left join {{ ref('dim_vaccine') }} as d
        on d.vax_type = rv.vax_type
       and d.vax_manu = rv.vax_manu
       and d.vax_name = rv.vax_name
       and d.vaccine_key <> -1

)

select
    report_key,
    vaccine_key,
    dose_series,
    array_agg(distinct source_row_hash order by source_row_hash) as source_row_hashes,
    array_agg(distinct source_batch_id order by source_batch_id) as source_batch_ids
from mapped_vaccines
group by report_key, vaccine_key, dose_series
