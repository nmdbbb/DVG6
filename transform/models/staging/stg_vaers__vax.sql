-- Chuẩn hóa dữ liệu vắc xin (VAERSVAX) từ các batch nạp thành công.

with raw_vax as (

    select
        r.*,
        b.batch_id as active_batch_id,
        b.dataset_year,
        b.snapshot_as_of,
        b.snapshot_id,
        b.dataset_sha256,
        b.snapshot_loaded_at as last_seen_at
    from {{ source('raw', 'vaers_vax') }} as r
    inner join {{ ref('stg_vaers__active_snapshot_batches') }} as b
        on b.source_name = r._source_name
       and b.source_name = 'vaers_vax'
    inner join {{ source('meta', 'ingestion_batch_row') }} as br
        on br.batch_id = b.batch_id
       and br.row_hash = r._row_hash

)

select
    nullif(trim("VAERS_ID"), '') as vaers_id,
    upper(nullif(trim("VAX_TYPE"), '')) as vax_type,
    upper(nullif(trim("VAX_MANU"), '')) as vax_manu,
    nullif(trim("VAX_LOT"), '') as vax_lot,
    upper(nullif(trim("VAX_DOSE_SERIES"), '')) as vax_dose_series,
    upper(nullif(trim("VAX_ROUTE"), '')) as vax_route,
    upper(nullif(trim("VAX_SITE"), '')) as vax_site,
    nullif(trim("VAX_NAME"), '') as vax_name,
    nullif(trim("ORDER"), '')::integer as vax_order,
    active_batch_id as batch_id,
    dataset_year,
    snapshot_as_of,
    snapshot_id,
    dataset_sha256,
    _ingested_at as ingested_at,
    last_seen_at,
    _row_hash as row_hash
from raw_vax
