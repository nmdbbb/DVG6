-- Select the newest complete registered snapshot per VAERS data year.

with complete_snapshots as (

    select
        snapshot_id,
        dataset_year,
        snapshot_as_of,
        max(snapshot_loaded_at) as snapshot_loaded_at
    from {{ ref('stg_vaers__complete_snapshot_batches') }}
    group by snapshot_id, dataset_year, snapshot_as_of

),

active_snapshots as (

    select *,
        row_number() over (
            partition by dataset_year
            order by snapshot_as_of desc, snapshot_loaded_at desc, snapshot_id desc
        ) as snapshot_rank
    from complete_snapshots

)

select b.*
from {{ ref('stg_vaers__complete_snapshot_batches') }} as b
inner join active_snapshots as a
    on a.snapshot_id = b.snapshot_id
   and a.dataset_year = b.dataset_year
   and a.snapshot_rank = 1
