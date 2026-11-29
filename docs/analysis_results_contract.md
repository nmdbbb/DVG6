# Hợp đồng kết quả phân tích và mô hình

Tài liệu này mô tả file mà **nhóm phân tích** (A3, A5) và **nhóm mô hình** cần cung cấp để trang `/analysis` hiển thị kết quả.
Dashboard không chạy notebook và không đọc CSV lúc xử lý request: một lệnh nạp đọc các file dưới đây vào schema `analytics`,
API chỉ đọc bảng (xem [dashboard_analysis_contract.md](dashboard_analysis_contract.md) và [analysis_plan.md](analysis_plan.md)).

```
CSV + manifest.json  --(make load-analysis)-->  analytics.analysis_* / model_*  --> /analysis/*  --> trang /analysis
```

## 1. Thư mục và cách nạp

- Thư mục chuẩn: **`analysis/results/`**, được commit vào git. File là bảng tổng hợp nhỏ, không chứa dữ liệu cá nhân.
  **Thư mục này không được nằm trong `.gitignore`.** (`analysis/reports/` thì bị bỏ qua, nên không dùng làm nơi bàn giao.)
- `python -m api.load_analysis_results [--dir DIR]` (hoặc `make load-analysis`) dùng `analysis/results/`. Nếu thư mục đó
  chưa có file nào của hợp đồng, bộ nạp dùng `analysis/reports/tables/` (đầu ra cục bộ của notebook) để thử nhanh.
- Mỗi lần nạp chạy trong một transaction và **idempotent**: xóa rồi chèn lại đúng `analysis_version` (A3/A5) hoặc
  `model_version` (mô hình) có trong file. Các phiên bản cũ được giữ. Trang `/analysis` hiển thị phiên bản có `as_of` mới nhất.
- File thiếu hoặc rỗng nghĩa là "chưa có kết quả khối đó": bảng vẫn tồn tại (rỗng), trang hiện trạng thái trống, không báo lỗi.
- Demo: sau `make all`, chạy `make load-analysis`. Kho Neon nhận các bảng này qua `make publish` (chúng nằm trong schema `analytics`).
- Mã hóa UTF-8, dấu phẩy phân cách, dấu chấm thập phân, thời điểm theo ISO 8601 (ví dụ `2026-11-29T09:00:00Z`).

## 2. `manifest.json` (bắt buộc khi có file A3/A5)

```json
{
  "analysis_version": "2026-11-29-a",
  "as_of": "2026-11-29T09:00:00Z",
  "n_total_reports": 123456,
  "min_support": 0.01
}
```

| Khóa | Ý nghĩa |
|---|---|
| `analysis_version` | Nhãn phiên bản lần chạy; đổi khi chạy lại với dữ liệu hoặc tham số khác. |
| `as_of` | Thời điểm chạy phân tích (không phải ngày VAERS nhận báo cáo `recvdate`). |
| `n_total_reports` | Tổng số báo cáo trong `core.fct_report` lúc chạy: mẫu số của support, dùng để tính số báo cáo của từng luật. |
| `min_support` | Ngưỡng support tối thiểu của apriori (hiện cố định 0,01). |

## 3. A3: `03_categorical_independence_tests.csv` → `analytics.analysis_association`

Bộ nạp nhận **đúng tên cột hiện tại** của `run_a3()` (cột trái); tên cột mới ở cột phải cũng được chấp nhận.

| Cột trong CSV (hiện tại) | Cột trong bảng | Ghi chú |
|---|---|---|
| `variable_pair` | `pair_label` (`var_a`, `var_b`) | Dạng `"<biến> × <biến>"`, tách tại ` × `. Ví dụ `manufacturer × symptom profile`. |
| `chi_square` | `chi2` | |
| `degrees_freedom` | `df` | |
| `p_value` | `p_value` | |
| `p_adjusted_bonferroni` | `p_adjusted` | |
| `cramers_v` | `cramers_v` | 0 đến 1. |
| `reports` | `n` | Số báo cáo trong bảng chéo. |
| `min_expected_count` | `min_expected_count` | |
| `expected_cells_below_5` | `expected_cells_below_5` | Trang cảnh báo khi lớn hơn 0. |
| (các cột khác) | bỏ qua | |

Khóa chính `(analysis_version, pair_label)`. `analysis_version` và `as_of` lấy từ `manifest.json`.

## 4. A5: `05_association_rules.csv` → `analytics.analysis_rules`

| Cột trong CSV (hiện tại, mlxtend) | Cột trong bảng | Ghi chú |
|---|---|---|
| `antecedents` | `antecedent` | Chuỗi triệu chứng cách nhau bởi `, `. |
| `consequents` | `consequent` | |
| `support` | `support` | 0 đến 1. |
| `confidence` | `confidence` | 0 đến 1. |
| `lift` | `lift` | |
| `antecedent support`, `consequent support` | `antecedent_support`, `consequent_support` | Tùy chọn. |
| `n_reports` (nếu có) | `n_reports` | Không có thì bộ nạp tính `round(support × n_total_reports)`. |
| `min_support` (nếu có) | `min_support` | Không có thì lấy từ `manifest.json`. |
| `leverage`, `conviction`, `zhangs_metric`... | bỏ qua | |

