# Chạy dự án trên Windows

[Checklist GD1–GD6](../README.md) · [Gán nhãn](gan-nhan.md) · [Camera và timeline](camera.md)

Chạy các lệnh PowerShell từ thư mục chứa `README.md` và `ai_service/`. Nếu đã có
`.venv`, bỏ qua bước tạo môi trường. Dùng trực tiếp Python trong môi trường để tránh
phải thay đổi chính sách chạy script của PowerShell.

## 1. Chuẩn bị dữ liệu

| Dataset | Vị trí | Quy mô |
|---|---|---|
| MOT20 train (4 sequence) | `data/public/MOT20/train/` | Có ground truth tracking |
| Plaza 7 camera | `data/own_data/plaza_01/session_001/processed/` | 7 × 35 phút, 1920×1080 @ 10fps |

Video, trọng số, bộ mẫu và kết quả chạy được lưu cục bộ. Sau khi clone GitHub, cần
bổ sung dữ liệu cho đúng tác vụ. Chỉ gán nhãn thì dùng [hướng dẫn Streamlit](gan-nhan.md).
Chạy Plaza cần 7 file `cam01.mp4`, `cam02.mp4`, `cam03.mp4`, `cam4.mp4`,
`cam5.mp4`, `cam6.mp4`, `cam7.mp4` trong thư mục processed ở trên. Đối chiếu
[video_sources.yaml](../producer/video_sources.yaml) trước khi đổi tên hoặc thay video.

