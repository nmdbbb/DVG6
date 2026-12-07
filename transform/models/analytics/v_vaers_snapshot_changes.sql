-- Compare the latest two distinct, successful, full ZIP snapshots for each VAERS connector/year.
-- Requires year + dataset_sha256 in meta.ingestion_batch.params; older batches are excluded.

with source_rows as (

    select
        'vaers_data'::text as source_table,
        r._source_name as source_name,
        nullif(trim(r."VAERS_ID"), '') as vaers_id,
        coalesce(nullif(trim(r."VAERS_ID"), ''), 'HASH:' || r._row_hash) as source_record_key,
        case when nullif(trim(r."VAERS_ID"), '') is null then 'ROW_HASH' else 'VAERS_ID' end
            as identity_method,
        r._row_hash as source_row_hash,
        r._payload as source_payload
    from {{ source('raw', 'vaers_data') }} as r

    union all

    select
        'vaers_symptoms'::text,
        r._source_name,
        nullif(trim(r."VAERS_ID"), ''),
        coalesce(nullif(trim(r."VAERS_ID"), ''), 'HASH:' || r._row_hash),
        case when nullif(trim(r."VAERS_ID"), '') is null then 'ROW_HASH' else 'VAERS_ID' end,
        r._row_hash,
        r._payload
    from {{ source('raw', 'vaers_symptoms') }} as r

    union all

    select
        'vaers_vax'::text,
        r._source_name,
        nullif(trim(r."VAERS_ID"), ''),
        case
            when nullif(trim(r."VAERS_ID"), '') is null then 'HASH:' || r._row_hash
            when nullif(trim(r."ORDER"), '') is null
                then trim(r."VAERS_ID") || ':HASH:' || r._row_hash
            else trim(r."VAERS_ID") || ':ORDER:' || trim(r."ORDER")
        end,
        case
            when nullif(trim(r."ORDER"), '') is null then 'ROW_HASH'
            else 'VAERS_ID_AND_ORDER_CANDIDATE'
        end,
        r._row_hash,
        r._payload
    from {{ source('raw', 'vaers_vax') }} as r

),

successful_snapshots as (

    select
        b.source_name,
        b.dataset_year,
        b.dataset_sha256,
        b.snapshot_id,
        b.snapshot_as_of,
        b.batch_id,
        b.snapshot_loaded_at as snapshot_seen_at,
        row_number() over (
            partition by b.source_name,
                         b.dataset_year,
                         b.dataset_sha256
            order by b.snapshot_as_of desc, b.snapshot_loaded_at desc, b.batch_id desc
        ) as same_snapshot_rank
    from {{ ref('stg_vaers__complete_snapshot_batches') }} as b

),

distinct_snapshots as (

    select *
    from successful_snapshots
    where same_snapshot_rank = 1

),

snapshot_pairs as (

    select
        *,
        lag(batch_id) over snapshot_order as previous_batch_id,
        lag(dataset_sha256) over snapshot_order as previous_dataset_sha256,
        lag(snapshot_id) over snapshot_order as previous_snapshot_id,
        lag(snapshot_as_of) over snapshot_order as previous_snapshot_as_of,
        lag(snapshot_seen_at) over snapshot_order as previous_snapshot_seen_at
    from distinct_snapshots
    window snapshot_order as (
        partition by source_name, dataset_year
        order by snapshot_as_of, snapshot_seen_at, batch_id
    )

),

snapshot_rows as (

    select
        s.source_name,
        s.dataset_year,
        s.dataset_sha256,
        s.batch_id,
        r.source_table,
        r.vaers_id,
        r.source_record_key,
        r.identity_method,
        r.source_row_hash,
        r.source_payload
    from distinct_snapshots as s
    inner join {{ source('meta', 'ingestion_batch_row') }} as br
        on br.batch_id = s.batch_id
    inner join source_rows as r
        on r.source_name = s.source_name
       and r.source_row_hash = br.row_hash

),

