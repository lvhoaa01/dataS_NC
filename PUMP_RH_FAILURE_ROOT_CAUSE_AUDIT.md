# 1. Mục tiêu

Milestone 07C-B4 là phân tích nguyên nhân gốc (root-cause analysis) chỉ từ evidence B3 đã khóa. Audit giải thích ba pump intervention vượt guard bão hòa RH 5% và kiểm tra phụ khả năng nhận dạng tác động (actuator identifiability). Không có simulation, remediation hay thay đổi dataset.

# 2. Checkpoint B3

| Chỉ tiêu | Giá trị |
|---|---:|
| Scientific attempt / infrastructure retry / design change | 1 / 0 / 0 |
| Scenario / context / run / pair | 8 / 24 / 168 / 144 |
| Persisted / scored rows | 20,160 / 8,064 |
| Physics PASS / FAIL | 165 / 3 |
| Pair PASS | 144 / 144 |
| Readiness gates | 26 / 27 PASS |
| Gate duy nhất FAIL | `EVERY_REQUIRED_RUN_PHYSICS_PASS` |
| Dataset status | `REVIEW_REQUIRED` |

# 3. Ba failure

| Run | Scenario / window | Level | Saturation | Control | Non-RH guards |
|---|---|---|---:|---:|---|
| `b3_run_0036_intervention` | `pa1_full_004` / `train_humid_stress_2022` | `pump_low` | 6/48 (12.5%) | 0/48 | PASS |
| `b3_run_0037_intervention` | `pa1_full_004` / `train_humid_stress_2022` | `pump_high` | 7/48 (14.58%) | 0/48 | PASS |
| `b3_run_0100_intervention` | `pa1_full_003` / `validation_humid_stress_2024` | `pump_high` | 4/48 (8.333%) | 0/48 | PASS |

Cả ba conservation, numerical/finite, soil, causal checks, pair isolation và assigned-action semantics đều PASS. Không có fan hoặc grow-light failure.

# 4. RH guard provenance

Guard `<= 5%` xuất hiện ở tầng dự án từ commit `b71d834` và được khai báo trước B3 trong V2 ở `11d68d6`. Repository không dẫn derivation vật lý hay empirical calibration cho số 5%. Phân loại `RH_GUARD_PROVENANCE = PROJECT_HEURISTIC`. Denominator là đúng 48 scored hourly rows; lead-in 72 giờ không được tính; saturation là `humidity_inside_true >= 100 - 1e-9`. Guard không đổi trong B4.

# 5. Pump action envelope provenance

`pump_low = 1/60` duty, offsets `[4,9,19,25]`; `pump_high = 2/60`, offsets `[0,29,37,42]`. Mỗi episode dài 3 giờ, bốn episode/48 giờ. Dải effective pump flow 5–15 L/h là engineering/hardware prior, nhưng duty/episode B3 là `SIMULATOR_INTERVENTION_PRIOR`, chưa phải hardware truth: `PUMP_ACTION_ENVELOPE_PROVENANCE = SIMULATOR_PRIOR`, `hardware_calibrated = false`.

# 6. Simulator humidity equations

Simulator giữ trạng thái hơi tuyệt đối `rho_v`. `physics.atmosphere.relative_humidity_from_state` suy vapor pressure từ `rho_v` và `T`, chia cho saturation vapor pressure rồi clip về `[0,100]`. Vì vậy RH=100% có thể là trạng thái saturation vật lý được biểu diễn qua cap/clip; riêng nó không phải numerical failure. Sau mỗi RK4 substep, vapor vượt saturation density tại candidate temperature bị loại và ghi mass condensation.

# 7. Pump → soil → ET → vapor → RH pathway

`pump → irrigation input → soil moisture θ → water-stress Ks → ET`. Sau đó `dρv/dt = (ET + qvent(ρout−ρin) − mcond)/V`. Song song, ET lấy latent heat khỏi air: `ET ↑ → T_air ↓ → e_s(T) ↓`, nên RH tăng do cả vapor tăng và saturation capacity giảm. Đây là response đúng hướng của equations hiện hành.

# 8. Event-aligned failure timelines

Full hourly trace từ 6 giờ trước episode đầu tới hết scored interval nằm trong `failed_pair_event_timeline.csv`. Các episode, control/intervention assigned duty và `matched_delta_U` được giữ riêng; state/physics/weather đều so theo matched timestamp.

| Run | Episode offsets | Timing | First saturation |
|---|---|---|---|
| `b3_run_0036_intervention` | [4, 9, 19, 25] | `AFTER_PUMP` | 2022-11-11 08:00:00 |
| `b3_run_0037_intervention` | [0, 29, 37, 42] | `BOTH` | 2022-11-10 08:00:00 |
| `b3_run_0100_intervention` | [0, 29, 37, 42] | `BOTH` | 2024-10-10 08:00:00 |

