# SE363 · Bàn giao đồ án phân tích đám đông đa camera

Cập nhật ngày 16/12/2026 · Nhánh `gd5-4/embedded-anomaly` từ `866ccc8` trên `gd5-3/crowd-alerts`.

**[GD5.4 · Isolation Forest trên Spark](docs/gd5-4.md)** đã chấm 1.421 cửa sổ của 7 camera trên dữ liệu V7 có sẵn, khớp Python toàn bộ. Mô hình đánh dấu 193 cửa sổ, gộp thành 68 đợt. Chỉ 6/27 lần luật báo đổi hướng được AI đánh dấu cùng cửa sổ. Giữ luật, dùng AI để ưu tiên rà video. Dữ liệu cục bộ nằm trong `artifacts/runs/gd54`. Chờ nhãn độc lập cho 490 đoạn để chấm chất lượng. Chưa chạy liền mạch từ video qua Kafka tới AI trong Spark.

**[Chốt kỹ thuật GD5.3](docs/gd5-3-final.md)** tại `599b98a`. Rà đủ 32 mốc, đề xuất gộp ba trường hợp, còn 29 trường hợp cần đối chiếu độc lập. CAM07 lúc 03:20 có hai cụm theo bán kính 1,5 m và chỉ phát một cảnh báo mới. Giữ 62 cảnh báo. Xem `artifacts/runs/gd53_final/index.html` trên máy có video. Có thể chuẩn bị GD5.4 trên Spark, chờ nhãn độc lập để chấm chất lượng.

**[GD5.3 sau sửa](docs/gd5-3-fixed.md)** đã chạy lại toàn phiên 7 camera. Có 62 cảnh báo gồm 31 tăng mật độ, 4 nghi tụ tập và 27 đổi hướng. Đã loại báo lại CAM07 lúc 14:20 và ghi nhận cả 8 mốc ưu tiên, chờ rà độc lập. Dùng `artifacts/runs/gd53_fixed` cho kết quả hiện tại. Giữ `artifacts/runs/gd53` làm mốc so sánh.

**[Rà video GD5.3](docs/gd5-3-review.md)** đã kiểm tra 56 cảnh báo trên 7 camera bằng ảnh mẫu và dữ liệu từng tick. Ưu tiên đối chiếu 8 mốc X07, X08, X24, X28 và G2–G5. CAM07 có khả năng báo lại cùng đợt sau mất hình và gộp nhóm thứ hai vào cảnh báo đang hoạt động. Bảng ảnh cục bộ ở `artifacts/runs/gd53_review/review.html`. Không dùng bản rà này làm nhãn độc lập.

**[GD5.3 trên toàn phiên V7](docs/gd5-3.md)** đã phát lại 7 camera, 208/210 cửa sổ đủ dữ liệu. Có 29 cảnh báo tăng mật độ, 3 cảnh báo nghi tụ tập và 24 cảnh báo đổi hướng so với luồng trước đó. Đã chuẩn bị 490 đoạn để rà độc lập, chưa có nhãn sự kiện được chốt. Chưa đo precision/recall hay độ trễ khi chạy Spark.

**[GD5.2 trên 7 camera](docs/gd5-2.md)** đã so sánh giá trị 10 giây cuối, trung bình 60 giây và EWMA ở khoảng dự báo 1, 3, 5 phút. Tập xác thực chọn trung bình 60 giây cho cả số người theo vùng và tổng lượt qua vạch vàng. Với 1 phút, MAE kiểm thử lần lượt là 0,304 người và 3,457 lượt. Các giá trị đích do V7 tạo ra. Xem từng dự báo trong `artifacts/runs/gd52/forecasts.csv`. Bước tiếp theo là GD5.3.

**[GD5.1 trên 7 camera](docs/gd5-1.md)** đã đối chiếu 4.866 mẫu với chuỗi V7 và từng lượt qua vạch. Dùng `artifacts/runs/gd51` cho GD5.2. Bắt đầu với 1 phút lịch sử và dự báo 1 phút. Tập kiểm thử có 30 mốc chung cho 7 camera. Mốc 5 phút chỉ có 6 thời điểm kiểm thử. Các mục GD4 bên dưới ghi lại kết quả từng phiên bản.

**[Rà lại CAM07](docs/cam07-review.md)** đã giảm số báo thừa từ 20 xuống 16 và số bỏ sót từ 16 xuống 15 trên 3 clip. Dùng `artifacts/runs/cam07_review/v7/series` cho GD5.1. Giữ nguyên số người theo vùng, dùng bảng vạch đã cập nhật riêng. Không tự bổ sung nhãn còn tranh luận.

