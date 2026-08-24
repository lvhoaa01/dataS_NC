# 1. Mục tiêu

Milestone 07C-B3 thực hiện đúng một lần tái sinh toàn bộ có kiểm soát
(controlled full regeneration), kiểm toán readiness và chỉ đóng băng/phát hành
khi toàn bộ 27 gate PASS. Không train model.

# 2. Pre-run frozen checkpoint

Input được khóa trước simulation tại `artifacts/targeted_intervention_v2/b3_full_candidate/pre_run_freeze_manifest.json`.
Config, membership, parameter manifest, fan rule, physics, weather, generator,
support validator và 48 B2 control-plan files đều được khóa SHA-256.

# 3. Exact membership / split

TRAIN: pa1_full_002, pa1_full_004, pa1_full_018, pa1_full_021.

VALIDATION: pa1_full_003, pa1_full_005, pa1_v2_replacement_002, pa1_v2_replacement_005.

Held-out không được load; năm 2025 không được dùng.

# 4. Full design expectation

Pre-run expectation: 8 scenario,
24 context,
168 unique run,
144 pair,
20160 persisted row và
8064 scored row.

# 5. Execution provenance

Scientific attempt = 1; infrastructure retry = 0; scientific design change = 0.
Mỗi context dùng một control duy nhất chia sẻ cho sáu pair. B3 reuse exact B2
minute plan; không chạy controller khác và không tune sau outcome.

# 6. Run accounting

Actual unique run = 168; persisted/scored row =
20160 / 8064.

# 7. Pair accounting

Pair validation: 144 PASS, 0 FAIL.

# 8. Lifecycle validation

Lifecycle 504/432/72/48 giờ, lookback tối đa 24 giờ, no reset và zero warm-up-only
ML row: `PASS`.

# 9. Physics validation

Run physics: 165 PASS, 3 FAIL.

Ba failure đều chỉ do RH guard và đều là pump intervention trong humid-stress
context; không có failure ở control, fan hoặc grow-light. Conservation, finite/
numerical validation, soil guard, causal checks, assigned-action semantics và
matched-pair validation của cả ba run vẫn PASS. Phân loại chính:
`RH_GUARD_FAILURE`; phân loại tổng hợp: `PHYSICS_FAILURE`; không phải
`IMPLEMENTATION_BUG` hoặc infrastructure failure.

# 10. RH validation

RH guard giữ nguyên 5%. Distribution scored min/mean/max =
0.000000 / 0.002852 / 0.145833;
zero saturation không phải acceptance requirement.

| Run | Scenario / window | Schedule | Control | Intervention | Saturated scored hours |
|---|---|---|---:|---:|---:|
| `b3_run_0036_intervention` | `pa1_full_004` / `train_humid_stress_2022` | `pump_low` | 0.000000 | 0.125000 | 6/48 |
| `b3_run_0037_intervention` | `pa1_full_004` / `train_humid_stress_2022` | `pump_high` | 0.000000 | 0.145833 | 7/48 |
| `b3_run_0100_intervention` | `pa1_full_003` / `validation_humid_stress_2024` | `pump_high` | 0.000000 | 0.083333 | 4/48 |

Matched deltas đi theo pathway đã mô hình hóa: soil moisture tăng khoảng
0.065--0.086, ET tăng khoảng 2.79e-6--3.25e-6 kg/s, vapor density tăng và air
temperature giảm khoảng 0.17--0.20 degC. Condensation sink có hoạt động nhưng
không giữ saturation fraction dưới guard. Các số liệu này chỉ là descriptive
audit; B3 không dùng chúng để tune schedule, đổi threshold hoặc loại run.

# 11. Pump support

TRAIN `PASS`; VALIDATION `PASS`.

# 12. Fan raw support

RAW_FAN_3H: TRAIN 96; VALIDATION 96.

# 13. Fan matched-delta support

Primary `MATCHED_DELTA_FAN_CLEAN_3H`: TRAIN 96/96;
VALIDATION 96/96. Count theo unique
`(pair_id,event_start)`; shared control không inflate.

# 14. Grow-light support

TRAIN `PASS`; VALIDATION `PASS`.

