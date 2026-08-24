# 1. Mục tiêu

Milestone 07C-B6 kích hoạt readiness semantics V2 đã được khai báo trước, tạo
annotation tách rời cho frozen B3 corpus và quyết định tính sẵn sàng khoa học
cho action-conditioned forecasting `+1h/+3h`. B6 không chạy simulator, không
regenerate, không sửa trajectory, không train model và không tạo release
package.

# 2. B5 decision checkpoint

B5 được xác minh nguyên trạng:
`D2_RECLASSIFY_GUARD_AS_DOMAIN_WARNING`, confidence `HIGH`, authorization
`RH_READINESS_SEMANTICS_REDESIGN`. RH guard vẫn là `0.05`, provenance
`PROJECT_HEURISTIC`; role mới là `SIMULATOR_DOMAIN_WARNING`, không phải
numerical gate hoặc binary dataset exclusion. Numerical, physical plausibility,
mass-balance và causal validity đều `PASS`; near-saturation fidelity là
`LIMITED`; condensation adequacy là `ADEQUATE_WITH_LIMITATION`.

# 3. Frozen B3 provenance

Re-audit dùng đúng B3 corpus: 168 runs, 144 pairs, 20.160 persisted rows và
8.064 scored rows. Inventory gồm 505 raw transition/physics/validation files;
per-run SHA-256, aggregate transitions hash và historical audit hashes đều
khớp. Raw B3, active YAML, membership, parameter universe, physics và action
design không đổi.

B3 historical audit tiếp tục là `26/27 PASS`; old gate
`EVERY_REQUIRED_RUN_PHYSICS_PASS = FAIL` không bị sửa hoặc rename.

# 4. Readiness semantics V2

Hai specification được commit trước re-audit tại `eac49db`:

- `targeted_v2_rh_readiness_semantics_v2.0`;
- `limited_fidelity_flag_schema_v2.0`.

Semantics bundle SHA-256:
`d4d8a5fa7ebc07b3a6c05c245fe6c0bca9e0163feae09698d74e755b49deb804`.
Không sửa semantics sau khi thấy annotation outcome.

# 5. Hard validity vs limited-fidelity warning

Lỗi cứng (hard failure) vẫn gồm schema/corruption, NaN/Inf, numerical
instability, non-RH physics guards, conservation, causal, temporal/lifecycle,
action semantics, leakage và pair integrity. Không gate nào trong nhóm này bị
hạ cấp.

Persistent RH saturation heuristic được tách thành cảnh báo fidelity hạn chế
(limited-fidelity warning). Warning hiển thị và stratify được nhưng không xóa
row/run, không clear hard failure và không làm whole target vector invalid.

# 6. Flag schema

Row annotation dùng canonical key `(run_id, timestamp_start)` và bao phủ đủ
20.160 persisted rows. Scored target được flag khi:

```text
is_scored == 1 AND air_humidity_end >= 100.0 - 1e-9
```

Các cờ chính là `rh_target_at_saturation_cap`,
`humidity_target_limited_fidelity` và `near_saturation_domain_warning`.
Run metadata giữ fraction scored, persistent warning, hard validity và
eligibility. Pair metadata giữ warning và `pair_validation_pass` độc lập. Tất
cả warning/provenance fields có `DEFAULT_MODEL_FEATURE = false`.

# 7. Training eligibility

`training_eligible = hard_scientific_validity_pass`. Kết quả có 168/168 runs
eligible và 8.064/8.064 scored target rows eligible. Số row bị loại chỉ vì RH
warning là 0. Lead-in rows có reason `NOT_SCORED_HISTORY`; đó không phải data
rejection.

RH target tại cap được giữ nguyên, không impute, jitter, drop, unclip hoặc
reconstruct. Warning không được đưa thành model input mặc định.

# 8. Frozen B3 re-audit

Đúng một annotation/re-audit được thực thi sau predeclaration. Kết quả hard
validity:

- schema/finite/numerical: 168/168 PASS;
- non-RH physics guards: 168/168 PASS;
- conservation: 168/168 PASS;
- causal checks: 168/168 PASS;
- temporal/lifecycle: 168/168 PASS;
- action semantics: 168/168 PASS;
- no leakage: 168/168 PASS;
- required pair integrity: 168/168 PASS.

Ba old RH failures được classifier tổng quát nhận là persistent warnings và vẫn
hard-valid. Source không chứa allowlist ba run này.

# 9. RH warning accounting

Có 23/8.064 scored saturated targets, thuộc 8 runs, 8 pairs, 4 scenarios và 3
weather windows. Trong đó ba runs vượt 5% heuristic; năm runs còn lại có 1–2
saturated targets. Toàn bộ 23 rows được annotate bằng cùng state rule, không
hardcode expected count.

# 10. Stratified warning distribution

| Stratum | Scored rows | Saturated targets | Affected runs | Affected pairs |
|---|---:|---:|---:|---:|
| TRAIN | 4.032 | 16 | 5 | 5 |
| VALIDATION | 4.032 | 7 | 3 | 3 |
| TRAIN humid-stress 2022 | 1.344 | 16 | 5 | 5 |
| VALIDATION humid-stress 2024 | 1.344 | 6 | 2 | 2 |
| VALIDATION reference-June 2024 | 1.344 | 1 | 1 | 1 |

