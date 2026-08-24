# 1. Phạm vi Milestone 07C-B7

Milestone này đóng băng và đóng gói ứng viên Targeted Intervention V2 đã được
Milestone 07C-B6 cho phép phát hành. Không chạy simulator, không sinh lại
trajectory, không thay đổi giá trị khoa học, không dùng tập kiểm tra giữ kín
(held-out set), không dùng năm 2025 và không huấn luyện mô hình.

Kết quả cuối cùng:

- `FINAL_DATASET_RELEASE_STATUS = RELEASED`
- `TARGETED_V2_DATASET_STATUS = READY_FOR_ACTION_CONDITIONED_MODELING`
- release: `TARGETED_INTERVENTION_DATASET_V2`, version `1.0.0`
- package: `TARGETED_INTERVENTION_DATASET_V2/`, đúng 8/8 file đã khai báo trước

# 2. Quyền phát hành từ Milestone 07C-B6

Artifact B6 tại commit `ab013e167359544854183052e448fc2ea5dbc1ee` ghi nhận:

- `RELEASE_AUTHORIZED = true`
- `RELEASE_PACKAGE_CREATED = false`
- 32/32 readiness gates PASS
- 168 runs, 144 matched pairs, 20.160 persisted rows và 8.064 scored rows
- 23 warning rows thuộc 8 runs, 8 pairs; 3 runs vượt ngưỡng warning kéo dài

B7 chỉ thực hiện phép biến đổi đóng gói đã khai báo trước. Kết quả B3 lịch sử
`26/27`, gồm physics gate cũ không đạt dưới semantics cũ, vẫn là bằng chứng lịch
sử và không bị viết lại. Semantics B6 coi near-saturation là cảnh báo fidelity có
giới hạn, không phải tự động là hard scientific failure.

# 3. Nguồn dữ liệu đã đóng băng

Nguồn transition B3 duy nhất là
`outputs/targeted_intervention_v2/b3_full_candidate/all_transitions.csv`:

- SHA-256: `0d2dbd3dbfa8a7b078455f84b609456754fddd63eb8b19e4cd1191059d5f7cd8`
- kích thước logic: 20.160 hàng × 43 cột
- commit nguồn B3: `0b1ac252237a4a49dcc8d8bc9f480ee0e798dc26`

Inventory B3 gồm 505 file, với inventory SHA-256
`50a998a3b8454753b8604bccd8944d80c222af955b946bbd17a4274f3447f964`.
Manifest đóng băng đầu vào có SHA-256
`19771f432f8b136a6fbc1173afbaf263b23cc3ca38dbf1ae1aa4bcc2ea3b2676`.
Builder và validator đều xác minh lại các hash trước khi sử dụng nguồn.

# 4. Hợp đồng schema

Schema phát hành có 51 cột: 43 cột transition B3 nguyên trạng và 8 trường
annotation B6 được join 1:1 theo khóa hàng. Khóa chính là
`(run_id, timestamp_start)`; thứ tự canonical là
`(split, run_id, timestamp_start)`.

Schema fingerprint:
`be75548ae798ad86acd402cbf9695de0db9747c7633c0a5b28828fa25a2bad20`.

Ba Parquet và CSV có cùng tên cột, thứ tự cột, kiểu logic và giá trị khoa học.
CSV dùng định dạng số thực `%.17g` để round-trip chính xác sang Parquet.

# 5. Vai trò feature và target

Chính sách mặc định là `EXPLICIT_WHITELIST_ONLY`, không phải “mọi cột trừ
target”. Whitelist cho bước mô hình sau này gồm:

- historical state: `air_temperature_start`, `air_humidity_start`,
  `soil_temperature_start`, `soil_moisture_start`, `light_lux_start`;
- assigned future-known action: `assigned_pump_duty_fraction`,
  `assigned_fan_duty_fraction`, `assigned_grow_light_duty_fraction`;
- target: `air_temperature_end`, `air_humidity_end`,
  `soil_temperature_end`, `soil_moisture_end`, `light_lux_end`.

Realized exposure, provenance, scoring metadata, audit fields và warning fields
không phải model feature mặc định. Mọi cột có đúng một role hợp lệ; các giao
giữa whitelist feature và các tập cấm đều rỗng.

