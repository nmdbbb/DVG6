create table ops.surveillance_review (
    id uuid primary key,
    owner text not null references auth.user_account(username) on update cascade,
    scope jsonb not null,
    title text not null,
    note text not null default '',
    status text not null default 'new' check (status in ('new', 'reviewing', 'follow_up', 'closed')),
    report_keys bigint[] not null default '{}',
    reports bigint not null check (reports >= 0),
    warehouse_version text not null,
    warehouse_as_of timestamptz,
    revision integer not null default 1,
    updated_at timestamptz not null default now()
);

create index surveillance_review_owner_updated
    on ops.surveillance_review(owner, updated_at desc, id desc);
