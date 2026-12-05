# Chapter 2: Xây dựng luồng khai thác và Nạp dữ liệu

**Sinh viên thực hiện:** Nguyễn Duy Liêm – [20239750].

**Nhiệm vụ chính:** Xây dựng luồng tiếp nhận dữ liệu VAERS cho vai Crawl A; kiểm tra file nguồn; phát triển connector đọc ba nhóm dữ liệu báo cáo, triệu chứng và vắc xin; tích hợp lưu snapshot, nạp thử vào PostgreSQL local và theo dõi các lần nạp; chuẩn bị dữ liệu nguồn và hướng dẫn bàn giao cho các thành viên xử lý tiếp.

**Phương pháp đã sử dụng:** Tải ZIP thủ công từ nguồn chính thức; kiểm tra cấu trúc ZIP và CRC; xác thực SHA-256; đọc CSV theo luồng bằng Python; chia trang theo bản ghi hoàn chỉnh; giải mã Windows-1252; mô hình một connector cho một bảng; định danh nội dung bản ghi bằng MD5; quản lý lô bằng UUID và bảng metadata; kiểm thử bằng pytest; đối chiếu kết quả bằng SQL; đóng gói bàn giao theo quy ước GitHub Releases.

**Khó khăn và giải pháp:** Trang tải yêu cầu mã xác thực: tải thủ công và đăng ký checksum; CSV có dấu phẩy, ngoặc kép và ô nhiều dòng: dùng parser CSV thay vì tách chuỗi; dữ liệu lớn: đọc tuần tự và chia trang 1.000 bản ghi; nạp lại có thể sinh trùng: dùng hash toàn bộ bản ghi và chỉ mục duy nhất; hết RAM làm gián đoạn lô: giữ lịch sử lỗi và đối chiếu hash với lần nạp thành công; mở rộng nhiều năm: quản lý danh sách ZIP trong manifest và cho phép chọn năm.

**Kết quả đạt được:** Triển khai công cụ kiểm tra ZIP, ba connector VAERS, migration tạo ba bảng raw và tài liệu bàn giao; đăng ký sáu ZIP 2021–2026; đọc thành công toàn bộ 18 CSV; kiểm tra dữ liệu năm 2021 trên PostgreSQL local; 21 kiểm thử ingestion đạt khi chạy lại ngày 16/11/2026. Chưa xác nhận nạp PostgreSQL cho các năm 2022–2026 hoặc hoàn tất phát hành tất cả asset lên GitHub Releases.

## 2.1. Phạm vi và nhiệm vụ

### 2.1.1. Phần việc phụ trách

Chapter này trình bày công việc Crawl A đối với nguồn VAERS. Mục tiêu là đưa dữ liệu nguồn vào một quy trình có thể kiểm tra, chạy lại và truy vết, đồng thời bảo toàn giá trị gốc để nhóm xử lý dữ liệu làm việc trên cùng một đầu vào.

Đầu vào là các ZIP VAERS theo năm 2021–2026. Đầu ra gồm file gốc đã đăng ký checksum, các trang snapshot và manifest do loader tạo khi nạp live, các bảng raw phục vụ kiểm tra local, nhật ký lô và hướng dẫn tiếp nhận dữ liệu. Trong chương trình hiện tại, chế độ `live` của VAERS đọc ZIP local, không tải dữ liệu trực tiếp qua HTTP.

Phần việc thực hiện gồm kiểm tra nguồn; viết công cụ kiểm tra ZIP; xây dựng ba connector; tích hợp framework ingestion có sẵn; soạn migration; kiểm thử dữ liệu và bàn giao quy ước sử dụng. Các chức năng dùng chung như CLI, snapshot writer và loader được tái sử dụng, không phải toàn bộ đều được xây dựng mới trong chapter này.

### 2.1.2. Phần việc ngoài phạm vi

