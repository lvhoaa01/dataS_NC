# 1. Mục tiêu

Milestone 07C-B5 quyết định ‘valid for training’ nghĩa là gì cho Targeted V2, claim Level 3 và forecast `+1h/+3h`. Đây là decision milestone: không simulation, remediation, threshold change, dataset change hoặc model training.

# 2. B4 checkpoint

B4 khóa `REVIEW_REQUIRED`, 168 runs, 144 pairs, 165 physics PASS/3 FAIL, 144/144 pair PASS và 26/27 readiness gates PASS. Ba failure là pump-induced RH guard only. Guard 5% là `PROJECT_HEURISTIC`; pump envelope là `SIMULATOR_PRIOR`; condensation `LIMITED_NEAR_SATURATION`; root cause aggregate `INTERACTION_OF_A_B_C`.

# 3. Dataset claim Level 3

Current claim là corpus `PHYSICS_INFORMED_SYNTHETIC` cho action-conditioned environment forecasting và planned-action consequence comparison trong selected PA1 simulator domain. Dataset không phải population estimate, hardware-calibrated digital twin hoặc external-validity proof. Optimization/control chỉ là future possible use và cần calibration/domain-safety audit riêng.

# 4. Decision framework đã khóa

Framework `rh_readiness_decision_framework_v2.0` được commit trước classification tại `6026365`; SHA-256 `566e132a1d85701fcb0f325f2f8dfc0a1ab1b410de3ef8c5db6a943e14586ef7`. Framework khóa bốn tầng validity, hard-fail criteria, limited-fidelity review, target-degeneracy rule, horizon counting và decision D1–D6. Không weighted score, threshold mới hoặc scenario-specific rule.

| Criterion | B5 classification |
|---|---|
| `NUMERICAL_VALIDITY` | `PASS` |
| `PHYSICAL_PLAUSIBILITY` | `PASS` |
| `MASS_BALANCE_VALIDITY` | `PASS` |
| `CAUSAL_VALIDITY` | `PASS` |
| `NEAR_SATURATION_MODEL_FIDELITY` | `LIMITED` |
| `TARGET_INFORMATION_LOSS` | `LIMITED` |
| `SHORT_HORIZON_TARGET_USABILITY` | `LIMITED` |
| `ACTION_ENVELOPE_PROVENANCE` | `LIMITED` |
| `CLAIM_LEVEL_COMPATIBILITY` | `LIMITED` |
| `POST_HOC_BIAS_RISK` | `PASS` |

# 5. Numerical validity

`NUMERICAL_VALIDITY = PASS`. Ba >5% runs và toàn bộ tám runs có saturated targets đều finite; không NaN/Inf hoặc instability. Vì vậy 5% không được dùng như numerical hard-failure boundary.

# 6. Physical plausibility của RH saturation

`PHYSICAL_PLAUSIBILITY = PASS`. RH=100% và condensation có thể xảy ra vật lý. Current pathway pump→soil water→ET→vapor, ventilation removal, condensation sink và latent cooling nhất quán. FAO mô tả condensation khi moist greenhouse air gặp bề mặt lạnh và lưu ý hiện tượng có thể khó tránh hoàn toàn; literature greenhouse humidity cũng cân bằng transpiration, ventilation và cover condensation.

# 7. RH guard provenance và role

Guard 5% bắt đầu như simulator-validity/parameter-qualification heuristic, sau đó trở thành binary dataset-readiness exclusion. B5 quyết định: numerical gate `NO`; simulator-domain warning `YES`; hard dataset-readiness exclusion `NOT_JUSTIFIED`. Giá trị 5% không đổi trong B5.

# 8. Near-saturation physics fidelity

`NEAR_SATURATION_MODEL_FIDELITY = LIMITED`. Simulator giữ dynamics bounded và balances audit được, nhưng exact saturation persistence phụ thuộc simplified closure. Literature dùng cover condensation, surface transfer và feedback để ước lượng humidity; điều đó xác nhận fidelity gap, không cung cấp coefficient cho PA1.

# 9. Condensation model adequacy

`CONDENSATION_MODEL_ADEQUACY = ADEQUATE_WITH_LIMITATION` cho Level-3 short-horizon synthetic dynamics có flags. Nó không adequate cho exact hardware condensation duration hoặc unqualified near-saturation control. Excess vapor bị loại sau RK4; không có same-step latent feedback, cover temperature hoặc explicit mass-transfer coefficient.

# 10. Target saturation / information loss

Có 23/8064 scored transition targets tại RH=100%, thuộc 8 runs, 8 pairs, 4 scenarios và 3 windows. Tất cả 23 RH labels giống nhau nhưng target-state vapor density có 23 giá trị (0.0234206–0.0311797 kg/m³) và interval condensation rate có 23 giá trị (8.73209e-08–4.27974e-06 kg/s). Pump low/high cùng timestamp có RH=100 nhưng latent/soil/condensation khác tại 9 matched contexts/timestamps.