# 6. TRAIN package

`01_train.parquet` chứa:

- 10.080 persisted rows;
- 4.032 scored rows;
- 84 runs;
- 4 scenario: `pa1_full_002`, `pa1_full_004`, `pa1_full_018`,
  `pa1_full_021`.

# 7. VALIDATION package

`02_validation.parquet` chứa:

- 10.080 persisted rows;
- 4.032 scored rows;
- 84 runs;
- 4 scenario: `pa1_full_003`, `pa1_full_005`,
  `pa1_v2_replacement_002`, `pa1_v2_replacement_005`.

# 8. ALL package

`03_all.parquet` và `04_all.csv` cùng biểu diễn:

- 20.160 persisted rows;
- 8.064 scored rows;
- 168 runs;
- 144 matched pairs theo pair manifest có thẩm quyền;
- 8 scenario development đã khóa.

`pair_id` không được dùng đơn độc để suy ra pair count vì 24 shared-control
sentinel IDs là một phần của thiết kế lưu trữ. Không có precomputed model window,
scaler hay tensor trong release này.

# 9. Tương đương giữa các file dữ liệu

TRAIN và VALIDATION rời nhau theo run ID và primary key. Hợp của hai split bằng
chính xác ALL sau canonical sort. CSV và ALL Parquet tương đương chính xác sau
round-trip theo schema đã khóa. 168 per-run transition files ghép lại cũng bằng
nguồn aggregate B3.

# 10. Lead-in, scored interval và lookback

Mỗi run có 120 hàng liên tục:

- 504 giờ physics warm-up trước scored region;
- 432 giờ warm-up đầu bị loại khỏi dữ liệu persisted;
- 72 giờ persisted lead-in liên tục nhân quả với scored region;
- 48 giờ scored interval;
- maximum model lookback được tài liệu hóa: 24 giờ;
- forecast horizons dự kiến: +1 giờ và +3 giờ.

Không có reset simulator state giữa warm-up bị loại và lead-in được giữ. Warm-up
chỉ phục vụ khởi tạo physics; các hàng bị loại không tham gia support, overlap,
action-identifiability, scored-row hoặc accounting ML.

# 11. Annotation fidelity có giới hạn

Tám trường B6 được join 1:1 cho đủ 20.160 hàng; khóa annotation là duy nhất và
không flatten pair-level annotation xuống row-level. Release giữ nguyên:

- 23/8.064 scored RH targets tại saturation cap;
- 8 warning runs;
- 8 warning matched pairs;
- 3 persistent-warning runs;
- 0 hàng bị loại do warning.

`rh_target_at_saturation_cap`, `humidity_target_limited_fidelity` và
`near_saturation_domain_warning` có role `LIMITED_FIDELITY_METADATA` và luôn bị
loại khỏi feature mặc định. `TARGET_DEGENERACY_RISK = MEDIUM`.

# 12. Kiểm soát leakage

Validator xác nhận assigned plan và realized exposure vẫn tách biệt. Chỉ assigned
action đã biết tại forecast origin được phép làm action feature. Target `*_end`,
warning của target, realized on-seconds/duty, identifiers, split, provenance,
scoring và audit metadata đều nằm trong danh sách không được dùng làm model
feature mặc định. Không có precomputed window làm vượt ranh giới split.

# 13. Dataset manifest

`07_DATASET_MANIFEST.json` là manifest phát hành máy đọc được. Nó chứa version,
claim level, nguồn/hash, schema và dtype, role/whitelist, split membership,
accounting, temporal contract, warning accounting, embargo, limitations và trạng
thái release. Tài liệu người đọc không thay thế manifest; validator kiểm tra sự
nhất quán giữa manifest, data dictionary và dữ liệu.

# 14. Hash package

`08_SHA256SUMS.txt` băm bảy file còn lại, không tự băm chính nó:

