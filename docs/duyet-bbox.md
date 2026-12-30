# Kiểm tra hộp người trên 280 ảnh Plaza

## Duyệt nhãn V7 để huấn luyện ngày 15/12/2026

Theo yêu cầu của nhóm, hệ thống tự động đã chuyển 280 ảnh từ `draft` sang `approved` bằng công cụ gán nhãn, xuất 9.882 hộp vào `labels/` và giữ bản trước trong `review/history/`. Tọa độ khớp bản rà V7. Ba cặp có IoU trên 0,60 được giữ lại sau khi đối chiếu hình ảnh vì mỗi cặp gồm hai người riêng biệt.

Trạng thái này cho biết nhóm sử dụng bộ nhãn do mô hình duyệt cho thí nghiệm. Chưa có người kiểm chứng độc lập. Gói `yolo26n_v1_review_v7.zip` vẫn là bản nháp trước khi duyệt. Bản cố định dùng cho huấn luyện ở `artifacts/runs/plaza_yolo26n_v7/dataset/` có `lock.json` ghi SHA-256 của từng ảnh và nhãn. Khi thay đổi nhãn sau này, giữ riêng kết quả theo phiên bản.

## Lịch sử rà lần 7 ngày 15/12/2026

Giải nén `yolo26n_v1_review_v7.zip` vào thư mục mới rồi mở `ai_review_v7/index.html`. Ba cột hiển thị ảnh gốc, hộp V6 và hộp V7. Bấm các liên kết theo camera để đối chiếu chuyển động. Mỗi ảnh khớp SHA-256 với khung nguồn khi mã hóa lại ở chất lượng JPEG 97.

| Ảnh validation | V6 | V7 | Thay đổi |
|---|---:|---:|---|
| CAM05_t08007_f08007 | 15 | 15 | Chỉnh hộp người sau áo xanh tới phần tay áo và giày còn thấy. |
| CAM05_t08056_f08056 | 15 | 15 | Chỉnh hộp theo phần áo, chân và giày lộ ra. Không kéo tới mép ba lô. |
| CAM07_t08000_f08000 | 50 | 51 | Chỉnh hai hộp người đi ngang và hộp người đứng sau áo phao. Thêm người sau áo khoác xám bên trái. |

Hệ thống tự động đối chiếu CAM05 với CAM06 và CAM07 cùng thời điểm. Với CAM07, dùng các khung lân cận và CAM04 khung 8003. Biên ở vùng che khuất là ước lượng từ phần cơ thể nhìn thấy. Cả ba ảnh đã chuyển từ `flagged` về `draft`. Giữ nguyên 277 ảnh khác và lưu lịch sử trong `review/history/`.

V7 có **9.882 hộp** gồm 6.540 train, 1.634 validation và 1.708 test. Cả 280 ảnh là bản nháp do mô hình tạo, chưa có người duyệt. Trong `ai_review_v7/`, thư mục `labels/` giữ bản nháp, `changes.csv` ghi thay đổi và `audit.json` lưu tọa độ trước và sau. Để duyệt nhãn chính thức, xem mục **Mở công cụ**.

## Lịch sử rà lần 6 ngày 15/12/2026

Giải nén `yolo26n_v1_review_v6.zip` vào thư mục mới và mở `ai_review_v6/index.html`. Ảnh CAM04 được xếp trước. Chọn **Cần xác nhận** để xem ba ảnh validation còn nghi vấn và mở **Khung liền kề** để xem chuyển động. Ba cột của mỗi vùng đã sửa lần lượt là ảnh gốc, V5 và V6. Hộp cam và xanh lá đánh dấu thay đổi, hộp xám giữ nguyên. Để sửa tiếp, xem mục **Mở công cụ**.

**CAM04_t06169_f06172** đã được gỡ cờ và lưu ở trạng thái nháp. Sau khi đối chiếu CAM07 và các khung CAM04 lân cận, hệ thống tự động tách phần đầu và vai áo tím khỏi người áo nâu. Người tóc sáng chỉ hiện rõ ở khung sau nên không đặt thêm hộp cho người này tại khung 6172. Sau khi rà cả ảnh, số hộp tăng từ 51 lên 53, gồm 3 hộp thêm, 1 hộp bỏ và 2 hộp chỉnh biên.

