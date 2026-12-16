# GD5.3 · Thử cảnh báo nghi đếm thiếu

**Kết quả trên phiên V7 của 7 camera** — Hai lần mở `COUNT_UNCERTAIN` ở mức thông tin. Cả hai xảy ra khi cùng vùng chưa có cảnh báo GD5.3. Chưa có nhãn độc lập để xác nhận đếm thiếu do che khuất. Giữ nguyên 62 cảnh báo gốc và đầu vào GD5.4. Thử nghiệm này chạy trên dữ liệu đã lưu, chưa phát lên Kafka hoặc hiện trên dashboard.

| Vùng và khoảng cảnh báo | Trung bình trước → lúc mở | Dấu hiệu quan sát | Thời gian chờ |
|---|---|---|---|
| CAM06 · Z_SW · 01:30–02:10 | 3,81 → 2,33 người (−38,9%) | Hai track mất ở cửa sổ đầu. Ở cửa sổ xác nhận, CAM02 cao hơn giá trị hợp nhất trong vùng giao ở 23/100 tick. | 20 giây |
| CAM01 · Z_E · 04:20–05:10 | 4,29 → 2,31 người (−46,2%) | CAM03 cao hơn trong vùng giao ở 90/100 rồi 69/100 tick. | 10 giây |

Thời gian chờ tính từ cuối cửa sổ đầu tiên có đủ dấu hiệu đến khi mở cảnh báo. Nếu tính từ đầu cửa sổ đó thì lần lượt là 30 và 20 giây. Chưa biết thời điểm bắt đầu che khuất thật hoặc độ trễ của hệ thống trực tuyến.

Rà các khung hình đồng bộ cho thấy vùng giao CAM06–CAM02 hẹp, có người đi cắt nhau và che nhau ở xa. Ở CAM01 có người đi khỏi vùng, trong khi CAM03 còn thấy người sát biên. Chênh lệch có thể do vị trí chân chiếu gần biên. Cả hai cần xem lại. Các điểm vàng trên ảnh đối chiếu là quan sát của mô hình, đường xanh là biên vùng giao ước tính.

## Mức bao phủ

| Camera | Cửa sổ có mức tham chiếu | Đủ cả hai dấu hiệu | Lần mở |
|---|---:|---:|---:|
| CAM01 | 27 | 6 | 1 |
| CAM02 | 77 | 0 | 0 |
| CAM03 | 0 | 0 | 0 |
| CAM04 | 0 | 0 | 0 |
| CAM05 | 0 | 0 | 0 |
| CAM06 | 22 | 3 | 1 |
| CAM07 | 94 | 1 | 0 |

Chỉ 220/1.456 cửa sổ đủ dữ liệu có mức tham chiếu (15,1%). Ba vùng không có mức tham chiếu cần được kiểm tra riêng trước khi dùng luật chung cho cả bảy camera. Mười cửa sổ đủ dấu hiệu nằm trong 6 đoạn rà soát. Hai lần mở duy trì trạng thái cảnh báo trong 9 cửa sổ, thuộc 4 đoạn tính theo cửa sổ ra quyết định.

Nếu cho phép mở ngay sau một lần đủ dấu hiệu, số lần mở tăng từ 2 lên 4. Nếu yêu cầu số đếm phục hồi mới được tắt, thời gian bật cộng dồn tăng từ 90 lên 430 giây. Các kết quả này chỉ đo tần suất và thời lượng, chưa phân biệt đúng sai.

## Cách quyết định

- Giữ `DENSITY_SPIKE` theo GD5.3. So sánh 10 giây với 60 giây trước, yêu cầu cùng lúc tăng ít nhất 1 người, 50% và 0,04 người/m². Đây là ngưỡng phát hiện thay đổi.
- Mỗi vùng dùng 3 cửa sổ đầy đủ trước đó, mỗi cửa sổ 10 giây ở 10 Hz. Mức trung bình phải đạt 2 người và độ lệch chuẩn không quá 25% trung bình. Giữ mức tham chiếu cố định từ lần đầu đủ dấu hiệu đến khi hết chuỗi nghi vấn.
- Một cửa sổ được tính khi số người trung bình giảm ít nhất 30% và có một trong hai dấu hiệu bên dưới. Mở khi có 2 lần đạt trong 3 cửa sổ gần nhất. Khi đang bật, cần 2 cửa sổ đầy đủ liên tiếp không còn đồng thời đủ dấu hiệu mới tắt. Tắt chỉ có nghĩa là hết căn cứ nghi đếm thiếu.
  1. Ít nhất 2 track mất trong 1 giây. Mỗi track xuất hiện 5 tick liên tiếp, lần cuối ở vùng phụ trách, rồi vắng mặt trên toàn góc quay trong 10 tick. Ghi nhận ở thời điểm xác nhận mất.
  2. Một camera khác quan sát ít nhất 2 người và cao hơn số hợp nhất ít nhất 1 người trên cùng phần mặt đất trong ít nhất 20/100 tick đồng bộ. Xét riêng từng camera, không cộng các góc quay hay dùng IN trừ OUT để bù.
