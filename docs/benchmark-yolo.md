# So sánh YOLO11n, YOLO11s và YOLO26n trên Plaza

Ngày 14/12/2026 · [Kết quả từng camera (CSV)](benchmark-yolo.csv) · [Thông số, mã kiểm tra và các vòng đo (JSON)](benchmark-yolo.json)

**Giữ YOLO11n làm mốc đối chiếu cho GD3.** YOLO11s có sai số đếm thấp nhất trên ảnh kiểm thử. YOLO26n là ứng viên nên thử tiếp cho streaming vì tốc độ FP16 cao nhất và sai số thấp nhất ở cảnh đông trong mẫu. Cả ba vẫn đếm thiếu ở 15/16 ảnh đông. Chưa đổi trọng số chạy mặc định.

![So sánh sai số theo tập, tốc độ và kết quả bảy camera](benchmark-yolo.png)

## Kết quả đếm người trong vùng

Mỗi ảnh có một số đếm trong polygon của camera đó. Dùng tâm cạnh đáy của hộp người. MAE và RMSE đo bằng người/ảnh, càng thấp càng tốt. Bảng dùng kết quả sau ByteTrack, trừ cột ghi rõ trước tracking.

| Model | MAE trước tracking, 115 ảnh | MAE sau tracking, 115 ảnh | RMSE sau tracking | Ảnh khớp | MAE so với lượt đếm độc lập |
|---|---:|---:|---:|---:|---:|
| YOLO11n | 0,209 | 0,217 | 0,519 | 93/115 | 0,313 |
| YOLO11s | 0,200 | **0,183** | **0,502** | **98/115** | **0,296** |
| YOLO26n | 0,217 | 0,217 | 0,536 | 94/115 | 0,313 |

Cả ba cùng đếm 169 trên 178 lượt trong tập kiểm thử. Sai số tuyệt đối cộng theo ảnh lần lượt là 25, 21 và 25. YOLO11s giảm 16% so với YOLO11n, tương ứng chênh lệch bốn đơn vị sai số trên 115 ảnh. Chưa đủ cơ sở khẳng định thứ hạng ổn định ở phiên khác.

### Từng camera

MAE sau tracking trên 30 ảnh mỗi camera, gồm cả hiệu chỉnh và kiểm thử. F1 bên phải gộp ba clip mỗi camera. Xem riêng từng tập ở [bảng CSV](benchmark-yolo.csv), mục `test` hoặc `calibration`.

| Camera | MAE 11n | MAE 11s | MAE 26n | F1 11n | F1 11s | F1 26n |
|---|---:|---:|---:|---:|---:|---:|
| CAM01 | 1,100 | 0,967 | 0,967 | 80,30% | 77,04% | 75,10% |
| CAM02 | 0,433 | 0,433 | 0,500 | 82,55% | 80,00% | 81,20% |
| CAM03 | 0,800 | 0,767 | 0,800 | 85,28% | 85,13% | 82,05% |
| CAM04 | 0,167 | 0,067 | 0,100 | 90,48% | 90,62% | 89,76% |
| CAM05 | 0,700 | 0,533 | 0,467 | 84,21% | 87,39% | 86,21% |
| CAM06 | 1,033 | 0,967 | 1,000 | 90,48% | 94,38% | 93,02% |
| CAM07 | 0,933 | 0,900 | 0,800 | 68,09% | 62,37% | 60,67% |
| **Gộp toàn bộ** | **0,738** | **0,662** | **0,662** | **82,94%** | **81,88%** | **80,73%** |

### Cảnh đông

16 ảnh có ít nhất 10 người trong vùng, đều thuộc 95 ảnh hiệu chỉnh. Tập kiểm thử không có ảnh trên 7 người. Các số đếm dưới đây là lượt người theo từng ảnh và có thể trùng người qua thời gian hoặc góc nhìn.

| Model | Trước tracking | Sau tracking trên 173 lượt | Thiếu | MAE sau tracking |
|---|---:|---:|---:|---:|
| YOLO11n | 126 | 126 | 47 | 2,9375 |
| YOLO11s | 131 | 128 | 45 | 2,8125 |
| YOLO26n | 132 | 132 | 41 | 2,5625 |

Sau tracking, CAM03 lúc 03:51 lần lượt đếm 7, 7 và 8 so với nhãn chốt 15 và lượt đếm độc lập 14. Ở CAM06 lúc 05:10 cả ba cùng đếm 6 trên 10. Nên gán nhãn hộp, điểm chân và mức che khuất trên một tập cảnh đông mới trước khi chọn model. Nhãn hiện tại chỉ đủ chấm số đếm và lượt qua vạch, chưa thể tính mAP phát hiện người.

## Qua vạch

So khớp một-một theo camera, clip, vạch, hướng và thời gian trong ±5 khung hình. Gộp TP, FP và FN trước khi tính điểm. Bảy clip kiểm thử có tổng cộng 55 nhãn, ít hơn nhiều so với 566 nhãn của 14 clip hiệu chỉnh.

