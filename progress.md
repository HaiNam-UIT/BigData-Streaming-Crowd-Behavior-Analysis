# SE363 · Bàn giao đồ án phân tích đám đông đa camera

Cập nhật ngày 13/12/2026 · Nhánh `gd1-8/zone-occupancy` · Mốc mã nguồn `51c2134`

**Nhóm đang ở GD1.10.** Đã chạy bộ đếm và đánh giá sơ bộ trên 7 camera. Còn thiếu nhãn do người kiểm tra độc lập xác nhận. Bạn phụ trách code có thể bắt đầu **GD2.1 – tách YOLO khỏi CLI** ngay trong lúc bạn phụ trách dữ liệu rà nhãn.

## Bắt đầu trên máy khác

Ở thời điểm bàn giao, `main` mới đến GD1.7. Nếu đã clone repo, lấy nhánh làm việc từ thư mục gốc bằng PowerShell.

```powershell
git status -sb
git fetch origin
git switch gd1-8/zone-occupancy
git pull --ff-only origin gd1-8/zone-occupancy
Get-Content progress.md -Encoding utf8
```

Nếu máy có thay đổi chưa lưu, kiểm tra chúng trước khi chuyển nhánh. [README](README.md#roadmap) là checklist GD1–GD6. [Hướng dẫn chạy](docs/chay-du-an.md) có lệnh tạo môi trường Python 3.11, cài thư viện và chạy thử. Lần kiểm tra tại mốc trên có **76 test đạt**.

## Việc tiếp theo cho người viết code

**GD2.1** bắt đầu tại `run_inference()` trong [ai_service/app.py](ai_service/app.py). Hiện hàm này nạp YOLO, đọc frame và gọi `model.track(persist=True)` khi bật tracking hoặc `model.predict()` khi tắt tracking.

1. Lưu kết quả CLI hiện tại cho một bộ frame cố định. Ghi lại nguồn, frame, trọng số, thiết bị và ngưỡng trong [configs/app.yaml](configs/app.yaml). Mặc định dùng YOLO11n, lớp người 0, `imgsz=960`, confidence 0,30 và IoU 0,50.
2. Tách phần nạp mô hình và phát hiện người vào `ai_service/detector.py` để CLI và API dùng chung. Giữ đường chạy có tracking hoạt động. Mỗi camera cần trạng thái ByteTrack riêng, kể cả khi các ảnh cùng đi qua một detector.
3. So sánh trước và sau trên cùng frame, gồm số người, bounding box, confidence và liên kết với `camera_id`, `frame_id`, `timestamp`. Kiểm tra cả ảnh không có người. Chạy lại test và lưu bằng chứng trước khi đánh dấu GD2.1.

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
# Khi đã có video CAM01 và trọng số
.\.venv\Scripts\python.exe -m ai_service.app --camera-id CAM01 --limit-seconds 10
```

**Sau GD2.1** mới triển khai FastAPI, nạp model một lần và thêm `/health`, `/detect`, `/detect/batch`, `/metrics`. Mục tiêu 7 × 10 = 70 FPS chưa được đo cho API. Xem [tiêu chí nghiệm thu](docs/trien-khai.md).

## Việc tiếp theo cho người kiểm tra dữ liệu

**GD1.10 còn mở.** Trên máy bàn giao, thư mục `independent_review` đã được tạo nhưng chưa có ảnh hay clip nào được người kiểm tra xác nhận. Trước khi mở báo cáo hoặc nhãn AI, chạy [Streamlit ẩn đáp án](docs/gan-nhan.md#blind-review) ở cổng 8502. Cổng localhost trên máy người khác không tự mở khi pull GitHub.

- Đếm lại 210 ảnh, mỗi camera 30 ảnh. Xét điểm giữa hai chân trong hoặc trên viền xanh. Phân biệt số 0 với ô chưa nhập.
- Xem đủ 21 clip, mỗi camera 3 clip × 60 giây. Ghi từng lượt đổi phía giữa hai chấm. Vạch đỏ dùng IN/OUT, vạch vàng dùng FORWARD/REVERSE. Xác nhận cả clip 0 lượt.
- Sau khi hoàn tất, chạy `python -m evaluation.compare_readings --human` trong môi trường dự án. Rà các bất đồng trên video gốc, thống nhất nhãn, rồi chạy lại [báo cáo GD1.10](docs/danh-gia-plaza.md). Giữ riêng kết quả AI ban đầu và kết quả do người kiểm tra ghi.

### Dữ liệu cần lấy riêng từ máy đã chạy

GitHub chứa mã, cấu hình, kiểm thử và tài liệu. Các đường dẫn sau bị bỏ qua theo [giải thích trong .gitignore](.gitignore). Chỉ lấy dữ liệu cần cho phần việc của mình.

| Tác vụ | Tệp hoặc thư mục cục bộ |
|---|---|
| Gán nhãn bằng Streamlit | `data/own_data/plaza_01/session_001/annotations/gt_v1/` gồm ảnh, clip, manifest, geometry và CSV |
| Chạy YOLO trên video Plaza | `data/own_data/plaza_01/session_001/processed/` và `artifacts/models/yolo11n.pt` |
| Chạy lại bộ đếm từ quỹ đạo đã lưu | `artifacts/runs/full_35m_7cam/CAM01` đến `CAM07`, mỗi thư mục cần `tracking_results.csv` và `run_metadata.json`, cùng bộ `gt_v1` |
| Đối chiếu tự động lần hai | Video nguồn, manifest, geometry và `artifacts/models/yolo26n.pt` |
| Xem báo cáo đã xuất | `artifacts/runs/gd1_10/`, gồm `current/`, `review_2/index.html` và `blind/model_comparison/` |

## Những điều cần giữ khi phát triển tiếp

- **Thời gian** — 7 video Plaza dài khoảng 35 phút, 10 FPS. CLI hiện xử lý lần lượt từng camera. Ghép theo timestamp chung, dùng frame nguồn để mở video. CAM07 thiếu hình ở tick 8378. Không ghi số người bằng 0 cho frame bị thiếu. Xem [timeline và độ lệch từng camera](docs/camera.md) cùng [cấu hình nguồn](producer/video_sources.yaml).
- **Đếm người** — Đã kiểm tra hướng cả 7 camera. [Bộ đếm](ai_service/virtual_line.py) dùng [cấu hình hiện tại](configs/geometry.yaml) với thời gian xác nhận 0,3 giây, nối khoảng mất dấu tối đa 0,6 giây có điều kiện và chống đếm lặp 1 giây theo ID và vạch. Không cộng các camera để suy ra số người duy nhất trong quảng trường.
- **Đánh giá** — Chia tập theo tick chung 10000, ghép lượt một đối một trong ±5 frame. Giữ tập kiểm thử riêng khi chỉnh ngưỡng. Bản nhãn AI dùng quỹ đạo của chính hệ thống nên các số liệu bên dưới chỉ là sơ bộ.

### Kết quả để đối chiếu sau khi gán nhãn độc lập

- Sau rà soát CAM03, còn 621 lượt từ 624 nhãn ban đầu. Trên 115 ảnh kiểm thử, MAE 0,209 và RMSE 0,528 người. Trên cùng 55 nhãn của 7 clip kiểm thử, F1 tăng từ 88,46% lên 88,68%. Bộ đếm mới khớp thêm 1 lượt CAM03 nhưng cũng thêm 1 lượt dư CAM02.
- Toàn bộ quỹ đạo 7 video có 3.067 lượt qua hai loại vạch so với 2.863 trước đó. Chỉ 21 clip có nhãn. Chưa xác minh toàn bộ 204 lượt tăng thêm.
- Lượt đọc riêng bằng YOLO26n và BoT-SORT trùng số đếm ở 120/210 ảnh, khớp 397 lượt qua vạch. Hai mô hình có thể cùng bỏ sót người bị che. Ưu tiên rà CAM01, CAM03 khi nhiều người đi sát nhau, CAM02 khi chân bị che và CAM07 khi mất dấu. Xem [phân tích chi tiết](docs/danh-gia-plaza.md#gd110-review).

## Hướng đi đến cuối kỳ

Mục tiêu SE363 là một hệ thống AI xử lý luồng gần thời gian thực có thể mở rộng. **GD3** đưa luồng qua Kafka, Spark Structured Streaming và lưu trữ. **GD4** dùng Homography để xử lý vùng chồng lấn. **GD5** dự báo và phát hiện bất thường. **GD6** hoàn thiện dashboard, đo độ trễ, throughput và khả năng mở rộng. Global ID và Person Re-ID nằm ngoài MVP. Xem [thiết kế tổng thể](PROJECT_DESIGN_AND_DATA.md).

## Gợi ý gửi Codex khi nhận việc

> Đọc progress.md, README.md và docs/trien-khai.md. Kiểm tra nhánh, git status và dữ liệu có sẵn. Bắt đầu GD2.1 từ run_inference trong ai_service/app.py. Giữ hành vi CLI và trạng thái tracking riêng từng camera. Ghi rõ phần đã kiểm thử, phần thiếu dữ liệu và cập nhật progress.md khi bàn giao.
