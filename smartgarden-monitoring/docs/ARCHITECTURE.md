# Kiến trúc hệ thống giám sát SmartGarden

## 1. Phạm vi

Hệ thống cung cấp giao diện giám sát môi trường và hình ảnh cây trồng, lưu lịch
sử, hiển thị dự báo ngắn hạn và chuẩn bị đường dẫn điều khiển thủ công. Kiến
trúc tách nguồn dữ liệu khỏi giao diện để Raspberry Pi thật có thể thay thế dữ
liệu khởi tạo mà không làm thay đổi ứng dụng Next.js.

Phiên bản hiện tại chạy local, chưa kết nối cảm biến, camera hoặc cơ cấu chấp
hành thật. Dữ liệu khởi tạo chỉ dùng kiểm tra phần mềm.

## 2. Sơ đồ tổng thể

```mermaid
flowchart LR
    A[Cảm biến] --> B[Raspberry Pi]
    C[Camera] --> B
    B -->|HTTP / MQTT sau này| D[FastAPI]
    D --> E[(SQLite)]
    D --> F[Thư mục ảnh]
    D --> G[Dịch vụ dự báo]
    D --> H[Dịch vụ lệnh thiết bị]
    D -->|REST API| I[Next.js]
```

## 3. Vai trò của Raspberry Pi

Raspberry Pi là Edge Node đặt gần khu vực trồng. Trong triển khai phần cứng, nó
sẽ đọc năm biến môi trường, định kỳ chụp ảnh, gửi heartbeat và nhận lệnh thiết
bị. Giao thức HTTP đã có sẵn qua `/api/sensors` và `/api/camera/upload`. MQTT có
thể được thêm như một adapter đầu vào/đầu ra mà không đổi response API cho giao
diện.

## 4. Máy chủ FastAPI

FastAPI đảm nhiệm:

- xác thực cấu trúc và miền giá trị của dữ liệu bằng Pydantic;
- lưu và truy vấn lịch sử bằng SQLAlchemy;
- quản lý ảnh camera và metadata;
- tổng hợp trạng thái node;
- gọi `PredictionService`;
- kiểm soát chế độ thủ công qua `DeviceCommandService`;
- cung cấp REST API và OpenAPI docs.

`create_app()` nhận database URL và storage path từ bên ngoài, giúp test sử dụng
SQLite tạm thay vì database vận hành. CORS mặc định cho phép cả `localhost:3000`
và `127.0.0.1:3000`.

## 5. Cơ sở dữ liệu

```mermaid
erDiagram
    SENSOR_READINGS {
        int id PK
        datetime timestamp
        float air_temperature
        float air_humidity
        float soil_temperature
        float soil_moisture
        float light_lux
    }
    CAMERA_SNAPSHOTS {
        int id PK
        string filename
        string filepath
        datetime captured_at
        string capture_type
        string camera_id
    }
    DEVICE_STATES {
        int id PK
        string device_id UK
        bool is_on
        datetime updated_at
    }
    DEVICE_COMMANDS {
        int id PK
        string device_id
        string command
        datetime requested_at
    }
    SYSTEM_NODES {
        int id PK
        string node_id UK
        string status
        datetime last_active_at
    }
    DEVICE_STATES ||--o{ DEVICE_COMMANDS : "nhận lệnh"
```

SQLite phù hợp cho phiên bản local. Mô hình SQLAlchemy không dùng cú pháp SQL
đặc thù SQLite; khi chuyển PostgreSQL, cần thay `DATABASE_URL`, thêm driver và
quản lý migration bằng Alembic.

## 6. Camera và lưu trữ ảnh

Metadata và nội dung ảnh được tách riêng:

- database lưu ID, tên tệp, đường dẫn, thời gian, loại chụp và camera ID;
- `backend/storage/camera/snapshots/` lưu nội dung ảnh;
- `/media/camera` cung cấp ảnh cho giao diện;
- bộ lập lịch kiểm tra mỗi phút và tạo ảnh `AUTO` khi đã đủ 900 giây;
- `POST /api/camera/capture` tạo ảnh `MANUAL`;
- `POST /api/camera/upload` nhận ảnh từ Edge Node.

Storage service là ranh giới thay thế được. Khi triển khai nhiều node, có thể
thay filesystem bằng S3/MinIO và vẫn giữ `image_url` trong response.

