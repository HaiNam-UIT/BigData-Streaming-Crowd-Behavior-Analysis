# Triển khai và nghiệm thu GD1–GD6

[Checklist chính](../README.md#roadmap) · [Thiết kế đầy đủ, mục 17](../PROJECT_DESIGN_AND_DATA.md)

Cập nhật tiến độ ở README. Trang này mô tả cách kiểm chứng từng giai đoạn và kết quả GD2.1, GD2.2.
Sau mỗi lần thử, ghi lại commit, cấu hình, dữ liệu đầu vào, lệnh chạy và đường dẫn báo cáo.

| Giai đoạn | Mã trong thiết kế | Bằng chứng cần có |
|---|---|---|
| GD1 | P1–P4 | Nhãn Plaza, kết quả MOT20, sai số từng camera |
| GD2 | P6 | API YOLO, kiểm thử tương đương và benchmark theo batch |
| GD3 | P6 | Dữ liệu cập nhật liên tục trong kho và kết quả thử khôi phục |
| GD4 | P5 | Bản đồ, sai số phép chiếu và kiểm tra đếm trùng |
| GD5 | P7 | Dự báo, kết quả so sánh và đánh giá cảnh báo |
| GD6 | P8–P9 | Demo, biểu đồ tải, phân tích giới hạn và báo cáo |

## GD1 · Xác minh dữ liệu

### Kiểm tra bản chạy một camera

- Video ≥30s chạy hết không crash
- `tracking_results.csv` có `track_id`
- Track tồn tại ≥10 frame
- `annotated.mp4` xem bằng mắt
- `run_metadata.json` ghi `fps_processed`

Dùng [hướng dẫn gán nhãn](gan-nhan.md) để lập bộ đối chiếu. Đo MAE/RMSE của số người
trong vùng trên đúng frame được gán nhãn. Với crossing, ghép một đối một theo camera,
line và chiều trong khoảng thời gian dung sai được công bố. Báo cáo precision, recall và F1
riêng cho từng loại line. Xem lại các đoạn che khuất và quay đầu nhanh để phân biệt
giảm đếm lặp với bỏ sót lượt thật. [Kết quả MOT20](../evaluation/RESULTS_MOT20.md)
đánh giá tracking trên bộ công khai, chưa đo sai số đếm tại Plaza.

## GD2 · Tách YOLO thành dịch vụ FastAPI (P6)

<a id="gd21"></a>

### GD2.1 · Đã tách detector ngày 14/12/2026

[PersonDetector](../ai_service/detector.py) nạp YOLO một lần khi tạo đối tượng và trả về
danh sách hộp `xyxy`, confidence và ID nếu có. Gọi `PersonDetector(cfg)` để phát hiện
người trên các ảnh từ nhiều nguồn theo thứ tự. CLI tạo `PersonDetector(cfg, tracking_camera=camera_id)`
cho mỗi video khi bật tracking. Truyền sai camera vào tracker sẽ báo lỗi. CLI vẫn phụ trách
thời gian, metadata, xuất CSV, zone và line. [Kiểm thử](../tests/test_detector.py) có cả
trường hợp không phát hiện được người.

Đối chiếu với CLI ở `3d55607` trên GPU RTX 3050 Ti Laptop, CUDA 0. Dùng
[app.yaml](../configs/app.yaml), YOLO11n, lớp 0, ảnh 960 × 540, `imgsz=960`, confidence 0,30,
IoU 0,50, tối đa 300 hộp. SHA-256 của trọng số là
`0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1`.

| Chế độ | Frame Plaza | Frame đen | Số dòng trước | Số dòng sau |
|---|---:|---:|---:|---:|
| Chỉ phát hiện | 210 | 4 | 3.668 | 3.668 |
| ByteTrack | 210 | 4 | 3.556 | 3.556 |

Mỗi chế độ dùng cùng 30 frame/camera tại tick 1580–1609 và 4 frame đen tổng hợp.
Đây là các frame liên tiếp để kiểm tra mã. Bộ ảnh đếm người của GD1 được chọn riêng.
Cả 16 cặp `tracking_results.csv` trùng từng byte, gồm camera, frame, timestamp, hộp,
confidence và ID. Ảnh đen đều có số đếm 0. Thời gian bắt đầu cửa sổ của video tổng hợp
dùng đồng hồ lúc chạy nên có thể khác. Bằng chứng cục bộ nằm ở
`artifacts/runs/gd2_1/{before,after}` và `artifacts/runs/gd2_1/comparison.csv`.

Chạy từ thư mục dự án, dùng tên thư mục kết quả riêng cho mỗi phiên bản.

```powershell
.\.venv\Scripts\python.exe -m ai_service.app --all-cameras --skip-seconds 158 --limit-seconds 3 --device 0 --no-video --no-track --run-id gd2_1/recheck/detect/plaza
.\.venv\Scripts\python.exe -m ai_service.app --all-cameras --skip-seconds 158 --limit-seconds 3 --device 0 --no-video --run-id gd2_1/recheck/track/plaza
```

<a id="gd22"></a>

### GD2.2 · Khởi động FastAPI và kiểm tra thiết bị

[Khởi chạy trên Windows](chay-du-an.md#ai-server) · [Mã server](../ai_service/server.py) · [Kiểm thử](../tests/test_ai_server.py)

Ngày 14/12/2026, chạy thử trên nhánh `gd2-1/extract-detector` với cấu hình và trọng số
của GD2.1. Mỗi tiến trình tạo một `PersonDetector` khi bắt đầu và chạy một frame đen
960 × 540 để khởi tạo bộ suy luận. `GET /health` đọc trạng thái đã lưu sau lần chạy này.
Trường `device` lấy từ bộ suy luận của Ultralytics. Khi tắt ứng dụng, server bỏ tham chiếu
đến detector. Thiếu tệp trọng số hoặc lỗi suy luận lúc khởi động sẽ ngăn server nhận yêu cầu.

| YOLO_DEVICE | Thiết bị trả về | Kết quả trên một frame mỗi camera tại tick 1580 |
|---|---|---|
| `cpu` | `cpu` | Số hộp trên từng frame khớp với CLI chạy GPU, giá trị số của hộp hoặc confidence có khác biệt |
| `0` | `cuda:0` | Hộp và confidence khớp chính xác với CLI trên cả 7 frame |
| `auto` | `cuda:0` | Hộp và confidence khớp chính xác với CLI trên cả 7 frame |

Mỗi lần thử gọi detector trực tiếp từ vòng đời FastAPI và thu 126 hộp trên 7 ảnh.
Một người có thể xuất hiện ở nhiều camera. Tổng số hộp không xác định số người duy nhất.
Ở phiên Uvicorn `auto`, 20/20 yêu cầu HTTP tới `/health` đều trả 200. Các tệp cục bộ
`artifacts/runs/gd2_2/{cpu,0,auto,health}.json` ghi lại kết quả. Đo tốc độ xử lý ảnh
qua HTTP và kiểm chứng mục tiêu 70 FPS thuộc GD2.4.

### GD2.3–GD2.4 · Công việc tiếp theo

- Triển khai `/detect`, `/detect/batch` và `/metrics`. Mỗi kết quả giữ
  `camera_id`, `frame_id`, `timestamp`, bounding box và confidence của đúng ảnh đầu vào.
- Gom frame từ nhiều camera để chạy theo batch. Đo thời gian chờ, thời gian suy luận,
  độ trễ p50/p95 và số frame xử lý mỗi giây theo kích thước batch.

**Nghiệm thu** — So sánh API và CLI trên cùng ảnh, cùng trọng số và ngưỡng.
Thử ảnh trống, ảnh lỗi và batch trộn camera. Đo khả năng duy trì **70 FPS** cho
7 luồng × 10 FPS và theo dõi hàng đợi. Đây là mục tiêu tải của bản demo.

## GD3 · Chạy luồng dữ liệu từ camera đến kho lưu trữ (P6)

```text
7 video đồng bộ → Camera Producer → Kafka (camera-frames)
                                        ↓
                              Inference Worker ↔ FastAPI / YOLO
                                        ↓
                          ByteTrack riêng từng camera → Zone / Line
                                        ↓
                          Kafka (camera-metrics, zone-crossings)
                                        ↓
                          Spark Structured Streaming → Storage
```

- Dựng Kafka và PostgreSQL bằng Docker Compose. Phát đồng thời 7 nguồn theo timeline chung,
  dùng `camera_id` làm key cho frame và phân biệt mốc thiếu hình với frame có 0 người.
- Tạo `workers/inference_worker.py` gọi API, giữ thứ tự frame và trạng thái ByteTrack riêng từng camera.
  Kiểm tra dữ liệu theo [schema](../schemas/) trước khi gửi sự kiện lên Kafka.
- Giữ tọa độ chân người và kích thước ảnh. Dự trù `world_x`, `world_y`, `global_id`
  dưới dạng trường tùy chọn cho các bước sau.
- Dùng Spark tổng hợp theo event time và cửa sổ thời gian. Cấu hình watermark, checkpoint,
  xử lý sự kiện đến muộn, ghi kết quả vào PostgreSQL và lưu lịch sử dạng Parquet.

**Nghiệm thu** — Khi video còn đang phát, truy vấn được kết quả mới trong kho.
Đối chiếu từng cửa sổ với bản chạy cục bộ. Thử gửi trùng, gửi muộn và khởi động lại Spark,
ghi nhận số sự kiện trùng hoặc mất sau khôi phục.

## GD4 · Hiệu chỉnh camera và hợp nhất không gian (P5)

- Chọn điểm mốc trên mặt sân, lập bản đồ chung và tính ma trận Homography cho từng camera.
- Chiếu điểm chân người lên bản đồ. Đo sai số trên các điểm mốc độc lập và kiểm tra vùng chồng lấn.
- Phân công camera phụ trách từng vùng giao nhau để tránh cộng trùng. Chỉ gán luồng cho
  tuyến đường đã quan sát được và xuất chuỗi thời gian theo zone, edge.

**Nghiệm thu** — Hiển thị vị trí chiếu của cùng một mốc từ nhiều góc nhìn,
báo cáo sai số từng camera và đối chiếu số người ở vùng giao với nhãn thủ công.
Khi chưa xác minh, giữ chỉ số riêng từng camera.

## GD5 · Dự báo và phát hiện bất thường (P7)

- Tạo đặc trưng theo cửa sổ từ occupancy, lưu lượng, hướng và tốc độ. Chia dữ liệu theo thời gian.
- Dự báo occupancy và flow bằng giá trị gần nhất hoặc trung bình trượt làm mốc so sánh.
  Chỉ thử mô hình học máy khi có đủ lịch sử và nhãn đánh giá.
- Phát hiện tăng mật độ, tụ tập và đi ngược luồng. Thử nhúng mô hình nhẹ vào Spark
  (Embedded AI) và so sánh với luật ngưỡng.
- **Mở rộng ngoài MVP** — Đánh giá Person Re-ID và Global ID khi đã xác minh đồng bộ,
  vùng giao và có nhãn liên kết giữa camera.

**Nghiệm thu** — Báo cáo MAE/RMSE cho dự báo, precision/recall và độ trễ cho cảnh báo.
Ghi rõ giới hạn của phiên 35 phút và nhu cầu thu thập thêm dữ liệu.

## GD6 · Dashboard và đánh giá hệ thống (P8–P9)

- Dựng dashboard Streamlit hiển thị trạng thái 7 camera, bản đồ mật độ, lưu lượng hai chiều,
  dự báo, cảnh báo và lịch sử. Đánh dấu nguồn mất hình hoặc chậm cập nhật.
- Chạy thử 1, 3 rồi 7 camera. Đo throughput, độ trễ đầu cuối p50/p95, thời gian xử lý Spark,
  Kafka consumer lag và mức sử dụng CPU/GPU. Đo độ trễ từ lúc phát bằng đồng hồ thực,
  tách riêng timestamp tương đối của video.
- Tổng hợp kết quả AI, thử lỗi và phân tích điểm nghẽn. Giải thích cách tăng partition,
  worker, bản sao AI Server và tài nguyên Spark cho kịch bản 100–1.000 camera.

**Nghiệm thu** — Có thể chạy lại demo từ hướng dẫn, xem dữ liệu cập nhật trên dashboard
và tra cứu bảng benchmark. Ghi riêng kết quả đo trên máy, thử tải giả lập và dự tính mở rộng.