Chapter không thực hiện chuẩn hóa tuổi, giới tính, ngày tháng, tên nhà sản xuất hoặc dị ứng; không unpivot triệu chứng, lọc COVID-19 hay khử trùng lặp nghiệp vụ. Thiết kế star schema, EDA, mô hình dự báo và website thuộc các chapter khác. Nguồn openFDA và việc vận hành, tối ưu mock server thuộc Crawl B.

Theo hướng chia sẻ dữ liệu được nhóm thống nhất sau giai đoạn nạp thử, file nguồn được bàn giao qua GitHub Releases; PostgreSQL dùng chung nhận kết quả đã làm sạch do luồng xử lý tiếp theo cung cấp. Ba bảng raw trong báo cáo này là kết quả triển khai và kiểm tra trên PostgreSQL local, không phải dữ liệu đã làm sạch để đưa lên kho chung.

### 2.1.3. Liên hệ với các chapter khác

| Chapter | Nội dung phối hợp |
|---|---|
| Quản lý và thiết kế warehouse | Review migration, schema, quyền truy cập và quy ước metadata |
| Luồng dự phòng và Mock server | Nhận snapshot, dùng parser tương ứng và đối chiếu hash giữa hai đường |
| Xử lý dữ liệu | Tiếp nhận file gốc, cấu trúc cột và hướng dẫn chọn dữ liệu sau lần nạp lỗi |
| Phân tích, dự báo và Web | Sử dụng kết quả của luồng xử lý, không sử dụng trực tiếp số liệu chưa làm sạch như kết luận cuối cùng |

## 2.2. Các nguồn dữ liệu và nhận xét

### 2.2.1. Nguồn VAERS

Nguồn sử dụng là Vaccine Adverse Event Reporting System (VAERS), hệ thống do CDC và FDA đồng quản lý tại Hoa Kỳ. Trang dữ liệu: <https://vaers.hhs.gov/data/datasets.html>.

Các file tải về chứa dữ liệu báo cáo sự kiện sức khỏe sau tiêm của nhiều loại vắc xin. Phạm vi nghiên cứu COVID-19 được xác định ở bước xử lý tiếp theo; connector giữ nguyên các bản ghi trong file năm, không chỉ lấy các dòng COVID-19. Năm 2026 là dữ liệu một phần năm tại thời điểm đăng ký file, không phải số liệu cả năm.

| Nhóm CSV | Nội dung chính | Số cột nguồn đã kiểm tra |
|---|---|---:|
| `YYYYVAERSDATA.csv` | Mã báo cáo, tuổi, giới tính, ngày, tiền sử và mô tả tự do | 36 |
| `YYYYVAERSSYMPTOMS.csv` | Mã báo cáo và tối đa năm cặp triệu chứng/phiên bản thuật ngữ trên một dòng | 12 |
| `YYYYVAERSVAX.csv` | Loại, nhà sản xuất, tên vắc xin và thông tin liều | 9 |

`VAERS_ID` là trường liên hệ giữa ba nhóm, nhưng không được đặt duy nhất cho cả ba bảng: một báo cáo có thể có nhiều dòng triệu chứng hoặc vắc xin. Không giả định số dòng của ba CSV phải bằng nhau.

VAERS là dữ liệu báo cáo thụ động nên có thể thiếu giá trị, có lỗi văn bản và nhiều báo cáo liên quan cùng sự kiện. Một sự kiện được báo cáo sau tiêm không tự chứng minh quan hệ nhân quả. Dữ liệu này cũng không cung cấp đầy đủ mẫu số số liều đã tiêm để diễn giải tần suất báo cáo thành nguy cơ trong dân số.

### 2.2.2. Quản lý phiên bản file

Sáu ZIP được đăng ký trong `ingestion/sources/vaers_landing.json`, gồm năm, đường dẫn, SHA-256 và encoding. Nhật ký tại `docs/sources_landing.md` lưu thông tin đối chiếu. Cùng tên ZIP của một năm không bảo đảm cùng nội dung giữa các đợt tải, vì vậy checksum là căn cứ để xác định file thực tế.

