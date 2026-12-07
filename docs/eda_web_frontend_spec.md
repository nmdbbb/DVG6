# Đặc tả frontend EDA theo thời gian

## Mục tiêu

Tài liệu này giúp nhóm web xác định rõ mỗi EDA cần vẽ gì, so sánh hai kỳ ra sao, khi nào phát cảnh báo distribution shift và người xem có thể lần từ thay đổi về các báo cáo/batch liên quan như thế nào.

Giao diện ưu tiên dễ đọc và nhất quán. Không cần dashboard nhiều lớp hiệu ứng, biểu đồ 3D hay một trang lineage riêng để bắt đầu. Mỗi EDA có thể là một trang hoặc một mục trong trang **Phân tích**. Nội dung luôn là thống kê của báo cáo VAERS; không diễn giải thành tỷ lệ mắc, nguy cơ trên người tiêm, nguyên nhân y khoa hoặc chẩn đoán.

## Layout dùng chung

Giữ cùng một cấu trúc đơn giản cho mọi EDA:

```text
[EDA đang xem]                         [Dữ liệu tính đến: ngày / snapshot]
[Kỳ hiện tại: ...] [Kỳ đối chiếu: ...] [Bộ lọc chung nếu EDA hỗ trợ]

[Cảnh báo shift: Bình thường / Cần xem xét / Chưa đủ dữ liệu]
[Baseline n] [Current n] [Delta chính] [Shift vượt ngưỡng?]

[Biểu đồ thể hiện dữ liệu quan sát được]

[Chi tiết thay đổi ▾]
  [Metric | baseline | current | delta | ngưỡng/cảnh báo]
  [Report đóng góp ▾] -> [Source row/batch/field nếu nối lineage được]
```

1. **Đầu trang:** tên EDA, thời điểm dữ liệu `as_of`/snapshot, nguồn và trạng thái quality của snapshot đang dùng.
2. **Chọn kỳ:** ngày bắt đầu/kết thúc cho current và baseline. Mặc định so sánh hai kỳ liền trước có cùng độ dài. Cho phép chọn cùng kỳ năm trước nếu dữ liệu đủ. Luôn hiện đầy đủ hai khoảng ngày; đánh dấu kỳ chưa khép kín.
3. **Cảnh báo:** một dải trạng thái nhỏ, không lấn át biểu đồ. Nêu metric, baseline/current, cỡ mẫu, ngưỡng và lý do nếu chưa đủ mẫu. Cảnh báo là read-only.
4. **Biểu đồ:** vẽ count/rate/distribution thực tế. Không lấy PSI làm chiều cao cột hay làm dữ liệu heatmap. PSI/KS/Wasserstein chỉ nằm trong trạng thái/cụ thể cảnh báo.
5. **Chi tiết thay đổi:** ban đầu thu gọn. Mở ra để xem giá trị và denominator hai kỳ, report contributors, rồi source lineage. Bảng phải có phân trang/giới hạn và không tải toàn bộ report IDs cùng lúc.

Các bộ lọc ảnh hưởng đến cả hai kỳ như nhau. Khi thay symptom, manufacturer, nhóm tuổi, giới hoặc outcome, cần tính lại baseline/current với cùng bộ lọc và cập nhật `n`/mẫu số. Giá trị UNKNOWN được giữ như một nhóm riêng khi EDA cho phép.

## EDA frontend và biểu đồ cần làm