| Tập | Ảnh rà | Ảnh sửa | Thêm hộp | Bỏ hộp | Sửa biên | Cần xác nhận | Tổng hộp cả tập |
|---|---:|---:|---:|---:|---:|---:|---:|
| val | 42 | 25 | 85 | 2 | 29 | 3 | 1.633 |
| test | 42 | 27 | 77 | 10 | 48 | 0 | 1.708 |
| train | 0 | 0 | 0 | 0 | 0 | 0 | 6.540 |
| Tổng | 84 | 52 | 162 | 12 | 77 | 3 | 9.881 |

**Ba ảnh cần người xác nhận** gồm hai khung 8007 và 8056 của CAM05, nơi người đeo ba lô bị che sau áo xanh, và khung 8000 của CAM07, nơi ba người chồng nhau sát mép trên. Cả ba đã có hộp tạm. Giữ nguyên 196 ảnh train trong lượt này.

**Cách rà độc lập bằng mô hình.** RetinaNet ResNet-50 FPN V2 với trọng số COCO đọc ảnh gốc và danh sách mẫu, không đọc nhãn V5. Mỗi ảnh được quét toàn khung, lật ngang và theo ba vùng chồng lấn phía trên. Sau khi lưu dự đoán vào `blind.json`, ghép từng cặp hộp theo IoU giảm dần với ngưỡng 0,50. Các vùng lệch, thiếu hoặc chồng lấn được ưu tiên kiểm tra bằng ảnh và khi cần bằng video. Mức đồng thuận giữa hai bộ hộp không đo độ chính xác của YOLO. Đây là lượt rà bằng mô hình, chưa có người duyệt độc lập.

Trong `ai_review_v6/`, xem `changes.csv` cho 84 ảnh, `needs_review.csv` cho ba câu hỏi và `audit.json` cho tọa độ trước và sau. Thư mục `labels/` bên trong chứa 280 bản nháp YOLO, gồm 277 ảnh nháp và 3 ảnh gắn cờ. Công cụ ghi thay đổi vào `review/` và lưu bản cũ trong `review/history/`. Hãy chốt nhãn trước khi đánh giá chính thức và giữ tập test riêng khi chọn mô hình.

## Lịch sử rà lần 5 ngày 15/12/2026

Giải nén `yolo26n_v1_review_v5.zip` vào thư mục mới và mở `ai_review_v5/index.html`. Mỗi hàng có một khung lân cận, hai bản của cùng ảnh đích trước và sau khi sửa, rồi một góc quay khác cùng thời điểm. Màu cam và xanh lá đánh dấu hộp đã thay đổi. Để sửa tiếp, làm theo mục **Mở công cụ**.

Hệ thống tự động rà 5 ảnh validation và 3 ảnh test trước, sau đó rà 1 ảnh train. Cả 9 ảnh khớp SHA-256 khi mã hóa lại khung nguồn ở chất lượng JPEG 97. Các khung lân cận cách ảnh đích tối đa 7,2 giây. Góc khác giúp phân biệt người đứng chồng nhau. Tọa độ hộp dựa trên phần cơ thể nhìn thấy trong ảnh đích.

| Tập | Ảnh sửa | Thêm hộp | Bỏ hộp | Sửa biên | Cần xem lại | Tổng hộp cả tập |
|---|---:|---:|---:|---:|---:|---:|
| val | 5 | 3 | 0 | 25 | 0 | 1.550 |
| test | 3 | 1 | 0 | 16 | 1 | 1.641 |
| train | 1 | 1 | 0 | 3 | 0 | 6.540 |
| Tổng | 9 | 5 | 0 | 44 | 1 | 9.731 |

**Còn một ảnh test cần xác nhận** ở `CAM04_t06169_f06172`. Đối chiếu người tóc sáng ở CAM07 với phần lộ sau vai áo nâu trước quầy đỏ ở CAM04. Chưa thêm hộp cho người này vì không xác định rõ biên trên ảnh đích.

Trong `ai_review_v5/`, tệp `changes.csv` ghi từng lần sửa, `needs_review.csv` ghi câu hỏi còn mở và `audit.json` giữ tọa độ trước và sau. Thư mục `labels/` tại đây chứa 280 bản nháp YOLO, gồm 279 ảnh ở trạng thái nháp và 1 ảnh cần xem lại. Chưa có ảnh nào được người duyệt. Công cụ lưu các lần sửa tiếp theo trong `review/`.

