-- One row per successful raw VAERSSYMPTOMS row, including rows with no symptom text.
-- Keeping empty source versions lets core identify a later report revision that clears symptoms.

with active_raw_rows as (

    select
        r.*,
        b.batch_id as active_batch_id,
        b.dataset_year,
        b.snapshot_as_of,
        b.snapshot_id,
        b.dataset_sha256,
        b.snapshot_loaded_at as last_seen_at
    from {{ source('raw', 'vaers_symptoms') }} as r
    inner join {{ ref('stg_vaers__active_snapshot_batches') }} as b
        on b.source_name = r._source_name
       and b.source_name = 'vaers_symptoms'
    inner join {{ source('meta', 'ingestion_batch_row') }} as br
        on br.batch_id = b.batch_id
       and br.row_hash = r._row_hash
)

select
    nullif(trim(r."VAERS_ID"), '') as vaers_id,
    nullif(trim(r."SYMPTOM1"), '') as symptom1,
    nullif(trim(r."SYMPTOMVERSION1"), '')::numeric as symptom_version1,
    nullif(trim(r."SYMPTOM2"), '') as symptom2,
    nullif(trim(r."SYMPTOMVERSION2"), '')::numeric as symptom_version2,
    nullif(trim(r."SYMPTOM3"), '') as symptom3,
    nullif(trim(r."SYMPTOMVERSION3"), '')::numeric as symptom_version3,
    nullif(trim(r."SYMPTOM4"), '') as symptom4,
    nullif(trim(r."SYMPTOMVERSION4"), '')::numeric as symptom_version4,
    nullif(trim(r."SYMPTOM5"), '') as symptom5,
    nullif(trim(r."SYMPTOMVERSION5"), '')::numeric as symptom_version5,
    nullif(trim(r."ORDER"), '')::integer as symptom_order,
    r.active_batch_id as batch_id,
    r.dataset_year,
    r.snapshot_as_of,
    r.snapshot_id,
    r.dataset_sha256,
    r._ingested_at as ingested_at,
    r.last_seen_at,
    r._row_hash as row_hash
from active_raw_rows as r
