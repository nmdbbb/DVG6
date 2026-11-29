{{ config(
    materialized='table',
    indexes=[{'columns': ['symptom_rank', 'outcome']}],
    post_hook='analyze {{ this }}',
) }}
-- mart_symptom_outcome. Grain: (symptom, outcome) cho top 50 triệu chứng, không lọc — đường nhanh của A10.
-- Cùng công thức run_a10: mẫu số = số báo cáo có triệu chứng; top theo số báo cáo giảm dần, hòa theo tên triệu chứng.
-- outcome: hospitalized | er_visit | life_threatening | disability | death.

with per_symptom as (

    select
        symptom,
        count(*)::bigint as denominator,
        count(*) filter (where hospital)::bigint as hospitalized,
        count(*) filter (where er_visit)::bigint as er_visit,
        count(*) filter (where life_threatening)::bigint as life_threatening,
        count(*) filter (where disabled)::bigint as disability,
        count(*) filter (where died)::bigint as death
    from {{ ref('mart_report_symptom') }}
    group by symptom

),

ranked as (

    select *, (row_number() over (order by denominator desc, symptom))::integer as symptom_rank
    from per_symptom

)

select symptom, symptom_rank, o.outcome, o.n_reports, r.denominator,
       100.0 * o.n_reports / nullif(r.denominator, 0) as pct
from ranked as r
cross join lateral (
    values
        ('hospitalized', r.hospitalized),
        ('er_visit', r.er_visit),
        ('life_threatening', r.life_threatening),
        ('disability', r.disability),
        ('death', r.death)
) as o(outcome, n_reports)
where r.symptom_rank <= 50
