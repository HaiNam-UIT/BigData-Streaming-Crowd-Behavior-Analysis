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
.\.venv\Scripts\python.exe -m pip install motmetrics jsonschema pytest
.\.venv\Scripts\python.exe scripts\check_env.py
.\.venv\Scripts\python.exe -m pytest tests -q
```

Có thể chạy bằng CPU. Kiểm tra CUDA bằng
` .\.venv\Scripts\python.exe -c "import torch; print(torch.cuda.is_available())"`.
Nếu kết quả là `False`, chọn `--device cpu` hoặc cài bản PyTorch phù hợp với GPU.
Lần đầu chạy YOLO có thể cần mạng nếu thiếu `artifacts/models/yolo11n.pt`.

<a id="ai-server"></a>

## Khởi động AI Server (GD2.2)

Từ thư mục gốc, kiểm tra trọng số đã có tại `artifacts/models/yolo11n.pt`.
Nếu vừa cập nhật từ GD2.1, cài lại danh sách thư viện của AI Service ở mục 2.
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
{"status":"ok","model":"yolo11n.pt","device":"cuda:0","imgsz":960}
```

- `auto` chọn CUDA khi có, nếu không sẽ dùng CPU. Đặt `$env:YOLO_DEVICE = "cpu"` để dùng CPU hoặc `"0"` để chọn GPU đầu tiên. Dừng bằng Ctrl+C rồi khởi động lại sau khi đổi.
- Khi chưa đặt biến môi trường, server dùng `detection.device` trong [app.yaml](../configs/app.yaml). Đường dẫn `paths.model_path` tính từ thư mục dự án.
- Nếu thiếu trọng số hoặc không chạy được lần suy luận đầu, server dừng khởi động và ghi lỗi. Kiểm tra đường dẫn và thử `cpu` để tách lỗi CUDA khỏi lỗi mô hình.
- `/health` báo trạng thái khởi tạo. Các endpoint nhận ảnh nằm trong GD2.3. Xem [kết quả chạy thử](trien-khai.md#gd22).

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
├── server.py           FastAPI và GET /health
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