## 2. Cài đặt và kiểm tra

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r ai_service\requirements.txt
.\.venv\Scripts\python.exe -m pip install -r storage\requirements.txt
.\.venv\Scripts\python.exe -m pip install motmetrics pytest
.\.venv\Scripts\python.exe scripts\check_env.py
.\.venv\Scripts\python.exe -m pytest tests -q
```

Có thể chạy bằng CPU. Kiểm tra CUDA bằng
` .\.venv\Scripts\python.exe -c "import torch; print(torch.cuda.is_available())"`.
Nếu kết quả là `False`, chọn `--device cpu` hoặc cài bản PyTorch phù hợp với GPU.
Chuẩn bị [trọng số Plaza V7](plaza-v7.md) trước khi chạy. Tệp fine-tune cần lấy riêng từ nhóm.

<a id="ai-server"></a>

## Khởi động AI Server (GD2.2)

Từ thư mục gốc, kiểm tra trọng số đã có tại `artifacts/models/plaza-yolo26n-v7.pt`.
Nếu vừa cập nhật từ GD2.1 hoặc GD2.2, cài lại danh sách thư viện của AI Service ở mục 2.
Một tiến trình Uvicorn nạp một detector. Dùng một worker để giữ một bản phục vụ trên GPU.

```powershell
$env:YOLO_DEVICE = "auto"
.\.venv\Scripts\python.exe -m uvicorn ai_service.server:app --host 127.0.0.1 --port 8000 --workers 1
```

Đợi dòng `Application startup complete`. Mở [trạng thái server](http://127.0.0.1:8000/health)
hoặc [tài liệu API](http://127.0.0.1:8000/docs). Để kiểm tra bằng PowerShell, mở cửa sổ thứ hai.

```powershell
Invoke-RestMethod -Uri http://127.0.0.1:8000/health
```

```json
{"status":"ok","model":"plaza-yolo26n-v7.pt","device":"cuda:0","imgsz":960}
```

- `auto` chọn CUDA khi có, nếu không sẽ dùng CPU. Đặt `$env:YOLO_DEVICE = "cpu"` để dùng CPU hoặc `"0"` để chọn GPU đầu tiên. Dừng bằng Ctrl+C rồi khởi động lại sau khi đổi.
- Khi chưa đặt biến môi trường, server dùng `detection.device` trong [app.yaml](../configs/app.yaml). Đường dẫn `paths.model_path` tính từ thư mục dự án.
- Nếu thiếu trọng số hoặc không chạy được lần suy luận đầu, server dừng khởi động và ghi lỗi. Kiểm tra đường dẫn và thử `cpu` để tách lỗi CUDA khỏi lỗi mô hình.
- `/health` báo thiết bị đã dùng khi khởi động. Xem [kết quả chạy thử](trien-khai.md#gd22).

<a id="detect"></a>

## Gửi ảnh qua HTTP (GD2.3)

Mở [Swagger](http://127.0.0.1:8000/docs), chọn **POST /detect → Try it out**.
Ở `image`, chọn ảnh JPEG hoặc PNG. Dán dòng sau vào `metadata` rồi chọn **Execute**.

```json
{"camera_id":"CAM01","frame_id":1580,"timestamp":"1970-01-01T00:02:38Z"}
```

Với **POST /detect/batch**, gửi 1–8 tệp cùng tên trường `images` trong
`multipart/form-data` và một trường văn bản `metadata` chứa mảng JSON theo thứ tự ảnh.
Ví dụ hai ảnh của CAM01 và CAM03 cùng tick 1580 có chỉ số nguồn khác nhau.

```json
[{"camera_id":"CAM01","frame_id":1580,"timestamp":"1970-01-01T00:02:38Z"},{"camera_id":"CAM03","frame_id":1582,"timestamp":"1970-01-01T00:02:38Z"}]
```

Kết quả giữ ba trường trên, thêm `width`, `height` và danh sách `detections`.
Mỗi phần tử có `xyxy` (trái, trên, phải, dưới tính theo pixel ảnh gửi lên) và
`confidence`. Ảnh không có người cho danh sách rỗng. Batch trả mảng cùng thứ tự.
Giới hạn mỗi ảnh là 8 MiB và 8.847.360 pixel. Quá giới hạn trả 413. Ảnh lỗi,
thiếu múi giờ hoặc sai số lượng metadata trả 422 cho cả yêu cầu.

### Đối chiếu 7 camera với CLI

Giữ server đang chạy. Trong cửa sổ PowerShell thứ hai, từ gốc dự án chạy
các lệnh sau để tạo lại kết quả tại `artifacts/runs/gd2_3/fp32/`.
Dùng `--device cpu` nếu server chạy CPU. Giữ cùng cấu hình và trọng số ở hai bên.

```powershell
foreach ($t in 158, 836, 2050) {
    .\.venv\Scripts\python.exe -m ai_service.app --all-cameras --skip-seconds $t --limit-seconds 3 --device 0 --no-video --no-track --run-id "gd2_3/fp32/cli-$t"
    if ($LASTEXITCODE) { throw "CLI lỗi ở giây $t" }
}
.\.venv\Scripts\python.exe -m evaluation.compare_detection_api --root artifacts/runs/gd2_3/fp32
```

[Tệp đối chiếu](../evaluation/compare_detection_api.py) ghi `comparison.csv` theo frame.
Mã thoát khác 0 nếu số hộp, tọa độ, độ tin cậy hoặc thông tin frame sai [tiêu chí GD2.3](trien-khai.md#gd23).

<a id="benchmark"></a>

## Benchmark 7 camera (GD2.4)

Dùng [video Plaza](../producer/video_sources.yaml) và trọng số của GD2.3. Chạy từ
thư mục gốc. Chuẩn bị 4.200 ảnh JPEG chất lượng 90, kích thước 960 × 540.
Đo detector của CLI trên cùng các ảnh, trước khi bật server để tránh tranh GPU.

```powershell
.\.venv\Scripts\python.exe -m evaluation.prepare_api_replay --start 158 --seconds 60
.\.venv\Scripts\python.exe -m evaluation.benchmark_direct
$env:YOLO_DEVICE = "0"
.\.venv\Scripts\python.exe -m uvicorn ai_service.server:app --host 127.0.0.1 --port 8000 --workers 1 --no-access-log
```

Đợi server sẵn sàng, mở PowerShell thứ hai. Mỗi cỡ batch chạy 60 giây.
Đổi tên thư mục sau `--out` nếu cần giữ nguyên kết quả cũ.

```powershell
.\.venv\Scripts\python.exe -m evaluation.benchmark_detection_api --batches 7 4 1 --out artifacts/runs/gd2_4/parallel
.\.venv\Scripts\python.exe -m evaluation.benchmark_detection_api --batches 4 7 --out artifacts/runs/gd2_4/repeat
Invoke-RestMethod http://127.0.0.1:8000/metrics | ConvertTo-Json -Depth 4
```

- [Chuẩn bị ảnh](../evaluation/prepare_api_replay.py) dùng tick chung. Chọn đoạn đủ 7 camera, tránh tick 8378 thiếu CAM07.
- [Đo API](../evaluation/benchmark_detection_api.py) phát 7 ảnh mỗi 100 ms. `--batches 4` chia thành 4 + 3. `--backlog 2` mặc định cho phép tối đa hai tick đang chờ kết quả. Khi đầy hoặc lịch phát chậm từ 100 ms, client bỏ cả tick và ghi `dropped`. Không gửi bù.
- `batch-N.csv` ghi mỗi yêu cầu hoặc tick bỏ qua. `end` tính bằng giây từ lúc bắt đầu, các độ trễ tính bằng ms. `batch-N.json` tổng hợp cả lượt, kể cả số frame bỏ và số trả muộn. Xem [báo cáo GD2.4](trien-khai.md#gd24).
- [GET /metrics](http://127.0.0.1:8000/metrics) trả JSON theo worker. `fps_since_start` gồm cả lúc rảnh. Dùng `fps_in_window` trong JSON của benchmark để báo cáo tốc độ khi có tải. Các phân vị trên server dùng tối đa 2.048 yêu cầu thành công gần nhất và có thể gồm các lần làm nóng. Mỗi phản hồi cũng có `Server-Timing` và `X-Requests-Ahead`.

[Khởi động Kafka và PostgreSQL cho GD3.1](gd3-1.md) · [Kiểm tra sự kiện từ 7 camera](gd3-1.md#check)

[Phát 7 camera lên Kafka và kiểm tra lại timeline GD3.2](gd3-2.md)

[Chạy worker GD3.3 trên 7 camera và đối chiếu kết quả phát lại](gd3-3.md)

[Phát và kiểm tra sự kiện camera, vùng và hai loại vạch GD3.4](gd3-4.md)

[Chạy Spark Structured Streaming và đối chiếu từng cửa sổ GD3.5](gd3-5.md)

[Ghi PostgreSQL và Parquet, đọc lại và kiểm tra GD3.6](gd3-6.md)

[Chạy benchmark 1, 3 và 7 camera, kiểm tra dữ liệu và đọc độ trễ](benchmark-gd3.md)

## 3. Chạy thử rồi mở rộng

```powershell
# Một camera, có video để kiểm tra
.\.venv\Scripts\python.exe -m ai_service.app --camera-id CAM01 --limit-seconds 10

