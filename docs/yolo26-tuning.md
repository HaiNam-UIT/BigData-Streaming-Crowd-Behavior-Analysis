# YOLO26n và ByteTrack trên 7 camera Plaza

15/12/2026 · [Benchmark ba model](benchmark-yolo.md) · [10 cấu hình](yolo26-grid.csv) · [Theo camera](yolo26-tuning.csv) · [Tham số và tốc độ](yolo26-tuning.json)

**Chưa nên thay cấu hình chạy chính.** Khi giảm ngưỡng để bắt thêm người, số đếm trên ảnh đông cải thiện nhưng số ảnh đếm dư trong tập kiểm thử tăng từ 7 lên 12. Cả hai cấu hình trong báo cáo đều dùng YOLO26n. Hệ thống GD3 vẫn dùng YOLO11n.

## Cách chọn

Giữ nguyên trọng số, vùng đếm, vạch, cách xác nhận qua vạch và bộ nhãn GD1. Chạy YOLO26n FP16, 960 × 540, batch tối đa 12. Dùng cùng dự đoán trước NMS cho hai mức IoU 0,50 và 0,65. Giữ hộp từ ngưỡng 0,10 rồi lọc theo điểm trước khi chuyển sang tracker. Kết quả NMS ở ngưỡng 0,30 và IoU 0,50 khớp từng hộp với lần chạy gốc trên 21.300 khung hình. Đã kiểm tra mã SHA-256 ảnh đầu vào trên cả 7 nguồn. Khởi tạo lại tracker tại mỗi đoạn rời, lấy tối đa 36 khung trước mỗi mẫu và 10 khung sau clip.

Ở mỗi mức IoU, chạy 5 bộ tham số, cố định `track_low_thresh=0.10` và `track_buffer=30`.

| Tên | Confidence | track_high_thresh | new_track_thresh | match_thresh | fuse_score |
|---|---:|---:|---:|---:|---|
| default | 0,30 | 0,25 | 0,25 | 0,80 | Bật |
| recover | 0,10 | 0,25 | 0,25 | 0,80 | Bật |
| moderate | 0,15 | 0,20 | 0,25 | 0,75 | Tắt |
| low | 0,10 | 0,15 | 0,20 | 0,70 | Tắt |
| strict | 0,10 | 0,20 | 0,30 | 0,65 | Tắt |

Chỉ dùng 95 ảnh và 14 clip trước tick 10000 để lựa chọn. Loại ứng viên nếu F1 qua vạch giảm hoặc MAE 16 ảnh có từ 10 người tăng so với `default_50`. Ưu tiên MAE nhỏ nhất trên 95 ảnh, sau đó F1 cao hơn, ít ảnh đếm dư hơn rồi đến MAE cảnh đông. Đã ghi `selection.json` với `low_65` trước khi chấm lại 115 ảnh và 7 clip còn lại. Tập kiểm thử này từng được xem trong benchmark trước, chưa phải dữ liệu mới.

## So sánh sau tracking

| Phép đo | YOLO26n gốc | low_65 |
|---|---:|---:|
| MAE 95 ảnh hiệu chỉnh | 1,2000 | 0,9789 |
| MAE 16 ảnh đông trong tập hiệu chỉnh | 2,5625 | 2,2500 |
| Đếm trên 173 lượt ở 16 ảnh đông | 132 | 143 |
| F1 qua vạch 14 clip hiệu chỉnh | 79,48% | 83,17% |
| MAE 115 ảnh kiểm thử | 0,2174 | 0,2435 |
| RMSE 115 ảnh kiểm thử | 0,5357 | 0,6043 |
| MAE với số đếm độc lập trên 115 ảnh | 0,3130 | 0,3565 |
| Ảnh kiểm thử thiếu / khớp / dư | 14 / 94 / 7 | 10 / 93 / 12 |
| TP / FP / FN trên 7 clip kiểm thử | 49 / 2 / 6 | 49 / 4 / 6 |
| F1 kiểm thử vạch đỏ | 92,59% | 92,59% |
| F1 kiểm thử vạch vàng | 92,31% | 88,89% |
| F1 kiểm thử cả hai vạch | 92,45% | 90,74% |
| MAE gộp 210 ảnh | 0,6619 | 0,5762 |
| F1 gộp 21 clip | 80,73% | 83,84% |

