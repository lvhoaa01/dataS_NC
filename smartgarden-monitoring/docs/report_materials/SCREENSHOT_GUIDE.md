# Hướng dẫn chụp ảnh hệ thống SmartGarden cho báo cáo

## Chuẩn bị chung

1. Chạy backend tại `http://127.0.0.1:8000` và frontend tại
   `http://localhost:3000`.
2. Chạy script seed; kiểm tra `/api/health` trả `status: ok`.
3. Dùng Chrome/Edge, thu phóng 100%, ẩn bookmark bar và DevTools.
4. Kích thước ưu tiên: 1440×900; với hình biểu đồ/điều khiển có thể dùng
   1440×1000 hoặc chụp từng section sau khi cuộn.
5. Không chụp khi giao diện còn skeleton hoặc thông báo lỗi kết nối.
6. Không sửa số liệu bằng DevTools. Dữ liệu đang hiển thị chỉ phục vụ kiểm tra
   phần mềm và phải được mô tả đúng như vậy trong nội dung báo cáo.

## Hình 1. Giao diện tổng quan hệ thống giám sát SmartGarden

- **Route:** `/`
- **Kích thước:** 1440×900.
- **Trạng thái cần chuẩn bị:** backend kết nối; năm thẻ có số; camera có ảnh;
  điều khiển thủ công đang tắt.
- **Khung hình:** header, toàn bộ năm thẻ, camera và hai cột dự báo.
- **Tên hình đề xuất:** “Giao diện tổng quan hệ thống giám sát SmartGarden”.
- **Chú thích:** “Hình X. Giao diện tổng quan hiển thị trạng thái kết nối, năm
  thông số môi trường, hình ảnh cây trồng và dự báo ngắn hạn.”

## Hình 2. Camera và thông số môi trường hiện tại

- **Route:** `/`
- **Kích thước:** 1440×900 hoặc crop nửa trên trang.
- **Trạng thái cần chuẩn bị:** nhấn “Chụp ảnh” một lần; đợi nút trở lại trạng
  thái bình thường và giờ trên ảnh được cập nhật.
- **Khung hình:** năm thẻ môi trường, toàn bộ Camera nhà kính, thời gian/nguồn
  camera và hai nút hành động.
- **Tên hình đề xuất:** “Thành phần camera và thông tin môi trường hiện tại”.
- **Chú thích:** “Hình X. Giao diện theo dõi hình ảnh cây trồng cùng các thông
  số môi trường và thời điểm cập nhật gần nhất.”

## Hình 3. Biểu đồ diễn biến môi trường

- **Route:** `/`, cuộn tới “Diễn biến môi trường”.
- **Kích thước:** 1440×900.
- **Trạng thái cần chuẩn bị:** chọn “24 giờ”, tab “Nhiệt độ”; đặt con trỏ tại
  một điểm để hiện tooltip nếu bố cục vẫn rõ.
- **Khung hình:** tiêu đề, bốn nút khoảng thời gian, bốn tab và toàn biểu đồ hai
  đường nhiệt độ.
- **Tên hình đề xuất:** “Biểu đồ diễn biến nhiệt độ trong 24 giờ”.
- **Chú thích:** “Hình X. Diễn biến nhiệt độ không khí và nhiệt độ đất được
  trình bày trên cùng nhóm đơn vị đo trong khoảng 24 giờ.”

Nên chụp thêm một biến thể tab “Độ ẩm đất” hoặc “Ánh sáng” nếu báo cáo cần minh
họa việc tách trục theo đơn vị.

## Hình 4. Dự báo trước 1 giờ và 3 giờ

- **Route:** `/`
- **Kích thước:** 1440×900; có thể crop cột phải nhưng giữ tiêu đề section.
- **Trạng thái cần chuẩn bị:** dữ liệu lịch sử đủ 24 giờ; không có thông báo lỗi.
- **Khung hình:** “Dự báo môi trường”, hai mốc “Sau 1 giờ” và “Sau 3 giờ”, đủ
  năm biến và dòng giải thích không tự động phát lệnh.
- **Tên hình đề xuất:** “Kết quả dự báo môi trường tại hai mốc thời gian”.
- **Chú thích:** “Hình X. Khu vực trình bày dự báo năm biến môi trường sau 1 giờ
  và 3 giờ từ dữ liệu lịch sử gần nhất.”

Trong phần văn bản phải ghi provider hiện tại phục vụ kiểm tra luồng phần mềm,
chưa phải GRUResidual frozen.

## Hình 5. Lịch sử ảnh camera

- **Route:** `/camera`
- **Kích thước:** 1440×900.
- **Trạng thái cần chuẩn bị:** có tối thiểu 8 ảnh; gồm cả “Tự động” và “Chụp thủ
  công”; bộ lọc ngày để trống.
- **Khung hình:** header trang, số lượng ảnh, bộ lọc ngày và hai hàng thumbnail.
- **Tên hình đề xuất:** “Lịch sử ảnh camera của khu vực cây trồng”.
- **Chú thích:** “Hình X. Lưới ảnh camera lưu theo thời gian, phân biệt ảnh chụp
  tự động và ảnh do người sử dụng yêu cầu.”

Có thể chụp thêm modal ảnh lớn nếu cần chứng minh chức năng xem chi tiết.

## Hình 6. Trạng thái và điều khiển thiết bị

- **Route:** `/`, cuộn tới “Trạng thái thiết bị”.
- **Kích thước:** 1440×900.
- **Trạng thái cần chuẩn bị:** đầu tiên chụp khi chế độ thủ công tắt; nếu muốn
  minh họa cảnh báo, bấm bật và xác nhận nhưng giữ cả ba thiết bị OFF.
- **Khung hình:** tiêu đề, nút chế độ thủ công, cảnh báo (nếu đã bật), ba thiết
  bị và section trạng thái bốn node ngay phía dưới.
- **Tên hình đề xuất:** “Trạng thái thiết bị và chế độ điều khiển thủ công”.
- **Chú thích:** “Hình X. Giao diện theo dõi bơm, quạt, đèn và cơ chế xác nhận
  trước khi cho phép thao tác thủ công.”

Không mô tả hình này là điều khiển phần cứng đã hoàn chỉnh. Lệnh hiện mới được
kiểm tra và lưu trong phần mềm, chưa gửi tới GPIO/MQTT.

## Bộ hình nên ưu tiên khi giới hạn trang

Nếu báo cáo chỉ dành chỗ cho ba hình, ưu tiên:

1. Hình 1 — tổng quan toàn hệ thống;
2. Hình 3 — diễn biến môi trường;
3. Hình 5 hoặc Hình 6 — chọn theo nội dung chương camera hay tích hợp thiết bị.
