# Rà soát 96 lượt qua vạch chưa khớp của YOLO26n V7

15/12/2026 · [Benchmark](benchmark-gd1-v7.md) · [96 lượt và nhận định](benchmark-gd1-v7-review96.csv) · [21 clip](benchmark-gd1-v7-clips21.csv)

**96 là số dự đoán không ghép được với nhãn theo quy tắc GD1.** Một phần có thể là người thật bị bỏ sót trong nhãn. V7 có 598 dự đoán, trong đó 502 khớp và 96 chưa khớp. Bộ nhãn có 621 lượt, trong đó 119 lượt V7 bỏ sót. Tổng số dự đoán ít hơn số nhãn 23 lượt. 16/21 clip có FP, gồm 90 FP ở tập hiệu chỉnh và 6 ở tập kiểm thử. Đây là rà soát có tham khảo đầu ra model, chưa phải xác nhận độc lập của con người. Không cập nhật nhãn, ngưỡng hay điểm.

## Bốn lượt CAM07 trên tập kiểm thử

Clip `CAM07_t19100_f19111.mp4` bắt đầu ở frame nguồn 19111. Vạch vàng F_CAM07_01 có đoạn đếm bắt đầu tại khoảng (432,95, 84,90) trên ảnh 960 × 540. FORWARD đi từ phải sang trái, REVERSE ngược lại. Cả bốn ID đều có điểm ở hai phía trong các frame liên tiếp lúc cắt, mỗi ID chỉ tạo một lượt trên vạch vàng trong clip. Không có nhãn chưa ghép trong clip. Nhãn cùng hướng gần nhất cách ít nhất 5,4 giây. Không thấy dấu hiệu đếm lặp cùng người trong bốn lượt.

| Mã | Giây | Frame | ID | Hướng | Cách đầu đoạn | Nhận định từ video |
|---|---:|---:|---:|---|---:|---|
| 93 | 3,1 | 19142 | 29 | FORWARD | 0,97 px | Hai người đi sát nhau sau người ngồi. Chưa xác định chân cắt trong hay ngoài chấm. |
| 94 | 26,7 | 19378 | 478 | FORWARD | 7,64 px | Người áo sáng, thấy bước chân giữa hai người ngồi. Nghi thiếu nhãn. |
| 95 | 42,4 | 19535 | 874 | FORWARD | 13,40 px | Người mặc đồ tối đi qua phía dưới chấm. Bằng chứng thiếu nhãn rõ nhất. |
| 96 | 45,7 | 19568 | 88 | REVERSE | 3,97 px | Người áo xanh rêu đi sang phải, chân bị che. Có khả năng qua thật, chưa chốt. |

Trong cửa sổ ±5 frame quanh bốn lượt, có 43/44 thời điểm quan sát được ID tương ứng của V7. Tại các vị trí đó, V7 có hộp thô gần điểm theo dõi ở 43/43 thời điểm, YOLO11n và YOLO26n gốc mỗi model chỉ có 1/43. So khớp tâm đáy với sai khác ngang dưới 10 px và dọc dưới 15 px. Phép kiểm tra này lấy V7 làm mốc, chỉ giải thích vì sao hai bản gốc ít ghi nhận các lượt này. Hộp gần điểm theo dõi chưa chứng minh chân thật cắt trong đoạn.

**Độ nhạy của kết luận.** Nếu người rà độc lập xác nhận riêng #94 và #95 đúng hướng, đúng đoạn, trong ±5 frame và thêm hai nhãn vào cả ba phép chấm, F1 kiểm thử dự kiến của V7 sẽ là 92,04%, YOLO26n gốc 90,74% và YOLO11n 87,04%. Hai bản gốc không có dự đoán tương ứng. Đây chỉ là kịch bản giả định có chọn mẫu theo lỗi V7. Điểm hiện hành vẫn là 90,09%, 92,45% và 88,68%. Cần rà mù cả clip, bao gồm những lượt cả ba cùng bỏ sót, trước khi thay đổi xếp hạng.

## Phân loại sau khi xem ảnh và quỹ đạo

Mỗi lượt có một nhận định chính để tránh cộng trùng. Các cột là giả thuyết theo bằng chứng quan sát. “Đứng” chỉ người gần vạch bị che rồi lộ chân. “Đáy hộp” là các ca khác có dấu hiệu điểm đại diện chân dịch sai khi hộp co giãn. “Mép” có bất định về giới hạn đoạn. “Lệch” có nhãn chưa ghép gần đó và nghi lệch thời điểm.

| Camera | Đỏ | Vàng | Đứng | Đáy hộp | Dừng hoặc chạm | Mép | Lệch | Nghi thiếu nhãn | Chưa rõ | Tổng |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| CAM01 | 9 | 2 | 0 | 0 | 0 | 4 | 0 | 5 | 2 | 11 |
| CAM02 | 45 | 0 | 15 | 13 | 0 | 0 | 2 | 0 | 15 | 45 |
| CAM03 | 3 | 1 | 0 | 0 | 0 | 0 | 1 | 1 | 2 | 4 |
| CAM04 | 3 | 2 | 0 | 0 | 0 | 3 | 0 | 2 | 0 | 5 |
| CAM05 | 0 | 1 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 1 |
| CAM06 | 1 | 9 | 6 | 0 | 1 | 0 | 0 | 0 | 3 | 10 |
| CAM07 | 2 | 18 | 0 | 1 | 0 | 10 | 0 | 5 | 4 | 20 |
| **Tổng** | **63** | **33** | **21** | **14** | **2** | **17** | **3** | **13** | **26** | **96** |

