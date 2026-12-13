# SE363 · Phân tích đám đông đa camera tại quảng trường

Hệ thống hiện phát lại 7 video Plaza theo timeline chung, phát hiện người bằng YOLO11n,
theo dõi bằng ByteTrack và đo số người trong vùng cùng lưu lượng qua vạch.
Bản hiện tại xử lý lần lượt từng camera. Mục tiêu GD3 là xử lý đồng thời qua Kafka và Spark.

**Đang làm GD1** · Đã có nhãn AI sơ bộ cho 210 ảnh và 21 clip. Cần kiểm tra độc lập trước khi đánh giá. Có thể bắt đầu **GD2.1** song song
bằng cách tách YOLO dùng chung cho dòng lệnh và API.

## Bắt đầu

| Nhu cầu | Tài liệu |
|---|---|
| Cài môi trường, chạy thử, xem CSV và đánh giá MOT20 | [Chạy dự án trên Windows](docs/chay-du-an.md) |
| Đếm người trên ảnh, ghi lượt qua vạch đỏ và vàng | [Gán nhãn bằng Streamlit](docs/gan-nhan.md) |
| Tra sơ đồ 7 camera, timeline và cách vẽ zone/line | [Camera và vùng đếm](docs/camera.md) |
| Xem kiến trúc, đầu ra và cách kiểm tra từng giai đoạn | [Triển khai và nghiệm thu](docs/trien-khai.md) |
| Tra phạm vi MVP, dữ liệu và yêu cầu SE363 | [Thiết kế tổng thể](PROJECT_DESIGN_AND_DATA.md) |

