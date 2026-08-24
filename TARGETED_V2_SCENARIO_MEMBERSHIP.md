# Targeted V2 Scenario Membership

Version: `approved_scenario_membership_v2.0`

Status: `APPROVED_NOT_ACTIVE`

## 1. Phạm vi phê duyệt

Tài liệu này khóa membership cho Targeted Intervention V2 sau hai kiểm toán:

- 07C-A khóa quy tắc lựa chọn xa nhất tuần tự (farthest-point sampling) chỉ dựa trên parameter;
- 07C-B1 chấp nhận 24 set như `LEGACY_APPROVED_DESIGN_UNIVERSE` với provenance limitation bắt buộc và claim `LEVEL_3`.

Phê duyệt này không sửa `targeted_intervention_v2.yaml`, không chạy simulator và không sinh dataset.

## 2. Candidate universe

```text
approved parameter universe = 24
development = 20
held-out = 4
```

Nguồn:

```text
final_approved_parameter_sets_v2.csv
sha256 = b619270408e95eeef350e3a1686d3c8691cf01d5b25428981e5116122f69131a
```

Tập held-out giữ embargo:

- `pa1_full_000_baseline`
- `pa1_full_001`
- `pa1_v2_replacement_003`
- `pa1_v2_replacement_008`

07C-B1 chỉ dùng parameter metadata của bốn ID này để kiểm toán coverage của toàn bộ approved 24; không resolve hoặc đọc trajectory held-out.

## 3. Independent selector

```text
rule_version = scenario_selection_rule_v2.0
rule_commit = b053756fd066126f576eb21aff8ecdddb4843fed
rule_hash = fe678ac33adb68cddf92c34b928602f716f1c2bb488b4e7c2f60fea8ca2371ee
K = 8
```

Selector dùng tâm cố định trong không gian normalized, sau đó maximum-minimum Euclidean distance với equal weights và tie-break theo `parameter_set_id` tăng dần. Nó không nhận RH, physics status, trajectory, support, overlap hoặc model metric.

## 4. Approved scenario IDs

Selection order được khóa nguyên trạng từ 07C-A:

1. `pa1_v2_replacement_002`
2. `pa1_v2_replacement_005`
3. `pa1_full_004`
4. `pa1_full_002`
5. `pa1_full_003`
6. `pa1_full_018`
7. `pa1_full_005`
8. `pa1_full_021`

Không được đổi ID, rerun selector hoặc chỉnh metric để tối ưu downstream outcome.

## 5. TRAIN / VALIDATION split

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

Split này là đúng proposal parameter-space balance đã khóa ở 07C-A; 07C-B1 không tối ưu lại.

## 6. Provenance limitation

```text
UPSTREAM_PARAMETER_UNIVERSE_STATUS = ACCEPT_WITH_LIMITATION
UPSTREAM_BIAS_PRESENT = true
UPSTREAM_BIAS_SEVERITY = HIGH
UPSTREAM_PROVENANCE_BLOCKER = RESOLVED_FOR_CURRENT_LEVEL_3_CLAIM
```

Final 24 không phải random sample. Mười set là replacements được tìm bằng seasonal outcome-dependent gate. Việc chọn 8 độc lập chỉ bảo vệ membership ở tầng 8-of-20; nó không xóa upstream bias ở tầng 24.

## 7. Claims được phép

- “Tập scenario được chọn nhằm phủ không gian tham số trong miền thiết kế tổng hợp legacy đã được phê duyệt.”
- “Tập này là thiết kế thí nghiệm tổng hợp cho action-conditioned model trong selected PA1 simulator domain.”

## 8. Claims bị cấm

- “24 scenario đại diện thống kê cho mọi greenhouse thực.”
- “Các scenario là mẫu không thiên lệch của phân bố tham số PA1 thật.”
- “Physics PASS chứng minh real-greenhouse validity.”
- “Coverage trong legacy universe chứng minh external validity ngoài universe.”

## 9. Trạng thái activation và readiness

```text
ACTIVE_GENERATION_YAML_MODIFIED = false
SIMULATION_EXECUTED = false
DATASET_GENERATED = false
READY_RELEASE = false
TARGETED_V2_DATASET_STATUS = MORE_TARGETED_DATA_REQUIRED
```

Historical fan `clean_3h = 85/96` thuộc old membership. Nó chỉ là blocker lịch sử, không được dùng để thiết kế hoặc tune fan experiment trên approved independent 8.

Milestone sau phải kích hoạt membership này một cách minh bạch, predeclare rule fan mới và chạy bounded pilot trước khi cân nhắc full regeneration.
