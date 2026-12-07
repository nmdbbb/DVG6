{{ config(
    materialized='table',
    indexes=[
        {'columns': ['report_key', 'symptom_key'], 'unique': True},
        {'columns': ['symptom_key']},
        {'columns': ['symptom', 'report_key']},
        {'columns': ['recvdate']},
        {'columns': ['age_group', 'sex', 'recvdate']},
    ],
    post_hook='analyze {{ this }}',
) }}
-- mart_report_symptom. Grain: một dòng cho mỗi cặp (report_key, symptom_key) của báo cáo — DUY NHẤT (dedupe lúc build,
-- có test). Nhờ vậy count(*) trên tập con đã lọc bằng số báo cáo khác nhau, không cần count(distinct).
-- Loại symptom_key = -1 (không map được dim_symptom) như mọi workflow A1-A12.
-- Các cột bộ lọc (recvdate, age_group, sex, cờ kết cục, numdays) được sao từ mart_report để lọc không cần join.

select distinct on (fs.report_key, fs.symptom_key)
    fs.report_key,
    fs.symptom_key,
    ds.symptom_name as symptom,
    r.recvdate,
    r.recv_month,
    r.age_group,
    r.sex,
    r.numdays,
    r.hospital,
    r.er_visit,
    r.life_threatening,
    r.disabled,
    r.died
from {{ ref('fct_report_symptom') }} as fs
join {{ ref('dim_symptom') }} as ds on ds.symptom_key = fs.symptom_key
join {{ ref('mart_report') }} as r on r.report_key = fs.report_key
where fs.symptom_key <> -1
order by fs.report_key, fs.symptom_key
