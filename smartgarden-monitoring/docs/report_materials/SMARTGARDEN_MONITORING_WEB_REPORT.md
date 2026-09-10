# Tài liệu nguồn: Hệ thống web giám sát SmartGarden

Tài liệu này là nguồn phục vụ lần biên tập báo cáo nghiên cứu sau. Nội dung phản
ánh source và kết quả kiểm thử tại thời điểm hoàn thiện ứng dụng; không thay thế
báo cáo chính và không biến dữ liệu khởi tạo thành dữ liệu thực nghiệm.

## 1. Mục đích hệ thống

Hệ thống web là giao diện giám sát từ xa của SmartGarden. Người sử dụng có thể
quan sát năm thông số môi trường, kiểm tra hình ảnh cây, xem dữ liệu và ảnh lịch
sử, xem dự báo +1 giờ/+3 giờ, theo dõi trạng thái thiết bị và bật chế độ điều
khiển thủ công khi cần. Trọng tâm sản phẩm hiện tại là **giám sát**; điều khiển
tự động hoàn chỉnh không thuộc phạm vi đã triển khai.

### Bảng 1. Các thông số môi trường

| Thông số | Đơn vị | Vai trò |
|---|---|---|
| Nhiệt độ không khí | °C | Theo dõi điều kiện nhiệt của khu vực trồng |
| Độ ẩm không khí | % | Theo dõi trạng thái ẩm của không khí |
| Nhiệt độ đất | °C | Theo dõi môi trường nhiệt vùng rễ |
| Độ ẩm đất | m³/m³ | Theo dõi lượng nước tương đối trong đất |
| Cường độ ánh sáng | lux | Theo dõi mức chiếu sáng tại khu vực cây |

## 2. Kiến trúc tổng thể

```mermaid
flowchart TB
    A[Cảm biến + Camera] --> B[Raspberry Pi]
    B -->|HTTP / MQTT| C[Máy chủ FastAPI]
    C --> D[(Cơ sở dữ liệu)]
    C --> E[Kho ảnh]
    C --> F[Mô hình dự báo]
    C --> G[Giao diện web]
    G --> H[Người sử dụng]
```

- **Cảm biến và camera** tạo dữ liệu về môi trường và hình ảnh cây.
- **Raspberry Pi** thu thập dữ liệu tại khu vực trồng và truyền về máy chủ.
- **FastAPI** kiểm tra dữ liệu, lưu lịch sử, cung cấp dự báo và quản lý lệnh.
- **SQLite và kho ảnh** lưu dữ liệu có cấu trúc và nội dung ảnh.
- **Next.js** trình bày thông tin bằng giao diện tiếng Việt.

### Bảng 2. Nhóm chức năng

| Nhóm chức năng | Nội dung |
|---|---|
| Giám sát môi trường | Giá trị mới nhất, xu hướng và thời gian cập nhật của năm biến |
| Theo dõi camera | Ảnh mới nhất, chụp thủ công, chu kỳ chụp 15 phút, lịch sử ảnh |
| Lịch sử dữ liệu | Biểu đồ 6 giờ, 12 giờ, 24 giờ và 7 ngày |
| Dự báo | Hiển thị năm biến tại +1 giờ và +3 giờ |
| Trạng thái hệ thống | Camera, Edge Node, cảm biến và máy chủ |
| Thiết bị | Trạng thái bơm, quạt, đèn; chế độ thủ công có xác nhận |

## 3. Luồng dữ liệu cảm biến

```mermaid
flowchart LR
    A[Cảm biến] --> B[Raspberry Pi]
    B --> C[API nhận dữ liệu]
    C --> D[(Lịch sử cảm biến)]
    D --> E[Giá trị mới nhất]
    D --> F[Biểu đồ lịch sử]
    E --> G[Giao diện]
    F --> G
```

Raspberry Pi thật có thể gửi một bản ghi gồm nhiệt độ không khí, độ ẩm không
khí, nhiệt độ đất, độ ẩm đất và ánh sáng tới `POST /api/sensors`. Máy chủ kiểm
tra miền giá trị bằng Pydantic trước khi lưu. Giao diện định kỳ lấy bản ghi mới
nhất và lịch sử qua hai API riêng, nhờ đó nguồn Raspberry Pi có thể thay thế dữ
liệu khởi tạo mà không thay đổi mã hiển thị.

## 4. Camera

```mermaid
flowchart LR
    A[Camera] --> B[Chụp mỗi 15 phút]
    C[Người sử dụng] --> D[Yêu cầu chụp]
    B --> E[FastAPI]
    D --> E
    E --> F[Kho ảnh]
    E --> G[(Metadata)]
    F --> H[Ảnh mới nhất + Lịch sử]
    G --> H
```

