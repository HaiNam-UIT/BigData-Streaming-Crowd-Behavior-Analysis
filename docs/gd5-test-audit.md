# GD5.3 và GD5.4 · Rà ba đoạn kiểm thử và chấm lại

**Đánh giá lịch sử trước Task 34 bằng nhãn tự động.** Hai lượt rà bằng mô hình gồm một lượt rà video và một lượt kiểm tra lại ba đoạn khó. Xem [quyết định riêng cho 8 cửa sổ](gd5-test-review.csv). Giữ nguyên bảng rà đầu tiên và dữ liệu gốc. Xem [Task 34](manual-review.md) để đối chiếu với số đếm tay. Chưa có hai người phân xử độc lập. Đoạn và cửa sổ được tính từ mốc đầu đến trước mốc cuối, 10 tick mỗi giây.

## Kiểm tra hình ảnh

Đọc video gốc 1920 × 1080, xem ảnh cách quãng trong phần lịch sử và các khung liền kề tại biên. Đối chiếu mặt nạ Dot với biên tính lại từ lưới vùng GD4.4. Dùng vùng phụ trách sau khử chồng lấn. Frame nguồn bằng tick chung cộng 0 ở CAM01 và CAM05, cộng 3 ở CAM04, cộng 11 ở CAM07 trong khoảng rà. Các số đếm dưới đây là ước lượng từ hình, không dùng đầu ra của hai phương pháp làm nhãn.

| Mẫu | Kết luận sơ bộ | Căn cứ |
|---|---|---|
| CAM05_20700 | Chưa rõ 34:30–34:40. Không tăng ở 34:40–34:50. | Giày nâu phần lớn nằm trong vùng. Giày trắng sát biên dưới, nhất là tick 20715–20719. Lịch sử có người ở đầu và cuối phút. Khi mức cũ dương, một người trong trọn 100 tick vẫn chưa đủ mức tăng 1 người. Vài tick của người thứ hai có thể đổi kết luận. |
| CAM07_17700 | Hai cửa sổ đầu không tăng. Chưa rõ 29:50–30:00. | Nhóm ba người đi ra sớm rồi chủ yếu chỉ có người đi ngang. Ở cửa sổ cuối, ước lượng 2,98 người so với khoảng 0,94 người trước đó. Mức tăng khoảng 2,04 sát ngưỡng 0,04 × 51,27 = 2,0508 người. Chênh hai lượt người × khung hình có thể đảo kết luận. |
| CAM07_18000 | Đề xuất không có ngược dòng trong cả ba cửa sổ 30:00–30:30. | Kiểm tra vạch vàng và chiếu phần đầu vạch sang CAM01, CAM04. Có lượt sang trái quanh 17730–17780, 17920, 17955 và 18055, xen các lượt sang phải ở 17810–17850 và hai cặp ở 17935–17965. Hai người sang trái gần 18210 và 18220 là có thật. Rà lại dòng trước mỗi cửa sổ cho thấy hai chiều đan xen, không thấy một chiều đạt 75%. Độ tin cậy vừa vì một số chân vẫn khuất. |

Ước lượng CAM07 ở tick 17900–18000 gồm một người rời ở khoảng 17915, hai người vào khoảng 17910 và 17911 rồi ra khoảng 17987 và 17981, hai người vào khoảng 17931 và 17933 còn ở lại cuối cửa sổ. Tổng khoảng 298 lượt người × khung hình. Mức lịch sử ước tính khoảng 564/600. Các mốc này chưa đủ chính xác để làm tròn rồi gán nhãn âm.

## Benchmark chung

Chấm sự hiện diện của **bất kỳ** sự kiện nào trong cửa sổ 10 giây. Dùng trạng thái luật đang hoạt động và cờ Isolation Forest, kết hợp bằng phép OR. Một cửa sổ có nhiều sự kiện chỉ tính một lần. Chấm theo cửa sổ nên một nhóm đứng lâu có thể tạo nhiều mẫu dương. Chưa đánh giá đúng loại sự kiện, số đợt độc lập hay độ trễ cảnh báo.

Có 82/84 đoạn đủ nhãn theo lần rà bổ sung. Chấm được 243/245 cửa sổ kiểm thử từ 29:00 đến trước 34:50 trên 7 camera, gồm 11 dương và 232 âm. Loại hai cửa sổ chưa rõ. Nếu chỉ dùng 82 đoạn trọn vẹn thì còn 240 cửa sổ, cùng precision, recall và F1 do ba cửa sổ chênh lệch đều là âm đúng.

