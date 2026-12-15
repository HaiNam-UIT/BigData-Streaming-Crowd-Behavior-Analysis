# GD5.3 · Kết luận sau khi rà 32 mốc và CAM07

**Chốt phần triển khai luật tại `599b98a` và có thể bắt đầu GD5.4.** Giữ V7, cửa sổ 10 giây, bước 10 giây và [cấu hình hiện tại](../configs/alert_rules.yaml). Kết quả [phát lại 7 camera](gd5-3-fixed.md) vẫn là 62 cảnh báo gồm 31 tăng mật độ, 4 nghi tụ tập và 27 đổi hướng. Đây là kết quả trên dữ liệu đã lưu. Chưa đánh giá độ chính xác hay độ trễ trực tuyến trên Spark.

## CAM07 lúc 03:20

Đối chiếu video đồng bộ CAM07, CAM01 và CAM03 từ 02:45 đến 04:55. Có nhóm chính, một cặp đứng lệch bên phải và một người đứng cách cặp này về phía sau. Tại 03:10, hai điểm chân của cặp cách nhau khoảng 0,66 m. Điểm chân thứ ba cách họ khoảng 1,72 và 2,34 m, vẫn cách tâm B khoảng 1,34 m. Đây là ước lượng theo phép chiếu V7. Gần cuối đoạn, cặp bên phải rời đi trong khi nhóm chính còn đứng.

Luật đòi hỏi ít nhất ba điểm chân trong bán kính 1,5 m ở ít nhất 70/100 khung **trong từng khoảng**. Hai tâm cách nhau 3,16 m, vượt ngưỡng tách 3 m. Bảng ghi số khung đạt theo thứ tự 03:00–03:10 và 03:10–03:20.

| Tâm trên mặt bằng | YOLO26n V7 | YOLO11n | Diễn giải |
|---|---:|---:|---|
| A (3, 4) m | 92 và 100 | 84 và 87 | Tiếp tục mã nhóm đã báo lúc 01:30 |
| B (4, 7) m | 80 và 99 | 79 và 94 | Một cảnh báo mới lúc 03:20, mã còn hoạt động ở cửa sổ kết thúc 04:40 |

**Giữ cảnh báo B theo định nghĩa không gian.** Chưa đủ bằng chứng để xác nhận hai nhóm xã hội độc lập hoặc hai sự kiện bất thường. Khi thử tìm lại trên toàn lưới với bán kính 1,4 m, V7 chọn (4, 4) và (4, 7), YOLO11n chỉ chọn (4, 5). Việc tách cụm nhạy với bán kính và sai số điểm chân. Không thay cấu hình sau phép thử này.

## 32 mốc đặt lại cửa sổ hoặc đổi mô hình

Đã trích 32 clip từ video gốc 10 FPS theo chỉ số khung từng camera. Mỗi clip dài 15 giây, gồm 10 giây cần xét và 2,5 giây mỗi bên. Rà trực quan bằng chuỗi 10 ảnh mỗi clip, bổ sung ảnh quanh các lượt khác biệt và chuỗi ba góc của CAM07. Đối chiếu với dữ liệu từng khung và lượt cắt đã lưu. Đây là rà kỹ thuật có xem dự đoán, chưa phải gán nhãn độc lập.

| Kết quả tại đúng mốc đề xuất | Tăng mật độ | Đổi hướng | Tổng |
|---|---:|---:|---:|
| Hai mô hình cùng đạt | 13 | 11 | 24 |
| Chỉ V7 đạt | 4 | 1 | 5 |
| Chỉ YOLO11n đạt | 1 | 2 | 3 |
| Tổng | 18 | 14 | 32 |

29 mốc lệch 5 giây so với lịch phát chuẩn. Ba mốc còn lại là X10, X20, X27. Số trên mô tả điều kiện của luật tại cửa sổ thử. Không cộng các mốc này vào 62 cảnh báo hoặc coi là 32 lần bỏ sót.

