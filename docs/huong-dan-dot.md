# Giao việc cho Dot · Đọc video Plaza trực tiếp

Thư mục dự án trên máy này là `D:\BigData-SE363\se363-crowd-streaming`. Làm việc từ đây. Không cần mở trình duyệt hay Streamlit. Nguyên phụ trách bộ dữ liệu. Dùng `reviewer=automated_model_review` cho các dòng do mô hình rà. Giữ riêng phần nhãn tự động đề xuất để nhóm kiểm tra sau.

## 1. Thử trước và tự tiếp tục

Mở thư mục `artifacts/runs/dot_review`. Bốn CSV ở đó là bản làm việc. Các đường dẫn trong cột `video` đều tính từ gốc dự án. Nếu dùng ZIP, giải nén vào đúng thư mục trên khi chưa có bản làm việc. ZIP chỉ chứa công cụ, hình học và biểu mẫu. Video ở sẵn trên máy.

- Chỉ đọc video, biểu mẫu và thông tin hình học cần thiết. Tránh xem nhãn gốc, kết quả YOLO, báo cáo cảnh báo và bảng dự đoán. Chỉ ghi vào `artifacts/runs/dot_review`. Không thay đổi `gt_v1`, `independent_review`, `gd53_fixed` hoặc `gd54`.
- Nếu có thể xem video trực tiếp, dùng khung hình gốc ở 10 FPS. Nếu cần ảnh có vạch, chạy lệnh bên dưới. Phải thực sự xem được hình ảnh. Nếu chỉ đọc được tên hoặc thông tin tệp, báo rõ giới hạn và để trống các dòng chưa xem.
- Rà trọn C01 trước, chạy kiểm tra rồi làm tiếp 20 clip. Sau đó làm 84 đoạn GD5 có `priority=test`, rồi 406 đoạn còn lại. Có thể chuyển sang GD5 trước nếu nhóm ưu tiên GD5.4. Lưu CSV UTF-8 sau mỗi mẫu, giữ nguyên tên cột. Khi tiếp tục, đọc lại tiến độ để tránh thêm trùng lượt.

```powershell
Set-Location D:\BigData-SE363\se363-crowd-streaming
$p = '.\.venv\Scripts\python.exe'
$d = 'artifacts/runs/dot_review'
& $p "$d/check.py"
& $p "$d/frames.py" C01 --step 5
& $p "$d/frames.py" C01 --start 40 --stop 60 --step 1
& $p "$d/frames.py" CAM07_17400 --context --step 10
```

Mở các ảnh trong `frames/<mã mẫu>/` bên dưới thư mục làm việc. Tên ảnh là chỉ số frame tính từ 0. `--step 5` lấy một ảnh mỗi nửa giây, dùng để định hướng. `--step 1` đọc đủ từng khung. Mốc `--stop` bị loại trừ. Khi đã rà xong một mẫu, có thể dùng lại video gốc để xem chi tiết. Tránh trích cả phiên thành hàng trăm nghìn ảnh cùng lúc.

## 2. GD1 · Đếm lượt qua vạch trong 21 clip

Đọc `gd1_clips.csv`. Mỗi clip dài 600 frame, từ 0 đến 599. Dùng điểm giữa hai chân, theo dõi liên tục hai bên vạch. Chỉ ghi khi điểm chân đổi phía trong đoạn giữa hai đầu vạch. Chọn frame đầu tiên ở phía mới. Nếu chỉ chạm rồi quay lại, bỏ qua. Nếu qua rồi quay về, ghi hai lượt. Hai người cùng qua ở một frame là hai dòng. Một người qua cả hai vạch cũng là hai dòng.

| Vạch | Cột lấy mã vạch | Theo mũi tên | Ngược mũi tên |
|---|---|---|---|
| Đỏ | boundary_id | IN | OUT |
| Vàng | flow_id | FORWARD | REVERSE |

Ghi từng lượt trong `gd1_crossings.csv`. Sao chép `id, file, camera_id` từ dòng clip, dùng đúng `line_id` và `direction`. Với frame thứ k trong clip, `clip_frame=k`, `frame_id=frame_id gốc+k`, `tick=tick gốc+k`. Không dùng chỉ số video dài làm `clip_frame`. Nếu cần tính chiều bằng tọa độ, `geometry.json` dùng ảnh 960 × 540. Dấu của `(x2-x1)*(y-y1) - (y2-y1)*(x-x1)` trùng `inside_side` ở phía IN hoặc FORWARD.

Trong `gd1_clips.csv`, chỉ điền `reviewed=yes` sau khi xem hết, kể cả clip 0 lượt. Khi chưa phân xử được, dùng `uncertain` và ghi khoảng frame, vạch, lý do trong `notes`. Giữ các lượt đã nhìn rõ, không đoán thêm. Khi mở lại clip đang làm dở, đối chiếu các dòng đã lưu trước khi thêm.

