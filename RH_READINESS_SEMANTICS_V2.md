# RH Readiness Semantics V2

Version: `targeted_v2_rh_readiness_semantics_v2.0`

Milestone: `07C-B6`

Status: `PREDECLARED_BEFORE_FROZEN_B3_REAUDIT`

## 1. Mục tiêu và claim được bảo vệ

Tài liệu này khóa trước cách diễn giải readiness của frozen Targeted V2 B3 cho
claim `LEVEL_3`, loại dữ liệu `PHYSICS_INFORMED_SYNTHETIC`, phục vụ dự báo có
điều kiện theo action tại horizon `+1h` và `+3h` trong selected PA1 simulator
domain. Nó không nâng claim thành digital twin, hardware validation hoặc đại
diện thống kê cho greenhouse thực.

Semantics V2 tách lỗi cứng (hard failure) khỏi cảnh báo fidelity hạn chế
(limited-fidelity warning). Cả hai được tính độc lập. Một warning được công bố
không thể che một hard failure; ngược lại, warning RH đơn độc không làm một
trajectory hard-valid mất tính đủ điều kiện huấn luyện (training eligibility).

## 2. Nguồn quyết định bất biến

Semantics này triển khai đúng quyết định B5:

```text
PRIMARY_DECISION = D2_RECLASSIFY_GUARD_AS_DOMAIN_WARNING
REMEDIATION_AUTHORIZATION = RH_READINESS_SEMANTICS_REDESIGN
RH_GUARD_VALUE = 0.05
RH_GUARD_ROLE = SIMULATOR_DOMAIN_WARNING
```

B6 không sửa B3 final audit, B4 audit, B5 decision, raw transitions, validation
JSON, physics CSV, active YAML, scenario membership, split, action design hoặc
physics source. B3 vẫn là historical result `26/27 PASS` với
`EVERY_REQUIRED_RUN_PHYSICS_PASS = FAIL`.

## 3. Corpus và canonical keys

Frozen corpus phải giữ nguyên:

```text
RUNS = 168
PAIRS = 144
PERSISTED_ROWS = 20,160
SCORED_ROWS = 8,064
```

Annotation row bao phủ mọi persisted transition và dùng key duy nhất:

```text
(run_id, timestamp_start)
```

Run annotation dùng `run_id`; pair annotation dùng `pair_id`. Không dùng row
index, scenario ID, historical failure ID hoặc model outcome làm classifier.

## 4. Hard scientific validity

`hard_scientific_validity_pass = true` chỉ khi mọi criterion sau PASS:

1. `SCHEMA_VALID`: required columns/keys tồn tại, key duy nhất, row accounting
   đúng và target không thiếu/corrupt.
2. `FINITE_AND_NUMERICALLY_STABLE`: validation output có zero NaN/Inf,
   `output_validation.status = PASS` và không có numerical instability.
3. `NON_RH_PHYSICS_GUARDS_PASS`: mọi existing physics failure ngoài đúng RH
   saturation heuristic đều vắng mặt; soil-temperature guard vẫn là hard gate.
4. `CONSERVATION_PASS`: existing water, vapor và energy conservation audit
   PASS theo tolerance hiện hành.
5. `CAUSAL_VALIDITY_PASS`: controlled causal checks PASS.
6. `TEMPORAL_AND_LIFECYCLE_PASS`: contract, boundary continuity, 504/432/72/48
   lifecycle và no-reset requirements PASS.
7. `ACTION_SEMANTICS_PASS`: assigned plans known at start, realized exposure
   tách riêng, no override/corruption và assigned/realized checks PASS.
8. `NO_LEAKAGE`: feature-role và temporal leakage audit PASS.
9. `PAIR_INTEGRITY_PASS`: mọi required pair liên quan đến run PASS; shared
   controls phải PASS cho tất cả pair tham chiếu.

Aggregate `physics.status = FAIL` không tự động là hard failure nếu và chỉ nếu
danh sách failure chỉ chứa message tổng quát:

```text
RH saturation guard exceeded: <computed_fraction>
```

Message này được chuyển thành warning theo B5. Bất kỳ failure message khác,
criterion hard nào FAIL, hoặc evidence thiếu/không nhất quán đều làm
`hard_scientific_validity_pass = false`. Không được hạ cấp hard gate khác.

## 5. Limited-fidelity warning

Canonical saturation cap là `100.0%`; tolerance giữ nguyên `1e-9`. Giá trị RH
guard giữ nguyên `0.05`; không có threshold mới.

Row target flag áp dụng khi:

```text
is_scored == 1
AND air_humidity_end >= 100.0 - 1e-9
```