## 7. Dịch vụ dự báo

```mermaid
flowchart LR
    A[24 giờ dữ liệu] --> B[PredictionProvider]
    B --> C[+1 giờ]
    B --> D[+3 giờ]
    C --> E[REST API]
    D --> E
    E --> F[Giao diện]
```

`PredictionService` chỉ phụ thuộc giao diện `PredictionProvider`. Provider cục
bộ hiện tại kiểm tra đầy đủ luồng dữ liệu và response. Nó không được mô tả như
mô hình nghiên cứu. Provider GRUResidual sau này phải tự chịu trách nhiệm về
thứ tự feature, action plan, ONNX runtime và hậu xử lý frozen; response API vẫn
giữ nguyên nên frontend không phải sửa.

## 8. Điều khiển thiết bị

```mermaid
sequenceDiagram
    actor U as Người vận hành
    participant W as Giao diện
    participant A as FastAPI
    participant D as DeviceCommandService
    participant P as Raspberry Pi sau này
    U->>W: Bật chế độ thủ công
    W->>U: Yêu cầu xác nhận
    U->>W: Xác nhận
    W->>A: Bật chế độ thủ công
    U->>W: Chọn ON / OFF
    W->>A: Gửi lệnh thiết bị
    A->>D: Kiểm tra và lưu lệnh
    D-->>A: ACCEPTED
    A-->>W: Trạng thái mới
    D-->>P: MQTT / HTTP sau này
```

Chế độ thủ công mặc định tắt. Khi tắt chế độ, máy chủ đưa cả ba trạng thái về
OFF. Phiên bản hiện tại không thực hiện dòng cuối tới Raspberry Pi; lệnh chỉ
được kiểm tra và lưu vào `device_commands`.

## 9. Giao diện Next.js

Route `/` định kỳ lấy số liệu mới nhất, lịch sử, camera, dự báo, thiết bị và
trạng thái hệ thống mỗi 30 giây. Route `/camera` lấy lịch sử ảnh, lọc theo ngày,
tạo lần chụp mới và hiển thị ảnh lớn trong modal. Recharts nhóm các đại lượng
khác đơn vị thành bốn view: nhiệt độ, độ ẩm không khí, độ ẩm đất và ánh sáng.

Các component chính:

- `Dashboard`: điều phối dữ liệu;
- `SensorCard`: năm thẻ giá trị và xu hướng;
- `CameraPanel` và `CameraHistoryView`;
- `PredictionPanel`;
- `EnvironmentCharts`;
- `DeviceControls` và `SystemStatusPanel`.

## 10. Mở rộng MQTT

Một tiến trình MQTT subscriber có thể chuyển message cảm biến thành cùng
Pydantic schema đang dùng cho HTTP. Với lệnh thiết bị, triển khai một transport
mới trong `DeviceCommandService` để publish tới topic theo device ID sau khi
lệnh đã được lưu. Nên bổ sung:

1. xác thực client và TLS;
2. QoS phù hợp;
3. command ID chống xử lý lặp;
4. acknowledgment từ Edge Node;
5. timeout và trạng thái thất bại;
6. audit log không thể sửa.

## 11. Quyết định kỹ thuật chính

| Quyết định | Lý do |
|---|---|
| REST + polling 30 giây | Đơn giản, ổn định và đủ cho nhịp dữ liệu hiện tại |
| SQLite | Cài đặt local nhanh; lớp SQLAlchemy giữ đường chuyển PostgreSQL |
| Ảnh trên filesystem | Tránh làm database lớn và dễ thay storage |
| App factory FastAPI | Cô lập database/storage trong test |
| Provider dự báo | Cho phép thay provider hiện tại bằng GRUResidual |
| Manual mode có xác nhận | Giảm nguy cơ thao tác ngoài ý muốn |

## 12. Bảo mật và giới hạn triển khai

Phiên bản local chưa có đăng nhập, phân quyền, TLS, rate limit hoặc chữ ký lệnh;
không được mở trực tiếp ra Internet. Trước triển khai phần cứng cần bổ sung xác
thực người dùng/Edge Node, secrets management, kiểm soát upload, migration,
backup và cơ chế xác nhận lệnh từ thiết bị.
