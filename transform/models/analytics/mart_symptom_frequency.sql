{{ config(
    materialized='table',
    indexes=[{'columns': ['symptom_rank', 'manufacturer']}],
    post_hook='analyze {{ this }}',
) }}
-- mart_symptom_frequency. Grain: (symptom, manufacturer) cho top 50 triệu chứng, không lọc — đường nhanh của A1.
-- Cùng công thức run_a1: mẫu số = số báo cáo khác nhau của hãng (PFIZER-BIONTECH, MODERNA, JANSSEN); top theo số báo cáo
-- toàn bộ, hòa theo symptom_key. API dùng bảng này khi không có bộ lọc và kiểm tra khớp với đường tính trực tiếp.

with rm as (

    select distinct report_key, manufacturer
    from {{ ref('mart_report_vaccine') }}
    where manufacturer in ('PFIZER-BIONTECH', 'MODERNA', 'JANSSEN')

),

totals as (

    select manufacturer, count(*)::bigint as total from rm group by manufacturer

),

top_symptoms as (

    select
        symptom_key,
        symptom,
        (row_number() over (order by count(*) desc, symptom_key))::integer as symptom_rank
    from {{ ref('mart_report_symptom') }}
    group by symptom_key, symptom
    order by count(*) desc, symptom_key
    limit 50

)

select
    t.symptom,
    t.symptom_rank,
    rm.manufacturer,
    count(*)::bigint as n_reports,
    tot.total as denominator,
    round(100.0 * count(*) / nullif(tot.total, 0), 3)::float8 as pct
from {{ ref('mart_report_symptom') }} as s
join top_symptoms as t on t.symptom_key = s.symptom_key
join rm on rm.report_key = s.report_key
join totals as tot on tot.manufacturer = rm.manufacturer
group by t.symptom, t.symptom_rank, rm.manufacturer, tot.total