Các ZIP mới được đặt chung thư mục `data/landing/vaers/2026-10-15/` theo lựa chọn lưu trữ. Nhãn ngày trong đường dẫn không phải bằng chứng về ngày tải thực tế của từng file; báo cáo không suy diễn ngày tải chỉ từ tên thư mục.

## 2.3. Phương pháp và kiểm tra chất lượng tích hợp

### 2.3.1. Công cụ và cấu hình

Python được dùng để đọc file, với `zipfile`, `csv`, `hashlib`, `io` và `json`. Connector kế thừa `Connector` trong `ingestion/base.py`. CLI nhận tham số qua Typer; loader có sẵn sử dụng psycopg để ghi PostgreSQL. Docker Compose cung cấp môi trường thực thi thống nhất khi nạp local. Kiểm thử dùng pytest và truy vấn SQL.

Cấu hình đọc mặc định là Windows-1252 (`cp1252`) và 1.000 bản ghi mỗi trang. Năm mặc định vẫn là 2021 để lệnh cũ không tự đổi phạm vi. Preview nhận `--year`, còn connector được gọi qua CLI ingestion nhận năm từ biến môi trường `VAERS_YEAR`.

### 2.3.2. Quy trình thực hiện

**Bước 1 — Tiếp nhận và kiểm tra ZIP.** File được tải thủ công để đáp ứng mã xác thực của trang nguồn. Công cụ `ingestion/inspect_vaers.py` kiểm tra file tồn tại, ZIP đọc được, đủ ba CSV đúng năm, header hợp lệ, CRC và SHA-256. Kiểm CRC đánh giá tính toàn vẹn lưu trữ, không đánh giá tính đúng đắn y khoa của dữ liệu.

**Bước 2 — Đăng ký file.** Mỗi ZIP được gắn với cấu hình checksum riêng. Khi bắt đầu đọc live, connector tính lại SHA-256 trên file và dừng nếu không khớp, trước khi phát ra trang dữ liệu. Cơ chế này ngăn việc dùng nhầm một bản ZIP khác với bản đã đăng ký.

**Bước 3 — Đọc CSV theo luồng.** Connector mở đúng thành phần CSV trong ZIP, không giải nén toàn bộ ra đĩa. Parser xác định ranh giới bản ghi, kể cả ô có xuống dòng. Bytes của các dòng nguồn được gom thành trang hoàn chỉnh; header được lặp ở đầu mỗi trang để trang có thể đọc độc lập. Chia trang theo số bản ghi giúp giới hạn bộ nhớ của connector; đây không phải giới hạn tuyệt đối theo số byte vì độ dài bản ghi thay đổi.

**Bước 4 — Lưu snapshot trước khi parse để nạp.** Loader nhận `RawPage`, lưu nội dung trang rồi mới gọi parser tạo dict bản ghi. Mỗi lần nạp có thư mục riêng dưới `data/raw/<source>/<ngày>/<batch_id>/`. Manifest ghi URL nguồn ZIP/thành phần CSV, checksum từng trang, content-type và kết quả hoàn tất. Snapshot CSV hiện mang đuôi `.bin` theo framework nhưng content-type vẫn ghi `text/csv; charset=cp1252`.

**Bước 5 — Parse và bảo toàn giá trị.** Parser kiểm tra header và số trường, sau đó tạo bản ghi giữ nguyên tên cột và giá trị chuỗi. Các trường trống và khoảng trắng không bị tự động sửa. Vì vậy, việc kiểm tra định dạng và đầy đủ trường được thực hiện tại ingestion, còn kiểm tra miền giá trị và chuẩn hóa nghiệp vụ được chuyển cho chapter Xử lý dữ liệu.

**Bước 6 — Nạp và theo dõi trên PostgreSQL local.** Ba connector ánh xạ tới ba bảng sau:

| Connector | Bảng đích local |
|---|---|
| `vaers_data` | `raw.vaers_data` |
| `vaers_symptoms` | `raw.vaers_symptoms` |
| `vaers_vax` | `raw.vaers_vax` |

