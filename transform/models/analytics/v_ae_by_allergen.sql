-- v_ae_by_allergen. Grain: một dòng cho mỗi cặp (allergen_key, symptom_key) có ít nhất 50 báo cáo đồng xuất hiện.
-- Câu hỏi Q3 & A7: liên kết giữa tiền sử dị ứng đã chuẩn hóa (exact/fuzzy) và triệu chứng (bipartite graph).

with symptom_ranks as materialized (

    select
        fs.symptom_key,
        ds.symptom_name,
        row_number() over (
            order by count(*) desc, fs.symptom_key asc
        )::bigint as symptom_rank
    from {{ ref('fct_report_symptom') }} as fs
    join {{ ref('dim_symptom') }} as ds
        on ds.symptom_key = fs.symptom_key
    where fs.symptom_key <> -1
    group by fs.symptom_key, ds.symptom_name

),

valid_report_allergens as not materialized (

    select
        fa.report_key,
        fa.allergen_key,
        fa.match_type
    from {{ ref('fct_report_allergen') }} as fa
    join {{ ref('dim_allergen') }} as da
        on da.allergen_key = fa.allergen_key
    where fa.match_type in ('exact', 'fuzzy')
      and fa.allergen_key <> -1
      and da.canonical_name <> 'UNMAPPED'

),

allergen_totals as materialized (

    select
        allergen_key,
        count(*)::bigint as allergen_total_reports
    from valid_report_allergens
    group by allergen_key

),

pair_stats as materialized (

    select
        vra.allergen_key,
        fs.symptom_key,
        count(*)::bigint as report_count,
        count(*) filter (where vra.match_type = 'exact')::bigint as exact_report_count,
        count(*) filter (where vra.match_type = 'fuzzy')::bigint as fuzzy_report_count
    from valid_report_allergens as vra
    join {{ ref('fct_report_symptom') }} as fs
        on fs.report_key = vra.report_key
    where fs.symptom_key <> -1
    group by vra.allergen_key, fs.symptom_key
    having count(*) >= 50

),

final_rows as materialized (

    select
        ps.allergen_key,
        da.canonical_name as allergen_name,
        da.allergen_label,
        sr.symptom_key,
        sr.symptom_name,
        sr.symptom_rank,
        ps.report_count,
        ps.exact_report_count,
        ps.fuzzy_report_count,
        at.allergen_total_reports,
        coalesce(
            round(
                100.0 * ps.report_count / nullif(at.allergen_total_reports, 0),
                3
            ),
            0
        ) as pct_of_allergen_reports
    from pair_stats as ps
    join {{ ref('dim_allergen') }} as da
        on da.allergen_key = ps.allergen_key
    join allergen_totals as at
        on at.allergen_key = ps.allergen_key
    join symptom_ranks as sr
        on sr.symptom_key = ps.symptom_key
    order by ps.report_count desc, da.canonical_name asc, sr.symptom_rank asc

)

select *
from final_rows