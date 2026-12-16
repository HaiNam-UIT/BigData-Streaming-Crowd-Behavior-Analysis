# YOLO26n fine-tune trên Ground Truth GD1

Ngày 15/12/2026 · [Thí nghiệm V7](plaza-yolo26n-finetune.md) · [Bảng theo camera và tập](benchmark-gd1-v7.csv) · [Chi tiết từng clip và vạch](benchmark-gd1-v7-clips.csv) · [Thông số và kết quả](benchmark-gd1-v7.json)

[Rà soát 4 lượt CAM07 và nguyên nhân 96 lượt chưa khớp trên 21 clip](benchmark-gd1-v7-audit.md)

[Kết quả sau sửa đếm khi che khuất và rà 13 lượt nghi thiếu nhãn](plaza-occlusion.md)

## Kết quả kiểm thử

**Ưu tiên V7 khi đếm người trong vùng.** Sau ByteTrack, tổng sai số tuyệt đối trên 115 ảnh giảm từ 25 xuống 20 người so với mỗi model gốc. MAE giảm 20%. So riêng với YOLO26n pretrained, V7 tốt hơn trên 9 ảnh, bằng trên 102 ảnh và kém hơn trên 4 ảnh. MAE so với lượt đếm riêng cũng giảm từ 0,313 xuống 0,287.

| Model | MAE trước tracking | MAE sau tracking | RMSE sau tracking | Khớp / thiếu / thừa (ảnh) | Tổng dự đoán / nhãn |
|---|---:|---:|---:|---:|---:|
| YOLO11n | 0,209 | 0,217 | 0,519 | 93 / 14 / 8 | 169 / 178 |
| YOLO26n gốc | 0,217 | 0,217 | 0,536 | 94 / 14 / 7 | 169 / 178 |
| YOLO26n V7 | 0,165 | **0,174** | **0,457** | 97 / 10 / 8 | 176 / 178 |

**YOLO26n pretrained đạt F1 cao nhất trên 7 clip kiểm thử.** V7 khớp thêm một lượt nhưng phát sinh thêm bốn dự đoán không khớp. Ở vạch đỏ, V7 và YOLO26n gốc cùng khớp 25, thừa 1, thiếu 3. Chênh lệch đến từ vạch vàng.

| Model | TP / FP / FN | Precision | Recall | F1 gộp | F1 đỏ | F1 vàng |
|---|---:|---:|---:|---:|---:|---:|
| YOLO11n | 47 / 4 / 8 | 92,16% | 85,45% | 88,68% | 90,91% | 86,27% |
| YOLO26n gốc | 49 / 2 / 6 | 96,08% | 89,09% | **92,45%** | 92,59% | 92,31% |
| YOLO26n V7 | 50 / 6 / 5 | 89,29% | **90,91%** | 90,09% | 92,59% | 87,72% |

CAM07 chiếm 4/6 dự đoán không khớp của V7 ở tập kiểm thử. Cả bốn thuộc vạch vàng trong `CAM07_t19100_f19111.mp4`, tại giây 3,1, 26,7, 42,4 và 45,7 (khung nguồn 19142, 19378, 19535 và 19568). Khung lân cận cho thấy người đi qua gần đầu vạch, có chỗ chân bị che. Cần kiểm tra điểm chân và giới hạn đoạn đếm trước khi kết luận model đếm nhầm hay nhãn thiếu. Giữ nguyên nhãn và ngưỡng cho cả ba model.

### Từng camera trên tập kiểm thử

Mỗi camera có một clip kiểm thử. MAE tính sau tracking. V7 giảm sai số đếm nhiều nhất ở CAM02 so với YOLO26n gốc, nhưng sai số tăng ở CAM05 và CAM06. Chỉ CAM07 có F1 khác giữa hai phiên bản YOLO26n. Trong gói kết quả, `cam07.jpg` hiển thị ba khung hình cách nhau 0,5 giây cho mỗi lượt cần kiểm tra.

| Camera | Ảnh | MAE 11n | MAE 26n | MAE V7 | F1 11n | F1 26n | F1 V7 |
|---|---:|---:|---:|---:|---:|---:|---:|
| CAM01 | 17 | 0,235 | 0,176 | 0,176 | 84,21% | 88,89% | 88,89% |
| CAM02 | 17 | 0,471 | 0,588 | 0,353 | 94,74% | 94,74% | 94,74% |
| CAM03 | 17 | 0,118 | 0,176 | 0,000 | 84,85% | 88,24% | 88,24% |
| CAM04 | 17 | 0,235 | 0,176 | 0,118 | 100% | 100% | 100% |
| CAM05 | 16 | 0,063 | 0,000 | 0,063 | 100% | 100% | 100% |
| CAM06 | 16 | 0,125 | 0,125 | 0,250 | 85,71% | 100% | 100% |
| CAM07 | 15 | 0,267 | 0,267 | 0,267 | 88,89% | 88,89% | 71,43% |