- `01_train.parquet`: `4adb9aa3fb07a4c8a8bbe4c1131a6af34b6fe1968fbe7663fba0964bd4fcb714`
- `02_validation.parquet`: `9b7133038cc75495af3833374d25cabb009b4fc1a20df109dd3834192143afad`
- `03_all.parquet`: `11b4edd45d232ba0a752cecef8b14751c4e1f3ee53ac049a6e3e49de3ba0c45e`
- `04_all.csv`: `e51a862f01c7ad1a201e35a3f1d1781a738c9a41d8a12a1b161fe04efd543ab4`
- `05_README.md`: `91c1967469bbe4e124ab92e639793c01563cc6dc07d82f8029ec0f0c10940b1e`
- `06_DATA_DICTIONARY.md`: `01f9487b12ec8bf53c6e43f939e24e6c9a017a336d2853fae2317e8f937ee40b`
- `07_DATASET_MANIFEST.json`: `eaa852bc37efcc9c264ba252c65506d19813323de0e1f60565dcee103a1dc0c7`

# 15. Focused tests

Kết quả kiểm thử tập trung B7:

- pass: 67
- fail: 0
- skip: 0

Các test bao phủ contract/schema, freeze, builder fail-closed, đúng 8 file,
accounting, split, exact-value preservation, annotation 1:1, feature roles,
warning accounting, embargo, package docs và immutable historical hashes.

# 16. Full regression

Lệnh đã chạy:
`.venv\\Scripts\\python.exe -m unittest discover -s tests -q`

Kết quả:

- total: 777
- pass: 775
- fail: 0
- skip: 2

Cảnh báo cache Matplotlib/joblib của môi trường không phải test failure và không
làm thay đổi release.

# 17. Independent release validator

`validate_targeted_v2_release.py` độc lập với builder đã PASS 13/13 nhóm:

1. `PACKAGE_STRUCTURE`
2. `CHECKSUMS`
3. `SCHEMA`
4. `ROW_ACCOUNTING`
5. `SPLIT_INTEGRITY`
6. `SOURCE_VALUE_FREEZE`
7. `ANNOTATION_INTEGRITY`
8. `TEMPORAL_INTEGRITY`
9. `FEATURE_ROLE_SAFETY`
10. `WARNING_ACCOUNTING`
11. `CLAIM_DOCUMENTATION`
12. `NO_HELDOUT`
13. `NO_2025`

Machine-readable result nằm tại
`artifacts/targeted_intervention_v2/b7_final_release/release_validation_report.json`:
`status=PASS`, `release_validated=true`, `released=true`.

# 18. Quyết định phát hành

`FINAL_DATASET_RELEASE_STATUS = RELEASED`.

Gói 8 file là bản đóng băng duy nhất cho công việc action-conditioned tiếp theo.
Không lấy raw B3, intermediate artifacts hoặc CSV ngoài package làm input thay
thế. Release mang claim `LEVEL_3`: corpus thí nghiệm
`PHYSICS_INFORMED_SYNTHETIC` trong selected PA1 simulator domain.

# 19. Limitations bắt buộc

- Upstream parameter-universe bias và historical selection bias vẫn `HIGH`;
  independent selection chỉ bảo vệ membership hiện tại cho claim LEVEL_3, không
  biến 24 parameter sets thành mẫu thống kê đại diện cho greenhouse thực.
- Condensation model là `ADEQUATE_WITH_LIMITATION`; RH cap không chứng minh thời
  lượng condensation của phần cứng thực.
- 23 saturated RH targets giữ một phần mất thông tin; degeneracy risk là `MEDIUM`.
- Dữ liệu là physics-informed synthetic true state, không phải số đo cảm biến tám
  năm và chưa áp dụng sensor observation model.
- Physics PASS không chứng minh external validity cho mọi greenhouse thực.
- Tập held-out không được load và năm 2025 không được sử dụng.

# 20. Công việc được đề xuất tiếp theo

Đề xuất `MILESTONE_08_ACTION_CONDITIONED_LSTM_V2`: huấn luyện và đánh giá LSTM
action-conditioned từ chính release đóng băng, dùng explicit feature whitelists,
lookback 24 giờ và horizons +1/+3 giờ. Milestone đó không cần chạy simulator,
không cần regenerate hoặc sửa dataset, không dùng held-out/2025; mọi scaler,
window và model artifact phải được fit/tạo chỉ trong ranh giới TRAIN. Đây mới là
đề xuất; B7 không huấn luyện mô hình.
