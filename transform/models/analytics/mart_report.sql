{{ config(
    materialized='table',
    indexes=[
        {'columns': ['report_key'], 'unique': True},
        {'columns': ['recv_month']},
        {'columns': ['recvdate']},
        {'columns': ['age_group']},
        {'columns': ['sex']},
    ],
    post_hook='analyze {{ this }}',
) }}
-- mart_report. Grain: một dòng cho mỗi báo cáo trong core.fct_report (đã khử trùng lặp).
-- Nhãn age_group/sex giữ đúng như analysis/eda_workflows.py (run_a12) để số khớp notebook.

select
    r.report_key,
    r.recvdate,
    date_trunc('month', r.recvdate)::date as recv_month,
    extract(year from r.recvdate)::integer as report_year,
    case
        when r.age_group_key = -1 or ag.age_group_label is null then 'UNKNOWN'
        else ag.age_group_label
    end as age_group,
    case
        when r.sex_key = -1 or sx.sex_code is null or upper(sx.sex_code) in ('U', 'UNKNOWN')
            then 'UNKNOWN / UNSPECIFIED'
        else sx.sex_code
    end as sex,
    r.age_yrs,
    r.numdays,
    r.hospital,
    r.er_visit,
    r.life_threatening,
    r.disabled,
    r.died,
    r.batch_id
from {{ ref('fct_report') }} as r
left join {{ ref('dim_age_group') }} as ag on ag.age_group_key = r.age_group_key
left join {{ ref('dim_sex') }} as sx on sx.sex_key = r.sex_key
