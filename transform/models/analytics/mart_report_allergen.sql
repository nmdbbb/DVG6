{{ config(materialized='view') }}

-- Canonical mapped allergen, one row per deduplicated report and term.
select a.report_key, d.canonical_name as allergen, a.match_type
from {{ ref('fct_report_allergen') }} as a
join {{ ref('dim_allergen') }} as d using (allergen_key)
where a.allergen_key <> -1
    and a.match_type in ('exact', 'fuzzy')
    and d.canonical_name <> 'UNMAPPED'
