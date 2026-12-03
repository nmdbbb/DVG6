-- dim_date. Grain: một dòng cho mỗi ngày dương lịch từ 2020-01-01 max date, cộng dòng UNKNOWN (-1) (decision_log #30).

with bounds as (

    select
        date '2020-01-01' as start_date,
        coalesce(
            greatest(
                max(recvdate),
                max(vax_date),
                max(onset_date)
            )::date,
            current_date
        ) as end_date
    from {{ ref('stg_vaers__data') }}

),

spine as (

    select d::date as date_day
    from bounds
    cross join lateral generate_series(
        start_date,
        end_date,
        interval '1 day'
    ) as d

)

select
    to_char(date_day, 'YYYYMMDD')::bigint as date_key,
    date_day,
    to_char(date_day, 'YYYY-MM-DD')       as date_label,
    extract(year from date_day)::integer  as year,
    extract(month from date_day)::integer as month,
    extract(day from date_day)::integer   as day_of_month
from spine

union all

select
    -1::bigint       as date_key,
    date '1900-01-01' as date_day,
    'UNKNOWN'        as date_label,
    null::integer    as year,
    null::integer    as month,
    null::integer    as day_of_month