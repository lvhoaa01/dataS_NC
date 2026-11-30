# Báo cáo Chuyển đổi Mô hình Vật lý sang GreenLight-Gym2 và Xây dựng Bộ dữ liệu Nhà kính Nha Trang (E1 & E2)

- **Ngày thực hiện:** 2026-11-30
- **Phạm vi:** Thiết lập quy chuẩn làm việc `AGENTS.md`, tích hợp khung mô phỏng vật lý đã được kiểm chứng `GreenLight-Gym2` trên dữ liệu khí tượng Open-Meteo Nha Trang (2018–2025), thiết kế bộ điều khiển nhiệt đới và phát hành bộ dữ liệu phân tầng $E_1 \to E_2$ phục vụ kiến trúc dự báo chủ động kết hợp tri thức miền và học chính sách điều khiển thiết bị ngoại vi.

---

## 1. Mục tiêu và phạm vi thực hiện

Bài toán đặt ra ở backend của hệ thống SmartGarden là tiếp nhận chuỗi số liệu môi trường theo thời gian thực để dự báo diễn biến vi khí hậu và tự động đề xuất hoặc quyết định kích hoạt các thiết bị ngoại vi nhằm cải thiện điều kiện sinh trưởng cho cây trồng. Bộ mô phỏng vật lý viết tay trước đây (`physics/`) tuy gọn nhẹ nhưng chưa được kiểm chứng thực nghiệm và thiếu nhiều quá trình nhiệt–ẩm–quang hợp quan trọng của cây trồng. Do đó, task này thực hiện chuyển đổi toàn bộ nền tảng sinh dữ liệu sang khung mô phỏng **`GreenLight-Gym2`** (van Laatum, 2025), phát triển trên mô hình vật lý **GreenLight** đã được bình duyệt khoa học của Katzin et al. (2020, 2021) và Vanthoor et al. (2011).

Dữ liệu thời tiết đầu vào được giữ nguyên từ chuỗi quan trắc tái phân tích **Open-Meteo ERA5-Seamless** tại tọa độ Nha Trang (`12.24507, 109.19432`, múi giờ `UTC+7`), trải dài liên tục 8 năm (`2018-01-01` đến `2025-12-31`, `70.128` giờ). Sau chuyển đổi, bộ dữ liệu đầu ra được chuẩn hóa ở bước thời gian **15 phút** (`900 giây`), tương thích trực tiếp với hai hướng kiến trúc mô hình đã thống nhất:
- **Kiến trúc 3 (Học chính sách giám sát / ngoại tuyến):** Học ánh xạ từ trạng thái vi khí hậu, điều kiện thời tiết và đặc trưng miền sang nhãn điều khiển các cơ cấu chấp hành (`u_roof_vent`, `u_thermal_screen`, `u_lamp`, `u_co2`).
- **Kiến trúc 4 (Dự báo đa bước chủ động kết hợp tri thức miền và Ontology):** Sử dụng mô hình chuỗi thời gian (LSTM, GRU, Mamba) dự báo đa bước trạng thái trong nhà ở bước `15 phút`, kết hợp các đặc trưng vật lý nhân quả $E_2$ và tầng luật suy diễn ngữ nghĩa $E_3$ để kích hoạt thiết bị sớm trước khi phát sinh stress nhiệt hoặc ẩm.

---

## 2. Phương pháp và công cụ thực hiện

### 2.1. Quy trình chuyển đổi dữ liệu thời tiết Nha Trang (`weather_adapter.py`)

