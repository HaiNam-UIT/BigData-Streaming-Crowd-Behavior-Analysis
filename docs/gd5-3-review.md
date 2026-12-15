# Rà video GD5.3 · Phiên Plaza 7 camera

[56 cảnh báo và ghi chú từng đoạn](gd5-3-review.csv) · [40 mốc đối chiếu bổ sung](gd5-3-candidates.csv) · [Luật gốc](gd5-3.md)

Đây là kết quả rà bằng AI đã biết dự đoán. Giữ nguyên 56 bản ghi, các ngưỡng, 621 nhãn GD1 và phiếu kiểm chứng độc lập. Chưa có cơ sở công bố precision, recall hay số sự kiện thực bị bỏ sót.

## Ưu tiên CAM07 và CAM02

**CAM07.** Cảnh báo số 2 lúc 01:30 và số 34 lúc 14:20 rất có thể thuộc cùng một đợt. Nhóm xuất hiện khoảng 01:15. Khung tại 13:57,7 và 13:57,9 vẫn có nhóm ở cùng vị trí, hai bên tick 8.378 bị thiếu. Các khung nguồn tương ứng là 8.377 và 8.390. Sau khi mất lịch sử, hai cửa sổ hợp lệ đầu tiên kết thúc lúc 14:20 nên phát lại. Mẫu 16:15 vẫn thấy nhóm, mẫu 16:35 đã tản. Không thể xác minh liên tục qua đoạn mất hình hoặc kết luận từng người là cùng danh tính.

**Còn một nhóm khác trong CAM07.** Mẫu khoảng 13:10–13:50 có nhóm ở phía sau bên trái cùng lúc với nhóm chính. Tại tâm (1, 3) m, cả V7 và YOLO11n đạt điều kiện cụm từ cửa sổ kết thúc 13:20 tới 13:50. Cả hai cũng có điểm tụ tập quanh (4, 4) m. Cảnh báo hiện gộp theo vùng và loại nên không báo riêng nhóm mới khi vùng còn hoạt động. Đây là trường hợp cần xem xét nếu muốn đếm từng nhóm. Tâm lưới lân cận có thể cùng mô tả một nhóm.

**CAM02.** Trong 11 lần tăng mật độ, 9 lần ổn định. Hai mốc 05:30 và 06:10 có người qua vùng nhưng YOLO11n chỉ tăng 1,36 và 1,01 người, dưới mức 1,43 của Z_N. Tổng cộng chỉ có 2 điểm do CAM06 đóng góp trong 11 cửa sổ phát báo, mỗi mốc 16:40 và 17:50 có một điểm. Không có điểm bù trong 11 cửa sổ này. Không thấy dấu hiệu phần bù CAM02–CAM06 gây ra cả loạt cảnh báo.

Trong 6 lần đổi hướng, 4 lần ổn định. Tại 08:30, hai mô hình đều thấy ba lượt thuận nhưng tỷ lệ hướng ngược ở phút trước lần lượt là 12/16 và 10/15. Tại 32:40, một lượt cắt lúc 32:29,8 được xác nhận lúc 32:30,1. Tính theo lúc cắt, tỷ lệ hướng ngược trong phút trước giảm từ 5/6 xuống 5/7, dưới ngưỡng 75%.

## Đối chiếu 56 lần phát

| Camera | Ổn định | Nhạy với mô hình | Nhạy với thời điểm | Nghi báo lại |
|---|---:|---:|---:|---:|
| CAM01 | 8 | 2 | 0 | 0 |
| CAM02 | 13 | 3 | 1 | 0 |
| CAM03 | 1 | 4 | 0 | 0 |
| CAM04 | 6 | 0 | 0 | 0 |
| CAM05 | 2 | 1 | 2 | 0 |
| CAM06 | 2 | 1 | 1 | 0 |
| CAM07 | 3 | 5 | 0 | 1 |
| **Tổng** | **35** | **16** | **4** | **1** |

Ổn định nghĩa là cùng loại cảnh báo đang hoạt động trong đúng cửa sổ với V7 và YOLO11n, cả khi dùng lúc xác nhận và lúc cắt. Ưu tiên tách số 34 ra vì có bằng chứng phát lại. Bốn mốc nhạy với thời điểm là CAM05 07:40 và 20:10, CAM06 11:20, CAM02 32:40. Các mốc này mất điều kiện theo giờ cắt V7. 16 mốc còn lại giữ điều kiện theo giờ cắt V7 nhưng thiếu đồng thuận với YOLO11n. Hai mô hình dùng chung geometry và logic đếm, có thể cùng sai.

## Rà đoạn chưa báo

Ưu tiên 8 mốc sau. Thời gian chỉ cuối khoảng kiểm tra 10 giây. Một lần đổi chiều cục bộ chưa chứng minh có người vi phạm hướng di chuyển.

