# Kiểm tra 13 lượt và sửa đếm qua vạch khi bị che khuất

15/12/2026 · [Nhận định 13 lượt](plaza-review13.csv) · [Điểm từng camera](plaza-occlusion.csv) · [Từng clip và vạch](plaza-occlusion-clips.csv) · [Danh sách 96 lượt ban đầu](benchmark-gd1-v7-review96.csv)

**Cập nhật sau lần đo** · [Đã rà lại 11 lượt](plaza-review11.md) và [chọn V7 cho bản demo](plaza-v7.md). Các số liệu dưới đây mô tả lần so sánh trước khi đổi mặc định.

## Kết luận trên nhãn gốc

V7 giảm 25 lượt thừa và bỏ sót thêm 5 lượt trên 21 clip. F1 gộp tăng 1,24 điểm phần trăm. Trên 7 clip kiểm thử, cả ba model đều loại được một OUT giả ở CAM02 lúc 35,9 giây và giữ nguyên số lượt khớp. YOLO26n gốc vẫn dẫn đầu F1 kiểm thử. V7 có MAE đếm người trong vùng thấp nhất. Chưa đổi detector mặc định.

| Model | 21 clip TP / FP / FN trước → sau | F1 trước → sau | 7 clip test TP / FP / FN sau | F1 test trước → sau | MAE 115 ảnh test |
|---|---|---|---|---|---:|
| YOLO11n | 462 / 31 / 159 → 457 / 24 / 164 | 82,94% → 82,94% | 47 / 3 / 8 | 88,68% → 89,52% | 0,217 |
| YOLO26n gốc | 444 / 35 / 177 → 437 / 25 / 184 | 80,73% → 80,70% | 49 / 1 / 6 | 92,45% → 93,33% | 0,217 |
| YOLO26n V7 | 502 / 96 / 119 → 497 / 71 / 124 | 82,36% → 83,60% | 50 / 5 / 5 | 90,09% → 90,91% | 0,174 |

F1 sau sửa, gộp 3 clip mỗi camera với nhãn gốc. 14 clip hiệu chỉnh chiếm 566/621 nhãn. Chỉ 55 lượt thuộc 7 clip kiểm thử nên cần thận trọng khi so sánh thứ hạng.

| Camera | YOLO11n | YOLO26n gốc | V7 | FP V7 trước → sau | TP V7 trước → sau |
|---|---:|---:|---:|---:|---:|
| CAM01 | 80,30% | 75,10% | 82,56% | 11 → 11 | 116 → 116 |
| CAM02 | 82,51% | 81,28% | 81,48% | 45 → 22 | 103 → 99 |
| CAM03 | 85,28% | 82,05% | 86,57% | 4 → 4 | 87 → 87 |
| CAM04 | 90,48% | 89,76% | 90,08% | 5 → 5 | 59 → 59 |
| CAM05 | 84,21% | 86,21% | 88,14% | 1 → 1 | 52 → 52 |
| CAM06 | 90,48% | 92,86% | 87,91% | 10 → 8 | 41 → 40 |
| CAM07 | 68,09% | 60,67% | 70,97% | 20 → 20 | 44 → 44 |

**Đánh đổi.** Precision V7 tăng từ 83,95% lên 87,50%, recall giảm từ 80,84% xuống 80,03%. Năm nhãn mất khớp gồm CAM02 IN ở frame nguồn 100, 106, 943, 1337 và CAM06 FORWARD tại 1001. Cần ưu tiên kiểm tra lại các mốc này. Bộ lọc không xử lý hết ca che khuất. Với ID 437 ở clip đầu CAM02, số lượt đỏ giảm từ 9 xuống 4. Vẫn còn hai lượt không khớp tại 205 và 250. Việc bỏ một lượt có thể khiến lượt sau không còn nằm trong thời gian chống đếm lặp.

## Rà soát 13 lượt

Đã xem 12 khung nguồn mỗi lượt trong khoảng ±1,2 giây, đối chiếu hai phía của chấm giới hạn, hướng, các nhãn và lượt đã ghép ở gần. Ở các ca nhiều người cùng lúc đã xem thêm toàn vạch. Dùng số thứ tự từ lần rà 96 FP. Gói kết quả có ảnh đánh dấu đoạn đếm bằng màu vàng cho cả hai loại vạch.

