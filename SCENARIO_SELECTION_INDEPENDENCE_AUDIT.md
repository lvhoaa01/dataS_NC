# Kiểm toán độc lập việc lựa chọn scenario — Milestone 07C-A

Ngày kiểm toán: 2026-08-24

Phạm vi: chỉ đọc dữ liệu khoa học hiện có; chỉ tài liệu, mã kiểm toán, test và
artifact kiểm toán mới được phép tạo.

## 1. Mục tiêu

Câu hỏi trung tâm là liệu tám development scenario hiện dùng cho Targeted
Intervention V2 có thể được tái tạo bằng một quy tắc chỉ dựa trên không gian
tham số vật lý, độc lập với RH, physics PASS/FAIL, response của intervention,
support, overlap, target hoặc model metric hay không.

Hai khái niệm phải được giữ tách biệt:

- `HISTORICAL_SELECTION_BIAS`: quy trình cũ đã dùng outcome của simulator;
- `CURRENT_SET_INDEPENDENTLY_REQUALIFIED`: tập hiện tại có được một quy tắc
  độc lập mới chọn lại chính xác hay không.

Bản ghi lịch sử trong các mục 1–7 được hoàn thành **trước** khi chạy selector
độc lập của 07C-A. Kết quả selector sẽ chỉ được điền sau khi
`SCENARIO_SELECTION_RULE_V2.md` được viết và khóa.

## 2. Checkpoint hiện tại

Checkpoint được xác minh trực tiếp từ
`artifacts/targeted_intervention_v2/full/summary.json`,
`validation_summary.json`, run/pair manifest và support CSV:

| Thuộc tính | Giá trị |
|---|---:|
| `PHYSICS_WARMUP_HOURS` | 504 |
| `DISCARDED_WARMUP_HOURS` | 432 |
| `PERSISTED_LEAD_IN_HOURS` | 72 |
| `SCORED_HOURS` | 48 |
| `MAXIMUM_MODEL_LOOKBACK_HOURS` | 24 |
| Runs / pairs | 288 / 144 |
| Persisted / scored rows | 34.560 / 13.824 |
| Physics / pair validation | 288/288 PASS / 144/144 PASS |
| RH failure class | resolved after convergence remediation |
| Dataset status | `REVIEW_REQUIRED` |

Hai blocker được giữ nguyên:

1. TRAIN `fan_state` clean-three-hour support = 85, yêu cầu 96;
2. `HISTORICAL_SEASONAL_PREFLIGHT_SELECTION_BIAS_RISK = HIGH`.

`FAN_SUPPORT_BLOCKER_UNTOUCHED = true`. Milestone này không chạy simulation,
không sinh dataset, không dùng 2025 và không load dữ liệu của tập kiểm tra giữ
kín (held-out set).

## 3. Candidate universe

Manifest cuối `final_approved_parameter_sets_v2.csv` có 24 parameter set duy
nhất, không có ID trùng, vector năm tham số trùng hoặc record nằm ngoài bounds
được tuyên bố trước. Split đã khóa có 20 development và 4 held-out.

Candidate universe của selector 07C-A là **toàn bộ 20 development parameter
set trong final V2 manifest**, không áp dụng `SEASONAL_PREFLIGHT_PASS`:

```text
pa1_full_002
pa1_full_003
pa1_full_004
pa1_full_005
pa1_full_009
pa1_full_010
pa1_full_011
pa1_full_012
pa1_full_017
pa1_full_018
pa1_full_021
pa1_full_023
pa1_v2_replacement_001
pa1_v2_replacement_002
pa1_v2_replacement_004
pa1_v2_replacement_005
pa1_v2_replacement_006
pa1_v2_replacement_007
pa1_v2_replacement_009
pa1_v2_replacement_010
```

Không có candidate nào bị loại vì RH, temperature/soil trajectory, physics,
intervention response, support hoặc overlap.

Một giới hạn lineage quan trọng: final V2 manifest ở upstream đã được xây từ
6 V1 full-horizon passes, 8 V1 seasonal passes và 10 replacements được tìm cho
đến khi seasonal preflight pass. Vì vậy candidate universe do milestone quy
định mang lịch sử outcome-dependent ở cấp manifest. Audit mới chỉ có thể tái
phân loại membership của current 8 **bên trong universe đã khóa này**; nó không
viết lại nguồn gốc lịch sử của 24 parameter set.