Các cột nguồn lưu dạng `text`. Năm cột kỹ thuật gồm `_batch_id`, `_source_name`, `_ingested_at`, `_row_hash` và `_payload`. Migration bổ sung mô tả bảng/cột, khóa ngoại tới lô nạp và chỉ mục duy nhất trên hash. Không tạo bảng riêng theo năm.

Loader tính MD5 từ toàn bộ dict bản ghi được biểu diễn bằng JSON sắp khóa và dùng `ON CONFLICT (_row_hash) DO NOTHING`. Đây là cách tránh lưu lại cùng nội dung khi chạy lại, không phải phương pháp xác định hai báo cáo khác nhau có cùng sự kiện nghiệp vụ. MD5 được dùng làm khóa nội dung theo framework hiện có; SHA-256 mới là checksum dùng xác minh file nguồn.

Mỗi lần chạy tạo UUID `batch_id` và trạng thái `running`, sau đó cập nhật `success` hoặc `failed`. `meta.ingestion_batch_row` ghi hash mà từng lô đã đọc, gồm cả hash không tạo thêm dòng mới.

**Bước 7 — Bàn giao dữ liệu.** ZIP gốc được chuẩn bị theo quy ước asset `vaers__2026-10-15__YYYYVAERSData.zip` của release `landing`. File nguồn không được commit vào lịch sử Git. Người tiếp nhận sử dụng file cùng checksum để tái lập xử lý. Việc phát hành đầy đủ asset cần được kiểm tra trên GitHub riêng, không suy ra từ việc code đã push.

Luồng tổng quát gồm hai đầu ra:

```text
ZIP nguồn → kiểm toàn vẹn/checksum → đăng ký file
                                  ├→ GitHub Release → nhóm xử lý tiếp nhận
                                  └→ connector → snapshot → parser → raw local + nhật ký
```

### 2.3.3. Cách đánh giá kết quả

| Nội dung kiểm tra | Bằng chứng/tiêu chí |
|---|---|
| File đầu vào | Đủ ba CSV đúng năm; CRC đạt; SHA-256 khớp đăng ký |
| Cấu trúc | Header đúng tên và thứ tự; mỗi bản ghi đủ số cột |
| Bảo toàn nội dung | Test ô nhiều dòng, dấu phẩy, ngoặc kép, ký tự Windows-1252 và khoảng trắng |
| Chạy lại | Không thêm dòng có hash đã tồn tại; nhật ký vẫn ghi nhận đã đọc |
| Tính đầy đủ | So số bản ghi parser đọc với `rows_fetched`; đánh giá chênh lệch với số dòng raw |
| Khả năng phục hồi | Đối chiếu hash của raw với các lô thành công cùng nguồn |
| Giao tiếp mock | Test parser HTML bảo toàn giá trị và hash; kiểm tra full HTTP mock là phần phối hợp riêng |
| Hỗ trợ năm | Chọn đúng đường dẫn/checksum; báo lỗi năm chưa đăng ký; giữ tương thích manifest cũ |

## 2.4. Khó khăn và giải pháp

### 2.4.1. Truy cập nguồn và cấu trúc CSV

Trang tải có mã xác thực nên không xây dựng script vượt cơ chế này. Giải pháp là tải thủ công, giữ ZIP nguyên trạng và dùng checksum cho các lần chạy sau. Các ô văn bản có dấu phẩy, ngoặc kép, ký tự ngoài UTF-8 và xuống dòng khiến cách tách chuỗi đơn giản không phù hợp. Giải pháp là đọc bằng parser CSV, khai báo encoding rõ ràng và dừng khi cấu trúc sai thay vì âm thầm bỏ dữ liệu.

### 2.4.2. Hết RAM và ảnh hưởng của mock server

