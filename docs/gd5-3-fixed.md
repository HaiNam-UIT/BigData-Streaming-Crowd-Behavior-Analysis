# GD5.3 · Sửa cảnh báo sau khi rà video

Ngày 16/12/2026 · [Kết quả trước sửa](gd5-3.md) · [Rà 56 cảnh báo](gd5-3-review.md) · [Bảng thay đổi](gd5-3-diff.csv) · [Cấu hình và tổng hợp](gd5-3-fixed.json)

Phát lại toàn phiên 34:58,3 trên dữ liệu V7 đã lưu, với cùng 182.783 điểm người và 1.898 lượt qua vạch vàng. Kết quả sau sửa có **62 lần phát cảnh báo**. Các mốc đã rà được dùng để sửa luật, nên cần nhãn độc lập và phiên mới để đánh giá khả năng tổng quát hóa.

| Camera | Trước | Sau | Tăng mật độ | Nghi tụ tập | Đổi hướng |
|---|---:|---:|---:|---:|---:|
| CAM01 | 10 | 10 | 5 | 1 | 4 |
| CAM02 | 17 | 19 | 12 | 0 | 7 |
| CAM03 | 5 | 6 | 2 | 0 | 4 |
| CAM04 | 6 | 8 | 6 | 0 | 2 |
| CAM05 | 5 | 6 | 0 | 0 | 6 |
| CAM06 | 4 | 3 | 3 | 0 | 0 |
| CAM07 | 9 | 10 | 3 | 3 | 4 |
| **Tổng** | **56** | **62** | **31** | **4** | **27** |

## Bốn thay đổi

- **Gián đoạn ngắn.** Giữ cửa sổ 13:50–14:00 với 99/100 tick hợp nhất, lấy trung bình trên 99 tick. Điểm thiếu không đóng góp vào thời gian đủ người của cụm. Giữ mã nhóm qua tối đa một cửa sổ mất dữ liệu nếu nhóm xuất hiện lại gần vị trí cũ và đủ bằng chứng mới. Khoảng trống dài hơn buộc xác nhận lại. Có 208 cửa sổ đầy đủ, 1 cửa sổ dùng được một phần và 1 cửa sổ cuối bị loại do chỉ dài 8,3 giây.
- **Lịch sử cục bộ.** Mỗi camera có trạng thái riêng, tách lịch sử vạch khỏi lịch sử vùng. Mỗi vạch dùng số khung sẵn có của camera đó. Dữ liệu vùng vẫn phụ thuộc số tick hợp nhất do GD4.4 cung cấp. Nếu chuỗi hợp nhất thiếu quá 1 tick trong 10 giây, lịch sử mật độ bị ngắt, kể cả khi một số camera còn hình. Không tự dựng lại điểm người thiếu từ nguồn khác.
- **Thời điểm cắt vạch.** Gán lượt vào cửa sổ chứa lúc cắt, chỉ nhận khi xác nhận đến trước hạn cuối cửa sổ cộng 20 tick. Thời gian chờ 2 giây chỉ áp dụng cho đổi hướng. Có 1.892 lượt được tính, 4 lượt thuộc cửa sổ chưa hoàn tất và 2 lượt CAM07 đến sau hạn, tick 5.058 và 12.444. Nhật ký giữ chúng riêng, không dồn sang cửa sổ sau. Đây là độ trễ theo đồng hồ phát lại, chưa đo độ trễ qua Kafka/Spark.
- **Nhiều nhóm mỗi vùng.** Tìm các đĩa bán kính 1,5 m có tâm cách nhau trên 3 m, mỗi đĩa phải đạt ngưỡng cũ trong 2 cửa sổ liên tiếp. Ưu tiên cặp tách biệt có tổng thời gian hỗ trợ cao nhất, bổ sung tâm khác nếu đủ xa. Nối một-một với tâm cách tối đa 1,5 m. Nếu tâm mạnh nhất dịch sang phía khác của cụm, cho phép nối qua một tâm trung gian cùng đủ điều kiện ở hai lần tính liền nhau. Mã cụm mô tả vị trí tập trung, không nhận dạng cá nhân.

## Đối chiếu từng mốc

So theo camera, loại và cuối cửa sổ, có 51 mốc giữ nguyên, 11 mốc thêm và 5 mốc mất. Cột `window_end_tick` chỉ cuối cửa sổ, `emitted_tick` chỉ thời điểm có thể phát cảnh báo, đơn vị 0,1 giây. Mốc cuối cửa sổ được dùng dưới đây.

| Mốc đã rà | Camera | Kết thúc | Phát sau sửa | Loại |
|---|---|---|---|---|
| X07 | CAM02 | 02:50 | 02:52 | Đổi hướng |
| X08 | CAM02 | 04:30 | 04:32 | Đổi hướng |
| X24 | CAM04 | 07:40 | 07:42 | Đổi hướng |
| X28 | CAM05 | 23:00 | 23:02 | Đổi hướng |
| G5 | CAM05 | 14:00 | 14:02 | Đổi hướng |
| G4 | CAM04 | 14:20 | 14:20 | Tăng mật độ |
| G2 | CAM02 | 15:00 | 15:00 | Tăng mật độ |
| G3 | CAM03 | 15:00 | 15:02 | Đổi hướng |

Ngoài 8 mốc này, CAM05 đổi từ 07:40 sang 07:30 vì hai lượt thực sự cắt trước 07:30. Ba cảnh báo cũ số 30, 41 và 50 không còn đạt điều kiện khi tính theo lúc cắt. CAM07 bỏ báo lại số 34 lúc 14:20, giữ mã nhóm chính từ 01:30. Hai cụm bổ sung phát lúc 03:20 và 12:40. Ở mốc 03:20, hai cụm gần nhau có thể thuộc cùng một nhóm xã hội. Cần rà riêng tình huống này. Ở mốc 12:40 có nhóm phía sau bên trái tách khỏi nhóm chính.

Còn 32 mốc thử dịch cửa sổ hoặc đổi mô hình trong [danh sách rà](gd5-3-candidates.csv). Giữ bước 10 giây và detector V7 để so sánh nhất quán. Chưa xác nhận chúng là sự kiện bỏ sót.

## Chạy lại

Từ gốc dự án với dữ liệu trong gói GD5.3 ban đầu, chạy các lệnh sau.

```powershell
$p = '.\.venv\Scripts\python.exe'
& $p -m evaluation.replay_alerts --baseline --out artifacts/runs/gd53_fixed/baseline
& $p -m evaluation.replay_alerts
& $p -m evaluation.check_alert_changes
& $p -m pytest tests/test_rules.py -q
```

Bản mới ghi vào `artifacts/runs/gd53_fixed`, giữ nguyên thư mục GD5.3 ban đầu. Bảng `event_time.csv` có hạn chốt và trạng thái từng lượt. Kiểm tra chéo dùng tick gốc để tính lại mật độ và hướng, kiểm tra số điểm và thời gian quanh từng tâm đã báo. Tệp `comparison.csv` có số thứ tự cảnh báo cũ và mã mốc rà bổ sung. Bảng mẫu gán nhãn mới tính theo khung hình từng camera. Dùng bản sao riêng cho mỗi người rà.