# Bảy camera, chỉ xuất số liệu
.\.venv\Scripts\python.exe -m ai_service.app --all-cameras --no-video --limit-seconds 30

# Toàn phiên, chạy lần lượt theo cùng timeline
.\.venv\Scripts\python.exe -m ai_service.app --all-cameras --no-video
```

Mỗi lần chạy tạo thư mục mới theo thời gian. Nếu dùng `--run-id`, chọn tên riêng để tránh
ghi đè kết quả. Với lần chạy đầu, kiểm tra video có khung nhận diện, mã track và hai vạch.
Xem `frames_read` và `fps_processed` trong metadata. FPS xử lý tệp cục bộ chưa đo được
độ trễ của toàn hệ thống streaming.

## 4. Kết quả tại (`artifacts/runs/<run_id>/<CAMERA>/`)

| File | Nội dung |
|---|---|
| `tracking_results.csv` | Mỗi detection: frame, track_id, bbox, conf, center, bottom_center |
| `camera_metrics.csv` | Window 10s: unique_tracks, person_count avg/max |
| `motion_metrics.csv` | F03: mỗi track có speed, bearing, direction, path_length |
| `motion_directions.csv` | F03: phân bố 8 hướng |
| `line_crossings.csv` | Qua cạnh vùng được giám sát (`boundary`), theo `zone_id` và chiều `IN/OUT` |
| `flow_crossings.csv` | Qua lối đi (`flow`), theo `line_id` và chiều `FORWARD/REVERSE` |
| `zone_occupancy.csv` | F05: occupancy/density theo zone mỗi 60s |
| `run_metadata.json` | Cấu hình, thống kê, FPS xử lý |

## 5. Đánh giá tracking trên MOT20

```powershell
.\.venv\Scripts\python.exe -m ai_service.app `
  --source data\public\MOT20\train\MOT20-02 `
  --camera-id CAM_MOT02 --no-video --run-id mot02_demo

