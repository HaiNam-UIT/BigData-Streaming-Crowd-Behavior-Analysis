# Đếm tay và đối chiếu cảnh báo Plaza

## Chấm lại từ gói minh chứng

Giải nén gói minh chứng vào thư mục riêng. Từ thư mục gốc dự án, thay đường dẫn đầu vào bên dưới bằng thư mục `inputs` đã giải nén. Chọn một đường dẫn đầu ra chưa tồn tại. Chỉ cần Python 3.11 trở lên, không cần video, GPU hoặc dịch vụ phát luồng.

```powershell
python -B -m evaluation.rescore_manual .\minh_chung\inputs .\ket_qua_lan_1
```

- `inputs/labels` chứa 7 CSV đếm người và 7 CSV cảnh báo. Giữ nguyên các tệp `cameras.csv`, `predictions.csv`, `selected.csv` và `alert_flags.csv` khi so sánh hai lượt gán.
- Trong `33_validation_vs_manual.csv`, dùng các hàng `selected_on_validation` để đánh giá cấu hình chọn trước. Các khoảng 1, 3 và 5 phút có thể chồng lấn. Số người là trung bình trong vùng, lưu lượng là tổng hai hướng qua vạch.
- Trong `34_consistency.csv`, lọc cột `review` khác rỗng để tìm đoạn cần xem lại. Kiểm tra số người chỉ giúp phát hiện một số mâu thuẫn. Việc xác nhận tụ tập còn cần vị trí và thời lượng trên video.
- Trong `34_alert_scores.csv`, dùng `as_recorded` cho kết quả theo nhãn đã ghi. Chỉ dùng `excluding_flagged` để khảo sát ảnh hưởng của việc loại mẫu. Một đoạn dương khi có ít nhất một mục Có. Nếu còn Chưa rõ và không có mục Có thì đoạn đó được bỏ qua khi tính điểm.

## Gán và rà soát trên máy có video

Dùng môi trường Python của dự án với NumPy, OpenCV và PyYAML. Đặt đủ 7 video theo `producer/video_sources.yaml`. Ứng dụng dùng vùng sở hữu trên mặt đất và vạch lưu lượng từ cấu hình của dự án, chỉ chạy trên máy cục bộ. Mỗi phiên lưu riêng trong `artifacts/runs/manual_<tên phiên>`.

```powershell
python -B -m annotation.plaza_review.server --session v1 --open
```

1. Nhập tên người gán. Với Task 33, ghi số người trong viền xanh ở khung đầu và những lần thay đổi. Nhấn F hoặc R cho từng lượt qua vạch vàng theo hoặc ngược mũi tên. Mỗi camera có 60 đoạn từ 24:50 đến 34:50.
2. Với Task 34, xem lại video và 60 giây trước khi chọn Có, Không hoặc Chưa rõ cho từng loại cảnh báo. Mỗi camera có 35 đoạn từ 29:00 đến 34:50.
3. Khi đủ 665 đoạn, xuất 14 CSV. Dùng đúng tên người gán và một tên phiên mới để tạo bản sao rà soát. Lệnh sau chỉ cần chạy một lần. Nếu không có đoạn cần rà, ứng dụng sẽ dừng trước khi tạo phiên mới.

```powershell
python -B -m annotation.plaza_review.server --session v2 --review-from v1 --reviewer "Ten nguoi gan" --port 8751 --open
```

Ứng dụng hiển thị câu trả lời cũ bên cạnh mục cần xác nhận. Xem video, ghi lý do và xác nhận từng đoạn. Nếu thay đổi số đếm, các cảnh báo phụ thuộc có thể cần xác nhận lại. Để mở lại bản sao, chạy lệnh sau.

```powershell
python -B -m annotation.plaza_review.server --session v2 --port 8751 --open
```

Sau khi xuất đủ 14 CSV lần nữa, sao chép thư mục `inputs` thành một bản mới. Đặt đúng 14 tệp vừa xuất trong thư mục `labels` của bản mới và chấm vào một thư mục kết quả khác. Giữ cả hai phiên để đối chiếu.