Khung `GreenLight-Gym2` yêu cầu 10 biến nhiễu động đầu vào ở tần suất 5 phút trước khi nội suy PCHIP sang lưới tích phân 15 phút. Thành phần [weather_adapter.py](file:///home/lvhoaa01/Projects/dataS_NC/scripts/weather_adapter.py) ánh xạ dữ liệu 1 giờ của Open-Meteo sang chuẩn đầu vào của `GreenLight-Gym2` như sau:
1. **Áp suất hơi bão hòa và áp suất hơi thực tế ngoài trời (`vpOut`):** Tính từ nhiệt độ ngoài trời `temperature_2m` và độ ẩm tương đối `relative_humidity_2m` theo các hàm tâm ẩm chuẩn của GreenLight (`rh2vaporDens` và `vaporDens2pres`).
2. **Nhiệt độ bức xạ bầu trời (`tSky`):** Không lấy giá trị giả định ôn đới mà tính trực tiếp theo công thức phát xạ bầu trời quang của Berdahl & Martin (1984) từ điểm sương `dew_point_2m`, kết hợp hiệu chỉnh độ phủ mây ước lượng từ tỉ số bức xạ trực tiếp trên tổng bức xạ ban ngày.
3. **Nhiệt độ đất ngoài trời (`tSoOut`):** Hàm `load_weather_data` mặc định của `GreenLight-Gym2` sử dụng hàm hình sin `soilTempNl` với nhiệt độ trung bình $10^\circ\text{C}$ của Hà Lan. Pipeline đã thay thế hàm này bằng chuỗi `soil_temperature_0_to_7cm` thực tế của Nha Trang thông qua giao diện `WeatherRepository`, bảo đảm trao đổi nhiệt qua nền đất phản ánh đúng khí hậu nhiệt đới.
4. **Nồng độ $\text{CO}_2$ ngoài trời (`co2Out`):** Cố định nền khí quyển $420\text{ ppm}$ và quy đổi sang mật độ $\text{mg/m}^3$ theo phương trình khí lý tưởng phụ thuộc nhiệt độ ngoài trời.
5. **Nội suy bảo toàn đơn điệu:** Dùng phép nội suy Hermite từng mảnh (PCHIP) từ lưới 1 giờ xuống lưới 5 phút theo từng năm, kẹp không âm đối với bức xạ mặt trời và tốc độ gió, kẹp độ ẩm trong `[0, 100]%`.

### 2.2. Bộ tích phân lai an toàn và khởi tạo nhiệt đới (`integrator.py`)

Khi thử nghiệm bộ giải CVODES/BDF mặc định của CasADi trên khí hậu nắng nóng Nha Trang, quá trình tích phân gặp lỗi hội tụ `CV_CONV_FAILURE` tại những thời điểm nhiệt độ mái trong (`x[5]`) tiệm cận nhiệt độ khoang trên (`x[3]`), do biểu thức gốc `ca.constpow(ca.fabs(x[3] - x[5] + 1e-10), 1/3)` trong `GreenLight-Gym2` tạo đạo hàm `NaN` trong ma trận Jacobian ký hiệu. Để **không chỉnh sửa mã nguồn gốc của `GreenLight-Gym2`** và **không làm sai lệch phương trình vật lý**, lớp `HybridGreenLightIntegrator` trong [integrator.py](file:///home/lvhoaa01/Projects/dataS_NC/scripts/integrator.py) giữ nguyên bộ giải CVODES/BDF làm bước chính (>97% số bước) và tự động chuyển sang `scipy.integrate.solve_ivp(..., method="BDF")` (tính Jacobian bằng sai phân hữu hạn trên chính hàm ODE gốc) tại các bước gặp điểm kỳ dị đạo hàm. Kết quả chạy toàn bộ 8 năm (280.512 bước) ghi nhận **0 bước thất bại**.

Đồng thời, hàm `init_tropical_state` khởi tạo vector 28 trạng thái từ nhiệt độ và áp suất hơi thực tế đầu năm của Nha Trang (thay cho ngưỡng lạnh $16.5^\circ\text{C}$ mặc định châu Âu), kết hợp chạy khởi động 3 ngày (`288` bước) trên chính dữ liệu ngày đầu năm của từng năm rồi loại bỏ phần khởi động trước khi ghi dữ liệu. Cách làm này vừa ổn định trạng thái nhiệt–ẩm ban đầu, vừa loại trừ hoàn toàn rò rỉ dữ liệu xuyên biên năm và xuyên biên tập.

### 2.3. Thiết kế bộ điều khiển nhà kính nhiệt đới (`controller.py`)

Bộ điều khiển `TropicalGreenhouseController` trong [controller.py](file:///home/lvhoaa01/Projects/dataS_NC/scripts/controller.py) vận hành theo luật tỷ lệ nông học trên 4 cơ cấu chấp hành chủ động thuộc `[0, 1]`, phù hợp với khí hậu Nha Trang (hai cơ cấu sưởi `uBoil` và màn che tối `uBlScr` được cố định bằng `0`):
- **`u_roof_vent` (Thông gió mái):** Mở tỷ lệ khi $T_{\text{air}}$ tăng từ $25.5^\circ\text{C}$ đến $30.0^\circ\text{C}$, hoặc tăng thông gió khi $RH_{\text{air}}$ vượt $84\%$ (chỉ hút ẩm khi không khí ngoài trời có áp suất hơi thấp hơn trong nhà hoặc khi $RH_{\text{air}} > 88\%$), đồng thời giảm mở cửa mái khi nhiệt độ xuống dưới $22.0^\circ\text{C}$.
- **`u_thermal_screen` (Màn che nắng / giữ nhiệt):** Ban ngày khi $T_{\text{air}} > 27.5^\circ\text{C}$ và bức xạ ngoài trời vượt $550\text{ W/m}^2$, đóng một phần màn (tối đa `0.55` để không cản hoàn toàn đối lưu thoát nhiệt qua cửa mái); ban đêm mát ($T_{\text{air}} < 21.0^\circ\text{C}$ và $RH < 86\%$) đóng nhẹ để giữ nhiệt.
- **`u_lamp` (Đèn bổ sung quang hợp):** Chỉ kích hoạt trong khung ban ngày `06:00–17:45` khi bức xạ ngoài trời giảm dưới $160\text{ W/m}^2$ (trời âm u, mưa bão), tổng bức xạ tích lũy trong ngày chưa vượt $14\text{ MJ/m}^2$ và nhà kính không bị quá nhiệt ($T_{\text{air}} < 30.5^\circ\text{C}$).
- **`u_co2` (Châm $\text{CO}_2$):** Bổ sung $\text{CO}_2$ hướng tới ngưỡng $800\text{ ppm}$ vào ban ngày khi có ánh sáng quang hợp và độ mở thông gió mái dưới $0.70$, nhằm tránh thất thoát khí $\text{CO}_2$ ra ngoài.

### 2.4. Cấu trúc phân tầng dữ liệu $E_1$ và $E_2$

Bộ dữ liệu được lưu tại [dataset/](file:///home/lvhoaa01/Projects/dataS_NC/dataset) dưới cả hai định dạng `CSV` và `Parquet`, với 43 cột được mô tả chi tiết trong [DATA_DICTIONARY.csv](file:///home/lvhoaa01/Projects/dataS_NC/dataset/DATA_DICTIONARY.csv):
- **Tầng $E_1$ (`base_splits/`, 24 cột):** Gồm 3 cột định danh (`timestamp`, `episode_id`, `split`), 6 biến trạng thái trong nhà (`air_temperature`, `air_humidity`, `co2_air`, `soil_temperature`, `canopy_temperature`, `indoor_par`), 5 biến thời tiết ngoài trời, 4 nhãn điều khiển thiết bị ngoại vi và 6 chỉ số đánh giá vi khí hậu/kinh tế/sinh trưởng (`climate_in_optimal_band`, `heat_stress_flag`, `humidity_stress_flag`, `energy_cost`, `step_reward`, `fruit_dry_weight`).
- **Tầng $E_2$ (`base_domain_splits/`, 43 cột = 24 cột $E_1$ + 19 đặc trưng miền nhân quả):** Tính độc lập trong từng `episode_id` tại mốc $t$ chỉ sử dụng dữ liệu $\le t$:
  - *Nhóm tâm ẩm và cân bằng không khí trong–ngoài (5 đặc trưng):* `vpd_inside_kpa` (FAO-56), `dew_point_inside_c` (Magnus–Tetens), `condensation_margin_c` ($T_{\text{in}} - T_{\text{dew,in}}$), `delta_t_in_out`, `delta_vp_in_out_kpa`.
  - *Nhóm $\text{CO}_2$ và tích lũy quang hợp (2 đặc trưng):* `co2_excess_ambient_ppm`, `par_sum_24h_mj_m2` (cửa sổ trượt nhân quả 96 bước = 24 giờ).
  - *Nhóm biến thiên ngắn hạn (5 đặc trưng):* `temp_change_1h`, `temp_change_3h`, `rh_change_1h`, `rh_change_3h`, `co2_change_1h`.
  - *Nhóm thống kê trượt 24 giờ (3 đặc trưng):* `temp_anom_24h`, `temp_std_24h`, `rh_anom_24h`.
  - *Nhóm chu kỳ lịch tuần hoàn (4 đặc trưng):* `hour_sin`, `hour_cos`, `doy_sin`, `doy_cos`.

---

## 3. Kết quả định lượng

Toàn bộ số liệu dưới đây được trích trực tiếp từ các tệp thống kê kiểm chứng trong [artifacts/dataset/](file:///home/lvhoaa01/Projects/dataS_NC/artifacts/dataset).

### 3.1. Tổng hợp phân chia tập dữ liệu và chỉ số chất lượng điều khiển

**Bảng 1.** Quy mô các tập dữ liệu và tỉ lệ đạt vùng vi khí hậu tối ưu (`split_summary.csv`).

| Tập | Số dòng | Số episode | Khoảng thời gian | Đạt vùng tối ưu (%) | Stress nhiệt ($T>34^\circ\text{C}$) (%) | Stress ẩm ($RH>85\%$) (%) | Chi phí TB (EUR/$\text{m}^2$/bước) | Reward TB |
|---|---:|---:|---|---:|---:|---:|---:|---:|
| `all` | 280.512 | 8 | `2018-01-01` .. `2025-12-31` | 62,26 | 17,38 | 20,17 | 0,000281 | 0,4759 |
| `train` | 175.296 | 5 | `2018-01-01` .. `2022-12-31` | 63,43 | 16,74 | 19,53 | 0,000275 | 0,4781 |
| `val` | 70.176 | 2 | `2023-01-01` .. `2024-12-31` | 61,10 | 19,71 | 19,18 | 0,000268 | 0,4720 |
| `test` | 35.040 | 1 | `2025-01-01` .. `2025-12-31` | 58,73 | 15,85 | 25,31 | 0,000340 | 0,4732 |

Năm `2025` (tập `test`) ghi nhận tỉ lệ stress ẩm cao hơn hẳn (`25,31%` so với `19,53%` ở `train` và `19,18%` ở `val`), kéo tỉ lệ thời gian đạt vùng tối ưu xuống `58,73%` và làm chi phí năng lượng trung bình tăng lên `0,000340 EUR/m²/bước` (do tăng bật đèn và châm $\text{CO}_2$ vào các ngày âm u). Điều này tạo ra một tập kiểm thử độc lập có độ thách thức thực tế cao.

### 3.2. Thống kê mô tả các biến chính trên toàn chuỗi và từng tập

**Bảng 2.** Thống kê mô tả trên toàn bộ 280.512 mốc thời gian (`feature_stats.csv`, dòng `split = all`).

| Biến | Đơn vị | Trung bình | Độ lệch chuẩn | Min | P05 | Trung vị | P95 | Max |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `air_temperature` | °C | 29,6466 | 4,5239 | 18,4921 | 22,8021 | 29,0338 | 38,3576 | 45,1382 |
| `air_humidity` | % | 72,7365 | 14,5650 | 28,2087 | 44,9586 | 75,7809 | 93,3049 | 99,1501 |
| `co2_air` | ppm | 437,2143 | 41,5616 | 385,3864 | 421,8586 | 426,7637 | 503,4653 | 816,9769 |
| `soil_temperature` | °C | 35,5991 | 6,5566 | 20,9847 | 25,8785 | 34,8071 | 48,0299 | 55,2431 |
| `canopy_temperature` | °C | 31,1174 | 5,9106 | 18,4869 | 22,6798 | 30,0576 | 42,6516 | 47,8882 |
| `indoor_par` | W/$\text{m}^2$ | 49,4018 | 64,1874 | 0,0000 | 0,0000 | 4,2287 | 177,8663 | 223,7556 |
| `vpd_inside_kpa` | kPa | 1,3272 | 1,0874 | 0,0224 | 0,1900 | 0,9592 | 3,6956 | 6,7265 |
| `condensation_margin_c` | °C | 5,8682 | 3,9453 | 0,1399 | 1,1442 | 4,7076 | 14,0454 | 22,5362 |
| `delta_t_in_out` | °C | 2,8115 | 1,9500 | -1,7818 | 0,0650 | 2,3311 | 6,7150 | 10,5434 |
| `par_sum_24h_mj_m2` | MJ/$\text{m}^2$ | 4,2640 | 1,0229 | 0,0000 | 2,2848 | 4,3785 | 5,6413 | 6,1568 |

### 3.3. Thống kê hoạt động của các cơ cấu chấp hành

**Bảng 3.** Thống kê cường độ và tỉ lệ thời gian kích hoạt thiết bị ngoại vi (`actuator_summary.csv`).

| Thiết bị | Tập | Mức trung bình | Tỉ lệ bật (> 0,05) (%) | Tỉ lệ mạnh (> 0,50) (%) | TB ban ngày | TB ban đêm |
|---|---|---:|---:|---:|---:|---:|
| `u_roof_vent` | `all` | 0,7432 | 97,36 | 77,66 | 0,8565 | 0,6300 |
| `u_thermal_screen` | `all` | 0,0461 | 15,30 | 2,38 | 0,0922 | 0,0000 |
| `u_lamp` | `all` | 0,0286 | 4,08 | 2,93 | 0,0572 | 0,0000 |
| `u_co2` | `all` | 0,0239 | 7,72 | 0,82 | 0,0478 | 0,0000 |
| `u_roof_vent` | `test` | 0,7307 | 97,23 | 77,39 | 0,8353 | 0,6261 |
| `u_thermal_screen` | `test` | 0,0404 | 13,96 | 1,80 | 0,0808 | 0,0001 |
| `u_lamp` | `test` | 0,0345 | 4,97 | 3,46 | 0,0690 | 0,0000 |
| `u_co2` | `test` | 0,0298 | 9,49 | 1,06 | 0,0595 | 0,0000 |

Tất cả 4 cơ cấu chấp hành đều có tín hiệu kích hoạt có ý nghĩa và ổn định giữa các tập `train`, `val`, `test`: thông gió mái mở thường xuyên nhất để giải nhiệt khí hậu nhiệt đới (`74,32%` công suất trung bình), màn che nắng kích hoạt `15,30%` thời gian vào các buổi trưa nắng gắt, trong khi đèn bổ sung (`4,08%`) và van $\text{CO}_2$ (`7,72%`) chủ yếu hoạt động vào các giờ sáng sớm hoặc ngày mưa âm u.

---

## 4. Minh họa trực quan và diễn giải khoa học

### 4.1. Đặc trưng khí tượng Nha Trang và đáp ứng nhiệt trong nhà kính

![Đặc trưng khí tượng theo tháng và nhiệt độ trong nhà kính](../../artifacts/dataset/fig_01_weather_nhatrang_seasonal.png)

**Hình 1.** Diễn biến khí hậu theo 12 tháng tại Nha Trang giai đoạn 2018–2025: (a) nhiệt độ không khí ngoài trời trung bình kèm dải phân vị P5–P95 và nhiệt độ trong nhà kính trung bình; (b) bức xạ ngắn ngoài trời và độ ẩm tương đối ngoài trời trung bình theo tháng.

**Phân tích:** Hình 1(a) cho thấy khí hậu Nha Trang có nền nhiệt cao quanh năm (`23,51°C` vào tháng 1 đến `29,46°C` vào tháng 6) và nhiệt độ trung bình trong nhà kính luôn cao hơn ngoài trời khoảng `1,25°C` đến `3,45°C` do hiệu ứng lồng kính tích nhiệt ban ngày. Hình 1(b) phản ánh rõ hai mùa tương phản đặc trưng miền Trung: mùa khô nắng gắt tập trung từ tháng 3 đến tháng 8 (bức xạ trung bình đạt đỉnh `260,37 W/m²` ở tháng 4, độ ẩm ngoài trời quanh `77–79%`), còn mùa mưa mát rơi vào tháng 10–12 (bức xạ giảm xuống `139,85 W/m²` ở tháng 12 trong khi độ ẩm tăng đạt `86,30%` ở tháng 11). Đây là cơ sở vật lý giải thích vì sao bài toán điều khiển phải chuyển chế độ linh hoạt theo mùa.

### 4.2. Chuỗi thời gian đa biến và phản ứng thiết bị trong hai tuần đối lập

![Chuỗi thời gian 7 ngày mùa khô nóng và mùa mưa mát](../../artifacts/dataset/fig_02_greenlight_7day_trajectories.png)

**Hình 2.** Quỹ đạo mô phỏng chi tiết 7 ngày liên tiếp ở bước 15 phút trong mùa khô nóng (10–16/06/2024, cột trái) và mùa mưa mát (18–24/11/2024, cột phải): (a, b) nhiệt độ trong nhà so với ngoài trời và vùng tối ưu; (c, d) độ ẩm tương đối và VPD; (e, f) nồng độ $\text{CO}_2$ và bức xạ PAR trên tán; (g, h) tín hiệu điều khiển 4 thiết bị ngoại vi.

**Phân tích:** Trong tuần nắng nóng tháng 6 (cột trái), dù cửa thông gió mái `u_roof_vent` đã mở gần như tối đa (`0,83–1,00`) và màn che nắng `u_thermal_screen` đóng tới `0,55` vào giữa trưa, nhiệt độ trong nhà vẫn vượt ngưỡng tối ưu $34^\circ\text{C}$ lên đỉnh hơn $43^\circ\text{C}$, kéo theo độ ẩm giảm xuống dưới `35%` và chỉ số VPD tăng vọt vượt $5\text{ kPa}$ — dấu hiệu stress nhiệt–khô điển hình khi không có hệ thống làm mát chủ động (cooling pad). Ngược lại, ở tuần mùa mưa tháng 11 (cột phải), biên độ nhiệt dịu hơn (`25–33°C`), cửa thông gió khép bớt vào ban đêm và sáng sớm (`~0,15–0,30`), tạo điều kiện cho van `u_co2` bổ sung $\text{CO}_2$ lên mức `650–760 ppm` vào buổi sáng và đèn `u_lamp` bật tự động ở ngày thứ 5–6 khi trời nhiều mây khiến bức xạ mặt trời suy giảm.

### 4.3. Hồ sơ chu kỳ ngày–đêm theo mùa

![Hồ sơ chu kỳ ngày đêm 24 giờ theo mùa](../../artifacts/dataset/fig_03_diel_profiles_by_season.png)

**Hình 3.** Biên dạng ngày–đêm 24 giờ (đường trung vị và khoảng tứ phân vị IQR) giữa mùa khô nóng (tháng 5–8) và mùa mưa mát (tháng 11–1): (a) nhiệt độ trong nhà; (b) độ ẩm tương đối; (c) VPD trong nhà; (d) nồng độ $\text{CO}_2$.

**Phân tích:** Hình 3 khẳng định phần lớn phương sai của các biến môi trường nằm ở chu kỳ ngày–đêm 24 giờ: nhiệt độ và VPD đạt đỉnh vào `12:00–14:00` rồi giảm dần về rạng sáng, nghịch pha với độ ẩm tương đối. Ở Hình 3(d), đỉnh $\text{CO}_2$ tập trung rõ vào hai khung chuyển tiếp sáng (`07:00–09:00`) và cuối chiều (`17:00–18:00`) trong mùa mưa mát — đây chính là các khung giờ ánh sáng đủ kích hoạt quang hợp nhưng nhiệt độ chưa quá cao nên cửa thông gió chưa mở hết, cho phép châm $\text{CO}_2$ hiệu quả mà không bị thất thoát.

### 4.4. Quy luật kích hoạt thiết bị ngoại vi theo giờ và theo tháng

![Biên dạng kích hoạt thiết bị theo giờ và theo tháng](../../artifacts/dataset/fig_04_actuator_behavior_analysis.png)

**Hình 4.** Hành vi điều khiển 4 thiết bị ngoại vi trên toàn bộ 8 năm: (a) mức điều khiển trung bình theo giờ trong ngày; (b) tỉ lệ thời gian kích hoạt (> 0,05) theo 12 tháng.

**Phân tích:** Hình 4(a) xác nhận sự phân tách vai trò rõ ràng theo thời gian trong ngày: đèn bổ sung `u_lamp` xuất hiện hai đỉnh ở đầu sáng (`06:00–08:00`) và cuối chiều (`16:30–17:45`) khi mặt trời thấp; van `u_co2` đạt đỉnh vào sáng sớm (`06:30–09:30`) trước khi `u_roof_vent` mở to; và màn che `u_thermal_screen` chỉ hoạt động tập trung quanh `10:00–15:00`. Hình 4(b) cho thấy tính bù trừ theo mùa rõ nét: từ tháng 3–8 màn che nắng đạt đỉnh kích hoạt (`~17–23%`), còn từ tháng 11–2 đèn và $\text{CO}_2$ tăng mạnh lên `13–24%` thời gian kích hoạt. Phân bố đa dạng này rất thuận lợi để huấn luyện và kiểm chứng các mô hình ra quyết định ở Kiến trúc 3 và 4.

### 4.5. Tính nhất quán giữa các tập chia và cấu trúc tương quan đặc trưng miền $E_2$

![Phân phối giữa các tập và ma trận tương quan E2](../../artifacts/dataset/fig_05_split_consistency_and_domain_corr.png)

**Hình 5.** (a) So sánh phân phối các biến chính sau chuẩn hóa z-score theo `train` giữa ba tập `train`, `val` và `test`; (b) ma trận tương quan Pearson trên tập `train` giữa các đặc trưng miền $E_2$ tiêu biểu, trạng thái môi trường và tín hiệu thiết bị ngoại vi.

**Phân tích:** Ở Hình 5(a), trung vị và dải tứ phân vị của bốn biến chính giữ được sự đồng nhất hợp lý giữa `train` và `val`, trong khi tập `test` (2025) dịch chuyển nhẹ theo hướng ẩm hơn và mát hơn (`RH_air` tăng, `VPD` giảm nhẹ), đúng với bản chất dịch chuyển phân phối liên năm thực tế. Ở Hình 5(b), các đặc trưng miền $E_2$ thể hiện mối liên hệ vật lý chặt chẽ và trực tiếp với quyết định thiết bị: `vpd_inside_kpa` và `condensation_margin_c` tương quan rất mạnh với nhiệt–ẩm (`|r| = 0,93–0,99`) và có tương quan dương rõ rệt với `u_roof_vent` (`r = 0,53–0,55`) và `u_thermal_screen` (`r = 0,67–0,70`); chênh lệch nhiệt độ trong–ngoài `delta_t_in_out` tương quan mạnh với quyết định đóng màn che (`r = 0,68`); còn `par_sum_24h_mj_m2` tương quan âm với quyết định bật đèn (`r = -0,26`), đúng với cơ chế bù DLI nhân quả.

---

## 5. Kiểm chứng toàn vẹn và hạn chế

### 5.1. Kết quả kiểm chứng độc lập

Kịch bản [verify_dataset.py](file:///home/lvhoaa01/Projects/dataS_NC/scripts/verify_dataset.py) viết hoàn toàn bằng thư viện chuẩn Python (không dùng `numpy`/`pandas`) đã kiểm tra toàn bộ **280.512 dòng** dữ liệu và xác nhận **ALL CHECKS PASSED**:
- Không tồn tại giá trị rỗng, `NaN` hoặc `Inf` ở bất kỳ ô nào trên cả 6 tệp `CSV` (`train`, `val`, `test` của $E_1$ và $E_2$).
- Lưới thời gian 15 phút liên tục, đơn điệu tăng trong từng `episode_id`, không trùng khóa `(episode_id, timestamp)` và không chồng lấn năm giữa `train` (`2018–2022`), `val` (`2023–2024`) và `test` (`2025`).
- Toàn bộ 24 cột $E_1$ trong `base_domain_splits/` khớp nguyên văn `base_splits/`.
- Tính toán lại độc lập toàn bộ **19 đặc trưng miền nhân quả $E_2$** trên cả 280.512 dòng cho sai số tuyệt đối lớn nhất là **`5.000e-07`** (thuần túy do làm tròn 6 chữ số thập phân), khẳng định không có rò rỉ tương lai.
- Toàn bộ 31 tệp dữ liệu, mã nguồn pipeline và thống kê đầu ra đã được băm SHA-256 và đối chiếu khớp trong [manifest_sha256.json](file:///home/lvhoaa01/Projects/dataS_NC/dataset/manifest_sha256.json).

### 5.2. Các giới hạn trung thực của phương pháp

1. **Cấu hình nhà kính gốc của GreenLight là nhà kính kính Venlo thương mại:** Bộ tham số vật lý mặc định trong `GreenLight-Gym2` đại diện cho nhà kính trồng cà chua quy mô công nghiệp (chiều cao mái, công suất đèn, nhiệt dung sàn). Khi triển khai sang mô hình nhà kính thực nghiệm cỡ nhỏ tại địa phương, cần hiệu chuẩn lại nhóm tham số kích thước và truyền nhiệt với dữ liệu đo thực tế.
2. **Không có biến độ ẩm đất (`soil_moisture`) và máy bơm tưới (`pump`):** Theo đúng thiết kế của mô hình GreenLight (trồng giá thể thủy canh/tưới nhỏ giọt tối ưu), trạng thái độ ẩm giá thể không nằm trong vector 28 trạng thái. Nhiệt độ vùng rễ vẫn được theo dõi qua `soil_temperature` (`tSo1`).
3. **Nắng nóng cực đoan mùa hè khi thiếu cơ cấu làm mát chủ động:** GreenLight chuẩn không bật hệ thống dàn làm mát bay hơi (pad-and-fan) hay phun sương hạ nhiệt, nên vào các buổi trưa tháng 5–8 tại Nha Trang nhiệt độ mô phỏng bên trong có thể vượt `40°C` ngay cả khi mở thông gió mái 100%.

---

## 6. Đề xuất bước tiếp theo

Sau khi người dùng rà soát và duyệt bộ dữ liệu mới này, đề xuất triển khai các bước tiếp theo theo đúng cấu trúc luận văn/dự án:
1. **Xây dựng tầng đặc trưng ngữ nghĩa $E_3$ bằng Ontology OWL/SWRL:** Mã hóa tri thức nông học nhiệt đới (ngưỡng stress nhiệt, stress VPD, nguy cơ nấm bệnh sương đọng từ `condensation_margin_c`, tính khả thi mở thông gió từ `delta_t_in_out` và `delta_vp_in_out_kpa`) thành bộ dữ liệu `base_semantic_splits/` có khả năng truy vết giải thích.
2. **Huấn luyện và đối sánh ma trận mô hình $3 \times 3$ (`LSTM` / `GRU` / `Mamba` $\times$ $E_1, E_2, E_3$):** Trên bài toán dự báo đa bước (`24h -> 1h` và `24h -> 3h/6h`) phục vụ Kiến trúc 4, đồng thời huấn luyện bộ phân loại/hồi quy chính sách thiết bị ngoại vi trên tập `train`/`val` và chấm điểm độc lập một lần duy nhất trên `test` (2025) cho Kiến trúc 3.
3. **Tích hợp bộ suy luận vào Backend `smartgarden-monitoring/`:** Cập nhật giao diện và API để hiển thị dự báo kết hợp khuyến nghị bật/tắt thiết bị có giải thích theo thời gian thực.