## Toàn bộ 210 ảnh và 21 clip

Mỗi dòng camera gộp 30 ảnh và 3 clip, gồm cả hiệu chỉnh và kiểm thử. MAE đo bằng người/ảnh, càng thấp càng tốt. F1 càng cao càng tốt.

| Camera | MAE 11n | MAE 26n | MAE V7 | F1 11n | F1 26n | F1 V7 |
|---|---:|---:|---:|---:|---:|---:|
| CAM01 | 1,100 | 0,967 | 0,533 | 80,30% | 75,10% | 82,56% |
| CAM02 | 0,433 | 0,500 | 0,267 | 82,55% | 81,20% | 76,30% |
| CAM03 | 0,800 | 0,800 | 0,500 | 85,28% | 82,05% | 86,57% |
| CAM04 | 0,167 | 0,100 | 0,133 | 90,48% | 89,76% | 90,08% |
| CAM05 | 0,700 | 0,467 | 0,467 | 84,21% | 86,21% | 88,14% |
| CAM06 | 1,033 | 1,000 | 0,733 | 90,48% | 93,02% | 87,23% |
| CAM07 | 0,933 | 0,800 | 0,600 | 68,09% | 60,67% | 70,97% |
| **Gộp** | 0,738 | 0,662 | **0,462** | **82,94%** | 80,73% | 82,36% |

V7 khớp 502/621 lượt, có 96 lượt thừa và 119 lượt bỏ sót. YOLO11n có 462 lượt khớp, 31 thừa và 159 bỏ sót. YOLO26n gốc có 444 lượt khớp, 35 thừa và 177 bỏ sót. Tập hiệu chỉnh chiếm 566/621 lượt nên thứ hạng gộp khác thứ hạng trên 55 lượt kiểm thử.

Trong 16 ảnh đông có ít nhất 10 người trong vùng, MAE lần lượt là 2,938, 2,563 và 1,813. V7 đếm 144/173 lượt người theo ảnh, vẫn thiếu ở 15/16 ảnh. Cả 16 ảnh thuộc tập hiệu chỉnh. Tập kiểm thử có tối đa 7 người trong vùng nên cần thêm cảnh đông độc lập.

## Tốc độ phát hiện người

Mỗi batch gồm 7 ảnh đã giải mã, mỗi camera một ảnh. Đo 3 vòng, đổi thứ tự model mỗi vòng, khởi động bằng 5 batch trước khi đo 30 batch cho mỗi model và mỗi mức chính xác. Tổng cộng 540 batch có đo thời gian. Thông lượng tính bằng tổng số ảnh chia tổng thời gian. p50 và p95 là thời gian xử lý cả batch, gồm cả chuyển kết quả về CPU và đồng bộ CUDA.

| Model | FP16 ảnh/s mỗi vòng | FP16 ảnh/s gộp | FP16 p50 / p95 (ms) | FP32 ảnh/s gộp | FP32 p50 / p95 (ms) |
|---|---|---:|---:|---:|---:|
| YOLO11n | 56,17 / 147,05 / 163,44 | 97,65 | 47,18 / 98,93 | 112,33 | 60,90 / 70,87 |
| YOLO26n gốc | 151,11 / 159,09 / 151,01 | 153,64 | 43,77 / 56,90 | 111,68 | 60,92 / 71,19 |
| YOLO26n V7 | 163,00 / 149,23 / 155,27 | 155,63 | 42,98 / 58,58 | 114,33 | 59,45 / 70,36 |

Vòng FP16 đầu của YOLO11n có batch kéo dài 623,48 ms. Giữ nguyên các lần đo nên số gộp bị ảnh hưởng mạnh. Hai bản YOLO26n có tốc độ gần nhau. Riêng detector V7 vượt mức 70 ảnh/s ở cả ba vòng FP16. Vẫn cần đo toàn hệ thống với giải mã video, ByteTrack, truyền dữ liệu, Kafka và Spark để xác nhận khả năng chạy 7 camera × 10 FPS.

## Thiết kế phép đo

