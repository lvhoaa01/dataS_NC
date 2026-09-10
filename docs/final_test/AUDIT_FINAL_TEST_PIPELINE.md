# Kiểm toán pipeline FINAL INDEPENDENT TEST

## 1. Phạm vi và trạng thái kiểm toán

Ngày kiểm toán: 2026-09-10.

Mục tiêu của bước này là truy vết pipeline đã tạo
`TARGETED_INTERVENTION_DATASET_V2` và xác minh rằng có thể mở tập kiểm tra độc
lập (final independent test) mà không thay đổi model, scaler, preprocessing hay
thiết kế thí nghiệm sau khi nhìn thấy kết quả TEST.

Kết luận fail-closed:

- `AUDIT_STATUS = BLOCKED_BEFORE_TEST_DISCLOSURE`
- chưa đọc bốn held-out trajectory;
- chưa dùng bất kỳ hàng weather/trajectory năm 2025 nào;
- chưa chạy simulator, generator, prediction hoặc metric;
- chưa tạo `FINAL_TEST_PROTOCOL.md` vì chưa có model/deployment package có thể
  xác minh để khóa trong protocol;
- chưa tạo final-test dataset.

## 2. Pipeline hiện tại được tìm thấy ở đâu

### 2.1 Notebook 06 lịch sử

`notebooks/06_targeted_actuator_intervention_dataset.ipynb` là workflow V1,
không phải generator có thẩm quyền cho release V2 hiện tại. Notebook import trực
tiếp `targeted_intervention_generation.py` và gọi:

- `verify_notebook05_full_evidence()`;
- `load_pilot_config()`;
- `snapshot_canonical_inputs()`;
- `select_development_scenarios()`;
- `run_pilot()`;
- `run_final_targeted_dataset()`.

Notebook khóa `FINAL_TESTS_EXECUTED=False`, loại held-out và 2025, và tạo
Targeted Intervention V1 với 108 runs/72 pair comparisons. Vì schema V1 dùng
các cột actuator lịch sử khác, notebook này không được dùng trực tiếp để tạo
TEST V2.

`notebooks/07A_targeted_intervention_dataset_v2.ipynb` chỉ đọc persisted
artifacts để audit; nó không chạy simulator và không phải generator.

### 2.2 Generator V2 có thẩm quyền

Scientific corpus B3 làm nguồn cho release hiện tại được tạo bởi:

1. `targeted_intervention_full_b3.py::run_full_candidate()` — orchestration có
   thẩm quyền của lần full generation B3 duy nhất;
2. `targeted_intervention_generation_v2.py` — định nghĩa config parsing,
   `AssignedDutyPolicy`, transition schema, lifecycle, physics/run validation,
   temporal validation và support metrics;
3. `targeted_intervention_fan_b2.py` và các B2 frozen artifacts — cung cấp exact
   controller reference plan và fan-event selection theo từng
   scenario × weather window;
4. `physics/simulator.py::run_simulation()` — simulator với integration step 60
   giây và interval exposure;
5. `action_conditioned_data_contract_v2.py` — schema/role contract V2;
6. `build_targeted_v2_release.py::build_release()` — không chạy simulation; nó
   lấy frozen B3 `all_transitions.csv`, join B6 row annotations 1:1, kiểm tra
   exact values rồi đóng gói release tám file.

Lineage thực tế:

```text
approved parameter metadata + historical weather
    -> frozen B2 controller/fan-plan evidence
    -> targeted_intervention_full_b3.run_full_candidate
    -> outputs/targeted_intervention_v2/b3_full_candidate/all_transitions.csv
    -> B6 limited-fidelity row annotations
    -> build_targeted_v2_release.build_release
    -> TARGETED_INTERVENTION_DATASET_V2
```

## 3. Input/output contract hiện tại

Mỗi B3 context gồm một shared control và sáu interventions
(`pump_low/high`, `fan_low/high`, `grow_light_low/high`). Control và intervention
trong một pair dùng cùng parameter set, weather, initial state và pre-intervention
history.

