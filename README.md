# SmartGarden & GreenLight-Gym2 (`dataS_NC`)

Hệ thống mô phỏng, kỹ thuật đặc trưng nhân quả, mô hình hóa dự báo/ra quyết định điều khiển thiết bị ngoại vi nhà kính trên dữ liệu khí tượng Nha Trang (2018–2025) và ứng dụng web giám sát [smartgarden-monitoring/](smartgarden-monitoring/).

## Cấu trúc thư mục

```text
dataS_NC/
├── AGENTS.md                        # Quy tắc học thuật, báo cáo, biểu đồ và kiểm chứng dữ liệu
├── README.md                        # Tài liệu tổng quan dự án
├── dataset/
│   ├── raw/                         # Dữ liệu thời tiết gốc Open-Meteo Nha Trang (2018–2025)
│   ├── weather_greenlight/          # Dữ liệu thời tiết 5 phút định dạng GreenLight-Gym2
│   ├── base_splits/                 # Bộ dữ liệu tầng E1 (24 cột, train/val/test CSV & Parquet)
│   ├── base_domain_splits/          # Bộ dữ liệu tầng E2 (43 cột = E1 + 19 đặc trưng nhân quả)
│   ├── DATA_DICTIONARY.csv          # Từ điển dữ liệu đầy đủ 43 cột
│   └── manifest_sha256.json         # Bảng băm kiểm chứng toàn vẹn dữ liệu & mã nguồn
├── scripts/                         # Mã nguồn pipeline sinh, kiểm chứng và trực quan hóa dữ liệu
├── artifacts/
│   └── dataset/                     # Bảng thống kê CSV và 5 biểu đồ minh họa 200 DPI
├── docs/
│   ├── reports/                     # Báo cáo kết quả sau mỗi task
│   ├── plans/                       # Kế hoạch triển khai
│   └── candidates_content_report/   # Bản nháp chờ duyệt trước khi cập nhật báo cáo chính
├── tests/                           # Kiểm thử tự động cho pipeline
└── smartgarden-monitoring/          # Ứng dụng web giám sát FastAPI + Next.js
```

## Các lệnh chính

```bash
# Kiểm chứng toàn vẹn dữ liệu (không phụ thuộc numpy/pandas)
.venv/bin/python scripts/verify_dataset.py

# Chạy kiểm thử đơn vị
PYTHONPATH=. .venv/bin/python -m unittest discover -s tests -v

# Sinh lại thống kê và biểu đồ
MPLCONFIGDIR=/tmp/matplotlib PYTHONPATH=. .venv/bin/python scripts/generate_figures.py
```
