# YOLO26n trên Plaza V7

[Ảnh và cách chia tập](plaza-yolo26n-data.md) · [Lịch sử nhãn](duyet-bbox.md) · [CSV theo camera](plaza-yolo26n-comparison.csv) · [CSV từng ảnh](plaza-yolo26n-per_image.csv)

## Kết quả test

**YOLO26n sau fine-tune giảm sai số đếm toàn khung trên cả 7 camera.** MAE giảm 74,54%. Trong 42 ảnh có 37 ảnh giảm sai số tuyệt đối, 3 ảnh giữ nguyên và 2 ảnh tăng. Model phát hiện thêm 583 hộp khớp nhưng cũng tạo thêm 213 hộp không khớp ở cùng ngưỡng 0,30. Vì vậy cần xem cả precision và recall khi đánh giá kết quả đếm.

| Chỉ số | Pretrained | Fine-tuned |
|---|---:|---:|
| mAP50–95 | 50,72% | 60,50% |
| mAP50 | 73,61% | 87,27% |
| Precision | 95,71% | 84,46% |
| Recall | 44,44% | 78,57% |
| F1 | 60,70% | 81,41% |
| Hộp khớp / thừa / bỏ sót | 759 / 34 / 949 | 1.342 / 247 / 366 |
| MAE (người/ảnh) | 21,79 | 5,55 |
| RMSE (người/ảnh) | 26,72 | 7,42 |

Trong 646 hộp có phần giao với một hộp khác chiếm ít nhất 35% diện tích hộp nhỏ hơn, recall tăng từ 305/646 (47,21%) lên 486/646 (75,23%). Đây là chỉ số cho nhóm hộp chồng nhau. Mức che khuất thực tế chưa được gán nhãn riêng.

| Camera | Số hộp nhãn | mAP50–95 trước → sau | MAE trước → sau |
|---|---:|---:|---:|
| CAM01 | 392 | 42,33% → 52,52% | 46,83 → 10,50 |
| CAM02 | 136 | 65,10% → 74,84% | 3,83 → 3,00 |
| CAM03 | 270 | 55,30% → 64,96% | 22,67 → 3,67 |
| CAM04 | 305 | 36,36% → 46,67% | 34,17 → 14,00 |
| CAM05 | 96 | 81,38% → 81,16% | 1,17 → 1,00 |
| CAM06 | 223 | 58,01% → 64,45% | 15,33 → 3,17 |
| CAM07 | 286 | 53,93% → 64,77% | 28,50 → 3,50 |

CAM05 là camera duy nhất giảm nhẹ mAP50–95. CAM04 còn sai số đếm cao nhất. Thời gian suy luận trung bình do validator ghi nhận lần lượt là 8,6 và 8,9 ms/ảnh. Một lượt đo ngắn chưa đủ để kết luận về khác biệt tốc độ.

Huấn luyện hoàn tất 20 epoch trong khoảng 402 giây. Epoch 20 đạt mAP50–95 validation cao nhất 60,11%. Thư mục cục bộ `artifacts/runs/plaza_yolo26n_v7/` chứa `fine_tune/weights/best.pt`, `test/index.html` để đối chiếu dự đoán với nhãn và `plaza_yolo26n_v7_results.zip` để xem trên máy khác. Trước khi thay model trong pipeline, cần đánh giá tiếp trên video với ByteTrack, polygon và vạch đếm hiện tại.

Đã [đối chiếu V7 với YOLO11n và YOLO26n gốc trên GD1](benchmark-gd1-v7.md) để đo riêng sai số trong polygon và lượt qua vạch.

## Phương pháp

Ngày 15/12/2026, hệ thống tự động duyệt nhãn V7 cho thí nghiệm. Bộ ảnh lấy từ cùng một phiên quay tại một quảng trường. Mỗi camera có 28 ảnh train, 6 validation và 6 test, với khoảng cách thời gian tối thiểu 11,2 giây giữa các tập. Tổng cộng có 196 ảnh train với 6.540 hộp, 42 ảnh validation với 1.634 hộp và 42 ảnh test với 1.708 hộp.

YOLO11s và chính YOLO26n đã góp phần tạo nhãn ban đầu. Các lượt rà bổ sung dùng ảnh gốc, video, góc khác và cả RetinaNet. Việc chấm trên nhãn do AI duyệt có thể thiên lệch do model và nhãn cùng bỏ sót người hoặc cùng mắc lỗi. Cần một lượt rà độc lập của con người và một phiên quay khác để kiểm tra khả năng khái quát. Sáu ảnh mỗi camera là mẫu nhỏ và có thể chứa cùng người ở nhiều thời điểm.

- Máy dùng RTX 3050 Ti Laptop 4 GB, PyTorch 2.15.0+cu132 và Ultralytics 8.4.208. Khởi tạo từ `artifacts/models/yolo26n.pt` và chuyển trọng số lớp person. Giữ cố định 10 lớp đầu, dùng AdamW, learning rate ban đầu 0,0005, AMP, seed 363, batch 2 và kích thước 960. Tối đa 20 epoch, dừng sớm sau 6 epoch không cải thiện.
- Chọn `best.pt` bằng mAP50–95 trên validation. Cả hai model xử lý đúng cùng 42 ảnh test đã khóa SHA-256. Đánh giá riêng lớp 0 (person), batch 2, FP32, kích thước 960, giữ tỷ lệ ảnh, NMS IoU 0,70, tối đa 500 hộp. Lọc lớp người trước NMS cho cả hai model.
- mAP50 và mAP50–95 dùng dải điểm tin cậy trên 0,001. Vì chỉ có một lớp, mAP bằng AP của lớp person. Dùng cùng ngưỡng tin cậy 0,30 cho precision, recall, F1 và số đếm. Ghép mỗi dự đoán với tối đa một nhãn còn trống theo thứ tự điểm giảm dần, yêu cầu IoU từ 0,50. Các chỉ số tổng tính trên 42 ảnh gộp lại.
- MAE và RMSE đo sai số số người **toàn ảnh** theo từng khung trước tracking. Kết quả này chưa cho biết sai số trong polygon, lượt qua vạch, độ trễ streaming hoặc khả năng chạy đồng thời 7 camera. Giữ nguyên cấu hình triển khai hiện tại.

## Chạy lại

Ở gốc repo, dùng môi trường CUDA của dự án. Dữ liệu cố định nằm ở `artifacts/runs/plaza_yolo26n_v7/dataset/`. Có thể giải nén `data/own_data/plaza_01/session_001/annotations/yolo26n_v1_approved_ai_v7.zip` vào thư mục mới và thay đường dẫn `$data`. Cần phiên bản Ultralytics ở trên cho phần so sánh.

```powershell
$py = ".\.venv\Scripts\python.exe"
$data = "artifacts/runs/plaza_yolo26n_v7/dataset"
$run = "artifacts/runs/plaza_yolo26n_repeat"
& $py -m training.plaza_finetune --data $data --out $run
& $py -m training.compare_plaza --data $data --run $run --output "$run/test"
```

Mỗi lần chạy dùng thư mục mới. Xem `fine_tune/results.csv` để kiểm tra từng epoch, `test/metrics.json` để xem mã băm và tham số, `test/comparison.csv` cho từng camera và `test/per_image.csv` cho từng ảnh. Hai tệp NPZ lưu tọa độ xyxy trên ảnh gốc, điểm và 10 cột khớp IoU 0,50 đến 0,95. Không chọn lại tham số dựa vào kết quả test.