Lead-in rows vẫn có annotation và được giữ nguyên làm causal history, nhưng
không phải scored forecast target nên các cờ `*_target_*` của chúng là false.
Semantics không làm mất khả năng audit trạng thái vật lý raw trong lead-in.

Run fraction được tính:

```text
rh_saturation_fraction_scored =
    scored rows with rh_target_at_saturation_cap / scored row count
```

`rh_persistent_saturation_warning = true` khi fraction **lớn hơn** `0.05`, đúng
comparison hiện hành. `limited_fidelity_warning_present = true` nếu run có ít
nhất một scored row warning hoặc persistent warning. Warning không xóa row/run.

## 6. Training eligibility

Run-level:

```text
training_eligible = hard_scientific_validity_pass
```

Scored-row-level:

```text
training_target_eligible =
    is_scored
    AND parent_run.hard_scientific_validity_pass
    AND required_pair_integrity_pass
```

`rh_target_at_saturation_cap`, `humidity_target_limited_fidelity`,
`near_saturation_domain_warning`, `rh_persistent_saturation_warning` và
`limited_fidelity_warning_present` không xuất hiện trong biểu thức eligibility.
Nếu một hard criterion FAIL thì warning không được phép biến row/run thành
eligible. Lead-in rows không phải training targets; việc
`training_target_eligible = false` cho chúng mang reason `NOT_SCORED_HISTORY`,
không phải data rejection.

## 7. Humidity và multivariate target policy

Khi target RH tại cap:

- giữ nguyên `air_humidity_end = 100`;
- đặt `humidity_target_limited_fidelity = true`;
- không drop, impute, jitter, unclip hoặc reconstruct RH lớn hơn 100;
- không dùng latent vapor/condensation để thay target hiện hành.

`WHOLE_TARGET_VECTOR_INVALID = false` nếu hard validity PASS. Bốn target còn lại
(`air_temperature`, `soil_temperature`, `soil_moisture`, `light_lux`) tiếp tục
eligible. Limitation chỉ được gán cho humidity dimension.

## 8. Pair policy

`pair_limited_fidelity_warning_present = true` khi control hoặc intervention
member có warning. Cờ này độc lập với `pair_validation_pass`; warning không tự
invalidate pair. Pair chỉ hard-invalid theo existing pair isolation/history/
axis/causal criteria.

## 9. Reporting `+1h` và `+3h`

Mọi model evaluation sau này phải báo tối thiểu:

- `OVERALL`;
- `NON_SATURATED_TARGETS`;
- `SATURATED_OR_LIMITED_FIDELITY_TARGETS` cho humidity.

Với mỗi scored origin có đủ ba future transitions trong cùng run và scored
region:

- `+1h limited target`: end state của current transition ở saturation cap;
- `+3h limited endpoint`: end state của transition thứ ba ở saturation cap;
- `+3h warning path`: bất kỳ end state trong `t+1`, `t+2`, `t+3` ở cap.

Không cross-run, cross-window hoặc dùng 24h horizon thay cho intended horizons.

## 10. Default feature policy

Mọi flag/provenance field do B6 tạo có:

```text
DEFAULT_MODEL_FEATURE = false
```

Chúng chỉ dùng cho provenance, audit, eligibility và stratified evaluation.
Không tự động đưa vào numerical model input.

## 11. Readiness gate set được khóa

Frozen-corpus re-audit phải đánh giá đúng 32 gate sau. Mọi gate đều là hard
readiness gate; warning presence được account bằng gate 23–28 nhưng bản thân
warning không phải failure.

