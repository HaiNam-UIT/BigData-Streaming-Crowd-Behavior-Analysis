# GD4.3 · Bù điểm chân ở vùng giao CAM02–CAM06

Đây là bản bù đầu tiên. [Bản hiệu chỉnh tiếp theo](gd4-3-residual.md) đối chiếu lại 136 lượt còn thiếu.

Ngày 15/12/2026 · [Mốc so sánh](gd4-3.md) · [Quy tắc](../spatial/recovery.py) · [Đánh giá](../evaluation/check_recovery.py) · [Kết quả chi tiết](gd4-3-recovery.json)

**Số lượt bỏ sót ở vùng giao giảm từ 192 xuống 136 trên 284 lượt người theo thời điểm.** Đây là mức giảm 29,17% so với trước. Một người xuất hiện ở nhiều mốc được tính nhiều lần. Kết quả đo ngoại tuyến trên phiên Plaza, chưa có Global ID hay bước hợp nhất trong Spark.

## Cách xử lý

CAM06 phụ trách phần lớn vùng giao. Khi một nhóm đứng trước CAM06 che người đi phía sau, CAM02 có thể vẫn nhìn thấy chân. Quy tắc cũ bỏ tất cả quan sát từ camera phụ. Bản mới giữ nguyên các điểm cũ, chỉ cho phép CAM02 bổ sung vào phần giao thuộc CAM06.

1. Kiểm tra đủ bảy nguồn cùng tick. Thiếu nguồn thì để trống tổng. Giữ nguyên timeline, polygon và homography.
2. Dùng 200 mốc đầu để ước lượng sai lệch cục bộ từ 533 cặp vị trí CAM02 và nhãn chung, ghép một-một trong 1 m. Cộng trung vị sai lệch (+0,2424 m, −0,4058 m) vào các điểm ứng viên. Trước và sau hiệu chỉnh, điểm phải cùng nằm trong vùng giao do CAM06 phụ trách. Các ô do CAM01 phụ trách được giữ nguyên.
3. Cần một quan sát CAM02 cách tối đa 1 m ở 5 tick trước, tức 0,5 giây. Mỗi quan sát cũ chỉ hỗ trợ một lần. Xét điểm cách xa các điểm đã giữ nhất trước. Loại ứng viên cách bất kỳ điểm đã giữ nào dưới 0,85 m hoặc cách điểm vừa bù dưới 0,70 m.
4. Ghi điểm bổ sung theo camera nguồn CAM02. Không sửa sự kiện qua vạch, nhãn GD1 hoặc số quan sát gốc của CAM06. Chỉ dùng lịch sử trước thời điểm hiện tại. Khoảng cách gần nhau không xác nhận hai quan sát cùng danh tính.

Sai lệch được đo ở phiên và khung giờ cụ thể. Không áp dụng tự động cho camera hoặc phiên khác. Chọn ngưỡng trên phần hiệu chỉnh, khởi tạo lại lịch sử ở đầu phần kiểm tra.

## Kết quả kiểm tra độc lập theo thời gian

Chạy lại V7 trên GPU cho 400 mốc × 7 camera, từ tick 0 đến 1995, bước 5. Tệp điểm chân mới trùng SHA-256 với lần GD4.3. Chọn tham số trên 200 mốc đầu và đo trên 200 mốc sau, từ tick 1000 đến 1995. Đây là cùng phiên và cùng tập đánh giá GD4.3. Nhãn vị trí WILDTRACK tách biệt với việc nhóm xác nhận nhãn qua vạch.

Ghép một-một trên toàn quảng trường trước, sau đó lấy các nhãn có mặt trong cả hai polygon và có hộp hợp lệ ở cả hai camera. Cách này ngăn một dự đoán được ghi công cho hai người. Ước lượng trùng bằng cách ghép thêm từng nguồn riêng với cùng tập nhãn như GD4.3.

| Chỉ số tại 0,5 m | Trước | Sau |
|---|---:|---:|
| Lượt khớp ở vùng giao | 92/284 | 148/284 |
| Recall vùng giao | 32,39% | 52,11% |
| Quan sát trùng ước tính ở vùng giao | 3 | 3 |
| Lượt khớp toàn sân | 2.729/3.570 | 2.786/3.570 |
| Precision toàn sân | 80,91% | 81,13% |
| Recall toàn sân | 76,44% | 78,04% |
| F1 toàn sân | 78,61% | 79,56% |
| Quan sát trùng ước tính toàn sân | 27 | 27 |
| MAE số người mỗi mốc | 1,835 | 1,730 |

