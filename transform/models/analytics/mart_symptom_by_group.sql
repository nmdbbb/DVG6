{{ config(
    materialized='table',
    indexes=[{'columns': ['dim_x', 'dim_y', 'symptom_rank']}],
    post_hook='analyze {{ this }}',
) }}
-- mart_symptom_by_group. Grain: (dim_x, dim_y, group_x, group_y, symptom) cho top 20 triệu chứng, không lọc —
-- đường nhanh của A12, đủ mọi cặp chiều (x khác y). Cùng công thức run_a12: mẫu số = số báo cáo khác nhau của nhóm;
-- một báo cáo có nhiều vắc xin thuộc nhiều nhóm product/manufacturer/dose_series. UNKNOWN được giữ.

{% set dims = {
    'product': 'v.product',
    'manufacturer': 'v.manufacturer',
    'dose_series': 'v.dose_series',
    'age_group': 'r.age_group',
    'sex': 'r.sex',
    'report_year': 'r.report_year::text',
} %}
{% set pairs = [] %}
{% for x in dims %}{% for y in dims %}{% if x != y %}{% do pairs.append((x, y)) %}{% endif %}{% endfor %}{% endfor %}

with top_symptoms as (

    select
        symptom_key,
        symptom,
        (row_number() over (order by count(*) desc, symptom))::integer as symptom_rank
    from {{ ref('mart_report_symptom') }}
    group by symptom_key, symptom
    order by count(*) desc, symptom
    limit 20

),

ts as (

    select s.report_key, t.symptom_key, t.symptom, t.symptom_rank
    from {{ ref('mart_report_symptom') }} as s
    join top_symptoms as t on t.symptom_key = s.symptom_key

),

{% for x, y in pairs %}
rg_{{ x }}_{{ y }} as (
    select distinct r.report_key, {{ dims[x] }} as gx, {{ dims[y] }} as gy
    from {{ ref('mart_report') }} as r
    left join {{ ref('mart_report_vaccine') }} as v on v.report_key = r.report_key
),
gc_{{ x }}_{{ y }} as (
    select gx, gy, count(*)::bigint as n from rg_{{ x }}_{{ y }} group by gx, gy
),
sc_{{ x }}_{{ y }} as (
    select g.gx, g.gy, ts.symptom_rank, count(*)::bigint as n
    from rg_{{ x }}_{{ y }} as g
    join ts on ts.report_key = g.report_key
    group by g.gx, g.gy, ts.symptom_rank
){{ "," if not loop.last }}
{% endfor %}

{% for x, y in pairs %}
select
    '{{ x }}' as dim_x,
    '{{ y }}' as dim_y,
    gc.gx as group_x,
    gc.gy as group_y,
    t.symptom,
    t.symptom_rank,
    gc.n as group_reports,
    coalesce(sc.n, 0)::bigint as symptom_reports,
    100.0 * coalesce(sc.n, 0) / nullif(gc.n, 0) as pct
from gc_{{ x }}_{{ y }} as gc
cross join top_symptoms as t
left join sc_{{ x }}_{{ y }} as sc on sc.gx = gc.gx and sc.gy = gc.gy and sc.symptom_rank = t.symptom_rank
{{ "union all" if not loop.last }}
{% endfor %}