Trong thử nghiệm dữ liệu lớn, hệ thống gặp lỗi không cấp phát được bộ nhớ; mock server có cơ chế đọc toàn bộ snapshot vào danh sách trong RAM. Khi dịch vụ này không khỏe, Compose có thể chặn lệnh ETL dù đọc ZIP live không cần mock. Biện pháp tạm thời là dừng mock và chạy ETL với `--no-deps` khi PostgreSQL đã hoạt động. Healthcheck được điều chỉnh chỉ đọc metadata để tránh kích hoạt việc nạp toàn bộ snapshot.

Sửa healthcheck không đồng nghĩa mock đã xử lý được dữ liệu lớn. Việc chuyển mock sang đọc từng trang, giới hạn cache và đo bộ nhớ thuộc phạm vi Crawl B và chưa được coi là kết quả hoàn tất của chapter này.

### 2.4.3. Phục hồi sau lô lỗi

Loader commit theo khối nên lô thất bại có thể đã ghi dữ liệu vào raw. Khi chạy lại, lô mới đọc đủ nhưng các hash đã tồn tại không được chèn thêm; `_batch_id` của dòng cũ vẫn trỏ về lô lỗi. Chỉ lọc trạng thái lô đầu tiên sẽ bỏ sót dữ liệu hợp lệ.

Kết quả SQL do sinh viên cung cấp cho thấy SYMPTOMS có 874.900 dòng thuộc lô gốc `failed` và 155.301 dòng thuộc lô gốc `success`. Truy vấn kiểm tra các hash đã xuất hiện trong lô thành công cùng nguồn xác nhận đủ 1.030.201 dòng. Không cần đổi trạng thái lịch sử hoặc xóa/nạp lại bảng để che lỗi.

Yêu cầu bàn giao cho Transform là dùng điều kiện tồn tại hash trong một lô thành công của cùng nguồn:

```sql
SELECT r.*
FROM raw.vaers_symptoms r
WHERE EXISTS (
    SELECT 1
    FROM meta.ingestion_batch_row br
    JOIN meta.ingestion_batch b ON b.batch_id = br.batch_id
    WHERE br.row_hash = r._row_hash
      AND b.source_name = r._source_name
      AND b.status = 'success'
);
```

Đây là hướng dẫn chọn dữ liệu sau phục hồi; chưa phải bằng chứng staging VAERS đã triển khai điều kiện này. Xác nhận lô thành công cũng không thay thế kiểm tra chất lượng nghiệp vụ.

## 2.5. Kết quả đạt được, đánh giá và giới hạn

### 2.5.1. Sản phẩm cụ thể

| Sản phẩm | Vị trí |
|---|---|
| Công cụ kiểm tra ZIP, header, CRC và SHA-256 | `ingestion/inspect_vaers.py` |
| Ba connector đọc VAERS theo năm | `ingestion/sources/vaers.py` |
| Cấu hình sáu ZIP và checksum | `ingestion/sources/vaers_landing.json` |
| Đăng ký connector với CLI chung | `ingestion/registry.py` |
| Migration ba bảng raw local | `db/migrations/006_vaers_raw_tables.sql` |
| Test parser, hash, checksum, chọn năm | `ingestion/tests/test_vaers.py` |
| Nhật ký nguồn và hướng dẫn vận hành | `docs/sources_landing.md`, `docs/vaers_ingestion.md` |

### 2.5.2. Số liệu kiểm tra

Bảng dưới là số bản ghi nguồn đã được parser đọc trong các lần kiểm tra toàn bộ ZIP, trước lọc COVID-19 và trước chống lưu lại bản ghi giống hệt nhau:

| Năm ZIP | DATA | SYMPTOMS | VAX |
|---|---:|---:|---:|
| 2021 | 768.704 | 1.030.201 | 813.432 |
| 2022 | 251.978 | 337.679 | 289.247 |
| 2023 | 108.358 | 139.910 | 131.160 |
| 2024 | 52.888 | 65.334 | 68.648 |
| 2025 | 40.804 | 49.042 | 54.116 |
| 2026 | 18.292 | 21.678 | 24.864 |

