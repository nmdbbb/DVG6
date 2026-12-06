# Hướng dẫn chạy các notebook Analysis

## Mục đích và phạm vi

Notebook được tổ chức **theo trang web dùng kết quả của nó**, để mỗi biểu đồ trên dashboard có
một notebook tái lập cùng phép đo, cùng kỳ và cùng dạng biểu đồ. Notebook đọc warehouse bằng role
PostgreSQL `analyst` (SQL riêng, độc lập với API) và lưu CSV/hình cục bộ trong `analysis/reports/`;
chúng không ghi vào PostgreSQL. Dashboard production đọc các model `analytics` qua API, không import
code notebook.

| Thư mục | Trang web | Nội dung |
|---|---|---|
| `notebooks/admin_eda/` | Tổng quan dữ liệu: `/eda` của quản trị viên và tab Tổng quan của bác sĩ | Ba tab: Tổng quan, Triệu chứng, Kết cục |
| `notebooks/models/` | Mô hình hỗ trợ › EDA mô hình (`/models/eda`) | Lệch phân phối của mô hình UC8 và phân cụm so với dữ liệu mới |
| `notebooks/data_processing/` | Xử lý dữ liệu của quản trị viên | Rà soát nhiễu (Hamming k-NN, rare-pattern) và độ nhạy của báo cáo gắn cờ |
| `notebooks/doctor/` | Trang bác sĩ (`/doctor`): Tổng quan và tab Phân tích | A0–A12, mỗi notebook ứng với một câu hỏi trên tab Phân tích |

Train lại và công bố mô hình (Mô hình hỗ trợ › Train lại, Công bố) xem `docs/model_support.md`; cách train từng mô hình xem các mục cuối tài liệu.

### Kỳ so sánh

Mọi notebook dùng cùng quy tắc kỳ với dashboard (`analysis/shift_data.py::resolve_sql_windows`, khớp
`api/routers/explore.py`, `/explore/period?months=1`): **kỳ này** là tháng đủ gần nhất tính từ ngày nhận lớn
nhất (tháng chứa ngày lớn nhất chỉ tính khi ngày đó là cuối tháng), **kỳ trước** là tháng liền trước. Quản trị viên
và bác sĩ dùng cùng hai kỳ. Trạng thái dịch
chuyển giống dải "Ổn định / Cần xem" trên web: PSI > 0,12 với tối thiểu 200 báo cáo mỗi kỳ (100 cho
A12). Ngưỡng là thử nghiệm, chưa hiệu chỉnh.

## Notebook theo trang

### Tổng quan dữ liệu — `notebooks/admin_eda/`

Trang `/eda` của quản trị viên và tab Tổng quan của bác sĩ là cùng một trang. Code trong `analysis/admin_eda.py`. Biểu đồ dùng cùng màu và dạng với web: kỳ trước xám, kỳ này xanh;
tăng xanh, giảm cam; nét đứt cho phần chỉ có ở một kỳ.

| Notebook | Tab web | Biểu đồ |
|---|---|---|
| `01_tong_quan.ipynb` | Tổng quan | Thẻ số (báo cáo, % nghiêm trọng); số báo cáo theo tháng nối liền hai kỳ; tháp nhóm tuổi; cột chồng 100% giới tính và hãng |
| `02_trieu_chung.ipynb` | Triệu chứng | Slope chart thứ hạng top 5 (nét đứt khi vào/rời top, vùng "Ngoài top 5" xếp theo %); đồ thị mạng cặp đồng xuất hiện trong top 10 kỳ này |
| `03_ket_cuc.ipynb` | Kết cục | Dumbbell tỷ lệ từng cờ kết cục trên toàn bộ báo cáo |

"Nghiêm trọng" là có ít nhất một cờ nhập viện, đe dọa tính mạng, khuyết tật hoặc tử vong (không tính
cấp cứu), như thẻ số trên web. Hãng: báo cáo ghi nhiều hãng là "Nhiều hãng", hãng ngoài ba hãng
COVID-19 chính là "Hãng khác".

### Xử lý dữ liệu — `notebooks/data_processing/00_nhieu_va_do_nhay.ipynb`

Sinh bằng `py analysis/create_noise_detection_notebook.py`. Phần 1–3 chấm điểm nhiễu như trang Xử lý
dữ liệu; phần 4 tái lập panel "Độ nhạy" khi bấm một báo cáo gắn cờ (`analysis/noise_detection.py::report_sensitivity`).

### EDA mô hình — `notebooks/models/01_eda_mo_hinh.ipynb`

