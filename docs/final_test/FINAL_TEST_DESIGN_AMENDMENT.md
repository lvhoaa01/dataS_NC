# PRE-DISCLOSURE FINAL-TEST DESIGN AMENDMENT

## 1. Trạng thái và mục đích

Tài liệu này là **PRE-DISCLOSURE FINAL-TEST DESIGN AMENDMENT**, không phải thiết
kế gốc đã được khai báo từ đầu dự án. Amendment được ban hành ngày 2026-09-10
sau khi kiểm toán phát hiện repository trước đó chỉ khóa temporal domain năm
2025 nhưng chưa khóa exact score starts cho Targeted Intervention Dataset V2.

Tại thời điểm khóa amendment:

- không held-out trajectory nào đã được load;
- không weather/trajectory TEST năm 2025 nào đã được đọc;
- không simulator TEST nào đã chạy;
- không FINAL TEST inference hoặc metric nào đã được tạo;
- model GRUResidual V2.1, preprocessing runtime và physical post-processing đã
  freeze độc lập trước amendment.

Mục đích duy nhất là loại bỏ `WINDOW_SELECTION_AMBIGUOUS` trước disclosure,
không chọn window dựa trên weather severity, target, actuator response hay
model error.

## 2. Held-out scenarios và temporal domain

Bốn scenario đã khóa:

1. `pa1_full_000_baseline`;
2. `pa1_full_001`;
3. `pa1_v2_replacement_003`;
4. `pa1_v2_replacement_008`.

Temporal TEST domain:

`2025-01-01 00:00:00` đến `2025-12-31 23:00:00`.

Timestamp giữ convention naive giống canonical dataset; không tự thêm hoặc
chuyển timezone.

## 3. Calendar rule và exact score starts

Mỗi scenario có đúng một context mỗi tháng, tại ngày 22 lúc 00:00. Exact score
starts là:

1. `2025-01-22 00:00:00`;
2. `2025-02-22 00:00:00`;
3. `2025-03-22 00:00:00`;
4. `2025-04-22 00:00:00`;
5. `2025-05-22 00:00:00`;
6. `2025-06-22 00:00:00`;
7. `2025-07-22 00:00:00`;
8. `2025-08-22 00:00:00`;
9. `2025-09-22 00:00:00`;
10. `2025-10-22 00:00:00`;
11. `2025-11-22 00:00:00`;
12. `2025-12-22 00:00:00`.

Rationale được khóa trước disclosure:

- đúng một context cho mỗi tháng, phủ calendar year mà không xếp hạng tháng;
- ngày/giờ giống nhau cho mọi scenario;
- không dùng weather, physics PASS/FAIL, target, action response hoặc prediction;
- ngày 22 cho phép toàn bộ 504 giờ warm-up bắt đầu đúng ngày 1 lúc 00:00 của
  cùng tháng.

Không dùng `select_climate_stress_windows.py` để chọn FINAL TEST contexts.

## 4. Lifecycle và interval convention

Lifecycle authoritative được giữ nguyên:

- physics warm-up: 504 giờ;
- discarded warm-up: 432 giờ;
- persisted lead-in: 72 giờ;
- scored interval: 48 giờ;
- maximum model lookback: 24 giờ;
- không reset simulator state tại ranh giới discarded/persisted warm-up.

Với mỗi context:

`simulation_start = score_start - 504 hours`

và scored interval là half-open:

`[score_start, score_start + 48 hours)`.

Do score start luôn là ngày 22, simulation start luôn là ngày 1 của cùng tháng.
Toàn bộ warm-up, persisted lead-in và scored interval của cả 12 context đều nằm
trong năm 2025. Không dùng 2024 làm warm-up.

## 5. Số context và cấu trúc tối đa suy ra từ source

Số context predeclared là:

`4 scenarios × 12 monthly starts = 48 contexts`.

`targeted_intervention_full_b3.py::compute_full_design_expectation()` và
`run_full_candidate()` khóa một shared control cùng sáu schedules
(`pump_low/high`, `fan_low/high`, `grow_light_low/high`) cho mỗi context. Vì vậy,
với một context sinh thành công:

- 1 control run;
- 6 intervention runs;
- 7 unique runs;
- 6 matched pairs;
- 120 persisted rows/run = 72 lead-in + 48 scored;
- 48 scored rows/run.

Nếu cả 48 context thành công, `EXPECTED_MAXIMUM` là:

- 48 control runs;
- 288 intervention runs;
- 336 unique runs;
- 288 matched pairs;
- 40.320 persisted rows;
- 16.128 scored rows.

Actual counts chỉ được ghi sau generation và không được dùng để thay amendment.

## 6. Controller-plan rule

Không tạo controller policy mới. Reuse đúng:

- `ControllerTracePolicy` để chạy deterministic authoritative
  `physics/simulator.py::actuator_schedule()` và ghi exact minute-level plan;
- `AssignedDutyPolicy` để replay exact plan và tạo assigned hourly duty;
- elementwise-max overlay cho intervention theo V2.

Controller rule không có RNG nhưng có thể phụ thuộc current simulator state,
current weather và scenario parameters đúng theo scientific contract. Nó không
được nhận GRUResidual prediction, prediction error, future target hoặc TEST
metric. Binary `pump_state`, `fan_state`, `grow_light_state` không được đổi tên
trực tiếp thành assigned duty fractions; assigned duty phải được tổng hợp qua
`AssignedDutyPolicy.assigned_duties()`.

## 7. Fan timing rule

Reuse nguyên selector `fan_control_plan_maximin_v2.0`, canonical locked-rule
SHA-256:

`cecc1d663f1207d72494372a762bd16c68d9799a6087863b72fceec974f38585`.

Với mỗi scenario × score-start × fan-level, selector:

1. chỉ dùng assigned fan plan của matched CONTROL;
2. xét candidate integer offsets 0–45;
3. chỉ giữ start có positive assigned-duty delta ở cả ba giờ;
4. chọn eligible start gần offset 24 nhất;
5. chọn ba start còn lại bằng sequential temporal maximin;
6. tie-break bằng timestamp sớm hơn;
7. giữ minimum start separation ba giờ.

Selector không dùng sensor outcome, physics status, intervention result,
realized exposure hoặc model prediction. Không có fallback thay ngày/timestamp:
nếu không đủ bốn eligible starts, context ghi generation failure theo mục 8.

## 8. Failure handling và no-substitution rule

Nếu một context predeclared không tạo được valid V2 intervention, fail pair
validator, fail scientific contract hoặc fail authoritative generator
validation:

- ghi `DESIGN_CONTEXT_GENERATION_FAILURE`;
- lưu scenario ID, exact score start, failure stage và deterministic reason;
- vẫn tính context đó trong 48 predeclared contexts của coverage report;
- không thay bằng ngày khác;
- không dịch score start;
- không sửa controller plan, fan offset, intensity, physics hoặc threshold;
- không rerun với một scientific design khác.

Metrics chỉ dùng samples hợp lệ được generator tạo thành công. Final report bắt
buộc công bố predeclared/successful/failed contexts và failure rate. Failure rate
lớn chỉ làm tăng limitation; nó không cấp quyền sửa design sau disclosure.

## 9. End-of-year rule

Context cuối bắt đầu `2025-12-22 00:00:00`; scored interval kết thúc exclusive
tại `2025-12-24 00:00:00`. Không tạo remainder context, partial window, context
sau ngày 22 hoặc dữ liệu năm 2026.

## 10. Giới hạn khoa học

Calendar sampling cho độ phủ theo tháng nhưng không bảo đảm đại diện thống kê
cho mọi weather regime trong tháng hoặc toàn năm. Bốn scenario chỉ đo khả năng
khái quát trong held-out portion của legacy approved synthetic design universe.
Dataset vẫn là physics-informed synthetic, chưa có sensor observation model,
hardware calibration đầy đủ hoặc real-greenhouse validation. Context failure
không được che giấu hoặc thay thế.

Amendment này chỉ giải quyết calendar-design ambiguity. Nó không thay model,
feature contract, simulator physics, scenario membership, lifecycle, action
intensity, fan selector, validation threshold hoặc primary metrics.