## 4. Held-out embargo

Artifact Notebook 05 khóa bốn held-out ID sau:

```text
pa1_full_000_baseline
pa1_full_001
pa1_v2_replacement_003
pa1_v2_replacement_008
```

Split này được tạo trước Targeted V2 bằng lựa chọn xa nhất tuần tự
(farthest-point sampling) trong không gian năm tham số được chuẩn hóa: điểm đầu
xa centroid nhất, sau đó maximin, tie-break ID tăng dần. Đây là tiêu chí
`INDEPENDENT` đối với downstream outcome.

Source split manifest gốc không có trong checkout local, nhưng membership,
SHA-256 nguồn và hai cờ `held_out_paths_resolved=false`,
`held_out_csv_loaded=false` được sao lưu trong artifact FULL của Notebook 05 và
được cross-check với output notebook đã thực thi. Trong 07C-A chỉ các ID ở trên
được đọc làm provenance; không resolve path và không load CSV held-out.

## 5. Lịch sử lựa chọn scenario

Lineage được tái dựng như sau:

```text
24 approved parameter sets trong final V2 manifest
        ↓ split parameter-only đã khóa
20 development / 4 held-out
        ↓ Targeted V2 lọc seasonal_preflight_status == PASS
17 development candidates đủ điều kiện lịch sử
        ↓ central + deterministic maximin trên 5 parameter
8 current Targeted V2 scenarios
        ↓ lấy 4 ID đầu / 4 ID cuối theo thứ tự selector
4 TRAIN / 4 VALIDATION
```

Phân loại từng bước:

| Bước/tiêu chí | Phân loại | Bằng chứng |
|---|---|---|
| Constrained LHS và năm bounds đơn biến | `INDEPENDENT` | chỉ dùng parameter và seed |
| Joint rejection rules trong `joint_parameter_space.yaml` | `MIXED` | biểu thức dùng parameter, nhưng ba vùng được hình thành từ RH outcome |
| V1/V2 parameter eligibility | `OUTCOME_DEPENDENT` | dùng full-horizon hoặc multi-window physics PASS |
| Development/held-out split | `INDEPENDENT` | chỉ dùng năm parameter và ID tie-break |
| Weather stress-window selection | `INDEPENDENT` với scenario outcome | weather-only, tạo trước Targeted V2 |
| `SEASONAL_PREFLIGHT_PASS` filter cho Targeted V2 | `OUTCOME_DEPENDENT` | yêu cầu mọi window physics PASS, gồm cùng RH guard 5% |
| Central/maximin selector sau filter | `INDEPENDENT` có điều kiện | khoảng cách chỉ dùng parameter, nhưng universe đầu vào đã outcome-filtered |
| Toàn pipeline chọn current 8 | `MIXED` | kết hợp filter outcome với distance parameter-only |
| First-4 TRAIN / last-4 VALIDATION | `INDEPENDENT` có điều kiện | không đọc outcome mới nhưng kế thừa membership/order của pipeline `MIXED` |

Selector lịch sử đã được tái tạo bằng chính source hiện hành, không chạy
simulator. Thứ tự là:

```text
pa1_v2_replacement_004
pa1_v2_replacement_006
pa1_full_005
pa1_full_012
pa1_full_017
pa1_full_018
pa1_full_011
pa1_v2_replacement_005
```

Do đó membership đang persisted là:

- TRAIN: `pa1_full_005`, `pa1_full_012`, `pa1_v2_replacement_004`,
  `pa1_v2_replacement_006`;
- VALIDATION: `pa1_full_011`, `pa1_full_017`, `pa1_full_018`,
  `pa1_v2_replacement_005`.

## 6. Vai trò của `SEASONAL_PREFLIGHT_PASS`

`seasonal_stress_preflight.py` chạy năm weather window. Mỗi window có warm-up
30 ngày, score 720 giờ, state handoff liên tục và simulator bước 60 giây. Một
window pass chỉ khi framework validation pass và không có guard violation. Một
parameter set nhận `SEASONAL_PREFLIGHT_PASS` chỉ khi **cả năm** window pass.

