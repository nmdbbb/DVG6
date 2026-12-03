-- One row per distinct source-row version, with successful batch observations.
-- Does not expose raw payload values; changed_fields contains column names only.

with source_rows as (

    select
        'vaers_data'::text as source_table,
        r._source_name as source_name,
        nullif(trim(r."VAERS_ID"), '') as vaers_id,
        coalesce(nullif(trim(r."VAERS_ID"), ''), 'HASH:' || r._row_hash) as source_record_key,
        case when nullif(trim(r."VAERS_ID"), '') is null then 'ROW_HASH' else 'VAERS_ID' end
            as identity_method,
        r._batch_id as raw_first_batch_id,
        r._ingested_at as raw_ingested_at,
        r._row_hash as source_row_hash,
        r._payload as source_payload
    from {{ source('raw', 'vaers_data') }} as r

    union all

    select
        'vaers_symptoms'::text as source_table,
        r._source_name as source_name,
        nullif(trim(r."VAERS_ID"), '') as vaers_id,
        coalesce(nullif(trim(r."VAERS_ID"), ''), 'HASH:' || r._row_hash) as source_record_key,
        case when nullif(trim(r."VAERS_ID"), '') is null then 'ROW_HASH' else 'VAERS_ID' end
            as identity_method,
        r._batch_id as raw_first_batch_id,
        r._ingested_at as raw_ingested_at,
        r._row_hash as source_row_hash,
        r._payload as source_payload
    from {{ source('raw', 'vaers_symptoms') }} as r

    union all

    select
        'vaers_vax'::text as source_table,
        r._source_name as source_name,
        nullif(trim(r."VAERS_ID"), '') as vaers_id,
        case
            when nullif(trim(r."VAERS_ID"), '') is null then 'HASH:' || r._row_hash
            when nullif(trim(r."ORDER"), '') is null
                then trim(r."VAERS_ID") || ':HASH:' || r._row_hash
            else trim(r."VAERS_ID") || ':ORDER:' || trim(r."ORDER")
        end as source_record_key,
        case
            when nullif(trim(r."ORDER"), '') is null then 'ROW_HASH'
            else 'VAERS_ID_AND_ORDER_CANDIDATE'
        end as identity_method,
        r._batch_id as raw_first_batch_id,
        r._ingested_at as raw_ingested_at,
        r._row_hash as source_row_hash,
        r._payload as source_payload
    from {{ source('raw', 'vaers_vax') }} as r

),

successful_observations as (

    select
        r.source_table,
        r.source_name,
        r.vaers_id,
        r.source_record_key,
        r.identity_method,
        r.raw_first_batch_id,
        r.raw_ingested_at,
        r.source_row_hash,
        r.source_payload,
        b.batch_id as observed_batch_id,
        coalesce(b.finished_at, b.started_at) as observed_at,
        b.source_mode,
        nullif(b.params ->> 'year', '')::integer as dataset_year,
        b.params ->> 'dataset_sha256' as dataset_sha256,
        b.params ->> 'snapshot_id' as snapshot_id,
        nullif(b.params ->> 'snapshot_as_of', '')::date as snapshot_as_of
    from source_rows as r
    inner join {{ source('meta', 'ingestion_batch_row') }} as br
        on br.row_hash = r.source_row_hash
    inner join {{ source('meta', 'ingestion_batch') }} as b
        on b.batch_id = br.batch_id
       and b.source_name = r.source_name
       and b.status = 'success'
    inner join {{ ref('stg_vaers__complete_snapshot_batches') }} as complete
        on complete.batch_id = b.batch_id
       and complete.source_name = b.source_name

),

row_versions as (

    select
        source_table,
        source_name,
        vaers_id,
        source_record_key,
        identity_method,
        raw_first_batch_id,
        raw_ingested_at,
        source_row_hash,
        source_payload,
        dataset_year,
        min(observed_at) as first_seen_at,
        (array_agg(observed_batch_id order by observed_at, observed_batch_id))[1]
            as first_seen_batch_id,
        max(observed_at) as last_seen_at,
        (array_agg(observed_batch_id order by observed_at desc, observed_batch_id desc))[1]
            as last_seen_batch_id,
        (array_agg(source_mode order by observed_at desc, observed_batch_id desc))[1]
            as last_seen_source_mode,
        (array_agg(dataset_sha256 order by observed_at desc, observed_batch_id desc))[1]
            as last_seen_dataset_sha256,
        min(snapshot_as_of) as first_snapshot_as_of,
        max(snapshot_as_of) as last_snapshot_as_of,
        (array_agg(snapshot_id order by observed_at, observed_batch_id))[1]
            as first_snapshot_id,
        (array_agg(snapshot_id order by observed_at desc, observed_batch_id desc))[1]
            as last_snapshot_id,
        count(distinct observed_batch_id)::integer as successful_batch_count
    from successful_observations
    group by
        source_table,
        source_name,
        vaers_id,
        source_record_key,
        identity_method,
        dataset_year,
        raw_first_batch_id,
        raw_ingested_at,
        source_row_hash,
        source_payload

),

ordered_versions as (

    select
        *,
        row_number() over (
            partition by source_table, source_name, dataset_year, source_record_key
            order by first_snapshot_as_of, first_seen_at, source_row_hash
        )::integer as version_number,
        lag(source_row_hash) over (
            partition by source_table, source_name, dataset_year, source_record_key
            order by first_snapshot_as_of, first_seen_at, source_row_hash
        ) as previous_source_row_hash,
        lag(source_payload) over (
            partition by source_table, source_name, dataset_year, source_record_key
            order by first_snapshot_as_of, first_seen_at, source_row_hash
        ) as previous_source_payload
    from row_versions

)

select
    source_table,
    source_name,
    dataset_year,
    vaers_id,
    source_record_key,
    identity_method,
    version_number,
    case when version_number = 1 then 'NEW' else 'UPDATED' end as change_type,
    case
        when version_number = 1 then 'FIRST_SUCCESSFUL_OBSERVATION'
        else 'SOURCE_ROW_HASH_CHANGED'
    end as change_reason,
    source_row_hash,
    previous_source_row_hash,
    case
        when previous_source_payload is null then array[]::text[]
        else array(
            select coalesce(previous_field.key, current_field.key)
            from jsonb_each(coalesce(previous_source_payload, '{}'::jsonb))
                as previous_field(key, value)
            full outer join jsonb_each(coalesce(source_payload, '{}'::jsonb))
                as current_field(key, value) using (key)
            where previous_field.value is distinct from current_field.value
            order by coalesce(previous_field.key, current_field.key)
        )
    end as changed_fields,
    raw_first_batch_id,
    raw_ingested_at,
    first_seen_batch_id,
    first_seen_at,
    last_seen_batch_id,
    last_seen_at,
    last_seen_source_mode,
    last_seen_dataset_sha256,
    first_snapshot_as_of,
    last_snapshot_as_of,
    first_snapshot_id,
    last_snapshot_id,
    successful_batch_count
from ordered_versions
