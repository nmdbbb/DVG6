{{ config(materialized='table', indexes=[
    {'columns': ['report_key']}, {'columns': ['lot']}, {'columns': ['product']},
    {'columns': ['dose_series']}, {'columns': ['manufacturer']}
], post_hook='analyze {{ this }}') }}

-- The active analytical cohort is COVID-19 and uses normalized product and maker
-- names from the existing vaccine mart. Raw VAERSVAX rows preserve dose and lot.
with source_vax as (
    select distinct on (v.vaers_id, coalesce(v.vax_order::text, v.row_hash))
        v.vaers_id, v.vax_type, v.vax_name, v.vax_manu, v.vax_lot, v.vax_dose_series
    from {{ ref('stg_vaers__vax') }} v
    where v.vax_type = 'COVID19'
    order by v.vaers_id, coalesce(v.vax_order::text, v.row_hash), v.ingested_at desc, v.row_hash
), normalized as (
    select r.report_key, d.vax_type as vaccine_type, coalesce(d.vax_name, 'UNKNOWN') as product,
           coalesce(d.vax_manu, 'UNKNOWN') as manufacturer,
           case when upper(v.vax_lot) in ('UNK', 'UNKNOWN', 'N/A', 'NA', 'U') then 'UNKNOWN'
                else coalesce(upper(v.vax_lot), 'UNKNOWN') end as lot,
           case when v.vax_dose_series in ('UNK', 'UNKNOWN', 'N/A', 'NA', 'U') then 'UNKNOWN'
                else coalesce(v.vax_dose_series, 'UNKNOWN') end as dose_series
    from {{ ref('fct_report') }} r
    join source_vax v on v.vaers_id = r.vaers_id
    left join {{ ref('dim_vaccine') }} d
      on d.vax_type = v.vax_type and d.vax_name = coalesce(v.vax_name, 'UNKNOWN')
     and d.vax_manu = case
       when v.vax_manu like '%PFIZER%' or v.vax_manu like '%BIONTECH%' then 'PFIZER-BIONTECH'
       when v.vax_manu like '%MODERNA%' then 'MODERNA'
       when v.vax_manu like '%JANSSEN%' or v.vax_manu like '%JOHNSON%' then 'JANSSEN'
       else 'OTHER' end
)
select distinct report_key, coalesce(vaccine_type, 'COVID19') as vaccine_type, product,
       manufacturer, lot, dose_series
from normalized
