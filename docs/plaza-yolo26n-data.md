# Bộ ảnh Plaza để gán nhãn người cho YOLO26n

Ngày 15/12/2026 · Nhánh `data/yolo26n-crowd-occlusion` · [Benchmark trước khi fine-tune](benchmark-yolo.md)

Bộ ảnh bổ sung gồm 280 khung hình gốc 1920 × 1080 từ phiên `session_001`. Mỗi camera đóng góp 28 ảnh train, 6 ảnh val và 6 ảnh test. Quy trình tự động đã duyệt V7 với 9.882 hộp để fine-tune YOLO26n. Chưa có người kiểm chứng nhãn độc lập. Xem [lịch sử rà nhãn](duyet-bbox.md).

[Danh sách 280 ảnh](plaza-yolo26n-manifest.csv) · [Kết quả kiểm tra](plaza-yolo26n-audit.json)

Trong lần trích ngày 15/12, 280 ảnh có 280 mã SHA-256 khác nhau. Khoảng cách nhỏ nhất giữa hai tập bất kỳ là 11,2 giây. Trung vị toàn khung là 17 track. Có 156 ảnh với ít nhất một cặp hộp chồng từ 60% diện tích hộp nhỏ hơn và 250 ảnh có tối thiểu hai cặp chồng từ 35%. Chỉ 7 ảnh có từ 10 track trong polygon GD1. Bộ này phù hợp để học phát hiện người toàn khung. Vẫn cần thêm cảnh đông trong polygon để kiểm thử riêng lỗi đếm vùng.

## Nơi lưu

Trong `data/own_data/plaza_01/session_001/annotations/` trên máy trích xuất có các mục sau.

- `yolo26n_v1/` chứa ảnh sạch trong `images/{train,val,test}/`, 280 tệp nhãn trong `labels/`, danh sách lớp, cấu hình, bảng mẫu và ảnh xem nhanh trong `previews/`.
- `yolo26n_v1_unlabeled.zip` là gói chuyển cho người gán nhãn. Gói có cấu hình dùng được sau khi giải nén ở thư mục khác. Ảnh và ZIP nằm ngoài Git.
- `yolo26n_v1_review.zip` chứa 280 ảnh, nhãn AI sơ bộ và công cụ duyệt. Xem [hướng dẫn kiểm tra và sửa hộp](duyet-bbox.md).
- `yolo26n_v1_approved_ai_v7.zip` chứa bộ dữ liệu đã duyệt cho [fine-tune và so sánh YOLO26n](plaza-yolo26n-finetune.md). Dùng tệp này để tái lập thí nghiệm V7.

Gói ZIP đã kiểm tra có 194.688.275 byte. SHA-256 của gói trên máy trích là `883A9AB8C8C2D3D1085766B5FB3579CBC107EE4061B8BA8AD27A0896F1153D6B`. Khi giải nén hoặc tạo lại, đối chiếu mã của từng ảnh bằng manifest.

Mỗi dòng `manifest.csv` ghi camera, tick chung ở 10 Hz, số khung nguồn bắt đầu từ 0, tập, đường dẫn ảnh và SHA-256. `tracks` là số track trên toàn ảnh, `in_zone` là số track trong vùng GD1. `overlap` là tỷ lệ giao lớn nhất tính theo diện tích hộp nhỏ hơn, `pairs` đếm số cặp đạt 35%. Các trường này là ước lượng từ YOLO11n và ByteTrack để chọn ảnh.

## Chọn cảnh

