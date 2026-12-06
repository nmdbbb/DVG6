# Hướng dẫn chạy các notebook Analysis

## Mục đích và phạm vi

`frontend/00_noise_detection.ipynb` là notebook preprocessing đầu tiên: nó xếp hạng report
bất thường bằng Hamming k-NN và rare-pattern scoring. Các phân tích A0–A12 trong
[`docs/analysis_plan.md`](../docs/analysis_plan.md) tiếp tục phân tích trực tiếp triệu chứng.
Notebook đọc warehouse bằng role
PostgreSQL `analyst` và hiện lưu CSV/hình cục bộ trong `analysis/reports/`; chúng chưa
publish kết quả vào PostgreSQL.

Noise detection xuất hai điểm review ở cấp report cùng pattern hiếm nhất tìm được. Đây là
phân tích hỗ trợ rà soát, không tự gán nhãn nhiễu và không loại report khỏi warehouse.
Workflow EDA nằm trong `analysis/eda_workflows.py`; scoring nằm trong
`analysis/noise_detection.py`.

## Phân vai frontend/backend

- `notebooks/frontend/`: notebook tham chiếu cho biểu đồ và tương tác khám phá mà dashboard cần cung cấp.
- `notebooks/backend/`: notebook phân tích/profiling dùng để xác định feature và mối liên hệ ứng viên cho model. Không phải mọi notebook backend đều là kiểm định tương quan.
- Hai lớp hiện vẫn là notebook phân tích offline; dashboard production phải đọc các model `analytics` qua API, không import workflow Python hoặc đọc artifact notebook.

Danh sách vai trò và yêu cầu dashboard theo thời gian nằm trong
[`docs/dashboard_analysis_contract.md`](../docs/dashboard_analysis_contract.md).
`analysis/generate_notebooks.py` giữ việc sinh notebook đúng hai thư mục này.

Prototype distribution shift trong [`notebooks/prototype/`](notebooks/prototype/) ánh xạ từng notebook
với frontend EDA A0, A1, A9, A10, A11 và A12. Mỗi notebook tích hợp phần xem report contributors
và source lineage ngay dưới kết quả delta/shift. Bộ này mặc định đọc PostgreSQL local bằng role `analyst`; có thể chuyển sang dữ liệu mô phỏng
để chạy không cần database. Threshold chỉ minh họa và chưa được hiệu chỉnh cho production. Xem README trong thư mục prototype để biết phép đo và
mẫu số tương ứng của từng EDA.

Các workflow top-N giữ quy tắc chọn top-N đã ghi trong notebook; triệu chứng COVID-19
được giữ trong tập ứng viên và xuất hiện nếu đạt thứ hạng. A0 không chọn danh sách triệu chứng.

Phạm vi nghiên cứu theo decision #28 và #42 vẫn là năm 2021; `fct_report_raw` đang lọc cứng
2021. Các workflow notebook không tự lọc theo năm: chúng phân tích những dòng hiện diện trong
core và báo khoảng ngày ở notebook overview. Nếu core được mở rộng sang năm khác thì phải ghi
decision_log trước, và cột "năm" trong A3/A12 mới có nghĩa.

## Cách chuẩn bị và chạy

1. Khởi động Docker Desktop.
2. Trong terminal tại thư mục DVG6, chạy docker compose up -d db, rồi make migrate
   nếu role analyst chưa được tạo hoặc ANALYST_PASSWORD vừa đổi.
3. Cài dependency cho kernel Jupyter đang dùng:

       py -m pip install -r analysis/requirements.txt

4. Đặt ANALYST_PASSWORD trong DVG6/.env. Notebook kết nối local tại localhost:5432,
   database qtdl, user analyst. Không lưu URL owner trong notebook.
5. Chạy `frontend/00_noise_detection.ipynb` để tính hai loại anomaly score. Sau đó chạy
   notebook EDA frontend/backend cần dùng; các notebook này làm việc trực tiếp với symptom
   facts, không phụ thuộc artifact sinh nhãn. Dùng Restart Kernel and Run All để chạy lại.

Nếu thiếu relation hoặc bảng rỗng, workflow báo rõ điều kiện chưa đạt. make transform
chỉ tạo những model có file SQL; không thể tự tạo bridge fact chưa được triển khai.

## Danh sách notebook

