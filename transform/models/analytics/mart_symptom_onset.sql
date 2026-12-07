{{ config(
    materialized='table',
    indexes=[{'columns': ['symptom_rank']}],
    post_hook='analyze {{ this }}',
) }}
-- mart_symptom_onset. Grain: một dòng cho mỗi triệu chứng trong top 20 (theo số báo cáo có ngày tiêm và khởi phát hợp lệ),
-- không lọc — đường nhanh của A9. Cùng công thức run_a9: numdays = khởi phát - tiêm, đã loại ngày không hợp lệ
-- (khởi phát trước tiêm, tiêm sau ngày nhận...); râu theo 1,5 IQR; hòa thì theo tên triệu chứng.

with v as (

    select symptom_key, symptom, numdays as d
    from {{ ref('mart_report_symptom') }}
    where numdays is not null

),

chosen as (

    select
        symptom_key,
        symptom,
        count(*)::bigint as report_count,
        (row_number() over (order by count(*) desc, symptom))::integer as symptom_rank
    from v
    group by symptom_key, symptom
    order by report_count desc, symptom
    limit 20

),

q as (

    select
        c.symptom_key, c.symptom, c.symptom_rank, c.report_count,
        min(v.d) as min_days,
        percentile_cont(0.25) within group (order by v.d) as q1_days,
        percentile_cont(0.50) within group (order by v.d) as median_days,
        percentile_cont(0.75) within group (order by v.d) as q3_days,
        max(v.d) as max_days,
        count(*) filter (where v.d between 0 and 1)::bigint as reports_0_1_day,
        count(*) filter (where v.d between 2 and 7)::bigint as reports_2_7_days,
        count(*) filter (where v.d between 8 and 30)::bigint as reports_8_30_days,
        count(*) filter (where v.d > 30)::bigint as reports_over_30_days
    from chosen as c
    join v on v.symptom_key = c.symptom_key
    group by c.symptom_key, c.symptom, c.symptom_rank, c.report_count

)

select
    q.symptom, q.symptom_rank, q.report_count,
    q.min_days, q.q1_days, q.median_days, q.q3_days, q.max_days,
    min(v.d) filter (where v.d >= q.q1_days - 1.5 * (q.q3_days - q.q1_days)) as lower_whisker,
    max(v.d) filter (where v.d <= q.q3_days + 1.5 * (q.q3_days - q.q1_days)) as upper_whisker,
    q.reports_0_1_day, q.reports_2_7_days, q.reports_8_30_days, q.reports_over_30_days
from q
join v on v.symptom_key = q.symptom_key
group by q.symptom, q.symptom_rank, q.report_count, q.min_days, q.q1_days, q.median_days, q.q3_days, q.max_days,
         q.reports_0_1_day, q.reports_2_7_days, q.reports_8_30_days, q.reports_over_30_days
