-- 011: registry of datasets made available to the doctor-facing application.
create table meta.dataset_release (
    release_id       bigint generated always as identity primary key,
    version          text not null unique,
    status           text not null check (status in ('published', 'revoked', 'legacy')),
    quality_pct      numeric(5, 2),
    quality_run_id   uuid not null,
    record_count     bigint not null,
    created_at       timestamptz not null default now(),
    revoked_at       timestamptz,
    revoked_reason   text,
    constraint dataset_release_quality_pct_range
        check (quality_pct is null or quality_pct between 0 and 100)
);

create unique index dataset_release_one_published
    on meta.dataset_release ((status)) where status = 'published';

comment on table meta.dataset_release is
    'Release registry: quality run and record count associated with each doctor-facing dataset version.';
