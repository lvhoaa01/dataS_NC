# 1. Mục tiêu

Milestone 07C-B1 kiểm toán nguồn gốc / lịch sử hình thành (provenance) của 24 bộ tham số đã được phê duyệt và trả lời câu hỏi: tập này có thể được khóa như một `LEGACY_APPROVED_DESIGN_UNIVERSE` với giới hạn tuyên bố rõ ràng hay phải xây lại trước khi tiếp tục Targeted V2.

Ba quyết định được tách riêng:

1. 24 bộ tham số có phải mẫu ngẫu nhiên đại diện thống kê hay không;
2. 24 bộ tham số có dùng được như một miền thiết kế tổng hợp cố định hay không;
3. tập 8 scenario và split 4/4 do 07C-A đề xuất có được phê duyệt hay không.

Kiểm toán này không chạy simulator, không đọc trajectory của tập kiểm tra giữ kín (held-out set), không dùng năm 2025, không sửa cấu hình sinh dữ liệu và không xử lý fan support.

```text
AUDIT_STATUS = AUDIT_COMPLETE
DECISION = U1_ACCEPT_WITH_LIMITATION
```

# 2. Checkpoint

Checkpoint được xác minh trực tiếp từ manifest, artifact và hash khóa:

| Hạng mục | Giá trị xác minh |
|---|---:|
| Approved parameter sets | 24 |
| Development | 20 |
| Held-out | 4 |
| Targeted V2 runs/pairs | 288 / 144 |
| Persisted/scored rows | 34,560 / 13,824 |
| Physics warm-up / discarded / persisted lead-in / scored | 504 / 432 / 72 / 48 giờ |
| Maximum model lookback | 24 giờ |
| Current dataset status | `REVIEW_REQUIRED` |
| Historical TRAIN fan clean 3 h | 85 / 96, `FAIL` |

Hash quan trọng:

- `final_approved_parameter_sets.csv`: `194779c518d07182811449838250b1ce13f62da5634ce50b7b2594fba8ece9b8`;
- `final_approved_parameter_sets_v2.csv`: `b619270408e95eeef350e3a1686d3c8691cf01d5b25428981e5116122f69131a`;
- `SCENARIO_SELECTION_RULE_V2.md`: `fe678ac33adb68cddf92c34b928602f716f1c2bb488b4e7c2f60fea8ca2371ee`;
- `targeted_intervention_v2.yaml`: `ecdbebbbb7ef1bd04679210415fbc789afd17b918a2a00ce8a7fb0ec55a9c803`.

Kết quả 07C-A được xác minh là `CASE_C`: tập 8 hiện hành không khớp tập 8 do selector độc lập tạo ra. Artifact proposal khóa đúng tám ID và split 4/4; 07C-B1 không chạy lại selector và không tối ưu lại split.

# 3. Ba tầng domain / universe / subset

| Tầng | Định nghĩa | Kết luận |
|---|---|---|
| A — `PHYSICAL_PARAMETER_DOMAIN` | Năm khoảng tham số và các constraint cho phép | Miền tổng hợp có giới hạn, hình thành từ nguồn vật lý/kỹ thuật kết hợp pilot outcome; không phải phân bố quần thể đã hiệu chuẩn |
| B — `APPROVED_PARAMETER_UNIVERSE` | 24 vector trong final V2 manifest | Có thiên lệch upstream, nhưng hữu hạn, truy vết được, unique, finite và nằm trong bounds; chấp nhận làm miền thiết kế legacy cho claim Level 3 |
| C — `TARGETED_SCENARIO_SUBSET` | 8 scenario từ 20 development scenario | 07C-A chọn độc lập bằng parameter-only maximin; được phê duyệt trong 07C-B1 |

Việc chấp nhận tầng B không biến nó thành mẫu đại diện cho greenhouse thực. Nó chỉ khóa một tập điểm thiết kế mà dự án có thể mô tả trung thực.

