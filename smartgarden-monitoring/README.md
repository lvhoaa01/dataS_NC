# Hệ thống giám sát SmartGarden

Ứng dụng web chạy local để giám sát năm thông số môi trường, theo dõi ảnh camera,
xem lịch sử, nhận dự báo ngắn hạn và quản lý trạng thái thiết bị. Giao diện được
xây dựng bằng Next.js 15; máy chủ dùng FastAPI, SQLAlchemy và SQLite. Ranh giới
REST API cho phép thay nguồn dữ liệu khởi tạo bằng Raspberry Pi mà không phải
viết lại giao diện.

> Phạm vi hiện tại: ứng dụng chưa kết nối phần cứng hoàn chỉnh. Dữ liệu khởi tạo
> chỉ phục vụ kiểm tra chức năng phần mềm, không phải số đo thực nghiệm của nhà
> kính. Lệnh thiết bị được lưu trong cơ sở dữ liệu nhưng chưa gửi tới GPIO/MQTT.

## 1. Kiến trúc

```text
Cảm biến + Camera → Raspberry Pi / Edge Node → HTTP hoặc MQTT
                                               ↓
                      Next.js ← REST API ← FastAPI
                                               ↓
                              SQLite + thư mục ảnh
```

Mã nguồn được chia thành:

- `backend/`: API, mô hình dữ liệu, nghiệp vụ camera, dự báo và thiết bị;
- `frontend/`: Dashboard và trang lịch sử ảnh;
- `docs/`: kiến trúc kỹ thuật và tài nguyên viết báo cáo.

## 2. Yêu cầu môi trường

- Python 3.11 trở lên;
- Node.js 20 trở lên và npm;
- Windows, Linux hoặc macOS;
- khoảng 500 MB trống sau khi cài dependency.

Phiên bản đã kiểm tra: Python 3.13, Node.js 25, npm 11.

## 3. Cài và chạy máy chủ FastAPI

Windows PowerShell:

```powershell
cd smartgarden-monitoring/backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\seed.py
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

Linux/macOS:

```bash
cd smartgarden-monitoring/backend
python3 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
./.venv/bin/python scripts/seed.py
./.venv/bin/python -m uvicorn app.main:app --reload --port 8000
```

Lệnh seed có tính lặp an toàn: nếu database đã có dữ liệu, lệnh không tạo lại
168 bản ghi cảm biến và 12 ảnh khởi tạo. Khi khởi động lần đầu, máy chủ cũng tự
khởi tạo dữ liệu nếu `AUTO_SEED=true`.

## 4. Cài và chạy giao diện Next.js

Mở terminal thứ hai:

```powershell
cd smartgarden-monitoring/frontend
Copy-Item .env.example .env.local
npm install
npm run dev
```

Trên Linux/macOS, thay `Copy-Item` bằng `cp`. Giá trị mặc định trong
`.env.example` là:

```env
NEXT_PUBLIC_API_URL=http://127.0.0.1:8000
```

## 5. URL sử dụng

- Giao diện chính: <http://localhost:3000>
- Lịch sử ảnh: <http://localhost:3000/camera>
- API docs: <http://127.0.0.1:8000/docs>
- Kiểm tra máy chủ: <http://127.0.0.1:8000/api/health>

## 6. API chính

| Phương thức | Đường dẫn | Mục đích |
|---|---|---|
| GET | `/api/health` | Kiểm tra máy chủ và database |
| GET | `/api/sensors/latest` | Lấy số liệu môi trường mới nhất |
| GET | `/api/sensors/history?hours=24` | Lấy lịch sử 1–168 giờ |
| POST | `/api/sensors` | Nhận một bản ghi từ Edge Node |
| GET | `/api/camera/latest` | Lấy ảnh camera mới nhất |
| GET | `/api/camera/history` | Lấy lịch sử ảnh, có lọc theo ngày |
| POST | `/api/camera/capture` | Tạo một lần chụp thủ công |
| POST | `/api/camera/upload` | Nhận ảnh từ Raspberry Pi |
| GET | `/api/predictions/latest` | Lấy dự báo +1 giờ và +3 giờ |
| GET | `/api/devices` | Lấy trạng thái ba thiết bị |
| POST | `/api/devices/manual-mode` | Bật/tắt chế độ thủ công có xác nhận |
| POST | `/api/devices/{id}/command` | Gửi lệnh `ON` hoặc `OFF` |
| GET | `/api/system/status` | Lấy trạng thái bốn thành phần hệ thống |

## 7. Thay ảnh camera cục bộ

Thay nội dung tệp:

`backend/storage/camera/source/default-greenhouse.png`

bằng ảnh PNG của cây hoặc ảnh mới nhất từ camera, giữ nguyên tên tệp. Các lần
nhấn “Chụp ảnh” và bộ lập lịch 15 phút sẽ sao chép ảnh nguồn vào
`backend/storage/camera/snapshots/` và ghi metadata vào SQLite. Tệp nguồn đi kèm
chỉ phục vụ kiểm tra chức năng phần mềm, không phải ảnh thực nghiệm.

## 8. Raspberry Pi gửi dữ liệu cảm biến

```bash
curl -X POST http://SERVER_IP:8000/api/sensors \
  -H "Content-Type: application/json" \
  -d '{
    "air_temperature": 28.4,
    "air_humidity": 76.2,
    "soil_temperature": 26.1,
    "soil_moisture": 0.284,
    "light_lux": 18520,
    "source": "edge-node-01"
  }'
