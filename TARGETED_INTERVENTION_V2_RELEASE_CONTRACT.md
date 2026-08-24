# Targeted Intervention V2 — Release Contract B7

Version: `targeted_v2_release_contract_v1.0`

Release: `TARGETED_INTERVENTION_DATASET_V2` / `1.0.0`

Status: `PREDECLARED_BEFORE_RELEASE_BUILD`

## 1. Phạm vi

Milestone 07C-B7 chỉ đóng băng, nối metadata, sắp xếp, serialize, lập tài liệu,
hash và validate frozen B3 corpus đã được B6 authorize. B7 không chạy simulator,
không regenerate, không sửa scientific value, không đổi scenario/split/action,
không đổi RH guard và không train model.

Claim được khóa ở `LEVEL_3`, loại dữ liệu `PHYSICS_INFORMED_SYNTHETIC`, phục vụ
action-conditioned environment forecasting `+1h/+3h` trong selected PA1
simulator domain. Release không phải dữ liệu cảm biến đo, không đại diện thống
kê cho greenhouse thực và không phải digital twin đã hardware-calibrated.

## 2. Authorization và giới hạn provenance

B7 chỉ được build khi machine checkpoint B6 giữ đồng thời:

```text
TARGETED_V2_DATASET_STATUS = READY_FOR_ACTION_CONDITIONED_MODELING
SCIENTIFIC_DATASET_READY = true
RELEASE_AUTHORIZED = true
RELEASE_PACKAGE_CREATED = false
READINESS_GATES = 32 PASS / 0 FAIL
```

Đoạn historical seasonal-preflight trong Action-Conditioned Data Contract V2
được đọc theo chronology của dự án: 07C-A và 07C-B1 về sau đã chọn lại tám
scenario bằng rule chỉ dùng parameter và chấp nhận 24 set như
`LEGACY_APPROVED_DESIGN_UNIVERSE` chỉ cho claim Level 3. Vì vậy blocker
membership hiện hành được giải quyết trong declared synthetic domain; nó không
xóa sự thiên lệch upstream. Release vẫn bắt buộc công bố:

```text
UPSTREAM_PARAMETER_UNIVERSE_BIAS = HIGH
HISTORICAL_SELECTION_BIAS = HIGH
```

Đây là reconciliation tài liệu theo quyết định B1/B6 sau đó, không rewrite B3,
B4, B5 hoặc B6 history và không nâng claim.

## 3. Frozen inputs

Trước export phải tạo
`artifacts/targeted_intervention_v2/b7_final_release/input_freeze_manifest.json`
và xác minh lại hash của:

- 168 transition CSV theo run và `all_transitions.csv` B3;
- aggregate 505-file B3 raw inventory;
- B3 run/pair manifests và final audit;
- active membership/split và final parameter universe;
- B6 row/run/pair annotations, semantics, summary, gates và final audit;
- `ACTION_CONDITIONED_DATA_CONTRACT_V2.md`;
- machine schema contract B7.

Raw B3 hiện không được Git quản lý; do đó 505-file inventory hash là evidence
bắt buộc, không thể thay bằng commit ID đơn độc.

## 4. Corpus và temporal semantics

Release giữ transition-level corpus đầy đủ:

```text
S_t^- + U_t^assigned -> S_(t+1)^-
```

- `S_t^-`: năm state `*_start`, cùng pre-command boundary;
- `U_t^assigned`: ba `assigned_*_duty_fraction`, biết tại đầu interval;
- `S_(t+1)^-`: năm target `*_end`, next pre-command boundary;
- realized `*_on_seconds` và realized `*_duty_fraction`: history/audit, không
  phải future-known action;
- `light_lux_interval_mean`: interval diagnostic, chỉ audit.

Mỗi run phải có đúng 120 rows liên tục: 72 lead-in `is_scored=0`, sau đó 48
scored rows `is_scored=1`. Lead-in hợp lệ được giữ để `LOOKBACK=24` tự chứa;
432 warm-up-only hours không vào release.

## 5. Canonical schema

Machine authority:

`artifacts/targeted_intervention_v2/b7_final_release/schema_contract.json`

Release giữ nguyên thứ tự 43 cột authoritative của B3/Action-Conditioned Data
Contract V2, sau đó append đúng tám trường B6 không trùng:

```text
rh_target_at_saturation_cap
humidity_target_limited_fidelity
near_saturation_domain_warning
hard_scientific_validity_pass
required_pair_integrity_pass
training_target_eligible
training_ineligibility_reason
default_model_feature
```

Chín trường annotation trùng source được equality-check trước join. Join dùng
khóa `(run_id, timestamp_start)`, quan hệ `1:1`, cover 20.160/20.160 rows.
Pair annotations không được flatten vào transition table vì shared control có
thể thuộc sáu pairs.

Canonical dtypes:

- mọi state/action/exposure/diagnostic numeric: `float64`;
- `is_scored`, `assigned_plan_known_at_start`: `int8`;
- B6 boolean flags: `bool`;
- identifier, hash, timestamp, label và reason: `string`.

Schema fingerprint là SHA-256 của canonical UTF-8 JSON array chứa theo đúng
column order bốn field `name`, `dtype`, `role`, `unit`, với compact separators
và `ensure_ascii=false`.

## 6. Feature roles và whitelist

Mỗi cột có đúng một role trong enum:

```text
PRIMARY_KEY
SPLIT_METADATA
PROVENANCE_METADATA
STATE_START
STATE_END_TARGET
ASSIGNED_ACTION
HISTORICAL_EXPOSURE_AUDIT
SCORING_METADATA
LIMITED_FIDELITY_METADATA
AUDIT_ONLY
```

Không có `UNKNOWN`. Baseline model contract chỉ dùng explicit whitelist:

- historical state: năm `*_start`;
- future action: ba `assigned_*_duty_fraction`;
- targets: năm `*_end`.

Mọi provenance, scoring, realized exposure, audit và limited-fidelity column
nằm trong `never_model_feature_columns`. Warning flags luôn
`DEFAULT_MODEL_FEATURE=false`; target columns không nằm trong input whitelist.

## 7. Warning semantics

Không thay RH guard `0.05`, cap `100.0%` hoặc tolerance `1e-9`.

```text
rh_target_at_saturation_cap =
    is_scored == 1 AND air_humidity_end >= 100.0 - 1e-9
```

Release giữ nguyên mọi warning row, không drop/impute/jitter/unclip. Expected
checkpoint là 23 warning rows, 8 affected runs và 3 persistent-warning runs;
classifier không hardcode các con số này.

## 8. Primary key, sort và split

- primary key: `(run_id, timestamp_start)`;
- canonical row sort: `split`, `run_id`, `timestamp_start`;
- TRAIN và VALIDATION disjoint theo key và run ID;
- ALL là exact ordered union sau canonical sort;
- true pair count lấy từ B3 pair manifest (`144`), không lấy
  `all_transitions.pair_id.nunique()` vì có 24 shared-control sentinel IDs;
- held-out IDs và năm 2025 bị cấm.

## 9. Serialization

Package cuối có đúng tám file đã khóa. Parquet dùng `pyarrow`, không giảm
precision. CSV dùng `%.17g`, LF và phải round-trip exact sau canonical dtype
cast. `08_SHA256SUMS.txt` hash đúng 01–07, không tự hash chính nó.

Build phải fail closed, refuse silent overwrite, build trong staging ngoài
package, chạy pre-release checks rồi atomic promote. Sau khi tạo checksum, mọi
thay đổi 01–07 bắt buộc rebuild checksum và rerun validator.

## 10. Independent validation gate

Validator độc lập phải đọc package và frozen sources từ disk, không gọi lại
export helper. Các nhóm bắt buộc là:

```text
PACKAGE_STRUCTURE CHECKSUMS SCHEMA ROW_ACCOUNTING SPLIT_INTEGRITY
SOURCE_VALUE_FREEZE ANNOTATION_INTEGRITY TEMPORAL_INTEGRITY
FEATURE_ROLE_SAFETY WARNING_ACCOUNTING CLAIM_DOCUMENTATION
NO_HELDOUT NO_2025
```

Chỉ khi mọi nhóm PASS, focused B7 tests không fail và full regression không
fail thì `FINAL_DATASET_RELEASE_STATUS=RELEASED`. Nếu fail, package chỉ là
candidate thất bại validation; B7 không tự sửa scientific source.