Lifecycle được khóa:

- physics warm-up: 504 giờ;
- discarded warm-up: 432 giờ;
- persisted lead-in: 72 giờ liên tục nhân quả;
- scored interval: 48 giờ;
- maximum model lookback: 24 giờ;
- không reset simulator state tại persistence boundary.

Transition contract:

```text
S_t^- + U_t^assigned -> S_(t+1)^-
```

Năm state history columns:

- `air_temperature_start`;
- `air_humidity_start`;
- `soil_temperature_start`;
- `soil_moisture_start`;
- `light_lux_start`.

Ba assigned-action columns:

- `assigned_pump_duty_fraction`;
- `assigned_fan_duty_fraction`;
- `assigned_grow_light_duty_fraction`.

Năm targets là các cột `*_end` tương ứng. Trong
`transition_rows()`, assigned duty được lấy từ
`AssignedDutyPolicy.assigned_duties(start)`. Realized `*_on_seconds` và
`*_duty_fraction` được lấy riêng từ interval exposure sau mô phỏng.

Vì vậy `pump_state`, `fan_state`, `grow_light_state` trong canonical raw trace
không phải bằng chứng đủ để tự động tạo ba assigned-duty fields V2. Việc đổi tên
binary state thành assigned duty sẽ vi phạm contract.

Release hiện tại có 168 runs, 144 matched pairs, 20.160 persisted rows, 8.064
scored rows và schema fingerprint
`be75548ae798ad86acd402cbf9695de0db9747c7633c0a5b28828fa25a2bad20`.

## 4. Vì sao held-out và năm 2025 từng bị loại

Việc loại bỏ là chủ ý và được enforce ở nhiều tầng:

- `targeted_intervention_v2.yaml` khóa đúng 8 development scenarios, sáu
  weather windows năm 2019/2022/2024, `held_out_csv_loaded=false` và
  `year_2025_used=false`;
- `targeted_intervention_generation_v2.load_config()` từ chối config bật
  held-out hoặc 2025;
- `parse_windows()` từ chối `score_start`/`simulation_start` năm 2025;
- `targeted_intervention_full_b3.run_full_candidate()` chỉ lặp TRAIN/VALIDATION
  membership và dừng nếu weather forcing chứa năm 2025;
- B7 release manifest và validator xác nhận held-out không được load và 2025
  không nằm trong release.

Đây là embargo khoa học nhằm giữ final test độc lập, không phải thiếu dữ liệu
canonical.

## 5. Held-out scenarios và temporal range đã chỉ định

Protocol mong muốn từ yêu cầu hiện tại:

- `pa1_full_000_baseline`;
- `pa1_full_001`;
- `pa1_v2_replacement_003`;
- `pa1_v2_replacement_008`;
- temporal range: `2025-01-01 00:00:00` đến
  `2025-12-31 23:00:00`.

`full_dataset_index.csv` chứa metadata/path/hash cho cả physics và ML CSV của
bốn scenario trên; cả tám path được kiểm tra là tồn tại. Audit không mở, parse,
hash lại hoặc đọc nội dung các trajectory này.

## 6. Scaler và model artifact tại audit ban đầu

Phần 6–9 dưới đây giữ nguyên lịch sử của commit `3506ea5`. Trạng thái hiện hành
được thay thế bởi mục **Post-deployment-bundle verification** ở cuối tài liệu;
không dùng danh sách blocker lịch sử này làm kết luận hiện tại.

### 6.1 V2/GRUResidual V2.1

Không tìm thấy các thành phần được yêu cầu sau trong workspace, tracked tree,
các branch/tag hiện có hoặc Git history:

- frozen `GRUResidual V2.1` checkpoint/package;
- `forecast_h1.onnx`;
- `forecast_h3.onnx`;
- V2 `feature_contract.json` gắn với model;
- V2 `inference.py`;
- frozen V2 scaler/config và scaler provenance;
- model-selection record/hash chứng minh model đã được freeze trước TEST;
- frozen validation metrics của đúng model để so sánh với final test.