| Notebook | Mục tiêu | Bảng core chính | Đầu ra |
|---|---|---|---|
| 00_noise_detection.ipynb | Xếp hạng report bất thường bằng Hamming k-NN và rare-pattern scoring | report/symptom facts | Hai score, percentile review flags, pattern hiếm nhất, CSV và biểu đồ |
| 01_eda_overview.ipynb | Quy mô, độ đầy đủ, nhân khẩu học, xu hướng thời gian | fct_report và dimensions | CSV profile/counts, biểu đồ theo tháng |
| 02_eda_frequency.ipynb | A1: tần suất tổng của top 10 triệu chứng; tùy chọn chia theo ba hãng | symptom fact; vaccine fact khi bật chia hãng | Bảng số báo cáo duy nhất và biểu đồ cột tổng hoặc chia theo hãng |
| 02_age_sex_heatmap.ipynb | A2: top 10 triệu chứng theo nhóm tuổi × giới | report/symptom facts, age/sex dimensions | Hai bảng tỷ lệ (male, female), heatmap tách theo giới |
| 03_correlation_all_symptoms.ipynb | A3: kiểm định độc lập giữa các biến phân loại | report, symptom, vaccine, age và sex facts/dimensions | Chi-square, p đã hiệu chỉnh và Cramer's V |
| 04_clustering.ipynb | A4: phân cụm hồ sơ triệu chứng theo tuổi | report/symptom facts, age/symptom dimensions | Ma trận hồ sơ tuổi, dendrogram |
| 05_arm.ipynb | A5: luật triệu chứng đồng xuất hiện | report/symptom facts, symptom dimension | Luật với support, confidence, lift |
| 06_som.ipynb | A6: SOM trên ma trận báo cáo × triệu chứng | report/symptom facts | component planes, U-Matrix, neuron assignments và codebook |
| 07_bipartite.ipynb | A7: liên kết dị ứng/hãng với top 10 triệu chứng | allergen/vaccine/symptom facts, dimensions | CSV cạnh, hình top cạnh dị ứng |
| 08_cleaning_impact.ipynb | A8: box plot phân bố tuổi theo top 10 triệu chứng | report/symptom facts, symptom dimension | Bảng count, min, Q1, median, Q3, max và whisker; box plot tuổi theo triệu chứng |
| 09_onset_timing.ipynb | A9: onset lag từ VAX_DATE đến ONSET_DATE | report/symptom facts, symptom dimension | Box plot top 5; histogram khi chọn symptom cụ thể; CSV thống kê |
| 10_outcomes_by_symptom.ipynb | A10: cờ kết quả theo triệu chứng | report, symptom, vaccine, age facts/dimensions | Heatmap phần trăm kèm số báo cáo có cờ / mẫu số |
| 11_symptom_cooccurrence.ipynb | A11: symptom co-occurrence | report/symptom facts, symptom dimension | Count and lift heatmaps; pair metrics CSV |
| 12_symptom_by_group.ipynb | A12: top 10 symptom percentages by one selected variable | report/vaccine/symptom facts and dimensions | Heatmap with subgroup n and one selected variable; detailed CSV |

### Noise detection cho rà soát report

`00_noise_detection.ipynb` chọn triệu chứng có prevalence tối thiểu (mặc định 0,5% trên
toàn bộ `core.fct_report`, giới hạn tối đa 100 feature) rồi lấy mẫu deterministic tối đa
5.000 report để chấm điểm. Hamming k-NN đo khoảng cách trung bình tới k report gần nhất.
Rare-pattern scoring đo surprisal trung bình của các cặp triệu chứng; report chỉ có một
triệu chứng dùng surprisal theo prevalence triệu chứng đó. Hai điểm có percentile 99 làm
ngưỡng review ban đầu, không phải ngưỡng loại bỏ. Kết quả lưu tại
`analysis/reports/tables/00_noise_detection_scores.csv` và prevalence tại
`00_noise_detection_symptom_prevalence.csv`. Tạo notebook bằng
`py analysis/create_noise_detection_notebook.py`.

Các điểm phụ thuộc sample, prevalence threshold và danh sách feature. Hamming có thể bị
ảnh hưởng bởi nhiều feature vắng mặt; rare pairs có thể hiếm nhưng hợp lệ. Dùng các kết quả
để ưu tiên review và đối chiếu lineage/nguồn, không để tự động sửa hoặc loại report. Các
notebook EDA A1–A12 tiếp tục phân tích symptom trực tiếp, không phụ thuộc noise score.

    py -m pip install -r analysis/requirements.txt

Noise scores hiện là prototype để analyst review, chưa được tích hợp vào API.
`analysis/generate_notebooks.py` sinh các EDA A0–A12.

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

Run `frontend/11_symptom_cooccurrence.ipynb`; outputs are `11_symptom_cooccurrence_heatmaps.png` and `11_symptom_cooccurrence_pairs.csv`. Set `top_n` and `min_pair_reports` in the notebook to adjust the display group and minimum pair count in the CSV.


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

Đưa `pilot.json` vào thư mục `VAERS_SYMPTOM_CLUSTER_DIR` của API với tên
`<version>.json`, rồi chuyển liên kết `current.json` sang phiên bản mới.
Mặc định của dashboard là `api/.symptom_clusters/` và thư mục này được bỏ qua
khi commit hoặc build. Giữ các bản đã dùng để mở lại phạm vi cụm của hồ sơ.
Khi mốc nạp kho thay đổi, chạy lại phân cụm trước khi hiển thị kết quả mới.

### API gán báo cáo mới vào cụm

`POST /surveillance/symptom-clusters/predict` nhận danh sách thuật ngữ MedDRA
(`{"terms":["Rhinorrhoea","Cough","Nasal congestion"]}`) từ tài khoản bác sĩ
hoặc quản trị. Kết quả gồm mã phiên bản và một trong các trạng thái `assigned`,
`unassigned` hoặc `insufficient_terms`. Khi được gán, API trả mã cụm của
dashboard và điểm thành viên HDBSCAN. Điểm này mô tả mức độ thuộc cụm.
API dùng các cụm đã có và giữ nguyên kết quả đã công bố.

Dùng môi trường CUDA của mô hình để chạy worker với tệp `model.joblib`
do quá trình huấn luyện tạo ra. Worker kiểm tra phiên bản mà API yêu cầu.
Dashboard FastAPI tiếp tục dùng CPU và kết nối tới worker trong mạng riêng.

```sh
export VAERS_CLUSTER_MODEL_PATH=/path/to/trusted/model.joblib
python -m uvicorn api.cluster_worker:app --host 127.0.0.1 --port 18075
```

Đặt `VAERS_CLUSTER_WORKER_TOKEN` (ít nhất 32 ký tự) cùng giá trị cho worker
và API dashboard bằng cấu hình riêng. Đặt `VAERS_CLUSTER_WORKER_URL` về địa
chỉ worker mà API dashboard truy cập được. Ví dụ, với cả hai tiến trình
trên cùng mạng host, dùng `http://127.0.0.1:18075`. Khi chạy bằng mạng bridge,
hai dịch vụ cần kết nối được qua mạng nội bộ. Dùng cùng phiên bản cho mẫu
đã công bố và tệp `model.joblib`.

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
