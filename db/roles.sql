-- Role và quyền theo từng schema. scripts/migrate.py chạy lại file này sau mỗi lần migrate
-- (idempotent), nên bảng mới tạo bởi migration luôn được cấp quyền đúng.
-- __XXX_PASSWORD__ được migrate.py thay bằng literal đã escape từ biến môi trường.

do $$
begin
    if not exists (select from pg_roles where rolname = 'etl_writer') then
        create role etl_writer login;
    end if;
    if not exists (select from pg_roles where rolname = 'api_reader') then
        create role api_reader login;
    end if;
    if not exists (select from pg_roles where rolname = 'analyst') then
        create role analyst login;
    end if;
end
$$;

alter role etl_writer with login password __ETL_WRITER_PASSWORD__;
alter role api_reader with login password __API_READER_PASSWORD__;
alter role analyst    with login password __ANALYST_PASSWORD__;

comment on role etl_writer is 'Ingestion, transform (dbt), quality. Ghi raw/staging/core/analytics/meta.';
comment on role api_reader is 'FastAPI. Chỉ SELECT trên analytics và meta, không chạm raw.';
comment on role analyst    is 'Notebook phân tích. Chỉ SELECT trên core và analytics.';

-- ---------------------------------------------------------------- etl_writer
grant usage, create on schema raw, staging, core, analytics, meta to etl_writer;
-- raw chỉ ghi thêm: không cấp UPDATE/DELETE, nên nguyên tắc "raw bất biến" được database ép buộc.
grant select, insert on all tables in schema raw to etl_writer;
grant select, insert, update on all tables in schema meta to etl_writer;
grant usage, select on all sequences in schema raw, meta to etl_writer;

-- ---------------------------------------------------------------- api_reader
grant usage on schema analytics, meta to api_reader;
grant select on all tables in schema analytics, meta to api_reader;
-- Data Publishing page creates/revokes release registry entries; source/model data remains read-only.
grant select, insert, update on meta.dataset_release to api_reader;
grant usage, select on sequence meta.dataset_release_release_id_seq to api_reader;
-- Bảng/view do dbt (chạy bằng etl_writer) tạo sau này cũng tự động đọc được.
alter default privileges for role etl_writer in schema analytics grant select on tables to api_reader;

-- ---------------------------------------------------------------- analyst
grant usage on schema core, analytics to analyst;
grant select on all tables in schema core, analytics to analyst;
alter default privileges for role etl_writer in schema core, analytics grant select on tables to analyst;

-- ---------------------------------------------------------------- api_reader: đăng nhập
-- Chỉ đọc tài khoản và ghi đúng một cột last_login_at (không tạo/xóa/đổi mật khẩu qua API).
grant usage on schema auth to api_reader;
grant select on auth.user_account to api_reader;
grant update (last_login_at) on auth.user_account to api_reader;

-- ---------------------------------------------------------------- etl_writer: kết quả phân tích
-- Bảng do migration 009 tạo (chủ sở hữu là admin), được nạp bằng api.load_analysis_results.
grant select, insert, delete on analytics.analysis_association, analytics.analysis_rules,
    analytics.model_registry, analytics.model_metrics, analytics.model_shift to etl_writer;
grant update (status) on analytics.model_registry to etl_writer;

-- ---------------------------------------------------------------- api_reader: quyết định mô hình
-- Chỉ INSERT (ghi quyết định) và SELECT (đọc lịch sử); không UPDATE/DELETE: quyết định không sửa được qua API.
grant usage on schema ops to api_reader;
grant select, insert on ops.model_decision to api_reader;
grant usage, select on sequence ops.model_decision_decision_id_seq to api_reader;

-- Hồ sơ rà soát lưu riêng trong ops; API giới hạn mỗi truy vấn theo tài khoản.
grant select, insert on ops.surveillance_review to api_reader;
grant update (title, note, status, revision, updated_at) on ops.surveillance_review to api_reader;

grant select, insert on ops.surveillance_signal_status to api_reader;
grant update (status, updated_at) on ops.surveillance_signal_status to api_reader;

-- ---------------------------------------------------------------- ops: theo dõi publish & UC8 (migration 016-018)
grant usage on schema ops to etl_writer;
grant select on ops.warehouse_publication, ops.warehouse_publication_report to api_reader;
grant select, insert on ops.warehouse_publication, ops.warehouse_publication_report to etl_writer;
grant select, insert on ops.uc8_retrain_request to api_reader;
grant update (status, reviewed_by, reviewed_at, review_note) on ops.uc8_retrain_request to api_reader;
grant select on ops.uc8_retrain_request, ops.uc8_release to etl_writer;
grant select, insert on ops.uc8_release to api_reader;
grant usage, select on sequence ops.uc8_release_release_id_seq to api_reader;
grant select on ops.uc8_candidate to api_reader;
grant select, insert on ops.uc8_candidate to etl_writer;
