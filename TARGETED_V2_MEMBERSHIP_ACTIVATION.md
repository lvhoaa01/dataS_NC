# Kích hoạt membership Targeted V2 — Milestone 07C-B2

## 1. Mục tiêu và phạm vi

Tài liệu này ghi nhận việc kích hoạt chính xác tập scenario đã được phê duyệt
ở Milestone 07C-B1. Đây chỉ là thay đổi membership và cơ chế lựa chọn của
generator. Không có simulator, pilot, full generation hay dataset release nào
được chạy trong bước kích hoạt.

## 2. Checkpoint trước thay đổi

Snapshot máy đọc được nằm tại
`artifacts/targeted_intervention_v2/membership_activation_prechange_snapshot.json`.
Nó khóa:

- SHA-256 của `targeted_intervention_v2.yaml` trước thay đổi:
  `ecdbebbbb7ef1bd04679210415fbc789afd17b918a2a00ce8a7fb0ec55a9c803`;
- SHA-256 của rule 07C-A:
  `fe678ac33adb68cddf92c34b928602f716f1c2bb488b4e7c2f60fea8ca2371ee`;
- SHA-256 của parameter manifest V2:
  `b619270408e95eeef350e3a1686d3c8691cf01d5b25428981e5116122f69131a`;
- inventory có hash của toàn bộ artifact `full/` và `pilot/` cũ;
- inventory nội dung thu gọn của output `full/` và `pilot/` cũ.

Các artifact full cũ có content-inventory SHA-256
`232ad1888aba88c1235fc6d1052015947baf6a52f1559f5eebe5ac8bc79e30b6`.
Chúng được phân loại là `LEGACY_OLD_MEMBERSHIP_EVIDENCE` và không bị ghi đè.

## 3. Membership được kích hoạt

Nguồn chuẩn là
`artifacts/targeted_intervention_v2/approved_scenario_membership_v2.json`.
Không chạy lại selector, không đổi ID và không tối ưu lại split.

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

Tập TRAIN và VALIDATION rời nhau, mỗi tập có bốn scenario, hợp của hai tập
khớp chính xác tám ID đã được phê duyệt.

## 4. Thay đổi trong generator

Generator giờ chỉ chấp nhận `scenario_ids_by_split` được khai báo tường minh
và khớp manifest phê duyệt. Đường code chạy lại
`select_development_scenarios` đã được loại khỏi Targeted V2. Ba scenario
`pa1_full_002`, `pa1_full_003`, `pa1_full_004` không còn bị loại bằng
`SEASONAL_PREFLIGHT_PASS`; việc dùng chúng dựa trên quyết định U1 và selector
không dùng outcome đã khóa, không phải vì outcome mới.

Cả cấu hình `pilot` và `full` đều trỏ tới đúng membership 4/4. Đây không phải
là quyền chạy full: `full_generation_execution_enabled = false`, và trạng thái
dataset vẫn là `MORE_TARGETED_DATA_REQUIRED`.

## 5. Provenance và limitation

`HISTORICAL_SEASONAL_PREFLIGHT_SELECTION_BIAS_RISK` vẫn là `HIGH`. Việc kích
hoạt membership độc lập giải quyết blocker membership hiện tại trong miền tổng
hợp được tuyên bố, nhưng không xóa thiên lệch chọn mẫu (selection bias) lịch sử
ở upstream parameter universe. Các claim vẫn bị giới hạn ở Level 3: corpus thí
nghiệm tổng hợp trong legacy approved design universe, không phải mẫu thống kê
đại diện cho nhà kính thực.

## 6. Bất biến khoa học

Không thay đổi:

- 24 parameter set, bounds hay joint constraints;
- weather windows;
- pump/grow-light/fan intensity hoặc lịch cũ trong bước activation;
- E0–E10 hay ngưỡng RH 5%;
- `PHYSICS_WARMUP_HOURS = 504`;
- `DISCARDED_WARMUP_HOURS = 432`;
- `PERSISTED_LEAD_IN_HOURS = 72`;
- `SCORED_HOURS = 48`;
- `MAXIMUM_MODEL_LOOKBACK_HOURS = 24`.

Không load held-out trajectory và không dùng năm 2025.

## 7. Trạng thái sau activation

- `MEMBERSHIP_ACTIVATION_STATUS = PASS`
- `SCENARIO_SELECTION_BLOCKER = RESOLVED_FOR_DECLARED_SYNTHETIC_DOMAIN`
- `LEGACY_FULL_ARTIFACTS_UNCHANGED = true`
- `SIMULATION_EXECUTED = false`
- `DATASET_GENERATED = false`
- `READY_RELEASE = false`

Artifact xác nhận sau thay đổi là
`artifacts/targeted_intervention_v2/membership_activation_v2.json`.