# 4. Nguồn gốc 24 parameter sets

Lineage tái dựng được:

```text
engineering/literature/hardware priors + one-factor pilot outcomes
                         ↓
five bounds + triangular marginal distributions
                         ↓
deterministic constrained LHS, seed 20260816
                         ↓
baseline + raw candidates 1..23
                         ↓
June 30-day outcome gate: 24/24 retained
                         ↓
full-horizon evidence: first six PASS; pa1_full_006 fails RH guard
                         ↓
seasonal preflight of V1: six full-authority + eight seasonal PASS
                         ↓
ten other V1 sets rejected from final V2 eligibility
                         ↓
continue deterministic LHS raw 24..52 until ten seasonal PASS replacements
                         ↓
final V2 universe = 6 full-authority + 8 retained seasonal PASS + 10 replacements
```

Phân loại từng tầng:

| Bước | Phân loại | Tác động thực tế |
|---|---|---|
| Bounds năm trục | `MIXED` | Kết hợp prior vật lý/kỹ thuật với outcome từ pilot |
| Sinh candidate LHS | `INDEPENDENT` | Deterministic, seed cố định, không đọc trajectory |
| Joint rules | `MIXED` | Một coupling vật lý, ba vùng loại outcome-shaped, một physics gate hỗn hợp |
| June preflight approval | `OUTCOME_DEPENDENT` | Policy phụ thuộc outcome, nhưng thực tế không loại candidate nào trong 24 V1 |
| Full-horizon authority | `OUTCOME_DEPENDENT` | Giữ sáu set đã hoàn thành PASS; dừng ở `pa1_full_006` |
| Seasonal filtering | `OUTCOME_DEPENDENT` | Giữ tám V1 seasonal PASS ngoài nhóm full-authority, loại mười set |
| Replacement | `OUTCOME_DEPENDENT` | Sinh tiếp cho tới đủ mười seasonal PASS |
| Final V2 approval | `MIXED` | `FULL_HORIZON_PASS OR (joint PASS AND all seasonal windows PASS)` |

Lịch sử Git xác nhận thứ tự commit:

- `b71d834`: parameter uncertainty, interaction outcomes và joint space xuất hiện cùng commit;
- `0b33384`: deterministic constrained LHS generator;
- `cc7179e`: final parameter physics preflight;
- `568c228`: phê duyệt V1 24 set;
- `998d2fe`: ghi nhận full-generation dừng tại `pa1_full_006`;
- `2928be7`: seasonal multi-window preflight;
- `9964de9`: sinh final V2 manifest và replacements.

# 5. Constrained sampling

Generator V1 dùng:

- phương pháp `constrained_latin_hypercube_sampling`;
- version `pa1_constrained_lhs_v1`;
- seed `20260816`;
- 5 trục liên tục;
- inverse triangular CDF;
- batch size 23;
- 1 baseline + 23 non-baseline.

V1 có chính sách loại bằng joint constraints và physics preflight, nhưng evidence thực tế là:

```text
raw_candidates_generated = 23
joint_constraint_rejects = 0
physics_preflight_rejects = 0
final_approved = 24
```

Đây là điểm phân biệt quan trọng: **policy V1 phụ thuộc outcome, nhưng membership V1 ban đầu không bị thay đổi bởi outcome gate trong lần chạy đã lưu**. Thiên lệch upstream mạnh xuất hiện chủ yếu khi chuyển từ V1 sang final V2.

# 6. Joint parameter rules