Các tài liệu repository hiện còn khẳng định rõ V2 release không chứa window,
tensor, scaler hoặc model và Milestone 08 code chưa tồn tại:

- `TARGETED_INTERVENTION_DATASET_V2/05_README.md`;
- `docs/report_evidence/data_pipeline/FORECAST_DATASET_CONTRACT.md`;
- `docs/report_evidence/data_pipeline/DATASET_LINEAGE.md`;
- `docs/report_evidence/data_pipeline/DATA_PIPELINE_EVIDENCE_INDEX.md`.

Do đó claim trong yêu cầu rằng GRUResidual V2.1 đã freeze chưa thể được xác minh
từ repository hiện tại.

### 6.2 Artifact model lịch sử không tương thích

Artifact duy nhất có checkpoint/scaler là
`artifacts/action_conditioned_lstm_v1/`. Đây là PyTorch
`ActionConditionedLSTM V1`, được train từ Targeted Intervention V1, không phải
GRUResidual V2.1 và không có ONNX deploy path. Contract của nó dùng history
shape `[24,8]` gồm năm sensors cộng ba past duties, trong khi yêu cầu hiện tại
khóa `state_history=[24,5]`, `action_h1=[1,3]`, `action_h3=[3,3]`.

Manifest V1 còn ghi `scientific_contract_valid=false` do temporal light/action
alignment contradiction. Hai scaler V1 dù có `fit_split=TRAIN_ONLY` vẫn không
được phép dùng thay scaler V2.

## 7. Thành phần còn thiếu trong thiết kế TEST data

Config authoritative chỉ định đúng sáu scored windows:

- TRAIN: ba score starts năm 2019/2022;
- VALIDATION: ba score starts năm 2024.

Nó không định nghĩa score-start/window IDs năm 2025. Yêu cầu “toàn bộ năm 2025”
chưa xác định liệu phải dùng mọi forecast origin, một tập 48 giờ không chồng lấp,
hay một tập climate windows được chọn trước. Với lifecycle 504/72/48, temporal
range một năm không tự động xác định danh sách simulation runs.

Ngoài ra B3 fan semantics phụ thuộc frozen B2 records theo exact
scenario × window:

- minute-level controller reference plan;
- hourly reference-plan hash;
- fan start offsets được chọn theo rule đã khóa.

Các record đó chỉ tồn tại cho 8 development scenarios × 3 historical windows,
không tồn tại cho 4 held-out scenarios × 2025 windows. Không thể thay bằng raw
binary actuator states hoặc tự chọn timestamps sau khi xem outcome.

## 8. FOUND / MISSING / RECONSTRUCTABLE / BLOCKER

### FOUND

- V1 Notebook 06 và toàn bộ imports/calls của nó;
- authoritative B3/V2 generator code path;
- simulator, parameter manifest, bounds, contract, schedules và release builder;
- locked 504/72/48 lifecycle và assigned-versus-realized semantics;
- canonical index metadata cho đúng bốn held-out IDs;
- source weather file có phạm vi 2018–2025;
- exact V2 release schema/feature roles.

### MISSING

- toàn bộ frozen GRUResidual V2.1 deployment bundle và hash manifest;
- frozen V2 scaler/provenance;
- V2 inference implementation;
- exact predeclared 2025 score-start/window manifest;
- held-out × 2025 frozen control reference plans;
- held-out × 2025 fan schedule-selection evidence;
- frozen validation metrics của đúng selected model.

### RECONSTRUCTABLE

Một TEST-only generator có thể được xây dựng dưới dạng thin orchestration layer
trên `run_simulation`, `AssignedDutyPolicy`, `transition_rows`, B3 validation và
V2 contract hiện có. Không cần và không được phát minh physics/schema mới.

Tuy nhiên reconstruction chỉ hợp lệ sau khi có một manifest thiết kế 2025 độc
lập, khóa trước prediction, xác định score starts, control-plan construction và
fan intervention timing. Các quyết định này không được suy ra từ TEST outcomes.

