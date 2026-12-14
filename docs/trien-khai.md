# Triển khai và nghiệm thu GD1–GD6

[Checklist chính](../README.md#roadmap) · [Thiết kế đầy đủ, mục 17](../PROJECT_DESIGN_AND_DATA.md)

Cập nhật tiến độ ở README. Trang này mô tả cách kiểm chứng từng giai đoạn và kết quả đến GD3.6.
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

<a id="gd23"></a>

### GD2.3 · Đối chiếu ảnh đơn và batch từ 7 camera

[Hướng dẫn gửi ảnh và chạy lại](chay-du-an.md#detect) · [API](../ai_service/detection_api.py) · [Chương trình đối chiếu](../evaluation/compare_detection_api.py)

Ngày 14/12/2026, chạy YOLO11n trên `cuda:0` với `imgsz=960`, ngưỡng confidence
0,30 và IoU 0,50. CLI tắt tracking. Chọn 3 đoạn dài 3 giây bắt đầu ở 02:38,
13:56 và 34:10 theo [timeline chung](../producer/video_sources.yaml). Dùng PNG
960 × 540 để giữ nguyên pixel. Đảo thứ tự camera ở các tick lẻ để thử ghép kết quả.

| Camera | Frame | Hộp CLI | Hộp ảnh đơn | Hộp batch | Frame đạt cả hai API |
|---|---:|---:|---:|---:|---:|
| CAM01 | 90 | 1.356 | 1.356 | 1.356 | 90 |
| CAM02 | 90 | 1.328 | 1.328 | 1.328 | 90 |
| CAM03 | 90 | 1.492 | 1.492 | 1.492 | 90 |
| CAM04 | 90 | 1.282 | 1.282 | 1.282 | 90 |
| CAM05 | 90 | 1.335 | 1.335 | 1.335 | 90 |
| CAM06 | 90 | 1.552 | 1.552 | 1.552 | 90 |
| CAM07 | 89 | 1.164 | 1.164 | 1.164 | 89 |
| **Tổng** | **629** | **9.509** | **9.509** | **9.509** | **629** |

Tiêu chí cho từng frame là đúng camera, frame nguồn, timestamp, kích thước, số hộp
và sai số tối đa 0,1 pixel mỗi tọa độ, 0,001 mỗi confidence so với CLI. Ảnh đơn
khớp hoàn toàn. Batch lệch tối đa 0,000138 pixel và 0,00000224 confidence.
89 batch có 7 ảnh và một batch có 6 ảnh do CAM07 thiếu tick 8378. Không chèn ảnh thay thế.
Số hộp cộng dồn có thể tính cùng người nhiều lần. Kết quả đo độ nhất quán với CLI,
chưa đánh giá độ chính xác so với nhãn người thật hay tốc độ chạy suốt 35 phút.

**Ảnh hưởng của độ chính xác số học**. Lần đầu dùng TF32, batch lệch số hộp ở
4 frame (CAM07 tại tick 8384 và 20513, CAM03 tại 20511, CAM04 tại 20529).
Chạy lại cả CLI và API với `detection.strict_fp32: true` cho phép tích chập cuDNN
dùng FP32. So với CLI cũ, số hộp của CLI mới đổi trên 8/629 frame. Không đổi trọng số
hoặc ngưỡng. Cờ này áp dụng cho tiến trình phát hiện người trên GPU, không bật
trong CLI tracking chạy riêng. GD2.4 giữ nguyên FP32.

**Kiểm tra lỗi**. Gửi đồng thời 7 ảnh đen, mỗi yêu cầu trả 200 và danh sách rỗng.
Dữ liệu hỏng, ảnh JPEG/PNG bị cắt và batch có một ảnh hỏng đều trả 422.
Các ảnh cùng kích thước trong batch dùng chung một lần gọi YOLO. Ảnh khác
kích thước được gom theo kích thước rồi trả về đúng thứ tự. Mỗi worker lần lượt
xử lý các yêu cầu để tránh dùng predictor đồng thời. API chưa tự gom các yêu cầu rời.

<a id="gd24"></a>

### GD2.4 · Đo tải 7 camera ngày 14/12/2026

**Có lượt đạt 70 FPS, chưa duy trì được ở mọi lượt.** Chọn batch 7 cho demo theo
timeline chung khi ưu tiên độ trễ. Nếu ưu tiên số frame nhận được, thử 4 + 3.
Cả hai đều cần theo dõi frame thiếu khi kết nối với Kafka.

[Chạy lại benchmark](chay-du-an.md#benchmark) · [Mã đo tải](../evaluation/benchmark_detection_api.py) · [Thống kê server](../ai_service/metrics.py)

![So sánh thông lượng và độ trễ p95 của 7 camera](gd2-4.png)

[Số liệu từng lượt và từng camera](gd2-4.json). Sau khi đổi cách giải mã, xử lý lại đoạn 02:38–02:41 bằng PNG. Cả hai API đạt tiêu chí GD2.3 trên 210/210 frame.

**Điều kiện đo.** Nhánh `gd2-1/extract-detector`, nền `3232a61` cộng thay đổi GD2.4.
RTX 3050 Ti Laptop 4 GiB, YOLO11n FP32, `imgsz=960`, confidence 0,30, IoU 0,50,
một worker Uvicorn trên localhost. Lấy cùng 600 tick từ 1580 đến 2179
(02:38–03:38, không gồm mốc cuối), 7 camera, 4.200 ảnh JPEG 960 × 540 chất lượng 90.
Mỗi cấu hình làm nóng 5 tick trước khi đo trong 60 giây. Ảnh được mã hóa sẵn.
Đây là phép đo API phát hiện người. Chưa tính giải mã video nguồn, mã hóa JPEG,
mạng giữa các máy, tracking, Kafka hay Spark. Chưa đo liên tục hết 35 phút.

| Cách gửi ở mỗi tick | Trong 60 giây | Bỏ trước gửi | Trả sau 60 giây | FPS | p50 (ms) | p95 (ms) | ≤100 ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| 7 ảnh, giải mã tuần tự trước tối ưu | 4.165 | 28 | 7 | 69,42 | 127,77 | 187,46 | 0 |
| 7 yêu cầu ảnh đơn | 2.725 | 1.470 | 5 | 45,42 | 191,01 | 284,67 | 119 |
| 4 + 3 ảnh, lượt 1 | 4.200 | 0 | 0 | 70,00 | 64,62 | 94,46 | 4.127 |
| 4 + 3 ảnh, lượt 2 | 4.186 | 14 | 0 | 69,77 | 74,49 | 115,38 | 3.606 |
| 7 ảnh, lượt 1 | 4.144 | 56 | 0 | 69,07 | 82,75 | 92,33 | 4.018 |
| 7 ảnh, lượt 2 | 4.200 | 0 | 0 | 70,00 | 83,09 | 98,02 | 4.018 |

FPS bằng số frame nhận trong cửa sổ chia cho 60. Độ trễ tính từ lịch phát của
từng frame đến khi client nhận xong phản hồi, gồm đọc JPEG, chờ, gửi và nhận.
p50 là trung vị, p95 là mốc 95% các frame đã trả về có độ trễ không vượt quá.
Cột cuối đếm số frame về trong một chu kỳ 100 ms kể từ lịch phát riêng.
Không có lỗi HTTP hay sai metadata. Frame bỏ qua không tham gia tính phân vị.
Client cho phép tối đa hai tick đang xử lý, bỏ tick mới khi quá giới hạn hoặc
trễ lịch từ 100 ms. Vì thế tốc độ gần 70 FPS vẫn có thể đi kèm mất frame.

#### Thời gian từng bước

Các cột thời gian bên dưới là p95 theo **yêu cầu**. Một yêu cầu có thể mang nhiều ảnh.
Thời gian chờ tính từ khi xin khóa đến khi được giải mã. Suy luận tính từ khi
có ảnh BGR đến khi nhận danh sách hộp, bao gồm tiền xử lý và hậu xử lý YOLO.
Số yêu cầu phía trước gồm cả yêu cầu đang chạy. Không cộng các phân vị để suy ra tổng.

| Cách gửi | Chờ (ms) | Giải mã (ms) | Suy luận (ms) | HTTP (ms) | Tối đa phía trước |
|---|---:|---:|---:|---:|---:|
| 7 ảnh trước tối ưu | 70,11 | 41,43 | 75,84 | 182,68 | 1 |
| Ảnh đơn | 223,65 | 3,82 | 30,14 | 277,49 | 12 |
| 4 + 3, lượt 1 | 43,02 | 7,25 | 37,53 | 91,61 | 2 |
| 4 + 3, lượt 2 | 51,24 | 9,16 | 42,42 | 109,71 | 3 |
| 7 ảnh, lượt 1 | 0,005 | 13,25 | 64,87 | 87,18 | 1 |
| 7 ảnh, lượt 2 | 0,005 | 14,89 | 69,81 | 93,84 | 1 |

Khi dùng tối đa 4 luồng giải mã và xuất BGR trực tiếp, p95 giải mã batch 7
giảm từ 41,43 ms xuống 13,25–14,89 ms. Chỉ một yêu cầu được dùng YOLO tại một thời điểm.
Ở cách 4 + 3, CAM01–04 cùng nhóm, CAM05–07 cùng nhóm. Hai nhóm có thể chờ khác nhau.

[Detector CLI chạy trực tiếp](../evaluation/benchmark_direct.py) đọc tuần tự cùng
4.200 JPEG bằng OpenCV, không giới hạn tốc độ, không tracking. Chạy hết 79,97 giây
(**52,52 FPS**), p50/p95 đọc và xử lý một ảnh là 17,94/26,88 ms, riêng detector
là 15,35/24,23 ms. Đây là mốc so sánh xử lý tuần tự. Phép đo này không có hàng
đợi phát theo thời gian thực hay HTTP. [GD2.3](#gd23) so sánh tọa độ và số hộp bằng PNG.

Tệp cục bộ dưới `artifacts/runs/gd2_4/` gồm `direct.json`, `direct.csv` và
`batch-N.json`, `batch-N.csv` trong `serial/` (trước tối ưu), `parallel/` (lượt 1)
và `repeat/` (lượt 2). Lượt thử ban đầu trong `benchmark/` bị loại vì đồng hồ
bộ phát trên Windows có thể đánh thức sớm. Các lượt báo cáo đều kiểm tra lại thời điểm
phát bằng `perf_counter` và dùng cùng giới hạn hai tick.

## GD3 · Chạy luồng dữ liệu từ camera đến kho lưu trữ (P6)

[GD3.1 đã kiểm tra Kafka và PostgreSQL](gd3-1.md). Sơ đồ bên dưới là mục tiêu
cho cả GD3. [GD3.2 đã phát và kiểm tra 7 nguồn qua Kafka](gd3-2.md). [GD3.3 đã chạy worker với FastAPI và ByteTrack](gd3-3.md).
[GD3.4 đã phát và đọc lại ba topic sự kiện trên 7 camera](gd3-4.md).
[GD3.5 đã đối chiếu 49 cửa sổ Spark và kiểm tra watermark, checkpoint](gd3-5.md).
[GD3.6 đã kiểm tra hai nơi lưu và khôi phục sau lỗi ghi](gd3-6.md).
[Benchmark GD3](benchmark-gd3.md) đo từ lúc phát bản ghi Kafka đến khi lưu kết quả, với hai vòng trên cùng đoạn video.

```text
7 video đồng bộ → Camera Producer → Kafka (camera-frames)
                                        ↓
                              Inference Worker ↔ FastAPI / YOLO
                                        ↓
                          ByteTrack riêng từng camera → Zone / Line
                                        ↓
                          Kafka (camera-metrics, zone-state, zone-crossings)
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