- **CAM02** có 30 IN và 15 OUT chưa khớp ở vạch đỏ cạnh cầu thang. Clip đầu có 24, clip thứ hai 20 và clip kiểm thử 1. Riêng ID 437 trong clip đầu tạo 9 lượt đỏ, 6 chưa khớp (#21, #22, #28, #29, #32, #33) ở x từ 139,61 đến 142,88. Người phía sau đứng gần như yên trong nhiều đoạn, người đi ngang khiến đáy hộp nhảy lên rồi tụt xuống. Ba lượt còn lại cùng ID khớp thời gian với nhãn, cần rà cả ba vì nhãn không có ID. #56 ở giây 35,9 của clip kiểm thử cũng có người áo đỏ đứng gần balô bị che chân.
- **CAM06** có 9 lượt vàng cùng một clip. Nhóm người đứng cạnh cầu thang bị che bởi dòng người phía trước. #68–70 và #73–75 là các ví dụ rõ. Tại CAM02 và CAM06, độ cao đáy hộp thay đổi mạnh dễ làm điểm chân đổi phía trên vạch nghiêng.
- **CAM03** có một ca kiểm thử #60. ID 130 đi dọc rồi cắt vạch vàng tại 19183. Nhãn FORWARD 19170 đã có ghi chú thời điểm chưa chắc chắn. Hai mốc lệch 1,3 giây, có thể tạo đồng thời một FP và một FN. Chưa đủ dữ liệu ID để tự ghép.
- **CAM07** có 18 FP ở vạch vàng, trong đó 12 lượt cách một đầu đoạn tối đa 12 px. Ở frame 2321 trên vạch đỏ có hai dự đoán IN và chỉ một nhãn ghép được. ID gán cho #77 phụ thuộc thứ tự ghép. Không thể biết người nào thừa chỉ từ thời gian.
- So với YOLO26n gốc, số FP tăng từ 35 lên 96. Riêng CAM02 tăng 28, CAM07 tăng 18 và CAM06 tăng 7. Đây là chênh lệch số lượng theo camera, không phải ghép từng lỗi giữa các model.

## Kiểm tra chéo và hướng xử lý

Tái tạo ByteTrack từ hộp lưu của V7 và thông số benchmark, kiểm tra từng dòng ghép của cả 21 clip. Xem năm khung hình nguồn mỗi lượt ở −0,8, −0,3, 0, +0,3 và +0,8 giây, kết hợp quỹ đạo và ảnh rộng ở các trường hợp khó. Riêng CAM07 kiểm thử xem thêm từng khung từ −3 đến +3. Đối chiếu một-một theo clip, vạch, hướng và thời gian. Nhãn video ban đầu có tham khảo YOLO11n. Nhiều người đi cạnh nhau có thể được ghép đúng thời điểm nhưng sai người.

| Dấu hiệu chẩn đoán | 96 FP | 502 TP |
|---|---:|---:|
| Đáy hộp dịch dọc ≥20 px giữa hai frame liền nhau trong ±4 frame | 47 | 71 |
| Giao điểm cách đầu đoạn hiệu dụng ≤12 px | 28 | 49 |
| Có cả hai dấu hiệu | 4 | 4 |

Các ngưỡng trên chỉ dùng mô tả. Nếu loại mọi lượt có ít nhất một dấu hiệu, sẽ gạt cả 116 lượt đang khớp. 24/96 FP có ID tạo nhiều lượt trên cùng vạch trong clip, nhưng có thể là quay lại thật. Sáu FP có khoảng trống quan sát ngay trước lúc cắt. Tăng dung sai từ ±5 lên ±10 rồi ±15 frame và ghép lại chỉ làm FP giảm từ 96 xuống 88 rồi 83. Riêng tập test lần lượt còn 6, 6 và 5. Ghép xa hơn có thể ghép nhầm người.

1. Rà mù hai clip đầu CAM02, clip đầu CAM06 và cả ba clip CAM07. Ghi riêng trường hợp chân bị che, hai chân hai phía hoặc đi sát chấm. Dùng nhãn mới có phiên bản, chấm lại cả ba model.
2. Trên tập hiệu chỉnh, thử kiểm tra độ ổn định chiều cao hộp và chuyển động thân người trước khi xác nhận đổi phía. Ưu tiên người đứng yên bị che. So sánh TP mất đi, FP giảm và FN phát sinh theo từng vạch.
3. Giữ nguyên tập kiểm thử và ngưỡng ghép ±5 frame. Tránh thu ngắn đồng loạt vạch hoặc loại mọi track lặp.

Trong CSV, `sec` là giây từ đầu clip, `frame` là frame nguồn. `edge_px` tính từ chấm gần nhất sau khi bỏ 5% mỗi đầu. `max_dy_px` đo bước dọc lớn nhất trong ±4 frame. `nearest_gt_delta` và `nearest_fn_delta` bằng frame nhãn trừ frame dự đoán trên cùng clip, vạch và hướng. Ô trống nghĩa là không có ứng viên. `tie` báo nhiều dự đoán cùng frame, vạch và hướng. `track` chỉ có ý nghĩa trong đoạn tracking hiện tại.
