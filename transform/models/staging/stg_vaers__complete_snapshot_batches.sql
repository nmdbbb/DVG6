-- A VAERS snapshot is usable only after all three connector batches succeeded.
-- One row per (snapshot, connector), pointing at the most recent successful batch.

with successful_batches as (

    select
        b.batch_id,
        b.source_name,
        nullif(b.params ->> 'year', '')::integer as dataset_year,
        nullif(b.params ->> 'snapshot_as_of', '')::date as snapshot_as_of,
        nullif(b.params ->> 'snapshot_id', '') as snapshot_id,
        nullif(b.params ->> 'dataset_sha256', '') as dataset_sha256,
        coalesce(b.finished_at, b.started_at) as finished_at,
        row_number() over (
            partition by b.source_name,
                         nullif(b.params ->> 'year', '')::integer,
                         b.params ->> 'snapshot_id'
            order by coalesce(b.finished_at, b.started_at) desc, b.batch_id desc
        ) as batch_rank
    from {{ source('meta', 'ingestion_batch') }} as b
    where b.status = 'success'
      and b.source_name in ('vaers_data', 'vaers_symptoms', 'vaers_vax')
      and nullif(b.params ->> 'year', '') is not null
      and nullif(b.params ->> 'snapshot_as_of', '') is not null
      and nullif(b.params ->> 'snapshot_id', '') is not null
      and nullif(b.params ->> 'dataset_sha256', '') is not null
      and nullif(b.params ->> 'limit', '') is null

),

latest_snapshot_batches as (

    select *
    from successful_batches
    where batch_rank = 1

),

complete_snapshots as (

    select
        dataset_year,
        snapshot_as_of,
        snapshot_id,
        dataset_sha256,
        count(distinct source_name) as connector_count
    from latest_snapshot_batches
    group by dataset_year, snapshot_as_of, snapshot_id, dataset_sha256
    having count(distinct source_name) = 3

)

select
    b.batch_id,
    b.source_name,
    b.dataset_year,
    b.snapshot_as_of,
    b.snapshot_id,
    b.dataset_sha256,
    b.finished_at as snapshot_loaded_at
from latest_snapshot_batches as b
inner join complete_snapshots as s
    on s.dataset_year = b.dataset_year
   and s.snapshot_as_of = b.snapshot_as_of
   and s.snapshot_id = b.snapshot_id
   and s.dataset_sha256 = b.dataset_sha256
