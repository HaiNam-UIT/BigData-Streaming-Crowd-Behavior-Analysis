# Chạy dự báo Plaza

Quy trình Task 5 học từ chuỗi đếm tự động. Bộ V7 dự báo số người trung bình và tổng lượt qua vạch sau 1, 3 và 5 phút. Dùng tập xác thực để chọn cấu hình. Các mốc cách nhau 10 giây nên các khoảng dự báo có thể chồng nhau. Giữ nguyên dự đoán khi [đối chiếu với nhãn tay](manual-review.md).

## Chạy lại

Thực hiện từ gốc dự án trên máy có dữ liệu GD5.1, GD5.2 và train_v1, cùng môi trường PyTorch của dự án. Mỗi lần chạy dùng một thư mục mới. Thư viện bổ sung nằm tại thư mục riêng để giữ nguyên môi trường đang dùng.

```powershell
$p = '.\.venv\Scripts\python.exe'
$run = 'artifacts/runs/task5_' + (Get-Date -Format yyyyMMdd_HHmmss)
New-Item -ItemType Directory -Path $run -ErrorAction Stop
& $p -m pip install --no-deps --only-binary=:all: --target "$run/deps" -r training/requirements-task5.txt
$env:PYTHONPATH = (Get-Location).Path + ';' + (Resolve-Path "$run/deps").Path
$env:OMP_NUM_THREADS = '1'
$env:OPENBLAS_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
& $p -B -m evaluation.task5_forecast $run
& $p -B -m evaluation.task5_verify $run
& $p -B -m pytest -q tests/test_task5_forecast.py tests/test_task5_outputs.py tests/test_gd51.py tests/test_gd52.py
```

Thư mục `results` có bảng dự báo, MAE/RMSE, tham số ARIMA và mô hình LightGBM. Mỗi thư mục `v7_*m` chứa thêm trọng số GRU và lịch sử xác thực của khoảng tương ứng. `selection.json` giữ toàn bộ điểm xác thực của các cấu hình thành phần và trọng số đã chọn.

[Xem trên dashboard Task 5](task5-dashboard.md).
