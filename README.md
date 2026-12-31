# SE363 - Multi-Camera Plaza Crowd Streaming

Nền tảng phân tích mật độ và luồng di chuyển người tại quảng trường từ video đa camera,
tổng hợp bằng Kafka + Flink và dự báo occupancy/flow.

Thiết kế đầy đủ: [PROJECT_DESIGN_AND_DATA.md](PROJECT_DESIGN_AND_DATA.md).

Xem [hướng dẫn Terraform](infra/azure/README.md) để triển khai hạ tầng demo trên Azure.

## Demo Plaza H và bàn giao Flink

- [Plaza H trên 7 camera](docs/plaza-h.md) dùng YOLO26n V7 ở 640. Dashboard phát lại phiên 35 phút của nhóm. F1 qua vạch đạt 90,51% trên 7 clip đã dùng để rà lỗi và 76,42% trên cả 21 clip. Dữ liệu phát lại và trọng số được lưu riêng.
- [Tích hợp Flink](docs/flink-handoff.md) mô tả ba topic của worker, cách tính theo thời gian sự kiện và kiểm thử không cần video. Bản demo PyFlink CAM01 và CAM03 bên dưới vẫn chạy riêng. Cần đo lại sau khi tích hợp đủ bảy camera.

## Công cụ Task 5, 33 và 34

[Chạy dự báo](docs/task5-forecast.md) · [Xem dự báo trên dashboard riêng](docs/task5-dashboard.md) · [Đếm tay, rà soát cảnh báo và chấm lại từ CSV](docs/manual-review.md)

## Trạng thái hiện tại (cập nhật 12/2026)

