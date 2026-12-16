# Plaza · Chọn detector và đo pipeline ngày 15/12/2026

**YOLO26n fine-tune V7 là model chính thức cho bản demo Plaza.** Ưu tiên sai số đếm người trong vùng và khả năng bắt được lượt qua vạch. Chọn trên [kết quả GD1 sau sửa che khuất](plaza-occlusion.md), dùng 621 nhãn gốc. [Bản 628 và 11 ca cần lưu ý](plaza-review11.md) tách riêng. Khi nhóm chốt nhãn mới cần chấm lại.

| Detector | MAE 115 ảnh test ↓ | Lượt khớp / 55 | Báo thừa | F1 7 clip test | F1 21 clip gồm hiệu chỉnh |
|---|---:|---:|---:|---:|---:|
| YOLO11n | 0,217 | 47 | 3 | 89,52% | 82,94% |
| YOLO26n gốc | 0,217 | 49 | 1 | **93,33%** | 80,70% |
| YOLO26n V7 | **0,174** | **50** | 5 | 90,91% | **83,60%** |

V7 giảm MAE khoảng 20% so với hai bản gốc. Nếu ưu tiên ít báo thừa ở vạch thì YOLO26n gốc dẫn đầu trên 7 clip. Chỉ 55 lượt thuộc tập test, các kết quả này đã được dùng để chọn model. Cần một phiên video độc lập để xác nhận khả năng tổng quát hóa.

## Trọng số dùng chung

Dùng `artifacts/models/plaza-yolo26n-v7.pt` cho [CLI và FastAPI](../configs/app.yaml) và mặc định của demo Docker. Tệp không nằm trong Git. Lấy đúng tệp từ nhóm hoặc từ `artifacts/runs/plaza_yolo26n_v7/fine_tune/weights/best.pt` của lần huấn luyện này. Tên `best.pt` trong [số liệu đo](benchmark-v7-pipeline.json) là tên gốc của cùng tệp. Kiểm tra SHA-256 trước khi chạy.

```powershell
$dst = 'artifacts/models/plaza-yolo26n-v7.pt'
$sha = 'b79d84087d25b7712ca02116838a579ae120734612e07baf1ba9598f85b101bf'
if (!(Test-Path $dst)) {
    $src = 'artifacts/runs/plaza_yolo26n_v7/fine_tune/weights/best.pt'
    if ((Get-FileHash $src -ErrorAction Stop).Hash -ne $sha) { throw 'Wrong checkpoint' }
    Copy-Item -LiteralPath $src -Destination $dst
}
if ((Get-FileHash $dst -ErrorAction Stop).Hash -ne $sha) { throw 'Wrong checkpoint' }
```

Khởi động lại [AI Server](chay-du-an.md#ai-server) sau khi thay tệp. Nếu có cấu hình riêng cho demo Flink, kiểm tra `EDGE_MODEL_PATH` trong `.env`. Các báo cáo YOLO11n trước đây tiếp tục dùng checkpoint cũ.

## Hai vòng đo với V7

Phát CAM01, CAM01–03, CAM01–07 từ tick 4670 đến hết 4909, cùng 24 giây video, 10 FPS mỗi nguồn. Đảo thứ tự ở vòng 2. Pipeline GD3 gồm phát tham chiếu qua Kafka, đọc video, FastAPI trên RTX 3050 Ti Laptop, ByteTrack, sự kiện camera, Spark Structured Streaming, PostgreSQL và Parquet. Ảnh 960 × 540, JPEG, ngưỡng tin cậy 0,30, IoU 0,50, Spark local[2], chu kỳ 5 giây, watermark 90 giây. Dịch vụ đã khởi động trước khi phát. GD4.3 chạy ngoại tuyến sau benchmark. Chưa đo dashboard, cảnh báo hay demo Flink.

| Camera | Vòng | Mục tiêu ảnh/s | Worker ảnh/s | Ảnh chờ cuối nguồn | Worker xử lý nốt (s) | Đến lưu xong (s) | Toàn pipeline ảnh/s |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 1 | 10 | 10,07 | 1 | 0,095 | 28,921 | 8,30 |
| 1 | 2 | 10 | 10,04 | 1 | 0,076 | 27,949 | 8,59 |
| 3 | 1 | 30 | 27,69 | 54 | 2,164 | 31,749 | 22,68 |
| 3 | 2 | 30 | 29,27 | 27 | 0,758 | 28,905 | 24,91 |
| 7 | 1 | 70 | 26,25 | 1.183 | 40,178 | 70,446 | 23,85 |
| 7 | 2 | 70 | 28,84 | 1.092 | 34,432 | 64,624 | 26,00 |

Độ trễ p50 / p95 tính theo giây từ lúc phát khung tới lúc worker xử lý xong hoặc tới lần lưu đầu tiên chứa lượt qua vạch. Các lượt 1 camera chỉ có 11 sự kiện qua vạch mỗi vòng.

| Camera | Vòng | Đến worker | Qua vạch đến lưu |
|---:|---:|---:|---:|
| 1 | 1 | 0,11 / 3,38 | 7,25 / 9,52 |
| 1 | 2 | 0,11 / 2,49 | 6,37 / 8,19 |
| 3 | 1 | 1,81 / 2,40 | 7,91 / 11,16 |
| 3 | 2 | 1,44 / 2,06 | 8,36 / 9,80 |
| 7 | 1 | 25,30 / 38,99 | 35,08 / 45,06 |
| 7 | 2 | 20,44 / 33,03 | 29,75 / 39,79 |

Đã đối chiếu 5.280/5.280 khung hình. Hai vòng cùng số camera có cùng mã băm tracking, số lượt qua vạch lần lượt 11, 29, 73 và số cửa sổ lưu 2, 6, 14. Tốc độ toàn pipeline tính cả thời gian lưu lô cuối. Nguồn phát 240 tick trong khoảng 23,9 giây nên worker có thể đạt hơn 10 ảnh/s ở một camera.

**Demo 10 FPS mỗi nguồn** nên dùng 1 camera nếu ưu tiên theo kịp. Với 3 camera sẽ có độ trễ nhỏ trong hai lượt ngắn này. Dùng 7 camera để minh họa tải cao và hàng đợi. RAM khả dụng thấp nhất từng lượt chỉ 115–318 MiB. Chưa tách ảnh hưởng của bộ nhớ, GPU, Spark và I/O. [Benchmark YOLO11n](benchmark-gd3.md) được thực hiện ở lần chạy khác. Cần thử tải dài trước khi cam kết tốc độ ổn định.

## Chạy lại

Bật Kafka, PostgreSQL và AI Server V7 theo [hướng dẫn](chay-du-an.md). Chuẩn bị Spark theo [GD3](benchmark-gd3.md). Khi cần dùng bộ PyTorch CUDA trong `.venv/gpu_run`, đặt PYTHONPATH trong cửa sổ mở AI Server trước khi chạy.

```powershell
$p = '.\.venv\Scripts\python.exe'
$out = 'artifacts/runs/plaza_followup/bench_' + (Get-Date -Format yyyyMMdd_HHmmss)
.\scripts\run_gd35.ps1 -Benchmark full -Counts 1,3,7 -StartTick 4670 -Ticks 240 -Out "$out/r1"
.\scripts\run_gd35.ps1 -Benchmark full -Counts 7,3,1 -StartTick 4670 -Ticks 240 -Out "$out/r2"
& $p -m evaluation.report_gd3 $out --refresh
```
