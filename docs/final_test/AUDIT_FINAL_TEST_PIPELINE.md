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

## 6. Scaler và model artifact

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

Ngày 2026-09-10, một bundle mới xuất hiện tại
`artifacts/frozen_gruresidual_v2_1/`. Bundle được kiểm tra theo thứ tự
fail-closed trước khi đọc inference contract hoặc chạy test vectors.

### Kết quả SHA-256

`SHA256SUMS.txt` có SHA-256
`f329f8bf9c7dd2a825edaf2644d38fbf302e384857c61af0f61a90bffeac2412`
và liệt kê 29 file. Kết quả:

- 28 file tồn tại và khớp hash;
- 1 entry thất bại vì file không tồn tại:
  `__pycache__/inference.cpython-313.pyc`, expected SHA-256
  `684f02b2a5fc12854f187ea6aedb3eb0beed3d1c21110881011ad5e5b5632fef`;
- ba file supplementary evidence có trong bundle nhưng không được
  `SHA256SUMS.txt` bảo vệ.

Năm file bắt buộc đều tồn tại và hash riêng khớp manifest:

- H1 ONNX:
  `5d2555e597b7965c7f464a4497e68481b204f0ae6466992807c3f4ef277230ef`;
- H3 ONNX:
  `eb76018892f8a91757836327e3165bfe0533f6603ae53d73a26a42050a837b1f`;
- `inference.py`:
  `814a8b9d6c08efbe99b7fed33b475519be988b456ace9ad9657ea3498b8a789d`;
- `feature_contract.json`:
  `98bab5bd95310db04f8d5024faf150a0295e9af490ecbd7293cf43ca4ec17f4e`;
- `physical_bounds.json`:
  `850e06cf9775c69c71fb58a1aef5a4c1ca6bd906ffe955c485c46af1e18c6e53`.

Tuy nhiên yêu cầu hiện tại quy định fail ngay nếu **bất kỳ** listed-file hash
mismatch hoặc listed file bị thiếu. Vì vậy:

- `CHECKPOINT_A = FAIL`;
- inference contract chưa được đọc;
- frozen test vectors chưa được chạy;
- provenance/model-selection chưa được đánh giá;
- test-design blockers chưa được mở lại;
- held-out trajectories và dữ liệu 2025 vẫn chưa được đọc.

Kết quả máy đọc được nằm tại
`docs/final_test/FROZEN_DEPLOYMENT_VERIFICATION.json`.

### Phân loại lại blocker

#### RESOLVED

Chưa có blocker nào được đóng hoàn toàn vì bundle-level integrity gate thất
bại. Việc năm file cốt lõi khớp hash là bằng chứng cục bộ, không đủ để tuyên bố
toàn bundle đã được xác minh.

#### STILL MISSING

- listed bytecode file `__pycache__/inference.cpython-313.pyc`;
- checksum coverage cho ba supplementary-evidence files.

#### RECONSTRUCTABLE

Không được reconstruct file bytecode hoặc tự sửa `SHA256SUMS.txt`: người dùng
đã yêu cầu giữ nguyên bundle, và tạo lại `.pyc` không bảo đảm byte-for-byte cùng
artifact gốc. Bundle phải được restore/copy lại từ nguồn lưu trữ có thẩm quyền.

#### BLOCKER

1. `FROZEN_DEPLOYMENT_BUNDLE_INTEGRITY_CHECK_FAILED`.
2. Các blocker lịch sử 1–4 vẫn chưa được đánh giá lại đầy đủ vì checkpoint A
   dừng audit trước contract/provenance/test-design inspection.

`AUDIT_STATUS` tiếp tục là `BLOCKED_BEFORE_TEST_DISCLOSURE`. Không được tạo
design manifest, protocol, TEST dataset hoặc prediction cho đến khi một bundle
nguyên trạng vượt toàn bộ SHA-256 verification.