## Lịch sử rà lần 4 ngày 15/12/2026

Gói `yolo26n_v1_review_v4.zip` giữ cả 280 ảnh, công cụ và lịch sử sửa. Giải nén vào thư mục mới, mở `ai_review_v4/index.html` để xem các vùng nghi vấn rồi làm theo mục **Mở công cụ** để sửa nhãn. Trang đối chiếu hiển thị 9 ảnh cần xem lại trước. Hai cột giữa dùng cùng ảnh, hai cột ngoài là khung hình trước và sau. Trang này ghi lại thời điểm rà lần 4. Các lần sửa sau được lưu trong `review/`.

Hệ thống tự động rà 24 ảnh validation và test trước, tiếp đến 9 ảnh train. Đã xác minh cả 33 ảnh khớp khung hình nguồn theo SHA-256 khi mã hóa JPEG ở chất lượng 97. Dùng các khung lân cận trong khoảng ±2 giây để phân biệt người bị che. Hộp chỉ bao phần cơ thể nhìn thấy trong ảnh đích.

| Tập | Ảnh rà | Ảnh sửa | Thêm hộp | Bỏ hộp | Sửa biên | Cần xem lại | Tổng hộp cả tập |
|---|---:|---:|---:|---:|---:|---:|---:|
| val | 13 | 13 | 27 | 1 | 33 | 5 | 1.547 |
| test | 11 | 10 | 16 | 0 | 20 | 3 | 1.640 |
| train | 9 | 7 | 5 | 1 | 12 | 1 | 6.539 |
| Tổng | 33 | 30 | 48 | 2 | 65 | 9 | 9.726 |

Lọc **Cần xem lại** trong công cụ để đọc câu hỏi cho từng ảnh. Trong `ai_review_v4/`, xem `needs_review.csv` cho 9 ảnh này, `changes.csv` cho cả 33 ảnh và `audit.json` để đối chiếu tọa độ cũ và mới. Bộ dữ liệu có 271 bản nháp, 9 ảnh cần xem lại và 0 ảnh được người duyệt. Tệp trong `ai_review_v4/labels/` đều là nháp. Cần người duyệt trước khi xuất nhãn chính thức.

## Lịch sử rà lần 3 ngày 15/12/2026

Gói `yolo26n_v1_review_v3.zip` giữ 33 ảnh còn nghi vấn ở lần 3. Trong 247 ảnh nháp còn lại, 77 ảnh đã qua lượt rà này và 170 ảnh giữ bản lần 2.

Đã rà 44 ảnh khó trước, sau đó đối chiếu đủ 42 ảnh validation và 42 ảnh test, mỗi tập có 6 ảnh từ mỗi camera. Có 10 ảnh khó ở validation và 8 ảnh khó ở test. Bảng tính mỗi ảnh một lần, so với bản lần 2.

| Tập | Ảnh rà | Ảnh sửa | Thêm hộp | Bỏ hộp | Sửa biên | Cần xem lại | Tổng hộp cả tập |
|---|---:|---:|---:|---:|---:|---:|---:|
| train | 26 | 22 | 0 | 4 | 34 | 9 | 6.535 |
| val | 42 | 36 | 157 | 6 | 40 | 13 | 1.521 |
| test | 42 | 36 | 167 | 1 | 31 | 11 | 1.624 |
| Tổng | 110 | 94 | 324 | 11 | 105 | 33 | 9.680 |

Trong 44 ảnh khó, 40 ảnh thay đổi và 4 ảnh giữ nguyên hộp. Còn 19 ảnh khó cần người xác nhận, cùng 14 ảnh phát hiện thêm khi rà validation và test. Ưu tiên xem nhóm che nhau, người ở xa và người bị cắt ở mép ảnh.

Faster R-CNN ResNet50 FPN v2 chạy trên ảnh gốc, không đọc nhãn YOLO. Kết quả thô của hai lượt được lưu riêng. Khi đối chiếu validation và test, ghép từng cặp hộp theo IoU từ 0,46 và kiểm tra trực quan các khác biệt. Hệ thống tự động thực hiện cả phần đối chiếu và chỉnh sửa. Tính độc lập chỉ áp dụng cho bước sinh dự đoán. Cần người khác gán nhãn trên ảnh sạch và đối chiếu trước khi khóa test hay công bố độ chính xác.