Đối với năm 2021, ảnh kết quả truy vấn PostgreSQL do sinh viên cung cấp ghi nhận:

| Bảng raw local | Số dòng lưu |
|---|---:|
| `raw.vaers_data` | 768.704 |
| `raw.vaers_symptoms` | 1.030.201 |
| `raw.vaers_vax` | 811.756 |

VAX có ít hơn CSV 1.676 dòng, phù hợp với cơ chế unique hash; chưa xem chênh lệch này là số báo cáo trùng nghiệp vụ. Log lần nạp lại VAX ghi `success`, `fetched=813432`, `new_rows=0`, cho thấy cùng file không tạo thêm bản ghi raw. Với SYMPTOMS, truy vấn xác nhận đủ hash trong lô thành công đã giải thích việc dữ liệu vẫn gắn lô lỗi ban đầu.

Ngày 16/11/2026, chạy lại `python -m pytest ingestion/tests -q` cho kết quả **21 passed**. Đây là số test của toàn bộ thư mục ingestion, bao gồm nguồn demo và VAERS, không phải 21 test chỉ riêng VAERS. Không suy diễn kết quả unit test thành việc toàn bộ pipeline production hoặc CI đã đạt.

### 2.5.3. Giới hạn và công việc tiếp nối

- Chưa có bằng chứng nạp đầy đủ các năm 2022–2026 vào PostgreSQL; số liệu của các năm này là kết quả đọc file.
- Chưa xác nhận đầy đủ các asset trên GitHub Releases trong báo cáo này. Cần bổ sung link release và kiểm tra checksum sau tải trước khi chốt nghiệm thu bàn giao.
- Raw chưa có cột riêng cho năm ZIP. Năm được truy vết qua URL của trang snapshot; `_ingested_at` là thời điểm nạp, không phải năm báo cáo hoặc ngày tiêm.
- Một lần chạy xử lý một năm; ba connector có ba lô độc lập, không có transaction chung cho cả ZIP. Mock hiện chọn snapshot mới nhất từng connector, chưa gộp toàn bộ năm.
- Hướng dẫn chọn dữ liệu sau lô lỗi đã được ghi lại; việc triển khai và kiểm tra điều kiện đó trong staging thuộc chapter Xử lý dữ liệu.
- Khả năng mock phát lại toàn bộ dữ liệu với bộ nhớ giới hạn chưa được xác minh. Chưa có phép đo RAM hoặc benchmark để công bố ngưỡng dữ liệu tối đa.
- Kiểm thử ingestion không chứng minh dữ liệu nguồn không thiếu, không thiên lệch hoặc không sai nghiệp vụ. Các kiểm tra miền giá trị, tính hợp lệ tuổi/ngày, chuẩn hóa và đánh giá tác động làm sạch cần được tiếp tục ở chapter xử lý.

## 2.6. Tài liệu và bằng chứng đối chiếu

1. VAERS Data Sets: <https://vaers.hhs.gov/data/datasets.html>.
2. `docs/vaers_ingestion.md`: hướng dẫn vận hành, phục hồi và bàn giao.
3. `docs/sources_landing.md` và `ingestion/sources/vaers_landing.json`: danh sách file và checksum.
4. `ingestion/sources/vaers.py`, `ingestion/loader.py`: code connector và cơ chế nạp dùng chung.
5. `ingestion/tests/test_vaers.py`: các trường hợp kiểm thử.
6. Ảnh truy vấn PostgreSQL và log chạy do sinh viên cung cấp ngày 16/10/2026; kết quả pytest chạy lại ngày 16/11/2026.

*Ghi chú biên tập: số chapter được đặt là 2 theo thứ tự các chapter thực chất trong đề cương, vì kiểm tra chất lượng được tích hợp vào các chapter dữ liệu. Có thể đổi số theo bản báo cáo chung. Cần điền MSSV và đính kèm ảnh SQL/log vào bản báo cáo tổng hợp; không xem các ảnh lịch sử là kiểm tra trạng thái database tại ngày viết báo cáo.*
