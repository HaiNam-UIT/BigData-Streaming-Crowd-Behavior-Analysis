# SE363 - Multi-Camera Plaza Crowd Streaming

Nền tảng phân tích mật độ và luồng di chuyển người tại quảng trường từ video đa camera,
tổng hợp bằng Kafka + Spark Structured Streaming và dự báo occupancy/flow.

Thiết kế đầy đủ: [PROJECT_DESIGN_AND_DATA.md](PROJECT_DESIGN_AND_DATA.md).

## Trạng thái hiện tại (cập nhật 12/2026)

| Phase | Nội dung | Trạng thái |
|---|---|---|
| P1 | Environment setup | ✅ `.venv` Python 3.11 + ultralytics/opencv/lapx |
| P2 | Single-camera prototype (detect + track + motion + line + zone) | ✅ Hoàn thành |
| P3 | Đánh giá AI trên MOT20 | ✅ MOTA 39.8% / 6.8%, chi tiết ở [evaluation/RESULTS_MOT20.md](evaluation/RESULTS_MOT20.md) |
| P4 | Thu thập dữ liệu plaza (7 camera) | ✅ Đã quay + nén 10fps |
| P4 | Annotation zone/line | 🔶 7 zone, 7 boundary và 7 flow đã chạy thử trên 21 đoạn, cần đối chiếu nhãn thủ công |
| P4 | Ground truth occupancy | ⬜ Chưa đếm |
| P5 | Multi-camera aggregation | ⬜ |
| P6 | Kafka + Spark Streaming | ⬜ |
| P7 | Forecasting | ⬜ |
| P8 | Dashboard | ⬜ |
| P9 | Evaluation tổng hợp | 🔶 Script đánh giá tracker đã có |

## Dữ liệu hiện có

| Dataset | Vị trí | Quy mô |
|---|---|---|
| MOT20 train (4 sequence) | `data/public/MOT20/train/` | Có ground truth tracking |
| Plaza 7 camera | `data/own_data/plaza_01/session_001/processed/` | 7 × 35 phút, 1920×1080 @ 10fps |

Video plaza đã được nén từ 60fps xuống 10fps (ffmpeg, CRF 26) để giảm dung lượng
từ 54 GB xuống 4.6 GB. AI chỉ dùng 10fps nên không mất thông tin.

### Đồng bộ thời gian khi phát lại Plaza

Lệnh `python -m ai_service.app --all-cameras` dùng cấu hình `timeline` trong
[`producer/video_sources.yaml`](producer/video_sources.yaml) cho các tệp Plaza đã hiệu chỉnh.
Mốc 1970-01-01 UTC biểu diễn giây 0 của phiên phát lại, không phải giờ quay.
Ghép sự kiện theo `timestamp`. Cột `frame_id` vẫn là chỉ số gốc để mở lại video.
`--skip-seconds` tính theo đồng hồ chung. Video khác truyền qua `--source` không dùng các độ lệch này.

Ở 10 FPS, phiên chung có 20.983 mốc từ 0 đến 2.098,2 giây. Với mốc k,
CAM03 lấy frame k+2, CAM04 lấy k+3, CAM01/02/05/06 lấy k.
CAM07 lấy k đến hết 8377, thiếu hình tại k=8378, rồi lấy k+11 từ k=8379.
Video có chú thích hiển thị `NO FRAME` tại mốc thiếu. Khi tổng hợp dữ liệu,
phân biệt camera thiếu hình với camera có hình và không có người.
Đây là kết quả ước lượng từ hình ảnh. CAM06 có độ tin cậy thấp hơn trong đoạn đầu.

### Sơ đồ bố trí 7 camera tại quảng trường

Mỗi dấu ● biểu thị vị trí một camera. Phía trên sơ đồ là hướng Bắc.
Sơ đồ chỉ thể hiện vị trí tương đối, không theo tỷ lệ thực tế.

