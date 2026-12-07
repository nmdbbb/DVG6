-- 012: gỡ các relation dbt của nguồn giả source_demo khỏi sản phẩm.
-- Model dbt đã xóa nhưng dbt không tự drop relation cũ, nên warehouse đã chạy transform trước đây
-- vẫn còn các bảng/view này. raw.source_demo_records (migration 003) được giữ làm fixture cho CI.
drop view  if exists analytics.v_measure_by_category_month;
drop table if exists core.fct_main;
drop table if exists core.dim_entity;
drop view  if exists staging.stg_source_demo__records;