candidate_keys as (

    select
        p.source_name,
        p.dataset_year,
        p.previous_dataset_sha256,
        p.dataset_sha256 as current_dataset_sha256,
        p.previous_snapshot_id,
        p.snapshot_id as current_snapshot_id,
        p.previous_snapshot_as_of,
        p.snapshot_as_of as current_snapshot_as_of,
        p.previous_batch_id,
        p.batch_id as current_batch_id,
        p.previous_snapshot_seen_at,
        p.snapshot_seen_at as current_snapshot_seen_at,
        r.source_table,
        r.source_record_key
    from snapshot_pairs as p
    inner join snapshot_rows as r
        on r.batch_id = p.previous_batch_id
       and r.source_name = p.source_name
       and r.dataset_year = p.dataset_year
    where p.previous_batch_id is not null

    union

    select
        p.source_name,
        p.dataset_year,
        p.previous_dataset_sha256,
        p.dataset_sha256 as current_dataset_sha256,
        p.previous_snapshot_id,
        p.snapshot_id as current_snapshot_id,
        p.previous_snapshot_as_of,
        p.snapshot_as_of as current_snapshot_as_of,
        p.previous_batch_id,
        p.batch_id as current_batch_id,
        p.previous_snapshot_seen_at,
        p.snapshot_seen_at as current_snapshot_seen_at,
        r.source_table,
        r.source_record_key
    from snapshot_pairs as p
    inner join snapshot_rows as r
        on r.batch_id = p.batch_id
       and r.source_name = p.source_name
       and r.dataset_year = p.dataset_year
    where p.previous_batch_id is not null

),

paired_rows as (

    select
        c.source_name,
        c.dataset_year,
        c.previous_dataset_sha256,
        c.current_dataset_sha256,
        c.previous_snapshot_id,
        c.current_snapshot_id,
        c.previous_snapshot_as_of,
        c.current_snapshot_as_of,
        c.previous_batch_id,
        c.current_batch_id,
        c.previous_snapshot_seen_at,
        c.current_snapshot_seen_at,
        c.source_table,
        coalesce(previous.vaers_id, current.vaers_id) as vaers_id,
        c.source_record_key,
        coalesce(previous.identity_method, current.identity_method) as identity_method,
        previous.source_row_hash as previous_source_row_hash,
        current.source_row_hash as current_source_row_hash,
        previous.source_payload as previous_source_payload,
        current.source_payload as current_source_payload
    from candidate_keys as c
    left join snapshot_rows as previous
        on previous.batch_id = c.previous_batch_id
       and previous.source_name = c.source_name
       and previous.dataset_year = c.dataset_year
       and previous.source_table = c.source_table
       and previous.source_record_key = c.source_record_key
    left join snapshot_rows as current
        on current.batch_id = c.current_batch_id
       and current.source_name = c.source_name
       and current.dataset_year = c.dataset_year
       and current.source_table = c.source_table
       and current.source_record_key = c.source_record_key

),

changes as (

    select
        *,
        case
            when previous_source_row_hash is null then 'NEW'
            when current_source_row_hash is null then 'REMOVED'
            else 'UPDATED'
        end as change_type
    from paired_rows
    where previous_source_row_hash is distinct from current_source_row_hash

)

select
    source_name,
    source_table,
    dataset_year,
    previous_dataset_sha256,
    current_dataset_sha256,
    previous_snapshot_id,
    current_snapshot_id,
    previous_snapshot_as_of,
    current_snapshot_as_of,
    previous_batch_id,
    current_batch_id,
    previous_snapshot_seen_at,
    current_snapshot_seen_at,
    vaers_id,
    source_record_key,
    identity_method,
    change_type,
    case change_type
        when 'NEW' then 'PRESENT_ONLY_IN_CURRENT_SOURCE_SNAPSHOT'
        when 'REMOVED' then 'ABSENT_FROM_CURRENT_SOURCE_SNAPSHOT'
        else 'SOURCE_PAYLOAD_CHANGED'
    end as change_reason,
    previous_source_row_hash,
    current_source_row_hash,
    case
        when previous_source_payload is null or current_source_payload is null
            then array[]::text[]
        else array(
            select coalesce(previous_field.key, current_field.key)
            from jsonb_each(coalesce(previous_source_payload, '{}'::jsonb))
                as previous_field(key, value)
            full outer join jsonb_each(coalesce(current_source_payload, '{}'::jsonb))
                as current_field(key, value) using (key)
            where previous_field.value is distinct from current_field.value
            order by coalesce(previous_field.key, current_field.key)
        )
    end as changed_fields
from changes
