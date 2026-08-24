# 1. Mục tiêu

Milestone 07C-B2 kích hoạt đúng independent 8 đã được phê duyệt, kiểm toán
provenance của fan support gate, khóa một rule chọn timestamp chỉ từ assigned
control plan, chạy control-only sweep và đúng một bounded matched fan pilot.
Milestone không chạy full generation, không tạo release và không train model.

# 2. Checkpoint 07C-B1

Parameter universe giữ nguyên 24 set: 20 development và 4 held-out. Quyết định
U1 chấp nhận đây là `LEGACY_APPROVED_DESIGN_UNIVERSE` với limitation Level 3.
Thiên lệch upstream và lịch sử seasonal preflight vẫn là `HIGH`; physics PASS
không được diễn giải thành tính đại diện thống kê cho nhà kính thực.

Lifecycle được khóa ở 504 giờ physics warm-up, 432 giờ discarded warm-up, 72
giờ persisted lead-in, 48 giờ scored, model lookback tối đa 24 giờ và không
reset state tại persistence boundary.

# 3. Membership activation

Activation dùng nguyên trạng
`approved_scenario_membership_v2.json`; selector 07C-A không chạy lại.

TRAIN:

- `pa1_full_002`
- `pa1_full_004`
- `pa1_full_018`
- `pa1_full_021`

VALIDATION:

- `pa1_full_003`
- `pa1_full_005`
- `pa1_v2_replacement_002`
- `pa1_v2_replacement_005`

Config SHA-256 đổi có kiểm soát từ
`ecdbebbbb7ef1bd04679210415fbc789afd17b918a2a00ce8a7fb0ec55a9c803`
sang
`058090c60f7723e174311b349711b7b5b92e8e606c97cde22512ed1b1e64c610`.
`MEMBERSHIP_ACTIVATION_STATUS = ACTIVE_LOCKED_07C_B2`.

# 4. Old artifact preservation

Trước activation, inventory có content hash được khóa cho `full/`, `pilot/`,
root validation artifacts và 991 output file cũ. Bốn full artifact cũ có
content-inventory SHA-256
`232ad1888aba88c1235fc6d1052015947baf6a52f1559f5eebe5ac8bc79e30b6`.
Kiểm tra sau pilot vẫn khớp từng file/size/SHA-256.

`OLD_FULL_ARTIFACTS_STATUS = LEGACY_OLD_MEMBERSHIP_EVIDENCE` và
`LEGACY_FULL_ARTIFACTS_PRESERVED = true`. Không file nào trong artifact
`full/` hoặc `pilot/` cũ bị overwrite.

# 5. Fan support gate provenance

Commit `11d68d6` khai báo clean-3h minimum 96 cho full TRAIN và VALIDATION lúc
16:31 ngày 23/08/2026. Kết quả Targeted V2 đầu tiên xuất hiện một phút sau ở
`4322d8d`; evidence 85 xuất hiện nhiều giờ sau ở `8a2791a`. Do đó:

`SUPPORT_GATE_PROVENANCE = PREDECLARED`.

Ngưỡng 96 được suy ra từ `4 scenario × 3 window × 2 fan level × 4 episode`.
Overlap minimum `0.20` được khai báo trong cùng commit. Metric cũ dùng assigned
plan, scored intervention rows và unique start trong run; không dùng realized
exposure và duplicate control không inflate count. Hạn chế của metric cũ là
không trừ matched control plan. Ngưỡng 96 được giữ nguyên, không hạ về 85.

# 6. Matched delta support definition

Metric mô tả `RAW_FAN_3H` tách khỏi metric readiness chính
`MATCHED_DELTA_FAN_CLEAN_3H`. Với `k = 0,1,2`:

`delta_U[k] = U_intervention_assigned[k] - U_control_assigned[k]`.

Event clean khi delta dương ở cả ba giờ, assigned pump/grow-light exact giống
control, cùng initial/history state trước first intervention và không đổi axis
khác. `FAN_MIN_DELTA` không phải một numeric prior mới; semantics khóa là
`STRICTLY_POSITIVE_ASSIGNED_DUTY_DIFFERENCE` hay `delta_U > 0`.