| Model | TP / FP / FN kiểm thử | Precision | Recall | F1 kiểm thử | F1 hiệu chỉnh | F1 cả 21 clip |
|---|---:|---:|---:|---:|---:|---:|
| YOLO11n | 47 / 4 / 8 | 92,16% | 85,45% | 88,68% | 82,34% | 82,94% |
| YOLO11s | 48 / 2 / 7 | 96,00% | 87,27% | 91,43% | 80,90% | 81,88% |
| YOLO26n | 49 / 2 / 6 | 96,08% | 89,09% | 92,45% | 79,48% | 80,73% |

**F1 còn sơ bộ.** Nhãn video ban đầu có dùng quỹ đạo YOLO11n và chưa được người kiểm tra độc lập xác nhận. Bộ nhãn ảnh chốt có AI hỗ trợ phân xử. Xem [nguồn nhãn GD1](danh-gia-plaza.md). Cần rà CAM07 vì F1 gộp của cả ba model đều dưới 70% dù MAE ảnh của YOLO26n tốt hơn.

## Tốc độ detector

Đo riêng `predict` và chuyển kết quả về CPU trên RTX 3050 Ti Laptop GPU, Torch 2.8.0+cu128 và Ultralytics 8.4.208. Mỗi model và mỗi độ chính xác số học chạy ba vòng xoay thứ tự model. Mỗi vòng khởi động 5 lô rồi đo 30 lô, mỗi lô gồm một ảnh từ từng camera theo thứ tự thời gian trong bộ mẫu. Các ảnh trong lô có thể khác thời điểm. Đồng bộ CUDA khi đo. FPS là tổng ảnh chia tổng thời gian, p50 và p95 là độ trễ của một lô 7 ảnh.

| Model | FP16 ảnh/s | FP16 p50 / p95 (ms) | FP32 ảnh/s | FP32 p50 / p95 (ms) |
|---|---:|---:|---:|---:|
| YOLO11n | 142,21 | 44,49 / 57,88 | 116,35 | 58,67 / 69,33 |
| YOLO11s | 110,21 | 63,42 / 66,05 | 63,82 | 108,71 / 115,35 |
| YOLO26n | 167,54 | 41,17 / 46,86 | 119,24 | 58,06 / 60,80 |

YOLO11n FP16 dao động 119,45–159,02 ảnh/s qua ba vòng. Đo trên ảnh đã giải mã trong RAM. Chưa bao gồm đọc video, JPEG, HTTP, tracking, Kafka, Spark hoặc lưu trữ. Không dùng kết quả này để kết luận cả hệ thống đạt 70 ảnh/s. Với FP32, YOLO11s đã dưới mục tiêu ngay ở detector. Trước khi thay model, cần so YOLO26n với YOLO11n bằng [benchmark toàn pipeline GD3](benchmark-gd3.md) và kiểm tra thêm sự kiện qua vạch trên dữ liệu độc lập.

## Cách tái lập

Dùng video nguồn và [bộ nhãn](gan-nhan.md) của `session_001`. Chia trước và sau tick 10000 như GD1. Đọc đúng khung gốc từ manifest, hạ về 960 × 540, lớp người, ngưỡng 0,30, IoU 0,50, batch tối đa 12, FP16 cho phép đo chất lượng. Giữ polygon, line và ByteTrack mặc định cho cả ba. Lấy tối đa 36 khung trước mỗi mẫu và 10 khung sau clip, ghép đoạn liên tiếp và khởi tạo lại tracker ở khoảng ngắt. Đã kiểm tra SHA-256 chuỗi ảnh từng camera giống nhau ở cả ba model, 21.300 khung mỗi model. Kết quả YOLO11n khớp số đếm GD1 trên 210/210 ảnh. Chỉ xử lý các đoạn liên quan tới nhãn, chưa chạy lại toàn bộ 35 phút.

Từ thư mục gốc, dùng môi trường đã cài các thư viện AI, CUDA, matplotlib, pandas và pytest. Đặt ba tệp `yolo11n.pt`, `yolo11s.pt`, `yolo26n.pt` trong `artifacts/models/`. Lần chạy này dùng Torch của GD1 trong `.venv/gpu_run`.

```powershell
$p = ".\.venv\Scripts\python.exe"
if (Test-Path .venv/gpu_run) {
    $env:PYTHONPATH = (Resolve-Path .venv/gpu_run).Path + ";" + (Get-Location).Path
}
& $p -m evaluation.benchmark_plaza_models
& $p -m evaluation.time_plaza_models
& $p -m evaluation.score_plaza_models
& $p -m evaluation.report_plaza_models
& $p -m evaluation.plot_plaza_models
& $p -m pytest tests/test_plaza_models.py tests/test_evaluate_plaza.py -q
```

Kết quả chi tiết ở `artifacts/runs/plaza_models/`. Tệp `timings.csv` có 540 lượt đo, `summary.json` có số liệu theo từng tập, từng camera và vạch. Dữ liệu gốc, trọng số và hộp dự đoán nằm ngoài Git.