**[V7 toàn phiên](docs/gd4-4-v7.md)** đã xử lý 146.973 khung hình từ 7 camera. Dùng `artifacts/runs/gd44_v7/series/zones_10s.csv` cho GD5.1, giữ đúng 210 cửa sổ và loại mẫu bắc qua 2 cửa sổ thiếu. MAE đếm toàn sân 1,86 trên 200 mốc WILDTRACK. Trên 21 clip GD1, V7 có 72 lượt báo thừa so với 24 của YOLO11n. Đây là mốc trước khi sửa CAM07, giữ nguyên 621 nhãn gốc. [Biểu đồ](docs/gd4-4-v7.png).

**[GD4.4 ngoại tuyến](docs/gd4-4.md)** đã xuất 208 cửa sổ đủ 10 giây trên cả 7 vùng từ tracking YOLO11n. Hai lần chạy V7 cùng đoạn 24 giây cho kết quả giống nhau. Giữ riêng 3.016 lượt qua vạch của phiên dài. Chưa có tuyến đã xác minh. Bước tiếp theo là GD5.1 với chuỗi vùng, giữ khoảng trống khi chia theo thời gian. Cần thêm phiên độc lập để đánh giá dự báo.

**[Chốt GD4.3 ngoại tuyến](docs/gd4-3-review40.md)** sau khi rà 40 lượt của ID 86 và 1108 tại 33 mốc. Giữ nguyên cấu hình. 84/3.444 điểm có camera nguồn khác camera phụ trách ô. Nhóm vẫn cần rà độc lập ngoài 200 giây đầu.

**[Hiệu chỉnh vùng giao CAM02–CAM06](docs/gd4-3-residual.md)** đã thử ngoại tuyến với V7 trên 2.800 ảnh. Đã phân tích 136 lượt chưa khớp của [bản bù trước](docs/gd4-3-recovery.md). Bản mới tìm lại 35 lượt và mất 1 lượt, còn 102/284 lượt chưa khớp ở 0,5 m. MAE toàn sân giảm từ 1,730 còn 1,680. Chưa tích hợp Spark. Đã đối chiếu hai đầu ra worker và tracking GD4.2 gần 35 phút. Ưu tiên kiểm chứng độc lập nhóm đứng sát ranh CAM01.

**Bản demo hiện dùng [YOLO26n V7](docs/plaza-v7.md).** Tải trọng số riêng. Đã kiểm tra CUDA và đo đầy đủ GD3 hai lần với 1, 3, 7 camera. Với 7 camera, 24 giây video mất 64,6–70,4 giây đến khi lưu xong. Giữ [621 nhãn gốc và 628 đề xuất](docs/plaza-review11.md) tách riêng đến khi nhóm kiểm tra độc lập đủ 21 clip. [GD4.3](docs/gd4-3.md) đã kiểm tra ngoại tuyến. Tiếp tục rà độc lập vùng giáp ranh và các ca bỏ sót khi camera phụ trách bị che.

## Mốc trước khi chọn V7 ngày 14/12/2026