# 9. Saturation onset / duration / recovery

| Run | Hours | Episodes | Max consecutive | First-start→first saturation | Interpretation |
|---|---:|---:|---:|---:|---|
| `b3_run_0036_intervention` | 6 | 1 | 6 h | 28 h | cumulative across episodes; `AFTER_PUMP` |
| `b3_run_0037_intervention` | 7 | 2 | 6 h | 8 h | cumulative across episodes; `BOTH` |
| `b3_run_0100_intervention` | 4 | 3 | 2 h | 8 h | cumulative across episodes; `BOTH` |

`b3_run_0036` saturation 08:00–13:00 sau chuỗi pump_low; `b3_run_0037` có 1 giờ ngày đầu và block 6 giờ ngày sau; `b3_run_0100` có ba episode saturation ngắn (1, 2, 1 giờ). Recovery được ghi đầy đủ trong JSON/timeline.

# 10. Dose-response evidence

Trong `pa1_full_004 × train_humid_stress_2022`: control 0%, pump_low 12.5%, pump_high 14.5833%. So với control, low/high lần lượt làm mean soil moisture tăng khoảng 0.0642/0.0817, ET tăng 2.79e-6/3.25e-6 kg/s, vapor density tăng 0.000707/0.000815 kg/m³, T_air giảm 0.173/0.199°C và mean RH tăng 3.42/3.95 điểm %. Response là `APPROXIMATELY_MONOTONIC`.

Với `pa1_full_003 × validation_humid_stress_2024`, control=0, low=2/48=4.1667% PASS, high=4/48=8.3333% FAIL. Low/high làm mean RH tăng khoảng 3.85/4.53 điểm %, chứng minh biên dose-dependent trong đúng matched context; không suy ra action threshold mới.

# 11. Failed vs passing pump runs

Toàn bộ 48 pump interventions: 45 PASS, 3 FAIL. Saturation-hours histogram là 0h:40, 1h:4, 2h:1, 4h:1, 6h:1, 7h:1. Năm run có saturation không vượt guard (1–2/48), nối liên tục tới ba run vượt guard. Kết luận: `CONTINUOUS_RESPONSE_TAIL_NOT_ISOLATED_CORRUPTION`. Chi tiết per-run và grouped metrics nằm trong hai CSV distribution/comparison.

# 12. Weather-context comparison

Ba failure chỉ xuất hiện trong `train_humid_stress_2022` và `validation_humid_stress_2024`. Các window này mát hơn và outdoor RH cao hơn các dry/transition/hot/reference contexts; cùng scenario/level ở contexts khác không tạo cùng tail. Weather chỉ dùng giải thích, không dùng chọn lại window.

# 13. Pre-intervention state comparison

Aggregate failed runs bắt đầu pump trong state mát/ẩm/ướt hơn passing runs. Tuy nhiên evidence không cho một threshold phân cách sạch: có passing context với pre-RH gần failed context. Vì vậy B4 không xây classifier hay rule loại hậu nghiệm.

# 14. Parameter-context comparison

`pa1_full_004` có irrigation flow và ET_scale cao nhất trong independent 8, tạo coupling soil-water→ET mạnh. `pa1_full_003` có `C_d` thấp nhất và `C_s` thấp nhất, làm removal/thermal response bất lợi hơn dù flow/ET không cực đại. Sáu scenario còn lại cung cấp counterfactual parameter-space context. Phân tích này không phải tiêu chí loại scenario.

# 15. Vapor mass-balance decomposition

Matched conservation deltas cho thấy intervention thêm irrigation, tăng ET vapor source; ventilation xuất phần lớn vapor bổ sung; condensation loại phần còn lại khi đạt saturation; vapor storage residual gần 0. Với full_004 low/high, extra ET khoảng 0.491/0.561 kg, extra ventilation exchange −0.430/−0.492 kg, extra condensation 0.061/0.068 kg. Với full_003 low/high: extra ET 0.466/0.542 kg, ventilation −0.455/−0.523 kg, condensation 0.011/0.019 kg. Dominant mechanism là `MORE_ET_INPUT + THERMAL_RH_AMPLIFICATION`, được điều tiết bởi ventilation/condensation; không có evidence numerical instability.

# 16. Condensation model audit

Excess vapor được cap sau candidate RK4 step và mass được cộng vào conservation; output rate là hourly condensed mass / 3600. Tuy nhiên condensation latent heat không feed back vào cùng RK4 thermal update, không có cover-surface temperature và không có explicit mass-transfer coefficient. `CONDENSATION_MODEL_FIDELITY = LIMITED_NEAR_SATURATION`: đủ để bảo toàn khối lượng reduced model, chưa đủ để over-interpret exact saturation duration as hardware truth.

# 17. Initialization / convergence exclusion