Sinh cùng `py analysis/generate_notebooks.py`. Code trong `analysis/model_eda.py`, cùng phép đo và ngưỡng với
`api/services/model_drift.py`, nhưng đọc kho bằng role `analyst` và đọc tệp mô hình trực tiếp trong `models/`
(bản ghi trong `PUBLISHED`). Khoảng "dữ liệu mới" mặc định giống trang: từ đầu tháng thứ hai trước tháng mới nhất
tới ngày nhận lớn nhất. Mở `.joblib` của UC8 cần scikit-learn 1.7.2 và statsmodels (có sẵn trong container
`uc8_worker`: `docker compose exec -e ANALYST_DB_HOST=db uc8_worker ...`).

**Kết cục nghiêm trọng (UC8).** Cảnh báo dựa trên lệch của P(cờ nghiêm trọng | trường), không dựa trên phân phối
đầu vào. Logistic có biến giả cho từng nhóm nên trên tập train, ở mọi nhóm của mỗi trường, tỷ lệ thực tế bằng
điểm trung bình của mô hình. Trên dữ liệu mới:

| Phép đo | Cách tính | Biểu đồ trên trang |
|---|---|---|
| Lệch chung | Tỷ lệ cờ thực tế so với điểm trung bình; kiểm định z hai phía | Thẻ số |
| Lệch theo trường | Mỗi nhóm: thực tế so với kỳ vọng. Chi-bình phương (phương sai Σp(1−p)); mức lệch = trung bình \|thực tế − kỳ vọng\| theo số báo cáo (điểm %) | Dumbbell kỳ vọng ○ / thực tế ● theo nhóm |
| Theo tháng | Thực tế và kỳ vọng của từng tháng (tối đa 24 tháng), trường lệch nhất tháng đó | Đường theo tháng, tô khoảng đang xem |
| Phân phối đầu vào | PSI so với `profile` của tập train; KDE của `onset_days`, `symptom_count` | Mục thu gọn, chỉ tham khảo |

**Cần train lại** khi p < 0,01 và lệch ≥ 5 điểm %; **cần xem** khi p < 0,05 và lệch ≥ 2 điểm %. Nhãn của các bản
train lại dùng 4 cờ trong kho (nhập viện, đe dọa tính mạng, khuyết tật, tử vong); bản cài sẵn `dffb1e32d4f17b4d`
train với nhãn rộng hơn nên luôn lệch so với kho hiện tại.

**Cụm triệu chứng.** PSI giữa phân phối thuật ngữ của mô hình (chuẩn hóa tổng bằng 1) ở mẫu train và ở khoảng mới:
≥ 0,1 cần xem, ≥ 0,25 cần train lại. Train lại cả khi tỷ lệ báo cáo thiếu thuật ngữ (< 2 thuật ngữ của mô hình,
không gán được cụm) tăng ≥ 10 điểm %. Trang hiện PSI theo tháng và các thuật ngữ thay đổi nhiều nhất.

**Train lại và công bố.** Bản train mới là ứng viên (`<version>.joblib` + `.meta.json`, kèm EDA tĩnh của tập train)
cho tới khi quản trị viên công bố; công bố ghi `PUBLISHED` và `history.jsonl`. Bác sĩ được báo có bản mới và chọn
cập nhật hoặc dùng tiếp, giống phiên bản dữ liệu.

### Trang bác sĩ — `notebooks/doctor/`

Sinh bằng `py analysis/generate_notebooks.py`. Mỗi notebook có phần **Kỳ đang xem** (workflow trong
`analysis/eda_workflows.py`, chỉ tính báo cáo nhận trong kỳ hiện tại qua
`notebook_utils.set_report_period`; đặt `PERIOD_MONTHS = None` để tính toàn bộ core). Sáu notebook
có thêm phần **So với kỳ trước** (giống nửa dưới mỗi tab trên web), viết tay và được giữ nguyên khi sinh
lại: các ô do script sinh mang tag `generated`, ô không có tag không bị ghi đè.

Trang bác sĩ chỉ còn ba tab: **Tổng quan** (giống Tổng quan dữ liệu, notebook ở `notebooks/admin_eda/`),
**Kết cục nghiêm trọng** (dự đoán độ nguy hiểm của ca ghi nhận bằng UC8, xem mục UC8) và **Cụm triệu chứng**
(xem mục Cụm triệu chứng). Các notebook A0–A12 vẫn giữ để phân tích, nhưng không còn tương ứng mục nào trên trang
bác sĩ.

| Notebook | Vị trí trên trang bác sĩ | So với kỳ trước |
|---|---|---|
| `A00_tong_quan.ipynb` | — (thay bằng `admin_eda/01_tong_quan.ipynb`) | Có |
| `A01_so_bao_cao_theo_bien_co.ipynb` | — | Có |
| `A02_ty_trong_theo_tuoi_gioi.ipynb` | — | — |
| `A03_lien_he_thong_ke.ipynb` | — | — |
| `A04_cum_trieu_chung_theo_tuoi.ipynb` | — | — |
| `A05_luat_ket_hop.ipynb` | — | — |
| `A06_ban_do_som.ipynb` | — | — |
| `A07_bien_co_theo_di_ung.ipynb` | — | — |
| `A08_phan_bo_do_tuoi.ipynb` | — | — |
| `A09_thoi_gian_khoi_phat.ipynb` | — | Có |
| `A10_ket_cuc.ipynb` | — | Có |
| `A11_cap_trieu_chung.ipynb` | — | Có |
| `A12_ty_trong_theo_nhom.ipynb` | — | Có |

