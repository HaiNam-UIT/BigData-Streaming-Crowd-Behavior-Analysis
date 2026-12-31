# Bàn giao Flink cho luồng Plaza H bảy camera

**Nhóm 19 đã chọn Kafka và Apache Flink làm kiến trúc chính.** Người phụ trách Flink triển khai, kiểm thử và đo. Tài liệu này xác định giao diện với các phần đã có, không xác nhận tích hợp hoàn tất.

Nhóm cần cập nhật cửa sổ từng camera khi có dữ liệu, xử lý dữ liệu đến muộn và phục hồi trạng thái sau gián đoạn. Đề xuất dùng event time, keyed state và checkpoint của Flink cho các yêu cầu đó. Giữ Spark để đối chiếu cùng đầu vào. Chưa có phép đo xác định hệ nào nhanh hơn.

## Kiểm tra đầu ra mà không cần video hay dịch vụ đang chạy

Sau khi cài các phụ thuộc kiểm thử của dự án, chạy tại gốc repo.

```powershell
python -m pytest -q tests/test_official_h.py::test_detail_integration_and_clock tests/test_camera_events.py tests/test_streaming_integration.py
```

[Bài kiểm thử H](../tests/test_official_h.py) dùng khung giả lập và đồng hồ thật của Plaza. Bài này kiểm tra cả ba topic qua `encode_event`, một ảnh CAM07 bị thiếu và một lượt xác nhận muộn. Bài kiểm tra ghép hai camera dùng mã PyFlink hiện có ở mức hàm xử lý. Các bài này chưa chạy trên cụm Flink.

## Mẫu đối chiếu Spark trước bản H

[Bảng Spark một phút](evidence/minute_reference.csv) chứa 7 dòng của worker trước H. Dùng bảng để xem cấu trúc các trường và cách cộng theo phút. Khi chuyển sang H, tạo bảng đối chứng mới từ cùng bản ghi Kafka mà Flink đọc. Phát 620 lô từ tick 0, 10 lô mỗi giây. Đối chiếu từng trường theo camera ở phút UTC đầu, dùng 20 lô cuối để xác nhận. Bỏ qua mã phiên, mã lô và thứ tự phần tử trong danh sách vạch. Bảng lịch sử lấy từ ba phiên Spark đã đối chiếu với Kafka, PostgreSQL và Parquet.

