# So sánh dự báo trên Plaza Monitor

[Mở bản phát lại](http://127.0.0.1:8525/) · [Theo dõi luồng GD6.2](http://127.0.0.1:8525/stream) · [Chạy dự báo Task 5](task5-forecast.md)

Bản mở rộng chạy ở một cổng riêng. Màn hình **Tổng quan** giữ cách ước lượng cũ từ 60 giây trước. Chọn **Dự báo** để so sánh hai mô hình. Các tab dùng chung camera, mốc phát video và khoảng dự báo.

## Mở lại sau khi tắt máy

Trong PowerShell tại thư mục dự án SE363, chạy lệnh sau. Khi thấy máy chủ sẵn sàng, mở liên kết phát lại ở trên. Nhấn Ctrl+C trong cửa sổ vừa mở để dừng.

```powershell
.\scripts\run_task5_dashboard.ps1
```

Nếu cổng 8525 đã có phiên bản đang chạy, mở lại tab trình duyệt hoặc dùng `-Port 8526` để chạy phiên khác. Cần môi trường `.venv`, ảnh xem trước của GD6.1, các bảng V7 và thư mục `artifacts/runs/task5_forecast_20261223_1615` gồm mô hình đã kiểm tra và thư viện trong `deps`. Có thể chỉ định thư mục Task 5 khác cùng cấu trúc bằng `-Models`.

## Demo trong một phút

1. Mở **Dự báo**. Bản phát lại dừng ở **CAM07 · 32:00 · 1 phút** trong tập kiểm tra. A là Ensemble có trọng số, B là GRU. Hai ô hiển thị số người trung bình dự kiến từ 32:00 đến 33:00.
2. Nhấn phát ở tốc độ 10×. Trỏ chuột vào mốc 32:00. Đường xanh lá cho mốc này chỉ có giá trị khi đồng hồ đi tới 33:00. Vùng tô nhạt là các mốc còn thiếu số liệu đối chiếu.
3. Chọn **CAM03**, **Lượt qua vạch** và **3 phút**. Trong bảng, chọn **A** cạnh LightGBM và **B** cạnh GRU + LightGBM. Tua tới 33:50. Có 12 mốc đủ dữ liệu để tính sai số. Dự báo mới nhất kéo dài quá cuối phiên nên chỉ xem được giá trị dự báo.
4. Đổi sang **5 phút** rồi tua tới **34:50**. Sáu mốc đầu đã được đối chiếu. Nút **Xuất dữ liệu** tải CSV gồm 36 mốc đang hiển thị, trong đó 30 ô đối chiếu còn trống. Tại 34:58,3, khoảng cuối thiếu dữ liệu. Dùng nút quay lại mốc hợp lệ gần nhất.
5. Có thể thử CAM07 ở 14:00 để thấy tác động của khung hình bị thiếu. Hệ thống bắt đầu dự báo lại khi có đủ 6 khoảng liên tiếp, mỗi khoảng dài 10 giây.


## Đọc kết quả

- Số người trong vùng là trung bình trong khoảng dự báo. Lượt qua vạch là tổng lượt thuận và ngược qua vạch vàng. Giá trị dự báo là kỳ vọng nên có thể có phần thập phân.
- Mỗi điểm trên trục ngang đánh dấu **thời điểm đưa ra dự báo**. Hai đường liền vẽ dự báo của A và B, đường đứt nét vẽ giá trị đối chiếu cho đúng khoảng đó. Dùng phím mũi tên khi biểu đồ đang được chọn để xem từng mốc.
- MAE là trung bình sai số tuyệt đối. RMSE là căn bậc hai của trung bình bình phương sai số. Cả hai dùng cùng đơn vị với chỉ số đang chọn và cùng các mốc đủ dữ liệu trong biểu đồ, tối đa 48 mốc. Điểm càng thấp càng tốt. Dùng toàn bộ tập kiểm tra khi so sánh các mô hình.
- Dự báo sử dụng số người và lượt đã xác nhận trong 60 giây gần nhất. Lượt đối chiếu được tính theo thời điểm qua vạch. Dữ liệu đối chiếu đến từ bộ đếm tự động. Xem [cách chấm với nhãn tay](manual-review.md) để đối chiếu riêng.
- Phát lại tách các tập tại 21:00 và 28:00. Sau ranh giới tập, mất dữ liệu hoặc thay phiên, cần tích lũy đủ lịch sử mới. Không tính sai số cho khoảng dự báo đi qua ranh giới tập.
- Có 9 lựa chọn gồm Moving Average 60 giây, ARIMA, LightGBM, GRU, GRU + LightGBM chia đều, trung bình bốn mô hình, Ensemble có trọng số, giữ mức 10 giây gần nhất và EWMA 60 giây. Moving Average trùng với mức trung bình 60 giây trong cấu hình V7. Trọng số Ensemble được chọn riêng theo chỉ số và thời hạn trên tập xác thực.

## Luồng trực tiếp

Trang `/stream` theo dõi phiên GD6.2 do hệ thống phát dữ liệu của nhóm quản lý. Cần PostgreSQL của SE363 và một phiên có dữ liệu. Trình xem chỉ đọc `artifacts/runs/gd62/current.json`, các tệp của worker và dữ liệu Spark đã ghi vào PostgreSQL. Để xem một phiên ở vị trí khác, truyền `-LiveRoot` trỏ đến thư mục chứa `current.json` trong `artifacts/runs`. Ví dụ sau dùng phiên 7 camera đã kết thúc, với điều kiện cơ sở dữ liệu còn giữ bản ghi tương ứng.

```powershell
.\scripts\run_task5_dashboard.ps1 -Port 8526 -LiveRoot "artifacts/runs/gd62_task4_20261223_1433/size640/r1"
```

Giữ thanh thời gian ở cuối để tự theo dõi. Khi tua về trước, mốc đang xem được giữ nguyên. Mỗi cửa sổ dài 10 giây, có thêm 2 giây chờ xác nhận sự kiện và thời gian xử lý của hệ thống. Lượt đã xác nhận được dựng lại từ tệp khung hình và kiểm tra với tổng trong phút vừa qua. Trang sẽ báo chờ nếu dữ liệu chưa đồng bộ. Phiên đã kết thúc được ghi rõ trên đầu trang. Bản phát lại V7 vẫn dùng được khi PostgreSQL tắt.
