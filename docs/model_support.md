# Mô hình hỗ trợ (quản trị)

Menu quản trị có hai mục lớn:

- **Nạp và Xử lý dữ liệu** gồm các trang cũ.
- **Mô hình hỗ trợ** gồm ba trang:

| Trang | Việc |
|---|---|
| EDA mô hình (`/models/eda`) | So dữ liệu mới trong kho với dữ liệu train của bản đang công bố, kèm cảnh báo cần train lại |
| Train lại (`/models/train`) | Chọn mô hình và khoảng ngày nhận. API xuất dữ liệu, worker train ra **ứng viên** |
| Công bố mô hình (`/models/publish`) | Xem metric và EDA tĩnh của từng phiên bản, rồi công bố cho bác sĩ |

## Lưu trữ

`models/<uc8|clusters>/` chứa các tệp sau:

- `<version>.joblib`: trọng số.
- `<version>.meta.json`: khoảng train, số báo cáo và metric.
- `<version>.json`: kết quả gán cụm. Chỉ có ở mô hình phân cụm.
- `PUBLISHED`: phiên bản đang phục vụ bác sĩ.
- `history.jsonl`: lịch sử công bố.

Train xong, bản mới chỉ là ứng viên. Khi công bố, trang bác sĩ đổi sang bản đó ngay ở lần tải tiếp theo.

**EDA tĩnh** là ảnh chụp tập train và được đóng gói cùng trọng số:

- UC8 lưu trong khóa `density` của `.joblib`: KDE từng trường theo kết cục và tỷ lệ nhóm.
- Phân cụm lưu các cụm, thuật ngữ và bản đồ UMAP trong `<version>.json`, cùng phân phối thuật ngữ trong `.meta.json`.

Job train ghi vào `models/jobs/<id>/`, gồm dữ liệu xuất, `job.json` và log. Thư mục này không commit.

## Train

- **UC8** chạy trên `uc8_worker` bằng CPU (`analysis/uc8_retrain.py`):
  - Nhãn là 4 cờ trong kho: nhập viện, đe dọa tính mạng, khuyết tật, tử vong.
  - Dữ liệu chia theo ngày: 60% train, 20% validation (dùng để chọn ngưỡng F1), 20% test.
  - Cần ít nhất 500 báo cáo, và mỗi tập phải có cả hai nhãn.
- **Phân cụm** chạy trên `cluster_worker` bằng GPU (cuML), dùng `analysis/symptom_clusters.py` với mẫu tối đa 25.000 báo cáo.
  - Mẫu nhỏ được tự giảm `min_cluster_size` và ngưỡng tần suất thuật ngữ.
  - Bật worker bằng lệnh:

  ```sh
  docker compose --profile gpu up -d cluster_worker   # cần VAERS_CLUSTER_WORKER_TOKEN trong .env
  ```

## Cảnh báo lệch phân phối

**UC8** cảnh báo dựa trên lệch của P(cờ nghiêm trọng | các trường).

- Mô hình logistic là ước lượng P(cờ | trường) trên tập train. Mỗi nhóm của mỗi trường có một biến giả, nên trên tập
  train tỷ lệ thực tế của từng nhóm bằng đúng trung bình điểm mô hình của nhóm đó.
- Trên dữ liệu mới, mỗi nhóm so **tỷ lệ thực tế** với **tỷ lệ mô hình kỳ vọng** (trung bình điểm):
  - Kiểm định chi-bình phương trên các nhóm, với phương sai Σp(1−p).
  - Mức lệch là trung bình |thực tế − kỳ vọng| có trọng số theo số báo cáo, tính bằng điểm %.
- Một trường được xếp mức:
  - **Cần train lại** khi p < 0,01 và mức lệch ≥ 5 điểm %.
  - **Cần theo dõi** khi p < 0,05 và mức lệch ≥ 2 điểm %.
- Toàn bộ dữ liệu mới cũng được so sánh như vậy: tỷ lệ thực tế với tỷ lệ kỳ vọng.

Trang EDA mô hình vẽ các biểu đồ sau:

- Theo tháng: đường tỷ lệ thực tế, đường tỷ lệ kỳ vọng, và cột mức lệch lớn nhất (màu theo mức cảnh báo).
- P(cờ | trường) cho từng trường: chấm rỗng là kỳ vọng, chấm đặc là thực tế. Đoạn nối màu đỏ khi |z| ≥ 2,58.
- Phân phối đầu vào (thu gọn, chỉ để tham khảo, không tạo cảnh báo): PSI từng trường, và KDE train so với dữ liệu mới.

**Phân cụm** dùng PSI trên phân phối thuật ngữ:

- dưới 0,1: ổn định;
- từ 0,1 đến 0,25: theo dõi;
- từ 0,25 trở lên: train lại.

Ngoài ra, cảnh báo cũng bật khi tỷ lệ báo cáo thiếu thuật ngữ (không gán được cụm) tăng từ 10 điểm % trở lên.

Lưu ý với gói UC8 gốc `dffb1e32…`: nhãn train dùng 6 cờ, còn kho chỉ có 4 cờ. Vì vậy so với kho, tỷ lệ thực tế có xu
hướng thấp hơn kỳ vọng. Các bản train lại từ kho dùng cùng 4 cờ nên không bị lệch kiểu này.
