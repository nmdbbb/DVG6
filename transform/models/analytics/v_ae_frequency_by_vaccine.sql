-- v_ae_frequency_by_vaccine. Grain: một dòng cho mỗi cặp (symptom_key, vax_manu) của top 20 triệu chứng và 3 hãng vắc xin chuẩn.
-- Câu hỏi Q1: so sánh tần suất triệu chứng được báo cáo nhiều nhất giữa Pfizer-BioNTech, Moderna và Janssen.

with report_manufacturer as materialized (

    select
        rv.report_key,
        dv.vax_manu
    from {{ ref('fct_report_vaccine') }} as rv
    join {{ ref('dim_vaccine') }} as dv
        on dv.vaccine_key = rv.vaccine_key
    where dv.vax_manu in ('PFIZER-BIONTECH', 'MODERNA', 'JANSSEN')
    group by rv.report_key, dv.vax_manu

),

manufacturer_totals as materialized (

    select
        vax_manu,
        count(*)::bigint as manufacturer_total_reports
    from report_manufacturer
    group by vax_manu

),

top_symptoms as materialized (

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

all_symptom_by_manu as materialized (

    select
        fs.symptom_key,
        rm.vax_manu,
        count(*)::bigint as report_count
    from {{ ref('fct_report_symptom') }} as fs
    join report_manufacturer as rm
        on rm.report_key = fs.report_key
    where fs.symptom_key <> -1
    group by fs.symptom_key, rm.vax_manu

)

select
    ts.symptom_key,
    ts.symptom_name,
    ts.symptom_rank,
    ts.symptom_total_reports,
    mt.vax_manu,
    coalesce(sbm.report_count, 0)::bigint as report_count,
    mt.manufacturer_total_reports,
    coalesce(
        round(
            100.0 * coalesce(sbm.report_count, 0) / nullif(mt.manufacturer_total_reports, 0),
            3
        ),
        0
    ) as pct_of_manufacturer_reports
from top_symptoms as ts
cross join manufacturer_totals as mt
left join all_symptom_by_manu as sbm
    on sbm.symptom_key = ts.symptom_key
   and sbm.vax_manu = mt.vax_manu
order by ts.symptom_rank asc, mt.vax_manu asc