### BLOCKER

1. `FROZEN_GRURESIDUAL_V2_1_DEPLOYMENT_NOT_FOUND`.
2. `FROZEN_V2_SCALER_AND_FEATURE_CONTRACT_NOT_FOUND`.
3. `PREDECLARED_2025_WINDOW_AND_CONTROL_PLAN_DESIGN_NOT_FOUND`.
4. `HELDOUT_2025_FAN_PLAN_EVIDENCE_NOT_FOUND`.

Mở bốn held-out trajectories hoặc tạo predictions trước khi giải quyết các
blocker trên sẽ làm mất tính độc lập của final test: model/protocol chưa thể
được chứng minh là freeze trước khi nhìn TEST.

## 9. Kế hoạch triển khai sau khi blocker được giải quyết

1. Cung cấp/khôi phục deployment bundle GRUResidual V2.1 gồm hai ONNX files,
   inference code, feature contract, physical post-processing config, scaler và
   manifest hash/provenance.
2. Xác minh model/scaler được tạo chỉ từ TRAIN/VALIDATION cũ và đã freeze trước
   khi held-out/2025 được đọc.
3. Cung cấp hoặc phê duyệt một 2025 test-design manifest độc lập với outcome,
   ghi exact score starts/window IDs, reference-plan construction và fan timing.
4. Commit `FINAL_TEST_PROTOCOL.md` với model hashes, metrics và toàn bộ rule trên.
5. Implement TEST-only generator bằng cách reuse V2 core functions; thêm test
   cấm development IDs, ngoài-2025 timestamps, duplicate/leakage, scaler fitting
   và training calls.
6. Chạy smoke test trên synthetic fixture, không phải held-out data.
7. Freeze input hashes rồi chạy đúng một official TEST generation.
8. Chạy inference qua frozen deploy path, tính metrics đã predeclare và báo cáo
   mọi kết quả, kể cả case xấu, không retune/reselect/retrain.

Không bước nào từ 4 đến 8 được thực hiện trong audit hiện tại.

## Post-deployment-bundle verification

Ngày 2026-09-10, bundle tại `artifacts/frozen_gruresidual_v2_1/` được kiểm
tra lại theo phân biệt giữa artifact có thẩm quyền và cache dẫn xuất. Phần này
không xóa kết quả fail-closed ở lần kiểm tra trước; nó ghi quyết định phân loại
lại đã được yêu cầu rõ ràng sau commit `0893fb9`.

### Kết quả integrity có thẩm quyền

`SHA256SUMS.txt` tồn tại, có SHA-256
`f329f8bf9c7dd2a825edaf2644d38fbf302e384857c61af0f61a90bffeac2412`, liệt
kê 29 file và cho kết quả 28 khớp, 1 vắng mặt. Mục duy nhất vắng mặt là:

`__pycache__/inference.cpython-313.pyc`

với expected SHA-256
`684f02b2a5fc12854f187ea6aedb3eb0beed3d1c21110881011ad5e5b5632fef`.

File `.pyc` là bytecode cache do interpreter Python tạo từ source; nội dung phụ
thuộc phiên bản/build/runtime Python, không phải model weights, input khoa học,
inference contract hay config, và không cần để chạy khi `inference.py` tồn tại.
Source `inference.py` tương ứng khớp checksum khóa. Do đó ngoại lệ được phân
loại:

`NON_BLOCKING_DERIVED_CACHE_MISSING`.

Không tạo lại `.pyc`, không xóa entry manifest và không sửa bundle. Kết luận
chính xác không phải “bundle giống từng byte”, mà là:

- `AUTHORITATIVE_DEPLOYMENT_ARTIFACTS_VERIFIED = true`;
- `CHECKPOINT_A = PASS_WITH_NON_AUTHORITATIVE_CACHE_EXCEPTION`;
- `full_byte_for_byte_bundle_identical = false`.