| Rule | Phân loại | Cơ sở và thời điểm |
|---|---|---|
| `couple_et_coefficients` | `PHYSICS_MOTIVATED` | `k_R` và `k_D` là một trục ET reduced-form, không identifiable riêng từ pilot |
| `reject_low_cd_high_et_wedge` | `OUTCOME_SHAPED` | Lý do/evidence của rule trích trực tiếp RH outcome tại interaction 001/009/010 |
| `reject_low_cd_high_irrigation_region` | `OUTCOME_SHAPED` | Trích trực tiếp RH outcome tại interaction 004/008 |
| `reject_moderate_low_cd_wet_high_et_corner` | `OUTCOME_SHAPED` | Trích trực tiếp RH outcome tại interaction 011/009 |
| `post_sample_physics_gate` | `MIXED` | Trộn numerical/causal/conservation/soil guards với heuristic RH 5% |

Ba rule `reject_*` được khai báo trước final LHS sampling, nhưng không được khai báo độc lập trước khi nhìn interaction outcome: chính trường `reason` và `evidence` cho thấy chúng được tạo từ outcome. Git không có bản joint rule sớm hơn; rule và interaction artifacts xuất hiện cùng commit `b71d834`.

Bounds riêng lẻ cũng không thuần parameter-only:

- `C_d`: literature/geometry prior cộng one-factor outcome qualification;
- `eta_s`: engineering/root-zone prior, nhưng upper approved subrange được thu hẹp sau temperature outcome;
- `C_s`: thermal-lag engineering prior cộng pilot qualification;
- irrigation: hardware operating envelope cộng pilot qualification;
- `ET_scale`: reduced-form/literature structure cộng pilot qualification.

Do đó tầng A là **bounded synthetic domain**, không phải population domain đã đo hoặc hiệu chuẩn.

# 7. Physics/outcome filtering

June 30-day gate dùng schema/range, finite, causal, conservation, stability, soil-temperature, soil-water pathology và RH saturation fraction `<= 5%`. Cả 24 V1 set đều qua gate này; vì vậy gate không làm thay đổi realized V1 sample.

Full-horizon runner sau đó hoàn thành và giữ `pa1_full_000_baseline` đến `pa1_full_005`, rồi dừng ở `pa1_full_006` vì RH saturation `9.370009%`. Seasonal preflight tiếp tục dùng cùng downstream physics/guard logic trên năm climate windows.

Final V2 có thành phần:

| Nguồn | Số set | Seasonal status |
|---|---:|---|
| V1 full-horizon authority | 2 | PASS |
| V1 full-horizon authority | 4 | FAIL, nhưng vẫn giữ theo full-horizon authority |
| V1 retained | 8 | PASS |
| V2 replacements | 10 | PASS |

Bốn seasonal-fail set vẫn được giữ theo bằng chứng full-horizon giúp final 24 không phải một tập “mọi điểm đều seasonal PASS”. Tuy nhiên điều đó không xóa outcome dependence của quy trình.

# 8. Replacement process

Mười replacement được tạo đúng bằng chính deterministic LHS stream, bắt đầu sau raw candidate 23:

```text
raw candidate range = 24..52
attempts = 29
approved replacements = 10
seasonal preflight rejects = 18
joint constraint rejects = 1 (raw 38, not simulated)
duplicate rejects = 0
```

Approved raw indices:

```text
24, 25, 26, 28, 29, 31, 33, 34, 35, 52
```

Điều kiện dừng trong source là: tiếp tục cho tới khi số replacement PASS bằng số V1 set cần thay, ở đây là 10; có hard bound raw index 500. Vì vậy câu trả lời cho “có phải generate until seasonal preflight PASS không?” là **YES**.

Evidence cho candidate bị từ chối là đầy đủ trong phạm vi stream đã thử:

- CSV lưu đủ 29 attempts;
- 28 joint-valid attempts có 28 validation JSON;
- raw 38 bị joint constraint chặn trước simulation và được ghi reason;
- cả 18 seasonal rejects đều do `RH_GUARD`;
- approval rate là `10/29 = 34.48%` trên mọi attempts, hoặc `10/28 = 35.71%` trên attempts đã simulate.

# 9. Upstream selection bias

Hai loại thiên lệch được tách rõ:

```text
SELECTION_BIAS_WITHIN_24
= lựa chọn 8 từ 20 development scenario
= addressed by locked 07C-A parameter-only rule

UPSTREAM_PARAMETER_UNIVERSE_BIAS
= hình thành chính final 24
= PRESENT_AND_NOT_ERASED
```

`UPSTREAM_BIAS_SEVERITY = HIGH` đối với mọi claim ngẫu nhiên, đại diện thống kê hoặc khả năng khái quát ra ngoài tập đang xét (external validity). Lý do:

- 10/24 final set là replacement được tìm cho tới khi seasonal PASS;
- 18/28 trial đã simulate bị loại chỉ vì RH guard;
- mean normalized irrigation của final V2 giảm `0.1310` so với V1, còn mean normalized `C_d` tăng `0.0540`;
- điểm xa final 24 nhất trong 53 raw points đã quan sát là chính `pa1_full_006`, với normalized distance `0.750509` tới final 24.

Thiên lệch này không thể được “xóa” bằng selector 07C-A. Selector chỉ làm quyết định 8-of-20 độc lập với outcome.

# 10. Parameter-only coverage analysis

Tất cả metric trong mục này chỉ dùng:

```text
C_d, eta_s, C_s_J_K, irrigation_flow_L_h, ET_scale
```

Không dùng RH, trajectory nhiệt độ/đất, physics PASS/FAIL, action response, support hoặc overlap.

## 10.1 Khoảng phủ theo từng tham số

| Tập | `C_d` | `eta_s` | `C_s` | Irrigation | `ET_scale` |
|---|---:|---:|---:|---:|---:|
| Approved 24 normalized span | 0.8669 | 0.9043 | 0.8516 | 0.7207 | 0.8406 |
| Development 20 normalized span | 0.6116 | 0.6800 | 0.8157 | 0.7207 | 0.6880 |
| Independent 8 normalized span | 0.5776 | 0.6800 | 0.8157 | 0.5119 | 0.6880 |

Raw min/max của approved 24:

| Parameter | Min | Max |
|---|---:|---:|
| `C_d` | 0.259879 | 0.650000 |
| `eta_s` | 0.109567 | 0.200000 |
| `C_s_J_K` | 64,453.45 | 90,000.00 |
| `irrigation_flow_L_h` | 5.449289 | 12.656788 |
| `ET_scale` | 1.000000 | 1.252167 |

## 10.2 Khoảng cách chuẩn hóa

| Tập | Min pairwise | Median pairwise | Median nearest neighbor | Max nearest neighbor |
|---|---:|---:|---:|---:|
| Approved 24 | 0.150535 | 0.666482 | 0.334146 | 0.558001 |
| Development 20 | 0.150535 | 0.620466 | 0.314976 | 0.454567 |
| Independent 8 | 0.476150 | 0.684069 | 0.557975 | 0.638679 |
| Original V1 24 | 0.248927 | 0.719022 | 0.330825 | 0.598520 |
| Observed raw stream 0..52 | 0.131806 | 0.703866 | 0.298281 | 0.536648 |

“Khoảng trống lớn nhất” trong development 20, định nghĩa là maximum nearest-neighbor distance, là `0.454567` tại `pa1_full_004`.

Empirical coverage radius được định nghĩa là maximum distance từ một điểm trong **finite reference set đã nêu rõ** tới selected set gần nhất; nó không phải bảo đảm phủ miền liên tục:

- approved 24 phủ observed raw stream 0..52: `0.750509`;
- development 20 phủ approved 24: `0.558001`;
- independent 8 phủ development 20: `0.466034`.

## 10.3 Replacements so với V1

Khoảng cách từ mỗi replacement tới V1 point gần nhất có median `0.300729`, min `0.150535`, max `0.412449`. Median within-group nearest-neighbor của replacements là `0.391035`, so với `0.369364` cho 14 original sets được giữ. Evidence parameter-only này **không cho thấy replacements sụp vào một cluster chặt duy nhất**.