- **Đề xuất thêm 7 lượt** gồm CAM01 #5 và #6, CAM04 #64, CAM07 #87, #90, #94, #95. Hai lượt cuối ở 26,7 và 42,4 giây của clip kiểm thử. Mốc chân bị che có sai số ước lượng.
- **Tạm giữ 6 lượt** gồm #2, #7, #10, #57, #61, #85. Ví dụ #57 ở CAM03 có người cầm túi đi qua rõ ràng. Nhãn 960 đã được ghép với dự đoán 959 sát đầu kia, nên cần xác minh người ở xa trước khi tính thành hai lượt.
- Đây là rà soát bởi AI trên các trường hợp chọn từ lỗi V7. Người rà đã biết dự đoán. Bộ gốc cũng có tham khảo YOLO11n. Không dùng kết quả này làm bằng chứng kiểm chứng độc lập. Giữ nguyên `gt_v1` và lưu bản 628 lượt riêng. Cần người thứ hai xem toàn clip mà không thấy dự đoán rồi mới chốt lại nhãn.

### Kịch bản bổ sung 7 nhãn cho cả ba model

| Model | F1 21 clip trước → sau | F1 7 clip kiểm thử trước → sau | TP / FP / FN kiểm thử sau |
|---|---|---|---|
| YOLO11n | 82,78% → 82,78% | 87,04% → 87,85% | 47 / 3 / 10 |
| YOLO26n gốc | 80,58% → 80,55% | 90,74% → 91,59% | 49 / 1 / 8 |
| YOLO26n V7 | 83,03% → 84,28% | 92,04% → 92,86% | 52 / 3 / 5 |

Thứ hạng test đổi khi thêm hai nhãn CAM07. Bốn lượt nghi vấn CAM07 vẫn còn trên bộ gốc. Bộ lọc tập trung vào chuyển động dọc do hộp co giãn, ít ảnh hưởng tới vạch gần thẳng đứng.

## Cách hoạt động và kiểm tra

- Dùng cùng bộ đếm cho CSV, chấm từ ByteTrack và worker streaming. Giữ tối đa hai điểm gần nhất trước khi đổi phía. Tại lúc xác nhận, so vị trí tâm ngang và cạnh trên với mốc trước khi cắt. Khi tâm ngang dịch dưới 8 px, cạnh trên dịch dưới 4 px và thay đổi chiều cao chiếu lên pháp tuyến cùng hướng chuyển động đạt ít nhất 10 px và 20% chiều cao lớn hơn, bỏ lượt nghi do che chân. Ngưỡng chọn trên 14 clip hiệu chỉnh ở 960 × 540. Dữ liệu thiếu cạnh trên dùng logic cũ. Đặt `occlusion_ratio: 0` để tắt.
- Giữ nguyên đoạn đếm, vùng đệm, thời gian xác nhận, thời gian chống lặp và quy tắc ghép một-một ±5 frame theo clip, vạch và hướng. Giữ trạng thái streaming thêm một tick để xử lý ID tái xuất hiện, như CAM07 ID 129 từ 3991 tới 4023. Giới hạn nối khoảng mất dấu vẫn là 0,6 giây.
- Dùng lại hộp phát hiện đã kiểm tra nguồn và trọng số từ [benchmark ban đầu](benchmark-gd1-v7.md). Chạy lại ByteTrack trên 21.300 khung mỗi model. Đối chiếu từng dòng trước sửa với báo cáo cũ. Số đếm vùng trên 210 ảnh của mỗi model không đổi. Khi phát lại qua worker, khớp toàn bộ 481, 462 và 568 sự kiện lần lượt theo camera, vạch, hướng, frame và số lần lặp. Đây là kiểm tra logic với quỹ đạo lưu, chưa đo độ trễ Kafka và Spark.
- CSV dùng `original` cho 621 nhãn và `proposed` cho 628 nhãn. `before` và `after` chỉ thay đổi bộ đếm. Trong bảng clip, chọn `line_type=ALL` để cộng theo clip, tránh cộng trùng hai loại vạch.

## Chạy lại

Cần tập GD1 cùng dữ liệu thí nghiệm V7 và thư mục `artifacts/runs/plaza_gd1_v7` của lần benchmark trước. Chạy từ gốc repo. Kết quả nằm trong `artifacts/runs/plaza_occlusion`.

```powershell
$p = ".\.venv\Scripts\python.exe"
$env:PYTHONPATH = (Resolve-Path .venv/gpu_run).Path + ";" + (Get-Location).Path
$env:YOLO_OFFLINE = "true"
& $p -m evaluation.occlusion_tracks
& $p -m evaluation.benchmark_occlusion
& $p -m evaluation.check_occlusion_stream
& $p -m pytest tests -q
```