Các checksum có thẩm quyền đều PASS:

| Artifact | SHA-256 |
|---|---|
| `inference.py` | `814a8b9d6c08efbe99b7fed33b475519be988b456ace9ad9657ea3498b8a789d` |
| `models/forecast_h1.onnx` | `5d2555e597b7965c7f464a4497e68481b204f0ae6466992807c3f4ef277230ef` |
| `models/forecast_h3.onnx` | `eb76018892f8a91757836327e3165bfe0533f6603ae53d73a26a42050a837b1f` |
| `config/feature_contract.json` | `98bab5bd95310db04f8d5024faf150a0295e9af490ecbd7293cf43ca4ec17f4e` |
| `config/physical_bounds.json` | `850e06cf9775c69c71fb58a1aef5a4c1ca6bd906ffe955c485c46af1e18c6e53` |
| `config/source_docs.json` | `e6dd05b737910b1a5cb0ed1efac770a1bcb5d4d0bebe7f220233482d1e62b0cf` |
| `test_vectors/manifest.csv` | `e269f8551429cea212ba6f18da01b8159cfdf60b76439c5013197f53d6dacd49` |

Cả 16 vector JSON được manifest liệt kê cũng khớp checksum. Ba file bằng chứng
bổ sung không nằm trong manifest khóa được phân loại
`UNMANIFESTED_SUPPLEMENTARY_EVIDENCE`, không tham gia bundle integrity gate.
Checksum quan sát tại thời điểm audit được lưu riêng trong
`docs/final_test/SUPPLEMENTARY_EVIDENCE_MANIFEST.json`; đây không phải checksum
freeze gốc.

### Inference contract đã xác minh

Contract có thẩm quyền là `PREDICTION_EDGE_CONTRACT_V2_1`:

- selected model: `GRUResidual`;
- source benchmark run: `v2_20260826_053038`;
- source release/version: `TARGETED_INTERVENTION_DATASET_V2` / `1.0.0`;
- source schema fingerprint:
  `be75548ae798ad86acd402cbf9695de0db9747c7633c0a5b28828fa25a2bad20`;
- lookback: 24 giờ; horizons: 1 và 3 giờ;
- state shape: `[24, 5]` với đúng năm cột `*_start` đã khóa;
- action shapes: H1 `[1, 3]`, H3 `[3, 3]` với đúng ba
  `assigned_*_duty_fraction` theo thứ tự contract;
- output/target order: air temperature, air humidity, soil temperature, soil
  moisture, light lux;
- mọi input phải finite và action duty phải thuộc `[0,1]`;
- post-processing khóa: clip RH vào `[0,100]`, clip light lower bound về 0,
  không sửa ba target còn lại.

ONNX Runtime xác nhận input thực tế có batch cố định: H1
`[1,24,5] + [1,1,3]`, H3 `[1,24,5] + [1,3,3]`; cả hai trả `[1,5]`.

`inference.py` đưa state/action ở physical units trực tiếp vào ONNX và không
load, fit hay inverse-transform bất kỳ scaler bên ngoài nào. Vì vậy
`scaler.pkl` không phải runtime dependency của frozen bundle. Bundle một mình
không phân biệt được transform đã được nhúng vào graph hay model được fit trực
tiếp trên physical units; điều có thể kết luận chắc chắn là external scaler
không được contract/runtime yêu cầu. Trường `applied_after_inverse_scaling`
trong physical-bounds config mô tả vị trí logic của post-processing; frozen
runtime nhận output ONNX đã ở physical units rồi mới áp dụng bounds.

### Functional test vectors

Đã chạy chính `artifacts/frozen_gruresidual_v2_1/inference.py` bằng Python
3.13.13, NumPy 2.5.2 và ONNX Runtime 1.29.0, với bytecode writing bị tắt:

- 16/16 vector PASS;
- 32 horizon predictions được kiểm tra;
- H1 và H3 đều load thành công;
- shape và finite-output guards PASS;
- expected outputs được nhúng trong từng vector JSON; `manifest.csv` không khai
  báo tolerance. Audit dùng `rtol=1e-5`, `atol=1e-5`, nhưng kết quả là exact nên
  lựa chọn tolerance không ảnh hưởng quyết định PASS;
- max absolute error H1 = 0.0;
- max absolute error H3 = 0.0;
- không tạo lại `__pycache__/inference.cpython-313.pyc`.

### Model provenance trước FINAL TEST

`config/source_docs.json` trỏ tới hai nguồn có thẩm quyền trên Google Drive:
`BENCHMARK_V2_RESULTS_REPORT` và
`10_PREDICTION_V2_1_FINALIZATION_OUTLINE`. Nội dung được đọc qua connector, không
dùng TEST. Hai nguồn cùng bundle xác nhận:

- benchmark đã so sánh Persistence, Ridge, DLinear, LightGBM và GRUResidual;
- GRUResidual được chọn vì trade-off dự báo/action-effect/edge deployment;
- V2.1 không mở model mới, không retrain và không tune theo official
  VALIDATION;
- finalization khóa ONNX, physical post-processing và vector tự kiểm tra;
- `FINAL TEST`/held-out chưa được mở trong nguồn benchmark;
- validation macro nMAE của GRUResidual sau post-processing khóa là H1
  `0.09209`, H3 `0.15759`;
- source docs được tạo/sửa ngày 2026-08-26, trước audit FINAL TEST hiện tại.

Vì vậy `MODEL_PROVENANCE = VERIFIED_BEFORE_FINAL_TEST`. Mean macro R² được báo
cáo cho raw benchmark là `0.95472`; nguồn không cung cấp macro R² tách H1/H3
sau post-processing nên không tự dựng thêm số liệu.

### Phân loại lại bốn blocker lịch sử

#### RESOLVED

1. `FROZEN_GRURESIDUAL_V2_1_DEPLOYMENT_NOT_FOUND`: resolved bằng bundle đã
   verify các artifact có thẩm quyền.
2. `FROZEN_V2_SCALER_AND_FEATURE_CONTRACT_NOT_FOUND`: resolved. Feature
   contract tồn tại và external scaler không phải dependency của runtime.

#### RECONSTRUCTABLE

- Controller baseline có rule deterministic, không RNG: `ControllerTracePolicy`
  gọi `physics/simulator.py::actuator_schedule()`. Pump là lịch tham số; fan là
  thermostat phụ thuộc state và outdoor temperature; grow-light là baseline
  tham số. Exact minute plan chỉ có thể được materialize từ scenario, weather
  và simulator state, rồi replay qua `AssignedDutyPolicy`.
- Fan selector `fan_control_plan_maximin_v2.0` là deterministic và đã khóa trước
  B2: eligibility chỉ dùng assigned fan control plan, chọn start gần offset 24,
  sau đó temporal maximin, tie-break timestamp sớm. Nó không dùng RH, target,
  intervention response, realized exposure hay prediction. Exact fan offsets
  chỉ phát sinh sau khi exact control plan của context đã tồn tại.

Hai rule trên có thể reuse nguyên trạng sau khi score-window design được khóa;
chúng không cho phép tự map binary actuator state thành assigned duty fraction.

#### BLOCKER CÒN LẠI

`PREDECLARED_2025_WINDOW_AND_CONTROL_PLAN_DESIGN_NOT_FOUND` được thu hẹp thành
`WINDOW_SELECTION_AMBIGUOUS`. Blocker fan riêng không còn là thiếu thuật toán;
nó phụ thuộc downstream của blocker cửa sổ vì không thể định danh context trước
khi có exact score starts.

## Checkpoint B — kiểm toán thiết kế TEST năm 2025

Repository khóa năm 2025 ở cấp temporal range nhưng không khóa phép phân hoạch
năm thành các run 48 giờ. Config V2 có đúng sáu score starts lịch sử
(2019/2022/2024), không có score start năm 2025.

