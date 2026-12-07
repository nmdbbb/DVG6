-- Unpivot symptom slots while preserving source row hash and batch lineage.

select
    r.vaers_id,
    u.symptom_slot,
    u.symptom_name,
    u.symptom_version,
    r.symptom_order,
    r.batch_id,
    r.dataset_year,
    r.snapshot_as_of,
    r.snapshot_id,
    r.dataset_sha256,
    r.ingested_at,
    r.last_seen_at,
    r.row_hash as raw_row_hash,
    md5(r.row_hash || ':' || u.symptom_slot::text) as symptom_row_id
from {{ ref('stg_vaers__symptom_rows') }} as r
cross join lateral (
    values
        (1, r.symptom1, r.symptom_version1),
        (2, r.symptom2, r.symptom_version2),
        (3, r.symptom3, r.symptom_version3),
        (4, r.symptom4, r.symptom_version4),
        (5, r.symptom5, r.symptom_version5)
) as u(symptom_slot, symptom_name, symptom_version)
where u.symptom_name is not null
