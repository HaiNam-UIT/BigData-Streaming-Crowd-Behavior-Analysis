# GD4.3 · Phân tích 136 lượt chưa khớp và hiệu chỉnh điểm chân

Ngày 15/12/2026 · [Từng lượt](gd4-3-misses.csv) · [Số liệu](gd4-3-residual.json) · [Bản trước](gd4-3-recovery.md) · [Thuật toán](../spatial/recovery.py)

**Trong vùng giao CAM02–CAM06, số lượt chưa khớp giảm từ 136 xuống 102, tương đương 25%.** Bản mới tìm lại 35 lượt cũ và mất 1 lượt từng khớp. Mỗi lượt là một người ở một thời điểm. Một người có thể xuất hiện nhiều lần. Sai lệch vị trí trên 0,5 m cũng có thể làm mất khớp dù số người đã đúng.

## Phân tích nhóm ưu tiên

Tại mỗi tick, ghép một-một các điểm đã giữ trên toàn sân với nhãn WILDTRACK. Sau đó lọc các nhãn thuộc cả hai polygon có hộp hợp lệ ở cả hai camera. Trong 136 lượt thiếu, 102 lượt chỉ có CAM02 ở gần, 2 lượt có cả hai camera ở gần và 32 lượt không có điểm gần ở hai camera. Khoảng cách dùng tọa độ CAM02 sau hiệu chỉnh và tọa độ CAM06 gốc. Điểm gần chưa đủ xác nhận cùng người.

Bảng sau ghi điều kiện đầu tiên chặn điểm CAM02 gần nhất theo thuật toán cũ. Cột khớp lại tính trên kết quả ghép toàn sân sau sửa. Một nhãn có thể được tìm lại bởi một dự đoán khác.

| Nhóm 102 lượt chỉ CAM02 ở gần | Ban đầu | Khớp lại | Còn thiếu |
|---|---:|---:|---:|
| Ô do CAM01 phụ trách | 50 | 7 | 43 |
| Cách điểm đã giữ dưới 0,85 m | 21 | 13 | 8 |
| CAM02 đã giữ điểm gốc | 12 | 9 | 3 |
| Gần một điểm khác vừa bổ sung | 7 | 1 | 6 |
| Dịch quá 1 m so với lần quan sát trước | 7 | 4 | 3 |
| Sau hiệu chỉnh ra ngoài vùng được phép bù | 5 | 0 | 5 |
| **Tổng** | **102** | **34** | **68** |

Hai camera cùng ở gần tìm lại 1/2. Nhóm 32 lượt không có điểm gần vẫn thiếu cả 32. Tại tick 1400, ID tham chiếu 68 từng khớp qua CAM01. Sau ghép, khoảng cách tăng từ 0,298 lên 0,558 m, vượt bán kính chấm. Ảnh CAM02 có người đứng trước che vị trí tương ứng. Không thay ngưỡng chấm. Tổng mới gồm 68 lượt chỉ CAM02 ở gần, 1 lượt có cả hai ở gần và 33 lượt không có điểm gần. Hai ID tham chiếu 86 và 1108 chiếm 40 lượt chưa khớp, cần rà riêng nhóm đứng gần ranh giới CAM01.

## Thay đổi thuật toán

- Giữ nguyên timeline, homography, phân công ô 5 cm và độ dịch cục bộ CAM02 (+0,2424 m, −0,4058 m) tính từ 533 cặp ở 200 mốc đầu.
- Nếu CAM02 đã giữ một điểm và tọa độ hiệu chỉnh rơi vào vùng giao, dịch 70% độ lệch khi cách các nguồn khác trên 0,85 m. Không thêm người.
- Với các ô chung do CAM01 hoặc CAM06 phụ trách, ghép một-một CAM02 với camera phụ trách trong 0,8 m. Dịch điểm đã giữ 65% về phía điểm CAM02 hiệu chỉnh khi vị trí đề xuất cách các nguồn khác trên 0,65 m. Mỗi điểm CAM02 đã ghép đều bị loại khỏi danh sách bổ sung.
- Chỉ bù mới ở ô thuộc CAM06 khi cả điểm gốc và điểm hiệu chỉnh thuộc vùng giao. Yêu cầu một điểm CAM02 ở 5 tick trước trong 1,2 m, cách các điểm đã giữ ít nhất 0,70 m và cách điểm vừa bù ít nhất 0,55 m. Giữ tổng trống khi thiếu nguồn.
- Không chỉnh trọng số V7, Ground Truth hay sự kiện qua vạch. Chỉ dùng vị trí và lịch sử ngắn, chưa xác lập Global ID.

