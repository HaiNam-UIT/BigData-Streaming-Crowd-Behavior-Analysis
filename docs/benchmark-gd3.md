# GD3 · Tốc độ và độ trễ khi chạy 1, 3 và 7 camera

Ngày 14/12/2026 · [Số liệu 10 lượt](benchmark-gd3.json) · [Chạy thử](../scripts/benchmark_gd3.ps1) · [Đối chiếu](../evaluation/report_gd3.py)

**Nên demo 3 camera ở 10 FPS mỗi camera.** Trong cả hai vòng, worker theo kịp nguồn
và xử lý xong ảnh cuối trong khoảng 0,1 giây sau khi ngừng phát. Kết quả lưu trữ
vẫn có độ trễ vài giây do chờ xử lý theo lô. Với 7 camera, mất khoảng **49,3–49,6 giây**
từ khi bắt đầu phát đến khi lưu xong kết quả của **24 giây video**.

## Tốc độ khi bật đầy đủ các thành phần

Mỗi dòng là một lần phát riêng. Tốc độ tính theo tổng số ảnh từ tất cả camera.
Hai cột cuối đo từ bản ghi đầu tiên đến lúc lưu xong lô kết quả cuối cùng.

| Camera | Vòng | Đầu vào (ảnh/s) | Worker (ảnh/s) | Ảnh chờ khi ngừng phát | Worker xử lý nốt (s) | Tổng thời gian (s) | Đến lưu trữ (ảnh/s) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 1 | 10 | 10,04 | 1 | 0,072 | 27,75 | 8,65 |
| 1 | 2 | 10 | 10,02 | 1 | 0,079 | 26,78 | 8,96 |
| 3 | 1 | 30 | 30,03 | 3 | 0,103 | 28,74 | 25,05 |
| 3 | 2 | 30 | 30,05 | 3 | 0,088 | 27,46 | 26,22 |
| 7 | 1 | 70 | 40,19 | 798 | 17,930 | 49,28 | 34,09 |
| 7 | 2 | 70 | 38,72 | 868 | 19,542 | 49,58 | 33,89 |

- Worker tính từ khi nhận đủ nhóm ảnh đầu tiên đến khi phát xong sự kiện. Nguồn phát
  240 nhịp cách nhau 100 ms nên nhịp cuối xuất hiện ở giây 23,9. Vì vậy kết quả có
  thể nhỉnh hơn 10 hoặc 30. Hai lượt này chưa đo giới hạn tối đa của worker.
- Ảnh chờ là số bản ghi đã tạo trên luồng Kafka mà ứng dụng chưa lấy ra tại thời
  điểm phát bản ghi cuối, kể cả bản ghi đã được thư viện Kafka đọc trước. Worker
  không tự commit offset. Số này chỉ phản ánh hàng đợi của phiên đo.
- Tốc độ đến lưu trữ bằng số ảnh chia cho toàn bộ thời gian từ Kafka đến lần ghi
  cuối. Một đoạn ngắn chịu ảnh hưởng lớn của thời gian chờ lô cuối. Số liệu này
  chưa cho biết tốc độ ổn định khi chạy liên tục 35 phút.

## Người dùng nhìn thấy kết quả trễ bao lâu?

Mỗi ô ghi **p50 / p95** theo giây của riêng lượt đó. Ví dụ ở vòng 2 với 7 camera,
một nửa số lượt qua vạch được lưu trong khoảng 20,08 giây kể từ lúc phát ảnh
và khoảng 95% được lưu trong 26,59 giây. Chưa tính thời gian dashboard đọc kết quả.

| Camera | Vòng | Ảnh → worker | Lượt qua vạch → lưu | Cuối cửa sổ thống kê → lưu | Thời gian một lô Spark | CPU / GPU trung bình |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 1 | 0,08 / 2,55 | 5,71 / 8,40 | 5,18 / 6,42 | 2,53 / 3,49 | 29,2% / 33,6% |
| 1 | 2 | 0,08 / 1,30 | 5,43 / 7,16 | 3,94 / 4,53 | 1,74 / 2,26 | 33,2% / 32,5% |
| 3 | 1 | 0,11 / 1,63 | 7,07 / 8,73 | 5,83 / 7,07 | 3,08 / 4,13 | 42,0% / 34,9% |
| 3 | 2 | 0,11 / 1,62 | 6,35 / 7,96 | 4,97 / 5,95 | 2,75 / 4,14 | 38,5% / 36,2% |
| 7 | 1 | 11,18 / 17,24 | 17,81 / 25,80 | 21,20 / 26,38 | 2,73 / 4,84 | 52,5% / 30,1% |
| 7 | 2 | 12,64 / 18,91 | 20,08 / 26,59 | 24,26 / 26,67 | 2,99 / 5,57 | 44,4% / 23,0% |

Đo từ Kafka CreateTime của ảnh tương ứng. Mốc worker là lúc xử lý xong nhóm ảnh
đồng bộ. Mốc lưu là khi ghi xong cả PostgreSQL và Parquet lần đầu chứa sự kiện.
Với lượt qua vạch, lấy ảnh qua vạch nên có cả thời gian chờ xác nhận của bộ đếm.
Với thống kê, lấy ảnh cuối thuộc cửa sổ. Spark chỉ tính các lô tạo cập nhật.
Mỗi lượt có 3–9 lô như vậy, cần thận trọng khi so sánh p95. CPU và GPU là số đo
toàn máy trong lúc xử lý ảnh, lấy mẫu lần lượt khoảng 0,5 và 1 giây.

## Spark ảnh hưởng thế nào?

Giữ nguyên CAM01–07, cùng 1.680 ảnh và cùng AI server cho cả ba cấu hình.

