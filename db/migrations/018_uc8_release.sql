create table ops.uc8_release (
    release_id bigint generated always as identity primary key,
    from_version text not null check (from_version ~ '^[0-9a-f]{16}$'),
    to_version text not null check (to_version ~ '^[0-9a-f]{16}$' and to_version <> from_version),
    action text not null check (action in ('promote', 'rollback')),
    acted_by text not null,
    acted_at timestamptz not null default now(),
    note text not null
);

create table ops.uc8_candidate (
    model_version text primary key check (model_version ~ '^[0-9a-f]{16}$'),
    request_id uuid not null references ops.uc8_retrain_request(id),
    artifact_sha256 text not null check (artifact_sha256 ~ '^[0-9a-f]{64}$'),
    registered_at timestamptz not null default now()
);

-- Quyền cho api_reader và etl_writer nằm ở db/roles.sql.
