# GD4.3 · Rà 40 lượt của ID 86 và 1108

Ngày 15/12/2026 · [40 lượt](gd4-3-review40.csv) · [33 mốc](gd4-3-review40-ticks.csv) · [Đối chứng](gd4-3-review40.json) · [Mã kiểm tra](../evaluation/review_plaza_ids.py)

**Chốt GD4.3 ở mức thử nghiệm ngoại tuyến và bắt đầu GD4.4 với chuỗi số người theo vùng.** Giữ [cấu hình hiện tại](gd4-3-residual.json). Nhóm vẫn cần kiểm chứng độc lập ngoài đoạn đã dùng để phân tích lỗi. Chưa có căn cứ để công bố số người duy nhất cả phiên hoặc lưu lượng xuyên camera.

## Kết quả từng ID

Tái hiện kết quả của 200 mốc kiểm tra trên 7 camera, dùng điểm chân V7 lưu sẵn. Ghép một-một toàn sân với WILDTRACK trong 0,5 m, sau đó lọc nhãn cùng thuộc vùng CAM02 và CAM06. Hai ID là mã tham chiếu WILDTRACK. Tất cả 40 lượt thiếu nằm ở 33 mốc từ tick 1820 đến 1995 (03:02,0–03:19,5). Cả 40 vị trí tham chiếu đều thuộc ô do CAM01 phụ trách.

| ID | Lượt có nhãn vùng giao | Chưa khớp | Điểm trong 0,5 m đã ghép người khác | Điểm gần nhất trên 0,5 đến 1 m | Không có điểm trong 1 m |
|---|---:|---:|---:|---:|---:|
| 86 | 32 | 27 | 7 | 18 | 2 |
| 1108 | 34 | 13 | 0 | 11 | 2 |
| Tổng | 66 | 40 | 7 | 29 | 4 |

Nếu chấm lại ở 1 m, chỉ 5/40 lượt khớp thêm. Nhiều vị trí gần đã được ghép với nhãn khác. Không quy toàn bộ 29 trường hợp thành lỗi tọa độ hoặc bổ sung 40 người vào số đếm.

- **ID 86** xuất hiện sát ID 92. Cả 7 lần có điểm trong 0,5 m, thuật toán ghép điểm đó cho ID 92. Ví dụ tại tick 1900, khoảng cách tới ID 86 là 0,450 m nhưng điểm này chỉ được dùng một lần. Tại tick 1850 và 1855 không còn điểm nào trong 1 m quanh ID 86.
- **ID 1108** bị người qua lại che ở CAM01 và nhóm đứng trước che ở CAM06. Tại tick 1840 và 1850, điểm gần nhất sau hợp nhất cách lần lượt 1,461 và 1,142 m. CAM02 và CAM03 vẫn thấy chân ở các mốc này.
- Đã xem bốn góc đồng bộ ở cả 33 mốc. CAM03 lấy khung nguồn bằng tick cộng 2. Khi ghép riêng mỗi camera với mọi nhãn hợp lệ trong polygon của nó, CAM02 khớp 40/40 trước hiệu chỉnh, CAM03 khớp 36/40 và CAM01, CAM06 đều 0/40. Đây là bằng chứng về vị trí, chưa xác nhận danh tính bằng Re-ID. Quy tắc hiện tại chỉ điều chỉnh điểm sẵn có ở ô CAM01, chỉ cho phép bù mới ở ô CAM06.

Trong 33 mốc này, tổng toàn sân thấp hơn nhãn ở 24 mốc, bằng ở 3 và cao hơn ở 6. MAE là 2,33 người/mốc. Đây là tập chọn theo lỗi, không dùng thay MAE toàn tập. Các sai số của người khác có thể bù trừ lẫn nhau.

## Kiểm tra độ dịch CAM02

Chỉ đặt độ dịch về (0, 0) trong lần đối chứng. Không sửa nhãn, checkpoint, timeline, ngưỡng ghép hay cấu hình sử dụng.

| Trên 200 mốc kiểm tra | Hiện tại | Tắt độ dịch |
|---|---:|---:|
| Khớp vùng giao | 182/284 | 163/284 |
| Chưa khớp vùng giao | 102 | 121 |
| Số quan sát trùng ước tính toàn sân | 26 | 28 |
| F1 vị trí toàn sân | 80,38% | 79,80% |
| MAE đếm người toàn sân | 1,680 | 1,665 |

Tắt độ dịch tìm lại 5 lượt của ID 86 và 1 lượt của ID 1108, giảm nhẹ MAE. Tuy nhiên số lượt bỏ sót trong vùng giao tăng ròng 19. Giữ bản đã kiểm tra để tránh chỉnh theo hai ID. Hướng thử nghiệm sau là đối chiếu CAM02 và CAM03 tại các ô CAM01 bị che, dùng đoạn khác có nhãn để quyết định.

## Phạm vi chuyển sang GD4.4

- Đã có bản đồ phân công, phép đo trùng và báo cáo sai số. Cả 20.983 tick tracking GD4.2 có thứ tự liên tục, không lặp. Tổng các cột nguồn bằng tổng sau hợp nhất trên 20.982 tick đủ nguồn. Tick 8378 thiếu CAM07 nên giữ tổng trống. Hai lượt worker 7 camera đều đủ 240 tick. Phiên dài dùng tracking đã lưu, chưa có nhãn vị trí cho toàn phiên.
- **Tách nguồn khỏi vùng.** Trong 3.444 điểm đã giữ ở 200 mốc kiểm tra, 84 điểm có nguồn khác camera phụ trách ô sau hiệu chỉnh. Không có điểm ngoài lưới phủ. Các cột CAM01–07 của Parquet hiện đếm theo nguồn. Khi xuất chuỗi theo vùng, cần lấy tọa độ sau hợp nhất, tra ô rồi ghi vùng phụ trách riêng. Giữ camera nguồn để truy vết. Không tự chuyển số đếm theo nguồn thành số người trong zone.
- **Giữ riêng lưu lượng qua vạch.** Cả 14 vạch trong [geometry.yaml](../configs/geometry.yaml) chưa có `edge_id`. Chỉ xuất lưu lượng theo camera, vạch và chiều cho tới khi có tuyến đã xác minh. Không suy ra tuyến từ vùng chồng lấn. Nhóm tiếp tục rà mù ngoài 200 giây đầu trước khi dùng chuỗi để kết luận độ chính xác hay huấn luyện dự báo.

## Chạy lại

Dùng môi trường GD4.3. Chạy `.\.venv\Scripts\python.exe -m evaluation.review_plaza_ids` tại gốc repo. Có thể dùng `--feet artifacts/runs/gd43/feet.json` nếu lưu điểm chân theo đường dẫn gốc. Đầu ra mặc định ở `artifacts/runs/gd43_residual/review40`.

Trong CSV, `occupied` là điểm gần đã ghép người khác, `nearby` là khoảng trên 0,5 đến 1 m và `absent_1m` là ngoài 1 m. Cột `raw_matches` dùng ghép một-một riêng từng nguồn. Cột khoảng cách ghi điểm gần nhất, có thể thuộc người khác. Trong ảnh đối chiếu lưu riêng trên máy, vòng vàng là nhãn cần rà, xanh lam là điểm nguồn trong polygon và đỏ là vị trí sau hợp nhất chiếu ngược lên cùng ảnh.
