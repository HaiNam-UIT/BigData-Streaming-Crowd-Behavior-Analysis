# Gán nhãn ảnh và video Plaza

[Checklist GD1](../README.md#gd1) · [Camera và vùng đếm](camera.md)

## Chuẩn bị

Cần Python 3.11 và bộ mẫu cục bộ `data/own_data/plaza_01/session_001/annotations/gt_v1/`.
Kiểm tra có `images/`, `videos/` và ba CSV ở cuối trang. Bộ mẫu gồm 30 ảnh và 3 clip
một phút cho mỗi camera. Nếu chưa có môi trường, chạy `py -3.11 -m venv .venv` tại thư mục gốc.

Từ thư mục gốc dự án, cài một lần rồi chạy ứng dụng trên máy cá nhân.

```powershell
.\.venv\Scripts\python.exe -m pip install -r annotation/requirements.txt
.\.venv\Scripts\python.exe -m streamlit run annotation/app.py --server.address 127.0.0.1 --server.port 8501
```

Mở [ứng dụng](http://127.0.0.1:8501), nhập tên người gán nhãn và chọn camera.
Dừng ứng dụng bằng Ctrl+C trong PowerShell.
Mở một phiên chỉnh sửa và đóng CSV trong Excel trước khi lưu.

## Quy trình

- **Ảnh** — Đếm điểm giữa hai chân trong hoặc trên viền xanh. Nhập 0 khi vùng trống.
  Nếu chưa kết luận được, để trống và ghi lý do. Lưu trước khi đổi mẫu.
- **Video** — Space để phát/dừng, ←/→ để chuyển một frame, giữ Shift để chuyển một giây.
  Ghi mỗi người một lần ở frame đầu tiên đổi phía giữa hai chấm. Vạch đỏ dùng I/O
  (IN/OUT), vạch vàng dùng F/R (FORWARD/REVERSE). IN và FORWARD cùng chiều mũi tên.
  Từng lượt được lưu ngay. Có thể chọn lại để sửa hoặc xóa. Hoàn tất cả clip không có lượt.
- **Lưu trữ** — Ứng dụng cập nhật `zone_occupancy_gt.csv`, `line_crossing_gt.csv`
  và `clip_review.csv`. Thư mục `backups/` giữ bản trước lần lưu gần nhất của từng tệp.
  Bản phát H.264 nằm trong `artifacts/runs/annotation_previews/` và có thể tạo lại.

## Quy ước qua vạch

| Vạch | Theo mũi tên | Ngược mũi tên |
|---|---|---|
| Đỏ, cạnh zone | `I` vào | `O` ra |
| Vàng, mặt cắt lối đi | `F` thuận | `R` ngược |

Dựa vào điểm giữa hai chân. Nếu chỉ chạm rồi quay về, bỏ qua. Nếu người đó thực sự
đổi phía rồi quay lại, ghi cả hai lượt. Hai người qua cùng frame cần hai lần ghi.
Một người qua cả hai vạch tạo hai sự kiện độc lập. Khi bị che khuất, ghi chú để xem lại.

## Đối chiếu tệp đã lưu

| Tệp | Kiểm tra |
|---|---|
| `zone_occupancy_gt.csv` | 210 dòng mẫu. Ô trống là chưa có đáp án, 0 là vùng trống đã xác nhận. |
| `line_crossing_gt.csv` | Mỗi lượt một dòng. Frame trong clip từ 0 đến 599. Frame nguồn và tick chung do ứng dụng tính. |
| `clip_review.csv` | 21 clip. Chỉ đánh dấu hoàn tất sau khi xem hết. Có thể mở lại để sửa. |

Nếu bấm nhầm, chọn lượt vừa ghi, xem lại frame rồi sửa hoặc xóa. Xuất CSV từ thanh bên
khi kết thúc mỗi buổi. Khi đánh giá, giữ các góc quay cùng thời điểm trong cùng một tập
và tách dữ liệu chỉnh ngưỡng khỏi dữ liệu kiểm thử.
