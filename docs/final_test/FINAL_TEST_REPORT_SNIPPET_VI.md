# Đánh giá độc lập cuối cùng của mô hình GRUResidual V2.1

## Mục đích và thiết kế đánh giá

Đánh giá độc lập cuối cùng nhằm kiểm tra khả năng khái quát của mô hình dự báo
`GRUResidual V2.1` đã được đóng băng sang các cấu hình mô phỏng và khoảng thời
gian không được sử dụng trong huấn luyện hoặc thẩm định. Bốn scenario thuộc tập
kiểm tra giữ kín gồm `pa1_full_000_baseline`, `pa1_full_001`,
`pa1_v2_replacement_003` và `pa1_v2_replacement_008`. Dữ liệu huấn luyện thuộc
giai đoạn 2018–2023, dữ liệu thẩm định thuộc năm 2024, còn đánh giá độc lập chỉ
sử dụng forcing năm 2025.

Trước khi mở dữ liệu kiểm tra, thiết kế đã khóa một context vào 00:00 ngày 22
của mỗi tháng cho từng scenario, tạo thành 48 context định trước. Mỗi context
giữ nguyên vòng đời mô phỏng gồm 504 giờ khởi tạo vật lý, loại bỏ 432 giờ đầu,
lưu 72 giờ dẫn nhập và chấm điểm 48 giờ. Mô hình, hai horizon +1 giờ và +3 giờ,
lookback 24 giờ, feature contract, hậu xử lý vật lý và định nghĩa metric đều
được đóng băng trước thời điểm disclosure. Không thực hiện huấn luyện lại, tinh
chỉnh siêu tham số, chọn lại mô hình, fit scaler trên TEST hoặc thay đổi hậu xử
lý sau khi quan sát kết quả.

## Độ phủ miền kiểm tra

Trong 48 context định trước, 21 context tạo dữ liệu thành công và 27 context bị
loại bởi RH saturation guard 5% đã khóa; không có context thay thế. Vì vậy, độ
phủ context là 43,75% và tỷ lệ thất bại generation là 56,25%. Số context thành
công theo scenario lần lượt là 7, 2, 5 và 7. Tập đánh giá gồm 147 run, 7.056
origin H1 và 6.762 origin H3; số H3 nhỏ hơn vì mỗi run chỉ có 46 origin mà target
+3 giờ vẫn nằm trọn trong scored interval.

Do đó, các metric dưới đây phải được hiểu là **hiệu năng có điều kiện trên các
context được scientific validity guard V2 chấp nhận**, không phải hiệu năng trên
toàn bộ điều kiện held-out năm 2025. Độ phủ miền và chất lượng dự báo là hai kết
quả khoa học độc lập.

## Kết quả chính

| Horizon | Số origin | Macro nMAE TEST | Macro nMAE thẩm định | Chênh lệch tuyệt đối | Chênh lệch tương đối |
|---|---:|---:|---:|---:|---:|
| H1 | 7.056 | 0,100701 | 0,092090 | +0,008611 | +9,35% |
| H3 | 6.762 | 0,173138 | 0,157590 | +0,015548 | +9,87% |

Macro nMAE là trung bình không trọng số trên năm target; nMAE của từng target
được tính bằng MAE chia cho độ lệch chuẩn tổng thể của ground truth trong đúng
cohort đánh giá (`ddof=0`).

| Horizon | Target | MAE | nMAE | R² |
|---|---|---:|---:|---:|
| H1 | Nhiệt độ không khí | 0,366998 | 0,106459 | 0,979309 |
| H1 | Độ ẩm không khí | 2,140213 | 0,199789 | 0,931325 |
| H1 | Nhiệt độ đất | 0,035667 | 0,013385 | 0,999710 |
| H1 | Độ ẩm đất | 0,000560 | 0,016242 | 0,999300 |
| H1 | Cường độ ánh sáng | 4.593,501 | 0,167630 | 0,941808 |
| H3 | Nhiệt độ không khí | 0,691658 | 0,199629 | 0,922818 |
| H3 | Độ ẩm không khí | 4,120654 | 0,380481 | 0,746159 |
| H3 | Nhiệt độ đất | 0,111916 | 0,041901 | 0,995948 |
| H3 | Độ ẩm đất | 0,001523 | 0,043626 | 0,996311 |
| H3 | Cường độ ánh sáng | 5.527,739 | 0,200050 | 0,900473 |

So với thẩm định, macro nMAE tăng 9,35% ở H1 và 9,87% ở H3. Trong FINAL TEST,
macro nMAE H3 cao hơn H1 một lượng tuyệt đối 0,072437, tương ứng 71,93%. Đây là
kết quả mô tả của mô hình đã đóng băng; không áp dụng ngưỡng đạt/không đạt hồi
cứu và không dùng chênh lệch này để điều chỉnh mô hình. Không công bố macro R²
theo horizon vì artifact thẩm định lịch sử không cung cấp đại lượng hậu xử lý
tương thích để so sánh; R² theo từng target được báo trực tiếp trong bảng.

## Giới hạn khoa học

Kết quả chỉ đại diện cho 21 context tổng hợp vượt qua guard trong miền simulator
đã chọn. Tỷ lệ context thất bại 56,25% và phân bố context thành công không cân
bằng giữa bốn scenario hạn chế khả năng suy rộng sang toàn bộ miền held-out.
Primary metric vẫn là metric pooled đã khóa, không được thay bằng metric cân bằng
scenario sau khi xem TEST. Dataset thuộc loại `PHYSICS_INFORMED_SYNTHETIC`, chưa
có observation model cảm biến được hiệu chuẩn và không cấu thành bằng chứng
validation trên nhà kính thực. Nguồn gốc parameter universe vẫn mang limitation
đã công bố; physics PASS cũng không chứng minh khả năng đại diện thống kê cho
mọi nhà kính ngoài đời.