| # | Gate | PASS criterion |
|---:|---|---|
| 01 | `FROZEN_B3_HASHES_MATCH` | Aggregate, per-run transition/physics/validation và historical B3 audit hashes khớp locked evidence |
| 02 | `EXACT_MEMBERSHIP` | Đúng approved independent 8 |
| 03 | `EXACT_SPLIT` | Đúng TRAIN/VALIDATION 4/4 |
| 04 | `PARAMETER_UNIVERSE_UNCHANGED` | Approved universe count/hash vẫn 24 và khớp B3 |
| 05 | `HELDOUT_TRAJECTORY_ABSENT` | Không held-out trajectory được resolve/load |
| 06 | `YEAR_2025_ABSENT` | Không timestamp/window năm 2025 |
| 07 | `EXACT_RUN_COUNT` | 168 unique runs |
| 08 | `EXACT_PAIR_COUNT` | 144 unique pairs |
| 09 | `EXACT_PERSISTED_ROW_COUNT` | 20,160 rows |
| 10 | `EXACT_SCORED_ROW_COUNT` | 8,064 rows |
| 11 | `EVERY_REQUIRED_RUN_HARD_SCIENTIFIC_VALIDITY_PASS` | 168/168 hard-valid |
| 12 | `EVERY_REQUIRED_PAIR_PASS` | 144/144 pair validations PASS |
| 13 | `CONSERVATION_PASS` | 168/168 existing conservation audits PASS |
| 14 | `CAUSAL_VALIDITY_PASS` | 168/168 controlled causal audits PASS |
| 15 | `TEMPORAL_CONTRACT_PASS` | Existing boundary/transition contract PASS |
| 16 | `LIFECYCLE_CONTINUITY_PASS` | 504/432/72/48, no reset và zero warm-up-only ML rows PASS |
| 17 | `NO_LEAKAGE` | Feature-role/direct/indirect leakage evidence PASS |
| 18 | `ACTION_SEMANTICS_PASS` | Assigned plan/action semantics PASS cho mọi run |
| 19 | `FAN_SUPPORT_PASS` | Authoritative `MATCHED_DELTA_FAN_CLEAN_3H` đạt 96/96 ở mỗi split |
| 20 | `PUMP_SUPPORT_PASS` | Existing authoritative assigned-plan support PASS; raw 96/96, matched 84/84 giữ descriptive limitation |
| 21 | `GROW_LIGHT_SUPPORT_PASS` | Existing authoritative support PASS ở mỗi split |
| 22 | `OVERLAP_PASS` | Mọi actuator/split đạt threshold 0.20 hiện hành |
| 23 | `WARNING_SCHEMA_PREDECLARED` | Hai semantics/schema docs đã commit trước re-audit và hash khớp |
| 24 | `ALL_WARNING_ROWS_DETERMINISTICALLY_ANNOTATED` | Recompute từ raw state khớp annotation, không hardcode expected 23 |
| 25 | `ALL_WARNING_RUNS_DETERMINISTICALLY_ANNOTATED` | Aggregate row flags/fraction khớp run annotations |
| 26 | `LIMITED_FIDELITY_SCOPE_DOCUMENTED` | Summary stratify theo split/scenario/window/actuator/schedule |
| 27 | `HUMIDITY_TARGET_LIMITATION_DOCUMENTED` | Information loss, retained-target policy và degeneracy risk được ghi |
| 28 | `STRATIFIED_REPORTING_POLICY_DEFINED` | `OVERALL`, non-saturated, limited target và `+3h` path policy hiện diện |
| 29 | `NO_SCIENTIFIC_DATA_MODIFIED` | Raw B3 hashes, active config, physics, action design và membership không đổi |
| 30 | `NO_SIMULATION_OR_REGENERATION` | B6 chỉ đọc frozen artifacts; không simulator/generator execution |
| 31 | `FOCUSED_TESTS_PASS` | Focused B6 tests có zero fail |
| 32 | `FULL_REGRESSION_PASS` | Full unittest discovery có zero fail mới |

Nếu bất kỳ gate FAIL hoặc UNKNOWN:

```text
SCIENTIFIC_DATASET_READY = false
RELEASE_AUTHORIZED = false
TARGETED_V2_DATASET_STATUS = REVIEW_REQUIRED
```

Chỉ khi 32/32 PASS:

```text
SCIENTIFIC_DATASET_READY = true
RELEASE_AUTHORIZED = true
TARGETED_V2_DATASET_STATUS = READY_FOR_ACTION_CONDITIONED_MODELING
LIMITED_FIDELITY_WARNINGS_PRESENT = true  # nếu warning được quan sát
RELEASE_PACKAGE_CREATED = false
```

## 12. Re-audit và verification sequence

1. Commit tài liệu semantics/schema này.
2. Chạy đúng một frozen-corpus annotation/re-audit; gates 01–30 được tính, gates
   31–32 ở trạng thái `PENDING_VERIFICATION`.
3. Chạy focused tests và full regression.
4. Finalize duy nhất test evidence cho gates 31–32; không đọc hoặc classify lại
   corpus, không đổi semantics/annotations.
5. Chỉ tạo authorization report nếu toàn bộ 32 gate PASS.

## 13. Post-hoc bias controls

- Không threshold mới; 5% và tolerance `1e-9` giữ nguyên.
- Không rule theo run/scenario/window/failure ID.
- Không filter row có RH=100 khỏi training.
- Không sửa action, physics, membership, split hoặc weather.
- Không model metric hoặc model training.
- Annotation outcome không được dùng để sửa semantics đã commit.
- B3 historical 26/27 và old gate 12 không bị rewrite.