Hệ thống không truyền video trực tiếp. Camera định kỳ tạo ảnh mỗi 15 phút;
người dùng cũng có thể bấm “Chụp ảnh”. Ảnh mới nhất nằm ở trang tổng quan, còn
route `/camera` hiển thị lưới lịch sử, bộ lọc ngày và modal xem lớn. Cách tiếp
cận ảnh rời làm giảm lưu lượng và tài nguyên so với video, đồng thời vẫn cho
phép quan sát sự thay đổi của cây theo thời gian.

Trong môi trường local, `CameraStorageService` sao chép một ảnh nguồn cục bộ để
luồng chụp, lưu metadata và xem lịch sử hoạt động đầy đủ. Ảnh này là tài nguyên
kiểm tra phần mềm, không phải ảnh thực nghiệm của đề tài.

## 5. Giao diện giám sát

Trang chính dùng năm thẻ số liệu để trình bày giá trị hiện tại, đơn vị, xu hướng
so với phép đo trước và giờ cập nhật. Camera được đặt ở vị trí nổi bật. Biểu đồ
lịch sử không đặt năm đại lượng khác đơn vị lên cùng một trục: hai nhiệt độ dùng
chung một view, ba nhóm còn lại có view riêng. Người dùng có thể chọn khoảng 6,
12, 24 giờ hoặc 7 ngày.

Giao diện dùng nền sáng, màu xanh lá tiết chế và typography rõ. Bố cục ưu tiên
màn hình desktop 1440×900 nhưng vẫn chuyển thành cột trên tablet/mobile.

## 6. Dự báo môi trường

```mermaid
flowchart LR
    A[24 giờ dữ liệu gần nhất] --> B[Dịch vụ dự báo]
    B --> C[Dự báo +1 giờ]
    B --> D[Dự báo +3 giờ]
    C --> E[REST API]
    D --> E
    E --> F[Giao diện web]
```

Khu vực “Dự báo môi trường” hiển thị đầy đủ năm biến ở +1 giờ và +3 giờ. Mã
máy chủ định nghĩa một giao diện provider riêng, nên có thể thay provider kiểm
tra phần mềm hiện tại bằng frozen GRUResidual mà không sửa frontend hoặc cấu
trúc JSON.

Phiên bản web hiện tại **chưa gọi GRUResidual**. Provider xu hướng đang dùng chỉ
đảm bảo luồng lấy 24 giờ dữ liệu, tạo hai horizon và hiển thị response hoạt động.
Khi tích hợp model nghiên cứu phải giữ đúng feature contract, action plan,
scaler/hậu xử lý frozen và không fit lại trên dữ liệu vận hành.

## 7. Điều khiển thủ công

```mermaid
flowchart TD
    A[Chế độ thủ công đang tắt] --> B{Người dùng yêu cầu bật?}
    B -->|Không| A
    B -->|Có| C[Xác nhận cảnh báo]
    C --> D[Cho phép chọn thiết bị]
    D --> E[Lệnh ON / OFF]
    E --> F[Kiểm tra chế độ]
    F --> G[(Lưu lịch sử lệnh)]
    G --> H[Cập nhật trạng thái]
    H -. MQTT / HTTP sau này .-> I[Raspberry Pi]
```

Ba thiết bị được chuẩn bị gồm bơm nước, quạt thông gió và đèn trồng cây. Khi
chế độ thủ công tắt, các nút lệnh bị khóa. Khi bật, giao diện yêu cầu xác nhận
và hiển thị cảnh báo rằng lệnh người vận hành được ưu tiên. Mỗi lệnh hợp lệ được
lưu vào `device_commands`; tắt chế độ đưa ba trạng thái về OFF.

Phiên bản hiện tại không gửi lệnh tới GPIO, không nhận acknowledgment từ thiết
bị và không phải hệ thống điều khiển tự động hoàn chỉnh.

## 8. Trạng thái hệ thống

Hệ thống trình bày trạng thái của Camera, Edge Node, Cảm biến và Máy chủ. Mỗi
node có trạng thái hoạt động/chờ dữ liệu/mất kết nối cùng thời điểm hoạt động và
nhận dữ liệu gần nhất. Header tóm tắt trạng thái toàn hệ thống, kết nối Edge Node
và thời điểm cập nhật gần nhất.

## 9. Kiến trúc phần mềm

Đối với báo cáo, hệ thống có thể mô tả bằng ba lớp:

1. **Raspberry Pi:** thu thập dữ liệu cảm biến, chụp ảnh và trao đổi với máy chủ.
2. **Máy chủ:** kiểm tra, lưu trữ, truy vấn dữ liệu; gọi bộ dự báo; quản lý trạng
   thái và lệnh thiết bị.