Thư mục `ai_review_v3/` chứa `changes.csv` cho 110 ảnh, `needs_review.csv` cho 33 ảnh cần xem lại, `before-after.jpg`, `audit.json` lưu tọa độ qua từng bước, hai tệp `*_rcnn.json` và 280 nhãn YOLO nháp. Các tệp này là bản chụp lúc rà lần 3. Khi sửa tiếp, xem `review/` và `review/history/`. Chỉ dùng nhãn đã duyệt ở `labels/` cấp gốc để huấn luyện hoặc đánh giá.

## Lịch sử rà lần 2 ngày 15/12/2026

Gói `yolo26n_v1_review_v2.zip` giữ bản sửa trước của hệ thống tự động. Nút **Về AI lần 1** thay các hộp hiện tại bằng gợi ý ban đầu. Hãy dùng Ctrl+Z nếu nhấn nhầm.

| Tập | Ảnh | Hộp gốc | Thêm | Bỏ | Chỉnh tọa độ | Hộp sau rà |
|---|---:|---:|---:|---:|---:|---:|
| train | 196 | 5.666 | 1.070 | 197 | 267 | 6.539 |
| val | 42 | 1.182 | 247 | 48 | 59 | 1.370 |
| test | 42 | 1.249 | 247 | 38 | 44 | 1.458 |
| Tổng | 280 | 8.097 | 1.564 | 294 | 374 | 9.367 |

Đã đối chiếu 280 ảnh với YOLO11n, YOLO11s và YOLO26n qua các lượt toàn ảnh, lật và cắt vùng phía trên. Hệ thống tự động kiểm tra thêm các ảnh cắt nghi trùng, vật thể tĩnh, hộp gộp và người bị bỏ sót. Có 265 ảnh thay đổi và 15 ảnh giữ nguyên. Các số trên mô tả thao tác chỉnh nhãn, chưa đo độ chính xác bằng một bộ nhãn độc lập.

Lần 2 có 44 ảnh cần xem lại do có cặp hộp chồng trên 0,50 IoU hoặc hộp gốc chỉ khớp tối đa một lượt bổ sung. 236 ảnh khác ở trạng thái **Bản nháp**. **Ưu tiên** chỉ lọc các gợi ý còn giữ nguyên tọa độ từ lần 1, hãy xem cả hộp xanh dương và vùng chưa có hộp.

Trong thư mục dữ liệu, `ai_review_v2/` chứa ảnh minh họa, bảng `changes.csv`, nhật ký `changes.json`, quyết định chỉnh sửa và 280 tệp YOLO dự thảo. Gói ZIP mới chứa cả dữ liệu này. Bản sửa tiếp theo trong công cụ nằm ở `review/`. Chỉ dùng `labels/` ở cấp gốc khi người duyệt đã kiểm tra đủ ảnh. Không dùng nhãn tự động để công bố điểm đánh giá độc lập.

## Mở công cụ

Trên máy dự án, mở PowerShell ở thư mục chứa `annotation/` và chạy nếu công cụ chưa mở.

```powershell
.\.venv\Scripts\python.exe -m annotation.people
```

