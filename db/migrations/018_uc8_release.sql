create table ops.uc8_release (
    release_id bigint generated always as identity primary key,
    from_version text not null check (from_version ~ '^[0-9a-f]{16}$'),
    to_version text not null check (to_version ~ '^[0-9a-f]{16}$' and to_version <> from_version),
    action text not null check (action in ('promote', 'rollback')),
    acted_by text not null,
    acted_at timestamptz not null default now(),
    note text not null
);
grant select, insert on ops.uc8_release to api_reader;
grant usage on sequence ops.uc8_release_release_id_seq to api_reader;

create table ops.uc8_candidate (
    model_version text primary key check (model_version ~ '^[0-9a-f]{16}$'),
    request_id uuid not null references ops.uc8_retrain_request(id),
    artifact_sha256 text not null check (artifact_sha256 ~ '^[0-9a-f]{64}$'),
    registered_at timestamptz not null default now()
);
grant select on ops.uc8_candidate to api_reader;
grant select, insert on ops.uc8_candidate to etl_writer;
grant select on ops.uc8_retrain_request, ops.uc8_release to etl_writer;