3. **Giao diện web:** hiển thị thông tin, nhận yêu cầu chụp ảnh và thao tác thủ
   công có kiểm soát.

### Bảng 3. Thành phần và vai trò

| Thành phần | Vai trò |
|---|---|
| Raspberry Pi / Edge Node | Thu thập dữ liệu và ảnh tại khu vực trồng |
| FastAPI | Tiếp nhận, kiểm tra, xử lý và cung cấp dữ liệu |
| SQLAlchemy + SQLite | Lưu lịch sử và tách khả năng chuyển PostgreSQL |
| Filesystem camera | Lưu nội dung ảnh; database chỉ giữ metadata |
| Dịch vụ dự báo | Tạo response +1 giờ/+3 giờ qua provider thay thế được |
| Next.js + Recharts | Trình bày trạng thái và đồ thị cho người sử dụng |

## 10. Cơ sở dữ liệu

Năm nhóm dữ liệu chính đã được triển khai:

- `sensor_readings`: năm biến môi trường, nguồn và timestamp;
- `camera_snapshots`: tên tệp, đường dẫn, thời gian, loại chụp, camera ID;
- `device_states`: trạng thái hiện tại của ba thiết bị;
- `device_commands`: lịch sử lệnh ON/OFF;
- `system_nodes`: trạng thái Camera, Edge Node, cảm biến và máy chủ.

Một bảng cấu hình nhỏ lưu trạng thái bật/tắt chế độ thủ công. Các cột thời gian
và ID thường truy vấn có index phù hợp.

## 11. Khả năng tích hợp phần cứng

### Bảng 4. Phương thức trao đổi

| Chức năng | Phương thức trao đổi | Mục đích |
|---|---|---|
| Gửi dữ liệu cảm biến | HTTP POST `/api/sensors` | Lưu năm biến môi trường |
| Gửi ảnh camera | Multipart POST `/api/camera/upload` | Lưu ảnh và metadata |
| Gửi heartbeat | HTTP hoặc MQTT mở rộng | Cập nhật trạng thái Edge Node |
| Nhận lệnh bơm/quạt/đèn | MQTT hoặc HTTP mở rộng | Chuyển lệnh đã xác nhận tới thiết bị |
| Đọc thông tin giám sát | REST GET | Cập nhật giao diện web |

Khi có Raspberry Pi thật, tiến trình thu thập chỉ cần gọi API hiện có. MQTT có
thể được bổ sung song song: message cảm biến đi vào cùng lớp kiểm tra, còn lệnh
thiết bị đi qua một transport mới của `DeviceCommandService`.

## 12. Kết quả phần mềm

Các chức năng đã chạy và được kiểm tra:

- API health và kết nối SQLite;
- tạo tự động 7 ngày dữ liệu có chu kỳ ngày/đêm tương quan;
- đọc số liệu mới nhất và lịch sử 6–168 giờ;
- tiếp nhận bản ghi cảm biến mới;
- hiển thị năm thẻ môi trường và bốn view biểu đồ;
- camera mới nhất, chụp thủ công, upload, lập lịch 15 phút và lịch sử ảnh;
- response dự báo +1 giờ/+3 giờ qua lớp provider;
- trạng thái ba thiết bị và bốn node;
- chế độ thủ công có xác nhận, khóa lệnh khi tắt và lưu lịch sử;
- giao diện `/` và `/camera` responsive;
- 8 test API PASS;
- `npm run lint` PASS;
- `npm run build` PASS trên Next.js 15.5.25;
- dependency audit không phát hiện vulnerability;
- runtime smoke test nhận HTTP 200, tạo ảnh mới và ghi lệnh thành công;
- Chrome headless 1440×900 tải đủ dữ liệu và ảnh, log máy chủ không có lỗi.

## 13. Hạn chế

- Chưa kết nối hệ thống cảm biến, camera và Raspberry Pi hoàn chỉnh.
- Dữ liệu hiện tại phục vụ kiểm tra chức năng phần mềm, chưa phải kết quả đo nhà
  kính và không được dùng làm bằng chứng thực nghiệm.
- Ảnh nguồn đi kèm không phải ảnh camera từ mô hình nhà kính của đề tài.
- Provider dự báo hiện tại chưa phải GRUResidual frozen.
- Điều khiển mới dừng ở kiểm tra/lưu lệnh; chưa được kiểm chứng trên bơm, quạt,
  đèn hoặc GPIO thật.
- Chưa có đăng nhập, phân quyền, TLS, MQTT transport, acknowledgment và cơ chế
  an toàn phần cứng.
- SQLite và filesystem phù hợp local; triển khai nhiều node cần PostgreSQL,
  object storage, migration, backup và giám sát vận hành.

## Các đoạn nội dung đề xuất cho báo cáo

### Mô tả kiến trúc