| Phase | Nội dung | Trạng thái |
|---|---|---|
| P1 | Environment setup | ✅ `.venv` Python 3.11 + ultralytics/opencv/lapx |
| P2 | Single-camera prototype (detect + track + motion + line + zone) | ✅ Hoàn thành |
| P3 | Đánh giá AI trên MOT20 | ✅ MOTA 39.8% / 6.8%, chi tiết ở [evaluation/RESULTS_MOT20.md](evaluation/RESULTS_MOT20.md) |
| P4 | Thu thập dữ liệu plaza (7 camera) | ✅ Video [WILDTRACK](https://www.epfl.ch/labs/cvlab/data/data-wildtrack/) đã nén ở 10 FPS |
| P4 | Annotation zone/line | 🔶 7/7 zone + line đã vẽ, line còn cần tinh chỉnh |
| P4 | Ground truth occupancy | ✅ [Đã chốt 210 ảnh, gồm 60 ảnh bất đồng](docs/gan-nhan.md#chot-anh) |
| P5 | Multi-camera aggregation | 🔶 [Đã xuất chuỗi 10 giây theo 7 vùng sau hợp nhất](docs/gd4-4.md), chưa tích hợp streaming |
| P6 | Served AI | ✅ [Đã đo tải 7 camera, đạt 70 FPS ở một số lượt](docs/trien-khai.md#gd24) · GD2.4 |
| P6 | Kafka + Flink | 🔶 Demo ghép khung hình hai camera |
| P6 | Kafka + PostgreSQL | ✅ [8 topic, 10 bảng và kiểm thử tích hợp](docs/gd3-1.md) · GD3.1 |
| P6 | Phát đồng bộ | ✅ [Đọc lại 146.881 sự kiện của 7 camera](docs/gd3-2.md) · GD3.2 |
| P6 | Kafka → FastAPI → ByteTrack | ✅ [7 camera, 48,82 ảnh/giây trên đoạn 60 giây](docs/gd3-3.md) · GD3.3 |
| P6 | Sự kiện camera, vùng và vạch | ✅ [Phát và đối chiếu 3 topic Kafka trên 7 camera](docs/gd3-4.md) · GD3.4 |
| P6 | Spark Structured Streaming | ✅ [49/49 cửa sổ khớp trên 7 camera](docs/gd3-5.md) · GD3.5 |
| P6 | PostgreSQL + Parquet | ✅ [542 sự kiện và 63 cửa sổ khớp trên 7 camera](docs/gd3-6.md) · GD3.6 |
| P7 | Forecasting | 🔶 [Thử nghiệm GRU và Autoencoder trên 7 camera](docs/huan-luyen.md), chưa tích hợp luồng |
| P8 | Dashboard | [Luồng Kafka và Spark](docs/gd6-2.md) · [Phát lại V7 trên 7 camera](docs/gd6-1.md) · Demo Flink hai camera |
| P9 | Evaluation tổng hợp | 🔶 Script đánh giá tracker đã có |

## Dữ liệu hiện có

| Dataset | Vị trí | Quy mô |
|---|---|---|
| MOT20 train (4 sequence) | `data/public/MOT20/train/` | Có ground truth tracking |
| Plaza 7 camera | `data/own_data/plaza_01/session_001/processed/` | 7 × 35 phút, 1920×1080 @ 10fps |

Video plaza đã được nén từ 60fps xuống 10fps (ffmpeg, CRF 26) để giảm dung lượng
từ 54 GB xuống 4.6 GB. AI chỉ dùng 10fps nên không mất thông tin.

### Sơ đồ bố trí 7 camera tại quảng trường

![Vị trí camera và mốc chung trên lưới WILDTRACK](docs/gd4-1.png)

[Bản đồ GD4.1](docs/gd4-1.md) dùng đơn vị mét. Trục Y hướng sang phải và trục X hướng lên.
CAM01 và CAM04 có tâm gần trùng nhau trên mặt bằng, hướng nhìn khác nhau.
Tên zone dưới đây giữ theo quy ước cũ để tương thích với Kafka và dữ liệu GD1–GD3.
Chưa xác minh phương Bắc địa lý hay tuyến di chuyển giữa các zone.

| Camera | Zone | Tên hướng cũ |
|---|---|---|
| CAM01 | `Z_E` | Đông |
| CAM02 | `Z_N` | Bắc |
| CAM03 | `Z_NE` | Bắc-Đông |
| CAM04 | `Z_S` | Nam |
| CAM05 | `Z_W` | Tây |
| CAM06 | `Z_SW` | Tây-Nam |
| CAM07 | `Z_SE` | Đông-Nam |

Chưa định nghĩa vùng trung tâm (`Z_C`). Cần đối chiếu vùng giao và quỹ đạo trước khi suy luận tuyến xuyên tâm.

## Yêu cầu hệ thống

- Windows 10/11 + PowerShell
- Python **3.11** (`py -3.11`) — ổn định nhất cho ultralytics trên Windows
- ffmpeg (để nén video; `winget install ffmpeg`)
- GPU tùy chọn: RTX 3050 (torch mặc định CPU, xem mục CUDA)
- Không cần Docker cho P2–P5

## Cài đặt

Chuẩn bị [trọng số YOLO26n V7 và kiểm tra SHA-256](docs/plaza-v7.md) trước khi chạy. Git không lưu tệp fine-tune này.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -U pip
python -m pip install -r ai_service\requirements.txt
python -m pip install motmetrics jsonschema pytest
python scripts\check_env.py
```

Nếu PowerShell chặn `Activate.ps1`:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

### Bật CUDA (tùy chọn)
# SE363 · Phân tích đám đông đa camera tại quảng trường

Hệ thống hiện phát lại 7 video Plaza theo timeline chung, phát hiện người bằng [YOLO26n V7](docs/plaza-v7.md),
theo dõi bằng ByteTrack và đo số người trong vùng cùng lưu lượng qua vạch.
CLI xử lý lần lượt từng camera. Producer Kafka đã phát đồng bộ tham chiếu frame của 7 nguồn.

**Đã chốt phần ảnh GD1 và hoàn thành GD3.6.** [Báo cáo đếm người](docs/danh-gia-plaza.md#chot-anh)
dùng 115 ảnh kiểm thử. [Hai lượt đếm 210 ảnh và 21 clip](docs/gan-nhan.md) đã được đối chiếu. [FastAPI](docs/chay-du-an.md#ai-server)
đã nhận ảnh qua HTTP. [Đo riêng API](docs/trien-khai.md#gd24) đạt 70 FPS ở 2 trong 4 lượt dùng batch.
[Worker trên 7 camera](docs/gd3-3.md) đạt 48,82 ảnh/giây khi tính cả đọc video và tracking.
[GD3.4](docs/gd3-4.md) đã phát thống kê camera, trạng thái vùng và lượt qua vạch lên Kafka.
[GD3.5](docs/gd3-5.md) đã tổng hợp 440 sự kiện từ 4 phiên bằng Spark. Khi chạy đồng thời
trên một đoạn 24 giây, worker đạt 27,11 ảnh/giây. [GD3.6](docs/gd3-6.md) đã ghi và đối chiếu
PostgreSQL, Parquet và Kafka. Chạy lại cùng đoạn với lưu trữ đạt 36,96 ảnh/giây ở worker.
[Benchmark V7 trên cùng đoạn 24 giây](docs/plaza-v7.md) đã nhận đủ 5.280 ảnh qua 6 lượt.
Worker theo kịp 1 camera, đạt 27,69–29,27/30 ảnh mỗi giây với 3 camera và 26,25–28,84/70 với 7 camera.
[Kết quả GD3 cũ](docs/benchmark-gd3.md) dùng YOLO11n. [Rà lại 11 lượt](docs/plaza-review11.md) giữ nguyên 621 nhãn, bản đề xuất 628 chờ nhóm kiểm chứng.
[GD4.1](docs/gd4-1.md) đã tính 7 homography và đối chiếu 25 mốc chung. [GD4.2](docs/gd4-2.md) đã kiểm tra 22 mốc mới và vùng giao. Trong 284 lượt người theo thời điểm ở vùng giao CAM02–06, số lượt chưa khớp giảm từ 192 khi [phân công theo ô](docs/gd4-3.md) xuống 136 khi [bù điểm](docs/gd4-3-recovery.md) và 102 sau [hiệu chỉnh vị trí](docs/gd4-3-residual.md).

## Bắt đầu

| Nhu cầu | Tài liệu |
|---|---|
| Cài môi trường, chạy thử, xem CSV và đánh giá MOT20 | [Chạy dự án trên Windows](docs/chay-du-an.md) |
| Huấn luyện mô hình, chuẩn bị dữ liệu và đọc các chỉ số | [Hướng dẫn và kết quả](docs/huan-luyen.md) · [Notebook Kaggle](notebooks/SE363_train.ipynb) |
| Đếm người trên ảnh, ghi lượt qua vạch đỏ và vàng | [Gán nhãn bằng Streamlit](docs/gan-nhan.md) |
| Tra sơ đồ 7 camera, timeline và cách vẽ zone/line | [Camera và vùng đếm](docs/camera.md) |
| Xem kiến trúc, đầu ra và cách kiểm tra từng giai đoạn | [Triển khai và nghiệm thu](docs/trien-khai.md) |
| Tra phạm vi MVP, dữ liệu và yêu cầu SE363 | [Thiết kế tổng thể](PROJECT_DESIGN_AND_DATA.md) |

Khi đã có `.venv`, các thư viện và bộ mẫu `gt_v1`, chạy từ thư mục gốc rồi mở
[ứng dụng gán nhãn](http://127.0.0.1:8501).

```powershell
.\.venv\Scripts\python.exe -m streamlit run annotation/app.py --server.address 127.0.0.1 --server.port 8501
```

<a id="roadmap"></a>

## Checklist triển khai

[GD1](#gd1) · [GD2](#gd2) · [GD3](#gd3) · [GD4](#gd4) · [GD5](#gd5) · [GD6](#gd6)

Đánh dấu `[x]` khi đã kiểm tra xong. Gắn kết quả hoặc báo cáo bên cạnh công việc tương ứng.
GD1–GD6 là thứ tự triển khai của nhóm. Mã P1–P9 dùng để tra cứu trong [bảng đối chiếu](docs/trien-khai.md).

<a id="gd1"></a>

### GD1 · Chuẩn bị dữ liệu và đánh giá thị giác máy tính

- [x] **GD1.1** Chuẩn bị môi trường Python và 7 video Plaza khoảng 35 phút ở 10 FPS.
- [x] **GD1.2** Đồng bộ phát lại, xử lý đoạn lỗi CAM07 và đối chiếu CAM06 tại bốn mốc. [Giới hạn phép đo](docs/camera.md).
- [x] **GD1.3** Chạy YOLO11n, ByteTrack và trích xuất hướng, tốc độ, quỹ đạo từng camera.
- [x] **GD1.4** Cấu hình 7 zone, 7 boundary line và 7 flow line. Kiểm thử mất dấu và đếm lặp trên cả phiên.
- [x] **GD1.5** Đánh giá tracking trên [MOT20-02 và MOT20-05](evaluation/RESULTS_MOT20.md).
- [x] **GD1.6** Trích 210 ảnh, 21 clip và xây [công cụ gán nhãn](annotation/app.py).
- [x] **GD1.7** Đối chiếu hướng IN/OUT của cả 7 camera với polygon và video. [Kết quả và frame mẫu](docs/camera.md#gd17).
- [x] **GD1.8** Đã chốt số người trong vùng cho 210/210 ảnh. [Bảng đối chiếu và cách tra nhãn](docs/gan-nhan.md#chot-anh).
- [x] Rà lại 23 ảnh khó bằng video gốc, sửa 4 số đếm.
- [x] **GD1.9** Gán nhãn sơ bộ 3 clip mỗi camera. [621 lượt qua vạch sau khi rà CAM03](docs/gan-nhan.md#gd19).
- [x] **GD1.10** Tách mẫu theo thời gian và chạy [công cụ đánh giá sơ bộ](docs/danh-gia-plaza.md) trên 210 ảnh và 21 clip.
- [x] [So sánh YOLO11n, YOLO11s và YOLO26n trên 7 camera](docs/benchmark-yolo.md). Giữ YOLO11n làm mốc đối chiếu cho pipeline GD3.
- [x] [Thử 10 cấu hình YOLO26n và ByteTrack](docs/yolo26-tuning.md). Đếm cảnh đông tốt hơn trên tập hiệu chỉnh, sai số tăng trên tập kiểm thử. Giữ nguyên cấu hình chạy chính.
- [x] [Trích 280 ảnh Plaza để gán nhãn YOLO26n](docs/plaza-yolo26n-data.md) từ 7 camera, chia theo thời gian chung.
- [x] [Rà tự động 9.882 hộp trên 280 ảnh V7](docs/duyet-bbox.md) cho thí nghiệm.
- [x] [Fine-tune YOLO26n và so sánh với pretrained trên cùng 42 ảnh test](docs/plaza-yolo26n-finetune.md). mAP50–95 tăng từ 50,72% lên 60,50%. Precision giảm ở ngưỡng 0,30.
- [x] [Đối chiếu YOLO11n, YOLO26n gốc và V7 trên 210 ảnh và 21 clip GD1](docs/benchmark-gd1-v7.md). V7 giảm MAE trong vùng 20% trên tập kiểm thử. YOLO26n gốc đạt F1 qua vạch cao nhất trên 7 clip kiểm thử.
- [ ] Kiểm chứng nhãn V7 độc lập bởi người trước khi công bố kết quả chính thức.
- [x] Rà 12 lượt chưa khớp ban đầu, thử xử lý mất dấu và [so sánh bộ đếm trên cả phiên 7 camera](docs/danh-gia-plaza.md#gd110-review).
- [x] [Đối chiếu tự động bằng YOLO26n và BoT-SORT](docs/danh-gia-plaza.md#blind-model) trên video gốc, không đọc đáp án khi dự đoán.
- [x] **GD1.10 · Ảnh đã chốt**. Đối chiếu 210 ảnh với lượt đếm độc lập, phân xử 60 bất đồng và [chạy lại MAE/RMSE](docs/danh-gia-plaza.md#chot-anh).
- [x] **Task 1 · Nhãn người**. [Đối chiếu 210 ảnh và 21 clip](docs/gan-nhan.md) trước phân xử. Dùng 708 lượt của Nguyên làm tham chiếu cho đánh giá qua vạch.
- [ ] Nếu cần xác minh từng bất đồng trên video, rà riêng 216 lượt chưa ghép. Cách chốt hiện tại là quy ước chọn một bộ lượt.

<a id="gd2"></a>

### GD2 · Triển khai Served AI bằng FastAPI

- [x] **GD2.1** Tách [detector](ai_service/detector.py) khỏi CLI. [Đối chiếu trên 7 camera và ảnh trống](docs/trien-khai.md#gd21) với cả hai chế độ tracking.
- [x] **GD2.2** Nạp YOLO một lần khi khởi động FastAPI. [Đã kiểm tra CPU, GPU và `/health`](docs/trien-khai.md#gd22).
- [x] **GD2.3** Xây `/detect` và `/detect/batch`. [Kiểm tra ảnh trống, ảnh lỗi và batch từ 7 camera](docs/trien-khai.md#gd23).
- [x] **GD2.4** Xuất `/metrics`, [đối chiếu với detector CLI và đo tải](docs/trien-khai.md#gd24). [Hướng dẫn chạy lại](docs/chay-du-an.md#benchmark). Chưa duy trì 70 FPS ở mọi lượt.

<a id="gd3"></a>

### GD3 · Kafka, Spark Structured Streaming và lưu trữ

[Khởi động và kiểm tra GD3.1](docs/gd3-1.md) · [Schema và khóa Kafka](streaming/contracts.py) · [PostgreSQL](storage/schema.sql)

#### Demo video hai camera với Kafka, Flink và Streamlit

Đặt [trọng số V7](docs/plaza-v7.md) tại `artifacts/models/plaza-yolo26n-v7.pt` rồi chạy Docker Compose từ thư mục gốc.

```bash
docker compose --profile demo up -d --wait
```

Mở [Streamlit](http://127.0.0.1:8501) để xem `CAM01` và `CAM03` cạnh nhau. Producer đọc `data/raw/cam01.mp4` và `data/raw/cam03.mp4`, chạy YOLO trên CPU để mô phỏng thiết bị biên, rồi gửi ảnh JPEG đã vẽ bounding box cùng tọa độ và độ tin cậy của từng detection vào Kafka. Nếu cả hai video đều vắng mặt, producer dùng hai cảnh tổng hợp làm đầu vào YOLO.

Job **PyFlink camera pairing and ground fusion** đọc Kafka, ghép khung hình theo event time trong cửa sổ 100 ms, hợp nhất detection và gán Map ID. Streamlit đọc kết quả từ Kafka để hiển thị. Mở [Flink](http://127.0.0.1:8081) để xem job và operator **Pair 100 ms frames and fuse ground tracks**.

Với hai video WILDTRACK mặc định, đường viền vàng đánh dấu cùng một vùng mặt đất được định nghĩa trong `configs/wildtrack_ground.json`. Producer cắt khung hình tới vùng quan sát, che phần ngoài vùng đưa vào YOLO và chừa phần ảnh phía trên mặt đất để thấy cả người gần ranh giới. Producer chỉ giữ detection có điểm giữa cạnh dưới của bounding box chiếu vào trong vùng.

**Đồng bộ không gian.** Producer hiệu chỉnh méo ống kính và dùng homography riêng của mỗi camera để chiếu vị trí chân về cùng hệ tọa độ (mét). Biểu đồ **Unified ground plane** hiển thị vị trí từ cả hai camera trên cùng mặt phẳng. [Calibration WILDTRACK của EPFL](https://www.epfl.ch/labs/cvlab/data/data-wildtrack/)

**Đồng bộ thời gian.** Producer cộng offset của từng camera vào timestamp video trên cùng mốc phát. Flink ghép khung hình trong cùng cửa sổ 100 ms. Dashboard hiển thị **Capture skew**, độ chênh giữa hai timestamp sau khi áp dụng offset.

**Ghép detection giữa camera.** Với độ lệch tối đa 50 ms, PyFlink ghép hai vị trí nếu chúng là ứng viên gần nhau nhất ở cả hai phía, cách nhau tối đa 0,75 m và đủ tách biệt với ứng viên kế tiếp. Cặp ghép hiện thành một điểm tại trung điểm, có nguồn **Both cameras**. Các điểm còn lại giữ nguồn camera. **Map ID** là mã theo dõi ngắn hạn của phiên replay. Khi vị trí chiếu gần nhau hoặc bị che khuất, số người trên bản đồ là ước lượng.

Có thể ghi đè đường dẫn video, offset và cấu hình YOLO trong `.env`.

```dotenv
CAM01_VIDEO=data/raw/cam01.mp4
CAM03_VIDEO=data/raw/cam03.mp4
CAM01_OFFSET_MS=0
CAM03_OFFSET_MS=0
EDGE_MODEL_PATH=artifacts/models/yolo11n.pt
EDGE_GROUND_PLANE=auto
EDGE_MODEL_PATH=artifacts/models/plaza-yolo26n-v7.pt
EDGE_IMGSZ=512
```

Đặt offset theo mốc chung đo được trong hai video. Offset dương nghĩa là video bắt đầu muộn hơn. Chạy lại lệnh Compose để áp dụng cấu hình.

`EDGE_GROUND_PLANE=auto` bật homography cho hai đường dẫn mặc định. Dùng `wildtrack` nếu trỏ đến bản sao của đúng hai góc quay này, hoặc `off` để tắt.

### Chạy YOLO trên GPU Apple Silicon

Chạy producer trực tiếp trên macOS bằng PyTorch MPS. Kafka, Flink và Streamlit tiếp tục chạy trong Docker. Từ thư mục gốc, dùng `uv` để chạy producer với Python arm64.

```bash
docker compose --profile demo stop demo-producer
docker compose --profile demo up -d --wait demo-flink streamlit
uv run --python 3.13 --with-requirements producer/requirements.txt \
  --with 'torch==2.11.0' --with 'torchvision==0.26.0' \
  python -u -m producer.camera_producer --device mps
```

Producer kết nối đến Kafka qua `127.0.0.1:9092`. Nếu dùng cổng khác, đặt `KAFKA_BOOTSTRAP_SERVERS` cho lệnh chạy producer. Streamlit vẫn mở ở cổng 8501.

### FastAPI và dashboard React

FastAPI giữ model YOLO trong bộ nhớ và nhận một hoặc hai ảnh ở `POST /api/infer`. Producer vẫn thực hiện homography và gửi kết quả vào Kafka. PyFlink ghép hai góc nhìn và phát track đã hợp nhất. FastAPI chuyển các cặp JPEG cùng tọa độ sang React qua `/ws/live` trên cùng cổng.

Chạy từ thư mục gốc. Trên Apple Silicon, đặt `EDGE_DEVICE=mps` cho FastAPI. Dùng `EDGE_DEVICE=cpu` cho môi trường CPU.

```bash
docker compose --profile demo stop demo-producer
docker compose --profile demo up -d --wait demo-flink
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python -r server/requirements.txt 'torch==2.11.0' 'torchvision==0.26.0'
npm ci --prefix web
npm run build --prefix web
EDGE_DEVICE=mps .venv/bin/python -m uvicorn server.app:app --host 127.0.0.1 --port 8000 --no-access-log
```

Trong terminal thứ hai, chạy producer qua API.

```bash
.venv/bin/python -u -m producer.camera_producer --inference-url http://127.0.0.1:8000
```

Mở [Plaza monitor](http://127.0.0.1:8000). **Freeze view** giữ hình và map tại cặp frame đang xem trong trình duyệt. **Resume view** trở về cặp mới nhất. Khi chỉnh React, `npm run dev --prefix web` mở Vite với proxy API và WebSocket về FastAPI.

### Xử lý và lưu trạng thái trong PyFlink

Luồng chính nằm trong `streaming/camera_demo.py`. Kafka cung cấp event time từ timestamp producer gắn vào mỗi record. PyFlink phân vùng theo `(site_id, session_id)`, chờ watermark với độ trễ 200 ms, rồi xuất một record cho mỗi cửa sổ có frame. Logic tạo record nằm trong `streaming/camera_pairing.py` và logic ghép người trong `streaming/fusion.py`. Có thể thêm phép biến đổi DataStream trên các dict đã hợp nhất trước bước mã hóa JSON cho Kafka.

Embedded RocksDB lưu frame đang chờ ghép và các track đang hoạt động trong `MapState`. `ValueState` lưu ID kế tiếp. Timer theo event time xóa track vắng mặt quá 800 ms. Flink tạo checkpoint tăng dần mỗi 5 giây trong volume `flink-checkpoints`, lưu cả trạng thái và offset Kafka. Tab **Checkpoints** trong Flink UI hiển thị các lần checkpoint hoàn tất. [Flink state backends](https://nightlies.apache.org/flink/flink-docs-release-2.2/docs/ops/state/state_backends/) · [Flink checkpointing](https://nightlies.apache.org/flink/flink-docs-release-2.2/docs/dev/datastream/fault-tolerance/checkpointing/)

Khi chủ động gửi lại job từ checkpoint, truyền đường dẫn **External Path** của checkpoint vào `FLINK_RESTORE_PATH` lúc khởi chạy service `demo-flink`. Kafka sink dùng at-least-once. Dashboard bỏ qua cửa sổ đã hiển thị khi nhận lại cùng timestamp.

## Cấu trúc repo

```
ai_service/
├── preprocessing.py    đọc video file / RTSP / thư mục ảnh MOT
├── config.py           đọc cấu hình chung của CLI và FastAPI
├── server.py           FastAPI, nạp model và trả trạng thái qua GET /health
├── metrics.py          thống kê GET /metrics và thời gian từng bước
├── detection_api.py    nhận JPEG/PNG và trả hộp người cho từng frame
├── detector.py         phát hiện người bằng YOLO và theo dõi riêng từng camera
├── app.py              CLI đọc frame, gắn metadata và xuất kết quả
├── motion_features.py  F03: hướng, tốc độ, quỹ đạo
├── virtual_line.py     F04/F05: line crossing + zone occupancy
└── crowd_counter.py    (chưa làm — counting model riêng P3 mở rộng)

producer/
├── video_sources.yaml  7 camera + topology edge_map
├── plaza_replay.py     phát 7 tham chiếu frame mỗi tick lên camera-frames
└── camera_producer.py  phát lại hai camera vào Kafka

workers/
├── frame_stream.py      ghép các camera cùng tick từ Kafka
├── inference_worker.py  gọi FastAPI và chạy ByteTrack riêng từng camera
└── camera_events.py     phát camera-metrics, zone-state và zone-crossings

streaming/
├── camera_demo.py      job PyFlink ghép frame và theo dõi trên mặt phẳng
├── camera_pairing.py   quy tắc cửa sổ và record đã ghép
├── fusion.py           ghép detection và gán Map ID
├── crowd_stream_job.py (chưa làm — tổng hợp chỉ số)
├── camera_demo.sql     ghép khung hình theo thời điểm ghi hình trong Flink
├── crowd_stream_job.py tổng hợp sự kiện Kafka theo phút bằng Spark
└── rules.py            (chưa làm — quy tắc cảnh báo)

evaluation/
├── evaluate_tracking.py  MOTA/IDF1/IDP/IDR + MAE/RMSE
├── RESULTS_MOT20.md      kết quả đánh giá AI
└── README.md             hướng dẫn đánh giá

scripts/
├── check_env.py         kiểm tra môi trường
├── extract_frames.py    trích frame + lưới toạ độ
├── draw_geometry.py     vẽ zone/line bằng chuột
├── auto_geometry.py     tự đề xuất line từ tracking
└── make_synthetic_video.py  video test synthetic

configs/
├── app.yaml        cấu hình pipeline (fps, model, threshold)
└── geometry.yaml   zone + line cho 7 camera

schemas/            JSON Schema cho frame, detection, sự kiện, chỉ số, dự báo và cảnh báo
storage/            schema.sql, windows.sql, bootstrap.py và repository.py cho PostgreSQL và Parquet
dashboard/          plaza.py (phiên V7, 7 camera), app.py (demo Flink hai camera)
alerts/             notifier.py (chưa làm — P8)
tests/              kiểm thử detector, timeline, đếm người, qua vạch và luồng dữ liệu
```
- [x] **GD3.1** Dựng Kafka và PostgreSQL bằng Docker Compose. [Schema, khóa phân vùng và kiểm thử 7 camera](docs/gd3-1.md#check).
- [x] **GD3.2** Phát 7 luồng theo timeline chung. [Đối chiếu toàn phiên, kiểm tra mốc thiếu hình và 0 phát hiện](docs/gd3-2.md).
- [x] **GD3.3** [Worker gọi API theo tick và giữ ByteTrack riêng cho từng camera](docs/gd3-3.md).
- [x] **GD3.4** [Phát sự kiện camera, zone và hai loại line](docs/gd3-4.md). Giữ tọa độ chân cho GD4.
- [x] **GD3.5** [Tổng hợp theo event time, cửa sổ, watermark và checkpoint Spark](docs/gd3-5.md).
- [x] **GD3.6** [Ghi PostgreSQL và Parquet, kiểm tra gửi trùng, gửi muộn và khôi phục](docs/gd3-6.md).
- [x] **Benchmark GD3** [Chạy hai vòng với 1, 3, 7 camera và đối chứng khi tắt Spark hoặc lưu trữ](docs/benchmark-gd3.md).

<a id="gd4"></a>

### GD4 · Hiệu chỉnh camera và hợp nhất không gian

- [x] **GD4.1** [Lập bản đồ chung, tính Homography 7 camera và đối chiếu 25 mốc mặt sân](docs/gd4-1.md).
- [x] **GD4.2** [Chiếu điểm chân lên bản đồ, kiểm tra 22 mốc riêng và xác định vùng giao](docs/gd4-2.md).
- [x] **GD4.3** [Phân công camera và đánh giá ngoại tuyến trên nhãn vị trí WILDTRACK](docs/gd4-3.md).
- [x] [Bù quan sát bị mất ở vùng CAM02–06 và đánh giá lại cả 7 camera](docs/gd4-3-recovery.md).
- [x] [Phân tích 136 lượt thiếu, ghép điểm CAM02 với CAM01 và CAM06 rồi chấm lại 7 camera](docs/gd4-3-residual.md).
- [x] [Rà 40 lượt của ID 86 và 1108, chốt GD4.3 ngoại tuyến](docs/gd4-3-review40.md).
- [ ] Nhóm rà độc lập các điểm giáp ranh CAM02–06, nhất là người đi sát nhau và các đoạn ngoài 200 giây đầu.
- [x] **GD4.4** [Xuất và đối chiếu chuỗi ngoại tuyến theo vùng, vạch và tuyến đã xác minh](docs/gd4-4.md). Có 208/210 cửa sổ đủ 10 giây trên 7 vùng. Bảng tuyến hiện trống.
- [x] [Chạy YOLO26n V7 toàn phiên trên 7 camera và so với YOLO11n](docs/gd4-4-v7.md). MAE toàn sân giảm từ 3,07 xuống 1,86 người trên 200 mốc có nhãn.
- [x] [Rà 20 lượt CAM07 và kiểm tra lại 7 camera](docs/cam07-review.md). F1 CAM07 tăng từ 70,97% lên 74,38%. Dùng chuỗi vùng V7 cho GD5.1.
- [ ] Nhóm rà độc lập 16 lượt CAM07 còn chưa khớp và các lượt thay đổi ngoài clip.
- [ ] Xác minh tuyến giữa các vùng, ghi bằng chứng và chọn một nguồn đếm cho từng chiều trong [cấu hình tuyến](configs/verified_routes.yaml).

<a id="gd5"></a>

### GD5 · Dự báo và phát hiện bất thường

[Thử nghiệm ngoại tuyến](docs/huan-luyen.md) dùng dữ liệu tracking của một phiên 35 phút.
GRU giảm 20,94% MAE dự báo lượt qua vạch vàng so với việc giữ giá trị phút trước.
Kết quả GRU này thuộc thử nghiệm trước GD5.1. Cần đo lại trên chuỗi V7, trên phiên mới và khi chạy streaming.

- [x] **GD5.1** [Tạo đặc trưng và chia tập theo thời gian trên 7 camera](docs/gd5-1.md). Có 208/210 cửa sổ đủ dữ liệu. Với 1 phút lịch sử, tập kiểm thử có 30 mốc dự báo 1 phút và 6 mốc dự báo 5 phút.
- [x] **GD5.2** [So sánh 3 phương pháp dự báo trên 7 camera](docs/gd5-2.md). Trung bình trượt 60 giây đạt MAE 0,304 người/vùng và 3,457 lượt/vạch khi dự báo 1 phút trên tập kiểm thử V7.
- [x] **GD5.3** [Chạy 3 luật trên toàn phiên V7 của 7 camera](docs/gd5-3.md). Ghi nhận 56 cảnh báo cần xác minh và tạo 490 đoạn rà soát độc lập.
  - [x] [Sửa 4 vấn đề sau khi rà video](docs/gd5-3-fixed.md). Bản mới ghi 62 cảnh báo, gồm cả 8 mốc ưu tiên. Đã loại báo lại lúc 14:20 ở CAM07.
  - [x] [Rà 32 mốc và hai cụm CAM07 lúc 03:20](docs/gd5-3-final.md). Chốt bộ luật V7 với 62 cảnh báo để so sánh ở GD5.4.
  - [x] [Thử cảnh báo nghi đếm thiếu trên 7 camera](docs/count-uncertain.md). Ghi riêng 2 mốc cần xem lại ở CAM06 và CAM01, giữ nguyên 62 cảnh báo GD5.3.
  - [ ] Rà độc lập tình trạng che khuất và đếm thiếu trên 490 đoạn trước khi đánh giá độ chính xác của cảnh báo mới.
  - [ ] Gán nhãn sự kiện độc lập và phân xử bất đồng trước khi báo precision/recall cho GD5.4.
- [ ] **GD5.4** [Isolation Forest trong Spark và so sánh với luật](docs/gd5-4.md).
  - [x] Chạy toàn phiên V7 trên 7 camera. Đối chiếu 1.421 điểm số, 68 đợt AI và 62 cảnh báo theo luật. Đo thời gian chấm điểm và xử lý lô.
  - [x] [Rà tự động sơ bộ trên 243/245 cửa sổ](docs/gd5-test-audit.md). Đây là kết quả lịch sử trước Task 34.
  - [x] [Chấm Task 34 trên 245 đoạn](docs/manual-review.md). F1 kết hợp là 25,23% theo nhãn đã ghi và 70,27% theo tham chiếu chuẩn hóa dùng cho đối chiếu nội bộ.
  - [x] [Đối chiếu cảnh báo và kiểm tra bộ nộp, Task 39, 40, 42](docs/manual-review.md#kiem-tra-bo-nop). Sau rà video có hỗ trợ, F1 kết hợp là 76,47% theo đoạn và 80,00% theo đợt trên cùng dữ liệu. Mức tăng từ 70,27% lên 76,47% do thay đổi nhãn tham chiếu, dự đoán giữ nguyên. Chưa có người thứ hai xác minh độc lập 5 đoạn đã rà.
  - [ ] Chấm precision, recall và F1 trên nhãn sự kiện đã phân xử. Giữ luật làm nguồn cảnh báo trong lúc chờ.
- [ ] **GD5.5 · Ngoài MVP** Thử Person Re-ID và Global ID khi có nhãn liên kết xuyên camera.

<a id="gd6"></a>

### GD6 · Dashboard, benchmark và báo cáo SE363

- [x] **GD6.1 · Phát lại** [Mở dashboard Streamlit cho 7 camera](docs/gd6-1.md). Xem tình trạng nguồn, bản đồ mật độ, lưu lượng, dự báo, lịch sử và cảnh báo trên 210 mốc của phiên V7. Chọn một cảnh báo để xem ảnh đồng bộ và hướng qua vạch.
- [x] **GD6.1 · Dữ liệu trực tiếp** [Theo dõi phiên Kafka và Spark](docs/gd6-2.md). Hiển thị dữ liệu từ worker GD4–GD5 sau khi đối chiếu với PostgreSQL và ghi nhận mốc trình duyệt cập nhật.
- [x] **GD6.2** [Benchmark từ Kafka đến trình duyệt với 1, 3 và 7 camera](docs/gd6-2.md). Trên cùng 82 giây, worker đạt 10,01 / 24,25 / 28,10 ảnh/s. Độ trễ hiển thị p95 lần lượt 8,21 / 26,83 / 120,04 giây. Đã đo hàng đợi, Spark và CPU/GPU. Chọn 1 camera cho demo trực tiếp ở 10 FPS.
- [x] **GD6.3** [Thử mất nguồn CAM07 và khôi phục Spark](docs/gd6-3.md). Đối chiếu 120 sự kiện trên 7 camera, không thiếu hoặc trùng sau khi chạy lại lô.
- [ ] **GD6.4** Phân tích điểm nghẽn và đề xuất mở rộng đến 100–1.000 camera. Tách số đo thực khỏi dự tính.
- [ ] **GD6.5** Tổng hợp kết quả AI và hệ thống, hoàn thiện báo cáo và chạy lại demo từ tài liệu cài đặt.
