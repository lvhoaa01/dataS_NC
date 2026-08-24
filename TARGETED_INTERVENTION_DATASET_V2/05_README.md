# Targeted Intervention Dataset V2

Đây là bộ dữ liệu tổng hợp dựa trên mô hình vật lý
(`PHYSICS_INFORMED_SYNTHETIC`) từ reduced greenhouse physics simulator, dùng
historical Nha Trang weather forcing. Đây **không phải** measured greenhouse
sensor dataset và không phải tám năm trạng thái cảm biến nhà kính đo trực tiếp.

## Claim và provenance

Release `TARGETED_INTERVENTION_DATASET_V2` version `1.0.0` giữ claim `LEVEL_3` cho
action-conditioned environment forecasting `+1h/+3h` trong selected PA1
simulator domain. Scientific corpus là frozen B3; readiness dùng B6 RH Readiness
Semantics V2. Scenario membership được chọn độc lập để phủ parameter space
trong legacy approved synthetic design universe.

- TRAIN: `pa1_full_002`, `pa1_full_004`, `pa1_full_018`, `pa1_full_021`
- VALIDATION: `pa1_full_003`, `pa1_full_005`, `pa1_v2_replacement_002`, `pa1_v2_replacement_005`
- Held-out trajectories: embargoed và không nằm trong package.
- Năm 2025: không dùng.
- Không có real-greenhouse validation.

Upstream parameter-universe bias vẫn `HIGH`: 24 design points không phải mẫu
ngẫu nhiên hoặc đại diện thống kê cho greenhouse thực. Independent 8 selection
không xóa limitation upstream này.

## Package và accounting

- Runs / matched pairs: 168 / 144
- Persisted / scored transitions: 20,160 / 8,064
- TRAIN rows / scored: 10,080 / 4,032
- VALIDATION rows / scored: 10,080 / 4,032
- Schema columns / fingerprint: 51 / `be75548ae798ad86acd402cbf9695de0db9747c7633c0a5b28828fa25a2bad20`

`01_train.parquet`, `02_validation.parquet`, `03_all.parquet` và `04_all.csv`
chứa transition corpus. CSV là semantic mirror exact sau dtype-safe round-trip
của ALL Parquet. Release không chứa sliding windows, tensors, scaler, model,
notebook hoặc training log.

## Temporal semantics

```text
S_t^- + U_t^assigned -> S_(t+1)^-
```

`S_t^-` là năm observation ngay trước command. `U_t^assigned` là action plan
được gán và biết trước interval `[t,t+1h)`. `S_(t+1)^-` là observation ở next
pre-command boundary. Realized exposure chỉ biết sau interval và chỉ dùng làm
historical/audit evidence, không phải future-known action.

Mỗi run giữ 72 lead-in rows (`is_scored=0`) liền kề trước 48 scored rows
(`is_scored=1`). Lead-in là causal history hợp lệ, không phải invalid data, và
giữ `LOOKBACK=24` tự chứa. Release không chứa precomputed windows; Milestone 08
phải tự tạo windows trong từng run cho horizons `+1h` và `+3h`.

## Feature contract

Baseline model phải dùng whitelist trong `07_DATASET_MANIFEST.json`:

- historical state: năm exact `*_start` fields;
- assigned future action: ba exact `assigned_*_duty_fraction` fields;
- targets: năm exact `*_end` fields.

Realized duty/on-seconds, provenance, scoring, audit và warning flags không phải
model feature mặc định. Không dùng kiểu “mọi cột trừ target”.

## Limited-fidelity warning

Có 23/8.064 scored RH targets tại saturation cap, thuộc 8 runs, 8 matched pairs,
4 scenarios và 3 windows; 3 runs có persistent warning `>5%`. Target degeneracy
risk là `MEDIUM`. Tuy vậy, 168/168 runs hard-valid và 144/144 pairs PASS. Không
row nào bị drop vì RH warning.

Các field `rh_target_at_saturation_cap`, `humidity_target_limited_fidelity` và
`near_saturation_domain_warning` là `LIMITED_FIDELITY_METADATA`, luôn
`DEFAULT_MODEL_FEATURE=false`. Warning không phải numerical failure. RH target
gốc được giữ, không impute, jitter, unclip hoặc reconstruct.

## Limitations bắt buộc

- Claim chỉ là `LEVEL_3` / `PHYSICS_INFORMED_SYNTHETIC`.
- Upstream parameter-universe bias và historical selection bias vẫn `HIGH`.
- Pump/action envelope là simulator prior, chưa hardware calibrated.
- Near-saturation humidity fidelity là `LIMITED`; 23 RH labels tại cap có
  partial information loss.
- Condensation model là `ADEQUATE_WITH_LIMITATION`, không chứng minh exact
  hardware condensation duration.
- Dataset không phải physically accurate ground truth cho mọi greenhouse,
  không phải fully validated digital twin và không chứng minh autonomous-control
  safety.
- Không có sensor observation/noise, lag, bias, drift hoặc quantization model.
- Không có real greenhouse validation; held-out tiếp tục embargoed; 2025 unused.