Hệ thống giám sát SmartGarden được tổ chức theo ba lớp gồm nút thu thập tại khu
vực trồng, máy chủ xử lý và giao diện web. Trong cấu hình phần cứng dự kiến,
Raspberry Pi nhận số liệu từ cảm biến và ảnh từ camera, sau đó truyền về máy chủ
qua HTTP hoặc MQTT. Máy chủ FastAPI kiểm tra và lưu dữ liệu, quản lý trạng thái
thiết bị, cung cấp kết quả dự báo và phục vụ giao diện Next.js thông qua REST
API. Cấu trúc này cho phép thay dữ liệu khởi tạo bằng Raspberry Pi thật mà không
phải viết lại phần hiển thị.

### Mô tả giao diện giám sát

Giao diện giám sát trình bày đồng thời nhiệt độ không khí, độ ẩm không khí,
nhiệt độ đất, độ ẩm đất và cường độ ánh sáng. Mỗi thông số gồm giá trị mới nhất,
đơn vị, xu hướng so với phép đo trước và thời gian cập nhật. Dữ liệu lịch sử
được phân nhóm theo đơn vị đo và hiển thị trong các khoảng 6 giờ, 12 giờ, 24 giờ
hoặc 7 ngày, giúp người sử dụng quan sát diễn biến mà không ghép các đại lượng
khác thang đo lên cùng một trục.

### Mô tả camera

Thành phần camera được thiết kế theo cơ chế ảnh chụp định kỳ thay cho video trực
tiếp. Hệ thống tạo ảnh mỗi 15 phút, cho phép người sử dụng yêu cầu chụp khi cần,
hiển thị ảnh mới nhất và lưu toàn bộ lịch sử kèm thời gian và loại chụp. Cơ chế
này giảm nhu cầu băng thông và lưu trữ trong khi vẫn hỗ trợ theo dõi sự thay đổi
của cây theo thời gian.

### Mô tả thu thập dữ liệu

Mỗi bản ghi môi trường gồm năm biến được gửi từ nút thu thập tới máy chủ. Máy
chủ kiểm tra kiểu dữ liệu và miền giá trị trước khi lưu vào cơ sở dữ liệu. Giao
diện lấy số liệu mới nhất và lịch sử qua các API riêng, nhờ đó quá trình thu
thập phần cứng và quá trình hiển thị được tách biệt.

### Mô tả dự báo

Kiến trúc phần mềm chuẩn bị một dịch vụ dự báo nhận 24 giờ dữ liệu gần nhất và
trả kết quả cho hai mốc +1 giờ và +3 giờ đối với năm biến môi trường. Dịch vụ
được thiết kế theo provider thay thế được để có thể tích hợp GRUResidual đã đóng
băng trong bước tiếp theo mà vẫn giữ nguyên giao diện và cấu trúc trao đổi dữ
liệu. Phiên bản web hiện tại mới xác minh luồng phần mềm, chưa sử dụng kết quả
GRUResidual làm dự báo vận hành.

### Mô tả điều khiển

Chức năng chính của sản phẩm là giám sát. Chế độ điều khiển thủ công được chuẩn
bị cho bơm nước, quạt thông gió và đèn trồng cây, mặc định ở trạng thái tắt. Khi
người sử dụng bật chế độ này, giao diện yêu cầu xác nhận và hiển thị cảnh báo
trước khi cho phép gửi lệnh ON/OFF. Lệnh được lưu để truy vết, nhưng chưa được
chuyển tới GPIO hoặc kiểm chứng trên cơ cấu chấp hành thật.

### Mô tả sản phẩm hoàn thành

Ứng dụng đã hoàn thành luồng phần mềm từ lưu trữ dữ liệu đến giao diện giám sát:
khởi tạo bảy ngày dữ liệu, hiển thị năm thông số, vẽ biểu đồ lịch sử, quản lý ảnh
camera, cung cấp hai mốc dự báo, theo dõi node hệ thống và quản lý lệnh thủ công.
Các API chính, hai route giao diện và thao tác chụp/lệnh đã được kiểm tra trên
môi trường local.

### Mô tả hạn chế

Kết quả hiện tại chứng minh tính hoạt động của ứng dụng phần mềm, không phải
hiệu quả vận hành trong nhà kính thật. Hệ thống chưa kết nối đầy đủ Raspberry
Pi, cảm biến, camera hoặc cơ cấu chấp hành; dữ liệu và ảnh khởi tạo không phải dữ
liệu thực nghiệm. Dịch vụ dự báo trong ứng dụng cũng chưa nối với GRUResidual
frozen. Vì vậy, các đánh giá phần cứng, độ tin cậy cảm biến, chất lượng dự báo
vận hành và an toàn điều khiển cần được thực hiện ở giai đoạn tiếp theo.
