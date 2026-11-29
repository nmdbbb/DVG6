{{ config(
    materialized='table',
    indexes=[
        {'columns': ['symptom']},
        {'columns': ['report_key', 'symptom_key'], 'unique': True},
    ],
    post_hook='analyze {{ this }}',
) }}
-- mart_report_symptom. Grain: một dòng cho mỗi cặp (report_key, symptom) của báo cáo.
-- Loại symptom_key = -1 (không map được dim_symptom) như mọi workflow A1-A12; đếm báo cáo bằng count(distinct report_key).

select
    fs.report_key,
    fs.symptom_key,
    ds.symptom_name as symptom
from {{ ref('fct_report_symptom') }} as fs
join {{ ref('dim_symptom') }} as ds on ds.symptom_key = fs.symptom_key
where fs.symptom_key <> -1