Phần "So với kỳ trước" đọc hai kỳ qua `analysis/shift_data.py` (trước đây là
`notebooks/prototype/prototype_data.py`, thư mục đó đã gỡ), có chế độ `DATA_MODE = "demo"` dùng dữ liệu mô phỏng khi không
có DB, và kết thúc bằng mục report contributors/source lineage. Danh sách thay đổi nguồn
(`analytics.v_vaers_snapshot_changes`) là bối cảnh truy vết: PSI so các kỳ `recvdate`, còn lineage so các
snapshot ZIP, nên danh sách đó không phải phân rã cộng dồn của PSI.

## Cách chuẩn bị và chạy

1. Khởi động Docker Desktop.
2. Trong terminal tại thư mục DVG6, chạy `docker compose up -d db`, rồi `make migrate`
   nếu role analyst chưa được tạo hoặc ANALYST_PASSWORD vừa đổi.
3. Cài dependency cho kernel Jupyter đang dùng:

       py -m pip install -r analysis/requirements.txt

4. Đặt ANALYST_PASSWORD trong DVG6/.env. Notebook kết nối local tại localhost:5432,
   database qtdl, user analyst. Không lưu URL owner trong notebook.
5. Mở notebook của trang cần đối chiếu, chạy Restart Kernel and Run All.
6. Sau khi sửa workflow, sinh lại bằng `py analysis/generate_notebooks.py` và
   `py analysis/create_noise_detection_notebook.py`.

Các workflow top-N giữ quy tắc chọn top-N đã ghi trong notebook; triệu chứng COVID-19 được giữ trong
tập ứng viên và xuất hiện nếu đạt thứ hạng. Phạm vi nghiên cứu theo decision #28 và #42 vẫn là năm 2021;
nếu core được mở rộng sang năm khác thì phải ghi decision_log trước.

Nếu thiếu relation hoặc bảng rỗng, workflow báo rõ điều kiện chưa đạt. make transform
chỉ tạo những model có file SQL; không thể tự tạo bridge fact chưa được triển khai.

### Noise detection cho rà soát report

Notebook chọn triệu chứng có prevalence tối thiểu (mặc định 0,5% trên toàn bộ `core.fct_report`, giới
hạn tối đa 100 feature) rồi lấy mẫu deterministic tối đa 5.000 report để chấm điểm. Hamming k-NN đo
khoảng cách trung bình tới k report gần nhất. Rare-pattern scoring đo surprisal trung bình của các cặp
triệu chứng; report chỉ có một triệu chứng dùng surprisal theo prevalence triệu chứng đó. Hai điểm có
percentile 99 làm ngưỡng review ban đầu (so sánh `>=` nên các điểm bằng nhau ở ngưỡng làm tỷ lệ gắn cờ
cao hơn 1%), không phải ngưỡng loại bỏ. Kết quả lưu tại
`analysis/reports/tables/00_noise_detection_scores.csv` và prevalence tại
`00_noise_detection_symptom_prevalence.csv`.

Các điểm phụ thuộc sample, prevalence threshold và danh sách feature. Hamming có thể bị ảnh hưởng bởi
nhiều feature vắng mặt; rare pairs có thể hiếm nhưng hợp lệ. Dùng các kết quả để ưu tiên review và đối
chiếu lineage/nguồn, không để tự động sửa hoặc loại report.

## Phương pháp và giả định theo notebook

### A1 — Tần suất triệu chứng

Mặc định, A1 lấy top 10 triệu chứng theo số `report_key` duy nhất có triệu chứng đó
trên toàn bộ dữ liệu và vẽ số báo cáo trên trục Y. Đặt
`SPLIT_BY_MANUFACTURER = True` trong notebook để phân rã số đếm theo
Pfizer-BioNTech, Moderna và Janssen. Khi bật chế độ này, số đếm là các cặp báo cáo–hãng
duy nhất; một báo cáo có thể liệt kê nhiều hãng nên các phần hãng có thể chồng lấp và
tổng cột không nhất thiết bằng tần suất tổng. Đây là số báo cáo VAERS, không phải tỷ lệ
người tiêm gặp triệu chứng hay nguy cơ theo hãng.

### A2 — Heatmap tuổi và giới