Mở [http://127.0.0.1:8510](http://127.0.0.1:8510). Công cụ chạy cục bộ, dùng ảnh và gợi ý đã tạo sẵn. Không cần GPU khi sửa nhãn. Chạy một máy chủ duy nhất cho mỗi bản dữ liệu.

**Nếu nhận gói yolo26n_v1_review.zip** thì giải nén vào thư mục mới. Mở PowerShell ở thư mục có `manifest.csv` và `annotation/`. Dùng Python 3.11.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-review.txt
.\.venv\Scripts\python.exe -m annotation.people --root .
```

## Duyệt một ảnh

1. Nhập tên người thực sự rà ảnh. Chọn camera, tập và trạng thái. Khi mở lại, công cụ tìm ảnh đầu tiên chưa duyệt.
2. Bấm **Ưu tiên** để lọc danh sách hộp màu vàng. Nhấp đúp một dòng để phóng tới đúng người. Hộp màu xanh ngọc là gợi ý còn lại, xanh dương là hộp tự vẽ hoặc đã chỉnh. Màu trắng đánh dấu hộp đang chọn. Phần trăm là điểm model, không phải độ chính xác đã kiểm chứng.
3. Cuộn chuột để phóng to, giữ Space và kéo để di chuyển. Phím 0 đưa về toàn ảnh. Nhấn H để ẩn hoặc hiện hộp. Soi cả nền xa và mép ảnh để tìm người bị bỏ sót, kể cả ngoài polygon.
4. Bấm **Vẽ hộp** hoặc B, kéo từ góc này tới góc đối diện. Dùng V để chọn, kéo bên trong để di chuyển, kéo cạnh hoặc góc để sửa. Nếu nhiều hộp chồng nhau, chọn đúng dòng bên phải trước khi kéo. Delete xóa hộp, Ctrl+Z hoàn tác, Ctrl+Y làm lại. **Về bản AI** khôi phục gợi ý của riêng ảnh đang mở.
5. Mỗi người xác định được có đúng một hộp sát phần cơ thể nhìn thấy, giới hạn trong ảnh. Không đoán phần khuất hoàn toàn. Xóa hộp trùng và hộp nhận nhầm vật thể. Tách hộp gộp nhiều người. Nếu còn nghi ngờ, ghi chú rồi bấm **Cần xem lại**.
6. **Lưu nháp** (Ctrl+S) giữ bản đang sửa. **Duyệt và tiếp tục** xuất nhãn YOLO và tìm ảnh chưa duyệt trong bộ lọc. Đổi ảnh bằng A/D. Nếu đã duyệt rồi chuyển lại thành nháp hoặc cần xem lại, ứng dụng hỏi xác nhận trước khi rút nhãn khỏi bộ học. Đóng trang khi chưa lưu sẽ mất thay đổi nếu bỏ qua cảnh báo.

## Lưu trữ và đối soát

Các đường dẫn sau tính từ thư mục chứa `manifest.csv`. Trong repo đó là `data/own_data/plaza_01/session_001/annotations/yolo26n_v1/`.

- `ai_drafts/index.json`, `ai_drafts/counts.csv` và `ai_drafts/labels/` giữ gợi ý ban đầu. Bảng đếm này không phản ánh tiến độ duyệt.
- `review/<mã ảnh>.json` giữ hộp, ghi chú, người lưu, trạng thái và phiên bản. Bản cũ nằm trong `review/history/`. Khi chia việc theo camera, mỗi ảnh chỉ giao một người sửa tại một thời điểm. Chuyển lại cả `review/` và `labels/` của các ảnh được giao. Không ghi đè ảnh đang được người khác rà.
- `labels/{train,val,test}/` chỉ chứa tệp đã duyệt. Mỗi dòng là `0 x_center y_center width height` chuẩn hóa theo ảnh 1920 × 1080. Nếu có xung đột, sao lưu tệp và đối chiếu thủ công trước khi tiếp tục. Không sao chép hàng loạt từ `ai_drafts` sang `labels`.
- Duyệt đủ 280 ảnh trước khi huấn luyện. Chỉ train trên 196 ảnh train. Nên giao người khác rà độc lập trên ảnh sạch trong gói `yolo26n_v1_unlabeled.zip` cho 42 ảnh val và nhất là 42 ảnh test để tránh lặp lại lỗi của chính model gợi ý. Khóa nhãn test trước khi so sánh model.

## Nguồn gợi ý

| Tập | Ảnh | Hộp do mô hình tạo | Ưu tiên rà |
|---|---:|---:|---:|
| train | 196 | 5.666 | 2.169 |
| val | 42 | 1.182 | 479 |
| test | 42 | 1.249 | 444 |
| Tổng | 280 | 8.097 | 3.092 |

YOLO11s chạy ở kích thước 1536, YOLO26n ở 1920. Ghép cặp từ IoU 0,48 và lấy trung bình tọa độ theo trọng số điểm. Giữ cặp có ít nhất một điểm từ 0,20 và hộp lẻ từ 0,34. Loại hộp trùng với IoU trên 0,72. Có 7.784 hộp từ cả hai model. Ưu tiên rà hộp từ một model, điểm dưới 0,50 hoặc chồng hộp khác với IoU trên 0,42. Cả hai model vẫn có thể bỏ sót cùng một người.

Để tạo lại gợi ý trên **bản sao sạch** có ảnh và manifest, dùng `python -m annotation.suggest_people --root <thư_mục_bản_sao> --device 0` trong repo với môi trường Ultralytics và hai trọng số trong `artifacts/models/`. Có thể dùng `--device cpu`. Không cần chạy lại cho bộ đã có `ai_drafts/index.json`.
