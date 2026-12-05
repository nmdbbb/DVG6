alter table ops.surveillance_review
    add column signal jsonb;

comment on column ops.surveillance_review.signal is
    'Evidence captured from the validated VAERS signal when a review was created.';