- Cửa sổ thiếu dù chỉ một tick hợp nhất hiện “Không đủ dữ liệu”, để trống số đếm, xóa chuỗi chờ mở và ngắt chuỗi chờ tắt. Giữ trạng thái đã mở. Cột `display_active` áp dụng điều kiện tắt sau hai cửa sổ đầy đủ cho từng loại cảnh báo ở từng vùng. Cột `baseline_active` giữ kết quả GD5.3 gốc.
- Trong 1.470 cửa sổ có 14 cửa sổ thiếu. Cả 7 vùng bị ảnh hưởng tại 13:50–14:00 do mất một tick hợp nhất, và 7 cửa sổ cuối chỉ dài 8,3 giây. Bộ 490 đoạn gốc bao phủ 1.462 cửa sổ vì đã bỏ đoạn cuối và cửa sổ thiếu hình của CAM07. Còn 6 đoạn chứa cửa sổ thiếu dữ liệu hợp nhất, cần loại khi chấm.

## Chạy lại và chấm độc lập

Từ thư mục dự án, dùng môi trường Python của dự án và các kết quả cục bộ trong `artifacts/runs/` gồm `gd44_v7/projections`, `cam07_review/v7/series` và `gd53_fixed`. Xem [cấu hình thử nghiệm](../configs/count_uncertain.yaml).

```powershell
.\.venv\Scripts\python.exe -m evaluation.replay_count_quality
.\.venv\Scripts\python.exe -m pytest tests/test_count_uncertain.py -q
```

Kết quả tại `artifacts/runs/count_uncertain/`. Xem `report.json` để biết thống kê, `windows.csv` để tra từng quyết định và `alerts.jsonl` để tra hai lần mở. Thời gian trong JSONL tính từ mốc 0 của phiên phát lại. Mỗi quyết định gắn với cửa sổ vừa kết thúc, kể cả khi kết thúc đúng biên đoạn.

1. Gửi riêng bản sao `blind_template.csv` cùng video và sơ đồ vùng cho người rà. Giữ kín `review_map.csv`, kết quả, ảnh có điểm dự đoán và các mốc nghi vấn. Dùng khung hình từ `start_frame` đến trước `stop_frame`, đối chiếu góc khác theo tick chung. Ghi số người quan sát thủ công và thời điểm vào phần ghi chú trước khi so với số đếm của hệ thống.
2. Ghi `occlusion` và `undercount` bằng `yes`, `no` hoặc `unsure`. Chỉ đánh dấu cả hai là `yes` nếu có bằng chứng đếm thiếu do che khuất tại cùng thời điểm trong đúng vùng. Nếu không xác định được nguyên nhân, chọn `unsure`. Ghi nguồn rà thực tế ở `reviewer`, mốc bắt đầu theo tick chung ở `onset_tick` nếu biết và mô tả bằng chứng ở `notes`. Để trống mốc nếu sự kiện tiếp diễn từ đoạn trước. Lưu bản đã rà thành `reviewed.csv`.
3. Chấm bằng lệnh dưới đây. Chỉ tính đoạn có người rà, đủ hai nhãn xác định và đủ dữ liệu. Cần rà cả các đoạn không cảnh báo để đo bỏ sót.

```powershell
.\.venv\Scripts\python.exe -m evaluation.score_count_quality artifacts/runs/count_uncertain/reviewed.csv
```

Đơn vị chấm là đoạn. Dự đoán dương nếu có ít nhất một cửa sổ mang trạng thái cảnh báo. `tp_without_other_alerts` đếm đoạn dương đúng mà cả đoạn không có loại cảnh báo GD5.3 nào hoạt động. `matched_delays_s` chỉ tính lần mở đầu tiên từ mốc khởi phát trong cùng đoạn. Không dùng số liệu này thay cho ghép từng sự kiện xuyên đoạn. Khi chưa có nhãn, các chỉ số chính xác để trống. Chưa có căn cứ thay detector hoặc tự cộng bù số người.
