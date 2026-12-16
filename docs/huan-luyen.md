# Huấn luyện và đánh giá mô hình SE363

[README](../README.md) · [Notebook Kaggle](../notebooks/SE363_train.ipynb) · [Mã huấn luyện](../training/) · [Cách đối chiếu nhãn Plaza](danh-gia-plaza.md)

**Bắt đầu với GRU dự báo lưu lượng.** Chỉ cần một bảng số liệu nhỏ của 7 camera. Sau đó thử Autoencoder để chọn đoạn video cần rà, rồi mới dùng GPU cho CNN và YOLO. Person Re-ID chờ nhãn cùng người qua nhiều camera. Nhóm có thể dùng GRU cho nhánh dự báo và Autoencoder cho nhánh bất thường, chưa cần huấn luyện cả LSTM và Isolation Forest.

Các kết quả CPU dưới đây đến từ lần chạy ngày 13/12/2026, seed 363, trong `artifacts/runs/train_v1/`. Xem riêng [fine-tune YOLO26n trên Plaza V7 bằng CUDA](plaza-yolo26n-finetune.md) ngày 15/12/2026. Hệ thống Plaza vẫn dùng `artifacts/models/yolo11n.pt` cùng ByteTrack.

## 1. Chạy trên Kaggle

[Kaggle Notebooks](https://www.kaggle.com/docs/notebooks) có [môi trường CPU và GPU](https://github.com/Kaggle/docker-python). Các gói sau đã được tạo cục bộ ở `D:\BigData-SE363\SE363-Dataset\kaggle\`. Máy khác có thể tạo lại bằng lệnh ở mục 2.

| Tệp | Dùng khi nào | Thành phần |
|---|---|---|
| `se363-core.zip` | Luôn dùng, khoảng 23 KB | Thư mục `training/` và `plaza_10s.csv`, chỉ có số liệu tổng hợp theo camera |
| `se363-mot.zip` | Thêm khi chạy phần ảnh, khoảng 68 MB | 360 ảnh, nhãn hộp, số đếm, `mot.yaml`, trọng số YOLO11n gốc |
| `se363-results.zip` | Mở ở máy để xem kết quả CPU | 4 trọng số đã học, mã Python, các bảng dự đoán và `metrics.json`. Để riêng với đầu vào Kaggle |

1. Vào [Kaggle Datasets](https://www.kaggle.com/datasets). Tạo dataset riêng tư từ `se363-core.zip`. Chỉ tải dữ liệu mà nhóm được phép xử lý trên dịch vụ ngoài. Với [MOT20](https://motchallenge.net/data/MOT20/), kiểm tra điều kiện sử dụng và quyền tải lên trước khi thêm gói ảnh. Có thể giữ phần ảnh ở máy.
2. Tạo notebook, nhập [SE363_train.ipynb](../notebooks/SE363_train.ipynb) rồi dùng **Add Input** để thêm dataset. Notebook đọc được ZIP đúng tên hoặc cây thư mục đã giải nén. Sau giải nén, `plaza_10s.csv` phải nằm cạnh thư mục `training/`. Tương tự, `yolo11n.pt` nằm cạnh thư mục `mot/`.
3. Chạy **Run All**. Với gói core, ô CNN và YOLO tự bỏ qua. Đọc `forecast` trong kết quả đầu tiên. Ví dụ, nếu MAE của `flow_crossings.gru` thấp hơn `persistence`, GRU dự báo số lượt qua vạch tốt hơn cách lấy lại giá trị phút trước trên tập đang xét.
4. Để chạy thêm ảnh, gắn gói MOT, giữ `RUN_IMAGES = True`, chọn GPU nếu có và chạy lại từ ô đầu. CUDA được kiểm tra tự động. Nếu thiếu Ultralytics, cần Internet cho bước cài thư viện. Chỉ bật Re-ID sau khi có `reid.csv` và ảnh hợp lệ.
5. Tải `/kaggle/working/se363-…-results.zip` ở đường dẫn ô cuối in ra. Lưu kèm notebook. Bên trong có `config.json`, `series/` và các thư mục đã chạy như `counting/`, `detection/`, `reid/`. Giải nén vào thư mục mới để giữ nguyên lần chạy trước.

**Lần đầu** dùng `YOLO_EPOCHS = 3`, `IMAGE_SIZE = 512`, `BATCH = 4` để so với bản CPU. Khi có GPU, thử 20–30 epoch và kích thước 960. Nếu thiếu bộ nhớ GPU thì giảm batch xuống 2 hoặc 1. Tốc độ và kết quả có thể khác theo thiết bị và phiên bản thư viện. Đừng chọn cấu hình theo điểm test. Dùng validation để chọn, sau đó đánh giá một lần trên dữ liệu mới đã khóa.

## 2. Tự chạy trên Windows

Chạy PowerShell tại thư mục gốc repo sau khi [cài môi trường](chay-du-an.md). Bản CPU dùng Python 3.11, PyTorch 2.15.0, torchvision 0.29.2 và Ultralytics 8.4.208. Nếu đã có các gói Kaggle, chỉ cần giải nén `se363-core.zip` và gói ảnh tùy chọn vào cùng một thư mục rồi chạy các lệnh huấn luyện với đường dẫn tương ứng.

### Chuỗi thời gian Plaza

Cần `artifacts/runs/full_35m_7cam/CAMxx/{tracking_results.csv,run_metadata.json}`, [timeline](../producer/video_sources.yaml) và `session_events.csv` của cả phiên. Nếu thiếu file sự kiện, chạy lệnh đánh giá dưới đây với bộ nhãn `gt_v1` đầy đủ. Bỏ qua lệnh đó khi đã có kết quả phù hợp.

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m evaluation.evaluate_plaza --full-session
& $py -m training.prepare_plaza
& $py -m training.series --epochs 60 --out artifacts/runs/train_v2/series
```

Nếu chỉ có gói core, sau khi giải nén vào `artifacts/runs/input/`, thay ba lệnh trên bằng lệnh này.

```powershell
.\.venv\Scripts\python.exe -m training.series --data artifacts/runs/input/plaza_10s.csv --out artifacts/runs/train_v2/series
```

### Ảnh MOT20 và kiểm tra chuyển sang Plaza

Bốn thư mục nguồn nằm ở `data/public/MOT20/train/MOT20-xx/`. Bỏ qua `prepare_mot` khi đã có `artifacts/runs/train_v1/mot/`. Script yêu cầu thư mục đầu ra mới khi tạo bộ ảnh và khi chạy YOLO. Dùng một thư mục riêng cho mỗi lần thử.

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m training.prepare_mot --stride 25 --size 960
& $py -m training.counting --epochs 20 --device cpu --out artifacts/runs/train_v2/counting
& $py -m training.detection --epochs 3 --size 512 --batch 4 --device cpu --out artifacts/runs/train_v2/yolo_cpu
& $py -m training.check_plaza --candidate artifacts/runs/train_v2/yolo_cpu/fine_tune/weights/best.pt --out artifacts/runs/train_v2/plaza_check
```

Có thể dùng `--device cuda:0` với bản PyTorch hỗ trợ GPU. Khi dùng gói MOT đã giải nén ở `artifacts/runs/input/`, truyền `--data artifacts/runs/input/mot` cho CNN, `--data artifacts/runs/input/mot/mot.yaml --weights artifacts/runs/input/yolo11n.pt` cho YOLO. Để kiểm tra bản Kaggle trên Plaza, thay giá trị `--candidate` bằng đường dẫn tới `detection/fine_tune/weights/best.pt` vừa tải. Cần đủ video gốc, `gt_v1` và YOLO11n gốc ở máy.

### Tạo lại gói dữ liệu

```powershell
.\.venv\Scripts\python.exe -m training.package --out ..\SE363-Dataset\kaggle --mot
```

Bỏ `--mot` nếu chỉ cần core. Thêm `--results` để đóng gói cả kết quả khi đã có đủ `series/`, `counting/`, `yolo_cpu/`, `plaza_check/` dưới `artifacts/runs/train_v1/`. Có thể chọn thư mục thí nghiệm khác bằng `--run` nếu bên trong có cả `plaza_10s.csv` và dữ liệu tương ứng. Các ZIP cùng tên trong thư mục đích sẽ được tạo lại. Lệnh này chạy cục bộ.

## 3. Dữ liệu nào học được gì?

| Nguồn | Đầu vào và nhãn | Cách chia |
|---|---|---|
| MOT20 train | Lấy mỗi 25 frame một ảnh. Chỉ giữ người đi bộ có cờ hợp lệ và lớp 1. Cắt hộp theo biên ảnh, đổi sang lớp 0 `person` của [YOLO](https://docs.ultralytics.com/datasets/detect/). Số hộp hợp lệ là nhãn đếm toàn ảnh | Train 01 + 03 có 115 ảnh và 13.478 hộp. Validation 02 có 112 ảnh và 6.202 hộp. Test 05 có 133 ảnh và 25.924 hộp |
| Plaza 210 ảnh và 21 clip | Ảnh có số người trong polygon. Clip có thời điểm và hướng qua vạch. Nhãn AI đang chờ kiểm tra độc lập | So sánh detector trên 95 ảnh hiệu chỉnh và 115 ảnh kiểm tra theo tick 10.000. Chỉ dùng 210 ảnh cho phép thử ở mục 4 |
| Plaza 7 camera × khoảng 35 phút | Kết quả tracking và lượt qua vạch tự động, đồng bộ ở 10 fps, gộp theo 10 giây | Chia theo cùng mốc thời gian cho mọi camera. Train 60%, validation 20%, test 20%. Chuẩn hóa bằng tập train |
| Re-ID | Ảnh cắt từng người kèm mã chung đã đối chiếu qua các camera | Tách theo danh tính. Chưa có bộ nhãn này |

MOT20 ở đây là **phép chia nội bộ** từ dữ liệu huấn luyện công khai. Không xử lý vùng bỏ qua theo giao thức benchmark. Các ảnh gần nhau trong cùng video có thể rất giống nhau. Kết quả không đại diện cho bảng xếp hạng MOT20.

Để fine-tune trực tiếp trên Plaza, hãy lấy **frame gốc sạch** ở nhiều điều kiện và gán hộp cho từng người trên toàn ảnh. Với mỗi ảnh tạo một tệp TXT cùng tên, mỗi dòng có dạng `0 x_center y_center width height` với tọa độ chuẩn hóa trong [0, 1]. Tách các đoạn quay hoặc phiên khác nhau trước khi lấy frame. Giữ bộ kiểm tra độc lập, không dùng lại để huấn luyện. Số người trong polygon không cho biết hộp của từng người. Muốn huấn luyện mô hình mật độ theo điểm đầu người, cần bổ sung nhãn điểm.

## 4. Kết quả thực nghiệm và cách đọc

### YOLO11n phát hiện người

Fine-tune 3 epoch, ảnh 512, batch 4, đóng băng 10 lớp đầu, AdamW với tốc độ học ban đầu 0,0005. Đánh giá hai detector cùng trên MOT20-05, chỉ lớp người, tối đa 500 hộp/ảnh. Bảng lấy từ `yolo_cpu/metrics.json`.

| Mô hình | Precision ↑ | Recall ↑ | AP50 ↑ | AP50–95 ↑ |
|---|---:|---:|---:|---:|
| YOLO11n gốc | 40,16% | 56,69% | 37,65% | 14,73% |
| Fine-tune MOT20 | 61,74% | 66,44% | 63,53% | 29,23% |

[Precision](https://docs.ultralytics.com/guides/yolo-performance-metrics/) đo tỷ lệ dự đoán đúng trong các hộp dự đoán. Recall đo tỷ lệ người thật được tìm thấy. AP50 tổng hợp đường precision–recall ở IoU 0,50. AP50–95 lấy trung bình qua nhiều ngưỡng IoU từ 0,50 đến 0,95. Với một lớp, mAP bằng AP của lớp đó. Precision và recall lấy từ bộ đánh giá Ultralytics, không gắn với ngưỡng triển khai 0,30.

**Khi chuyển sang Plaza**, dùng frame sạch thu về 960 × 540, `imgsz=960`, confidence 0,30, IoU NMS 0,50, không bật tracker. Đếm khi trung điểm cạnh dưới của hộp thuộc vùng. Đây là phép thử sai số đếm vùng. Không dùng các nhãn số đếm để tính AP.

| 115 ảnh kiểm tra Plaza | MAE ↓ | RMSE ↓ |
|---|---:|---:|
| YOLO11n gốc | 0,191 | 0,493 |
| Fine-tune MOT20 | 1,800 | 3,046 |

Sai số trung bình tăng ở cả 7 camera, lớn nhất sau fine-tune là CAM06 với MAE 3,813. Giữ YOLO11n gốc. Nhãn Plaza có sử dụng kết quả từ hệ thống hiện tại nên có thể thiên vị bản gốc. Cần [kiểm đếm độc lập](gan-nhan.md#blind-review) và đo lại với tracking trước khi quyết định đổi trọng số. Xem `plaza_check/photos.csv` để đối chiếu từng ảnh.

### CNN đếm người toàn khung hình

CNN nhỏ nhận ảnh RGB 224 × 144 và trả một số người. Học từ đầu 20 epoch với MSE trên số đếm đã chuẩn hóa. Chọn epoch 14 theo MAE validation. Tập test có trung bình 194,92 người/ảnh.

| Trên 133 ảnh MOT20-05 | MAE ↓ | RMSE ↓ |
|---|---:|---:|
| Luôn dùng số người trung bình của train | 77,717 | 78,547 |
| CNN | 23,978 | 29,410 |

MAE là trung bình trị tuyệt đối của sai số, ở đây tương đương lệch khoảng 24 người/ảnh. RMSE là căn của trung bình bình phương sai số, nhạy hơn với lỗi lớn. Chưa đo riêng các mức che khuất. Nếu muốn dùng CNN cho vùng Plaza, cần ảnh và nhãn cùng một phạm vi đếm. Xem `counting/test.csv` và `counting/history.csv`.

### GRU dự báo một phút tiếp theo

Mỗi camera có 209 khoảng 10 giây trọn vẹn theo timeline chung. Trong 1.463 hàng có một hàng thiếu tick 8378 của CAM07, chỉ còn 1.462 hàng sử dụng được. Bỏ các mẫu chạm khoảng thiếu và phần cuối phiên không đủ 10 giây. Giữ số 0 khi camera có dữ liệu nhưng không có người.

Mỗi bước gồm occupancy trung bình, IN, OUT của vạch đỏ, FORWARD, REVERSE của vạch vàng. GRU có 16 chiều ẩn. Dùng 6 bước quá khứ để dự báo occupancy trung bình và tổng lượt FORWARD + REVERSE trong 6 bước tiếp theo. Ví dụ, dữ liệu 10:00–11:00 dự báo 11:00–12:00 theo đồng hồ video. Không cộng hai loại vạch, cũng không cộng các camera thành số người duy nhất.

Cả phần quá khứ và tương lai phải nằm gọn trong cùng một tập. Có 786/217/217 mẫu train/validation/test. Chọn epoch 10 trong 60 epoch theo MSE validation. Các cửa sổ liền nhau chồng lấn nên 217 mẫu test không độc lập.

| Mục tiêu | Mốc so sánh | MAE ↓ | RMSE ↓ |
|---|---|---:|---:|
| Số người trung bình trong vùng | Giữ giá trị phút trước | 0,645 | 0,871 |
| Số người trung bình trong vùng | GRU | 0,651 | 0,875 |
| Lượt qua vạch vàng/phút | Giữ giá trị phút trước | 3,175 | 3,959 |
| Lượt qua vạch vàng/phút | GRU | 2,510 | 3,205 |

MAE lưu lượng giảm **20,94%**, tính bằng `(3,1751 − 2,5101) / 3,1751`. GRU cải thiện lưu lượng ở 6/7 camera, riêng CAM01 tăng từ 1,710 lên 1,898. Với occupancy, cách giữ giá trị phút trước vẫn tốt hơn trên toàn tập. Xem `series/forecasts.csv`.

### Autoencoder chọn khoảng cần rà

Mạng 5 → 8 → 2 → 8 → 5 học tái tạo 5 đặc trưng đã chuẩn hóa của từng khoảng 10 giây. Chọn epoch 58 theo MSE validation. Ngưỡng là phân vị 99 của lỗi tái tạo trên validation, bằng 1,7191. MSE trung bình trên test là 0,1352.

Có **2/294** khoảng vượt ngưỡng, cùng vào **34:10–34:20** ở CAM03 (1,924) và CAM06 (1,850). Xem `series/anomalies.csv` và mở video gốc ở mốc đó để rà. Đây chỉ là hai khoảng khác mẫu đã học. Không thể kết luận có hai sự cố. Hiện chưa có nhãn xác nhận hành vi bất thường.

Muốn đo chất lượng cảnh báo, chọn cả đoạn bị gắn cờ và đoạn bình thường, gán nhãn độc lập theo camera, thời gian bắt đầu, kết thúc và loại sự kiện. Khóa ngưỡng trên validation. Đo precision, recall, F1, số báo sai/giờ và độ trễ từ lúc sự kiện bắt đầu trên một phiên mới. Nếu chỉ kiểm tra các đoạn bị gắn cờ sẽ bỏ sót lỗi không phát hiện.

### Person Re-ID cần bổ sung nhãn

`track_id` của ByteTrack có ý nghĩa cục bộ trong từng camera. Hai người cùng số ID ở CAM01 và CAM03 có thể là hai người khác nhau. Cần đối chiếu video đồng bộ, ưu tiên vùng giao đã kiểm chứng, chọn ảnh rõ và chỉ gán cùng mã ẩn danh khi chắc chắn. Bỏ các cặp còn nghi ngờ. Không dùng tên thật.

Tạo `data/own_data/plaza_01/session_001/annotations/reid/reid.csv` từ [mẫu](../training/reid_template.csv). Mỗi dòng có một đường dẫn ảnh tương đối tính từ CSV, một `global_id`, một `camera_id`, tập và vai trò. Ví dụ minh họa định dạng dưới đây chỉ có một ID, chưa đủ để train.

```csv
image,global_id,camera_id,split,role
crops/a.jpg,P012,CAM01,val,query
crops/b.jpg,P012,CAM03,val,gallery
```

- Mỗi ID thuộc đúng một tập và có ảnh từ ít nhất hai camera. Mỗi tập cần ít nhất hai ID để script kiểm tra được cặp khác người. Nên thu nhiều ID và nhiều góc quay hơn để kết quả có ý nghĩa.
- Train dùng `role=train`. Validation và test có ảnh cần tìm `query` và tập ảnh đối chiếu `gallery`. Mỗi query cần ảnh cùng người và khác người ở camera khác. Tránh đưa ảnh trùng, gần trùng hoặc các bản cắt của cùng khung hình vào nhiều tập.
- Lệnh dưới đây huấn luyện ResNet18 từ đầu với đầu phân loại ID, lấy vector 128 chiều và xếp hạng theo cosine. Loại ảnh cùng camera khi tìm. Chọn epoch theo mAP validation.

```powershell
.\.venv\Scripts\python.exe -m training.reid --csv data/own_data/plaza_01/session_001/annotations/reid/reid.csv --epochs 30 --device cpu
```

Rank-1 và Rank-5 là tỷ lệ query tìm thấy người đúng trong 1 hoặc 5 kết quả đầu. mAP lấy trung bình AP truy hồi theo query. Rank-5 ít ý nghĩa nếu mỗi query chỉ có vài ảnh để so. **Chưa có điểm Re-ID thực tế.** Khi ghép các track thành Global ID qua thời gian, cần đo thêm IDF1 và số lần đổi nhầm ID trên quỹ đạo đã gán nhãn.

## 5. Dùng kết quả trong đồ án

1. Rà độc lập nhãn Plaza và hai khoảng Autoencoder gợi ý. Thu thêm nhiều phiên khác giờ, khác ngày để đánh giá trên video chưa từng dùng. Toàn bộ dự báo hiện học từ số liệu tracking tự động của một phiên ngắn.
2. Trong pipeline streaming, gộp theo `camera_id` và thời gian sự kiện mỗi 10 giây. Khi có đủ 6 khoảng liên tiếp, chuẩn hóa bằng `mean`, `scale` đã lưu trong `series/gru.pt`. Đảo chuẩn hóa dự báo bằng `target_mean`, `target_scale`. So sánh với số đo sau 60 giây. Giữ riêng khóa camera và zone cho đến khi xử lý chồng lấn.
3. Dùng mô hình YOLO từ dịch vụ AI cho frame và cân nhắc đặt GRU nhỏ ở bước xử lý cửa sổ. Khi kết nối luồng thật, đo thêm độ trễ p50/p95 từ đầu vào đến đầu ra, FPS, số cửa sổ/giây và tỷ lệ bỏ frame khi tăng số camera. Kết quả huấn luyện ngoại tuyến chưa chứng minh khả năng chạy đồng thời 7 camera.