# 15. Overlap

Minimum per-actuator split overlap: TRAIN 0.556424;
VALIDATION 0.503472; threshold 0.20.

# 16. Temporal/data contract

`S_t^- + U_t^assigned -> S_(t+1)^-`: `PASS`. Năm sensor
start/end dùng cùng boundary; `light_lux_start` là pre-command.

# 17. Leakage audit

Assigned actions là future-known plan. Realized exposure chỉ dùng history/audit;
metadata không phải numerical model feature mặc định. Status `PASS`.

# 18. Claim limitations

Claim giữ ở `LEVEL_3`, data type `PHYSICS_INFORMED_SYNTHETIC`. Upstream bias vẫn
`HIGH`; legacy universe chỉ được chấp nhận với limitation. Physics PASS không
chứng minh tính đại diện cho greenhouse thực.

# 19. Final readiness decision

- Gate 01 `PRE_RUN_HASHES_MATCH_LOCKED_CHECKPOINT`: **PASS**
- Gate 02 `EXACT_MEMBERSHIP`: **PASS**
- Gate 03 `EXACT_SPLIT`: **PASS**
- Gate 04 `EXACT_PARAMETER_UNIVERSE`: **PASS**
- Gate 05 `HELDOUT_TRAJECTORY_NOT_LOADED`: **PASS**
- Gate 06 `YEAR_2025_NOT_USED`: **PASS**
- Gate 07 `ONE_SCIENTIFIC_DESIGN_ATTEMPT`: **PASS**
- Gate 08 `EXPECTED_RUN_COUNT`: **PASS**
- Gate 09 `EXPECTED_PAIR_COUNT`: **PASS**
- Gate 10 `EXPECTED_PERSISTED_ROWS`: **PASS**
- Gate 11 `EXPECTED_SCORED_ROWS`: **PASS**
- Gate 12 `EVERY_REQUIRED_RUN_PHYSICS_PASS`: **FAIL**
- Gate 13 `EVERY_REQUIRED_PAIR_PASS`: **PASS**
- Gate 14 `TEMPORAL_CONTRACT_PASS`: **PASS**
- Gate 15 `LIFECYCLE_CONTINUITY_PASS`: **PASS**
- Gate 16 `NO_WARMUP_ONLY_ML_ROWS`: **PASS**
- Gate 17 `FAN_SUPPORT_TRAIN`: **PASS**
- Gate 18 `FAN_SUPPORT_VALIDATION`: **PASS**
- Gate 19 `MATCHED_DELTA_SUPPORT_SEMANTICS`: **PASS**
- Gate 20 `OVERLAP_GATES_PASS`: **PASS**
- Gate 21 `NO_DUPLICATE_SUPPORT_INFLATION`: **PASS**
- Gate 22 `PUMP_SUPPORT_PASS`: **PASS**
- Gate 23 `GROW_LIGHT_SUPPORT_PASS`: **PASS**
- Gate 24 `NO_SCIENTIFIC_RULE_CHANGED_AFTER_OUTCOME`: **PASS**
- Gate 25 `FULL_ARTIFACT_HASHES_INTERNALLY_CONSISTENT`: **PASS**
- Gate 26 `FOCUSED_TESTS_PASS`: **PASS**
- Gate 27 `FULL_REGRESSION_PASS`: **PASS**

Kết luận: `TARGETED_V2_DATASET_STATUS = REVIEW_REQUIRED`;
`READY_RELEASE = false`.

# 20. Dataset release

Release created: `False` tại `None`;
validation `NOT_EXECUTED`.

# 21. Hướng công việc tiếp theo

Không chuyển sang Milestone 08 vì dataset chưa READY và chưa freeze. Bước kế
tiếp được đề xuất là một milestone root-cause riêng cho ba pump-induced
`RH_GUARD_FAILURE`, dùng chính corpus B3 đã khóa để xác định liệu action envelope
hiện tại vượt miền hợp lệ hay guard/readiness semantics cần được biện minh lại.
Không rerun B3, không tune từng run, không đổi RH threshold, không load held-out,
không dùng 2025 và chưa train model.
