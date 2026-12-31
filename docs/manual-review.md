# Đếm tay và đối chiếu cảnh báo Plaza

## Chấm lại từ gói minh chứng

Giải nén gói minh chứng vào thư mục riêng. Từ thư mục gốc dự án, thay đường dẫn đầu vào bên dưới bằng thư mục `inputs` đã giải nén. Chọn một đường dẫn đầu ra chưa tồn tại. Chỉ cần Python 3.11 trở lên, không cần video, GPU hoặc dịch vụ phát luồng.

```powershell
python -B -m evaluation.rescore_manual .\minh_chung\inputs .\nhan_goc --reference recorded
python -B -m evaluation.rescore_manual .\minh_chung\inputs .\doi_chieu_quy_tac --reference rules
```

- `inputs/labels` chứa 7 CSV đếm người và 7 CSV cảnh báo. Giữ nguyên các tệp `cameras.csv`, `predictions.csv`, `selected.csv` và `alert_flags.csv` khi so sánh hai lượt gán.
- Trong `33_validation_vs_manual.csv`, dùng các hàng `selected_on_validation` để đánh giá cấu hình chọn trước. Các khoảng 1, 3 và 5 phút có thể chồng lấn. Số người là trung bình trong vùng, lưu lượng là tổng hai hướng qua vạch.
- Chế độ mặc định `recorded` chấm trực tiếp nhãn đã ghi. Trong `34_consistency.csv`, lọc cột `review` khác rỗng để tìm đoạn cần xem lại. Khi có ít nhất một mục Có, đoạn đó được tính dương. Nếu còn Chưa rõ và không có mục Có thì bỏ qua đoạn đó khi chấm.
- Chế độ `rules` tái tạo sáu bảng của gói nộp ngày 31/12. Chương trình tính tăng mật độ và ngược dòng từ số đếm tay, kiểm tra số khung có ít nhất ba người ở hai đoạn liên tiếp và giữ nhận định vị trí của người gán khi đủ số khung. Chế độ này yêu cầu tất cả mục đã có đáp án Có hoặc Không.

### Phạm vi đối chiếu cảnh báo

Cả hai chế độ dùng cùng dự đoán đã lưu và giữ nguyên 14 CSV đầu vào. Trong `34_alert_scores.csv`, lọc `camera_id=ALL` và `method=union` để đối chiếu kết quả kết hợp trên dữ liệu nhóm.

| Tham chiếu | Đoạn dương | Đoạn khớp dương | F1 |
|---|---:|---:|---:|
| `as_recorded` | 95/245 | 14 | 25,23% |
| `rule_normalized_not_independent` | 21/245 | 13 | 70,27% |

Hai tham chiếu khác nhau ở 119 lựa chọn trên 90 đoạn. Bảng thứ hai dùng chung tiêu chí với bộ cảnh báo nên chỉ phục vụ đối chiếu nội bộ. Chênh lệch F1 không chứng minh mô hình đã cải thiện. Phần `excluding_flagged` chỉ dùng khảo sát độ nhạy vì việc lọc bỏ 90 đoạn cũng loại 86/95 đoạn dương đã ghi.

### Kiểm tra các bất đồng của Task 34

Bộ nộp có bảng `06_CANH_BAO/36/doi_chieu_90.csv`. Nhóm tính lại tín hiệu từ quỹ đạo YOLO11n và các lượt qua đoạn vàng trên 245 đoạn, sau đó mới ghép với hai bảng tham chiếu. Phép đo dùng cùng video, vùng và ngưỡng cảnh báo. Mô hình không thay thế người xác minh độc lập.

| Loại bất đồng | Số mục | YOLO11n khớp quy tắc từ số đếm tay | YOLO11n khớp nhãn gốc |
|---|---:|---:|---:|
| Tăng mật độ | 80 | 80 | 0 |
| Tụ tập | 31 | 31 | 0 |
| Ngược dòng | 8 | 3 | 5 |

Ở CAM07 từ 32:40 đến 32:50, cả Nam và Nguyên trong Task 1 đều ghi một lượt ngược qua vạch vàng. Task 33 ghi hai lượt, YOLO11n ghi 0. Ngưỡng ngược dòng cần ít nhất hai lượt ngược. Xem quyết định rà có hỗ trợ và độ chắc chắn trong `06_CANH_BAO/36/ra_soat_5.csv`. Muốn đánh giá độc lập, người kiểm tra mới cần xem video trước khi thấy các câu trả lời hoặc dự đoán.

### H trên các đoạn ngoài 21 clip

Đối chiếu dự đoán H đã lưu ngày 29/12 với số lượt Task 33 ghi ngày 30/12. Trong 420 đoạn, bỏ trên cả bảy camera mọi khoảng trùng bất kỳ clip một phút nào của Task 1 cùng 10 giây trước và sau clip. Chỉ tính hai chiều trên đoạn vàng theo thời điểm qua vạch.

Trong 308 đoạn còn lại của `session_001`, H ghi 283 lượt so với 360 lượt đếm tay. MAE là 0,354 lượt mỗi đoạn 10 giây. Tổng lượt khớp ở 233/308 đoạn, riêng các đoạn có lượt đếm tay khớp 91/159. CAM07 có MAE cao nhất với 1,023 lượt mỗi đoạn. Kết quả này đo sai số tổng lượt trong cùng phiên. Để kiểm tra khả năng tổng quát hóa và tính F1 từng lượt cần phiên quay khác có nhãn thời điểm và hướng qua vạch.

