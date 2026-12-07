{{ config(
    materialized='table',
    indexes=[{'columns': ['rank_a', 'rank_b']}],
    post_hook='analyze {{ this }}',
) }}
-- mart_symptom_pairs. Grain: một dòng cho mỗi cặp (symptom_a, symptom_b) trong top 30 triệu chứng, rank_a < rank_b.
-- Cùng công thức run_a11: support = co_reports / tổng báo cáo; lift = support / (supp_a * supp_b).
-- Xếp hạng theo số báo cáo giảm dần, hòa thì theo symptom_key. Không phụ thuộc bộ lọc.

with top_symptoms as (

    select
        symptom_key,
        symptom,
        count(distinct report_key) as reports,
        row_number() over (order by count(distinct report_key) desc, symptom_key) as rnk
    from {{ ref('mart_report_symptom') }}
    group by symptom_key, symptom
    order by reports desc, symptom_key
    limit 30

),

total as (

    select count(*)::bigint as n from {{ ref('mart_report') }}

),

selected as (

    select distinct s.report_key, t.symptom_key, t.symptom, t.reports, t.rnk
    from {{ ref('mart_report_symptom') }} as s
    join top_symptoms as t on t.symptom_key = s.symptom_key

),

pairs as (

    select
        a.symptom as symptom_a,
        b.symptom as symptom_b,
        a.rnk::integer as rank_a,
        b.rnk::integer as rank_b,
        a.reports as reports_with_a,
        b.reports as reports_with_b,
        count(*)::bigint as co_reports
    from selected as a
    join selected as b on b.report_key = a.report_key and b.rnk > a.rnk
    group by a.symptom, b.symptom, a.rnk, b.rnk, a.reports, b.reports

)

select
    p.symptom_a,
    p.symptom_b,
    p.rank_a,
    p.rank_b,
    p.co_reports,
    p.reports_with_a,
    p.reports_with_b,
    t.n as total_reports,
    p.co_reports::float8 / t.n as support,
    p.co_reports::float8 / p.reports_with_a as p_b_given_a,
    p.co_reports::float8 / p.reports_with_b as p_a_given_b,
    (p.co_reports::float8 / t.n)
        / nullif((p.reports_with_a::float8 / t.n) * (p.reports_with_b::float8 / t.n), 0) as lift
from pairs as p
cross join total as t