Khi đã có `.venv`, các thư viện và bộ mẫu `gt_v1`, chạy từ thư mục gốc rồi mở
[ứng dụng gán nhãn](http://127.0.0.1:8501).

```powershell
.\.venv\Scripts\python.exe -m streamlit run annotation/app.py --server.address 127.0.0.1 --server.port 8501
```

<a id="roadmap"></a>

## Checklist triển khai

[GD1](#gd1) · [GD2](#gd2) · [GD3](#gd3) · [GD4](#gd4) · [GD5](#gd5) · [GD6](#gd6)

Đánh dấu `[x]` khi đã kiểm tra xong. Gắn kết quả hoặc báo cáo bên cạnh công việc tương ứng.
GD1–GD6 là thứ tự triển khai của nhóm. Mã P1–P9 dùng để tra cứu trong [bảng đối chiếu](docs/trien-khai.md).

<a id="gd1"></a>

### GD1 · Chuẩn bị dữ liệu và đánh giá thị giác máy tính

- [x] **GD1.1** Chuẩn bị môi trường Python và 7 video Plaza khoảng 35 phút ở 10 FPS.
- [x] **GD1.2** Đồng bộ phát lại, xử lý đoạn lỗi CAM07 và đối chiếu CAM06 tại bốn mốc. [Giới hạn phép đo](docs/camera.md).
- [x] **GD1.3** Chạy YOLO11n, ByteTrack và trích xuất hướng, tốc độ, quỹ đạo từng camera.
- [x] **GD1.4** Cấu hình 7 zone, 7 boundary line và 7 flow line. Kiểm thử mất dấu và đếm lặp trên cả phiên.
- [x] **GD1.5** Đánh giá tracking trên [MOT20-02 và MOT20-05](evaluation/RESULTS_MOT20.md).
- [x] **GD1.6** Trích 210 ảnh, 21 clip và xây [công cụ gán nhãn](annotation/app.py).
- [x] **GD1.7** Đối chiếu hướng IN/OUT của cả 7 camera với polygon và video. [Kết quả và frame mẫu](docs/camera.md#gd17).
- [x] **GD1.8** Đã đếm 30 ảnh mỗi camera trong `zone_occupancy_gt.csv` (210/210). [Kết quả và các ảnh cần rà soát](docs/gan-nhan.md#gd18).
- [x] Rà lại 23 ảnh khó bằng video gốc, sửa 4 số đếm.
- [x] **GD1.9** Gán nhãn sơ bộ 3 clip mỗi camera. [621 lượt qua vạch sau khi rà CAM03](docs/gan-nhan.md#gd19).
- [x] **GD1.10** Tách mẫu theo thời gian và chạy [công cụ đánh giá sơ bộ](docs/danh-gia-plaza.md) trên 210 ảnh và 21 clip.
- [x] Rà 12 lượt chưa khớp ban đầu, thử xử lý mất dấu và [so sánh bộ đếm trên cả phiên 7 camera](docs/danh-gia-plaza.md#gd110-review).
- [x] [Đối chiếu tự động bằng YOLO26n và BoT-SORT](docs/danh-gia-plaza.md#blind-model) trên video gốc, không đọc đáp án khi dự đoán.
- [ ] [Người kiểm tra gán nhãn độc lập trong Streamlit](docs/gan-nhan.md#blind-review), bao gồm cả những đoạn AI không ghi nhận lượt.
- [ ] Chốt GD1.10 sau khi kiểm chứng nhãn và chạy lại báo cáo MAE/RMSE cho occupancy, precision/recall/F1 cho từng loại vạch.

<a id="gd2"></a>

### GD2 · Triển khai Served AI bằng FastAPI

- [ ] **GD2.1** Tách detector khỏi `ai_service/app.py`. Lưu kết quả đối chiếu trên cùng bộ frame.
- [ ] **GD2.2** Nạp YOLO một lần khi khởi động, hỗ trợ CPU/GPU và kiểm tra `/health`.
- [ ] **GD2.3** Xây `/detect` và `/detect/batch`. Kiểm thử ảnh trống, ảnh lỗi và batch trộn nhiều camera.
- [ ] **GD2.4** Xuất `/metrics`, so sánh API với CLI và đo p50/p95, throughput, hàng đợi ở tải mục tiêu 70 FPS.

<a id="gd3"></a>

### GD3 · Kafka, Spark Structured Streaming và lưu trữ

- [ ] **GD3.1** Dựng Kafka và PostgreSQL bằng Docker Compose. Chốt schema và khóa phân vùng.
- [ ] **GD3.2** Phát 7 luồng theo timeline chung. Phân biệt frame thiếu và frame có 0 người.
- [ ] **GD3.3** Tạo worker gọi API, giữ thứ tự frame và ByteTrack riêng cho từng camera.
- [ ] **GD3.4** Phát sự kiện camera, zone và hai loại line. Giữ tọa độ chân cho GD4.
- [ ] **GD3.5** Tổng hợp theo event time trong Spark, cấu hình cửa sổ, watermark và checkpoint.
- [ ] **GD3.6** Ghi PostgreSQL và Parquet. Đối chiếu kết quả khi gửi trùng, gửi muộn và khởi động lại.

<a id="gd4"></a>

### GD4 · Hiệu chỉnh camera và hợp nhất không gian

- [ ] **GD4.1** Chọn mốc chung trên mặt sân, lập bản đồ và tính Homography từng camera.
- [ ] **GD4.2** Chiếu điểm chân lên bản đồ, đo sai số trên mốc độc lập và xác định vùng giao.
- [ ] **GD4.3** Phân công camera phụ trách vùng giao và kiểm tra đếm trùng bằng nhãn thủ công.
- [ ] **GD4.4** Xuất chuỗi thời gian theo zone và tuyến đã xác minh. Giữ riêng số liệu chưa thể hợp nhất.

<a id="gd5"></a>

### GD5 · Dự báo và phát hiện bất thường

- [ ] **GD5.1** Tạo đặc trưng theo cửa sổ, chia tập theo thời gian và kiểm tra độ dài lịch sử.
- [ ] **GD5.2** Dự báo occupancy và flow bằng giá trị gần nhất hoặc trung bình trượt. Đo MAE/RMSE.
- [ ] **GD5.3** Xây luật cảnh báo tăng mật độ, tụ tập và đi ngược luồng. Chuẩn bị nhãn sự kiện.
- [ ] **GD5.4** Khi đủ dữ liệu, thử Embedded AI trong Spark. So sánh với luật bằng precision, recall và độ trễ.
- [ ] **GD5.5 · Ngoài MVP** Thử Person Re-ID và Global ID khi có nhãn liên kết xuyên camera.

<a id="gd6"></a>

### GD6 · Dashboard, benchmark và báo cáo SE363

- [ ] **GD6.1** Hiển thị tình trạng nguồn, bản đồ mật độ, lưu lượng, dự báo, lịch sử và cảnh báo.
- [ ] **GD6.2** Đo độ trễ đầu cuối, throughput, Kafka lag, thời gian xử lý Spark và CPU/GPU với 1, 3 và 7 camera.
- [ ] **GD6.3** Thử mất nguồn và khôi phục dịch vụ. Ghi số sự kiện thiếu hoặc trùng.
- [ ] **GD6.4** Phân tích điểm nghẽn và đề xuất mở rộng đến 100–1.000 camera. Tách số đo thực khỏi dự tính.
- [ ] **GD6.5** Tổng hợp kết quả AI và hệ thống, hoàn thiện báo cáo và chạy lại demo từ tài liệu cài đặt.