```text
                      Bắc
                       ↑
┌──────────────────────────────────────────────┐
│                                              │
│   ● CAM02                                    │
│                                              │
│                                  CAM03 ●     │
│                                              │
│   ● CAM05                                    │
│                                              │
│                                      CAM07 ● │
│                                              │
│                                              │
│   CAM06 ●                      ● CAM01       │
│                                              │
│                            ● CAM04           │
└──────────────────────────────────────────────┘
```

| Camera | Zone | Hướng |
|---|---|---|
| CAM01 | `Z_E` | Đông |
| CAM02 | `Z_N` | Bắc |
| CAM03 | `Z_NE` | Bắc-Đông |
| CAM04 | `Z_S` | Nam |
| CAM05 | `Z_W` | Tây |
| CAM06 | `Z_SW` | Tây-Nam |
| CAM07 | `Z_SE` | Đông-Nam |

Thiếu camera trung tâm (`Z_C`) → không chứng minh được route xuyên tâm (xem §7.3 thiết kế).

## Yêu cầu hệ thống

- Windows 10/11 + PowerShell
- Python **3.11** (`py -3.11`) — ổn định nhất cho ultralytics trên Windows
- ffmpeg (để nén video; `winget install ffmpeg`)
- GPU tùy chọn: RTX 3050 (torch mặc định CPU, xem mục CUDA)
- Không cần Docker cho P2–P5

## Cài đặt

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -U pip
python -m pip install -r ai_service\requirements.txt
python -m pip install motmetrics jsonschema pytest
python scripts\check_env.py
```

Nếu PowerShell chặn `Activate.ps1`:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

### Bật CUDA (tùy chọn)

```powershell
.\.venv\Scripts\python.exe -m pip install --force-reinstall torch torchvision `
  --index-url https://download.pytorch.org/whl/cu124
```

## Chạy pipeline

### Video plaza (7 camera)

```powershell
# Smoke test
.\.venv\Scripts\python.exe -m ai_service.app --all-cameras --no-video --limit-seconds 30

# Chạy full (khoảng 1 giờ/camera trên CPU)
.\.venv\Scripts\python.exe -m ai_service.app --all-cameras --no-video
```

### MOT20 (có ground truth để đánh giá)

```powershell
.\.venv\Scripts\python.exe -m ai_service.app `
  --source data\public\MOT20\train\MOT20-02 `
  --camera-id CAM_MOT02 --no-video

.\.venv\Scripts\python.exe -m evaluation.evaluate_tracking `
  --pred artifacts\runs\<run_id>\CAM_MOT02\tracking_results.csv `
  --seq  data\public\MOT20\train\MOT20-02
```

Chi tiết đánh giá: [evaluation/README.md](evaluation/README.md).

## Output (`artifacts/runs/<run_id>/<CAMERA>/`)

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

## Công cụ annotation geometry

Cần trước khi AI sinh được line/zone:

```powershell
# 1. Trích 1 frame + lưới toạ độ cho mỗi camera
.\.venv\Scripts\python.exe scripts\extract_frames.py

# 2. Vẽ zone + line bằng chuột (mỗi camera ~5 phút)
.\.venv\Scripts\python.exe scripts\draw_geometry.py --camera CAM01

# Hoặc để script tự đề xuất line từ dữ liệu người thật
.\.venv\Scripts\python.exe scripts\auto_geometry.py --run <run_id> --report
```

**Phím trong draw_geometry:**

| Phím | Tác dụng |
|---|---|
| `L-click` | Thêm điểm |
| `R-click` | Xoá điểm cuối |
| `z` | Đổi mode ZONE ↔ LINE |
| `f` | Chọn loại đường mới, đỏ cho boundary hoặc vàng cho flow |
| `c` | Chốt shape (giữ cửa sổ mở) |
| `x` | Xoá shape cuối vừa chốt |
| `r` | Reset điểm đang vẽ |
| `i` | Đảo hướng mũi tên IN hoặc FORWARD trước khi chốt line |
| `s` | Lưu file (giữ cửa sổ mở) |
| `q` | Lưu + thoát |