## 3. GD5 · 490 đoạn trong 7 video

Đọc `gd5_reviews.csv` từ đầu xuống. 84 dòng test đầu tiên phủ 245 cửa sổ 10 giây từ 29:00 đến trước 34:50. Mỗi camera có 12 đoạn test. Chỉ cần đọc mỗi video từ 28:00 để lấy ngữ cảnh cho lượt kiểm thử, rồi xem liên tục đến 34:50. Nếu chuyển sang phần còn lại, dùng cột `context_frame` của từng đoạn.

- `--start` và `--stop` ở GD5 là frame nguồn. Xem từ `context_frame` để hiểu lịch sử, chỉ chấm từ `start_frame` đến trước `stop_frame`. Đổi sang tick chung bằng `start_tick + frame nguồn - start_frame`. Bảng đã tính lệch giờ, kể cả CAM07. Không cộng bù lần nữa.
- Viền xanh trên ảnh do công cụ xuất là vùng sở hữu ước lượng sau xử lý chồng lấn. Vạch vàng có mũi tên FORWARD. Dùng ảnh gốc để kiểm tra chân bị nét vẽ che. Khi cần đo khoảng cách, dùng `spatial.plaza.Camera.to_ground` với điểm chân ở 960 × 540 và cấu hình camera trong `configs/plaza_calibration.json`. Khoảng cách pixel trên ảnh không tương đương mét.
- Điền riêng từng cột bằng `yes`, `no` hoặc `uncertain`. Chưa xem thì để trống. Thiếu lịch sử, khuất tầm nhìn hoặc không đo chắc khoảng cách thì ghi rõ trong `notes`. Dùng các tiêu chí sau làm quy ước rà, chỉ lấy bằng chứng từ video.

| Cột | event_type | Điều cần kiểm tra |
|---|---|---|
| density_spike | DENSITY_SPIKE | So sánh số người trung bình trong vùng 10 giây với 60 giây trước. Mức tăng đạt đồng thời 1 người, 50% mức cũ và 0,04 nhân diện tích vùng trong geometry.json. |
| gathering | POSSIBLE_GATHERING | Ít nhất 3 người trong bán kính 1,5 m quanh cùng tâm trong ít nhất 70/100 khung của mỗi khoảng 10 giây liên tiếp, đủ 2 khoảng. Phân biệt đứng tập trung với nhiều người đi lướt qua. |
| counterflow | POSSIBLE_COUNTERFLOW | Trong 60 giây trước có ít nhất 6 lượt qua vạch vàng, một chiều chiếm ít nhất 75%. Trong 10 giây mới có ít nhất 2 lượt ngược hướng đó và nhiều hơn hướng cũ. |

Với mỗi loại `yes`, ghi ít nhất một dòng trong `gd5_events.csv` gồm mã mẫu, camera, mã sự kiện, tick đầu, tick kết thúc loại trừ, reviewer và ghi chú. Mỗi sự kiện riêng một dòng. Cắt theo ranh giới mẫu nếu kéo dài qua nhiều đoạn. Không tạo sự kiện cho `no` hoặc `uncertain`. Khi có nhiều vùng hoặc người sát ranh, ghi rõ vị trí và khoảng thời gian cần xác minh.

## 4. Kiểm tra và bàn giao

Chạy `& $p "$d/check.py"` sau mỗi camera. Lệnh kiểm tra cấu trúc, chiều, thời gian, liên kết giữa hai bảng và tiến độ. Mẫu trống vẫn có thể qua kiểm tra định dạng. Đọc cả số lượng đã làm.

Cuối lượt, ghi `summary.md` ngay trong thư mục làm việc. Báo số clip đã xem hết trên 21, lượt từng chiều theo camera, số đoạn test đã rõ trên 84, tổng số đoạn đã rõ trên 490, danh sách mẫu chưa xem hoặc chưa chắc kèm mốc thời gian và lý do. Nêu cách xem video, tần suất lấy mẫu và giới hạn. Giữ nguyên bốn CSV. Không chạy chế độ chấm nhãn người, không dùng các dự đoán làm đáp án.

Nguyên có thể xem lại các đoạn chưa rõ và các mốc có sự kiện. Nếu cần đánh giá độc lập, người rà dùng bản trắng, xem cả đoạn không cảnh báo và chấm trước khi mở kết quả Dot. Công cụ chấm chính thức hiện cần đủ 490 dòng đã phân xử. 84 đoạn là phần ưu tiên, không tự điền `no` cho 406 đoạn còn lại.
