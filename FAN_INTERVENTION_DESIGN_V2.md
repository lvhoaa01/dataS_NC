# Thiết kế fan Targeted V2 được khai báo trước — Milestone 07C-B2

## 1. Mục tiêu

Thiết kế này khóa quy tắc chọn thời điểm fan trước khi xem frozen control plan
của membership mới và trước mọi simulation B2. Mục tiêu là tạo tương phản hành
động ghép cặp (matched action contrast) có thể nhận dạng, không phải ép RH,
nhiệt độ hoặc target đi theo một dấu mong muốn.

`RULE_VERSION = fan_control_plan_maximin_v2.0`.

Canonical SHA-256 của object `locked_rule` là
`cecc1d663f1207d72494372a762bd16c68d9799a6087863b72fceec974f38585`.

## 2. Provenance của support gate

Ngưỡng `minimum_clean_event_count_per_horizon_split = 96` xuất hiện lần đầu ở
commit `11d68d6` lúc 16:31 ngày 23/08/2026. Kết quả Targeted V2 đầu tiên được
commit ở `4322d8d` lúc 16:32; bằng chứng `85` chỉ xuất hiện sau đó ở `8a2791a`
lúc 23:22. Vì vậy:

`SUPPORT_GATE_PROVENANCE = PREDECLARED`.

Con số 96 có derivation trực tiếp từ full design, cho mỗi split:

`4 scenario × 3 window × 2 fan-level run × 4 episode = 96 event`.

VALIDATION dùng cùng minimum 96 vì có cùng số scenario/window/level/episode.
Ngưỡng overlap có trọng số theo sample là `0.20`, được khai báo trong cùng
commit trước outcome. `SUPPORT_THRESHOLD_REVIEW_REQUIRED = false`.

Metric lịch sử dùng assigned fan plan ở scored rows, đếm unique off-to-on start
trong từng intervention run nếu ba giờ liên tiếp đều dương. Nó không dùng
realized exposure và duplicate control không làm tăng count. Hạn chế quan trọng:
metric đó không trừ assigned plan của matched control. Giá trị `85/96` vì vậy
chỉ là `LEGACY_OLD_MEMBERSHIP_EVIDENCE`.

## 3. Hai metric fan tách biệt

`RAW_FAN_3H` là số episode nominal yêu cầu fan trong ba giờ. Metric này chỉ mô
tả lịch yêu cầu.

`MATCHED_DELTA_FAN_CLEAN_3H` là metric readiness chính. Với mỗi event và
`k ∈ {0,1,2}`:

`delta_U[k] = U_intervention_assigned[k] - U_control_assigned[k]`.

Event chỉ clean nếu `delta_U[k] > 0` ở cả ba giờ, assigned pump và grow-light
giống control, cùng scenario/weather/history, và không có axis khác thay đổi.
Đơn vị đếm là unique `(pair_id, event_start_timestamp)`; control không được
đếm như event và không thể inflate metric.

## 4. FAN_MIN_DELTA

Repository không chứa minimum contrast số dương nào ngoài semantics exact
non-equality của pair validator. Vì vậy không phát minh hệ số mới:

`FAN_MIN_DELTA_DEFINITION = STRICTLY_POSITIVE_ASSIGNED_DUTY_DIFFERENCE`.

Nói cách khác, minimum là điều kiện `delta_U > 0`, không phải một numeric prior
mới. Hai intensity đã khóa được giữ nguyên: fan low `0.5`, fan high `1.0`.
Overlay vẫn là elementwise maximum với frozen control plan.

## 5. Input selector và fail-closed schema

Selector chỉ nhận:

- `scenario_id`, `split`, `window_id`, `timestamp_start`;
- `assigned_fan_duty_fraction` của CONTROL;
- static hashes/provenance nếu có.

Schema từ chối field lạ và đặc biệt từ chối RH/humidity, air/soil temperature,
soil moisture, light outcome, physics PASS/FAIL, intervention response, target
delta, realized future fan exposure và model prediction. Selector không được
nhận outcome dưới bất kỳ tên thay thế nào.

## 6. Eligibility và temporal selector

Candidate start là offset giờ nguyên từ 0 đến 45 trong scored interval 48 giờ.
Với mỗi fan level, candidate chỉ eligible nếu:

`max(U_control[k], fan_level) - U_control[k] > 0`

cho cả ba giờ `k = 0,1,2`. Missing hoặc non-finite control-plan value làm
candidate bị từ chối.

Mỗi scenario/window/fan-level cần đúng bốn episode. Điểm đầu là eligible start
gần midpoint ở offset 24 nhất. Các điểm sau dùng lựa chọn xa nhất tuần tự theo
thời gian (sequential temporal maximin). Mọi tie được giải bằng timestamp sớm
hơn. Các episode trong cùng run cách start ít nhất ba giờ và không overlap.
Low/high là hai matched-pair run riêng nên được phép trùng timestamp với nhau.

## 7. Số slot và feasibility gate

Không đổi số slot:

- 2 fan pair run cho mỗi scenario/window: low và high;
- 4 episode ba giờ cho mỗi pair run;
- 24 fan pair cho mỗi split trong full design;
- 96 raw event cho mỗi split.

Phase A phải tìm được đủ bốn eligible start cho cả hai level trong từng một
trong 24 scenario/window context. Maximum theoretical matched clean capacity
phải đạt 96 cho TRAIN và 96 cho VALIDATION. Nếu thấp hơn ở bất kỳ split nào:

`FAN_DESIGN_CAPACITY_INSUFFICIENT` và dừng trước intervention pilot.

## 8. Phase A: control-only sweep

Control sweep bao phủ đủ approved independent 8 và cả sáu weather window đã
khóa, tức 24 context. Nó bắt buộc gồm `pa1_full_002`, `pa1_full_003` và
`pa1_full_004`. Chỉ controller baseline được chạy; plan phút được freeze và
replay sau đó, không chạy thermostat lại cho intervention.

Lifecycle giữ nguyên 504/432/72/48 giờ, lookback 24 giờ, causal continuity và
không reset state. Warm-up-only rows không vào support hoặc ML accounting. Nếu
bất kỳ control trajectory nào fail physics/contract:

`APPROVED_DESIGN_POINT_PHYSICS_REVIEW_REQUIRED` và không chạy Phase B.

## 9. Phase B: bounded matched fan pilot

Pilot được khai báo trước trên toàn bộ tám scenario, với đúng hai window:

- TRAIN: `train_humid_stress_2022`;
- VALIDATION: `validation_reference_june_2024`.

Như vậy pilot gồm cả humid/stress và non-humid/reference context, cả hai split,
hai fan level, 8 unique control run, 16 intervention run và 16 pair. Một frozen
control trajectory mỗi context được dùng chung làm matched control cho hai
level; nó không được nhân đôi để inflate support. Chỉ chạy đúng một pilot.

## 10. Pair invariants và validation

Mỗi pair phải có cùng parameter set, weather forcing, initialization và state
history trước first changed action. Assigned pump/grow-light phải giống exact
trên toàn trajectory. Fan assigned plan chỉ khác ở episode đã chọn. Assigned
plan và realized exposure tiếp tục là hai trường riêng; realized exposure chỉ
dùng audit sau simulation.

Pilot không được đánh giá thành công bằng dấu của RH/temperature/VPD. Các gate
physics, conservation, causal, temporal contract, pair isolation, overlap,
held-out embargo và 2025 embargo vẫn được kiểm tra độc lập.

## 11. Stop conditions

Dừng không tuning nếu membership/provenance/schema/FAN_MIN_DELTA sai, control
physics fail, capacity nhỏ hơn 96, pair causality fail, pilot physics/contract/
overlap fail hoặc regression fail. Chỉ implementation bug rõ ràng mới được sửa
mà không đổi rule hash; không lặp pilot để chỉnh scientific rule.

## 12. Namespace và release

Mọi evidence mới phải nằm trong:

- `artifacts/targeted_intervention_v2/b2_pilot/`;
- `outputs/targeted_intervention_v2/b2_pilot/`.

Không ghi đè `full/` hay `pilot/` cũ. B2 không chạy full generation và không
tạo release. Dù pilot PASS, dataset vẫn `MORE_TARGETED_DATA_REQUIRED`; B2 chỉ
có thể cấp authorization cho milestone sau.