<a id="kiem-tra-bo-nop"></a>

## Kiểm tra bộ nộp ngày 31/12/2026

Tải cả thư mục `SE363_NHOM19` từ Drive của nhóm. Dùng Python 3.11 có `venv` tại gốc repo. Thay đường dẫn trong lệnh sau bằng tên ZIP do Drive tạo hoặc đường dẫn thư mục `SE363_NHOM19` đã giải nén. Giữ nguyên ZIP con trong `05_DU_BAO`.

```powershell
python -B -m evaluation.verify_submission "D:\Downloads\SE363_NHOM19.zip"
```

Lệnh kiểm tra 195 tệp theo phiên bản đã chốt, đối chiếu bốn bảng với GitHub rồi chạy Task 42 trong thư mục tạm. Chỉ các tệp thuộc hai danh sách SHA-256 và hai tệp kiểm tra đi kèm được sao chép. Tệp bổ sung của nhóm, kể cả kết quả Flink mới, nằm ngoài phạm vi này. Lệnh không ghi vào thư mục nộp. Nếu mã băm lệch, kiểm tra tên, phiên bản và nội dung tệp trước khi chạy lại.

**Task 39.** [Bảng theo đoạn 10 giây](evidence/39_diem_10_giay.csv) dùng cùng 245 đoạn từ 29:00 đến 34:50 trên 7 camera. Cờ kết hợp giữ nguyên 16 đoạn có báo. F1 là 25,23% theo nhãn gốc, 70,27% sau chuẩn hóa và 76,47% sau rà 5 đoạn bằng công cụ. Ba lựa chọn ngược dòng thay đổi so với bảng chuẩn hóa. Chênh lệch điểm do thay đổi tham chiếu. Chưa có người thứ hai xác minh độc lập 5 đoạn. Mở `06_CANH_BAO/39_40_Canh_bao` trên Drive để xem các bảng chi tiết và mã tính.

**Task 40.** [Bảng theo đợt](evidence/40_diem_theo_dot.csv) gộp các khoảng dương liên tiếp theo camera. Sáu đoạn tụ tập của CAM07 từ 30:30 đến 31:30 tạo một đợt. Cộng thêm 7 đợt tăng mật độ và 5 đợt ngược dòng được 13 đợt. Ghép một đối một theo khoảng thời gian giao nhau, không ghép hai khoảng chỉ chạm đầu mút. Cảnh báo kết hợp khớp 10 đợt, thừa 2 lần (gồm 1 lần trùng) và bỏ sót 3 đợt. F1 là 80,00%. [Đổi ngưỡng IoU thời gian lên 0,5](evidence/40_kiem_tra_nguong.csv) vẫn cho kết quả đó. Điểm theo đợt và điểm theo đoạn dùng đơn vị chấm khác nhau.

**Task 42.** Kết quả mong đợi là `PASS 14 checks`. [Bảng 14 nhóm kiểm tra](evidence/42_ket_qua.csv) phân biệt số liệu được tính lại với số liệu đối soát từ nhật ký. Có thể chạy riêng công cụ trong `07_MO_HINH_VA_MA_KIEM_TRA/42_Kiem_tra_bo_nop`. Các bước này không huấn luyện, phát video hay đo hiệu năng trực tiếp. Xem [hướng dẫn bàn giao Flink](flink-handoff.md) để chạy thử với dữ liệu mới.

## Gán và rà soát trên máy có video

Dùng môi trường Python của dự án với NumPy, OpenCV và PyYAML. Đặt đủ 7 video theo `producer/video_sources.yaml`. Ứng dụng dùng vùng sở hữu trên mặt đất và vạch lưu lượng từ cấu hình của dự án, chỉ chạy trên máy cục bộ. Mỗi phiên lưu riêng trong `artifacts/runs/manual_<tên phiên>`.

```powershell
python -B -m annotation.plaza_review.server --session v1 --open
```

1. Nhập tên người gán. Với Task 33, ghi số người trong viền xanh ở khung đầu và những lần thay đổi. Nhấn F hoặc R cho từng lượt qua vạch vàng theo hoặc ngược mũi tên. Mỗi camera có 60 đoạn từ 24:50 đến 34:50.
2. Với Task 34, xem lại video và 60 giây trước khi chọn Có, Không hoặc Chưa rõ cho từng loại cảnh báo. Mỗi camera có 35 đoạn từ 29:00 đến 34:50.
3. Khi đủ 665 đoạn, xuất 14 CSV. Dùng đúng tên người gán và một tên phiên mới để tạo bản sao rà soát. Lệnh sau chỉ cần chạy một lần. Nếu không có đoạn cần rà, ứng dụng sẽ dừng trước khi tạo phiên mới.

```powershell
python -B -m annotation.plaza_review.server --session v2 --review-from v1 --reviewer "Ten nguoi gan" --port 8751 --open
```

Ứng dụng hiển thị câu trả lời cũ bên cạnh mục cần xác nhận. Xem video, ghi lý do và xác nhận từng đoạn. Nếu thay đổi số đếm, các cảnh báo phụ thuộc có thể cần xác nhận lại. Để mở lại bản sao, chạy lệnh sau.

```powershell
python -B -m annotation.plaza_review.server --session v2 --port 8751 --open
```

Sau khi xuất đủ 14 CSV lần nữa, sao chép thư mục `inputs` thành một bản mới. Đặt đúng 14 tệp vừa xuất trong thư mục `labels` của bản mới và chấm vào một thư mục kết quả khác. Giữ cả hai phiên để đối chiếu.