# 7. Fan design rule

Rule `fan_control_plan_maximin_v2.0` có canonical hash
`cecc1d663f1207d72494372a762bd16c68d9799a6087863b72fceec974f38585`.
Nó được commit trước baseline simulation. Fan intensity giữ nguyên `0.5` và
`1.0`, bốn episode ba giờ trên mỗi level run, overlay elementwise maximum với
frozen control plan.

Candidate starts là offset 0–45. Eligibility chỉ dùng assigned fan duty của
CONTROL. Điểm đầu gần scored midpoint offset 24 nhất; các điểm sau dùng
sequential temporal maximin, tie chọn timestamp sớm hơn, minimum separation ba
giờ trong cùng run. Selector schema fail closed với mọi sensor/physics/outcome
field.

# 8. Pilot scope predeclaration

Control sweep được khóa trên đủ 8 scenario và cả sáu weather window, tổng 24
context. Pilot được khóa trước trên toàn bộ tám scenario nhưng chỉ hai window:

- TRAIN: `train_humid_stress_2022`;
- VALIDATION: `validation_reference_june_2024`.

Scope này gồm humid/stress và non-humid/reference context, cả hai split và cả
hai fan level. Dự kiến là 8 unique control run, 16 intervention run, 16 pair.

# 9. Control-only sweep

Control sweep hoàn thành đủ 24 context: 12 TRAIN và 12 VALIDATION. Mỗi context
tạo một state-dependent controller trace, freeze exact minute plan, rồi chạy
frozen open-loop replay. Vì vậy có 24 auxiliary trace passes và 24 control replay
được tính là sweep run.

- control run: 24;
- physics PASS: 24;
- physics FAIL: 0;
- failed scenario/window: không có;
- minute plan exact: 24/24;
- replay trajectory exact: 24/24.

Tổng runtime controller trace khoảng 104.88 giây và replay khoảng 97.85 giây.

# 10. Independent-8 physics result

`pa1_full_002`, `pa1_full_003`, `pa1_full_004` đều được giữ và chạy trên đúng
membership độc lập; không scenario nào bị swap theo outcome. Tất cả 24 control
context PASS output-range, conservation, causal, RH và soil guards với lifecycle
504/432/72/48 liên tục.

Kết quả này hỗ trợ khả năng chạy simulator trong weather contexts đã khóa. Nó
không xóa historical bias và không nâng claim vượt Level 3.

# 11. Frozen baseline fan-plan analysis

Exact minute plan được persist dạng gzip cùng hourly assigned plan. Frozen
replay tái tạo chính xác controller trajectory, chứng minh không có thermostat
âm thầm thay đổi future fan actions. Assigned plan được biết trước intervention;
realized exposure tiếp tục là audit field riêng.

Eligible candidate start counts theo split/level:

| Split | Fan level | Min/context | Median/context | Max/context | Tổng |
|---|---:|---:|---:|---:|---:|
| TRAIN | 0.5 | 21 | 22.5 | 46 | 345 |
| TRAIN | 1.0 | 23 | 24.0 | 46 | 374 |
| VALIDATION | 0.5 | 22 | 23.0 | 31 | 305 |
| VALIDATION | 1.0 | 22 | 26.0 | 32 | 321 |

# 12. Fan support feasibility

Tổng eligible starts là 719 TRAIN và 626 VALIDATION. Sau giới hạn đúng bốn slot
mỗi level/context, theoretical matched clean-3h capacity là:

- TRAIN: `96 / 96`;
- VALIDATION: `96 / 96`.

`CONTROL_PLAN_FEASIBILITY = PASS`. Không intervention trajectory nào được dùng
để tính feasibility và không tăng intensity/số pair/episode.

# 13. Intervention pilot

Phase B chỉ chạy sau khi control physics và capacity PASS. Đúng một pilot được
thực thi:

- pilot attempt: 1;
- unique run: 24, gồm 8 shared controls và 16 interventions;
- pair: 16;
- persisted rows: 2,880;
- scored rows: 1,152;
- TRAIN context: 4 humid-stress contexts;
- VALIDATION context: 4 reference-June contexts.

Không có full generation; output mới chỉ nằm trong namespace `b2_pilot/`.

# 14. Raw vs matched clean-3h support

| Split | RAW_FAN_3H | MATCHED_DELTA_FAN_CLEAN_3H | Pilot expected | Full capacity |
|---|---:|---:|---:|---:|
| TRAIN | 32 | 32 | 32 | 96 |
| VALIDATION | 32 | 32 | 32 | 96 |

Mỗi pair có đúng 12 changed assigned-plan rows, tương ứng bốn episode ba giờ.
Count dùng unique `(pair_id, event_start)`; shared control không làm tăng support.
`TRAIN_SUPPORT = PASS`, `VALIDATION_SUPPORT = PASS` trong scope pilot.

# 15. Pair invariants

Toàn bộ 16/16 pair PASS:

- same initial state;
- same state history trước first intervention;
- exact same parameter/weather/window;
- assigned pump plan pair-identical;
- assigned grow-light plan pair-identical;
- fan khác chỉ trong selected episode;
- temporal contract PASS.

Post-simulation state-conditioned overlap là 0.65625 cho TRAIN và 0.38542 cho
VALIDATION, đều lớn hơn minimum 0.20. Overlap chỉ dùng validation sau simulation,
không tham gia timestamp selection.

# 16. Physics / RH validation

24 pilot runs PASS physics và 16 pairs PASS. Xét 40 unique validated trajectory
của control sweep cộng intervention pilot, scored RH saturation fraction có
min/mean/max đều 0; không trajectory nào có saturated scored row. Đây là
validation outcome, không phải tiêu chí chọn timestamp và mục tiêu không yêu cầu
RH saturation phải bằng 0.

Descriptive paired means cho thấy response không được giả định có một dấu cố
định. Ví dụ TRAIN fan level 0.5 có mean ΔRH `+0.00462` percentage point trong khi
level 1.0 có `-0.13533`; tất cả chỉ là audit hậu nghiệm. Bảng đầy đủ nằm ở
`physics_response_summary.json` và không được dùng để sửa rule.

# 17. Limitations

- Fan levels vẫn là simulator intervention priors, chưa phải hardware-calibrated truth.
- Feasibility 96/96 chỉ áp dụng cho approved independent 8 và sáu weather window đã khóa.
- Bounded pilot dùng hai window; nó không thay thế full six-window corpus.
- Upstream parameter-universe bias và historical seasonal-preflight bias vẫn `HIGH`.
- Physics PASS không chứng minh external validity hay statistical representativeness.
- Chưa có sensor observation model; dữ liệu vẫn là `physics_true_state`.
- Không có model training trong milestone này.

# 18. Full-regeneration authorization decision

Sau sửa compatibility bug ở test lịch sử để nhận authorized config transition,
focused tests đạt 42/42 và regression đạt 525 PASS, 0 FAIL, 2 SKIP. Artifact
lịch sử không bị rewrite; test vẫn khóa old hash và chỉ chấp nhận đúng
old-hash → new-hash trong activation record.

Cả 17/17 authorization gates PASS:

`FULL_REGENERATION_AUTHORIZED = true`.

Authorization này không phải full execution. `full_generation_execution_enabled`
vẫn false, `FULL_GENERATION_EXECUTED = false`, `READY_RELEASE = false`, và
`TARGETED_V2_DATASET_STATUS = MORE_TARGETED_DATA_REQUIRED`.

# 19. Hướng công việc tiếp theo

Đề xuất `MILESTONE 07C-B3`: chạy đúng một controlled full regeneration trên
membership/split/rule/hash đã khóa, sau đó thực hiện final Targeted V2 readiness
audit. B3 không nên đổi scenario membership, physics, RH threshold, fan levels,
slot count hay timestamp algorithm. Chỉ khi full six-window evidence và mọi
gate cuối PASS mới được xem xét freeze/release dataset; chưa train LSTM trước đó.
