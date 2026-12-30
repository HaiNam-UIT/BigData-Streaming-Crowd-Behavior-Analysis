# Gán nhãn ảnh và video Plaza

[Checklist GD1](../README.md#gd1) · [Camera và vùng đếm](camera.md)

## Task 1 · Hai lượt đếm của Nam và Nguyên

Theo xác nhận của Nam ngày 31/12/2026, Nam và Nguyên đã đếm độc lập cả 210 ảnh và 21 clip. Trước khi chốt từng lượt, mỗi người không xem đáp án của người kia hoặc gợi ý từ mô hình. Xác nhận này chỉ áp dụng cho Task 1. Thống kê trước phân xử nằm trong `01_Nam_Nguyen_20261228/dong_thuan` của bộ nộp. Chạy `python -B tinh_lai.py` trong thư mục có tệp `doi_chieu_210_anh_Nam.csv` và thư mục con `nguon` để đối chiếu.

| Đơn vị | Khớp chính xác | Lệch tối đa 1 | ICC(A,1) | Kappa bậc hai |
|---|---:|---:|---:|---:|
| Ảnh | 176/210 | 203/210 | 0,9844 | 0,9844 |
| Tổng lượt mỗi clip | 2/21 | 5/21 | 0,9793 | 0,9783 |

Nam ghi 748 lượt, Nguyên ghi 708 lượt. Ghép một đối một theo clip, vạch, hướng và sai lệch tối đa 5 khung cho 620 cặp, F1 đạt 85,16%. Nhóm chốt 34 ảnh bất đồng và chọn bộ 708 lượt của Nguyên. 216 lượt chưa ghép chưa được phân xử riêng trên video.

### Nguồn của lượt đếm ảnh cũ

Tệp ảnh của Nam trên máy và bản nộp trùng khớp từng byte. Thư mục kiểm tra riêng được tạo lúc 14:54 ngày 13/12/2026. Bản sao dự phòng và lần lưu cuối lúc 23:59 cùng ngày đều có đủ 210 ảnh. [Hướng dẫn GD1 tại phiên bản 51c2134](https://github.com/HaiNam-UIT/BigData-Streaming-Crowd-Behavior-Analysis/blob/51c21343d70ad821d416c4cdb965527ad12d7c87/docs/gan-nhan.md) quy định đếm điểm giữa hai chân trong hoặc trên viền xanh và nhập 0 nếu vùng trống.

Nam xác nhận đã đếm đủ 210 ảnh ngày **13/12/2026** theo đúng hướng dẫn **GD1@51c2134**. Tệp `doi_chieu_210_anh_Nam.csv` bổ sung ngày gán và phiên bản hướng dẫn cho 210 mã ảnh. Cột `confirmation_date` ghi ngày bổ sung xác nhận 31/12/2026. Công cụ tính đồng thuận đối chiếu mã ảnh, camera, người gán và số đếm với tệp gốc. Sáu tệp nhãn nguồn được giữ nguyên.

Các số liệu GD1 bên dưới mô tả giai đoạn trước khi nhóm có đủ hai bộ nhãn người. Nhãn tự động của giai đoạn đó không tham gia tính đồng thuận giữa hai người.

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

<a id="gd18"></a>

## GD1.8 · Kết quả gán nhãn lần đầu

Hệ thống tự động đã đếm trên ảnh có viền xanh và đối chiếu thêm video gốc ở các trường hợp khó.
Tệp cục bộ `gt_v1/zone_occupancy_gt.csv` có đủ 210 số đếm, trong đó 43 ảnh có vùng trống.
Đây là mốc ban đầu để so sánh với [bộ nhãn đã chốt](#chot-anh).

| Camera | Số ảnh | Vùng trống | Ưu tiên rà soát |
|---|---:|---:|---:|
| CAM01 | 30 | 4 | 4 |
| CAM02 | 30 | 0 | 1 |
| CAM03 | 30 | 4 | 3 |
| CAM04 | 30 | 17 | 2 |
| CAM05 | 30 | 9 | 3 |
| CAM06 | 30 | 2 | 6 |
| CAM07 | 30 | 7 | 4 |

Trong 98 ảnh có ghi chú ở cột `notes`, lọc phần “rà lần 2” không phân biệt chữ hoa và chữ thường để xem 23 ảnh khó đã được
đối chiếu với video gốc ở frame mẫu và hai frame cách 0,4 giây trước và sau.
Giữ nguyên 19 ảnh và sửa 4 ảnh theo frame nguồn gồm CAM03 4182 (9 → 10),
CAM05 1930 (10 → 9), CAM06 4330 và 7620 (đều 10 → 9).
Khi kiểm tra, đếm lại trên ảnh gốc trước khi so sánh với nhãn tự động. Dùng chế độ
[kiểm tra độc lập](#blind-review) để lưu riêng. Dữ liệu ảnh và CSV nằm trên máy gán nhãn.

<a id="chot-anh"></a>

## GD1.8 · Đã chốt 210 ảnh ngày 14/12/2026

Lượt đếm độc lập của `nam` khớp nhãn ban đầu ở 150 ảnh. Có 50 ảnh lệch một người,
9 ảnh lệch hai người và 1 ảnh lệch ba người. Hệ thống tự động đã xem lại 60 ảnh trên frame
nguồn và hai frame cách 0,5 giây. Với những người bị che, có đối chiếu thêm frame lân cận
hoặc góc quay đồng bộ. Chỉ đếm theo điểm giữa hai chân tại đúng frame mẫu của camera đó.

| Camera | Ảnh bất đồng | Số ảnh thay đổi so với nhãn tự động ban đầu |
|---|---:|---:|
| CAM01 | 7 | 4 |
| CAM02 | 24 | 4 |
| CAM03 | 7 | 1 |
| CAM04 | 1 | 0 |
| CAM05 | 6 | 0 |
| CAM06 | 10 | 5 |
| CAM07 | 5 | 3 |
| **Tổng** | **60** | **17** |

Trong 60 ảnh, 43 ảnh giữ số đếm tự động, 12 ảnh dùng số đếm độc lập và 5 ảnh có kết quả
khác cả hai lượt. Riêng 23 ảnh có cờ `sensitive=1` do khó phân định sát biên hoặc
che khuất. Cờ này thuộc lần phân xử mới, tách biệt với đợt rà 23 ảnh trước đó.
Số đếm đã chốt có sự hỗ trợ của mô hình. Người kiểm tra độc lập chưa xác nhận lại từng quyết định.

Các tệp nằm dưới `data/own_data/plaza_01/session_001/annotations/gt_v1/`.

- `zone_occupancy_gt.csv` và `independent_review/zone_occupancy_gt.csv` giữ nguyên hai lần đọc.
- `final/zone_occupancy_gt.csv` chứa 210 nhãn đã chốt. `final/decisions.csv` liệt kê hai số đếm, kết quả, cờ và lý do của 60 ảnh.
- Mở `artifacts/runs/gd1_10/photos_final/index.html` trong trình duyệt để tra ảnh và so sánh các frame.
- [Chạy báo cáo với nhãn đã chốt](danh-gia-plaza.md#chot-anh). Phần kiểm tra độc lập của video còn 21 clip.

<a id="gd19"></a>

## GD1.9 · Nhãn video sơ bộ

| Camera | IN | OUT | FORWARD | REVERSE | Tổng lượt |
|---|---:|---:|---:|---:|---:|
| CAM01 | 87 | 1 | 65 | 1 | 154 |
| CAM02 | 57 | 3 | 62 | 0 | 122 |
| CAM03 | 59 | 7 | 39 | 5 | 110 |
| CAM04 | 32 | 3 | 30 | 2 | 67 |
| CAM05 | 1 | 1 | 54 | 9 | 65 |
| CAM06 | 5 | 5 | 30 | 3 | 43 |
| CAM07 | 13 | 2 | 33 | 12 | 60 |
| **Tổng** | **254** | **22** | **313** | **32** | **621** |

Đợt đầu có 624 lượt. Sau khi đối chiếu video gốc, hệ thống loại 3 nhãn ngoài đoạn vàng của
`CAM03_t19100_f19102.mp4` tại frame clip 89, 360 và 475. Giữ nguyên các mốc chưa chắc
ở frame 68, 354 và 356. Xem [lý do và kết quả đối chiếu](danh-gia-plaza.md#gd110-review).

Mỗi clip có ít nhất một lượt trên một trong hai vạch. Cả 21 clip đã được đọc đủ 600 frame.
Hệ thống tự động dùng quỹ đạo YOLO11n và ByteTrack để tìm lượt ứng viên, quét dọc hai vạch
trên video gốc và xem các khung hình chọn lọc để điều chỉnh. Có 358 lượt có ghi chú,
bao gồm các mốc thời gian ước lượng, che khuất và lượt sát đầu đoạn đo.

Trong đợt này, `reviewed=yes` ghi nhận đã rà tự động. Trước khi dùng làm tập kiểm thử
GD1.10, cần người xem lại video không kèm dự đoán để tránh thiên lệch khi đánh giá
chính YOLO11n. Kiểm tra cả lượt thiếu và lượt thừa.

<a id="blind-review"></a>

## Kiểm tra độc lập, ẩn đáp án

Người kiểm tra dùng cửa sổ PowerShell mới tại thư mục gốc. Đóng các báo cáo có dự đoán
trước khi bắt đầu. Giữ nguyên bộ mẫu, kể cả các ảnh trống và đoạn video ít người.

```powershell
$env:PLAZA_BLIND_REVIEW = "1"
.\.venv\Scripts\python.exe -m streamlit run annotation/app.py --server.address 127.0.0.1 --server.port 8502
```

Mở [phiên kiểm tra độc lập](http://127.0.0.1:8502). Thanh bên phải hiện **Kiểm tra độc lập**.
Nhập tên hoặc mã người kiểm tra. Trên máy đã có 210 nhãn độc lập, giữ nguyên các ảnh và
chuyển sang **Video · Qua vạch**. Xem đủ 21 clip và ghi các lượt theo quy ước bên dưới.
Nếu làm một lượt độc lập mới trên máy khác, cần đếm đủ cả 210 ảnh.
Bấm hoàn tất cho cả clip không có lượt. Lần mở đầu tạo ba CSV trống đáp án từ manifest
và cấu hình hình học trong `gt_v1/independent_review/`. Những lần mở sau tiếp tục từ dữ liệu đã lưu.
Một bộ CSV dành cho một lượt kiểm tra. Chế độ này dùng chung tệp ảnh và video với bộ ban đầu.

Sau khi hoàn thành, dừng Streamlit bằng Ctrl+C và chạy đối chiếu.

```powershell
.\.venv\Scripts\python.exe -m evaluation.compare_readings --human
Remove-Item Env:PLAZA_BLIND_REVIEW
```

Kết quả nằm ở `artifacts/runs/gd1_10/blind/human_comparison/`. Xem lại các mẫu khác nhau trên
video gốc trước khi thống nhất nhãn chính thức. Lệnh không tự sửa nhãn và không thể tự xác minh
danh tính hay tính độc lập của người kiểm tra.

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
