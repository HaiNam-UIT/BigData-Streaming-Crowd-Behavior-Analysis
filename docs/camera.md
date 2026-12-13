# Camera, timeline và vùng đếm

[Checklist GD1](../README.md#gd1) · [Chạy dự án](chay-du-an.md) · [Gán nhãn](gan-nhan.md)

### Đồng bộ thời gian khi phát lại Plaza

Lệnh `python -m ai_service.app --all-cameras` dùng cấu hình `timeline` trong
[`producer/video_sources.yaml`](../producer/video_sources.yaml) cho các tệp Plaza đã hiệu chỉnh.
Mốc 1970-01-01 UTC biểu diễn giây 0 của phiên phát lại, không phải giờ quay.
Ghép sự kiện theo `timestamp`. Cột `frame_id` vẫn là chỉ số gốc để mở lại video.
`--skip-seconds` tính theo đồng hồ chung. Video khác truyền qua `--source` không dùng các độ lệch này.

Ở 10 FPS, phiên chung có 20.983 mốc từ 0 đến 2.098,2 giây. Với mốc k,
CAM03 lấy frame k+2, CAM04 lấy k+3, CAM01/02/05/06 lấy k.
CAM07 lấy k đến hết 8377, thiếu hình tại k=8378, rồi lấy k+11 từ k=8379.
Video có chú thích hiển thị `NO FRAME` tại mốc thiếu. Khi tổng hợp dữ liệu,
phân biệt camera thiếu hình với camera có hình và không có người.
Giữ CAM06 ở độ lệch 0 frame sau khi đối chiếu CAM05 tại 00:45, 16:25, 20:45 và 30:10.
Các mốc này khớp nhất ở 0 frame. Đây là ước lượng từ hình ảnh, độ tin cậy thấp hơn khi bị che khuất.

### Sơ đồ bố trí 7 camera tại quảng trường

Mỗi dấu ● biểu thị vị trí một camera. Phía trên sơ đồ là hướng Bắc.
Sơ đồ chỉ thể hiện vị trí tương đối, không theo tỷ lệ thực tế.

```text
                      Bắc
                       ↑
┌──────────────────────────────────────────────┐
│                                              │
│   ● CAM02                                    │
│                                              │
│                                  CAM03 ●     │
│                                              │
│   ● CAM05                                    │
│                                              │
│                                      CAM07 ● │
│                                              │
│                                              │
│   CAM06 ●                      ● CAM01       │
│                                              │
│                            ● CAM04           │
└──────────────────────────────────────────────┘
```

| Camera | Zone | Hướng |
|---|---|---|
| CAM01 | `Z_E` | Đông |
| CAM02 | `Z_N` | Bắc |
| CAM03 | `Z_NE` | Bắc-Đông |
| CAM04 | `Z_S` | Nam |
| CAM05 | `Z_W` | Tây |
| CAM06 | `Z_SW` | Tây-Nam |
| CAM07 | `Z_SE` | Đông-Nam |

Thiếu camera trung tâm (`Z_C`) → không chứng minh được route xuyên tâm (xem §7.3 thiết kế).

<a id="gd17"></a>

## GD1.7 · Kiểm tra hướng qua vạch đỏ

Ngày 13/12/2026, đối chiếu cả 7 camera của `session_001`. **Giữ nguyên hướng của cả 7 vạch.**
IN là đi vào polygon xanh qua cạnh đang đo. OUT là đi ra qua cạnh đó. Hướng trong bảng
tính theo màn hình, không theo hướng Bắc của sơ đồ. Khi người đi chéo, xét phía của điểm
giữa hai chân trước và sau khi cắt vạch. Vạch vàng dùng FORWARD và REVERSE riêng.

| Camera | IN trên ảnh | OUT trên ảnh | Frame nguồn IN / OUT | Số lượt IN / OUT | Khớp một lần | Đổi phía nhiều lần | Chưa thấy đổi phía |
|---|---|---|---|---|---:|---:|---:|
| CAM01 | Trái, chếch lên | Phải, chếch xuống | 12189 / 9082 | 243 / 59 | 294 | 7 | 1 |
| CAM02 | Xuống, chếch phải | Lên, chếch trái | 1193 / 16407 | 204 / 80 | 263 | 15 | 6 |
| CAM03 | Phải, chếch lên | Trái, chếch xuống | 16737 / 15618 | 266 / 75 | 304 | 37 | 0 |
| CAM04 | Trái | Phải | 7916 / 7298 | 121 / 51 | 165 | 7 | 0 |
| CAM05 | Lên | Xuống | 8740 / 17922 | 18 / 29 | 42 | 3 | 2 |
| CAM06 | Phải, hơi chếch lên | Trái, hơi chếch xuống | 9014 / 5822 | 38 / 64 | 101 | 1 | 0 |
| CAM07 | Lên, hơi chếch trái | Xuống, hơi chếch phải | 10716 / 8801 | 50 / 21 | 66 | 4 | 1 |
| **Tổng** | | | | **940 / 379** | **1.235** | **74** | **10** |

**Cách kiểm tra**

1. [Kiểm thử hình học](../tests/test_plaza_directions.py) lấy 91 vị trí trên phần hữu hiệu
   của mỗi vạch. Tại mỗi vị trí, thử hai điểm cách vạch 10 px ở hai phía và xác định
   phía trong bằng polygon. Chạy `.\.venv\Scripts\python.exe -m pytest tests/test_plaza_directions.py -q`.
2. Với 1.319 sự kiện trong `artifacts/runs/line_final/`, xét điểm giữa đáy khung
   nhận diện của cùng track từ 6 frame trước đến 5 frame sau sự kiện tại 10 FPS.
   Chỉ dùng phần liên tục quanh lúc cắt. Dùng OpenCV kiểm tra điểm trong/ngoài polygon.
   Cả 1.235 lượt có đúng một lần đổi phía đều khớp chiều. Đây là kiểm tra tính nhất quán
   trên tracking có sẵn, chưa đo precision hay recall so với nhãn người xem.
3. Xem lại các mẫu hai chiều trên video gốc tại frame trong bảng và trước/sau 5 frame.
   Dùng `frame_id / 10` để tìm giây trong tệp nguồn, không cộng thêm offset timeline.

**Cần chú ý khi gán nhãn GD1.9** — Có 84 lượt chưa thể kết luận qua phép kiểm tra
polygon. Vạch vẽ tay lệch cạnh xanh tối đa khoảng 4,93 px ở độ phân giải 960 × 540.
Điểm chân có thể dao động do che khuất. Xem kỹ CAM02 frame 11509, CAM03 có 37 lượt
đổi phía nhiều lần và CAM05 track 5885 quanh frame 16690–16702. Khi gán nhãn crossing,
ưu tiên chuyển động chân thật qua vạch đỏ. Không dùng số lượt trong bảng làm đáp án.

## Công cụ annotation geometry

Bảy camera đã có cấu hình trong [geometry.yaml](../configs/geometry.yaml). Chỉ vẽ lại khi cần thay đổi vùng hoặc vạch. Giữ bản cấu hình đi kèm bộ mẫu để đối chiếu nhãn cũ.

```powershell
# 1. Trích 1 frame + lưới toạ độ cho mỗi camera
.\.venv\Scripts\python.exe scripts\extract_frames.py

# 2. Vẽ zone + line bằng chuột (mỗi camera ~5 phút)
.\.venv\Scripts\python.exe scripts\draw_geometry.py --camera CAM01

$runId = Read-Host "Nhập tên thư mục run có tracking_results.csv"
# Hoặc để script tự đề xuất line từ dữ liệu người thật
.\.venv\Scripts\python.exe scripts\auto_geometry.py --run $runId --report
```

**Phím trong draw_geometry:**

| Phím | Tác dụng |
|---|---|
| `L-click` | Thêm điểm |
| `R-click` | Xoá điểm cuối |
| `z` | Đổi mode ZONE ↔ LINE |
| `f` | Chọn loại đường mới, đỏ cho boundary hoặc vàng cho flow |
| `c` | Chốt shape (giữ cửa sổ mở) |
| `x` | Xoá shape cuối vừa chốt |
| `r` | Reset điểm đang vẽ |
| `i` | Đảo hướng mũi tên IN hoặc FORWARD trước khi chốt line |
| `s` | Lưu file (giữ cửa sổ mở) |
| `q` | Lưu + thoát |

Toạ độ lưu theo pixel của **frame sau resize** (`resize_width: 960` → frame 960×540).

Mỗi camera có một polygon xanh, một đường đỏ dọc cạnh vùng và một đường vàng
cắt ngang luồng người. Mũi tên đỏ chỉ hướng IN vào polygon, mũi tên vàng
chỉ chiều quy ước FORWARD. Chiều ngược lại lần lượt là OUT và REVERSE.
Một người có thể qua cả hai đường. Tính riêng từng loại, không cộng thành tổng số người.
Occupancy tính trực tiếp từ điểm giữa đáy khung nhận diện trong polygon, kể cả frame trống.
Một cạnh chỉ đo phần biên được quan sát. Chưa gán `edge_id` cho các tuyến liên camera.

Cấu hình cũ thiếu `line_type` được đọc là `boundary`. Lệnh `auto_geometry.py --apply`
chỉ cập nhật flow chính `F_<camera>_01`. Kiểm tra lại chiều quy ước sau khi vẽ.

Chạy mẫu 20 giây ở phút 8, 17 và 32 trên cả 7 camera bằng PowerShell.
Mỗi lần chạy khởi tạo lại tracker, nên chỉ so sánh ID trong cùng camera và đoạn.

```powershell
foreach ($offset in 480, 1020, 1920) {
    .\.venv\Scripts\python.exe -m ai_service.app --all-cameras --skip-seconds $offset --limit-seconds 20 --run-id "sample_$offset" --no-video
}
```

Bỏ `--no-video` để xuất video có khung nhận diện và cả hai đường. Khi đối chiếu
các file phát lại, dùng `frame_id` và FPS nguồn để tìm thời điểm trong video.

## Ghi chú kỹ thuật

- **Track ID chỉ có ý nghĩa trong 1 camera** — không ghép xuyên camera (thiết kế §6.3).
- **Không cộng mù count giữa các camera** — cần ROI/ownership để tránh đếm trùng (§19).
- **Line đếm cả 2 chiều** — 1 vạch cho IN và OUT, lọc cột `direction` nếu chỉ cần 1 chiều.
- **Synthetic chỉ dùng test pipeline** — không dùng làm kết quả AI (§5.3).
- **MOT20 dùng để đánh giá AI**, không thay thế dữ liệu plaza.
- **`sample_fps: 10`** giữ nhịp 10 FPS trong khoảng phát lại chung, trừ mốc thiếu hình của CAM07.
- Đổi `configs/app.yaml` thay vì sửa code khi tinh chỉnh threshold.
