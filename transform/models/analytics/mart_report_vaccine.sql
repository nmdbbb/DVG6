{{ config(
    materialized='table',
    indexes=[
        {'columns': ['manufacturer']},
        {'columns': ['product']},
        {'columns': ['report_key']},
    ],
    post_hook='analyze {{ this }}',
) }}
-- mart_report_vaccine. Grain: một dòng cho mỗi (report_key, manufacturer, product, dose_series).
-- Một báo cáo có thể ghi nhiều vắc xin nên xuất hiện ở nhiều nhóm: luôn count(distinct report_key).
-- Báo cáo không có dòng vắc xin vẫn có một dòng UNKNOWN (giống LEFT JOIN trong run_a12).

select distinct
    r.report_key,
    coalesce(nullif(btrim(dv.vax_manu), ''), 'UNKNOWN')    as manufacturer,
    coalesce(nullif(btrim(dv.vax_name), ''), 'UNKNOWN')    as product,
    coalesce(nullif(btrim(rv.dose_series), ''), 'UNKNOWN') as dose_series
from {{ ref('fct_report') }} as r
left join {{ ref('fct_report_vaccine') }} as rv on rv.report_key = r.report_key
left join {{ ref('dim_vaccine') }} as dv on dv.vaccine_key = rv.vaccine_key