Mỗi camera đóng góp 30 ảnh và 3 clip dài 60 giây ở 10 FPS. Dùng phần video nguồn ứng với manifest GD1, thêm tối đa 36 khung hình trước mỗi mẫu và 10 khung hình sau mỗi clip để tracker có ngữ cảnh. Ghép các đoạn liền nhau, khởi tạo lại ByteTrack tại khoảng ngắt và chỉ chấm đúng thời điểm có nhãn. Tổng 21.300 khung hình mỗi model, gồm 12.600 khung thuộc các clip. Phạm vi này nhỏ hơn toàn bộ phiên 35 phút.

- So sánh `artifacts/models/yolo11n.pt`, `artifacts/models/yolo26n.pt` và `artifacts/runs/plaza_yolo26n_v7/fine_tune/weights/best.pt`. Cùng GPU RTX 3050 Ti, Torch 2.8.0+cu128, Ultralytics 8.4.208, FP16, lớp person, ảnh 960 × 540, confidence 0,30, IoU 0,50, tối đa 300 hộp và batch tối đa 12.
- Chạy suy luận mới cho V7. Hai model gốc dùng lại hộp dự đoán của [benchmark trước](benchmark-yolo.md). Đối chiếu SHA-256 trọng số, cấu hình, phiên bản thư viện và chuỗi ảnh sau khi giải mã ở từng camera. Tính lại tracking và điểm từ các hộp cho cả ba. Với hai model gốc, so sánh từng dòng số đếm và từng lượt ghép với lần trước.
- Tập hiệu chỉnh trước tick 10.000 gồm 95 ảnh và 14 clip. Tập kiểm thử từ tick 10.000 có 115 ảnh và 7 clip, mỗi camera một clip. Cùng một phiên quay với V7. Mọi ảnh train V7 cách các mẫu GD1 ít nhất 4,1 giây theo timeline chung. Điểm GD1 của hai model gốc đã từng được xem khi thiết kế hệ thống.
- Dùng tâm cạnh đáy của hộp để đếm người trong polygon, tính sai số sau tracking theo từng ảnh. Khác với phép đo 42 ảnh test V7 đếm toàn khung, GD1 không có nhãn hộp từng người để tính mAP. Nhãn ảnh dùng bản chốt trong `gt_v1/final/`. Cột `review_mae` đối chiếu với lượt đếm riêng trong `independent_review/`.
- Ghép một-một theo camera, clip, vạch, hướng và thời gian ±5 khung hình, tương đương ±0,5 giây. Cộng TP, FP, FN trước khi tính precision, recall và F1. Mỗi clip có vạch đỏ IN/OUT và vàng FORWARD/REVERSE. F1 để trống nếu không có cả nhãn lẫn dự đoán. Một người có thể qua cả hai vạch hoặc xuất hiện trên nhiều camera.
- **Điểm qua vạch còn sơ bộ.** Bộ 621 lượt có dùng quỹ đạo YOLO11n khi gán nhãn, có thể tạo lợi thế cho model này. Cả 21 clip còn thiếu xác nhận độc lập của con người. Xem [nguồn nhãn](danh-gia-plaza.md).

## Chạy lại

Dùng video, nhãn GD1 và thư mục thí nghiệm Plaza V7 nguyên gốc tại repo. Cần `dataset/lock.json` và `test/metrics.json` của lần fine-tune để đối chiếu nguồn trọng số và thời gian. Dùng thư mục đầu ra mới cho mỗi lượt.

```powershell
$p = ".\.venv\Scripts\python.exe"
$env:PYTHONPATH = (Resolve-Path .venv/gpu_run).Path + ";" + (Get-Location).Path
$env:YOLO_OFFLINE = "true"
$env:OMP_NUM_THREADS = "2"
$env:MKL_NUM_THREADS = "2"
$env:OPENBLAS_NUM_THREADS = "1"
& $p -m evaluation.benchmark_gd1_v7 --reuse-baselines --out artifacts/runs/plaza_gd1_v7_repeat
& $p -m pytest tests/test_gd1_v7.py tests/test_plaza_models.py tests/test_evaluate_plaza.py tests/test_yolo26_tuning.py -q
```

Bỏ `--reuse-baselines` để chạy lại suy luận cả ba model từ video. Khi dùng tùy chọn này, cần có thư mục `artifacts/runs/plaza_models/` của lần trước. Mở `index.html` trong thư mục kết quả để lọc theo tập, camera và loại vạch. Mỗi model có `photos.csv` chứa số đếm trước và sau tracking và `matches.csv` ghi chi tiết những lượt khớp, thừa và bỏ sót.