Giới hạn heatmap ở top 10 triệu chứng theo số báo cáo, bỏ hai triệu chứng trên; loại nhóm tuổi/giới UNKNOWN khỏi so sánh. Tỷ lệ là số báo cáo trong nhóm có triệu
chứng chia cho tổng số báo cáo của nhóm. Một báo cáo có nhiều triệu chứng nên tổng
các phần trăm triệu chứng không bằng 100%.

### A3 — Kiểm định độc lập giữa các biến phân loại

Top 10 most reported symptoms are selected, including COVID-19 and SARS-CoV-2 test-positive entries when they rank in the top 10. For each report, the selected symptom set is
thành một biến phân loại `symptom_profile`; mỗi báo cáo đóng góp đúng một lần vào từng
bảng chéo. Nhà sản xuất là một biến phân loại: nếu báo cáo có nhiều hãng thì gán nhóm
`MULTIPLE`; thiếu hãng gán `UNKNOWN`. Kiểm định Chi-square độc lập tổng thể được chạy
cho bốn cặp `manufacturer × symptom_profile`, `report_year × symptom_profile`,
`age_group × symptom_profile` và `gender × symptom_profile`. UNKNOWN age/gender được
loại khỏi hai kiểm định tương ứng, giống quy tắc A2.
Hồ sơ triệu chứng xuất hiện dưới 5 báo cáo được gộp thành `OTHER / RARE PROFILES`.
Kết quả gồm Chi-square, bậc tự do, p, p hiệu chỉnh Bonferroni cho bốn kiểm định,
Cramer's V và số ô có tần suất kỳ vọng dưới 5. Đây là kiểm định liên hệ tổng thể giữa
hai biến, không phải kiểm định riêng từng hãng hay từng triệu chứng; liên hệ không
chứng minh quan hệ nhân quả.

### A4 — Phân cụm

Lấy tối đa 10 triệu chứng phổ biến sau khi loại hai triệu chứng trên, tính phân bố báo cáo qua 7 nhóm tuổi đã biết,
chuẩn hóa từng triệu chứng thành tỷ trọng rồi dùng cosine distance và average linkage.
Cụm mô tả độ giống hồ sơ báo cáo, không đại diện nhóm bệnh nhân hay cơ chế y học.

### A5 — Association rules

Ngưỡng khai báo trước: min_support = 0.01, min_confidence = 0.50, lift > 1,
max_len = 3. Candidate set giới hạn 10 triệu chứng phổ biến, bỏ hai triệu chứng trên, để kiểm soát bộ nhớ.
Support dùng tổng số báo cáo clean làm mẫu số.

### A6 — SOM

Huấn luyện Self-Organizing Map lục giác trên ma trận nhị phân report × tối đa 10
symptoms, including COVID-19-related entries when they rank in the top 10; choose at most 10,000 reports in deterministic MD5 order so the sample is reproducible.
tạo. Seed, kích thước lưới 15 × 15 và số vòng lặp được cố định trong workflow.
`06_som_component_planes.png` tô trọng số prototype của từng triệu chứng trên cùng
một bản đồ (thang 0–1); vùng ấm ở hai mặt phẳng gần nhau gợi ý kiểu báo cáo tương tự,
không chứng minh tương quan hay nhân quả. `06_som_umatrix.png` tô khoảng cách giữa
prototype lân cận để thấy ranh giới vùng; `06_som_neuron_occupancy.csv` cho biết số
báo cáo được ánh xạ vào từng neuron. Mỗi neuron là một kiểu hồ sơ mẫu, không phải một
báo cáo. A6 hiện thuần SOM, không chạy PCA.

### A7 — Đồ thị liên kết

Dùng top 10 triệu chứng sau khi loại hai triệu chứng trên và COUNT DISTINCT report_key để tránh fan-out. Cạnh allergen chỉ lấy match exact
hoặc fuzzy, loại UNMAPPED; chỉ giữ cạnh có ít nhất 50 báo cáo. Cạnh manufacturer–
symptom dùng cùng ngưỡng. Cạnh thể hiện đồng xuất hiện trong báo cáo VAERS.

### A8 — Box plot độ tuổi theo triệu chứng

The top 10 symptoms by distinct report count include COVID-19 and SARS-CoV-2 test-positive entries when ranked in the top 10. Each observation is a report-symptom pair; missing ages or ages outside 0-120 are excluded. Boxes show Q1-Q3 and median; whiskers use 1.5 x IQR. Outliers are hidden in the plot; min/max remain in the CSV. A report can appear under multiple symptoms.

Đầu ra: `08_age_by_symptom_boxplot.png` và `08_age_by_symptom_boxplot_stats.csv`.

## Điều kiện tiên quyết hiện tại