Trong 61 điểm bổ sung, 56 khớp nhãn chung, 1 khớp nhãn ngoài nhóm chung và 4 chưa khớp ở 0,5 m. Sai số đếm giảm ở 32 mốc, tăng ở 17 mốc và giữ nguyên ở 151 mốc. Ở bán kính 1 m, số khớp vùng giao tăng từ 140 lên 199, số trùng ước tính toàn sân giữ ở 54.

| Nguồn | Quan sát sau phân công trước → sau | Khớp với nhãn riêng của camera trước → sau |
|---|---:|---:|
| CAM01 | 569 → 569 | 426 → 426 |
| CAM02 | 505 → 566 | 392 → 448 |
| CAM03 | 179 → 179 | 99 → 99 |
| CAM04 | 236 → 236 | 126 → 126 |
| CAM05 | 15 → 15 | 11 → 11 |
| CAM06 | 262 → 262 | 149 → 149 |
| CAM07 | 1.607 → 1.607 | 1.523 → 1.523 |

Các cột khớp theo nguồn dùng tập nhãn riêng của từng camera. Không cộng cột này để suy ra số người trên sân.

## Giới hạn và các đoạn đã xem

- Ở 136 lượt còn thiếu, 102 lượt có điểm CAM02 đã hiệu chỉnh cách nhãn tối đa 0,5 m, 2 lượt có điểm gần ở cả hai camera, 32 lượt không có điểm gần ở cả hai. Điểm gần có thể thuộc người khác. Cần kiểm tra riêng các nhóm đi sát nhau trước khi nới ngưỡng.
- Đã xem hai góc tại tick 1020, 1095, 1315, 1720, 1735, 1935 và các khung trước/sau 0,4 giây. Ở 1095 cả hai góc đều bị che. Các điểm chưa khớp ở 1315, 1720 và 1735 cách nhãn gần nhất khoảng 0,53–0,59 m. Giữ nguyên bán kính chấm ban đầu.
- Phát lại hai đầu ra V7 + ByteTrack của benchmark 7 camera, mỗi lượt 240 tick. Cả hai cùng tăng từ 4.215 lên 4.314 quan sát và khớp nhau từng tick.
- Áp dụng lên tracking GD4.2 đã lưu của 34 phút 58,3 giây. Tổng trên các tick đủ nguồn tăng từ 158.505 lên 162.525, thay đổi 2.952 tick. Tick 8378 vẫn để trống do thiếu CAM07. Đã xem thêm các mốc 3502, 6436, 10046, 13020, 17420, 19584. Chưa có nhãn vị trí cho toàn phiên để khẳng định bao nhiêu trong 4.020 điểm bổ sung là đúng. Chưa chạy lại detector V7 suốt 35 phút hoặc đo lại tốc độ streaming.

## Chạy lại từ thư mục gốc

Dùng môi trường và dữ liệu [GD4.3](gd4-3.md). Lệnh đầu tạo lại tọa độ nếu cần. Bỏ hai tùy chọn cuối của lệnh đánh giá khi chỉ đo trên 400 mốc có nhãn.

```powershell
$p = '.\.venv\Scripts\python.exe'
$env:PYTHONPATH = (Resolve-Path .venv/gpu_run).Path + ';' + (Get-Location).Path
& $p -m evaluation.plaza_footpoints
$files = (Get-ChildItem 'artifacts/runs/plaza_followup/bench/*/gd3bench-full-7-*/worker/frames.jsonl').FullName
& $p -m evaluation.check_recovery --baseline --gd42 artifacts/runs/gd42 --worker $files
& $p -m pytest tests/test_ownership.py tests/test_recovery.py -q
```

Kết quả nằm ở `artifacts/runs/gd43_recovery`. Hai CSV ghi các điểm bổ sung riêng từng tập, `report.json` chứa tham số và số đo. Các tệp Parquet chứa tổng trước, số bù và tổng sau theo tick. Dùng `--feet` để chấm một tệp điểm chân khác cùng checkpoint và tập mốc.
