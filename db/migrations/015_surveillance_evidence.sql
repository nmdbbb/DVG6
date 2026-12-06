alter table ops.surveillance_review add column evidence jsonb;
comment on column ops.surveillance_review.evidence is
    'Counts by report week and outcome frozen when the review was created.';

create table ops.surveillance_signal_status (
    owner text not null references auth.user_account(username) on update cascade,
    signal_id text not null check (signal_id ~ '^[0-9a-f]{64}$'),
    status text not null check (status in ('new', 'reviewing', 'follow_up', 'closed')),
    updated_at timestamptz not null default now(),
    primary key (owner, signal_id)
);

insert into ops.surveillance_signal_status(owner, signal_id, status, updated_at)
select distinct on (owner, signal->>'id')
    owner, signal->>'id', case when status = 'new' then 'reviewing' else status end, updated_at
from ops.surveillance_review
where signal->>'id' is not null
order by owner, signal->>'id', updated_at desc, id desc;