Khóa chính `(analysis_version, antecedent, consequent)`. Luật có `support`, `confidence` hoặc `lift` không hữu hạn bị bỏ.

## 5. Việc cần làm cho người phụ trách phân tích

Dashboard không sửa `analysis/`. Những việc dưới đây thuộc về người sở hữu thư mục đó:

1. **`run_a3` đang lỗi trên dữ liệu chỉ có năm 2021.** `report_year` chỉ có một giá trị nên `chi2_contingency` không có ý nghĩa và
   code `raise RuntimeError("A3 không đủ nhóm…")` ở bảng chéo `report year × symptom profile`. Hãy **bỏ qua cặp đó và ghi log**
   (ví dụ `print("Bỏ qua 'report year × symptom profile': chỉ có 1 giá trị năm.")`) thay vì ném lỗi, để ba cặp còn lại vẫn xuất ra.
2. **Xuất `manifest.json`** (mục 2) cùng lúc xuất CSV: `analysis_version`, `as_of`, `n_total_reports`, `min_support`.
3. **Luôn ghi CSV có dòng tiêu đề, kể cả khi rỗng.** `run_a5` hiện ghi `pl.DataFrame()` rỗng không có header khi không tìm thấy luật nào.
   (Bộ nạp vẫn chịu được file rỗng, nhưng header giúp người đọc biết đó là "không có luật" chứ không phải "lỗi".)
4. **Commit kết quả vào `analysis/results/`** (và bảo đảm thư mục này không bị `.gitignore`): `manifest.json`,
   `03_categorical_independence_tests.csv`, `05_association_rules.csv`. Các bảng chéo `03_*_contingency.csv` không cần commit.

## 6. Cho nhóm mô hình

Đặt ba file trong cùng thư mục `analysis/results/` (hoặc thư mục do nhóm thống nhất và truyền qua `--dir`).
Trang chỉ hiển thị mô hình có `status = active`; chưa có thì hiện "Chờ chốt target với nhóm".

**Quy tắc bắt buộc:**
- Metric tính trên **holdout theo thời gian** (huấn luyện trên giai đoạn trước, đánh giá trên giai đoạn sau), không dùng ngẫu nhiên.
  Tránh leakage: chỉ dùng thông tin có sẵn tại thời điểm dự đoán.
- Mọi metric phải kèm **`n`** (số mẫu holdout) và, với metric phụ thuộc ngưỡng (`f1`, `precision`, `recall`, `tn`, `fp`, `fn`, `tp`), kèm **`threshold`**.
- Tối đa **một** mô hình `active`. Nạp mô hình `active` mới sẽ chuyển mô hình `active` cũ sang `retired`.
- Chỉ người được phân quyền mới duyệt đưa `candidate` lên `active` (xem mục vòng đời mô hình trong `dashboard_analysis_contract.md`);
  file chỉ khai báo trạng thái đã được duyệt.

**`model_registry.csv`** → `analytics.model_registry` (khóa `model_version`)

| Cột | Kiểu | Ghi chú |
|---|---|---|
| `model_version` | text | Ví dụ `symptom-v1`. |
| `status` | text | `active`, `candidate` hoặc `retired`. |
| `target` | text | Biến mục tiêu mô hình dự báo. |
| `trained_at` | ISO 8601 | |
| `train_window` | text | Khoảng `recvdate` huấn luyện, ví dụ `2021-01-01..2021-09-30`. |

**`model_metrics.csv`** → `analytics.model_metrics` (khóa `model_version, metric_name`)

| Cột | Kiểu | Ghi chú |
|---|---|---|
| `model_version` | text | Phải có trong `model_registry.csv`. |
| `metric_name` | text | `pr_auc`, `roc_auc`, `f1`, `precision`, `recall`, `brier`; ma trận nhầm lẫn: `tn`, `fp`, `fn`, `tp`. |
| `metric_value` | số | |
| `n` | số nguyên | Số mẫu holdout. |
| `threshold` | số hoặc trống | Ngưỡng phân loại cho metric phụ thuộc ngưỡng. |
| `eval_window` | text | Khoảng `recvdate` của holdout. |

**`model_shift.csv`** → `analytics.model_shift` (khóa `model_version, feature, current_window`; dùng cho màn giám sát của quản trị, không hiện ở `/analysis`)

| Cột | Kiểu | Ghi chú |
|---|---|---|
| `model_version`, `feature` | text | |
| `psi` | số | Population Stability Index. |
| `unknown_rate` | số (0-1) hoặc trống | Tỷ lệ `UNKNOWN` của đặc trưng trong cửa sổ hiện tại. |
| `n_baseline`, `n_current` | số nguyên | |
| `baseline_window`, `current_window` | text | Khoảng `recvdate`. |
| `alert` | `true`/`false` | |

## 7. Giới hạn diễn giải (hiển thị trên trang)

- Kết quả áp dụng cho **toàn bộ tập dữ liệu**, không theo bộ lọc hay kỳ của trang Khám phá.
- Chi-square và Cramér's V là liên hệ thống kê; luật kết hợp là đồng xuất hiện trong báo cáo. Không phải quan hệ nhân quả và không đo nguy cơ.
- Mọi số là số báo cáo VAERS, không phải tỷ lệ mắc.
