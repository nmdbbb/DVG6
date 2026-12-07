-- 008: tài khoản đăng nhập dashboard (schema auth). Quyền cho api_reader nằm ở db/roles.sql
-- vì role được tạo sau migration; roles.sql chạy lại sau mỗi lần migrate.

create schema if not exists auth;
comment on schema auth is 'Tài khoản và phân quyền dashboard. Không chứa dữ liệu VAERS.';

create table auth.user_account (
    user_id       integer generated always as identity primary key,
    username      text        not null unique,
    display_name  text        not null,
    password_hash text        not null,
    roles         text[]      not null,
    is_active     boolean     not null default true,
    created_at    timestamptz not null default now(),
    last_login_at timestamptz,
    constraint user_account_roles_valid
        check (cardinality(roles) > 0 and roles <@ array['doctor', 'admin']::text[])
);

comment on table  auth.user_account               is 'Tài khoản dashboard. Một tài khoản có thể giữ nhiều vai trò; người dùng chọn vai trò khi đăng nhập.';
comment on column auth.user_account.user_id       is 'Khóa thay thế, tự tăng.';
comment on column auth.user_account.username      is 'Tên đăng nhập, duy nhất.';
comment on column auth.user_account.display_name  is 'Tên hiển thị trên giao diện.';
comment on column auth.user_account.password_hash is 'Mật khẩu băm bằng bcrypt. Không bao giờ lưu mật khẩu gốc.';
comment on column auth.user_account.roles         is 'Các vai trò được phép dùng: doctor (bác sĩ), admin (quản trị).';
comment on column auth.user_account.is_active     is 'false thì không đăng nhập được (trả 401 như sai mật khẩu).';
comment on column auth.user_account.created_at    is 'Thời điểm tạo tài khoản.';
comment on column auth.user_account.last_login_at is 'Lần đăng nhập thành công gần nhất. API cập nhật theo kiểu best-effort.';