[Cách kiểm tra bộ nộp ngày 31/12](manual-review.md#kiem-tra-bo-nop) dùng dữ liệu đã lưu. Lưu kết quả chạy Flink riêng trong `04_HIEU_NANG_THOI_GIAN_THUC/Flink/<ma_phien>/`. Để đối chiếu cảnh báo trên cùng khoảng Plaza, ghép theo `camera_id` và `start_tick` của cửa sổ 10 giây. Giữ riêng cờ luật và cờ Isolation Forest. Cờ kết hợp là phép OR. Chỉ so điểm giữa hai lần chạy khi trùng cả đầu vào, mốc thời gian và phiên bản nhãn.

## 1 · Điểm bắt đầu

- [Docker Compose](../docker-compose.yml) có `jobmanager`, `taskmanager`, Kafka 4.1.2 và PostgreSQL. Flink 2.2.2, Java 17. Kafka trong mạng Compose là `kafka:29092`, từ máy chủ mặc định là `127.0.0.1:9092`. Giao diện Flink mặc định ở `http://127.0.0.1:8081`. Xác minh các cổng được ghi đè, connector Kafka, driver PostgreSQL và thư mục lưu bền trước khi chạy.
- [Job PyFlink hiện có](../streaming/camera_demo.py) dùng [ghép theo thời gian](../streaming/camera_pairing.py) và [hợp nhất trên mặt đất](../streaming/fusion.py) cho CAM01 và CAM03. Mặc định đọc `camera-demo-01-03-frames`, ghi `camera-demo-01-03-pairs`, cho phép lệch thứ tự 200 ms và đánh dấu nguồn im lặng sau 2 giây. Giữ nguyên job, các topic và checkpoint này khi triển khai luồng bảy camera.
- Luồng cần tích hợp bắt đầu từ [phát lại](../producer/plaza_replay.py) → `camera-frames` → [worker](../workers/inference_worker.py) → [phát sự kiện](../workers/camera_events.py) → **Flink** → PostgreSQL và Parquet. Giữ nguyên YOLO V7, ByteTrack từng camera, hình học, dữ liệu, giao diện và mô hình dự báo. Bước đầu chỉ thay phần tổng hợp và lưu của [job đối chứng Spark](../streaming/crowd_stream_job.py).
- Tạo mã phiên, consumer group, thư mục kết quả, đường dẫn Parquet và checkpoint mới, tách hẳn với Spark. Ghi cấu hình, phiên bản mã và offset đầu/cuối theo từng topic, partition. Không đặt lại offset dùng chung, không xóa bảng, topic hoặc checkpoint cũ. Kiểm tra dung lượng ổ D trước khi phát dài.

## 2 · Hợp đồng đầu vào

Đọc [hợp đồng Kafka](../streaming/contracts.py), [lược đồ](../storage/schema.sql) và [mốc đồng bộ](../producer/video_sources.yaml). JSON UTF-8, 7 partition mỗi topic, khóa theo Murmur2. Mọi phép gộp và khóa dưới đây đều có tiền tố `site_id, session_id`. Với Plaza dùng site `PLAZA_01`. Lọc đúng phiên trước khi tính watermark.

| Topic | Khóa gửi Kafka | Khóa nhận biết bản ghi đã có | Ý nghĩa |
|---|---|---|---|
| camera-metrics | camera_id | camera_id, window_start, window_end | Cửa sổ 10 giây có số khung quan sát, khung thiếu và số người |
| zone-state | zone_id | zone_id, window_start, window_end | Trạng thái vùng 60 giây, cần ánh xạ về camera phụ trách |
| zone-crossings | edge_id hoặc camera_id:line_id khi thiếu edge_id | camera_id, line_id, track_id, frame_id | Lượt qua vạch ở khung xảy ra sự kiện |

- [Worker H](plaza-h.md) dùng `--dashboard --publish-events --counter H` với CAM07 và GPU cục bộ 640. H có thể xác nhận sau tối đa 19 tick. Dùng `timestamp` tại lúc qua vạch và `frame_id` của ảnh nguồn. Không lấy giờ nhận Kafka hay lấy tick thay cho số khung nguồn. Giữ cả ID bổ sung như `1500000001`. Phiên 35 phút có thêm 20 tick để xác nhận. Lọc theo giờ xảy ra sự kiện trong khoảng đo.
- Phân biệt vạch biên IN/OUT có vùng với vạch lưu lượng FORWARD/REVERSE có thể thiếu vùng. Giữ cả hai hướng và những lượt khác track trong cùng khung. Không ghép các topic bằng số partition.
- Khi phát lại mà khóa và nội dung trùng nhau, chỉ tính một lần. Nếu cùng khóa nhưng khác nội dung, lưu lỗi kèm offset và dừng đối chiếu để tìm nguyên nhân. Tách bản ghi sai schema khỏi dữ liệu tính điểm và báo số lượng.
- Dùng mốc UTC theo phiên ở 10 khung/giây. Thiếu ảnh nguồn khác với quan sát một vùng trống. Ví dụ CAM07 tại tick 8378 thiếu một ảnh, 6 camera còn lại vẫn hợp lệ.

## 3 · Cửa sổ và lưu trữ

1. Gom theo site, phiên, camera và phút UTC cố định `[đầu, cuối)`. Lượt qua vạch lấy `timestamp`. Hai loại bản ghi khoảng lấy `window_end` trừ 1 micro giây như Spark, hoặc trừ 1 mili giây nếu chỉ lưu tới mili giây. Một lượt đúng 00:01:00 thuộc phút thứ hai. Cửa sổ kết thúc đúng 00:01:00 thuộc phút đầu.
2. Tổng hợp `frames_observed` và `frames_missing`. Số người trung bình bằng tổng của từng trung bình nhân số khung quan sát tương ứng, chia tổng khung quan sát, làm tròn 4 chữ số. Nếu không có quan sát thì để null. Lấy cực đại và giá trị cuối có quan sát theo thời gian sự kiện. Lưu riêng occupancy, inflow, outflow của trạng thái vùng gần nhất với số lượt đếm từ sự kiện. Đối chiếu trường và kiểu với [bảng phút](../storage/windows.sql).
3. Lấy 90 giây làm cấu hình watermark ban đầu để so với Spark. Xử lý partition im lặng, đảo thứ tự, tới trễ và kết phiên. Ghi số bản ghi bị loại do đến trễ. Cập nhật dữ liệu đã ghi cho dashboard ngay khi có thể, tránh chờ đóng cửa sổ 90 giây mới hiển thị. Phân biệt kết quả tạm và đã chốt.
4. Ghi đủ `plaza.camera_metrics`, `plaza.zone_crossings`, `plaza.zone_state`, `plaza.minute_windows` và nhật ký tương thích `plaza.stream_batches`. Tham khảo [repository](../storage/repository.py). Thiết kế ghi lặp an toàn theo khóa và kiểm tra khi khởi động lại giữa hai lần ghi. Lưu checkpoint bền và chỉ công bố tệp Parquet đã ghi xong. Chỉ tuyên bố đúng một lần sau khi kiểm tra được cả hai đích.
5. [Dashboard](../dashboard/live.py) dùng `committed()` đọc trực tiếp metric và lượt qua vạch trong PostgreSQL, kiểm tra với `worker/live/<start_tick>.json`. Ghi mỗi bảng phút sẽ thiếu dữ liệu màn hình. Nếu dùng lại trình xem, tạo phiên mới đúng mẫu `gd3bench-full-7-xxxxxxxxxx` với 10 ký tự hex thường và thư mục trùng tên. Xem `announce()` và kiểm tra đường dẫn của `current.json`. Tránh thay phiên đang được trình chiếu. Giữ riêng Dashboard Task 5.

## 4 · Thứ tự nghiệm thu đề xuất

| Bước | Việc cần chứng minh | Minh chứng cần lưu |
|---|---|---|
| 1. Một camera, thời lượng ngắn | Đọc đúng ba topic, đúng ranh giới phút, chạy lại không nhân đôi | Mẫu đầu vào, offset và bảng so sánh PostgreSQL / Parquet |
| 2. Phát lại cùng bản ghi | Đối chiếu từng trường với hàm `reference` trong [chương trình kiểm tra](../evaluation/check_spark_stream.py) trên cùng tập offset | CSV từng phút, khóa thiếu/thừa, sai khác và giải thích |
| 3. Đến muộn và phục hồi | Thử bản ghi trùng, sai, qua ranh giới phút, partition im lặng, mất một camera. Dừng TaskManager khi đang ghi rồi khôi phục | Checkpoint, số bản ghi trước và sau, số trễ, trùng và mất |
| 4. Bảy camera ngắn | Theo dõi 7 camera, nhịp cập nhật màn hình 10 giây và thời gian chờ. Rà lô 520 và trường hợp thiếu CAM07 | Nhật ký từng lô, ảnh giao diện Flink và dashboard cùng phiên |
| 5. Bảy camera 35 phút | Chỉ đo sau khi các bước trên đạt. Dùng mã phiên mới, nhóm đích và cấu hình worker được ghi rõ | Báo cáo, CSV hàng đợi, độ trễ, tài nguyên, checkpoint, kiểm tra đủ dữ liệu và danh sách sai khác |

Đối chiếu [GD3.5](gd3-5.md) từng khớp 49/49 dòng phút trên 440 sự kiện của bốn phiên và [GD6.3](gd6-3.md) về phục hồi. Đây là mốc tham khảo cần tái lập khi còn dữ liệu. Nếu thay tập đầu vào, ghi rõ số bản ghi và điều kiện mới. Các script GD3 gọi Spark cần được người phụ trách rà trước khi dùng với Flink.

## 5 · Mốc đối chứng để điền báo cáo

Phiên Spark ngày 23/12/2026 trong gói minh chứng riêng có mã `gd3bench-full-7-d91a604f15`. Một V7 cỡ 640, FP16, CUDA Graph, 7 camera × 10 FPS, Spark chu kỳ 4 giây. Video dài 34:58,3 phát lại 1,7 giây đầu để đủ 35 phút, thêm 2 giây xác nhận ngoài phép đo. Có 147.000 bản ghi trong khoảng đo, 146.999 ảnh thực. Tách riêng thời gian chuẩn bị, độ trễ màn hình và thời gian xử lý nốt.

| Tiêu chí của nhóm | Spark trước Task 14–15 | Flink |
|---|---|---|
| Worker tối thiểu 69,3 FPS | 70,00 FPS làm tròn | Chưa đo |
| Đủ 210 mốc, P95 hiển thị tối đa 10 giây | 210/210 và 9,66 giây | Chưa đo |
| Hàng đợi cuối tối đa 70 bản ghi | 7 bản ghi | Chưa đo |
| Xử lý nốt dưới 1 giây | 0,216 giây | Chưa đo |

Báo thêm đỉnh hàng đợi, P95 năm phút cuối, số lô chậm và số khung thiếu. Phiên [Plaza H](plaza-h.md) đạt 69,9982 FPS trên máy cục bộ trong 35 phút. Chưa đo đủ 35 phút với H qua Kafka và Flink. Để so sánh hai engine cần giữ cùng worker, dữ liệu, tài nguyên, chính sách nén và tải máy, lặp lại nếu điều kiện cho phép. Khi bàn giao kết quả, cung cấp lệnh chạy, mã commit, cấu hình, log lỗi, mã phiên và liên kết minh chứng. Không dùng số liệu Spark điền cột Flink.
