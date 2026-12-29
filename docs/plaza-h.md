# Plaza H · Demo chính thức bảy camera

Nhóm chọn H làm bản demo Plaza 01 ngày 29/12/2026. Dashboard bảy camera và worker có CAM07 dùng H theo mặc định ở chế độ dashboard. H giữ nguyên YOLO26n V7 ở 640, vùng đếm, các vạch, nhãn và định dạng bản tin. Nhánh kiểm tra ảnh phụ chỉ bổ sung lượt qua vạch vàng CAM07. Demo Flink hai camera giữ nguyên.

## Tệp cần có trên máy demo

GitHub chứa mã nguồn và [bảng điểm tổng hợp](task27-benchmark.csv). Không cần video, nhãn gốc hay GPU để [kiểm tra đầu ra cho Flink](flink-handoff.md). Để xem lại đúng phiên H, dùng gói ngoại tuyến của nhóm hoặc chuẩn bị các thư mục bên dưới trong `artifacts/runs/`.

- `plaza_H_20261229_2017/report/` và `plaza_H_20261229_2017/run35/live/` chứa báo cáo, mã kiểm tra và 210 cửa sổ JSON.
- `plaza_G_20261229_1908/run35/live/` cung cấp các ảnh JPEG gốc để tạo ảnh thu nhỏ. Có thể dùng lại bộ ảnh đã kiểm tra cùng `hashes.json` tại `dashboard/static/plaza/plaza-H-9e32ec26433c/`.

## Mở demo trong buổi báo cáo

1. Trên máy nhóm, mở `artifacts/runs/plaza_H_official_20261229_2219/demo/Plaza_H.html`. Trên máy khác, sao chép `SE363_Plaza_H.zip` trong cùng thư mục, giải nén toàn bộ rồi mở `Plaza_H.html`. Giữ thư mục `photos` cạnh tệp HTML. Bản này có thể phát ngoại tuyến mà không cài Python, GPU, Kafka hay Flink.
2. Chọn **F1 90,51% · 7 clip** để xem điểm theo từng tập. Chọn **Xem CAM07 · 32:00–32:10**. H ghi một lượt thuận lúc 32:00,1. Ảnh chụp ở cuối cửa sổ là 32:09,9. Nếu cần xem chuyển động từng khung trên máy có video gốc, mở `artifacts/runs/plaza_H_20261229_2017/kiem_tra.html`.
3. Chuyển tới 14:00 để thấy CAM07 thiếu một ảnh. Kết quả hợp nhất để trống. Tại 35:00, cửa sổ cuối dùng lại 1,7 giây đầu của video. Hai giây chờ xác nhận nằm ngoài phép đo. Tốc độ 1× đến 20× chỉ thay đổi tốc độ phát lại.

## Chạy dashboard trên máy có dữ liệu của nhóm

