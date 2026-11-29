-- 009: bảng kết quả phân tích (A3, A5) và mô hình dự báo. Bảng được nạp bằng `python -m api.load_analysis_results`
-- từ CSV của notebook/nhóm mô hình, không do dbt tạo; luôn tồn tại (có thể rỗng). Layout: docs/analysis_results_contract.md.
-- Quyền ghi cho etl_writer và quyền đọc cho api_reader nằm ở db/roles.sql.

create table analytics.analysis_association (
    analysis_version       text             not null,
    as_of                  timestamptz      not null,
    pair_label             text             not null,
    var_a                  text             not null,
    var_b                  text             not null,
    chi2                   double precision not null,
    df                     integer          not null,
    p_value                double precision not null,
    p_adjusted             double precision,
    cramers_v              double precision,
    n                      bigint           not null,
    min_expected_count     double precision,
    expected_cells_below_5 integer,
    loaded_at              timestamptz      not null default now(),
    primary key (analysis_version, pair_label)
);
comment on table analytics.analysis_association is 'A3: kiểm định chi-square độc lập giữa biến phân loại và hồ sơ triệu chứng. Một dòng cho mỗi cặp biến và phiên bản phân tích. Toàn bộ tập dữ liệu, không theo bộ lọc Khám phá.';
comment on column analytics.analysis_association.analysis_version is 'Phiên bản lần chạy phân tích (do người phụ trách phân tích đặt).';
comment on column analytics.analysis_association.as_of is 'Thời điểm chạy phân tích (từ manifest.json), không phải ngày VAERS nhận báo cáo.';
comment on column analytics.analysis_association.pair_label is 'Nhãn cặp biến, ví dụ "manufacturer × symptom profile".';
comment on column analytics.analysis_association.chi2 is 'Thống kê chi-square (không hiệu chỉnh Yates).';
comment on column analytics.analysis_association.df is 'Bậc tự do.';
comment on column analytics.analysis_association.p_adjusted is 'p-value hiệu chỉnh Bonferroni.';
comment on column analytics.analysis_association.cramers_v is 'Cramér''s V, 0 đến 1; đo độ mạnh liên hệ, không phải nhân quả.';
comment on column analytics.analysis_association.n is 'Số báo cáo trong bảng chéo (đã loại UNKNOWN ở biến tương ứng nếu notebook loại).';
comment on column analytics.analysis_association.expected_cells_below_5 is 'Số ô có tần suất kỳ vọng dưới 5; càng nhiều càng kém tin cậy chi-square.';

create table analytics.analysis_rules (
    analysis_version   text             not null,
    as_of              timestamptz      not null,
    antecedent         text             not null,
    consequent         text             not null,
    support            double precision not null,
    confidence         double precision not null,
    lift               double precision not null,
    n_reports          bigint           not null,
    n_total_reports    bigint           not null,
    min_support        double precision not null,
    antecedent_support double precision,
    consequent_support double precision,
    loaded_at          timestamptz      not null default now(),
    primary key (analysis_version, antecedent, consequent)
);
comment on table analytics.analysis_rules is 'A5: luật kết hợp giữa triệu chứng (apriori). Một dòng cho mỗi luật "nếu có A thì có B" và phiên bản phân tích. Toàn bộ tập dữ liệu.';
comment on column analytics.analysis_rules.antecedent is 'Vế "nếu có A": danh sách triệu chứng, cách nhau bởi ", ".';
comment on column analytics.analysis_rules.consequent is 'Vế "thì có B": danh sách triệu chứng, cách nhau bởi ", ".';
comment on column analytics.analysis_rules.support is 'Tỷ lệ báo cáo chứa cả A và B trên tổng số báo cáo (0-1).';
comment on column analytics.analysis_rules.confidence is 'Trong các báo cáo có A, tỷ lệ có B (0-1).';
comment on column analytics.analysis_rules.lift is 'confidence / support(B). Lớn hơn 1: A và B cùng xuất hiện nhiều hơn kỳ vọng nếu độc lập.';
comment on column analytics.analysis_rules.n_reports is 'Số báo cáo chứa cả A và B = support x n_total_reports.';
comment on column analytics.analysis_rules.n_total_reports is 'Tổng số báo cáo (mẫu số của support) khi chạy phân tích.';
comment on column analytics.analysis_rules.min_support is 'Ngưỡng support tối thiểu đã dùng khi khai thác luật (tham số của lần chạy).';

create table analytics.model_registry (
    model_version text        primary key,
    status        text        not null check (status in ('active', 'candidate', 'retired')),
    target        text        not null,
    trained_at    timestamptz not null,
    train_window  text        not null,
    loaded_at     timestamptz not null default now()
);
-- Tối đa một mô hình active.
create unique index model_registry_one_active on analytics.model_registry (status) where status = 'active';
comment on table analytics.model_registry is 'Danh sách phiên bản mô hình dự báo triệu chứng. Nạp từ file của nhóm mô hình.';
comment on column analytics.model_registry.status is 'active (đang dùng, tối đa một), candidate (chờ duyệt), retired (đã thôi dùng).';
comment on column analytics.model_registry.target is 'Biến mục tiêu mô hình dự báo.';
comment on column analytics.model_registry.train_window is 'Khoảng recvdate dùng huấn luyện, ví dụ "2021-01-01..2021-09-30".';

create table analytics.model_metrics (
    model_version text             not null references analytics.model_registry (model_version) on delete cascade,
    metric_name   text             not null,
    metric_value  double precision not null,
    n             bigint           not null,
    threshold     double precision,
    eval_window   text,
    primary key (model_version, metric_name)
);
comment on table analytics.model_metrics is 'Metric đánh giá trên tập holdout theo thời gian. metric_name: pr_auc, roc_auc, f1, precision, recall, brier, tn, fp, fn, tp.';
comment on column analytics.model_metrics.n is 'Số mẫu holdout dùng tính metric.';
comment on column analytics.model_metrics.threshold is 'Ngưỡng phân loại dùng cho các metric phụ thuộc ngưỡng (f1, precision, recall, tn/fp/fn/tp).';
comment on column analytics.model_metrics.eval_window is 'Khoảng recvdate của tập holdout.';

create table analytics.model_shift (
    model_version   text             not null references analytics.model_registry (model_version) on delete cascade,
    feature         text             not null,
    psi             double precision not null,
    unknown_rate    double precision,
    n_baseline      bigint           not null,
    n_current       bigint           not null,
    baseline_window text             not null,
    current_window  text             not null,
    alert           boolean          not null,
    primary key (model_version, feature, current_window)
);
comment on table analytics.model_shift is 'Độ lệch phân phối đặc trưng (PSI) giữa baseline và cửa sổ hiện tại. Dùng ở màn giám sát mô hình của quản trị, không hiện ở /analysis.';
