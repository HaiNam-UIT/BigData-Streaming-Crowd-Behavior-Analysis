# CAM07 · Rà lỗi đếm trước GD5.1

[20 lượt V7 ban đầu](cam07-review.csv) · [Số liệu và các khung thay đổi](cam07-review.json) · [Kết quả trước sửa](gd4-4-v7.md)

**Giữ V7 cho chuỗi số người theo vùng.** Số lượt qua vạch của CAM07 vẫn cần được nhóm rà độc lập trước khi coi là nhãn dự báo. Không gộp các vạch thành tuyến.

## Đối chiếu cùng 621 nhãn gốc

Phát lại ngoại tuyến quỹ đạo toàn phiên đã lưu của 7 camera, giữ cấu hình detector, ByteTrack, polygon, vị trí vạch và dung sai ±5 khung. Giữ riêng bảng đề xuất 628 nhãn. Đã xem các khung nguồn quanh 20 dự đoán chưa khớp và các thay đổi V7 ngoài clip. Vì các ca kiểm thử đã được xem khi rà lỗi, đây là kiểm tra hồi quy trên phiên cũ. Chưa có phép đo trên phiên độc lập.

| Phạm vi V7 | Trước | Sau |
|---|---:|---:|
| CAM07, khớp / thừa / thiếu trên 3 clip | 44 / 20 / 16 | 45 / 16 / 15 |
| CAM07, precision / recall | 68,75% / 73,33% | 73,77% / 75,00% |
| CAM07, F1 | 70,97% | 74,38% |
| Vạch vàng CAM07, khớp / thừa / thiếu | 32 / 18 / 13 | 32 / 15 / 13 |
| Vạch đỏ CAM07, khớp / thừa / thiếu | 12 / 2 / 3 | 13 / 1 / 2 |
| Cả 21 clip, khớp / thừa / thiếu | 496 / 72 / 125 | 497 / 68 / 124 |
| F1 cả 21 clip | 83,43% | 83,81% |
| F1 7 clip kiểm thử | 90,91% | 91,74% |

Không mất lượt đã khớp trên các clip CAM07. Cả 210 số đếm và 689 dòng đối chiếu sau sửa khớp giữa công cụ GD1 và phép chấm từ timeline chung. Thử thêm YOLO11n trên CAM07, kết quả 32 / 2 / 28 thành 32 / 1 / 28. CAM01–06 giữ nguyên từng sự kiện với cả hai model.

## Hai thay đổi riêng cho CAM07

- **Vạch vàng F_CAM07_01.** Với giao điểm cách chấm giới hạn tối đa 4 px, xét các điểm quan sát trong ±3 khung khi chờ xác nhận. Bỏ lượt nếu quá nửa ở ngoài đoạn và có ít nhất một điểm ra ngoài từ 1 px. Giữ trường hợp hòa và sai lệch dưới 1 px. Giữ thời điểm cắt gốc. Ba dự đoán bị lọc trong clip nằm ở khung 1874, 4174 và 19142. Đây là quyết định theo độ ổn định của điểm chân, chưa chứng minh cả ba người đều đi ngoài vạch.
- **Vạch đỏ L_SE_01.** Khi chiều cao hộp đổi mạnh và đỉnh hộp đi ngược hướng đáy quá 8 px theo pháp tuyến, bỏ tín hiệu do thay đổi kích thước. Ví dụ ID 3833, OUT giả tại 2284 từng chặn IN ngay sau đó. Bản mới ghi IN tại 2290, lệch một khung so với nhãn. Không gộp hai ID chỉ vì cùng thời điểm, chẳng hạn hai lượt IN tại 2321.

Toàn phiên V7 còn 440 lượt CAM07 thay cho 450. Vạch vàng giảm từ 376 xuống 366. Vạch đỏ đổi hai OUT thành hai IN ở thời điểm muộn hơn. Trong số thay đổi ngoài clip, 7 lượt vàng bị lọc và một lượt đỏ đổi chiều, cần kiểm chứng thêm. Tổng 7 camera giảm từ 3.447 xuống 3.437. Không có lần đếm lặp trong 1 giây trên cùng camera, vạch và ID. Vẫn có thể đếm lặp khi đổi ID.

Trong 16 lượt chưa khớp, 4 lượt ở khung 1966, 4144, 19378 và 19535 đã có [đề xuất bổ sung nhãn riêng](plaza-review13.csv). 12 lượt còn lại giữ để phân xử, ưu tiên cụm 2321–2333 và các lượt sát đầu vạch. Không xóa thêm chỉ để cải thiện F1.

## Chạy lại và lấy dữ liệu

Cần các đầu ra [GD4.4](gd4-4.md) và [V7 toàn phiên](gd4-4-v7.md) cùng bộ GD1. Hai lệnh xuất lịch sử trong các tài liệu đó giữ cấu hình cũ để đối chiếu. Bộ đếm của ứng dụng, worker và công cụ chấm GD1 dùng cấu hình hiện tại trong [geometry.yaml](../configs/geometry.yaml).

```powershell
$p = '.\.venv\Scripts\python.exe'
& $p -m evaluation.review_cam07
& $p -m evaluation.evaluate_plaza --run artifacts/runs/gd44_v7/tracks --out artifacts/runs/cam07_review/cli --final-photos
& $p -m pytest tests/test_cam07_counter.py tests/test_camera_events.py -q
```

Dùng thư mục `artifacts/runs/cam07_review/v7/series` cho GD5.1. `zones_10s.csv` giữ nguyên 208/210 cửa sổ hợp lệ. `lines_10s.csv` và `crossings.parquet` đã tính lại. `v7/changes.csv` liệt kê từng lượt thêm và bỏ. Khung nguồn CAM07 sau khoảng mất hình bằng tick cộng 11.
