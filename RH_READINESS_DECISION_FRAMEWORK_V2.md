# RH Readiness Decision Framework V2

Version: `rh_readiness_decision_framework_v2.0`

Milestone: `07C-B5`

Status: `PREDECLARED_BEFORE_B5_EVIDENCE_CLASSIFICATION`

## 1. Mục tiêu và phạm vi

Framework này khóa trước cách đánh giá một trajectory cho Targeted Intervention
Dataset V2. Câu hỏi quyết định là:

> Target transition có đủ đáng tin cho action-conditioned forecasting ở horizon
> `+1h` và `+3h`, trong claim `LEVEL_3` của selected PA1 simulator domain hay
> không?

Framework không nhằm làm ba B3 failure thành PASS. Nó không đổi RH guard 5%,
pump action, physics, dataset, membership hoặc readiness code. Không có numeric
RH threshold mới được định nghĩa.

## 2. Bốn tầng validity độc lập

### A. `NUMERICAL_VALIDITY`

Kiểm tra finite, NaN/Inf, numerical stability, state-range integrity và khả năng
tái tạo đúng interval. PASS ở tầng này không tự động làm training target hợp lệ.

### B. `PHYSICAL_PLAUSIBILITY`

Kiểm tra state có thể xảy ra theo thermodynamics và mass/energy pathways hay
không. RH=100% không tự động phi vật lý; saturation và condensation có thể xảy
ra trong greenhouse.

### C. `SIMULATOR_MODEL_ADEQUACY`

Kiểm tra reduced simulator có đủ fidelity để diễn giải state/transition trong
declared domain hay không. Một state có thể physically plausible nhưng model chỉ
có fidelity hạn chế tại state đó.

### D. `DATASET_TRAINING_USABILITY`

Kiểm tra target `+1h/+3h` có hữu hạn, causal, không leakage/corruption, còn đủ
thông tin cho intended Level-3 forecasting hay không. `A PASS` không suy ra
`D PASS`; RH guard FAIL cũng không suy ra `A FAIL`.

## 3. Thang phân loại criterion

Mỗi criterion chỉ nhận một trong bốn giá trị:

- `PASS`: evidence trực tiếp đáp ứng criterion trong current claim.
- `LIMITED`: có evidence sử dụng được nhưng phải gắn limitation hoặc domain
  warning; không tự động là hard fail.
- `FAIL`: vi phạm điều kiện bắt buộc hoặc target không còn đáng tin cho current
  claim.
- `UNKNOWN`: evidence hiện có không đủ để phân loại.

Không dùng weighted score. Một hard fail không thể bị “bù” bởi criterion khác.

## 4. Criteria được khóa

| Criterion | Câu hỏi bắt buộc | PASS | LIMITED | FAIL | UNKNOWN |
|---|---|---|---|---|---|
| `NUMERICAL_VALIDITY` | Trajectory finite và stable? | Không NaN/Inf, output validation PASS | Cảnh báo không ảnh hưởng state/target | Instability, NaN/Inf hoặc corrupted state | Thiếu validation |
| `PHYSICAL_PLAUSIBILITY` | State/pathway có thể xảy ra? | Phù hợp balances và thermodynamics | Plausible nhưng thiếu external calibration | Mâu thuẫn vật lý rõ ràng | Không đủ pathway evidence |
| `MASS_BALANCE_VALIDITY` | Water/vapor/energy closure đạt tolerance hiện hành? | Tất cả PASS | Không áp dụng | Broken conservation | Thiếu balance audit |
| `CAUSAL_VALIDITY` | Action/state timing và pair invariants đúng? | Causal, no leakage, pair isolation PASS | Không áp dụng | Leakage, future action contamination hoặc causal mismatch | Thiếu evidence |
| `NEAR_SATURATION_MODEL_FIDELITY` | Model diễn giải vùng saturation đủ tốt? | Các cơ chế quyết định được mô hình hóa đủ cho claim | Simplified closure/feedback nhưng dynamics vẫn bounded và auditable | Omission làm target dynamics không đáng tin cho claimed domain | Không đủ source/evidence |
| `TARGET_INFORMATION_LOSS` | Derived RH target có che latent moisture differences? | Không mất ordering/thông tin đáng kể | RH dimension bị cap nhưng latent/multivariate evidence còn phân biệt | Target mapping degenerates đến mức intended forecast không identifiable | Không có latent comparison |
| `SHORT_HORIZON_TARGET_USABILITY` | `+1h/+3h` target còn dùng được? | Finite, causal, adequate fidelity | Một dimension/ít windows bị limitation có thể flag rõ | Target corrupted hoặc plateau làm task không đáng tin trong required domain | Scope/horizon chưa tính được |
| `ACTION_ENVELOPE_PROVENANCE` | Action có independent hardware/physics validity? | Calibrated/validated operational envelope | Simulator/hardware-inspired prior chưa calibrated | Evidence độc lập cho thấy action invalid | Không rõ provenance |
| `CLAIM_LEVEL_COMPATIBILITY` | Evidence đủ cho claim Level 3? | Đủ cho selected synthetic domain | Đủ nếu limitation/flags được công bố | Chỉ có thể bảo vệ claim thấp hơn mục tiêu | Claim chưa khóa |
| `POST_HOC_BIAS_RISK` | Rule có được xác định độc lập với outcome? | General, predeclared, không scenario-specific | Có dependency phải kiểm soát trước implementation | Rule chọn/xóa đúng observed failures hoặc tune theo max observed | Provenance không rõ |