Tuy nhiên distribution shift theo normalized mean là có thật:

| Parameter | Final V2 minus V1 normalized mean |
|---|---:|
| `C_d` | +0.053975 |
| `eta_s` | -0.002104 |
| `C_s` | -0.016752 |
| Irrigation | -0.131018 |
| `ET_scale` | -0.026306 |

Đặc biệt, irrigation dịch xuống rõ nhất. Đây là limitation phải công bố, không phải lý do để sửa lại 24 set hậu nghiệm.

# 11. Claim level của dataset

Ba level được đánh giá như sau:

- `LEVEL_1`: **không được hỗ trợ**. Không có evidence rằng 24 set là mẫu ngẫu nhiên/đại diện thống kê cho mọi greenhouse vật lý hoặc greenhouse thực.
- `LEVEL_2`: dùng được như mô tả phạm vi kỹ thuật — một tập cấu hình tổng hợp đã phê duyệt trong simulator — nhưng không đủ để diễn đạt mục đích dataset cuối cùng một cách đầy đủ.
- `LEVEL_3`: **claim chính phù hợp nhất**. Dataset là corpus thí nghiệm tổng hợp phục vụ action-conditioned model trong miền PA1 simulator đã chọn.

```text
DATASET_CLAIM_LEVEL = LEVEL_3
```

Claim Level 3 yêu cầu giữ nguyên qualifier: `PHYSICS_INFORMED_SYNTHETIC`, fixed legacy design universe, parameter provenance limitation, không population inference và không real-greenhouse validation claim.

# 12. Có thể giữ 24 như legacy design universe hay không?

**Có, với limitation bắt buộc và chỉ cho claim Level 3.**

Lý do đủ để chấp nhận:

1. đủ 24 vector finite, unique và trong declared bounds;
2. generator, seed, constraints, outcomes, replacement attempts và stopping rule đều truy vết được;
3. V1 ban đầu là baseline + 23 LHS points không có realized reject;
4. final 24 vẫn có độ phủ trên cả năm trục, dù bị dịch distribution;
5. final 24 được coi là **fixed design points**, không được coi là sample từ một population;
6. 07C-A đã khóa một selector parameter-only cho tầng 8-of-20;
7. mọi limitation upstream được giữ công khai, không dùng physics PASS để suy ra real-world validity.

Lý do chưa bắt buộc U2:

- mục tiêu hiện tại không phải ước lượng phân bố greenhouse thật;
- một corpus thiết kế thí nghiệm (design of experiments) có thể dùng một tập điểm cố định, miễn claim giới hạn đúng vào tập thiết kế đó;
- evidence cho phép tái dựng chính xác vùng nào bị outcome filtering và mức shift, nên limitation có thể kiểm toán được;
- không có corruption, duplicate hoặc out-of-bound vector.

Quyết định U1 **không** phủ nhận upstream bias và không bảo vệ Level 1/real-world claims.

# 13. Quyết định U1/U2/U3

```text
CASE = U1_ACCEPT_WITH_LIMITATION
UPSTREAM_PARAMETER_UNIVERSE_STATUS = ACCEPT_WITH_LIMITATION
LEGACY_APPROVED_DESIGN_UNIVERSE = ACCEPTED
UPSTREAM_PROVENANCE_LIMITATION = DOCUMENTED
UPSTREAM_PROVENANCE_BLOCKER = RESOLVED_FOR_CURRENT_CLAIM
```

`U2_REBUILD_REQUIRED` không được chọn vì claim Level 3 không cần 24 set là mẫu population và evidence parameter-only cho thấy miền cố định vẫn hữu dụng. `U3_NOT_ENOUGH_EVIDENCE` không được chọn vì provenance, attempts và stopping rule đều xác định được từ source/artifact.

# 14. Independent 8 approval

Không chạy lại selector. 07C-B1 phê duyệt nguyên trạng selection order đã khóa ở 07C-A:

1. `pa1_v2_replacement_002`
2. `pa1_v2_replacement_005`
3. `pa1_full_004`
4. `pa1_full_002`
5. `pa1_full_003`
6. `pa1_full_018`
7. `pa1_full_005`
8. `pa1_full_021`

Rule hash:

```text
fe678ac33adb68cddf92c34b928602f716f1c2bb488b4e7c2f60fea8ca2371ee
```

```text
INDEPENDENT_8_APPROVED = true
SCENARIO_SELECTION_BLOCKER = RESOLVED_FOR_DECLARED_SYNTHETIC_DOMAIN
```

Approval này có điều kiện phạm vi: parameter membership độc lập trong fixed legacy universe; không phải chứng nhận các trajectory tương lai sẽ PASS.

# 15. TRAIN/VALIDATION approval

Split proposal của 07C-A được giữ nguyên, không tối ưu lại và không nhìn outcome.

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

Membership manifest có status `APPROVED_NOT_ACTIVE`. Active `targeted_intervention_v2.yaml` chưa đổi; activation thuộc milestone sau.

# 16. Claims được phép

Các claim được phép:

- “Tập scenario được chọn nhằm phủ không gian tham số trong miền thiết kế tổng hợp legacy đã được phê duyệt.”
- “Dataset là corpus thí nghiệm tổng hợp physics-informed cho action-conditioned modeling trong miền thiết kế PA1 simulator đã chọn.”
- “24 set là fixed legacy design universe với outcome-dependent provenance đã được công bố.”

# 17. Limitations bắt buộc

Các claim bị cấm:

- “24 scenarios đại diện thống kê cho mọi greenhouse thực.”
- “Các scenarios là mẫu không thiên lệch của phân bố tham số PA1 thật.”
- “Physics PASS chứng minh tính hợp lệ của greenhouse thực.”
- “Coverage trong 24 set chứng minh external validity ngoài tập này.”

Limitations bắt buộc:

1. bounds là prior chưa được hiệu chuẩn thành population distribution;
2. 10/24 final set đến từ generate-until-PASS replacement;
3. 18/18 seasonal trial rejects là do RH 5% heuristic;
4. upstream bias vẫn `HIGH` đối với statistical/external-validity claims;
5. independent selector không sửa bias ở tầng 24;
6. independent 8 chưa được chạy với targeted experiment cuối;
7. held-out trajectory vẫn bị embargo và năm 2025 không được dùng.

# 18. Dataset readiness

Scenario membership blocker được giải quyết **chỉ trong declared synthetic domain**. Dataset chưa thể READY vì:

- active dataset vẫn dùng old membership;
- independent 8 chưa được simulate dưới final experiment;
- fan intervention trên independent 8 chưa được thiết kế/kiểm chứng;
- `85/96` chỉ là historical old-membership evidence, không được dùng để tune experiment mới.

```text
TARGETED_V2_DATASET_STATUS = MORE_TARGETED_DATA_REQUIRED
FAN_SUPPORT_BLOCKER_UNTOUCHED = true
SIMULATION_EXECUTED = false
PILOT_EXECUTED = false
FULL_GENERATION_EXECUTED = false
DATASET_GENERATED = false
READY_RELEASE = false
```

# 19. Hướng công việc tiếp theo

Khuyến nghị milestone kế tiếp:

```text
MILESTONE_07C-B2
Activate locked independent membership
+ rule-based clean fan intervention design
+ bounded pilot before any full regeneration
```

Mục tiêu là kích hoạt đúng manifest đã khóa, thiết kế fan intervention bằng rule chung không dùng downstream outcome và chạy pilot có cả context cần tác động lẫn context đối chứng. Không nên rebuild parameter universe, train model, tạo release hoặc thêm sensor noise ở bước này.

Đây chỉ là đề xuất; 07C-B1 không tự động bắt đầu 07C-B2.