Guard bao gồm finite/range, causal, conservation, soil/temperature và
`RH=100%` không quá 5% scored rows. Vì vậy preflight dùng cùng loại physics/RH
outcome về sau làm validation downstream. Scenario fail bị loại khỏi candidate
list Targeted V2 tại `targeted_intervention_generation_v2.py` trước khi gọi
maximin selector.

Preflight được commit ngày 2026-08-16, trước khi Targeted V2 được tạo ngày
2026-08-23. Mục đích ban đầu là multi-season physics qualification và thay thế
parameter set cho final manifest, không phải phản ứng trực tiếp với 14 lỗi của
Targeted V2. Tuy vậy, việc có trước Targeted V2 không làm tiêu chí trở thành độc
lập: nó vẫn đọc simulator outcome và dùng chính RH guard để selection.

Kết luận: `SEASONAL_PREFLIGHT_PASS = OUTCOME_DEPENDENT` và có reuse cùng tiêu
chí cho selection lẫn validation.

## 7. Vì sao có nguy cơ thiên lệch chọn mẫu

Trong 20 development candidates trước filter, 17 được giữ và ba bị loại:

| Scenario bị loại | Window fail | RH saturated rows | Fraction | Guard khác |
|---|---|---:|---:|---|
| `pa1_full_002` | `HUMID_STRESS` | 39/720 | 5,4167% | tất cả PASS |
| `pa1_full_003` | `HUMID_STRESS` | 78/720 | 10,8333% | tất cả PASS |
| `pa1_full_004` | `HUMID_STRESS` | 82/720 | 11,3889% | tất cả PASS |

Số loại theo nguyên nhân trong development universe:

| Nguyên nhân | Số scenario |
|---|---:|
| RH guard | 3 |
| Soil guard | 0 |
| Numerical failure | 0 |
| Parameter validity | 0 |
| Khác | 0 |

Tập 17 được giữ là toàn bộ development IDs ở mục 3 trừ ba ID trên. Vì selector
chỉ thấy 17 điểm đã vượt chính RH screen, khả năng current 8 đại diện cho không
gian parameter đã bị điều kiện hóa bởi downstream outcome. Đây là thiên lệch
chọn mẫu (selection bias), không chỉ là một validation gate độc lập.

```text
HISTORICAL_SELECTION_BIAS = HIGH
```

## 8. Quy tắc lựa chọn độc lập mới

Quy tắc `scenario_selection_rule_v2.0` được predeclare tại
`SCENARIO_SELECTION_RULE_V2.md`, commit `b053756` và SHA-256
`fe678ac33adb68cddf92c34b928602f716f1c2bb488b4e7c2f60fea8ca2371ee`
**trước** khi selector được chạy.

Quy tắc dùng `K=8`; điểm đầu là scenario gần tâm cố định
`(0.5, 0.5, 0.5, 0.5, 0.5)` nhất; mỗi bước sau chọn maximum minimum Euclidean
distance tới tập đã chọn; mọi tie dùng `parameter_set_id` tăng dần. Không có
trọng số và không có field outcome.

## 9. Parameter space và normalization

Selector dùng năm trục vật lý:

```text
C_d, eta_s, C_s_J_K, irrigation_flow_L_h, ET_scale
```

Normalization là `(x - lower) / (upper - lower)` với bounds predeclared tương
ứng: `0.20..0.65`, `0.10..0.20`, `60000..90000`, `5..15`, `1..1.3`. Source
runtime được đối chiếu trực tiếp với `joint_parameter_space.yaml`. Không dùng
min/max của current 8, 17 seasonal-pass candidates hoặc 20 development records.

## 10. Kết quả lựa chọn độc lập

Selection order của rule đã khóa là:

```text
1. pa1_v2_replacement_002
2. pa1_v2_replacement_005
3. pa1_full_004
4. pa1_full_002
5. pa1_full_003
6. pa1_full_018
7. pa1_full_005
8. pa1_full_021
```

Ba trong số này (`pa1_full_002`, `003`, `004`) chính là các development
scenario mà filter lịch sử đã loại bằng RH outcome. Việc chúng xuất hiện là hệ
quả trực tiếp của bỏ outcome filter và phủ parameter space; không phải bằng
chứng mới về physics validity, vì 07C-A không chạy simulator.

## 11. So sánh current 8 vs independent 8