## 5. Hard-fail criteria

Một trajectory không phù hợp training nếu có ít nhất một điều sau:

1. NaN/Inf hoặc numerical instability;
2. broken conservation vượt tolerance hiện hành;
3. temporal leakage hoặc causal mismatch;
4. corrupted/missing target;
5. invalid assigned-action semantics;
6. pair history/axis isolation bị phá khi trajectory được dùng cho paired causal
   learning;
7. simulator fidelity được phân loại `FAIL` trong một state bắt buộc thuộc
   declared training domain;
8. short-horizon target usability được phân loại `FAIL`.

RH saturation fraction lớn hơn 5% không nằm trong hard-fail list chỉ dựa trên
giá trị đó.

## 6. Limited-fidelity review triggers

Các dấu hiệu sau kích hoạt `LIMITED_FIDELITY_REVIEW`, không tự động hard fail:

- derived RH observable bị cap/clip tại 100%;
- nhiều latent moisture conditions có thể cùng ánh xạ thành RH=100%;
- condensation dùng post-step saturation closure;
- condensation latent heat không feedback trong cùng integration step;
- thiếu cover-surface temperature hoặc explicit mass-transfer law;
- state/action combination chưa có hardware calibration;
- trajectory đi vào vùng ngoài operating evidence đã được xác nhận độc lập.

## 7. Target-degeneracy rule

`TARGET_SATURATION_INFORMATION_LOSS = true` khi ít nhất hai saturated target
rows có cùng `air_humidity_end = 100%` nhưng khác latent vapor state,
condensation rate hoặc dose/context. Đây là property của derived RH observable,
không phải chứng minh toàn bộ target vector bị hỏng.

`TARGET_DEGENERACY_RISK` được phân loại:

- `LOW`: không có material information loss ở RH target hoặc saturated targets
  không thuộc task sample;
- `MEDIUM`: RH dimension mất ordering trong một scope giới hạn nhưng target vẫn
  finite/causal, multivariate dimensions còn thông tin và short-horizon scope có
  thể flag rõ;
- `HIGH`: plateau/capping chi phối required task samples hoặc che action effect
  đến mức RH forecast target không đáng tin trong declared domain;
- `UNKNOWN`: không thể so latent/derived state.

Không dùng tỷ lệ observed để đặt threshold mới.

## 8. Horizon-impact definitions

Model contract dùng `LOOKBACK=24`, horizons `+1h` và `+3h`.

- `+1h affected target`: một eligible scored forecast origin có state target ở
  `t+1h` với `air_humidity = 100%`.
- `+3h endpoint affected target`: một eligible origin có state target ở `t+3h`
  với `air_humidity = 100%`.
- `+3h potentially affected window`: một eligible origin có ít nhất một
  saturated state trong đường `t+1h, t+2h, t+3h`, kể cả khi endpoint `t+3h`
  đã recovery.

Eligible origin phải có đủ future horizon trong cùng persisted run và nằm trong
scored region; không cross-run hoặc cross-window. Cả endpoint và potential-window
counts phải được báo riêng. Không đánh giá như forecast 24 giờ.

## 9. Multivariate target rule

Target vector gồm:

```text
air_temperature
air_humidity
soil_temperature
soil_moisture
light_lux
```

Nếu riêng RH bị cap nhưng bốn dimension còn lại finite và thay đổi theo dynamics,
classification mặc định là `HUMIDITY_DIMENSION_LIMITED`, không phải
`WHOLE_VECTOR_INVALID`. Whole-vector rejection chỉ được phép khi hard-fail
criteria hoặc evidence cho thấy coupling làm toàn vector không đáng tin.

## 10. RH guard role matrix

Ba role được xét riêng:

1. `NUMERICAL_PATHOLOGY_GUARD`: chỉ được chọn YES nếu vượt guard liên hệ trực
   tiếp với instability, non-finite output, corrupted state hoặc broken balance.
2. `SIMULATOR_DOMAIN_WARNING`: được chọn YES nếu saturation persistence đánh dấu
   vùng model fidelity thấp hơn, dù trajectory vẫn finite/plausible.
3. `DATASET_READINESS_EXCLUSION`: chỉ được chọn YES nếu target usability FAIL,
   model fidelity FAIL trong required domain, hoặc hard-fail criterion xảy ra.

