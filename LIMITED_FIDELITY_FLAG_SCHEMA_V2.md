# Limited-Fidelity Flag Schema V2

Version: `limited_fidelity_flag_schema_v2.0`

Milestone: `07C-B6`

Status: `PREDECLARED_BEFORE_FROZEN_B3_REAUDIT`

## 1. Phạm vi

Schema này định nghĩa metadata cảnh báo fidelity hạn chế (limited-fidelity
warning) tách rời frozen B3 raw trajectories. Annotation không thêm cột vào raw
CSV, không thay target, không phải model feature mặc định và không quyết định
hard validity bằng scenario/run ID.

## 2. Canonical constants

```text
SATURATION_CAP_PERCENT = 100.0
SATURATION_TOLERANCE = 1e-9
PERSISTENT_SATURATION_FRACTION_GUARD = 0.05
DEFAULT_MODEL_FEATURE = false
```

Ba giá trị đầu giữ nguyên implementation/evidence hiện hành; schema không tạo
threshold mới.

## 3. Row annotation

Artifact: `row_fidelity_annotations.csv`

Primary key: `(run_id, timestamp_start)`.

Annotation có đúng một row cho mỗi persisted transition, kể cả lead-in.

| Field | Type | Definition |
|---|---|---|
| `run_id` | string | Frozen B3 run ID |
| `timestamp_start` | string | Canonical transition start timestamp |
| `timestamp_end` | string | Audit-only transition end timestamp |
| `is_scored` | int8 | Frozen B3 scored marker |
| `split` | string | Frozen split |
| `scenario_id` | string | Audit stratum, không dùng classifier |
| `window_id` | string | Audit stratum, không dùng classifier |
| `declared_intervention` | string | Audit stratum |
| `schedule_id` | string | Audit stratum/action level |
| `rh_target_at_saturation_cap` | bool | `is_scored == 1 AND air_humidity_end >= 100 - 1e-9` |
| `humidity_target_limited_fidelity` | bool | Bằng `rh_target_at_saturation_cap` |
| `near_saturation_domain_warning` | bool | Bằng `rh_target_at_saturation_cap` theo D2 |
| `hard_scientific_validity_pass` | bool | Kế thừa hard validity của parent run |
| `required_pair_integrity_pass` | bool | Mọi required pair liên quan đến run PASS |
| `training_target_eligible` | bool | `is_scored AND hard_scientific_validity_pass AND required_pair_integrity_pass` |
| `training_ineligibility_reason` | string | `NONE`, `NOT_SCORED_HISTORY` hoặc hard-failure reason |
| `default_model_feature` | bool | Luôn false |

Scenario/window/action fields chỉ dùng stratified summary; row classifier chỉ
dùng `is_scored`, `air_humidity_end` và hard-valid parent metadata được xác định
từ general validation criteria.

## 4. Run annotation

Artifact: `run_fidelity_annotations.csv`

Primary key: `run_id`.

| Field | Type | Definition |
|---|---|---|
| `run_id` | string | Frozen run ID |
| `split`, `scenario_id`, `window_id` | string | Provenance strata |
| `role`, `declared_intervention`, `schedule_id` | string | Action provenance |
| `scored_row_count` | integer | Scored transitions trong run |
| `rh_saturated_target_count_scored` | integer | Sum row saturation flags |
| `rh_saturation_fraction_scored` | float64 | Count / scored rows |
| `rh_persistent_saturation_warning` | bool | Fraction `> 0.05` |
| `limited_fidelity_warning_present` | bool | Có ít nhất một scored warning hoặc persistent warning |
| `schema_valid` | bool | Required schema/key/accounting PASS |
| `finite_and_numerically_stable` | bool | Existing output audit PASS |
| `non_rh_physics_guards_pass` | bool | Không failure ngoài RH heuristic |
| `conservation_pass` | bool | Existing conservation audit PASS |
| `causal_validity_pass` | bool | Existing causal audit PASS |
| `temporal_and_lifecycle_pass` | bool | Contract/lifecycle PASS |
| `action_semantics_pass` | bool | Assigned action semantics PASS |
| `no_leakage` | bool | Dataset-level leakage PASS áp dụng cho run |
| `required_pair_integrity_pass` | bool | Mọi pair liên quan PASS |
| `hard_scientific_validity_pass` | bool | AND của chín hard criteria |
| `training_eligible` | bool | Bằng `hard_scientific_validity_pass` |
| `hard_failure_reasons` | JSON string | Danh sách criterion FAIL, rỗng khi PASS |
| `default_model_feature` | bool | Luôn false |