| EDA | Câu hỏi người xem | Biểu đồ chính và cách so sánh kỳ | Warning shift và drill-down |
|---|---|---|---|
| **A0 Tổng quan** (`doctor/A00_tong_quan`) | Cơ cấu báo cáo theo tuổi, giới và hãng thay đổi thế nào? | Diverging bar quanh 0 cho delta tỷ trọng theo từng category: `current share − baseline share` (điểm phần trăm). Bên cạnh/ở đầu trang để tổng số báo cáo hai kỳ làm bối cảnh. | PSI riêng cho phân phối tuổi, giới, hãng; hiển thị trạng thái, ngưỡng và n của hai kỳ. Drill-down tới report thuộc category thay đổi nhiều nhất và các VAERSDATA/VAERSVAX source rows khớp được.
| **A1 Tần suất** (`doctor/A01_so_bao_cao_theo_bien_co`) | Báo cáo có các triệu chứng được chọn xuất hiện bao nhiêu? | Hai biểu đồ đơn giản: bar ngang tần suất kỳ hiện tại, có thể chia đoạn theo Pfizer/Moderna/Janssen; và diverging bar cho `current distinct reports − baseline distinct reports` theo symptom. Khi chia hãng, denominator là report–manufacturer; một report có thể thuộc nhiều hãng. | PSI cho phân phối nhị phân có/không symptom trên toàn bộ report mỗi kỳ; hãng chỉ chia đoạn biểu đồ tần suất kỳ hiện tại, không phải filter của PSI hiện tại. Drill-down các report làm thay đổi count/rate symptom; nối VAERSDATA, VAERSSYMPTOMS và VAERSVAX nếu có lineage.
| **A9 Onset timing** (`doctor/A09_thoi_gian_khoi_phat`) | Phân bố số ngày từ tiêm đến ngày khởi phát ghi trong report có đổi không? | Một hàng mỗi symptom; histogram baseline/current chồng màu, cùng bins và chuẩn hóa phần trăm riêng trong từng kỳ. X-axis là ngày onset delay; hiển thị `n` cho mỗi histogram. | PSI trên các khoảng onset delay của từng symptom để kích hoạt warning; có thể hiển thị median và delta median như ngữ cảnh. Drill-down report có symptom trong hai kỳ và ngày tiêm/ngày onset dùng để tính. **Onset là cấp report, không phải ngày riêng của từng symptom.**
| **A10 Outcomes** (`doctor/A10_ket_cuc`) | Trong report có symptom chọn, phân bố cờ outcome đổi ra sao? | Mỗi outcome là một hàng histogram nhị phân (không có cờ/có cờ), baseline/current chồng màu; tỷ lệ tính trên report có symptom. Có thể giữ heatmap frontend hiện có nếu cần xem nhiều symptom, nhưng khi so kỳ cần ghi rõ mẫu số của từng ô. | PSI cho phân phối cờ theo outcome; n là report có symptom của mỗi kỳ. Drill-down các report góp vào numerator (cờ Y) và denominator, có thể tách report mới/cập nhật. Cờ VAERS chưa phải kết quả xác minh độc lập.
| **A11 Đồng xuất hiện** (`doctor/A11_cap_trieu_chung`) | Cặp symptom nào cùng xuất hiện trong report thay đổi? | Diverging bar cho delta support của các cặp thay đổi lớn nhất; có thể giữ heatmap count/lift làm cách khám phá cặp, nhưng không dùng heatmap làm cảnh báo shift. Support = report chứa cả A và B / toàn bộ report trong kỳ. | PSI cho biến nhị phân “có cả A và B / không có cả cặp” trên cùng quần thể kỳ. Drill-down report chứa cả cặp, và nếu hữu ích report có một triệu chứng nhưng không có triệu chứng còn lại để xem đổi ở phía nào.
| **A12 Theo một biến nhóm** (`doctor/A12_ty_trong_theo_nhom`) | Tỷ lệ report có từng symptom phân bố ra sao giữa các category của một biến? | Người xem chọn một biến: product, manufacturer, dose, age group, sex hoặc report year. Mỗi symptom (top 10) có histogram baseline/current chồng màu của `P(symptom | group category)` qua các category; bảng chi tiết giữ tỷ lệ và n từng category. | PSI trên vector conditional-rate đã chuẩn hóa cho từng symptom. Drill-down category có thay đổi lớn nhất tới report chứa symptom trong category đó; hiện cả tử số/mẫu số. Các report nhiều vaccine có thể thuộc nhiều category sản phẩm/hãng.

Phần so sánh hai kỳ (trước đây là các notebook `prototype/*_shift.ipynb`) nay nằm ở mục "So với kỳ trước" của `analysis/notebooks/doctor/A00`, `A01`, `A09`–`A12`, đọc dữ liệu qua `analysis/shift_data.py`. Trang EDA quản trị dùng bản rút gọn và dạng biểu đồ riêng (đường liền theo tháng, tháp, cột chồng 100%, slope, đồ thị mạng, dumbbell), tái lập trong `analysis/notebooks/admin_eda/`.

`data_processing/00_nhieu_va_do_nhay.ipynb` là luồng rà soát report bất thường riêng, không phải EDA so sánh hai kỳ và không phát distribution-shift warning. Trên web, đặt nó trong **Xử lý dữ liệu/Đánh giá chất lượng** như danh sách report gợi ý rà soát; không gộp score noise vào quality score và không tự loại report.

## Hợp đồng cảnh báo distribution shift