**Cẩn thận với số gộp.** Tập hiệu chỉnh chứa 566/621 lượt qua vạch và toàn bộ 16 ảnh đông. Tập kiểm thử chỉ có 55 lượt qua vạch và tối đa 7 người trong vùng trên một ảnh. Nhãn video ban đầu dùng quỹ đạo YOLO11n, còn chờ kiểm chứng độc lập. Ghép cùng camera, clip, vạch, hướng và dung sai ±5 khung hình. Các lượt báo dư là dự đoán chưa khớp nhãn, có thể do thời điểm hoặc do nhãn.

| Camera | MAE kiểm thử gốc → thử | F1 kiểm thử gốc → thử | Số đếm ở nhóm đông gốc → thử / nhãn |
|---|---:|---:|---:|
| CAM01 | 0,1765 → 0,1176 | 88,89% → 88,89% | 7 → 7 / 11 |
| CAM02 | 0,5882 → 0,7059 | 94,74% → 94,74% | Không có mẫu |
| CAM03 | 0,1765 → 0,1176 | 88,24% → 84,85% | 61 → 68 / 76 |
| CAM04 | 0,1765 → 0,2353 | 100% → 100% | Không có mẫu |
| CAM05 | 0 → 0 | 100% → 100% | Không có mẫu |
| CAM06 | 0,1250 → 0,2500 | 100% → 100% | 40 → 42 / 55 |
| CAM07 | 0,2667 → 0,2667 | 88,89% → 83,33% | 24 → 26 / 31 |

Ở CAM03 lúc 03:51, số đếm tăng từ 8 lên 11 với nhãn 15. Lúc 05:33, số đếm tăng từ 10 lên 13 với nhãn 10. Tăng tổng 11 lượt trong nhóm đông không đồng nghĩa nhận đúng thêm 11 người. Chưa có nhãn hộp từng người. Hai lượt dư ở CAM07 trên vạch vàng thuộc khung gốc 19453 và 19567. Khi gộp 21 clip, số dự đoán dư tăng từ 35 lên 80, trong đó CAM02 tăng từ 17 lên 42.

## Độ trễ trên RTX 3050 Ti

Đọc trước 40 tick đồng bộ từ 4670, batch 7, FP16. Khởi động cả hai đường suy luận bằng 40 lô mỗi cấu hình. Mỗi vòng khởi tạo tracker riêng, bỏ 10 tick đầu, đo 30 tick tiếp. Chạy 4 vòng đảo thứ tự. Tính FPS trên tổng thời gian 120 lô mỗi cấu hình. Đo từ ảnh trong RAM đến khi có track. Chưa gồm giải mã, JPEG, HTTP, Kafka, Spark, bộ đếm và lưu trữ.

| Đo sau khởi động | Gốc | low_65 |
|---|---:|---:|
| Detector, ảnh/s | 155,40 | 157,52 |
| Detector và ByteTrack, ảnh/s | 122,00 | 116,84 |
| p50 / p95 mỗi lô, ms | 55,38 / 67,40 | 57,79 / 67,19 |

Lần đo đầu chỉ khởi động 10 lô mỗi vòng. Cấu hình gốc đạt 46,27 ảnh/s ở vòng đầu rồi 122,87–126,56 ở ba vòng sau. Đã lưu riêng `paired_speed_first.csv`, `summary_first.json` và đo lại cả hai với bước khởi động dài hơn. Không suy ra khả năng đạt 70 FPS toàn hệ thống từ số liệu này.

## Chạy lại

Cần video, bộ nhãn, môi trường CUDA và kết quả YOLO26n ở `artifacts/runs/plaza_models` theo [benchmark ban đầu](benchmark-yolo.md). Chạy từ gốc repository.

```powershell
$p = ".\.venv\Scripts\python.exe"
$env:PYTHONPATH = (Resolve-Path .venv/gpu_run).Path + ";" + (Get-Location).Path
& $p -m evaluation.cache_yolo26
& $p -m evaluation.tune_yolo26
& $p -m evaluation.time_yolo26
& $p -m evaluation.report_yolo26
& $p -m pytest tests/test_yolo26_tuning.py tests/test_plaza_models.py -q
```

Bảng từng ảnh, từng lượt qua vạch và các lô đo nằm tại `artifacts/runs/yolo26_tuning/`. Không thay cấu hình dịch vụ hoặc nhãn gốc. Trước khi thử triển khai cần thêm mẫu đông ngoài phiên hiện tại và rà các lượt chưa khớp ở CAM02, CAM07.