Toạ độ lưu theo pixel của **frame sau resize** (`resize_width: 960` → frame 960×540).

Mỗi camera có một polygon xanh, một đường đỏ dọc cạnh vùng và một đường vàng
cắt ngang luồng người. Mũi tên đỏ chỉ hướng IN vào polygon, mũi tên vàng
chỉ chiều quy ước FORWARD. Chiều ngược lại lần lượt là OUT và REVERSE.
Một người có thể qua cả hai đường. Tính riêng từng loại, không cộng thành tổng số người.
Occupancy tính trực tiếp từ điểm giữa đáy khung nhận diện trong polygon, kể cả frame trống.
Một cạnh chỉ đo phần biên được quan sát. Chưa gán `edge_id` cho các tuyến liên camera.

Cấu hình cũ thiếu `line_type` được đọc là `boundary`. Lệnh `auto_geometry.py --apply`
chỉ cập nhật flow chính `F_<camera>_01`. Kiểm tra lại chiều quy ước sau khi vẽ.

Chạy mẫu 20 giây ở phút 8, 17 và 32 trên cả 7 camera bằng PowerShell.
Mỗi lần chạy khởi tạo lại tracker, nên chỉ so sánh ID trong cùng camera và đoạn.

```powershell
foreach ($offset in 480, 1020, 1920) {
    .\.venv\Scripts\python.exe -m ai_service.app --all-cameras --skip-seconds $offset --limit-seconds 20 --run-id "sample_$offset" --no-video
}
```

Bỏ `--no-video` để xuất video có khung nhận diện và cả hai đường. Khi đối chiếu
các file phát lại, dùng `frame_id` và FPS nguồn để tìm thời điểm trong video.

## Cấu trúc repo

```
ai_service/
├── preprocessing.py    đọc video file / RTSP / thư mục ảnh MOT
├── app.py              pipeline chính: detect → track → motion → line → zone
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

## Tiêu chí hoàn thành P2 ✅

- ✅ Video ≥30s chạy hết không crash
- ✅ `tracking_results.csv` có `track_id`
- ✅ Track tồn tại ≥10 frame
- ✅ `annotated.mp4` xem bằng mắt
- ✅ `run_metadata.json` ghi `fps_processed`

## Kết quả đánh giá AI (MOT20)

| Sequence | Người/frame | MOTA | IDF1 | MAE |
|---|---:|---:|---:|---:|
| MOT20-02 | 36.6 | 39.8% | 46.0% | 16.1 |
| MOT20-05 | 169.4 | 6.8% | 11.6% | 152.1 |

Precision ổn định 62–64%, recall sụp 35.9% → 6.4% khi mật độ tăng 4.6×.
Định lượng lý do cần crowd counting model riêng cho quảng trường đông.

## Ghi chú kỹ thuật

- **Track ID chỉ có ý nghĩa trong 1 camera** — không ghép xuyên camera (thiết kế §6.3).
- **Không cộng mù count giữa các camera** — cần ROI/ownership để tránh đếm trùng (§19).
- **Line đếm cả 2 chiều** — 1 vạch cho IN và OUT, lọc cột `direction` nếu chỉ cần 1 chiều.
- **Synthetic chỉ dùng test pipeline** — không dùng làm kết quả AI (§5.3).
- **MOT20 dùng để đánh giá AI**, không thay thế dữ liệu plaza.
- **`sample_fps: 10`** khớp với video plaza đã nén 10fps → không bỏ frame nào.
- Đổi `configs/app.yaml` thay vì sửa code khi tinh chỉnh threshold.

## Việc tiếp theo

1. Xác nhận line CAM01, CAM03, CAM05, CAM06 có hướng IN/OUT đúng thực tế
2. Đếm occupancy ground truth → `annotations/zone_occupancy_gt.csv`
3. Chạy full pipeline 7 camera → time-series cho F06
4. P6: Kafka producer + Spark Structured Streaming
5. P7: Forecast occupancy/flow
6. P8: Dashboard Streamlit