## Đánh giá lại trên 7 camera

Chạy lại V7 trên GPU, 400 mốc × 7 camera. Dữ liệu điểm chân trùng mã băm với lần trước. Chọn ngưỡng trên 200 mốc đầu. So sánh trên 200 mốc sau, tick 1000–1995 cách nhau 5 tick. Đây là tập đã dùng để tìm lỗi, nên cần phiên độc lập để kiểm chứng khả năng tổng quát hóa.

| Chỉ số ở 0,5 m | Trước | Sau |
|---|---:|---:|
| Lượt khớp vùng giao | 148/284 | 182/284 |
| Recall vùng giao | 52,11% | 64,08% |
| Quan sát trùng ước tính ở vùng giao | 3 | 2 |
| Lượt khớp toàn sân | 2.786/3.570 | 2.819/3.570 |
| Precision toàn sân | 81,13% | 81,85% |
| Recall toàn sân | 78,04% | 78,96% |
| F1 toàn sân | 79,56% | 80,38% |
| Quan sát trùng ước tính toàn sân | 27 | 26 |
| MAE số người mỗi thời điểm | 1,730 | 1,680 |

Ngoài nhóm nhãn chung, có 1 lượt khớp mới và 2 lượt mất khớp. Sai số đếm toàn sân giảm ở 10 mốc và giữ nguyên ở 190 mốc. Với bán kính 1 m, vùng giao khớp 199 → 209, số quan sát trùng ước tính toàn sân giảm từ 54 xuống 53. Ở tập hiệu chỉnh, số trùng ước tính tại 1 m tăng từ 156 lên 161, cần theo dõi khi đổi cảnh.

| Nguồn | Số điểm giữ trước → sau | Khớp nhãn riêng ở 0,5 m trước → sau |
|---|---:|---:|
| CAM01 | 569 → 569 | 426 → 432 |
| CAM02 | 566 → 576 | 448 → 465 |
| CAM03 | 179 → 179 | 99 → 99 |
| CAM04 | 236 → 236 | 126 → 126 |
| CAM05 | 15 → 15 | 11 → 11 |
| CAM06 | 262 → 262 | 149 → 159 |
| CAM07 | 1.607 → 1.607 | 1.523 → 1.523 |

Mỗi camera có tập tham chiếu riêng, không cộng cột khớp theo nguồn để tính tổng. Hai lượt phát lại đầu ra worker V7 7 camera cùng tăng từ 4.314 lên 4.320 quan sát trên 240 tick, trùng nhau từng tick. Với tracking GD4.2 đã lưu trong 34 phút 58,3 giây, tổng tăng từ 162.525 lên 163.074. Tick 8378 thiếu CAM07 vẫn trống. Chưa có nhãn cả phiên để đánh giá 549 quan sát tăng ròng. Đây là kiểm tra ngoại tuyến, chưa đo lại pipeline streaming hay chạy V7 suốt 35 phút.

## Chạy lại

Dùng môi trường GD4.3 và trọng số V7. Bỏ hai tùy chọn cuối của lệnh đánh giá nếu chỉ chấm 400 mốc WILDTRACK.

```powershell
$p = '.\.venv\Scripts\python.exe'
$env:PYTHONPATH = (Resolve-Path .venv/gpu_run).Path + ';' + (Get-Location).Path
& $p -m evaluation.plaza_footpoints
$files = (Get-ChildItem 'artifacts/runs/plaza_followup/bench/*/gd3bench-full-7-*/worker/frames.jsonl').FullName
& $p -m evaluation.check_recovery --gd42 artifacts/runs/gd42 --worker $files
& $p -m pytest tests/test_recovery.py tests/test_ownership.py -q
```

Thư mục `artifacts/runs/gd43_residual` chứa `misses.csv` cho 136 nhãn cũ, `losses.csv` cho nhãn mất khớp mới, `report.json` và các tệp Parquet. Trong JSON, `test.0.5.before` là phân công ô nguyên thủy, `vs_previous.previous_at_05m` là bản bù cũ và `test.0.5.after` là bản mới. Dùng `--baseline` để tái hiện bản bù cũ.