1. Dùng timeline chung cho cả 7 góc quay. Loại toàn bộ giai đoạn kiểm thử GD1 từ tick 10000, 204 giây đầu bao gồm đoạn tham chiếu WILDTRACK, đoạn quanh khung thiếu CAM07, và các tick từ 9890. Loại tất cả 210 ảnh và 21 đoạn GD1, cộng biên 4 giây hai phía trên mọi camera.
2. Khoảng tick [5740, 6180) dành cho test mới và [7741, 8150) dành cho val. Train lấy từ các khoảng hợp lệ còn lại. Mọi góc quay cùng tick có cùng tập. Không chia ngẫu nhiên từng ảnh.
3. Chỉ xét khung có ít nhất 10 track toàn ảnh, với một cặp hộp giao từ 35% diện tích hộp nhỏ hơn. Mỗi hộp trong cặp phải rộng ít nhất 10 và cao ít nhất 32 pixel ở độ phân giải tracking 960 × 540. Xếp hạng cao hơn cho ảnh đông hơn, nhiều track trong vùng hơn và có nhiều hộp chồng nhau. Dùng quy hoạch động để tối đa tổng điểm với khoảng cách tối thiểu 4 giây trong mỗi camera.
4. Đọc khung thật từ video gốc, lưu JPEG chất lượng 97. Kiểm tra đường dẫn, kích thước, mã băm, mốc thời gian, số ảnh và các tập. Ảnh xem nhanh có chú thích riêng, không đưa vào dữ liệu học.

Một cặp hộp chồng nhau có thể do phát hiện trùng hoặc phối cảnh. Người gán nhãn cần kiểm tra trực quan mức che khuất. Cả ba tập cùng địa điểm, cùng phiên và có thể có người xuất hiện lại. Cần thêm phiên khác để đo khả năng khái quát. Tập này tập trung vào cảnh khó, nên tiếp tục đối chiếu trên bộ GD1 cũ, gồm cả cảnh thưa.

## Gán nhãn

Đã tạo 8.097 hộp gợi ý bằng YOLO11s và YOLO26n. Mở [công cụ trên máy](http://127.0.0.1:8510) sau khi chạy `python -m annotation.people` trong môi trường dự án. Chỉ thao tác **Duyệt và tiếp tục** mới xuất tệp nhãn vào `labels/`.

- Dùng một lớp `0 = person`. Vẽ hộp cho từng người xác định được trên toàn ảnh, kể cả người ngoài polygon. Ưu tiên kiểm tra người đứng sát nhau, người xa, người bị che và sát mép ảnh.
- Đề xuất nhóm thống nhất vẽ hộp sát phần cơ thể nhìn thấy và giới hạn trong ảnh. Không đoán người bị che hoàn toàn. Đánh dấu các trường hợp khó để người khác rà lại trước khi chốt.
- Với `images/train/CAMxx_tNNNNN_fNNNNN.jpg`, lưu `labels/train/CAMxx_tNNNNN_fNNNNN.txt`. Tương tự cho val và test. Mỗi dòng có `0 x_center y_center width height`, các tọa độ chuẩn hóa theo kích thước ảnh. Không tạo nhãn rỗng thay cho ảnh chưa duyệt.
- Chỉ train sau khi đã kiểm tra đủ tệp ảnh và nhãn tương ứng. Dùng val để chọn tham số và chỉ dùng test cho lần đánh giá đã khóa. Theo dõi mAP50–95, recall người bị che khuất và MAE sau tracking. Không dùng số đếm tự động làm nhãn chuẩn.

## Tạo lại

Cần video gốc theo `producer/video_sources.yaml`, manifest GD1 và kết quả tracking toàn phiên trong `artifacts/runs/full_35m_7cam/CAMxx/`. Từ thư mục gốc của repo, chạy các lệnh sau với thư mục đích chưa tồn tại.

```powershell
$p = ".\.venv\Scripts\python.exe"
& $p -m evaluation.collect_plaza_dense
& $p -m evaluation.check_plaza_dense --archive
& $p -m pytest tests/test_collect_plaza.py -q
```

Để kiểm tra lại bộ hiện có, chỉ chạy lệnh thứ hai và bỏ `--archive`. Cả hai công cụ hỗ trợ `--out` để dùng thư mục mới. Công cụ từ chối ghi đè bộ ảnh và tệp ZIP đã tồn tại.