Data contract và hd_goi_data_transform.md mô tả ba bridge fact:
core.fct_report_symptom, core.fct_report_vaccine và core.fct_report_allergen.
Nhưng transform/models/core hiện chưa có model SQL cho các bảng này. Notebook cần
bridge table sẽ dừng và chỉ rõ relation bị thiếu. Chạy lại dbt không tạo được bảng
khi chưa có model; Transform cần bổ sung model, grain, description và kiểm tra khóa.

Trong phiên làm việc này, truy vấn local cho fct_report_raw và fct_report trả 0 dòng.
Ngoài ra, model fct_report_raw.sql trong working copy vẫn có điều kiện kết thúc năm
2021 (điều kiện ngày bắt đầu đang comment), dù decision log đã mở rộng phạm vi.
Transform cần đồng bộ phạm vi trước khi các notebook có thể mô tả 2021–2026.
Dimension ngày cũng cần bao phủ ngày năm 2026. Cần ingestion VAERS thành công, chạy
transform và quality trước khi diễn giải kết quả. Quality pass của source_demo không
chứng minh chất lượng VAERS.

## Kết quả dùng cho API

Notebook lưu artifact cục bộ, không ghi bảng analytics vì role analyst chỉ có SELECT.
analysis_plan.md yêu cầu kết quả phục vụ API/dashboard được lưu trong warehouse với
run_id và as_of. Khi cần đưa kết quả lên dashboard, Transform/Data Architect cần tạo
model analytics và quy trình ghi kết quả có kiểm soát.

VAERS không có mẫu số liều tiêm và không chứng minh vaccine gây ra sự kiện. Diễn giải
kết quả là tần suất trong tập báo cáo.

### A9 — Thời gian từ tiêm đến khởi phát

Tính số ngày `ONSET_DATE - VAX_DATE` ở cấp báo cáo, chỉ giữ ngày hợp lệ và onset không trước ngày tiêm. Mặc định tạo box plot cho top 5 triệu chứng. Trong ô cấu hình của notebook, đặt `selected_symptom` bằng tên chuẩn để tạo thêm histogram riêng cho triệu chứng đó. Vì VAERS chỉ có ngày khởi phát ở cấp báo cáo, thời gian này không phải ngày khởi phát riêng của từng symptom trong báo cáo nhiều triệu chứng.

Đầu ra: `09_onset_delay_top5_boxplot.png`, `09_onset_delay_top5_stats.csv`; khi chọn symptom, thêm `09_onset_delay_selected_symptom_histogram.png` và `09_onset_delay_selected_symptom_stats.csv`.

### A10 — Cờ kết quả nghiêm trọng theo triệu chứng

Tính distinct report có cờ nhập viện, cấp cứu, đe dọa tính mạng, khuyết tật hoặc tử vong trên tổng distinct report có symptom. Mặc định lấy top 10 symptom trong cohort sau lọc; có thể xem riêng một symptom, kể cả khi không nằm trong top 10, hoặc lọc theo từ khóa vaccine, nhóm tuổi và khoảng `numdays`. Mỗi cờ được tính riêng nên các cột không cộng thành 100%.

Các cờ là thông tin trên report VAERS, có thể chưa được xác minh. Trong core, giá trị không phải Y (kể cả giá trị thiếu) thành false; do đó phần trăm là số report có cờ Y trên tổng report có symptom, không phải tỷ lệ outcome trong những report có thông tin outcome đầy đủ.

Đầu ra: `10_outcomes_by_symptom_heatmap.png` và `10_outcomes_by_symptom.csv`.


### A11 - Symptom co-occurrence

A11 builds a report-by-symptom binary matrix from the top 10 symptom terms and counts distinct reports containing each pair. The count heatmap shows co-reports; the lift heatmap compares observed support with the support expected under independence. The pair table includes support (co-reports divided by all distinct reports), P(B|A), P(A|B), and lift. The diagonal is omitted from lift because a symptom paired with itself is not informative. These are report co-mentions, not causal or patient-level relationships.

Run `doctor/A11_cap_trieu_chung.ipynb`; outputs are `11_symptom_cooccurrence_heatmaps.png` and `11_symptom_cooccurrence_pairs.csv`. Set `top_n` and `min_pair_reports` in the notebook to adjust the display group and minimum pair count in the CSV.


### A12 - Compare symptom reporting across groups

A12 selects one variable from product, manufacturer, dose series, age group, sex, or report year. It displays the top 10 symptoms across that variable. Each heatmap cell shows distinct reports with the symptom / distinct reports in the subgroup, plus the percentage. Missing/unspecified values remain as UNKNOWN. Product, manufacturer, and dose-series groups may overlap when a report lists multiple vaccines. These are report percentages, not risks among vaccinated people.

Outputs: `12_symptom_percentage_by_group.png` and `12_symptom_percentage_by_group.csv`.

## Cụm triệu chứng trên báo cáo VAERS