.\.venv\Scripts\python.exe -m evaluation.evaluate_tracking `
  --pred artifacts\runs\mot02_demo\CAM_MOT02\tracking_results.csv `
  --seq  data\public\MOT20\train\MOT20-02
```

Chi tiết đánh giá: [evaluation/README.md](../evaluation/README.md).

## Kết quả đánh giá AI (MOT20)

| Sequence | Người/frame | MOTA | IDF1 | MAE |
|---|---:|---:|---:|---:|
| MOT20-02 | 36.6 | 39.8% | 46.0% | 16.1 |
| MOT20-05 | 169.4 | 6.8% | 11.6% | 152.1 |

## Cấu trúc repo

```
annotation/         Streamlit gán nhãn ảnh và video Plaza
docs/               Hướng dẫn vận hành và tiêu chí nghiệm thu

ai_service/
├── preprocessing.py    đọc video file / RTSP / thư mục ảnh MOT
├── config.py           cấu hình dùng chung
├── server.py           FastAPI, GET /health và GET /metrics
├── metrics.py          thống kê hàng đợi, độ trễ và số frame
├── detection_api.py    POST /detect và POST /detect/batch
├── detector.py         phát hiện người và tracking theo camera
├── app.py              CLI xử lý video và xuất kết quả
├── motion_features.py  F03: hướng, tốc độ, quỹ đạo
├── virtual_line.py     F04/F05: line crossing + zone occupancy
└── crowd_counter.py    (chưa làm — counting model riêng P3 mở rộng)

producer/
├── video_sources.yaml  7 camera + topology edge_map
└── camera_producer.py  (chưa làm — Kafka producer, P6)

streaming/
├── crowd_stream_job.py (chưa làm — Spark Structured Streaming, P6)
└── rules.py            (chưa làm — Spark rules)

evaluation/
├── evaluate_tracking.py  MOTA/IDF1/IDP/IDR + MAE/RMSE
├── RESULTS_MOT20.md      kết quả đánh giá AI
└── README.md             hướng dẫn đánh giá

scripts/
├── check_env.py         kiểm tra môi trường
├── extract_frames.py    trích frame + lưới toạ độ
├── draw_geometry.py     vẽ zone/line bằng chuột
├── auto_geometry.py     tự đề xuất line từ tracking
└── make_synthetic_video.py  video test synthetic

configs/
├── app.yaml        cấu hình pipeline (fps, model, threshold)
└── geometry.yaml   zone + line cho 7 camera

schemas/            JSON schema: raw_frame, crowd_metadata, alert_event
storage/            schema.sql + repository.py (chưa làm — PostgreSQL)
dashboard/          app.py (chưa làm — Streamlit, P8)
alerts/             notifier.py (chưa làm — P8)
tests/              Kiểm thử schema, chuyển động, hai loại line và occupancy
```