Một guard có thể là domain warning mà không phải hard numerical/data exclusion.

## 11. Extreme-state policies được đánh giá

- `E1_EXCLUDE_INVALID_SIMULATOR_STATES`: bắt buộc cho hard failures.
- `E2_INCLUDE_VALID_BUT_FLAG_LIMITED_FIDELITY_STATES`: khả thi khi numerical,
  mass và causal validity PASS; model/target chỉ LIMITED; flags/provenance được
  định nghĩa chung trước activation.
- `E3_RESTRICT_DECLARED_DOMAIN`: khả thi khi có general, predeclared,
  state/action/domain rule độc lập với scenario ID và observed failure outcome.

Framework cấm filter “giữ 165, bỏ đúng 3” và cấm rule theo
`pa1_full_003/pa1_full_004`.

## 12. Decision rules D1–D6

- `D1_KEEP_GUARD_AS_HARD_DATASET_GATE`: chọn khi target/model usability `FAIL`
  hoặc hard-fail criteria có quan hệ trực tiếp với persistent saturation.
- `D2_RECLASSIFY_GUARD_AS_DOMAIN_WARNING`: chọn khi numerical, mass và causal
  validity PASS; physical plausibility không FAIL; near-saturation fidelity hoặc
  target information là LIMITED nhưng short-horizon Level-3 target không FAIL;
  và không có physical/empirical evidence bảo vệ binary 5% exclusion.
- `D3_PHYSICS_UPGRADE_REQUIRED`: chọn khi saturated states phải thuộc declared
  training domain nhưng current near-saturation fidelity/target usability FAIL.
- `D4_RESTRICT_ACTION_STATE_DOMAIN`: chọn khi simulator adequate trong một
  independently defensible domain, action hợp lệ nói chung, nhưng general
  action×pre-state combinations nằm ngoài domain đó.
- `D5_COMBINED`: chọn khi ít nhất hai remediation độc lập cùng bắt buộc để đáp
  ứng current claim; mỗi phần phải triển khai tuần tự và kiểm toán riêng.
- `D6_INSUFFICIENT_EVIDENCE`: chọn khi một criterion quyết định vẫn UNKNOWN và
  không thể phân loại an toàn từ evidence hiện có.

Primary decision phải đúng một giá trị D1–D6.

## 13. Remediation-authorization mapping

| Decision | Authorization mặc định |
|---|---|
| D1 | `ACTION_ENVELOPE_REDESIGN` hoặc `GENERAL_ACTION_STATE_DOMAIN_POLICY`, tùy independent provenance |
| D2 | `RH_READINESS_SEMANTICS_REDESIGN` |
| D3 | `NEAR_SATURATION_PHYSICS_UPGRADE` |
| D4 | `GENERAL_ACTION_STATE_DOMAIN_POLICY` |
| D5 | `COMBINED_REMEDIATION` |
| D6 | `MORE_EVIDENCE_REQUIRED` |

Authorization chỉ cho phép milestone sau thiết kế remediation. Nó không tự đổi
code, threshold, action, physics, dataset status hoặc release state.

## 14. Minimum model-adequacy principle

Current claim là `LEVEL_3`: corpus synthetic cho action-conditioned forecasting
trong selected PA1 simulator domain. Minimum adequacy không yêu cầu CFD, digital
twin hardware-calibrated hoặc external validity. Nó yêu cầu:

- bounded, conservative, causal short-horizon dynamics;
- target mapping và limitation có thể audit;
- đủ information cho `+1h/+3h` intended task;
- không mô tả exact saturation duration/condensation rate như hardware truth;
- explicit limitation nếu future optimization/control dùng model ngoài training
  domain.

## 15. Post-hoc bias controls

1. Không đổi framework sau khi xem B5 classification.
2. Không thêm RH threshold mới.
3. Không tạo scenario/window/run-specific eligibility rule.
4. Không dùng 3/168 hoặc observed maximum làm acceptance boundary.
5. Không dùng model metric; không train model.
6. Không đổi guard, action, physics, membership hoặc dataset trong B5.
7. Nếu decision là D2, milestone sau phải định nghĩa flags và eligibility
   semantics tổng quát trước khi re-audit B3; không đổi trực tiếp FAIL→PASS.
8. Nếu decision là D3/D4, rule/model phải được phê duyệt trước pilot và không
   được tune tự động theo pilot outcome.

## 16. B5 immutable constraints

```text
TARGETED_V2_DATASET_STATUS = REVIEW_REQUIRED
READY_RELEASE = false
SIMULATION_EXECUTED = false
DATASET_MODIFIED = false
PHYSICS_MODIFIED = false
RH_GUARD_MODIFIED = false
ACTION_DESIGN_MODIFIED = false
HELDOUT_LOADED = false
YEAR_2025_USED = false
```

Framework này phải được commit riêng trước khi tạo B5 decision artifact.