`TARGET_SATURATION_INFORMATION_LOSS = true`; `TARGET_DEGENERACY_RISK = MEDIUM`. RH derived observable mất ordering của moisture/dose tại cap, nhưng scope xác định được và không làm toàn target vector hỏng.

# 11. +1h / +3h target usability

Theo framework có 7728 eligible origins. `+1h`: 23 saturated endpoints. `+3h`: 23 saturated endpoints; 45 three-hour paths có ít nhất một saturated state. Năm runs chỉ có 1–2 saturated hours; ba runs có plateau >2h. Classification: `LIMITED_BUT_USABLE_WITH_PREDECLARED_FLAGS`, không phải 24h forecast assessment.

# 12. Multivariate target implications

Trong 23 saturated RH rows, air temperature, soil temperature, soil moisture và light targets đều finite và có variation. Do đó `WHOLE_VECTOR_INVALID = false`; limitation tập trung vào humidity dimension. Whole-run rejection không được hỗ trợ.

# 13. Action × state domain interaction

Pump actions vẫn valid như locked simulator priors và chưa hardware-calibrated. Không có evidence độc lập rằng low/high nằm ngoài hardware-operational envelope. Humid/wet/low-drying pre-state có thể tương tác với action và đi vào lower-fidelity region, nhưng B5 không đặt pre-state threshold hoặc rule theo scenario.

# 14. Pump identifiability status

Giữ nguyên B4: `ADEQUATE_WITH_LIMITATION`, raw 96/96 và matched 84/84. Không có mâu thuẫn trực tiếp mới với target usability; 84 không trở thành blocker mới.

# 15. Dataset extreme-state policy

E1 vẫn bắt buộc cho hard numerical/causal/corruption failures nhưng không bị kích hoạt bởi ba current runs. E2—giữ valid states kèm limited-fidelity flags—được evidence hỗ trợ, nhưng chỉ sau semantics milestone riêng. E3 chưa được authorize vì chưa có independent general action-state domain rule.

# 16. Decision D1–D6

`PRIMARY_DECISION = D2_RECLASSIFY_GUARD_AS_DOMAIN_WARNING`, confidence `HIGH`. Numerical/mass/causal validity PASS; saturation plausible; model/target fidelity LIMITED chứ không FAIL; và 5% không có derivation làm training-exclusion boundary. D1, D3 và D4 không đáp ứng rule đã khóa; D5 không cần thiết; evidence không UNKNOWN nên không chọn D6.

# 17. Remediation authorization

`REMEDIATION_AUTHORIZATION = RH_READINESS_SEMANTICS_REDESIGN`. Authorization chỉ cho milestone sau predeclare flags, eligibility và stratified audit rồi re-audit frozen B3. Nó không tự đổi FAIL→PASS, guard value, physics, action hoặc dataset.

# 18. Các hướng bị bác bỏ

Bác bỏ ngay: threshold mới; xóa đúng ba runs; rule riêng full_003/full_004; giảm pump theo observed 12.5/14.58%; copy condensation coefficient từ literature; trực tiếp đổi status; release/train trong B5. Physics upgrade và action-state policy chỉ deferred nếu future claim/domain evidence yêu cầu.

# 19. Post-hoc bias controls

Framework commit trước classification; audit bao phủ tất cả 23 saturated target rows, không chỉ ba guard failures; không threshold mới, scenario filter, simulation, model metric hoặc action tuning. B6 phải khóa flags/eligibility trước khi re-audit.

# 20. Dataset readiness impact

`TARGETED_V2_DATASET_STATUS = REVIEW_REQUIRED`; `READY_RELEASE = false`. B5 chỉ quyết định what must change next. Historical upstream bias vẫn `HIGH`, membership giữ khóa và claim không vượt Level 3.

# 21. Limitations

Kết luận chỉ bảo vệ current reduced simulator và +1/+3 Level-3 corpus. Nó không chứng minh hardware accuracy, disease-risk safety, external validity hoặc suitability cho autonomous control. B5 không train model nên target usability là structural audit, không phải performance claim.

External evidence chỉ hỗ trợ interpretation: [Stanghellini & de Jong 1995](https://doi.org/10.1016/0168-1923(95)02220-R), [FAO greenhouse GAP](https://www.fao.org/4/i3284e/i3284e.pdf), và [Boulard et al. 1997](https://doi.org/10.1006/jaer.1997.0187). Không coefficient nào được copy vào simulator.

# 22. Hướng công việc tiếp theo

`RECOMMENDED: 07C-B6_PREDECLARED_LIMITED_FIDELITY_FLAGS_AND_RH_READINESS_SEMANTICS_ACTIVATION`. Khóa general row/run warning flags cho mọi saturation observation, tách numerical hard fail khỏi domain warning, định nghĩa training eligibility/stratified reporting và re-audit frozen B3 đúng một lần, không simulation. Chưa release, train, đổi 5%, pump hoặc physics.

---

Machine-readable decision: `artifacts/targeted_intervention_v2/b5_rh_semantics_decision/rh_readiness_model_adequacy_decision.json`.