Không dùng aggregate `physics.status` đơn độc. Exact RH-only failure message được
warning hóa; mọi other failure message vẫn hard.

## 5. Pair annotation

Artifact: `pair_fidelity_annotations.csv`

Primary key: `pair_id`.

| Field | Type | Definition |
|---|---|---|
| `pair_id` | string | Frozen pair ID |
| `control_run_id`, `intervention_run_id` | string | Frozen pair members |
| `split`, `scenario_id`, `window_id` | string | Provenance strata |
| `declared_intervention`, `schedule_id` | string | Action provenance |
| `pair_validation_pass` | bool | Existing pair validator status |
| `control_limited_fidelity_warning_present` | bool | Control run warning |
| `intervention_limited_fidelity_warning_present` | bool | Intervention run warning |
| `pair_limited_fidelity_warning_present` | bool | OR của hai member warning |
| `pair_hard_scientific_validity_pass` | bool | Pair validation và cả hai runs hard-valid |
| `training_eligible` | bool | Bằng `pair_hard_scientific_validity_pass` |
| `default_model_feature` | bool | Luôn false |

Warning không thay `pair_validation_pass`.

## 6. Stratified summary

`limited_fidelity_summary.json` phải recompute và báo warning theo:

- split;
- scenario;
- weather window;
- declared actuator/intervention;
- schedule/action level.

Mỗi stratum báo scored rows, saturated target rows, affected runs và affected
pairs nếu áp dụng. Empty strata được phép nhưng không được xóa warning rows.

## 7. Horizon annotation/accounting

Summary phải có:

- `plus_1h_limited_target_count`;
- `plus_3h_limited_endpoint_count`;
- `plus_3h_warning_path_count`.

Algorithm dùng ordered `(run_id, timestamp_start)`, chỉ scored origins có đủ ba
future transitions trong cùng run/scored region. Nó không dựa vào B5 expected
count và không ghi thêm feature vào raw corpus.

## 8. Humidity/multivariate policy metadata

```text
HUMIDITY_TARGET_POLICY = RETAIN_ORIGINAL_WITH_LIMITED_FIDELITY_FLAG
MULTIVARIATE_TARGET_POLICY = HUMIDITY_DIMENSION_LIMITED_WHOLE_VECTOR_VALID
DEFAULT_MODEL_FEATURE = false
```

Không impute, drop, jitter, unclip hoặc reconstruct. Mọi evaluation humidity
sau này phải stratify overall/non-saturated/limited-fidelity; `+3h` báo thêm
path warning.

## 9. Determinism và fail-closed behavior

- Duplicate/missing canonical key: hard failure.
- Missing required field hoặc non-finite target: hard failure.
- Unknown validation structure: hard failure, không warning hóa.
- Classifier source không chứa scenario ID hoặc historical failed-run allowlist.
- Annotation recompute phải byte-stable sau canonical CSV serialization.
- B3 raw files luôn read-only; annotation chỉ ghi vào B6 namespace.

## 10. Prohibited uses

Flags không được dùng để:

- xóa saturated rows/runs;
- thay RH target;
- clear numerical/conservation/causal failure;
- tạo action-state threshold hậu nghiệm;
- chọn lại scenario/weather;
- làm numerical model input mặc định;
- mô tả exact condensation dynamics như hardware truth.