| Phương pháp | TP | FP | FN | TN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| GD5.3 | 5 | 3 | 6 | 229 | 62,5% | 45,5% | 52,6% |
| GD5.4 | 7 | 3 | 4 | 229 | 70,0% | 63,6% | 66,7% |
| Kết hợp | 9 | 5 | 2 | 227 | 64,3% | 81,8% | 72,0% |

So với 237 cửa sổ trước, 6 cửa sổ được chấm thêm đều có nhãn âm sơ bộ. Isolation Forest đánh dấu CAM07 lúc 30:20–30:30 nên thêm một FP, F1 kết hợp từ 75% xuống 72%. Sự thay đổi đến từ phạm vi đánh giá. Giữ nguyên mô hình, ngưỡng và luật.

| Camera | Cửa sổ tính điểm | Dương | TP kết hợp | FP kết hợp | FN kết hợp |
|---|---:|---:|---:|---:|---:|
| CAM01 | 35 | 0 | 0 | 0 | 0 |
| CAM02 | 35 | 2 | 2 | 1 | 0 |
| CAM03 | 35 | 0 | 0 | 1 | 0 |
| CAM04 | 35 | 1 | 1 | 0 | 0 |
| CAM05 | 34 | 1 | 1 | 1 | 0 |
| CAM06 | 35 | 0 | 0 | 1 | 0 |
| CAM07 | 34 | 7 | 5 | 1 | 2 |

Cả hai FN kết hợp thuộc cùng nhóm CAM07 ở 30:40–30:50 và 31:20–31:30. Tập test nhỏ và 6/11 cửa sổ dương thuộc một nhóm kéo dài. Chưa nên suy rộng sang phiên khác.

## Ảnh hưởng của nhãn chưa chắc

Cả hai mốc chưa rõ đều chỉ được Isolation Forest đánh dấu. Bảng dưới giả định lần lượt từng khả năng trên đủ 245 cửa sổ, giữ cố định các nhãn còn lại. Đây là phân tích độ nhạy.

| Số mốc mật độ được xác nhận dương | F1 luật | F1 Isolation Forest | F1 kết hợp |
|---|---:|---:|---:|
| 0 | 52,6% | 60,9% | 66,7% |
| 1 trong 2 | 50,0% | 66,7% | 71,4% |
| 2 | 47,6% | 72,0% | 75,9% |

## Tái lập

Cần các tệp cục bộ V7, GD5.3, GD5.4 và hai CSV trong `artifacts/runs/dot_review`. Dùng thư mục đầu ra riêng cho lần chạy mới. Lệnh kiểm tra GD5.4 tính lại điểm từ mô hình đã lưu và đối chiếu với đầu ra Spark trước đó. Không khởi chạy lại cụm Spark, huấn luyện hoặc phát video qua Kafka.

```powershell
$p = '.\.venv\Scripts\python.exe'
$o = 'artifacts/runs/gd5_test_audit'
& $p -m evaluation.replay_alerts --out "$o/rules"
New-Item -ItemType Directory -Force -Path "$o/replay" | Out-Null
foreach ($item in @('forest.joblib','model.json','stream.json','inputs','predictions')) {
    if (!(Test-Path "$o/replay/$item")) {
        Copy-Item "artifacts/runs/gd54/$item" -Destination "$o/replay" -Recurse
    }
}
& $p -m evaluation.check_gd54 --out "$o/replay"
& $p -m evaluation.benchmark_gd5_review
& $p -m pytest tests/test_gd5_review.py tests/test_gd54.py tests/test_rules.py tests/test_alert_review.py -q
```

Tái tạo 1.470 dòng và 62 cảnh báo GD5.3. Tệp cửa sổ và cảnh báo giống hệt bản cố định. Cả 1.421 điểm kiểm tra khớp Spark với sai số tối đa cho phép 10⁻¹². Trên 203 nhóm 7 camera đã có đặc trưng, thời gian CPU p50/p95 cho luật là 0,142/0,239 ms và cho Isolation Forest là 12,384/17,688 ms. Các số này chỉ đo bước quyết định.

[Chi tiết từng cửa sổ](gd5-test-windows.csv) · [Số liệu và các kịch bản](gd5-test-metrics.json) · [Mã chấm riêng](../evaluation/benchmark_gd5_review.py). Công cụ chấm chính thức vẫn yêu cầu bộ nhãn đã phân xử. Không đưa COUNT_UNCERTAIN vào phép so sánh này.