```

`timestamp` có thể bỏ qua để máy chủ dùng thời điểm nhận dữ liệu.

## 9. Raspberry Pi gửi ảnh

```bash
curl -X POST http://SERVER_IP:8000/api/camera/upload \
  -F "camera_id=camera-greenhouse-01" \
  -F "image=@/home/pi/captures/latest.jpg"
```

Máy chủ chấp nhận JPG, PNG hoặc WebP, tối đa 10 MB. Metadata ảnh nằm trong bảng
`camera_snapshots`; nội dung ảnh nằm trên filesystem.

## 10. Tích hợp GRUResidual

`backend/app/services/prediction.py` định nghĩa `PredictionProvider`. Provider
hiện tại tạo dự báo xu hướng để kiểm tra luồng phần mềm, không phải kết quả mô
hình nghiên cứu. Khi tích hợp frozen GRUResidual:

1. tạo provider mới triển khai cùng phương thức `predict(history)`;
2. kiểm tra đủ lịch sử 24 giờ và đúng thứ tự năm biến;
3. cung cấp action plan theo feature contract của model nếu model yêu cầu;
4. load ONNX và hậu xử lý theo deployment bundle đã đóng băng;
5. truyền provider mới vào `PredictionService`;
6. giữ nguyên response `horizon_1h` và `horizon_3h` để giao diện không đổi.

Không fit scaler hoặc thay feature contract tại lớp web.

## 11. Chuyển SQLite sang PostgreSQL

SQLAlchemy cô lập phần lớn khác biệt cơ sở dữ liệu. Quy trình đề xuất:

1. cài driver `psycopg[binary]`;
2. đặt `DATABASE_URL=postgresql+psycopg://user:password@host/database`;
3. tạo schema bằng migration có phiên bản (khuyến nghị Alembic);
4. chuyển dữ liệu cần giữ;
5. chạy lại toàn bộ test API;
6. giữ ảnh trên filesystem hoặc thay bằng object storage mà không đổi bảng
   metadata.

Không cần thay API hoặc component giao diện.

## 12. Kiểm thử

```powershell
# Backend
cd backend
.\.venv\Scripts\python.exe -m pytest -q

# Frontend
cd ..\frontend
npm run lint
npm run build
npm audit --audit-level=high
```

Kết quả tại lần hoàn thiện này: 8 backend tests PASS, frontend lint PASS,
production build PASS, dependency audit không phát hiện vulnerability. Runtime
smoke test đã xác minh Dashboard, camera, lịch sử ảnh, dự báo, trạng thái hệ
thống và luồng xác nhận/lệnh thủ công.

## 13. Cấu hình vận hành

Các biến trong `backend/.env.example` có thể được nạp bằng:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --env-file .env --port 8000
```

- `CAMERA_AUTO_CAPTURE_SECONDS=900`: chu kỳ chụp tự động 15 phút;
- `CAMERA_SCHEDULER_ENABLED=true`: bật bộ lập lịch;
- `AUTO_SEED=true`: tự tạo dữ liệu khi database rỗng;
- `CORS_ORIGINS`: các địa chỉ giao diện được phép gọi API.
