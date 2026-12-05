# Rà soát noise trong module Xử lý dữ liệu

## Vị trí và vai trò

Trang **Xử lý dữ liệu** chạy dbt và bộ quality checks như trước. Sau phần đánh giá quality có vùng **Rà soát hồ sơ bất thường** để quản trị viên tìm các báo cáo có cấu hình triệu chứng khác thường.

Noise detection là tín hiệu hỗ trợ rà soát, không phải một quality check đã xác nhận. Một hồ sơ bị gắn cờ không tự động bị sửa, xóa, loại khỏi dữ liệu, hoặc làm giảm điểm quality. Quản trị viên có thể đối chiếu mã báo cáo với nguồn và quy tắc làm sạch trước khi quyết định xử lý.

## Cách chạy

1. Hoàn tất ingestion.
2. Vào **Xử lý dữ liệu**, bấm **Chuyển đổi và đánh giá chất lượng** và đợi các tầng hoàn tất.
3. Trong vùng **Rà soát hồ sơ bất thường**, bấm **Chạy rà soát noise**.
4. Xem biểu đồ phân tán: trục ngang là khoảng cách Hamming k-NN, trục dọc là điểm hiếm mẫu. Điểm đỏ là báo cáo vượt ngưỡng ở ít nhất một phương pháp; điểm xanh chưa bị gắn cờ.
5. Nhấn một điểm để mở mã báo cáo, hai điểm số, trạng thái từng phương pháp và tổ hợp triệu chứng hiếm nhất. Web chỉ gọi API chi tiết sau thao tác này để lấy ngày nhận và danh sách triệu chứng, hiển thị ngay dưới biểu đồ.

API từ chối bắt đầu khi transform hoặc ingestion đang chạy. Kết quả được giữ trong bộ nhớ của tiến trình API; khởi động lại API sẽ xóa trạng thái/kết quả gần nhất. Đây là bản rà soát tương tác, chưa phải lịch sử audit bền vững.

## Dữ liệu và phương pháp

- Đọc `analytics.mart_report` và `analytics.mart_report_symptom`, không truy vấn raw/core trực tiếp. API dùng quyền đọc analytics hiện có.
- Lấy mẫu báo cáo xác định bằng thứ tự băm `report_key`, nên cùng dữ liệu và cấu hình sẽ lấy cùng một mẫu.
- Chọn tối đa 100 triệu chứng theo prevalence toàn kho; mặc định yêu cầu prevalence ít nhất 0,5%.
- Tính khoảng cách Hamming trung bình tới 10 láng giềng gần nhất. Điểm cao biểu thị hồ sơ có vector triệu chứng ít giống các hồ sơ lân cận.
- Tính điểm hiếm dựa trên surprisal của các triệu chứng/cặp triệu chứng trong mẫu. Điểm cao biểu thị mẫu triệu chứng ít gặp trong chính mẫu đó.
- Mỗi phương pháp đánh dấu nhóm top 1% điểm cao nhất. Biểu đồ hiển thị toàn bộ hồ sơ trong mẫu; chi tiết chỉ mở khi người xem chọn một điểm.
- Biểu đồ đặt hai điểm số vào mặt phẳng 2D để so sánh; điểm được chọn không làm thay đổi kết quả hay trạng thái báo cáo. Trục điểm số không phải tọa độ PCA và không biểu diễn khoảng cách 2D gốc giữa mọi hồ sơ.

Các ngưỡng này là cấu hình khởi đầu để rà soát; chúng không phải ngưỡng lâm sàng. Mẫu không đại diện cho xác suất biến cố trong dân số. Mã báo cáo chỉ phục vụ truy vết nội bộ và nên tuân theo chính sách truy cập dữ liệu của môi trường triển khai.

## Chạy lại sau khi thêm phụ thuộc

Image Python dùng chung cần `numpy`, `pandas` và `scikit-learn` (được khai báo trong `pyproject.toml`). Sau khi cập nhật code, build lại service API, ví dụ:

```powershell
docker compose build api
docker compose up -d api web
```

Nếu service `etl` cũng dùng image cũ và cần chạy notebook hoặc ingestion có liên quan, build image đó theo quy trình thông thường của dự án.