| Nhóm | Sorted IDs |
|---|---|
| Current 8 | `full_005`, `full_011`, `full_012`, `full_017`, `full_018`, `replacement_004`, `replacement_005`, `replacement_006` |
| Independent 8 | `full_002`, `full_003`, `full_004`, `full_005`, `full_018`, `full_021`, `replacement_002`, `replacement_005` |

Intersection chỉ có ba ID: `pa1_full_005`, `pa1_full_018`,
`pa1_v2_replacement_005`.

```text
EXACT_MEMBERSHIP_MATCH = NO
CASE = CASE_C
```

Không áp dụng lập luận “gần giống”; mức trùng là 3/8 và rule exact đã fail.

## 12. Độ phủ không gian tham số

Các metric dưới đây chỉ dùng normalized parameter vectors của 20 development
candidates:

| Metric | Current 8 | Independent 8 |
|---|---:|---:|
| Minimum pairwise distance | 0,381717 | 0,476150 |
| Median pairwise distance | 0,621387 | 0,684069 |
| Coverage radius | 0,454567 | 0,466034 |
| Mean nearest-selected distance | 0,213922 | 0,216413 |

Current 8 có radius/mean-nearest hơi nhỏ hơn, trong khi independent 8 có
separation nội bộ lớn hơn. Đây không phải lý do đổi selector: rule đã predeclare
central-first rồi sequential maximin, không phải global minimization của
coverage radius.

| Parameter | Current normalized span | Independent normalized span |
|---|---:|---:|
| `C_d` | 0,3963 | 0,5776 |
| `eta_s` | 0,5221 | 0,6800 |
| `C_s_J_K` | 0,7178 | 0,8157 |
| `irrigation_flow_L_h` | 0,4477 | 0,5119 |
| `ET_scale` | 0,6061 | 0,6879 |

Khoảng cách nearest-selected của từng development candidate và physical/norm
min/max đầy đủ được lưu trong machine-readable artifact.

## 13. TRAIN / VALIDATION split audit

Vì membership không exact, current 4/4 split và independent 4/4 split không có
cùng universe tám ID:

```text
SPLIT_MATCH = NOT_APPLICABLE
```

Theo fallback metric đã khóa trước selection, proposal 4/4 là:

- TRAIN: `pa1_full_002`, `pa1_full_004`, `pa1_full_018`, `pa1_full_021`;
- VALIDATION: `pa1_full_003`, `pa1_full_005`,
  `pa1_v2_replacement_002`, `pa1_v2_replacement_005`.

Proposal xét mọi partition 4/4 và chỉ dùng coverage radius cùng minimum
pairwise distance. Maximum split radius là 0,665680; imbalance là 0,025870.
Đây chỉ là proposal trong
`artifacts/targeted_intervention_v2/scenario_selection_candidate_v2.json`;
active config không thay đổi.

## 14. Kết luận về current scenario set

```text
CURRENT_SCENARIO_SET_INDEPENDENTLY_REQUALIFIED = false
SCENARIO_RESELECTION_REQUIRED = true
SELECTION_BIAS_BLOCKER = UNRESOLVED
HISTORICAL_SELECTION_BIAS = HIGH
```

Kết luận không nói current trajectories sai physics. Nó chỉ nói current tám
scenario không thể được tái tạo bởi rule đại diện parameter space đã khóa, khi
candidate universe không bị điều kiện hóa thêm bởi downstream outcome.

## 15. Ảnh hưởng tới Targeted V2 readiness

Dataset giữ `REVIEW_REQUIRED`. Không có simulation hoặc dataset generation;
active `targeted_intervention_v2.yaml`, current full artifacts, Canonical V2,
Targeted V1 và M07 V1 giữ nguyên hash. Held-out không được load và 2025 không
được dùng.

Fan support 85/96 vẫn là blocker độc lập và chưa được xử lý. Không có kết quả
nào trong 07C-A được phép tạo READY release.

## 16. Việc cần làm ở Milestone 07C-B

Trước khi redesign fan, phải giải quyết scenario membership/split bằng candidate
manifest độc lập. Cần một milestone sau phê duyệt proposal, cập nhật active
membership theo rule và chỉ khi được phép mới thực hiện bounded pilot. Không
được dùng physics outcome mới để thay đổi selector hoặc quay lại current 8.