B3 chạy 504 giờ physics warm-up, discard 432 giờ, persist 72 giờ, score 48 giờ liên tục và không reset state. Pair start-state/history equality, lifecycle continuity đều PASS. Failure xuất hiện sau pump exposure từ prehistory giống control. `INITIALIZATION_ROOT_CAUSE_RECURRENT = false`; mechanism khác failure 07B.

# 18. RH guard role semantics

Repository cho thấy 5% bắt đầu như simulator-validity/parameter-qualification heuristic và V2 dùng lại làm dataset-readiness gate. `ROLE_MATCH = PARTIAL_MATCH`: được predeclare trước B3 nên không phải post-hoc, nhưng chưa có cơ sở chứng minh >5% làm Level-3 action corpus vô dụng hoặc physics numerically invalid. B4 không đổi threshold hay readiness semantics.

# 19. Primary root-cause classification

Aggregate là `D_INTERACTION_OF_A_B_C`. PRIMARY: `A_ACTION_ENVELOPE_DOMAIN_MISMATCH`—locked simulator-prior pump dose trong humid state causally đưa trajectory qua accepted guard. SECONDARY: `B_RH_GUARD_READINESS_SEMANTICS_MISMATCH`—heuristic đang mang vai trò exclusion mạnh hơn derivation. CONTRIBUTING: `C_SIMULATOR_NEAR_SATURATION_LIMITATION`—exact persistence phụ thuộc simplified condensation closure. Không có implementation bug. Mechanism confidence `HIGH`; remediation confidence `MEDIUM`.

# 20. Pump identifiability side audit

| Split | Raw clean-3h | Matched-delta clean-3h | Masked |
|---|---:|---:|---:|
| TRAIN | 96 | 84 | 12 |
| VALIDATION | 96 | 84 | 12 |

Đúng một `pump_low` event offset 4 trong mỗi scenario×window bị masked: control baseline đã ON ở giờ thứ ba nên `delta_U=[1/60,1/60,0]`. Timing alignment chính xác; fan/grow-light plan pair-identical. Mỗi context vẫn có 3 clean low + 4 clean high events. `PUMP_IDENTIFIABILITY = ADEQUATE_WITH_LIMITATION`; đây không tự trở thành readiness gate/blocker trong B4. Q1 support và Q2 physics-domain failure là hai câu hỏi độc lập.

# 21. Remediation options

- A: redesign envelope bằng rule chung chỉ sau hardware/domain predeclaration; không giảm riêng ba run.
- B: audit/justify RH readiness semantics mà không tự nới 5%.
- C: mở rộng near-saturation condensation physics nếu claim cần fidelity tại saturation.
- D: giới hạn declared domain chỉ khi có rule độc lập, không được định nghĩa là ‘run fail RH’. 
- E: giữ flagged extremes chỉ khi contract/readiness methodology được phê duyệt trước.
- F: staged decision B/C trước, rồi mới chọn A hoặc physics extension. Đây là lựa chọn khuyến nghị.

# 22. Recommendation

Không remediation trong B4. Khuyến nghị Milestone 07C-B5 trước hết khóa vai trò khoa học của RH guard cho claim Level 3 và tiêu chuẩn adequacy của near-saturation model. Sau quyết định đó mới cho phép rule-based pump-envelope redesign hoặc physics extension. Cách này tránh chọn hướng chỉ vì ít việc hay làm 288/288 PASS.

# 23. Limitations

Audit là causal matched comparison trong synthetic simulator, không phải hardware calibration hay external validity. Weather/scenario parameter analysis chỉ giải thích cơ chế. Condensation fidelity gần saturation còn hạn chế. Historical upstream/seasonal selection-bias limitation vẫn tồn tại theo claim Level 3. Không load held-out, không dùng 2025.

# 24. Hướng công việc tiếp theo

`RECOMMENDED: 07C-B5_RH_READINESS_SEMANTICS_AND_NEAR_SATURATION_MODEL_ADEQUACY_DECISION`. Mục tiêu là khóa decision criteria độc lập và quyết định guard role/model fidelity trước mọi simulation. Milestone đề xuất này ban đầu không cần simulation, regeneration, sửa physics/action/RH guard hay model training. `ALTERNATIVE`: predeclare hardware/parameter-derived pump envelope nếu 5% tiếp tục là simulator-validity boundary. `DEFERRED`: condensation physics extension và full regeneration cho tới khi claim/fidelity requirement được phê duyệt.

---

Machine-readable source: `artifacts/targeted_intervention_v2/b4_pump_rh_audit/pump_rh_root_cause_audit.json`. Full event/support tables nằm cùng thư mục. Focused tests: 45 PASS, 0 FAIL, 0 SKIP. Full regression: 605 PASS, 0 FAIL, 15 SKIP (620 tests run). `TARGETED_V2_DATASET_STATUS = REVIEW_REQUIRED`; `READY_RELEASE = false`.
