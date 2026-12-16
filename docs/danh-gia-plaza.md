# GD1.10 · Đánh giá đếm người tại Plaza

<a id="chot-anh"></a>

## Chốt phần ảnh ngày 14/12/2026

Đã [đối chiếu 60 bất đồng](gan-nhan.md#chot-anh) và lưu 210 số đếm vào
`gt_v1/final/zone_occupancy_gt.csv`. Chạy lại trên quỹ đạo YOLO11n + ByteTrack đã lưu
của 7 camera, cùng vùng, cùng ngưỡng và mốc chia tick 10000. Không huấn luyện lại.

| Bộ nhãn so với cùng dự đoán | Ảnh kiểm thử | MAE (người) | RMSE (người) | Số ảnh khớp |
|---|---:|---:|---:|---:|
| AI ban đầu | 115 | 0,209 | 0,528 | 95 |
| Người đếm độc lập | 115 | 0,313 | 0,659 | 85 |
| **Đã chốt sau phân xử** | **115** | **0,217** | **0,519** | **93** |

Trên 95 ảnh hiệu chỉnh, MAE sau phân xử là 1,368 và RMSE là 2,026. Trong 17 ảnh thay đổi
so với nhãn AI ban đầu, 11 thuộc tập hiệu chỉnh và 6 thuộc tập kiểm thử. Sai số khác nhau
do thay nhãn tham chiếu. Lượt đếm độc lập là đối chứng ít phụ thuộc vào dự đoán hơn,
vì bộ nhãn chốt có dùng lại nhãn AI ban đầu và có AI phân xử.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m evaluation.evaluate_plaza --final-photos --full-session
```

Kết quả theo camera nằm trong `artifacts/runs/gd1_10/photos_final/eval/occupancy.csv`.
Cờ `--final-photos` chỉ đổi nguồn nhãn ảnh và thư mục kết quả mặc định. Dữ liệu 21 clip
vẫn lấy từ bộ 621 lượt sơ bộ. 647 lượt trong `nguyen_ai` là gợi ý AI lưu riêng. Cần hoàn thành
[kiểm chứng video độc lập](gan-nhan.md#blind-review) trước khi chốt precision, recall và F1.

## Tái hiện kết quả sơ bộ

Những số liệu bên dưới dùng bộ nhãn AI ban đầu có tham khảo quỹ đạo đang được chấm.

### Chạy từ thư mục gốc dự án

```powershell
.\.venv\Scripts\python.exe -X utf8 -m evaluation.evaluate_plaza --baseline --full-session --out artifacts/runs/gd1_10/baseline_current_labels
.\.venv\Scripts\python.exe -X utf8 -m evaluation.evaluate_plaza --full-session --out artifacts/runs/gd1_10/current
```

[Công cụ](../evaluation/evaluate_plaza.py) dùng pandas, NumPy và PyYAML. Cần có dữ liệu cục bộ sau khi clone.

- `--gt` mặc định là `data/own_data/plaza_01/session_001/annotations/gt_v1`, gồm manifest, ba CSV nhãn và `geometry.yaml`.
- `--run` mặc định là `artifacts/runs/full_35m_7cam`. Mỗi thư mục CAM01–CAM07 cần `tracking_results.csv` và `run_metadata.json`. Công cụ tính lại lượt qua vạch từ toàn bộ lịch sử của các track xuất hiện trong clip, không chạy lại YOLO.
- `--baseline` dùng tham số đếm lúc trích mẫu. Mặc định dùng `--geometry configs/geometry.yaml`. Chương trình kiểm tra vạch, vùng và giới hạn hai đầu trùng với bộ nhãn.
- `--full-session` tính lại bộ đếm trên toàn bộ track, xuất `session_events.csv` và `session_counts.csv`. Bỏ tùy chọn này để chỉ xử lý track liên quan tới clip. Chỉ các đoạn gán nhãn được chấm điểm ở cả hai chế độ.
- `--out` mặc định là `artifacts/runs/gd1_10/current`. Dùng thư mục khác cho mỗi lần chạy để tránh ghi đè và lẫn tệp. Để tái hiện lần đầu, thêm `--gt artifacts/runs/gd1_10/review_2/original` nếu có bản sao cục bộ.

## Cách chấm

- Chia theo tick chung của 7 camera. Trước tick 10000 dùng chỉnh ngưỡng, từ 16 phút 40 giây trở đi dùng kiểm thử. Mốc này giữ nguyên từng clip và dành một clip mỗi camera cho kiểm thử. Chỉ chỉnh tham số trên tập đầu.
- Dùng `frame_id` nguồn để tra quỹ đạo. Đếm số track khác nhau có điểm giữa đáy hộp nằm trong polygon tại đúng frame ảnh. Tính cả ảnh có số đếm bằng 0. MAE là sai số tuyệt đối trung bình, RMSE là căn trung bình bình phương sai số, cùng đơn vị người.
- Ghép một đối một theo thứ tự thời gian trong cùng clip, camera, vạch và chiều, lệch tối đa 5 frame (0,5 giây ở 10 fps). Cùng lúc có thể có nhiều lượt. Cặp khớp là TP, dự đoán dư là FP, nhãn chưa ghép là FN. Ghép theo thời gian không xác minh danh tính người.
- Cộng TP, FP, FN trước khi tính precision, recall và F1. Ô trống biểu thị mẫu số bằng 0. Clip đã duyệt có 0 lượt vẫn được tính khi tìm dự đoán dư.

## Kết quả với nhãn AI ban đầu

| Tập | Ảnh | MAE | RMSE | Clip | Lượt gán nhãn |
|---|---:|---:|---:|---:|---:|
| Chỉnh ngưỡng | 95 | 1,211 | 1,838 | 14 | 566 |
| Kiểm thử | 115 | 0,209 | 0,528 | 7 | 58 |

| Tập | Vạch | TP | FP | FN | Precision | Recall | F1 |
|---|---|---:|---:|---:|---:|---:|---:|
| Chỉnh ngưỡng | Đỏ | 163 | 20 | 85 | 0,891 | 0,657 | 0,756 |
| Chỉnh ngưỡng | Vàng | 221 | 3 | 97 | 0,987 | 0,695 | 0,815 |
| Kiểm thử | Đỏ | 25 | 1 | 3 | 0,962 | 0,893 | 0,926 |
| Kiểm thử | Vàng | 21 | 2 | 9 | 0,913 | 0,700 | 0,792 |

Tập kiểm thử chỉ có 58/624 lượt. Điểm cao hơn ở tập này chưa chứng minh hệ thống hoạt động tốt hơn khi đông người.

## Đọc kết quả và rà nhãn

`report.txt` tóm tắt hai tập. `occupancy.csv` và `crossing.csv` tách từng camera và có dòng tổng ALL.
`photos.csv` ghi sai số dự đoán trừ nhãn. `clips.csv` tổng hợp từng clip. `matches.csv` ghi từng lượt theo frame nguồn.

<a id="gd110-review"></a>

## Rà soát lần hai và chạy lại bộ đếm

Mốc dưới đây tính từ đầu từng clip. Chỉ sửa nhãn khi quan sát được người đi ngoài đoạn đo.
Đã xem lỗi trên tập kiểm thử nên cần một đợt kiểm tra độc lập trước khi kết luận.

| Camera | Giây | Kết quả rà 12 lượt chưa khớp ban đầu |
|---|---|---|
| CAM01 | 5,1 và 8,3 | Hai người đi sát nhau qua đỏ rồi vàng. Chỉ track 11498 được đếm trong cặp này ở cả hai vạch. |
| CAM03 | 5,1 | Hai người qua đỏ, track 12208 chỉ xuất hiện khi đã ở phía trong. |
| CAM03 | 6,8 | Một người đi dọc vạch vàng. Dự đoán ở 8,1 giây. Giữ mốc cũ chờ người kiểm tra. |
| CAM03 | 8,9, 36,0 và 47,5 | Bỏ một REVERSE và hai FORWARD vì điểm giữa hai chân đi ngoài chấm cuối vạch vàng. |
| CAM03 | 35,4 và 35,6 | Giữ hai nhãn sát đầu vạch đỏ và vàng vì chân bị che hoặc nhấc lên. |
| CAM03 | 47,1 | Track 12513 đổi phía trước khi đứt. Bộ đếm mới kịp xác nhận. |
| CAM06 | 2,5 | Track 8201 đã ghi FORWARD lúc 1,7 giây khi đáy hộp vừa chạm vạch. Chân thật qua muộn hơn. |
| CAM07 | 8,5 | Track 11557 thiếu frame 83–86. Xuất hiện lại rồi mất frame 89 trước khi đủ thời gian xác nhận. |

### Chọn tham số trên 14 clip chỉnh ngưỡng

Chọn F1 gộp cao nhất trong các phương án đã thử. Với nối khoảng trống tắt, thời gian chờ
0,2 / 0,3 / 0,4 / 0,5 giây cho F1 lần lượt 81,07% / 81,40% / 80,04% / 78,93%.
Giữ 0,3 giây và cho phép mất tối đa 0,2 / 0,4 / 0,6 giây cho F1 lần lượt 81,64% / 81,99% / 82,34%.
Tập chỉnh ngưỡng chuyển từ 384 TP, 23 FP, 182 FN sang 415 TP, 27 FP, 151 FN.

Bộ đếm chỉ nối cùng ID đang tiến tới vạch từ phía ổn định. Quan sát mới phải vượt vùng đệm
ở phía đối diện, độ dịch chuyển không quá một chiều dài vạch mỗi giây và giao điểm phải
nằm giữa hai chấm. Ghi thời gian của lần đầu thấy lại người đó, chờ thêm 0,3 giây để
xác nhận. Không cộng thời gian mất dấu vào thời gian chờ. Không suy thêm người từ một ID.

### Đối chiếu 7 clip kiểm thử

| Nhãn toàn bộ / kiểm thử | Bộ đếm | TP | FP | FN | Precision | Recall | F1 |
|---|---|---:|---:|---:|---:|---:|---:|
| 624 / 58 | Cũ | 46 | 3 | 12 | 93,88% | 79,31% | 85,98% |
| 624 / 58 | Mới | 47 | 4 | 11 | 92,16% | 81,03% | 86,24% |
| 621 / 55 | Cũ | 46 | 3 | 9 | 93,88% | 83,64% | 88,46% |
| 621 / 55 | Mới | 47 | 4 | 8 | 92,16% | 85,45% | 88,68% |

Trên cùng 55 nhãn, F1 tăng 0,22 điểm phần trăm. F1 vạch vàng tăng từ 84,00% lên 86,27%.
F1 vạch đỏ giảm từ 92,59% xuống 90,91%. CAM02 có thêm một OUT sai tại 35,9 giây
khi chân người đứng yên bị che. CAM01 có một dự đoán sát đầu đỏ tại 46,8 giây cần rà lại.
Hai cặp lệch thời điểm ở CAM03 và CAM06 mỗi cặp tạo cả FP và FN. Số đếm trên ảnh không đổi.

### Lượt qua vạch trên toàn bộ quỹ đạo 35 phút

| Camera | Cũ | Mới |
|---|---:|---:|
| CAM01 | 484 | 514 |
| CAM02 | 652 | 704 |
| CAM03 | 564 | 601 |
| CAM04 | 317 | 336 |
| CAM05 | 323 | 352 |
| CAM06 | 270 | 282 |
| CAM07 | 253 | 278 |
| **Tổng** | **2.863** | **3.067** |

Đây là lượt qua cả hai loại vạch, có thể cùng người ở nhiều vạch và góc quay.
Chưa có nhãn cho toàn bộ phiên để xác minh 204 lượt tăng ròng. Cả hai cấu hình đều
không ghi hai lượt cách nhau ≤ 1 giây trên cùng camera, vạch và ID. Kiểm tra này
không phát hiện đếm trùng khi đổi ID. Tiếp theo cần rà CAM02 và CAM07, ưu tiên
đoạn đông, người đứng yên bị che và trường hợp nhiều người chỉ có một quỹ đạo.

<a id="blind-model"></a>

## Đối chiếu tự động bằng mô hình thứ hai

Lệnh đầu dùng video nguồn, manifest, hình học và trọng số cục bộ
`artifacts/models/yolo26n.pt`. Lệnh sau mới đọc đáp án và so sánh.
Đợt này dùng Ultralytics 8.4.208, ảnh đầu vào 512, BoT-SORT khởi tạo lại mỗi clip
và tắt bù chuyển động camera. Đếm ảnh với ngưỡng tin cậy 0,3. Với video, giữ phát hiện
từ 0,1 và xét đổi phía qua vùng đệm 3 px, cách nhau tối đa 5 frame. Ghép hai lượt đọc
theo cùng camera, clip, vạch, chiều và dung sai ±5 frame.

```powershell
.\.venv\Scripts\python.exe -m evaluation.blind_plaza
.\.venv\Scripts\python.exe -m evaluation.compare_readings
```

| Camera | Ảnh cùng số đếm / 30 | Lượt khớp | Chỉ nhãn AI ban đầu sau rà soát | Chỉ lần đọc thứ hai |
|---|---:|---:|---:|---:|
| CAM01 | 11 | 90 | 64 | 1 |
| CAM02 | 20 | 76 | 46 | 30 |
| CAM03 | 14 | 75 | 35 | 5 |
| CAM04 | 26 | 55 | 12 | 2 |
| CAM05 | 18 | 48 | 17 | 4 |
| CAM06 | 13 | 36 | 7 | 0 |
| CAM07 | 18 | 17 | 43 | 5 |
| **Tổng** | **120 / 210** | **397** | **224** | **47** |

Đã đọc đủ 12.600 frame của 21 clip. Có 90 ảnh và 20 clip có bất đồng. Trong 7 clip
kiểm thử có 47 lượt khớp, 8 lượt chỉ có ở bộ nhãn và 3 lượt chỉ có ở lần đọc thứ hai.
Ví dụ, CAM05 lúc 27,7–28,1 giây có hai dự đoán ngược chiều, nhưng người trong video
đi dọc sát vạch. Không tự thêm hai lượt này.

Xem `photos.csv`, `clips.csv`, `crossings.csv` trong
`artifacts/runs/gd1_10/blind/model_comparison/`. Cột `difference` là lần đọc thứ hai
trừ số đếm hiện có. Hai mô hình cùng họ YOLO có thể cùng mắc lỗi che khuất.
Các số trên đo mức đồng thuận giữa hai lần chạy AI. [Lần đếm ảnh độc lập và kết quả đã chốt](#chot-anh)
được báo cáo riêng. Video còn chờ [người kiểm tra độc lập](gan-nhan.md#blind-review).