Tại gốc repo, chạy lệnh sau và mở [trang chính](http://127.0.0.1:8506). Để xem phiên GD6.1 cũ, dùng [đường dẫn lưu trữ](http://127.0.0.1:8506/?replay=gd61).

```powershell
.\.venv\Scripts\python.exe -B -m streamlit run dashboard/plaza.py --server.enableStaticServing true --server.headless true --server.address 127.0.0.1 --server.port 8506
```

[Mã tạo dashboard](../dashboard/official.py) đọc 210 cửa sổ trong `artifacts/runs/plaza_H_20261229_2017/run35/live`. Mã đối chiếu 3.470 lượt theo thời gian, hướng, ID, camera và vạch với bản ghi H. Mỗi ảnh nguồn của phiên G phải khớp SHA-256 mà H lưu trước khi tạo ảnh hiển thị 800 × 450. Các lượt đếm và cảnh báo đều lấy từ H. Không dùng điểm benchmark làm số đếm trực tiếp.

Để đóng gói lại, dùng thư mục mới trên cùng ổ đĩa với repo.

```powershell
$dir = 'artifacts/runs/demo_H_' + (Get-Date -Format yyyyMMdd_HHmmss)
.\.venv\Scripts\python.exe -B -m dashboard.official $dir
```

## Bộ xử lý trực tiếp

Khi dùng `workers.inference_worker` với `--dashboard --publish-events` và CAM07, worker tự chọn H, đầu vào 640, GPU cục bộ FP16, đọc trước ảnh và xử lý chồng lô. CUDA Graph bật theo mặc định nếu chưa đặt biến `PLAZA_CUDA_GRAPH`. Muốn chạy đối chứng qua HTTP hoặc ở kích thước khác, chọn rõ `--counter E`. Worker chỉ có CAM01 hoặc CAM01–03 dùng E. Ngoài chế độ dashboard, worker mặc định vẫn dùng `legacy`.

Dashboard trực tiếp hiện có đối chiếu với Spark và PostgreSQL. Nó đọc mã bộ đếm từ chính phiên worker, không gắn số đo H vào phiên khác. Khi có đủ dịch vụ và dung lượng, có thể dùng `scripts/benchmark_task4.ps1 -Counts 7 -Counter H -GpuSize 640` để thử riêng đường này. Cần đo lại khi thành viên phụ trách tích hợp Flink.

## Khi nào H tính thêm lượt?

[ZoomFlow](../workers/plaza_h.py) chỉ kiểm tra lại khi G đã xác nhận hai lượt từ phần ảnh phụ cùng hướng, cách nhau tối đa 6 khung. H giữ tối đa 43 ảnh cắt 214 × 128 trong bộ nhớ và phóng tối đa 25 ảnh lên 640 × 256 để tách người đi sát nhau. Tỷ lệ phóng ngang và dọc khác nhau, tọa độ được quy về ảnh gốc trước khi tính.

Cần ít nhất hai ảnh có ba hộp tách biệt ở mỗi phía của vạch. Ba quỹ đạo phải có hướng, tốc độ và thứ tự nhất quán. Quỹ đạo bổ sung phải có bằng chứng che chân, vị trí chân trong giới hạn, đổi phía thật và vượt bước xác nhận của bộ đếm. Nếu trùng sự kiện hoặc trễ hơn 19 khung thì bỏ qua. H chỉ dùng CAM07, hai góc CAM01 và CAM04 trên trang xem chậm phục vụ đối chiếu thủ công.

## Kết quả phiên plaza-H-9e32ec26433c ngày 29/12/2026

| Phạm vi | Khớp G → H | Đếm thừa G → H | F1 của G | F1 của H |
|---|---:|---:|---:|---:|
| Clip kiểm tra CAM07 | 19 → 20 | 0 → 0 | 95,00% | 97,56% |
| 7 clip kiểm tra | 61 → 62 | 5 → 5 | 89,71% | 90,51% |
| Cả 21 clip | 490 → 491 | 86 → 86 | 76,32% | 76,42% |

Giữ 490/490 cặp đúng ban đầu. Mỗi lượt chỉ ghép một lần với nhãn đã chốt theo Nguyên, cùng vạch và hướng trong ±5 khung. Dự đoán mới tại 10,1 giây khớp nhãn 10,0 giây. Ở 8,8 giây chỉ khớp một trong hai lượt. Chưa có bằng chứng tách thêm người qua đoạn vạch hợp lệ. Đã xem các lỗi khi thiết kế H, nên cần video mới để đánh giá độc lập.

Trong 35 phút, máy xử lý 146.999 ảnh nguồn trong 2.100,040756 giây, đạt 69,9982 FPS. Không cộng 20.999 ảnh phụ và 50 ảnh phóng to vào tốc độ. Có 210 cửa sổ, 209 đủ ảnh vì CAM07 thiếu một ảnh lúc 13:57,8. Độ trễ xử lý P95 là 158,52 ms. Hai lô kiểm tra lại ảnh có độ trễ 366 và 401 ms. Phép đo cục bộ chưa bao gồm Kafka, Flink, lưu trữ dịch vụ hoặc trình duyệt.

## Đo lại phiên cục bộ

Dùng môi trường GPU trong repo đầy đủ, chọn thư mục mới. Đảm bảo còn 250 MiB cho kết quả và 650 MiB trên ổ tạm. Ảnh xem trước được ghi tạm trong phiên, sau đó lưu mã SHA-256 cùng các tệp cửa sổ và sự kiện.

```powershell
python -m pytest -q tests/test_plaza_h.py tests/test_plaza_g.py tests/test_plaza_focus.py
python -m evaluation.plaza_h_demo artifacts/runs/plaza_h_demo_moi
```

Lệnh đo tạo kết quả cho phiên mới. Dashboard mặc định đọc phiên đã công bố. Muốn kiểm tra minh chứng cũ trên máy nhóm, vào `artifacts/runs/plaza_H_20261229_2017/` và mở `report/index.html`. Trong gói `SE363_CAM07_640_H.zip` đã giải nén, chạy `python verify.py` với Python 3.11 trở lên.