**GD1 đã chốt phần ảnh. GD3.6 đã hoàn thành.** Đã phân xử 60 bất đồng trên 210 ảnh, điều chỉnh 17 nhãn so với lượt AI đầu và chấm lại trên 7 camera. [MAE 0,217 và RMSE 0,519 người trên 115 ảnh kiểm thử](docs/danh-gia-plaza.md#chot-anh). Còn 21 clip cần kiểm chứng độc lập. Đã tính Homography cho 7 camera. Đã chiếu điểm chân và đo vùng giao. Kết quả mới hơn ở đầu trang.

## Thử nghiệm huấn luyện ngày 13/12/2026

Đã chạy riêng YOLO11n fine-tune, CNN đếm người, GRU và Autoencoder bằng CPU.
Xem [dữ liệu, lệnh chạy và chỉ số](docs/huan-luyen.md) cùng [notebook Kaggle](notebooks/SE363_train.ipynb).
Trọng số và kết quả nằm ở `artifacts/runs/train_v1/` trên máy huấn luyện.
Giữ YOLO11n gốc cho Plaza vì sai số đếm vùng tăng sau fine-tune MOT20.
Chuỗi dự báo lấy từ tracking tự động. Cần thêm phiên mới, kiểm tra nhãn độc lập
và rà CAM03, CAM06 ở 34:10–34:20. Chờ nhãn Global ID để huấn luyện Re-ID.

## Bắt đầu trên máy khác

[GD3.6 đã có trên GitHub](https://github.com/HaiNam-UIT/BigData-Streaming-Crowd-Behavior-Analysis/tree/gd3-6/postgres-parquet). Xem `git status -sb` trước khi chuyển, dùng `git fetch origin` và `git switch gd3-6/postgres-parquet` để lấy bản GD3.6. [Benchmark GD3 đã có trên GitHub](https://github.com/HaiNam-UIT/BigData-Streaming-Crowd-Behavior-Analysis/tree/gd3/benchmark-1-3-7). Tạo `.env` riêng theo [hướng dẫn GD3.1](docs/gd3-1.md).

[README](README.md#roadmap) là checklist GD1–GD6. [Hướng dẫn chạy](docs/chay-du-an.md) có lệnh tạo môi trường Python 3.11, cài thư viện và chạy thử. Lần kiểm tra trên máy làm việc có **199 test đạt**, gồm 7 test huấn luyện riêng trên máy này.

## Việc tiếp theo cho người viết code

[GD2.1](docs/trien-khai.md#gd21) đã tách [PersonDetector](ai_service/detector.py) khỏi CLI. Trên 30 frame mỗi camera và 4 frame đen ở cả chế độ detect và track, 16 cặp tệp kết quả giống từng byte. Báo cáo cục bộ ở `artifacts/runs/gd2_1/comparison.csv`.

[GD2.2](docs/trien-khai.md#gd22) đã đưa YOLO11n vào [FastAPI](ai_service/server.py). Mỗi tiến trình nạp model một lần và chạy thử trước khi nhận yêu cầu. Khi chọn `auto`, máy này dùng `cuda:0` và 20/20 yêu cầu `GET /health` trả HTTP 200. Gọi trực tiếp detector trên một frame mỗi camera cho số hộp giống nhau giữa CPU và GPU trên cả 7 frame. Xem [hướng dẫn chạy server](docs/chay-du-an.md#ai-server).

[GD2.3](docs/trien-khai.md#gd23) đã có [`/detect` và `/detect/batch`](docs/chay-du-an.md#detect). Với FP32, 629/629 frame đạt tiêu chí đối chiếu CLI trên ba đoạn của 7 camera. Xem `artifacts/runs/gd2_3/fp32/comparison.csv` trên máy chạy. CAM07 thiếu tick 8378 nên batch đó có 6 ảnh.

[GD2.4](docs/trien-khai.md#gd24) đã có `GET /metrics`, [công cụ đo tải](docs/chay-du-an.md#benchmark) và [biểu đồ để thuyết trình](docs/gd2-4.png). Phát lại 7 camera × 10 FPS mỗi lượt 60 giây. Batch 7 đạt 69,07 và 70 FPS, p95 lần lượt 92,33 và 98,02 ms. Dùng batch 7 cho demo, giữ chỉ số frame bị bỏ và kiểm tra lại khi thêm Kafka. Chưa duy trì 70 FPS ở mọi lượt.

[GD3.1](docs/gd3-1.md) đã dựng Kafka và PostgreSQL. Kiểm tra trên topic tạm đọc đủ 14 sự kiện giả lập, phát lại không tạo dòng trùng. Dữ liệu thử được hoàn tác. Dùng [hàm encode_event](streaming/contracts.py) để tạo khóa và kiểm tra thông điệp.

[GD3.2](docs/gd3-2.md) đã phát 7 nguồn vào `camera-frames`. Đọc lại đủ 146.881 bản ghi toàn phiên tăng tốc. Lượt 60 giây ở tốc độ thật có 4.200 bản ghi, mở được 4.199 ảnh. CAM07 thiếu hình tại tick 8378 và tiếp tục với frame nguồn 8390 ở tick 8379.

[GD3.3](docs/gd3-3.md) đã chạy Kafka → FastAPI → ByteTrack trên 7 camera. Từ tick 8080 đến 8679, worker xử lý đủ 4.200 bản ghi, 4.199 ảnh trong 86,02 giây. Phát lại cho tệp kết quả giống từng byte. Tốc độ 48,82 ảnh/giây còn thấp hơn mục tiêu 70. Đầu ra ở `artifacts/runs/gd3_3/live/frames.jsonl` trên máy chạy.

[GD3.4](docs/gd3-4.md) đã phát và đối chiếu 338 sự kiện Kafka trên 7 camera qua 3 đoạn, gồm 105 thống kê camera, 35 trạng thái vùng và 198 lượt qua vạch. Dùng `--publish-events`. Hai đoạn 60 giây đạt 45,85 và 47,82 ảnh/giây. Đã sửa lỗi thiếu một lượt OUT ở CAM06 khi ByteTrack nhận lại ID. Chỉ dùng ba session trong [báo cáo](docs/gd3-4.json) khi đọc dữ liệu thử.

[GD3.5](docs/gd3-5.md) đã kiểm tra Spark 3.5.8 với 440 sự kiện Kafka của 4 phiên, khớp 49/49 cửa sổ. Lần chạy đồng thời 24 giây có 7 camera và đạt 27,11 ảnh/giây ở worker. Checkpoint nằm trong thư mục riêng mỗi phiên ở `artifacts/runs/gd3_5/check` và `artifacts/runs/gd3_5/realtime` trên máy thử. [Số liệu](docs/gd3-5.json).

[GD3.6](docs/gd3-6.md) đã ghi PostgreSQL và Parquet qua `-Store`. 542 sự kiện, 63 cửa sổ và 89 phiên bản khớp trên 5 phiên. Đã thử khởi động lại, trùng, muộn và lỗi sau khi ghi tệp. Chạy lại 24 giây trên 7 camera đạt 36,96 ảnh/giây ở worker. Chưa đạt 70, chưa thử đủ 35 phút. [Số liệu](docs/gd3-6.json).

[Benchmark GD3](docs/benchmark-gd3.md) đã chạy 10 lượt cùng đoạn 07:47–08:11.
1 và 3 camera theo kịp nguồn, 7 camera đạt 38,72–40,19/70 ảnh mỗi giây trong hai lượt chạy đủ pipeline.
Cả 6 lượt dùng 7 camera cho kết quả tracking giống nhau và 60 lượt qua vạch mỗi phiên.
Ngay khi tắt Spark, worker chỉ đạt 40,97–41,92 ảnh/giây. Demo ưu tiên 3 camera ở 10 FPS.
[Dữ liệu từng lượt](docs/benchmark-gd3.json) và lệnh chạy lại nằm trong báo cáo.

[GD4.1](docs/gd4-1.md) đã tính Homography theo WILDTRACK, đối chiếu 21 khung hình và 25 mốc chung.
Độ lệch giữa các góc nhìn ở 47 cặp quan sát có p50 4,19 cm và p95 12,74 cm.
Dùng `spatial.plaza.Camera.to_ground` cho tọa độ video còn méo ở 960 × 540. Sơ đồ hướng cũ chỉ dùng để tra mã zone.

[GD4.2](docs/gd4-2.md) đã chiếu 434.435 quan sát trong vùng đếm trên toàn phiên. Có 18/21 cặp vùng giao nhau.
Trên 22 mốc mới, khoảng cách giữa các góc nhìn có p50 6,84 cm và p95 21,24 cm. Với nhãn người ở 400 thời điểm đầu, ghép trong 0,5 m đạt precision 79,95% và recall 56,53%.
Cần kiểm tra độc lập độ lệch CAM02 theo từng đoạn và đếm thủ công phần giao CAM01–03. Giữ nguyên timeline đến khi có bằng chứng từ video.
Chưa có Global ID. GD4.4 đếm theo ô sau hợp nhất.

## Việc tiếp theo cho người kiểm tra dữ liệu

- **Ảnh đã chốt**. Hai lần đọc ban đầu vẫn giữ nguyên. Dùng `gt_v1/final/zone_occupancy_gt.csv` và [cờ `--final-photos`](docs/danh-gia-plaza.md#chot-anh) khi chấm lại. Bảng phân xử ở `gt_v1/final/decisions.csv`. Xem 60 ảnh tại `artifacts/runs/gd1_10/photos_final/index.html`.
- **Video còn 0/21 clip được xác nhận độc lập**. Giữ 210 ảnh do `nam` đã đếm. Mở [Streamlit ẩn đáp án](docs/gan-nhan.md#blind-review) ở cổng 8502, xem đủ 21 clip và lưu cả clip có 0 lượt. Phiên `nguyen_ai` có 647 gợi ý và được lưu riêng.
- Sau khi hoàn tất, chạy `python -m evaluation.compare_readings --human`. Lệnh đối chiếu với lần AI ban đầu. Chỉ cần xử lý tiếp phần clip, thống nhất nhãn qua vạch và chấm lại từng loại vạch.

### Dữ liệu cần lấy riêng từ máy đã chạy

GitHub chứa mã, cấu hình, kiểm thử và tài liệu. Các đường dẫn sau bị bỏ qua theo [giải thích trong .gitignore](.gitignore). Chỉ lấy dữ liệu cần cho phần việc của mình.

| Tác vụ | Tệp hoặc thư mục cục bộ |
|---|---|
| Gán nhãn bằng Streamlit | `data/own_data/plaza_01/session_001/annotations/gt_v1/` gồm ảnh, clip, manifest, geometry và CSV |
| Chạy YOLO trên video Plaza | `data/own_data/plaza_01/session_001/processed/` và `artifacts/models/yolo11n.pt` |
| Chạy lại bộ đếm từ quỹ đạo đã lưu | `artifacts/runs/full_35m_7cam/CAM01` đến `CAM07`, mỗi thư mục cần `tracking_results.csv` và `run_metadata.json`, cùng bộ `gt_v1` |
| Đối chiếu tự động lần hai | Video nguồn, manifest, geometry và `artifacts/models/yolo26n.pt` |
| Xem báo cáo đã xuất | `artifacts/runs/gd1_10/`, gồm `current/`, `review_2/index.html` và `blind/model_comparison/` |

## Những điều cần giữ khi phát triển tiếp

- **Thời gian** — 7 video Plaza dài khoảng 35 phút, 10 FPS. CLI hiện xử lý lần lượt từng camera. Ghép theo timestamp chung, dùng frame nguồn để mở video. CAM07 thiếu hình ở tick 8378. Không ghi số người bằng 0 cho frame bị thiếu. Xem [timeline và độ lệch từng camera](docs/camera.md) cùng [cấu hình nguồn](producer/video_sources.yaml).
- **Đếm người** — Đã kiểm tra hướng cả 7 camera. [Bộ đếm](ai_service/virtual_line.py) dùng [cấu hình hiện tại](configs/geometry.yaml) với thời gian xác nhận 0,3 giây, nối khoảng mất dấu tối đa 0,6 giây có điều kiện và chống đếm lặp 1 giây theo ID và vạch. Không cộng các camera để suy ra số người duy nhất trong quảng trường.
- **Đánh giá** — Chia tập theo tick chung 10000, ghép lượt một đối một trong ±5 frame. Giữ tập kiểm thử riêng khi chỉnh ngưỡng. Bản nhãn AI dùng quỹ đạo của chính hệ thống nên các số liệu bên dưới chỉ là sơ bộ.

### Kết quả để đối chiếu sau khi gán nhãn độc lập

- Nhãn ảnh AI trước khi chốt cho MAE 0,209 và RMSE 0,528. Sau rà soát CAM03, còn 621 lượt từ 624 nhãn video ban đầu. Trên cùng 55 nhãn của 7 clip kiểm thử, F1 tăng từ 88,46% lên 88,68%. Bộ đếm mới khớp thêm 1 lượt CAM03 nhưng cũng thêm 1 lượt dư CAM02.
- Toàn bộ quỹ đạo 7 video có 3.067 lượt qua hai loại vạch so với 2.863 trước đó. Chỉ 21 clip có nhãn. Chưa xác minh toàn bộ 204 lượt tăng thêm.
- Lượt đọc riêng bằng YOLO26n và BoT-SORT trùng số đếm ở 120/210 ảnh, khớp 397 lượt qua vạch. Hai mô hình có thể cùng bỏ sót người bị che. Ưu tiên rà CAM01, CAM03 khi nhiều người đi sát nhau, CAM02 khi chân bị che và CAM07 khi mất dấu. Xem [phân tích chi tiết](docs/danh-gia-plaza.md#gd110-review).

## Hướng đi đến cuối kỳ

Mục tiêu SE363 là một hệ thống AI xử lý luồng gần thời gian thực có thể mở rộng. **GD3** đưa luồng qua Kafka, Spark Structured Streaming và lưu trữ. **GD4** dùng Homography để xử lý vùng chồng lấn. **GD5** dự báo và phát hiện bất thường. **GD6** hoàn thiện dashboard, đo độ trễ, throughput và khả năng mở rộng. Global ID và Person Re-ID nằm ngoài MVP. Xem [thiết kế tổng thể](PROJECT_DESIGN_AND_DATA.md).

## Gợi ý gửi Codex khi nhận việc

> Đọc docs/gd5-4.md và kiểm tra trạng thái rà video độc lập. Dùng bản sao review_template.csv và events_template.csv trong artifacts/runs/gd53_fixed cho từng người, giữ riêng dự đoán và nhãn. Sau phân xử chạy evaluation.score_gd54 để chấm theo cửa sổ. Không đổi 621 nhãn GD1.