`export_symptom_reports.py` lấy mẫu tái lập từ kho dashboard đang chạy.
`symptom_clusters.py` so trên cùng mẫu hai biểu diễn có mặt thuật ngữ và TF-IDF.
HDBSCAN dùng embedding UMAP 15 chiều và chạy với nhiều cách chọn cụm. UMAP 2D
chỉ dùng để vẽ. Bộ lọc thuật ngữ của pilot giữ các kết quả bất thường như
tăng nhịp tim và giảm tiểu cầu, đồng thời bỏ một danh sách cụ thể các tên
thủ thuật và lỗi hành chính. Danh sách này nằm trong artifact của từng phiên bản.

Chuẩn bị môi trường CUDA 12 riêng theo `requirements-clustering.txt`. Chạy
tệp export với Python trong container API để tái sử dụng kết nối kho dữ liệu.
Ví dụ, với `compose_file` trỏ tới Compose của dashboard và `output_dir`
là thư mục kết quả ngoài source:

```sh
docker compose -f "$compose_file" exec -T api python - --start 2021-10-01 --end 2021-12-31 --size 25000 \
  < analysis/export_symptom_reports.py > "$output_dir/sample.jsonl"
CUDA_VISIBLE_DEVICES="$(nvidia-smi -i 4 --query-gpu=uuid --format=csv,noheader)" VAERS_CLUSTER_GPU=4 \
  /path/to/venv/bin/python analysis/symptom_clusters.py "$output_dir/sample.jsonl" "$output_dir/run"
```

`metrics.json` lưu độ phủ và độ ổn định qua lần chạy lại trên 80% mẫu.
Lựa chọn pilot ưu tiên cấu hình có ít nhất 40% báo cáo đủ điều kiện được gán
và cụm lớn nhất chiếm tối đa 70% số báo cáo được gán. Trong các cấu hình đạt
điều kiện, chọn theo Jaccard trung bình qua các cụm. Đây là ngưỡng thử nghiệm.
`clusters.csv` và `review_sample.csv` phục vụ rà soát cụm và báo cáo đại diện.

Quản trị viên công bố một phiên bản bằng cách chép cặp tệp của lần huấn luyện vào
`models/clusters/`: `pilot.json` thành `<version>.json`, `model.joblib` thành
`<version>.joblib`. Trang bác sĩ dùng `<version>.json` mới nhất, hoặc bản ghim bằng
`VAERS_CLUSTER_VERSION`. Kết quả này được giữ nguyên khi kho nạp thêm dữ liệu.
Báo cáo ngoài mẫu không có cụm. Việc có huấn luyện lại hay không do quản trị viên
quyết định. Giữ các bản cũ để mở lại phạm vi cụm đã dùng. Khi thư mục chưa có bản
nào, tab Cụm triệu chứng báo "Chưa có mô hình phân cụm".

### API gán báo cáo mới vào cụm

`POST /surveillance/symptom-clusters/predict` nhận danh sách thuật ngữ MedDRA
(`{"terms":["Rhinorrhoea","Cough","Nasal congestion"]}`) từ tài khoản bác sĩ
hoặc quản trị. Kết quả gồm mã phiên bản và một trong các trạng thái `assigned`,
`unassigned` hoặc `insufficient_terms`. Khi được gán, API trả mã cụm của
dashboard và điểm thành viên HDBSCAN. Điểm này mô tả mức độ thuộc cụm.
API dùng các cụm đã có và giữ nguyên kết quả đã công bố.

Worker cuML nạp `models/clusters/<version>.joblib` theo đúng phiên bản API đang
phục vụ, nên cần GPU NVIDIA. Dashboard FastAPI vẫn chạy trên CPU. Bật worker bằng
profile `gpu`:

```sh
# .env: VAERS_CLUSTER_WORKER_TOKEN (ít nhất 32 ký tự), VAERS_CLUSTER_WORKER_URL=http://cluster_worker:18075
docker compose --profile gpu up -d cluster_worker api
```

Không bật worker thì trang cụm vẫn hoạt động, chỉ API gán cụm trả 503.

## UC8 — Logistic Regression

UC8 dùng các báo cáo COVID-19 năm 2021 đã khử trùng lặp. Nhãn dương có ít nhất
một dấu `Y` ở `HOSPITAL`, `X_STAY`, `L_THREAT`, `DISABLE`, `DIED` hoặc
`BIRTH_DEFECT`. Dữ liệu bổ sung từ VAERSDATA được đối chiếu theo mã báo cáo,
ngày nhận và bốn cờ đã có trong kho. Model chỉ nhận tuổi theo nhóm, giới,
hãng và nhóm liều vắc xin, khoảng khởi phát, và số thuật ngữ sau lọc. Các cờ
kết cục, ngày nhập kho, số ngày nằm viện và văn bản báo cáo nằm ngoài đầu vào.
Mốc khởi phát sau ngày nhận được chuyển thành chưa rõ. Nhóm 0–2 thuật ngữ
là nhóm tham chiếu và bao gồm báo cáo còn 0 thuật ngữ sau khử dấu vết kết cục.