| Mốc | Camera | Kết thúc | Bằng chứng |
|---|---|---|---|
| X07 | CAM02 | 02:50 | Hai lượt ngược cắt 02:44,3 và 02:49,7. Lượt thứ hai xác nhận đúng 02:50,0, bị đẩy sang cửa sổ sau. |
| X08 | CAM02 | 04:30 | Hai lượt gần biên đổi cửa sổ. Theo giờ cắt, V7 ghi 3 ngược và 2 thuận. |
| X24 | CAM04 | 07:40 | Lượt ngược tại 07:29,9 thuộc phút nền. Theo giờ cắt có 5/6 ngược trước khi 2 lượt thuận đi qua. |
| X28 | CAM05 | 23:00 | Lượt thuận ở 22:49,9 được xác nhận sau ranh giới. Theo giờ cắt, phần nền đủ 6 lượt và đoạn sau có 3 ngược so với 2 thuận. |
| G5 | CAM05 | 14:00 | Hai lượt ngược ở 13:56,0 và 13:56,5, sau 5 thuận và 1 ngược. Video CAM05 vẫn có hình. |
| G4 | CAM04 | 14:20 | Người qua từ trái sang phải và chiều ngược lại. Trung bình V7 tăng từ 0,35 lên 2,37 người. |
| G2 | CAM02 | 15:00 | Nhóm đi từ bậc thềm về phía máy. V7 tăng từ 1,26 lên 2,96 người. |
| G3 | CAM03 | 15:00 | Có 2 lượt thuận sau phút có 1 thuận và 6 ngược theo V7. |

X07, X08, X24 và X28 đều đạt trên cả hai mô hình khi dùng thời điểm cắt. Đây là kiểm tra hồi cứu. Khi triển khai trực tuyến cần xử lý lượt đến muộn trước khi chốt cửa sổ. G2–G5 chỉ xuất hiện khi thử giữ lịch sử camera còn hình qua khoảng gián đoạn CAM07. Với mật độ, dùng trung bình các tick quan sát được, bỏ đúng tick thiếu. Vạch cục bộ vẫn lấy từ video camera đó. Không điền số 0 vào khoảng trống.

Có thêm 29 mốc khi dịch cửa sổ 5 giây và 3 mốc phụ thuộc mô hình. Ví dụ X08/X09, X20/X21 và X28/X29 có thể trùng diễn biến. Không cộng 40 mốc thành số sự kiện độc lập. Nhóm thứ hai CAM07 được rà riêng về không gian, ngoài danh sách 40 mốc.

## Cách thực hiện và giới hạn

- Đọc đủ 146.973 khung gốc ở 10 FPS. Đồng bộ theo cấu hình từng camera, trích 29.395 hình ở khoảng cách 0,5 giây và bổ sung khung quanh khoảng thiếu. Xem ảnh đại diện của 490 đoạn, chuỗi ảnh chi tiết cho 56 cảnh báo, các mốc bổ sung và các đoạn sát ranh. Hình có đường xanh biểu diễn biên vùng chiếu gần đúng hoặc vạch vàng là ảnh hỗ trợ rà.
- Phần rà toàn phiên tự động dùng kết quả theo từng tick và từng lượt của hai lần chạy mô hình đã lưu. Không xem thủ công liên tục toàn bộ khung. Các sự kiện ngắn, che khuất hoặc cả hai mô hình cùng bỏ sót vẫn có thể chưa được phát hiện. Phút đầu thiếu lịch sử. Đoạn cuối chỉ có 8,3 giây, đã thử thêm cửa sổ kết thúc tại 34:58,3.
- Các cột `y11`, `v7_time`, `y11_time` chỉ trạng thái cùng mốc. Hai cột `shift` tra cửa sổ lệch ±5 giây. Với mỗi lần kích hoạt bổ sung, bỏ mốc đã có cảnh báo gốc cùng camera, cùng loại hoạt động trong ±10 giây. Thử gián đoạn G2–G5 thực hiện riêng. Mỗi dòng ghi chỉ số nguồn bắt đầu và kết thúc loại trừ cho 10 giây cuối, bắt đầu từ 0.
- Chạy `python -m evaluation.review_alerts` từ gốc dự án với dữ liệu GD5.3, `artifacts/runs/full_35m_7cam`, `gd42/report.json` và `cam07_review/yolo11n/series` trong cùng thư mục runs. Lệnh tái tạo bảng so sánh và danh sách mốc máy trong `artifacts/runs/gd53_review`. Ghi chú quan sát và trang ảnh là kết quả rà riêng. Các bản CSV trong docs không bị ghi đè.
- Khi kiểm chứng độc lập, dùng mẫu trắng của GD5.3 và video gốc trước khi xem bảng dự đoán. Ưu tiên xác minh hướng thực tế, nhóm đồng thời và mốc gần ranh giới. Giữ nhãn đã phân xử tách khỏi kết quả rà bằng AI.
