-- v_ae_by_age_sex. Grain: một dòng cho mỗi bộ (age_group_key, sex_key, symptom_key) trên top 20 triệu chứng.
-- Câu hỏi Q2: tần suất và tỷ lệ báo cáo triệu chứng thay đổi thế nào theo nhóm tuổi và giới tính.

with top_symptoms as materialized (

    select
        fs.symptom_key,
        ds.symptom_name,
        count(*)::bigint as symptom_total_reports,
        row_number() over (
            order by count(*) desc, fs.symptom_key asc
        )::bigint as symptom_rank
    from {{ ref('fct_report_symptom') }} as fs
    join {{ ref('dim_symptom') }} as ds
        on ds.symptom_key = fs.symptom_key
    where fs.symptom_key <> -1
    group by fs.symptom_key, ds.symptom_name
    order by symptom_total_reports desc, fs.symptom_key asc
    limit 20

),

demographic_groups as materialized (

    select
        r.age_group_key,
        r.sex_key,
        count(*)::bigint as group_total_reports
    from {{ ref('fct_report') }} as r
    group by r.age_group_key, r.sex_key

),

cell_counts as materialized (

    select
        r.age_group_key,
        r.sex_key,
        fs.symptom_key,
        count(*)::bigint as report_count
    from {{ ref('fct_report') }} as r
    join {{ ref('fct_report_symptom') }} as fs
        on fs.report_key = r.report_key
    join top_symptoms as ts
        on ts.symptom_key = fs.symptom_key
    group by r.age_group_key, r.sex_key, fs.symptom_key

),

final_rows as materialized (

    select
        dg.age_group_key,
        ag.age_group_label,
        ag.sort_order as age_sort_order,
        dg.sex_key,
        sx.sex_code,
        sx.sex_label,
        (dg.age_group_key <> -1 and dg.sex_key <> -1) as is_known_demographics,
        ts.symptom_key,
        ts.symptom_name,
        ts.symptom_rank,
        coalesce(cc.report_count, 0)::bigint as report_count,
        dg.group_total_reports,
        coalesce(
            round(
                100.0 * coalesce(cc.report_count, 0) / nullif(dg.group_total_reports, 0),
                3
            ),
            0
        ) as pct_of_group_reports
    from demographic_groups as dg
    join {{ ref('dim_age_group') }} as ag
        on ag.age_group_key = dg.age_group_key
    join {{ ref('dim_sex') }} as sx
        on sx.sex_key = dg.sex_key
    cross join top_symptoms as ts
    left join cell_counts as cc
        on cc.age_group_key = dg.age_group_key
       and cc.sex_key = dg.sex_key
       and cc.symptom_key = ts.symptom_key
    order by ag.sort_order asc, sx.sex_code asc, ts.symptom_rank asc

)

select *
from final_rows