- Phát cảnh báo theo **phân phối**, không chỉ vì tổng count tăng/giảm. Delta count/tỷ lệ vẫn cần để người xem hiểu thay đổi quan sát được.
- Với mỗi cảnh báo, lưu/hiện ít nhất: `metric_id`, bộ lọc, baseline/current start/end, `baseline_n`, `current_n`, mẫu số, shift method, statistic, threshold, minimum sample rule, trạng thái quality, `as_of`/snapshot IDs, phiên bản metric/rule và trạng thái warning.
- Trạng thái đơn giản: **Chưa đủ dữ liệu**, **Không vượt ngưỡng**, **Cần xem xét**; về sau có thể lưu vòng đời `new`, `ongoing`, `resolved`.
- Chỉ chạy cảnh báo khi ingestion, transform và quality của dữ liệu hiện tại hoàn tất. Nếu baseline/current không tương đương, kỳ chưa đầy đủ, thiếu denominator hoặc mẫu quá nhỏ thì không phát cảnh báo shift; nói rõ lý do.
- Các PSI threshold/minimum sample hiện dùng chỉ minh họa. Trước production cần hiệu chỉnh theo snapshot lịch sử, kiểm tra false positive, version hóa và đặt ngưỡng riêng theo EDA/metric. Không dùng mặc định 0,12 hay n=200 như ngưỡng đã được kiểm định.
- Mỗi lần kiểm tra nhiều symptom/cặp/category phải tính đến multiple comparisons; không trình bày mọi cờ riêng lẻ như kết luận chắc chắn.

## Hợp đồng report trace và giới hạn hiện tại

Khi người xem mở **Chi tiết thay đổi**, cung cấp:

- metric/category/symptom đang chọn và giá trị đóng góp ở baseline/current;
- report key, ngày nhận report, symptom/product/group liên quan, loại đóng góp (tăng/giảm numerator, denominator, membership hoặc giá trị nguồn đổi);
- source connector/table, source row key/hash, snapshot/batch, lần đầu/lần cuối thấy và field thay đổi nếu lineage có;
- transform/quality run và version quy tắc đã tạo snapshot dùng để tính EDA.

Notebook so sánh kỳ có phần contributors cấp report và thử nối report ID với `analytics.v_vaers_snapshot_changes`. Danh sách source revision là **lineage hỗ trợ đối chiếu**, không phải phép cộng giải thích đầy đủ delta: hai kỳ so sánh là cohort theo `recvdate`, còn source revision so hai ZIP snapshot. Không khẳng định một source revision cụ thể đã gây ra toàn bộ delta nếu chưa đối soát được.

Để production giải thích được chính xác “báo cáo nào làm metric đổi”, backend cần lưu snapshot metric có version/as-of/filter/denominator; lưu membership/giá trị metric theo report giữa hai lần publish; và ghi nhận report thêm, sửa, gỡ hoặc được phân loại lại bởi transform. API trả contributors phân trang, nối được source lineage và giới hạn quyền xem report ID. Cho đến khi có đủ phần đó, UI phải ghi **“report liên quan trong hai kỳ; lineage nguồn chưa đối soát đầy đủ”** thay vì **“nguyên nhân thay đổi”**.

## Giao kèo API tối thiểu cho nhóm web

Mỗi EDA cần một response tổng hợp gọn, ví dụ:

```json
{
  "data": {
    "metric_id": "a9.onset_delay_by_symptom",
    "as_of": "2026-12-06T00:00:00Z",
    "baseline": {"start": "2026-07-01", "end": "2026-09-30", "n": 1200},
    "current": {"start": "2026-10-01", "end": "2026-12-31", "n": 900, "complete": false},
    "series": [],
    "warnings": [],
    "lineage_available": true
  },
  "meta": {"source": "analytics", "quality_status": "passed", "analysis_version": "v1"}
}
```

`series` mang giá trị đã quan sát để vẽ (category/count/share hoặc histogram bins); `warnings` mang method/statistic/threshold/n/trạng thái; API contributors riêng nhận `metric_id`, `category`, `window`, filter và cursor/page size. Không gửi toàn bộ hồ sơ trong response đầu tiên. Nếu lineage chưa có, `lineage_available=false` và giao diện vẫn render chart/cảnh báo với thông báo giới hạn.

## Thứ tự triển khai gọn

1. Dùng response mock tĩnh để dựng shared period selector, warning strip, chart panel và disclosure “Chi tiết thay đổi”.
2. Nối A0/A1 trước để chốt cách hiển thị delta, denominator và drill-down; sau đó A9/A10/A11/A12 theo bảng mapping.
3. Thay mock bằng endpoint analytics; kiểm tra cùng filter áp dụng cho cả hai kỳ và sample size luôn hiển thị.
4. Chỉ bật warning production sau khi threshold đã hiệu chỉnh và quality gate/metric snapshots có lịch sử ổn định.
5. Bật source lineage sâu khi backend đã phân giải được contributor/report về source row, batch và phiên bản transform; không để UI suy diễn lineage từ hai danh sách rời nhau.

## Cách đọc kết quả

VAERS là hệ thống báo cáo tự nguyện, không có denominator liều tiêm trong các biểu đồ này. Mọi tỷ lệ là tỷ lệ **trong reports theo bộ lọc đã chọn**. Report có thể chứa nhiều triệu chứng và nhiều vaccine, vì vậy khi phân nhóm multi-valued, các nhóm có thể chồng lấp. Report contributors chỉ giải thích thành phần dữ liệu/thống kê, không chứng minh triệu chứng do vaccine gây ra.
