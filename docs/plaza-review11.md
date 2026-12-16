# GD1 · Rà lại 11 lượt ngày 15/12/2026

Giữ **621 nhãn gốc** để chấm. [Bảy lượt đề xuất](plaza-review13.csv) nằm riêng trong `artifacts/runs/plaza_occlusion/proposed_only_ground_truth.csv` gồm 628 dòng. Đã đối chiếu cả số lần xuất hiện theo camera, frame, vạch và hướng. Không mất dòng gốc. Chưa có clip nào được nhóm xác nhận trong `gt_v1/independent_review`.

Đã xem 12 khung nguồn cho mỗi trường hợp trong khoảng ±18 frame ở 10 FPS. Mốc dưới đây là frame trên video gốc. Ảnh ghép lưu tại `artifacts/runs/plaza_followup/case<N>.jpg`, N là số ở cột đầu. Đường vàng đánh dấu đoạn 5–95% cho cả hai loại vạch. Vòng xanh lá đánh dấu đáy hộp, xanh lam đánh dấu đỉnh. Cần xem vị trí giữa hai bàn chân khi đổi phía. Toàn bộ 11 trường hợp nằm trong tập hiệu chỉnh.

## Sáu lượt chờ phân xử

| N | Camera và frame | Nhận định sau khi xem lại |
|---|---|---|
| 2 | CAM01 IN 990 | Nghi thiếu một lượt. Hai quỹ đạo tham chiếu cắt ở khoảng 984 và 990 tại hai điểm khác nhau, gần hai dự đoán 986 và 990. Người áo nâu qua rõ. Chân người đi dọc vạch bị che. Kiểm tra lại nhãn 988 trước khi tách. |
| 7 | CAM01 OUT 1211 | Nghi thiếu một lượt sát đầu đoạn. Người mặc đồ tối theo sau người quần sáng. Hai giao điểm tham chiếu quanh 1202 và 1210. Điểm sau cách giới hạn chỉ khoảng 5 px nên cần người thứ hai kiểm tra. |
| 10 | CAM01 IN 2353 | Người quần xanh đi xa đổi phía gần 2352–2353. Hai người ở tiền cảnh đã có dự đoán 2342 và 2347. Kiểm tra khả năng nhãn 2344 đặt sớm 9 frame trước khi cộng thêm. |
| 57 | CAM03 IN 960 | Người mang túi qua rõ phía dưới. Ở đầu trên, quỹ đạo tham chiếu thứ hai cắt ở 3,9% chiều dài, ngoài mốc 5%, rất sát biên. Ưu tiên giữ một lượt ở 960. |
| 61 | CAM04 IN 2034 | Hai chân ở hai phía chấm giới hạn khi người đeo ba lô bước sang trái. Hai người gần máy đi sau. Chưa xác định điểm giữa chân có nằm trong đoạn. |
| 85 | CAM07 FORWARD 2333 | Nhóm đi từ phải sang trái qua đầu vạch. Chân bị che sau đầu người đứng trước. Cần xem chung 2326–2333 và hai lượt #83, #84. Chưa tách thêm. |

## Năm nhãn V7 mất khớp

Phát lại đúng ID và bộ lọc trên tọa độ ByteTrack đã lưu. Chiều cao tính bằng pixel ở mốc trước khi qua và lúc xác nhận. Cả năm đều bị loại vì hộp cao lên trong khi tâm ngang và đỉnh ít di chuyển. Phép ghép GD1 cho phép lệch 5 frame cùng vạch và hướng, nên hai sự kiện khớp thời gian vẫn có thể thuộc hai người.

| N và nhãn gốc | Dự đoán cũ / ID | Chiều cao | Kết luận |
|---|---|---|---|
| 100 · CAM02 IN | 98 / 367 | 71 → 134 | Khả năng cao là hộp lộ lại sau người đi trước. Người phía sau đứng cạnh bậc thềm. Chưa có bằng chứng phục hồi ID này. |
| 106 · CAM02 IN | 106 / 379 | 74 → 158 | Người quần tím lộ chân khi nhóm tiền cảnh đi qua. Chân đã ở phía dưới vạch trước lúc khuất. Không phục hồi tự động. |
| 943 · CAM02 IN | 945 / 134 | 108 → 145 | Người đứng bên bậc thềm bị che nhiều lần. Có chuyển động khác gần đó. Đối chiếu cả 939 và 943, tránh dùng ID 134 thay người khác. |
| 1337 · CAM02 IN | 1338 / 1139 | 83 → 115 | Có khả năng bị lọc nhầm. Người mặc đen đi xuống sau người áo vàng, thấy chân phía trong khi lộ ra. Mốc đổi phía bị che. |
| 1001 · CAM06 FORWARD | 1001 / 200 | 148 → 194 | Có bằng chứng qua thật. Người áo xanh lá tiến liên tục, qua sau người mang ba lô rồi đi xa khỏi vạch. Tham chiếu cắt khoảng 997. Cần kiểm tra thời điểm chính xác. |

Giữ nguyên bộ lọc. Ưu tiên thử xác nhận lại sau khi chân lộ ra ở CAM06 và CAM02 frame 1337, đồng thời kiểm tra hồi quy các ID đứng yên. Chưa cộng lại năm lượt vào kết quả.

## Kiểm chứng của nhóm

Để bổ trợ việc đọc video, đã chiếu vị trí WILDTRACK cùng ID ở hai mốc cách nhau 5 tick, nội suy giao điểm trên ảnh và đối chiếu hướng. Áp dụng cho 8 ca có dữ liệu đến tick 1995. CAM03 cộng 2 frame. Sai số hình học và thời gian, đặc biệt ở CAM02, có thể đổi kết luận sát đầu đoạn. Các quan sát này do AI rà lại.

Người kiểm tra nên [mở chế độ kiểm tra độc lập](gan-nhan.md) và xem đủ 21 clip trước khi đọc các nhận định trên. Ghi cả clip không có lượt. Khi nhóm đã đối chiếu các bất đồng và duyệt thay đổi, tạo bản mới có lịch sử quyết định và chấm lại ba model với cùng cách chia tập.

| CSV | SHA-256 |
|---|---|
| `gt_v1/line_crossing_gt.csv` | `3be3358be9d57e7aaf2ea4c26af222ec8538b056b362a2ea58fdf026f8874206` |
| `proposed_only_ground_truth.csv` | `a1f8fc3b91ff134626282ee3a27843e71f89c54cc406f3fccc3c700fb76100e0` |