Warning rows hiện chỉ xuất hiện trong pump interventions, nhưng classifier
không dùng actuator/scenario để quyết định. Theo schedule: TRAIN pump-low/high
lần lượt 8/8 rows; VALIDATION pump-low/high là 2/5 rows. Đây là mô tả hậu kiểm,
không phải action-state filter.

# 11. +1h / +3h implications

Trong 7.728 origins có đủ ba future transitions:

- `+1h limited target`: 23;
- `+3h limited endpoint`: 23;
- `+3h warning path`: 45.

Model milestone sau phải báo `OVERALL`, `NON_SATURATED_TARGETS` và
`SATURATED_OR_LIMITED_FIDELITY_TARGETS`; `+3h` báo thêm
`PATH_CONTAINS_SATURATION_WARNING`.

# 12. Pump identifiability limitation

Authoritative assigned-plan pump support giữ `PASS`: raw 96/96 ở mỗi split.
Matched clean support 84/84 vẫn là descriptive limitation. Kết luận B5/B4 giữ
nguyên: `PUMP_IDENTIFIABILITY = ADEQUATE_WITH_LIMITATION`; pump envelope là
simulator prior, chưa hardware calibrated và không bị sửa trong B6.

# 13. Fan/grow-light support

Fan primary metric `MATCHED_DELTA_FAN_CLEAN_3H` đạt TRAIN 96/96 và VALIDATION
96/96. Grow-light authoritative support đạt 96/96 ở mỗi split. Không reopen fan
design, intensity, timestamp hoặc episode count.

# 14. Temporal/causal/leakage audit

144/144 pair validations PASS. Direct boundary continuity, one-hour intervals,
504/432/72/48 lifecycle, no reset, temporal contract, controlled causality,
assigned-action semantics và feature-role/leakage evidence đều PASS. Overlap
PASS cho mọi actuator/split với threshold hiện hành 0.20.

# 15. Hard readiness gates

Đúng 32 gates đã predeclare được đánh giá: `32 PASS / 0 FAIL / 0 PENDING`.
Focused verification dùng để finalize gates đạt 49 PASS, 0 FAIL, 1 SKIP; skip
duy nhất là JSON–Markdown check trước khi report authorization tồn tại. Full
regression cùng checkpoint đạt 694 PASS, 0 FAIL, 16 SKIP. Báo cáo này sau đó
được kiểm tra lại ở final post-report verification.

# 16. Limited-fidelity warnings

```text
LIMITED_FIDELITY_WARNINGS_PRESENT = true
RH_DOMAIN_WARNING_PRESENT = true
TARGET_DEGENERACY_RISK = MEDIUM
NEAR_SATURATION_MODEL_FIDELITY = LIMITED
CONDENSATION_MODEL_ADEQUACY = ADEQUATE_WITH_LIMITATION
```

Các warning cùng tồn tại hợp lệ với dataset readiness. Chúng giới hạn claim
humidity fidelity, không che hard invalidity.

# 17. Scientific readiness decision

Toàn bộ hard gates PASS, vì vậy:

```text
TARGETED_V2_DATASET_STATUS = READY_FOR_ACTION_CONDITIONED_MODELING
SCIENTIFIC_DATASET_READY = true
LIMITED_FIDELITY_WARNINGS_PRESENT = true
```

Canonical machine-readable conclusion:
`TARGETED_V2_DATASET_STATUS = READY_FOR_ACTION_CONDITIONED_MODELING`;
`SCIENTIFIC_DATASET_READY = true`;
`RELEASE_AUTHORIZED = true`.

Quyết định chỉ áp dụng cho `PHYSICS_INFORMED_SYNTHETIC`, claim `LEVEL_3`,
selected PA1 simulator domain và horizons `+1h/+3h`.

# 18. Release authorization

```text
RELEASE_AUTHORIZED = true
RELEASE_PACKAGE_CREATED = false
```

B6 authorize B7 nhưng không freeze/export/package. Không có Parquet/CSV release,
README, data dictionary, release manifest hoặc SHA256 package được tạo trong
milestone này.

# 19. Limitations

- Upstream parameter-universe bias vẫn `HIGH`.
- Dataset không đại diện thống kê cho greenhouse thực.
- Pump/action envelope là simulator prior, chưa hardware calibrated.
- Near-saturation humidity fidelity vẫn `LIMITED`.
- Condensation model chỉ `ADEQUATE_WITH_LIMITATION`.
- 23 saturated RH targets có partial information loss; risk `MEDIUM`.
- Flags không phải model features mặc định.
- Held-out tiếp tục embargoed; 2025 không dùng.
- Không có real-greenhouse validation, sensor observation model hoặc model
  performance evidence trong B6.

# 20. Hướng công việc tiếp theo

Khuyến nghị `07C-B7_FINAL_DATASET_FREEZE_AND_RELEASE_PACKAGE`: freeze chính xác
B3 corpus cùng B6 annotation semantics; export train/validation/all; tạo package
8 file, README, data dictionary, manifest, SHA256 và chạy release validator.
B7 không cần simulation, regeneration, sửa physics/action hoặc thay giá trị
dataset. Chưa train model cho tới khi release package hoàn tất validation.

---

Machine-readable sources:

- `artifacts/targeted_intervention_v2/b6_rh_semantics_activation/b6_final_readiness_audit.json`
- `artifacts/targeted_intervention_v2/b6_rh_semantics_activation/b6_readiness_gates.json`
- `artifacts/targeted_intervention_v2/b6_rh_semantics_activation/limited_fidelity_summary.json`