- **X09 CAM02** chứa cả ba lượt ngược đã tính ở X08 lúc 04:30. **X29 CAM05** trùng ba lượt ngược của X28 lúc 23:00 và có thêm ba lượt sau đó. Rà cùng đợt đã báo.
- **X20 và X21 CAM04** cùng thấy nhóm đi ngang qua mốc 27:30. Dùng X21 đại diện khi phân xử.
- Sau khi gộp theo cách trên còn **29 trường hợp cần đối chiếu độc lập**, gồm 22 trường hợp hai mô hình cùng đạt và 7 trường hợp chỉ một mô hình đạt. Trong 22 trường hợp, 12 trường hợp cùng đạt ở ít nhất 6/11 cách đặt cửa sổ. Ưu tiên kiểm tra X14, X15, X16, X18, X19, X21, X22, X23, X25, X26, X33 và X34 sau khi có nhãn mù. Tiêu chí này chỉ dùng sắp thứ tự rà.
- **X10 CAM02 lúc 22:10** có hai lượt ngược. Trong phút trước, V7 ghi 5 thuận trên 7 lượt, YOLO11n ghi 6 trên 8, vừa chạm 75%. Quanh 21:41,3 thấy người đi về phía máy bị che khi gặp người đi ngược lại. Có cơ sở nghi V7 thiếu một lượt thuận.
- **X27 CAM05 lúc 19:30** có bốn lượt ngược. V7 ghi 5 lượt nền, YOLO11n ghi 6, vừa chạm mức tối thiểu. Ở 19:03 thấy hai người đi sang phải sát nhau và một người sang trái trên bậc thềm. Cần kiểm lại cả hai chiều trước khi quyết định có đủ 75% hay không.
- **X36 CAM07 lúc 03:15** có người qua vạch hai chiều, nhiều lượt sát đầu xa của vạch và bị che. Hai mô hình khác nhau cả ở phút nền lẫn 10 giây cuối. Tách khỏi việc xác định cụm ở 03:20.

## Đọc kết quả và chạy lại

[Bảng 32 dòng](gd5-3-final.csv) ghi quan sát từng đoạn. `time` là cuối cửa sổ trên đồng hồ chung. `frame_stop` là khung đầu tiên nằm ngoài cửa sổ. Các cột mô hình ghi trung bình số người hoặc số lượt thuận/ngược của 60 giây trước → 10 giây đang xét. `*_hit` cho biết điều kiện đạt ngay mốc đó. `*_phases` đếm số lần đạt khi dịch từ −5 đến +5 giây, bước 1 giây. `both_phases` yêu cầu cùng đạt ở cùng cách đặt. `overlaps_end_tick` là cuối cửa sổ đã báo cùng camera và loại có phần giao thời gian. `review_with` là đề xuất gộp khi rà.

Chạy `python -m evaluation.check_gd53_final` từ gốc sau khi có dữ liệu [rà ban đầu](gd5-3-review.md) và [phát lại bản sửa](gd5-3-fixed.md). Dùng hai thư mục `cam07_review/{v7,yolo11n}/series`, `gd51/confirmations.csv`, `gd53_review/y11.csv` và `gd53_fixed` dưới `artifacts/runs`. Lệnh tính lại 704 trường hợp, đối chiếu điều kiện V7 ở các cửa sổ trùng lịch chuẩn với bảng phát lại và kiểm tra các cột tính toán trong CSV. Kết quả nằm ở `gd53_final/checks.csv` và `groups.csv`. Trang video cục bộ `gd53_final/index.html` cùng gói ZIP được tạo riêng, không kèm trong Git.

## Điều kiện đánh giá GD5.4

Có thể chuẩn bị tích hợp Embedded AI, dữ liệu đầu vào và đo độ trễ trên Spark ngay. Trước khi chấm precision, recall và F1, thống nhất định nghĩa sự kiện và cách ghép một-một theo loại, vùng, thời gian và vị trí cụm. Cho người rà dùng video gốc cùng bản sao mẫu trắng của 490 đoạn, tránh xem các dự đoán trước khi gán nhãn. Phân xử bất đồng rồi khóa nhãn. Chọn phiên độc lập để đánh giá khả năng tổng quát hóa vì phiên này đã được dùng để sửa luật. Giữ riêng 621 nhãn qua vạch GD1.