| Thành phần hoạt động | Worker vòng 1 (ảnh/s) | Worker vòng 2 (ảnh/s) |
|---|---:|---:|
| Producer, Kafka, worker, YOLO, ByteTrack và phát sự kiện | 40,97 | 41,92 |
| Thêm Spark, JSON và checkpoint | 38,41 | 37,12 |
| Đầy đủ GD3.6, gồm lưu PostgreSQL và Parquet | 40,19 | 38,72 |

**Tắt Spark vẫn thiếu ít nhất 28 ảnh/giây so với mục tiêu 70.** Nhóm 7 ảnh mới
đến mỗi 100 ms. Ngay khi tắt Spark, thời gian xử lý trung vị của một nhóm đã là
144,64–148,21 ms, trong đó yêu cầu HTTP tới AI server chiếm khoảng 95–96 ms.
Thời gian HTTP gồm gửi ảnh, chờ server và nhận kết quả. Chưa thể quy hết cho GPU.
Khi chạy đầy đủ, trung vị tăng lên 153,37–154,54 ms. Chỉ hai vòng đo và RAM khả dụng
có lúc rất thấp. Chênh lệch giữa hai cấu hình có Spark chưa đủ để kết luận chi phí
riêng của việc ghi dữ liệu.

Nếu duy trì tốc độ này với 7 camera, hàng đợi có thể tiếp tục tăng, làm chậm
thống kê và cảnh báo. Nên ưu tiên đo riêng đọc video, mã hóa JPEG, gọi AI và
tracking, rồi thử cho các bước chạy gối nhau. Giữ nguyên đoạn video và kiểm tra
lại số lượt qua vạch sau mỗi thay đổi. Với 7 camera có thể thử phát lại ở 0,5×
để giữ đủ ảnh. Đây là phương án chưa đo, cần ghi rõ tốc độ phát khi demo.

## Kiểm tra tính nhất quán

- 10 lượt có tổng cộng **12.000/12.000** bản ghi ảnh hợp lệ, mỗi lượt khớp
  timeline và không có bản ghi trùng ở worker. Số này tính cả các lần phát lại.
- Mỗi cấu hình số camera có đúng một mã SHA-256 cho toàn bộ kết quả tracking
  sau khi bỏ mã phiên. Trên các camera chung, số lượt theo hướng và hai giá trị
  occupancy đều khớp giữa các cấu hình. Xem `per_camera` trong [JSON](benchmark-gd3.json).
- Cả 6 lượt chạy 7 camera đều có 28 thống kê camera, 14 trạng thái vùng và
  60 lượt qua vạch gồm 18 IN, 12 OUT, 18 FORWARD và 12 REVERSE. Đây là số lượt
  qua vạch trên các góc quay, một người có thể xuất hiện ở nhiều lượt.
- 6 lượt bật lưu trữ nhận 5.280 ảnh. Đối chiếu 324 sự kiện với Kafka, 44 cửa sổ
  SQL với Spark và 123 phiên bản Parquet với từng lô. Số phiên bản có thể khác
  nhau vì một cửa sổ được cập nhật nhiều lần. Không có bản ghi bị loại do watermark.
- Kết quả khớp chứng minh dữ liệu được chuyển và lưu nhất quán trên đoạn này.
  Vẫn cần đối chiếu với nhãn độc lập để biết mô hình có đếm đúng người thật hay không.

## Chạy lại trên Windows

Dùng video Plaza đã đồng bộ, [Kafka và PostgreSQL](gd3-1.md), [Spark 3.5.8](gd3-5.md)
và [AI server](chay-du-an.md#ai-server) tại cổng 8000. Máy đo dùng RTX 3050 Ti Laptop
4 GB, YOLO11n trên CUDA, imgsz 960, ảnh 960 × 540 JPEG chất lượng 90, Spark
`local[2]`, chu kỳ 5 giây và watermark 90 giây. Cần có `nvidia-smi` trong PATH.

Từ thư mục gốc, sau khi các dịch vụ đã sẵn sàng, chạy trong PowerShell.

```powershell
$p = '.\.venv\Scripts\python.exe'
& $p -m pip install -r workers/requirements.txt
& $p -m storage.bootstrap
$out = 'artifacts/runs/gd3_benchmark_' + (Get-Date -Format yyyyMMdd_HHmmss)
.\scripts\benchmark_gd3.ps1 -StartTick 4670 -Ticks 240 -Out $out
```

Đo cùng đoạn từ 07:47 đến trước 08:11, tốc độ 1×. Vòng 1 chạy đầy đủ với CAM01,
CAM01–03, CAM01–07, sau đó chạy 7 camera với Spark rồi tắt Spark. Vòng 2 đảo thứ tự.
Mỗi lượt có mã phiên và checkpoint riêng. Các dịch vụ chạy sẵn, thời gian chờ
khởi động Spark được tách khỏi phép đo. Thời gian xử lý nhóm ảnh đầu vẫn được tính.

Script xuất `report.json` sau khi kiểm tra. Để đọc lại cả các offset đầu vào từ
Kafka và đối chiếu lại kết quả khi dữ liệu vẫn còn trong thời hạn lưu, chạy tiếp.

```powershell
foreach ($file in Get-ChildItem "$out/*/*/delivery.json") {
    & $p -m evaluation.check_camera_replay $file.FullName
    if ($LASTEXITCODE) { throw $file.FullName }
}
& $p -m evaluation.report_gd3 $out --matrix --refresh
```

Giữ thư mục phiên tại máy chạy để xem lại chi tiết. Chỉ cần [bản tổng hợp](benchmark-gd3.json)
để đọc số liệu khi không có video, Kafka hoặc PostgreSQL.
