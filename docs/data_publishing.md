# Module Công bố dữ liệu

## Luồng phát hành

1. Chạy ingestion, transform và `make quality` trên warehouse local.
2. Đặt `SHARED_DATABASE_URL` trong `.env` tới PostgreSQL dùng để phục vụ dashboard bác sĩ.
3. Chạy `make migrate` để tạo `meta.dataset_release` và cấp quyền API cần cho sổ phiên bản.
4. Chạy `make dashboard`, đăng nhập bằng vai trò quản trị dữ liệu, rồi mở **Công bố dữ liệu**.
5. Chọn **Phát hành phiên bản mới**. API gọi lại `scripts.publish`, vốn có quality gate: quality run phải tồn tại, không có check mức lỗi thất bại và phải mới hơn ingestion gần nhất.
6. Khi publish thành công, trang giữ phiên bản mới ở trạng thái **Đã xuất** và chuyển bản đang xuất trước đó thành **Lỗi thời**. Nếu có lỗi, bản ghi release tạm được xóa và trạng thái bản trước được khôi phục.
7. Có thể thu hồi bản đang xuất bằng nút **Thu hồi**. Trạng thái thu hồi được đồng bộ lên kho dùng chung; API `/doctor` ngừng trả dữ liệu khi đã có lịch sử release nhưng không còn bản nào đang xuất.

Danh mục phiên bản lưu tên phiên bản, số bản ghi trong `analytics.mart_report`, quality run làm căn cứ, phần trăm quality, thời điểm và trạng thái. Version có dạng `vYYYY.MM.DD.<mã ngắn>`.

## Định nghĩa Quality hiện tại

Quality trên trang hiện là **tỷ lệ check đạt** của quality run gần nhất: `số check đạt / tổng số check × 100`. Các check được tính ngang trọng số. Cổng phát hành chặn check mức `error`; check `warning` chưa đạt vẫn được hiển thị và không tự chặn.

> Theo định nghĩa sản phẩm mong muốn, Quality là phần trăm bản ghi đồng thời đạt mọi kiểm tra. Cơ chế hiện tại chỉ lưu kết quả tổng hợp của từng check vào `meta.quality_run`, không lưu report key vi phạm cho từng check. Vì vậy không thể suy ra chính xác giao của các tập bản ghi đạt từ metadata hiện có. Muốn dùng định nghĩa theo bản ghi, cần đổi quality runner và các rule để lưu số bản ghi được xét/vi phạm hoặc tập khóa vi phạm theo `run_id`; khi đó không được dùng tỷ lệ check đạt làm thay thế.

## Phạm vi

Release là bản sao các schema `core`, `analytics`, `meta` được `scripts.publish` gửi sang kho dùng chung. Đây là quy trình thay toàn bộ schema như hiện tại, không phải lưu một bản snapshot vật lý độc lập cho mỗi phiên bản. Trạng thái release là lịch sử và cổng phục vụ; thu hồi khóa API bác sĩ sau khi đã có release, nhưng không xóa dữ liệu khỏi PostgreSQL.
