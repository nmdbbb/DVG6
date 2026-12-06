-- v_ae_cooccurrence. Grain: một dòng cho mỗi cặp triệu chứng (symptom_a_key, symptom_b_key) trong top 20 triệu chứng (symptom_a_rank < symptom_b_rank).
-- Câu hỏi Q4 & A11: đo mức độ đồng xuất hiện giữa các cặp triệu chứng bằng support, xác suất có điều kiện hai chiều và lift.

with report_total as materialized (

    select count(*)::bigint as total_reports
    from {{ ref('fct_report') }}

),

top_symptoms as materialized (

    select
        fs.symptom_key,
        ds.symptom_name,
        count(*)::bigint as symptom_reports,
        row_number() over (
            order by count(*) desc, fs.symptom_key asc
        )::bigint as symptom_rank
    from {{ ref('fct_report_symptom') }} as fs
    join {{ ref('dim_symptom') }} as ds
        on ds.symptom_key = fs.symptom_key
    where fs.symptom_key <> -1
    group by fs.symptom_key, ds.symptom_name
    order by symptom_reports desc, fs.symptom_key asc
    limit 20

),

top_report_symptoms as materialized (

    select
        fs.report_key,
        ts.symptom_key,
        ts.symptom_rank
    from {{ ref('fct_report_symptom') }} as fs
    join top_symptoms as ts
        on ts.symptom_key = fs.symptom_key

),

pair_counts as materialized (

    select
        a.symptom_key as symptom_a_key,
        b.symptom_key as symptom_b_key,
        count(*)::bigint as co_reports
    from top_report_symptoms as a
    join top_report_symptoms as b
        on b.report_key = a.report_key
       and a.symptom_rank < b.symptom_rank
    group by a.symptom_key, b.symptom_key

),

final_rows as materialized (

    select
        sa.symptom_key as symptom_a_key,
        sa.symptom_name as symptom_a,
        sa.symptom_rank as symptom_a_rank,
        sb.symptom_key as symptom_b_key,
        sb.symptom_name as symptom_b,
        sb.symptom_rank as symptom_b_rank,
        pc.co_reports,
        sa.symptom_reports as reports_with_a,
        sb.symptom_reports as reports_with_b,
        rt.total_reports,
        coalesce(
            round(pc.co_reports::numeric / nullif(rt.total_reports, 0), 6),
            0
        ) as support,
        coalesce(
            round(pc.co_reports::numeric / nullif(sa.symptom_reports, 0), 6),
            0
        ) as p_b_given_a,
        coalesce(
            round(pc.co_reports::numeric / nullif(sb.symptom_reports, 0), 6),
            0
        ) as p_a_given_b,
        coalesce(
            round(
                (pc.co_reports::numeric * rt.total_reports)
                / nullif(sa.symptom_reports::numeric * sb.symptom_reports, 0),
                4
            ),
            0
        ) as lift
    from pair_counts as pc
    join top_symptoms as sa
        on sa.symptom_key = pc.symptom_a_key
    join top_symptoms as sb
        on sb.symptom_key = pc.symptom_b_key
    cross join report_total as rt
    order by pc.co_reports desc, sa.symptom_rank asc, sb.symptom_rank asc

)

select *
from final_rows