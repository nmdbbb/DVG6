create table ops.warehouse_publication (
    id uuid primary key,
    warehouse_version text not null,
    as_of timestamptz,
    quality_run text not null,
    captured_at timestamptz not null default now(),
    source_batches uuid[] not null,
    reports bigint not null check (reports >= 0)
);

create table ops.warehouse_publication_report (
    publication_id uuid not null references ops.warehouse_publication(id),
    report_key bigint not null,
    recvdate date not null,
    batch_id uuid not null,
    raw_report_hash text,
    report_fingerprint text not null,
    symptom_fingerprint text,
    vaccine_fingerprint text,
    primary key (publication_id, report_key)
);
create index publication_report_by_date on ops.warehouse_publication_report (publication_id, recvdate);

create table ops.uc8_retrain_request (
    id uuid primary key,
    requested_by text not null,
    requested_at timestamptz not null default now(),
    model_version text not null,
    publication_id uuid references ops.warehouse_publication(id),
    scope jsonb not null,
    reason text not null,
    status text not null default 'requested' check (status in ('requested','accepted','rejected')),
    reviewed_by text,
    reviewed_at timestamptz,
    review_note text
);
create index uc8_request_owner on ops.uc8_retrain_request (requested_by, requested_at desc);

grant select on ops.warehouse_publication, ops.warehouse_publication_report to api_reader;
grant select, insert on ops.uc8_retrain_request to api_reader;
grant update (status, reviewed_by, reviewed_at, review_note) on ops.uc8_retrain_request to api_reader;
grant select, insert on ops.warehouse_publication, ops.warehouse_publication_report to etl_writer;