Cài `requirements-uc8.txt` vào môi trường Python riêng. Đặt `compose_file`
trỏ tới Compose của dashboard và `output_dir` là thư mục kết quả ngoài repo.
Dùng ZIP 2021 cùng SHA-256 trong `docs/sources_landing.md`.

```sh
docker compose -f "$compose_file" exec -T api python - < analysis/export_uc8_cohort.py \
  > "$output_dir/cohort.csv" 2> "$output_dir/export.json"
python -m analysis.uc8_logistic fit "$output_dir/cohort.csv" "$vaers_zip" "$output_dir/run" \
  --sha256 "$vaers_sha256" --export-metadata "$output_dir/export.json"
python -m analysis.uc8_logistic predict "$output_dir/run/model.joblib" sample.csv scores.csv
```

CSV để chấm điểm có các cột `age_group,sex,manufacturer,dose,onset_days,symptom_count`.
Dùng các mã nhóm của kho. Ví dụ nhóm tuổi `31-50`, giới `F`, hãng
`PFIZER-BIONTECH`, liều `1`. `onset_days` có thể bỏ trống khi chưa rõ.
`symptom_count` là số thuật ngữ còn lại sau lọc theo quy tắc trong tệp export.

Train dùng tháng 1–6, validation tháng 7–9 và test tháng 10–12. Ngưỡng phân loại
lấy từ F1 trên validation. `metrics.json` ghi nguồn, kết quả từng tập và ngưỡng.
`odds_ratios.csv` và hình forest plot báo odds ratio hiệu chỉnh với KTC 95%
robust HC0 từ tập train. File model giữ bộ mã hóa và hệ số, cùng ngưỡng đã chọn.
Điểm đầu ra dùng để phân tích nhãn báo cáo VAERS. Ước tính nguy cơ ở người đã
tiêm hoặc đánh giá quan hệ nhân quả cần dữ liệu khác.

### Hiển thị UC8 trên dashboard bác sĩ

`analysis.publish_uc8` chấm lại cohort bằng model đã lưu, xác nhận khớp ma trận
nhầm lẫn của lần test và xuất một cặp `<version>.json` / `<version>.npz`.

```sh
python -m analysis.publish_uc8 "$output_dir/cohort.csv" "$vaers_zip" \
  "$output_dir/run" "$output_dir/dashboard"
```

Đặt hai tệp cùng tên phiên bản vào `VAERS_UC8_DIR` của API (mặc định
`api/.uc8/`) và chuyển `current.json` sang tệp JSON đó. Giữ phiên bản đã dùng
để mở lại phạm vi hồ sơ cũ. API đối chiếu lô nguồn và số báo cáo của kho trước
khi phục vụ. Dashboard dùng cờ VAERS ghi nhận để mở danh sách rà soát và dùng
điểm model để kiểm định trên phần tập test khớp bộ lọc.

### Giám sát theo kỳ và đăng ký phiên bản UC8

Sau khi nạp, transform và kiểm tra chất lượng kho local, chạy
`python -m scripts.capture_dashboard_snapshot`. Giữ snapshot của lần công bố
trước để kiểm tra báo cáo vào kỳ, rời kỳ và đổi nội dung. Mã dòng nguồn được lưu
cho VAERSDATA. Tập thuật ngữ triệu chứng và dữ liệu vắc xin được so bằng dấu vân
tay của dữ liệu đã chuẩn hóa.

Trong tab UC8, các tỷ trọng theo tháng dùng cùng một tập báo cáo. Chỉ số kiểm
định dùng phần tập test khớp bộ lọc. Phân phối đầu vào được so với kỳ huấn
luyện, trên cùng điều kiện lọc ngoài ngày nhận.

Đề xuất của bác sĩ lưu phạm vi, phiên bản đang phục vụ và snapshot kho liên
quan. Khi yêu cầu được chấp thuận, nhóm mô hình dùng quy trình `fit` ở trên
để tạo một ứng viên, xuất gói bằng `analysis.publish_uc8` và chép hai tệp của
phiên bản mới vào thư mục API. Đăng ký gói và kết quả kiểm định bằng lệnh:

```sh
python -m scripts.register_uc8_model "$output_dir/run/metrics.json" api/.uc8/ \
  --request "$request_id"
```

Đăng ký ứng viên và duyệt ứng viên là hai bước riêng. Sau khi duyệt, màn
quản trị cho phép đưa ứng viên vào sử dụng khi đối soát gói thành công và hai
phiên bản dùng cùng tập kiểm định, gồm mã báo cáo, ngày nhận và nhãn. Thao tác
khôi phục dùng phiên bản phục vụ liền trước. Nhật ký ghi người thực hiện, thời
điểm và lý do. Giữ nguyên các tệp phiên bản đã đăng ký để tái lập kiểm định
và cho phép khôi phục.

