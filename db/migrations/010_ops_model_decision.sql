-- 010: quyết định duyệt/từ chối phiên bản mô hình ứng viên (schema ops). Chỉ GHI LẠI quyết định; không có gì ở đây
-- tự đưa mô hình vào chạy. Quyền cho api_reader nằm ở db/roles.sql. Bảng chỉ cần có trên Postgres local/máy chủ demo
-- (kho Neon chỉ đọc không có schema ops; API xử lý việc đó bằng thông báo tiếng Việt).

create schema if not exists ops;
comment on schema ops is 'Dữ liệu vận hành do dashboard ghi (quyết định mô hình). Không chứa dữ liệu VAERS.';

create table ops.model_decision (
    decision_id   integer generated always as identity primary key,
    model_version text        not null unique,
    action        text        not null check (action in ('approve', 'reject')),
    note          text,
    decided_by    text        not null,
    decided_at    timestamptz not null default now()
);
-- Không khóa ngoại sang analytics.model_registry: bộ nạp xóa và chèn lại dòng registry theo model_version.

comment on table  ops.model_decision               is 'Một dòng cho mỗi quyết định về một candidate. Mỗi model_version chỉ có một quyết định. Chỉ ghi lại quyết định, không promote mô hình.';
comment on column ops.model_decision.model_version is 'Phiên bản candidate được quyết định (khớp analytics.model_registry.model_version lúc quyết định).';
comment on column ops.model_decision.action        is 'approve (duyệt) hoặc reject (từ chối).';
comment on column ops.model_decision.note          is 'Ghi chú của người quyết định (tùy chọn).';
comment on column ops.model_decision.decided_by    is 'Tên đăng nhập của người quyết định (lấy từ token, không do client gửi).';
comment on column ops.model_decision.decided_at    is 'Thời điểm ghi quyết định.';
