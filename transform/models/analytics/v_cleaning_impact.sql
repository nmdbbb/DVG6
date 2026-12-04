-- v_cleaning_impact. Grain: một dòng cho mỗi symptom_key thuộc nhóm top 20 triệu chứng trước hoặc sau khi khử trùng lặp.
-- Câu hỏi Q5: đo tác động của bước khử trùng lặp (fct_report_raw -> fct_report) lên tần suất, tỷ lệ phần trăm và thứ hạng triệu chứng.

with totals as (

    select
        (select count(*)::bigint from {{ ref('fct_report_raw') }}) as raw_total_reports,
        (select count(*)::bigint from {{ ref('fct_report') }})     as clean_total_reports

),

dup_weights as (

    select
        kept_vaers_id::bigint as report_key,
        count(*)::bigint      as dup_count
    from {{ ref('report_duplicate_map') }}
    group by kept_vaers_id::bigint

),

clean_symptom_counts as (

    select
        fs.symptom_key,
        count(*)::bigint as clean_report_count
    from {{ ref('fct_report_symptom') }} as fs
    where fs.symptom_key <> -1
    group by fs.symptom_key

),

dup_symptom_counts as (

    select
        fs.symptom_key,
        sum(dw.dup_count)::bigint as removed_duplicate_reports
    from {{ ref('fct_report_symptom') }} as fs
    join dup_weights as dw
        on dw.report_key = fs.report_key
    where fs.symptom_key <> -1
    group by fs.symptom_key

),

ranked as (

    select
        csc.symptom_key,
        ds.symptom_name,
        (csc.clean_report_count + coalesce(dsc.removed_duplicate_reports, 0))::bigint as raw_report_count,
        csc.clean_report_count,
        coalesce(dsc.removed_duplicate_reports, 0)::bigint as removed_duplicate_reports,
        t.raw_total_reports,
        t.clean_total_reports,
        row_number() over (
            order by (csc.clean_report_count + coalesce(dsc.removed_duplicate_reports, 0)) desc,
                     csc.symptom_key asc
        )::bigint as raw_rank,
        row_number() over (
            order by csc.clean_report_count desc,
                     csc.symptom_key asc
        )::bigint as clean_rank
    from clean_symptom_counts as csc
    join {{ ref('dim_symptom') }} as ds
        on ds.symptom_key = csc.symptom_key
    left join dup_symptom_counts as dsc
        on dsc.symptom_key = csc.symptom_key
    cross join totals as t

)

select
    symptom_key,
    symptom_name,
    raw_report_count,
    clean_report_count,
    removed_duplicate_reports,
    raw_total_reports,
    clean_total_reports,
    coalesce(
        round(100.0 * raw_report_count / nullif(raw_total_reports, 0), 3),
        0
    ) as raw_pct_of_reports,
    coalesce(
        round(100.0 * clean_report_count / nullif(clean_total_reports, 0), 3),
        0
    ) as clean_pct_of_reports,
    coalesce(
        round(
            (100.0 * clean_report_count / nullif(clean_total_reports, 0))
            - (100.0 * raw_report_count / nullif(raw_total_reports, 0)),
            3
        ),
        0
    ) as pct_point_diff,
    coalesce(
        round(
            100.0 * (
                (clean_report_count::numeric / nullif(clean_total_reports, 0))
                - (raw_report_count::numeric / nullif(raw_total_reports, 0))
            ) / nullif(raw_report_count::numeric / nullif(raw_total_reports, 0), 0),
            3
        ),
        0
    ) as relative_pct_change,
    coalesce(
        round(100.0 * removed_duplicate_reports / nullif(raw_report_count, 0), 3),
        0
    ) as duplicate_rate_within_symptom_pct,
    raw_rank,
    clean_rank,
    (raw_rank - clean_rank)::bigint as rank_shift
from ranked
where clean_rank <= 20
   or raw_rank <= 20
order by clean_rank asc