`select_climate_stress_windows.py` là deterministic và weather-only, nhưng
không giải quyết khoảng trống này:

1. nó xếp hạng các candidate 30 ngày trên toàn giai đoạn 2018–2025, không phải
   chọn tập score starts 48 giờ trong riêng năm 2025;
2. nó giữ cứng reference `2024-06-01` rồi chọn bốn stress windows toàn giai
   đoạn;
3. artifact output chọn các starts 2019, 2022 và 2024, không chọn 2025;
4. không có rule được khóa để ánh xạ một 30-day window thành một hay nhiều
   scored runs 48 giờ;
5. seed `20260823` trong V2 config không được window selector sử dụng và không
   thể tự xác định danh sách starts.

Các degree of freedom chưa được predeclare gồm:

- dùng mọi forecast origin trong năm hay chỉ targeted 48-hour contexts;
- số context cần lấy trên mỗi held-out scenario;
- stride giữa các score starts (1 giờ, 1 ngày, 48 giờ hoặc khác);
- xử lý phần dư cuối năm;
- cách xử lý warm-up 504 giờ cho score starts đầu tháng 1;
- nếu dùng climate sampling: chọn loại mùa/stress nào và ánh xạ 30 ngày sang
  score start 48 giờ nào.

Những lựa chọn này cho run count, scored-row count và trọng số mùa rất khác
nhau. Không có nguồn có thẩm quyền để chọn duy nhất một phương án mà không thêm
quy tắc khoa học mới. Việc tự chọn sau khi đã biết dữ liệu/metric TEST sẽ làm
mất tính độc lập.

Do đó:

- `CHECKPOINT_B = FAIL`;
- `TEST_DESIGN_STATUS = WINDOW_SELECTION_AMBIGUOUS`;
- không tạo `FINAL_TEST_DESIGN_MANIFEST.json`;
- không tạo `FINAL_TEST_PROTOCOL.md`;
- không load held-out trajectory hoặc weather slice năm 2025;
- không chạy simulator, TEST dataset generation hay frozen TEST inference.

`AUDIT_STATUS` vẫn là `BLOCKED_BEFORE_TEST_DISCLOSURE`, nhưng lý do hiện tại chỉ
là thiết kế score-window chưa được định danh duy nhất, không còn là integrity,
model, scaler hay fan-algorithm blocker.

## Resolution by PRE-DISCLOSURE FINAL-TEST DESIGN AMENDMENT

Ngày 2026-09-10, scientific owner ban hành amendment trước disclosure để giải
quyết `WINDOW_SELECTION_AMBIGUOUS`. Amendment này không được mô tả như thiết kế
gốc: nó là corrective design freeze được lập sau audit nhưng trước mọi truy cập
held-out/2025 TEST.

Thiết kế mới khóa đúng 12 score starts cho mỗi held-out scenario: ngày 22 lúc
00:00 của từng tháng năm 2025. Với 504 giờ warm-up, simulation start tương ứng
là ngày 1 lúc 00:00 cùng tháng. Tổng số context predeclared là 48; không dùng
climate-stress selector, không substitute hoặc dịch context thất bại.

Các nguồn khóa mới:

- `docs/final_test/FINAL_TEST_DESIGN_AMENDMENT.md`;
- `docs/final_test/FINAL_TEST_DESIGN_MANIFEST.json`;
- `docs/final_test/FINAL_TEST_PROTOCOL.md`.

Ba file phải cùng nằm trong một Git commit trước khi TEST được mở. Khi commit
scientific freeze này thành công:

- `CHECKPOINT_B = PASS_BY_PRE_DISCLOSURE_AMENDMENT`;
- `WINDOW_SELECTION_AMBIGUOUS = RESOLVED`;
- TEST disclosure chỉ được phép bắt đầu ở bước generation kế tiếp;
- tại thời điểm freeze vẫn chưa load held-out/2025, chưa chạy simulator TEST,
  inference TEST hoặc metric TEST.