### API suy luận Logistic Regression UC8

`POST /surveillance/uc8/predict` chấm một báo cáo theo phiên bản UC8 đang
phục vụ. Đăng nhập dashboard bằng vai trò bác sĩ hoặc quản trị để lấy Bearer
token. Ví dụ nội dung JSON:

```json
{
  "age_group": "31-50",
  "sex": "F",
  "manufacturer": "PFIZER-BIONTECH",
  "dose": "1",
  "onset_days": 1,
  "symptom_count": 4
}
```

Dùng mã nhóm đã học của mô hình. `symptom_count` là số thuật ngữ MedDRA
sau bước lọc dấu vết kết cục như trong tập huấn luyện. Các giá trị không có
trong nhóm tuổi, giới, hãng hoặc liều mà phiên bản hỗ trợ trả HTTP 422.
Kết quả gồm phiên bản, điểm, ngưỡng và nhãn dự đoán của cờ nghiêm trọng được
ghi trong báo cáo VAERS.

Repo cung cấp mô hình đã huấn luyện tại [models/uc8/dffb1e32d4f17b4d.joblib](../models/uc8/dffb1e32d4f17b4d.joblib). Đặt mỗi tệp mô hình tin cậy vào thư mục worker với tên `<version>.joblib`.
Worker dùng chung hàm chấm điểm với script huấn luyện và chạy bằng CPU:

```sh
export VAERS_UC8_MODEL_DIR="$PWD/models/uc8"
python -m uvicorn api.uc8_worker:app --host 127.0.0.1 --port 18076
```

Đặt `VAERS_UC8_WORKER_TOKEN` (ít nhất 32 ký tự) cùng giá trị cho hai dịch
vụ và đặt `VAERS_UC8_WORKER_URL` cho API dashboard. Với hai tiến trình
trên cùng mạng host, URL worker là `http://127.0.0.1:18076`. Trước khi đưa
một phiên bản UC8 mới vào sử dụng, đặt cả tệp mô hình của phiên bản mới ở
worker và gói kết quả kiểm định ở API dashboard.

#### Chạy từ tệp trọng số (chưa có gói kiểm định)

`docker compose up -d uc8_worker` dựng worker từ `docker/uc8-worker.Dockerfile` (scikit-learn 1.7.2, cùng bản
lúc huấn luyện) và nạp tệp trọng số mới nhất trong `models/uc8/` (hoặc phiên bản đặt ở `VAERS_UC8_VERSION`).
API gọi worker qua `http://uc8_worker:18076`; đặt `VAERS_UC8_WORKER_TOKEN` (≥ 32 ký tự) trong `.env`.

Tab **Kết cục nghiêm trọng** của bác sĩ chỉ có phần "Dự đoán độ nguy hiểm của ca ghi nhận" bằng trọng số này và không lọc
theo ngày. Phần giải thích đi theo thứ tự sau:

1. Mật độ trên tập train của từng trường, tách theo nhãn nghiêm trọng. `onset_days` và `symptom_count`
   dùng Gaussian KDE với băng thông Scott, phản xạ tại 0. Các trường phân loại dùng tỷ lệ nhóm trong mỗi
   nhãn. Vạch đứt là giá trị đang nhập.
2. Điểm tổng hợp so với ngưỡng, rồi bảng "Vì sao ra điểm này": mức nền (điểm của hồ sơ tham chiếu) và với
   mỗi trường khác tham chiếu, nguy cơ (odds) tăng hay giảm bao nhiêu lần (odds ratio của nhóm).

Mật độ được lưu trong khóa `density` của `model.joblib`. Lệnh `fit` tính khóa này trên tập train. Với gói
trọng số tạo trước khi có tính năng này, quản trị viên bổ sung mật độ mà không cần huấn luyện lại:

```sh
python analysis/uc8_logistic.py density models/uc8/<version>.joblib cohort.csv 2021VAERSData.zip   --sha256 <sha256 của archive> --validation-from 2021-07-01
```

Lệnh kiểm tra cohort và mốc validation có tái lập đúng các nhóm của tập train rồi ghi lại tệp. Hệ số và
phiên bản không đổi. Khi gói chưa có `density`, trang chỉ hiện điểm tổng hợp.

- `GET /surveillance/uc8/model`: hệ số, odds ratio từng nhóm so với nhóm tham chiếu và mật độ tập train.
- `POST /surveillance/uc8/predict`: chấm một báo cáo và trả phần đóng góp log-odds của từng trường.

Việc huấn luyện lại do quản trị viên quyết định.
