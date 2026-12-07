{{ config(
    materialized='table',
    indexes=[{'columns': ['dimension', 'value'], 'unique': True}],
    post_hook='analyze {{ this }}',
) }}
-- mart_dimension_value. Grain: một dòng cho mỗi (dimension, value) dùng cho dropdown bộ lọc.
-- n_reports = số báo cáo khác nhau có giá trị đó. UNKNOWN luôn được giữ để chọn được.

with outcomes as (

    select 'hospitalized' as value, 'Nhập viện' as label, 1 as sort_order,
           count(*) filter (where hospital) as n
    from {{ ref('mart_report') }}
    union all
    select 'er_visit', 'Cấp cứu', 2, count(*) filter (where er_visit) from {{ ref('mart_report') }}
    union all
    select 'life_threatening', 'Đe dọa tính mạng', 3, count(*) filter (where life_threatening)
    from {{ ref('mart_report') }}
    union all
    select 'disability', 'Khuyết tật', 4, count(*) filter (where disabled) from {{ ref('mart_report') }}
    union all
    select 'death', 'Tử vong', 5, count(*) filter (where died) from {{ ref('mart_report') }}

)

select 'manufacturer' as dimension, manufacturer as value, manufacturer as label,
       count(distinct report_key)::bigint as n_reports, 0 as sort_order
from {{ ref('mart_report_vaccine') }}
group by manufacturer
union all
select 'product', product, product, count(distinct report_key)::bigint, 0
from {{ ref('mart_report_vaccine') }}
group by product
union all
select 'age_group', age_group, age_group, count(*)::bigint,
       case age_group when '5-11' then 1 when '12-15' then 2 when '16-18' then 3 when '19-30' then 4
            when '31-50' then 5 when '51-65' then 6 when '66+' then 7 else 99 end
from {{ ref('mart_report') }}
group by age_group
union all
select 'sex', sex, sex, count(*)::bigint,
       case sex when 'F' then 1 when 'M' then 2 else 99 end
from {{ ref('mart_report') }}
group by sex
union all
select 'report_year', report_year::text, report_year::text, count(*)::bigint, 0
from {{ ref('mart_report') }}
where report_year is not null
group by report_year
union all
select 'symptom', symptom, symptom, count(distinct report_key)::bigint, 0
from {{ ref('mart_report_symptom') }}
group by symptom
union all
select 'outcome', value, label, n::bigint, sort_order from outcomes
