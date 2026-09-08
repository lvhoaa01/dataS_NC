# Dataset Lineage

## 1. Executive Summary

**Kết luận chính — CONFIRMED.** Dataset phát hành hiện hành là `TARGETED_INTERVENTION_DATASET_V2` version `1.0.0`, loại `PHYSICS_INFORMED_SYNTHETIC`, không phải dữ liệu cảm biến nhà kính. Artifact tổng hợp có 20.160 transition, 51 cột, 168 run, trong đó 8.064 transition được đánh dấu để chấm điểm/huấn luyện target. Nguồn cuối cùng được xác định bởi `TARGETED_INTERVENTION_DATASET_V2/07_DATASET_MANIFEST.json` và được kiểm tra bởi `validate_targeted_v2_release.py::validate_release()`.

Chuỗi hình thành thực tế là:

1. `download_nha_trang_weather_2018_2025.py::fetch_year()` lấy 12 trường thời tiết ngoài trời theo giờ từ Open-Meteo Historical Weather API. Đây là reanalysis/model-based API data, không phải sensor tại nhà kính.
2. `physics.simulator.load_and_validate_weather_window()` chọn sáu cửa sổ khí hậu thuộc 2019, 2022 và 2024, kiểm tra toàn bộ raw CSV rồi nội suy tuyến tính forcing trong mỗi bước 60 giây.
3. Simulator reduced/lumped E0–E10 tích phân bốn state tổng hợp bằng RK4: nhiệt độ không khí, mật độ hơi nước, nhiệt độ vùng rễ và độ ẩm thể tích vùng rễ. RH, VPD, lux và các diagnostics được suy ra từ state/forcing.
4. Tám cấu hình PA1 thay đổi năm trục tham số. Mỗi tổ hợp scenario–weather-window chạy một control trajectory dùng plan minute-level đã đóng băng; sáu intervention trajectory tăng pump/fan/grow-light ở hai duty level.
5. `targeted_intervention_full_b3.py::run_full_candidate()` tạo 24 control + 144 intervention = 168 run. Mỗi run được mô phỏng liên tục 504 giờ warm-up + 48 giờ scored; chỉ giữ 72 giờ cuối warm-up và 48 giờ scored, tổng 120 transition/run.
6. `targeted_intervention_generation_v2.py::transition_rows()` chuyển state liên tục thành transition `S_t^- + U_t^assigned -> S_(t+1)^-`, đồng thời ghi assigned action, realized exposure và provenance.
7. B6 thêm tám annotation fidelity/audit bằng join 1:1 theo `(run_id, timestamp_start)`; B7 giữ nguyên 43 giá trị nguồn và thêm các annotation để tạo schema 51 cột.
8. TRAIN và VALIDATION được khóa theo scenario lẫn weather window trước khi mô phỏng: TRAIN dùng 2019/2022, VALIDATION dùng 2024. Không có random row split, held-out trajectory hoặc năm 2025 trong release.
9. Release chưa chứa scaler, sliding window, tensor hoặc model V2. Manifest chỉ định lookback dự kiến 24 giờ, horizon `+1h/+3h`, năm state history + ba assigned-action fields và năm target.

**Phạm vi thuật ngữ.** Trong tài liệu này, `API_OBSERVED` có nghĩa “giá trị được nhận nguyên trạng từ API”, nhưng bản thân Open-Meteo mô tả/source metadata của repository xác định chúng là historical reanalysis/model-based weather, không phải đo tại PA1. `SYNTHETIC_DYNAMIC` là state/diagnostic do simulator sinh; simulator nên được gọi là **reduced physics-inspired/physics-informed model**, không phải digital twin đã được hiệu chuẩn thực nghiệm.

## 2. Final Dataset Identification

| Thuộc tính | Giá trị | Trạng thái | Evidence |
|---|---:|---|---|
| Release | `TARGETED_INTERVENTION_DATASET_V2` v1.0.0 | CONFIRMED | `TARGETED_INTERVENTION_DATASET_V2/07_DATASET_MANIFEST.json::{release_name,release_version}` |
| Loại | `PHYSICS_INFORMED_SYNTHETIC` | CONFIRMED | manifest key `dataset_type`; `TARGETED_INTERVENTION_DATASET_V2/05_README.md` |
| ALL artifact | `03_all.parquet` / semantic mirror `04_all.csv` | CONFIRMED | manifest `files`; `build_targeted_v2_release.py::_semantic_csv_parquet_equal()` |
| Shape | 20.160 × 51 | CONFIRMED | manifest accounting; kiểm tra read-only trên Parquet ngày 2026-08-30 |
| Primary key | `(run_id, timestamp_start)` | CONFIRMED | `schema_contract.json::primary_key`; 0 duplicate key |
| Split | 10.080 TRAIN + 10.080 VALIDATION | CONFIRMED | `validate_targeted_v2_release.py`; release manifest |
| Scored | 8.064 (4.032/split) | CONFIRMED | manifest `scored_row_count`; `training_target_eligible` |
| Model artifact V2 | Không có | CONFIRMED | release README: package excludes windows/tensors/scaler/model; manifest `simulation_executed_in_release=false` |

Report B7 đã lưu ghi `FINAL_DATASET_RELEASE_STATUS=RELEASED` cùng 67 focused và 775 regression pass (`artifacts/targeted_intervention_v2/b7_final_release/release_validation_report.json`). Chạy validator read-only ngày 2026-08-30 không truyền lại các count test nên data/checksum/schema đều PASS nhưng status tức thời là `VALIDATED_PENDING_TEST_EVIDENCE`; điều này không thay đổi artifact, chỉ phản ánh CLI không được cấp evidence test lịch sử.

Ngày 2026-09-08, `SMARTGARDEN_DATASET_READABLE_V1` được tạo như một **derived human-readable projection**, không phải scientific release mới. Nó chỉ project/rename/normalize 51 cột thành năm bảng CSV: model transitions 19 cột, sensor/action view 12 cột, run metadata, row quality và interval audit. `build_readable_dataset_release.py::{build_release,validate_release}` kiểm tra source checksum, exact value projection, CSV round-trip và output checksum; simulator không được import hoặc chạy.

### Repository inventory theo vai trò

Inventory này được lập bằng cả filename scan và content search trên Python, notebook, Markdown, JSON/YAML, CSV/Parquet, batch script và test. Không tìm thấy `requirements.txt`, `pyproject.toml`, environment YAML hoặc lockfile.

| Nhóm | Thành phần có tác động đến lineage | Vai trò hiện tại |
|---|---|---|
| Acquisition | `download_nha_trang_weather_2018_2025.py`, `run_download_nha_trang_weather.bat` | Tạo active raw weather 13 cột |
| Raw data | `nha_trang_weather_2018_2025.csv`, metadata; legacy `nha_trang_weather_full_2018_2025.csv` | Forcing hiện hành; artifact cũ để phân biệt |
| Physics | `physics/{atmosphere,radiation,ventilation,crop,greenhouse,soil,simulator,config}.py` | E0–E10, RK4, state/action execution |
| Parameters | `config/greenhouse_parameters.yaml`, `generate_final_parameter_sets.py`, `final_approved_parameter_sets_v2.csv`, per-scenario YAML | Base priors, five varying axes, eight active configs |
| Targeted generation | `targeted_intervention_generation_v2.py`, `targeted_intervention_full_b3.py`, `targeted_intervention_v2.yaml` | Frozen plans, paired runs, transition creation |
| Fidelity/release | `audit_targeted_v2_b6.py`, `build_targeted_v2_release.py`, `validate_targeted_v2_release.py` | B6 annotations, B7 package, independent validation |
| Current artifacts | `outputs/targeted_intervention_v2/b3_full_candidate`, `artifacts/targeted_intervention_v2/{b6_rh_semantics_activation,b7_final_release}`, `TARGETED_INTERVENTION_DATASET_V2` | Scientific source, audit layer, final release |
| Historical model/data | `outputs/full_generation/ml`, notebooks `01`–`04`, `action_conditioned_lstm_v1.py`, V1 reports | Separate passive/V1 corpora; comparison only |
| Tests/contracts | `test_*.py`, `ACTION_CONDITIONED_DATA_CONTRACT_V2.md`, `action_conditioned_data_contract_v2.py` | Contract, temporal and regression evidence |
| Documentation | root `README.md`, milestone reports, manifests, untracked `CURRENT_DATASET_READINESS_AUDIT.md` | Supporting evidence with version/status caveats |

## 3. Data Sources

### 3.1 Nguồn raw đang được simulator dùng

| Thuộc tính | Giá trị |
|---|---|
| API | Open-Meteo Historical Weather API |
| Endpoint | `https://archive-api.open-meteo.com/v1/archive` |
| Request location | 12.24507, 109.19432 — Nha Trang |
| Grid returned | 12.200005, 109.20001, elevation 10 m |
| Timezone | `Asia/Ho_Chi_Minh` (API returned UTC offset 25.200 s) |
| Period | 2018-01-01 00:00 đến 2025-12-31 23:00 |
| Resolution | 1 giờ, 70.128 rows |
| Model/cell | `era5_seamless`, `land` |
| File | `nha_trang_weather_2018_2025.csv` (13 cột) |
| Metadata | `nha_trang_weather_2018_2025_metadata.txt` |

Source: `download_nha_trang_weather_2018_2025.py::{BASE_URL,LATITUDE,LONGITUDE,TIMEZONE,HOURLY_VARIABLES,MODEL,CELL_SELECTION}` và `fetch_year()`.

Mười hai API variables được request: `temperature_2m`, `relative_humidity_2m`, `shortwave_radiation`, `wind_speed_10m`, `surface_pressure`, `direct_radiation`, `diffuse_radiation`, `dew_point_2m`, `vapour_pressure_deficit`, `et0_fao_evapotranspiration`, `soil_temperature_0_to_7cm`, `soil_moisture_0_to_7cm`.

### 3.2 Biến API thực sự tác động dynamics

- `temperature_2m`, `relative_humidity_2m`: điều kiện biên nhiệt/ẩm ngoài trời.
- `shortwave_radiation`: solar forcing E1/E4/E7/E8.
- `wind_speed_10m`: thông gió tự nhiên E2.
- `surface_pressure`: đổi từ hPa sang Pa tại `physics.simulator._row_to_forcing()` rồi tính mật độ không khí E7.
- `direct_radiation`, `diffuse_radiation`: độ rọi trong nhà E10.

Các trường `dew_point_2m`, API VPD, API ET0 và external soil temperature/moisture được đọc và có mặt trong physics output để làm reference/context, nhưng không tham gia `evaluate_system()` dynamics hiện hành. Source: `physics/simulator.py::_row_to_forcing()`, `evaluate_system()`, `_build_output_row()`.

## 4. Raw Data Acquisition

`download_nha_trang_weather_2018_2025.py::main()` tải từng năm, retry tối đa bốn lần, kiểm tra schema/length/units/range, nối và sort timestamp. Production CSV chỉ được thay bằng `.tmp` sau khi toàn bộ 70.128 rows PASS. Không fill, interpolation, clipping hay synthetic generation ở bước downloader. Metadata hiện có xác nhận 0 missing, 0 duplicate và 0 gap.

Weather window loader không impute. `physics.simulator.load_and_validate_weather_window()` fail-fast nếu thiếu cột, non-finite, duplicate/gap hoặc không đủ `duration_days*24+1` forcing points. Trong tích phân, `interpolate_weather()` dùng linear interpolation và chặn RH về `[0,100]`, radiation/wind/VPD/ET0 về không âm.

## 5. Synthetic / Simulated Variables

| Nhóm | Biến | Bản chất | Source |
|---|---|---|---|
| State động | `temperature_inside_true` | SYNTHETIC_DYNAMIC | `physics.greenhouse.indoor_temperature_derivative()` |
| State động | `vapor_density_inside_true` | SYNTHETIC_DYNAMIC | `physics.greenhouse.vapor_density_derivative()` |
| State động | `soil_temperature_inside_true` | SYNTHETIC_DYNAMIC | `physics.soil.soil_temperature_derivative()` |
| State động | `soil_moisture_inside_true` | SYNTHETIC_DYNAMIC | `physics.soil.soil_moisture_derivative()` |
| Từ state | `humidity_inside_true`, `vpd_inside` | DERIVED | `physics.atmosphere::{relative_humidity_from_state,vapor_pressure_deficit_kpa}` |
| Radiation/light | `solar_inside`, `light_lux_inside_true` | DERIVED | `physics.radiation` |
| Flux/diagnostic | ventilation, ET, stress, condensation, drainage, air density | DERIVED/SYNTHETIC_DYNAMIC | `physics.simulator.evaluate_system()` |
| Release states | năm `*_start`, năm `*_end` | SYNTHETIC_DYNAMIC/TARGET | `targeted_intervention_generation_v2::transition_rows()` |
| Interval light | `light_lux_interval_mean` | DERIVED | 60 midpoint samples trong `interval_mean_lux()` |

Không có sensor noise trong release: `targeted_intervention_v2.yaml::sensor_noise_enabled=false`, `observation_mode=physics_true_state`; `physics/sensor_model.py::observe_without_noise()` không được áp dụng cho B3. Không có stochastic term trong state equations hoặc action plans.

## 6. Environmental Dynamic Equations

State vector là `x=[T_i, rho_vi, T_s, theta]`; forcing `w` là outdoor weather; control `u=[pump,fan,grow,vent]`. Hệ được đánh giá bởi `physics.simulator.evaluate_system()` và tích phân RK4 bước 60 s trong `rk4_step()`/`run_simulation()`. Các phương trình đầy đủ, đơn vị và tham số nằm ở `SYNTHETIC_DATA_METHOD.md`; tóm tắt:

- E0: FAO-56 saturation vapor pressure, đổi RH ↔ vapor pressure ↔ vapor density, VPD và air density.
- E1: `I_in = tau_sw max(I_out,0)`.
- E2: passive leakage + wind/stack ventilation + forced fan flow.
- E3/E4: piecewise water-stress coefficient và reduced crop/pot evapotranspiration từ radiation, VPD, moisture và grow light.
- E5: indoor vapor-density mass balance từ ET và ventilation exchange.
- E7: lumped indoor-air heat balance (solar, cover, ventilation, soil, latent, grow-light heat).
- E8: lumped root-zone heat balance.
- E9: root-zone water balance (pump − ET − drainage).
- E10: direct/diffuse irradiance → lux + grow-light lux.

Sau mỗi RK4 step, `rho_vi` vượt saturation được cap về saturation density và phần chênh được ghi là condensation mass; `theta>0.55` được cap và ghi overflow. `theta<0.05`, nhiệt độ/NaN/Inf bất thường làm run fail thay vì bị impute.

## 7. Action / Actuator Generation

### 7.1 Reference controller

`physics.simulator.actuator_schedule()` tạo minute-level plan deterministic:

- pump ON 60 s tại 06:00 và 18:00 local;
- fan ON khi `T_i >= 30°C` và `T_i >= T_out + 0.5°C`;
- grow light luôn OFF;
- passive vent state bằng 1.0.

`targeted_intervention_generation_v2.ControllerTracePolicy` chạy controller một lần cho từng scenario/window và đóng băng exact minute states. Đây là bước state-dependent duy nhất để tạo reference; paired runs sau đó execute open-loop plan, không dùng future state để override.

### 7.2 Intervention plan trong B3

Mỗi 24 context (8 scenario × 3 window tương ứng split) có một shared control và sáu intervention: pump duty `1/60` hoặc `2/60`, fan `0.5` hoặc `1.0`, grow light `0.5` hoặc `1.0`. Trong bốn episode dài ba giờ, `AssignedDutyPolicy.planned_states()` đặt actuator ON trong `round(duty*3600)` giây đầu mỗi giờ và kết hợp bằng `max` với reference.

Pump/grow episode offsets đến từ `targeted_intervention_v2.yaml::schedules`. Fan offsets là context-specific output của `targeted_intervention_full_b3._schedule_for_context()` và `artifacts/.../b2_pilot/fan_control_plan_feasibility.json`; selector chỉ dùng reference plan/provenance, không dùng sensor/physics outcome.

Dependency đúng của simulator là:

```text
weather(t) + synthetic state(t) + assigned action(t)
                         |
                         v
       RK4 reduced dynamics over [t,t+1h)
                         |
                         v
              synthetic state(t+1)
```

Assigned action là conditioning feature dự kiến. Realized `*_on_seconds`/`*_duty_fraction` chỉ là post-interval audit và bị cấm làm future feature.

## 8. Intermediate Dataset Stages

| Stage | Artifact | Shape/quan hệ | Trạng thái |
|---|---|---|---|
| Legacy raw | `nha_trang_weather_full_2018_2025.csv` | 70.128 × 17; có thêm precipitation/cloud/wind direction/gust | Historical; không có generator hiện hành được tìm thấy |
| Active raw | `nha_trang_weather_2018_2025.csv` | 70.128 × 13 | Input simulator hiện hành |
| Physics trace | `outputs/targeted_intervention_v2/b3_full_candidate/physics/*.csv` | final 120 physics rows/run | Intermediate/audit |
| Per-run transition | `.../b3_full_candidate/transitions/*.csv` | 120 × 43/run | Frozen scientific source |
| Aggregate B3 | `.../b3_full_candidate/all_transitions.csv` | 20.160 × 43 | SHA-256 `0d2dbd...f7cd8` |
| B6 annotation | `artifacts/.../b6_rh_semantics_activation/row_fidelity_annotations.csv` | join 1:1 | Adds 8 columns |
| B7 release | `TARGETED_INTERVENTION_DATASET_V2/*` | 20.160 × 51 | Current final release |
| Readable projection | `SMARTGARDEN_DATASET_READABLE_V1/*` | 5 normalized CSV tables | Derived access layer; scientific authority vẫn là B7 |

Các 30-day dataset và 24 full-horizon canonical trajectories là thế hệ baseline/passive trước đó. Chúng không được B3 dùng làm state source; B3 rerun simulator từ weather window và initial state, nhưng dùng parameter configs/manifests cùng frozen control-plan evidence.

## 9. Preprocessing

Release B7 chỉ thực hiện: typed CSV read, join 1:1 annotation, canonical sort, dtype enforcement, split filtering và Parquet/CSV serialization (`build_targeted_v2_release.py::{read_source,read_annotations,join_annotations,_write_parquet,_write_csv}`). Không có `dropna`, fill, interpolation, outlier removal, resampling, smoothing hoặc scaling ở release.

Missing/non-finite data làm contract fail. Scientific values của 43 source columns được kiểm tra exact-preserved; không row nào bị drop do RH warning. Scaler cho V2 chưa tồn tại.

## 10. Feature Engineering

- `air_humidity_*` được tính từ synthetic temperature/vapor-density state, sau đó clip `[0,100]`.
- `light_lux_*` từ direct/diffuse radiation, cover visible transmittance và grow action.
- realized duty = `on_seconds/3600`.
- `time_stratum`: EARLY_MORNING 04–07h, DAYTIME 08–16h, EVENING 17–21h, còn lại NIGHT (`time_stratum()`).
- ba RH limited-fidelity flags: true khi row scored và `air_humidity_end >= 100 - 1e-9`.
- `training_target_eligible`: B6 scoring annotation; 8.064 true.

Không có lag, rolling statistic, difference, smoothing, sin/cos calendar feature hoặc locally recomputed outdoor VPD/ET0 trong final release.

## 11. Sliding Window Construction

**Current V2 release — CONFIRMED:** không có precomputed window. Manifest ghi intended lookback 24 giờ và horizons `[1,3]`; mỗi run có 72 lead-in rows để chứa đủ causal history. **Actual V2 tensor assembly — UNKNOWN:** repository chưa có Milestone 08 implementation nên stride, số sample cuối cùng, action tensor arrangement và exact eligibility rule tại biên cuối run chưa được code hóa.

Contract lịch sử V1 (`action_conditioned_lstm_v1.py::build_samples()`) từng dùng `X_hist [B,24,8]`, `U_future [B,3,3]`, `Y [B,2,5]`, nhưng V1 dataset/model đã bị `BLOCKING_CONTRADICTION` về light timing và không được coi là implementation cho release V2.

## 12. Target Construction

Một B3 transition chứa target one-step trực tiếp là năm `*_end` state tại boundary kế tiếp. Với multi-horizon dự kiến:

```text
origin t
history: các boundary state đến S_t^-
future action: U_t cho +1h; U_t,U_(t+1),U_(t+2) cho +3h
target +1h: S_(t+1)^-
target +3h: S_(t+3)^-
```

Năm target: air temperature, air humidity, soil temperature, soil moisture, light lux. Action không phải target. Direct multi-horizon được **đề xuất** bởi B7, nhưng chưa có V2 model code; không được trình bày là đã train.

## 13. Temporal Split

TRAIN scenario: `pa1_full_002`, `pa1_full_004`, `pa1_full_018`, `pa1_full_021`; weather windows bắt đầu/scored trong 2019 và 2022. VALIDATION scenario: `pa1_full_003`, `pa1_full_005`, `pa1_v2_replacement_002`, `pa1_v2_replacement_005`; ba window trong 2024. Source: `targeted_intervention_v2.yaml::{active_scenario_membership,windows}` và `targeted_intervention_full_b3.py::{TRAIN_IDS,VALIDATION_IDS}`.

Split diễn ra trước simulation/windowing theo cả scenario và thời gian. TRAIN/VALIDATION run IDs và primary keys rời nhau. Không có TEST trong release; held-out scenario và năm 2025 bị embargo.

## 14. Final Model Input/Output

| Contract | Input | Output | Trạng thái |
|---|---|---|---|
| V2 release whitelist | 5 `*_start` history + 3 `assigned_*` actions | 5 `*_end` targets | CONFIRMED schema; chưa implement tensor/model |
| Intended V2 horizon | lookback 24 h, actions known cho interval tương ứng | direct `+1h`, `+3h` | CONFIRMED intent only |
| Action LSTM V1 | `X_hist[B,24,8]`, `U_future[B,3,3]` | `[B,2,5]` | Executed on V1; scientifically blocked, không dùng V2 |
| Canonical passive GRU/LSTM | `[B,24,8]` | one-step `[B,5]` hoặc multi `[B,5,5]` | Smoke only/full training pending; dùng 24 canonical trajectories, không dùng V2 release |

## 15. Complete End-to-End Data Lineage

```mermaid
flowchart TD
    A[Open-Meteo Historical API<br/>ERA5-Seamless hourly reanalysis] --> B[nha_trang_weather_2018_2025.csv<br/>70,128 x 13]
    C[8 verified PA1 parameter configs<br/>5 varying axes] --> F
    B --> D[Select 6 predeclared weather windows<br/>2019, 2022, 2024]
    D --> E[Linear forcing interpolation<br/>hourly to 60 s RK4 stages]
    E --> F[Reduced E0-E10 greenhouse simulator<br/>4 synthetic dynamic states]
    G[Frozen reference minute plan<br/>pump schedule + fan threshold + light off] --> H[AssignedDutyPolicy]
    I[6 deterministic intervention schedules/context<br/>pump fan grow x low high] --> H
    H --> F
    F --> J[168 continuous runs<br/>504 h warm-up + 48 h scored]
    J --> K[Persist final 72 h lead-in + 48 h scored<br/>120 transitions/run]
    K --> L[B3 all_transitions.csv<br/>20,160 x 43]
    L --> M[B6 1:1 RH fidelity/audit annotations<br/>+8 columns]
    M --> N[B7 typed sort + split + package<br/>20,160 x 51]
    N --> O[TRAIN 10,080 rows<br/>4,032 scored]
    N --> P[VALIDATION 10,080 rows<br/>4,032 scored]
    N --> S[Readable V1 projection<br/>19-column model table + 12-column sensor/action view]
    O --> Q[Intended Milestone 08 windowing<br/>lookback 24 h, horizons +1/+3]
    P --> Q
    Q -. not implemented in repository .-> R[Action-conditioned model V2]
```

## 16. Reproducibility Procedure

Tóm tắt; command và side effect chi tiết ở `DATA_PIPELINE_REPRODUCIBILITY.md`.

1. Tạo môi trường có Python/pandas/numpy/PyYAML/pyarrow; repository không có lockfile dependency.
2. Chạy downloader để tái tạo active raw weather; lệnh này gọi mạng và atomically overwrite hai raw artifacts khi PASS.
3. Tái tạo/verify 24 parameter configs và manifests bằng pipeline parameter/preflight trước B3; đây là bước tốn thời gian.
4. Tái tạo B2 frozen reference/fan-selection evidence.
5. Trong clean namespace, `targeted_intervention_full_b3.py --prepare`, `--verify`, rồi `--run` để sinh B3 một lần.
6. Chạy B6 annotation/finalization theo CLI trong `audit_targeted_v2_b6.py`.
7. Trong clean clone không có release target, chạy `build_targeted_v2_release.py --freeze-inputs`, `--verify-freeze`, `--build`; sau đó `validate_targeted_v2_release.py`.

Hiện tại end-to-end được xếp **PARTIALLY REPRODUCIBLE**: code, seeds, hashes và artifacts có đủ cho audit, nhưng thiếu dependency lock, nhiều builder refuse overwrite, full regeneration dài/có network, và exact command transcript cho toàn bộ giai đoạn tiền B2 không được đóng gói thành một entry point.

## 17. Confirmed / Inferred / Unknown

### CONFIRMED

- API source, request variables, location/timezone/period và raw integrity.
- Final release identity, schema, counts, hashes và split.
- Four-state reduced dynamics, equations, bounds, initial state, 60 s RK4 và hourly output.
- Sensor noise disabled; states are simulator true state.
- Assigned/realized action separation và exact B3 run design.
- No V2 scaler/window/model artifact.

### INFERRED

- “Physics-inspired/physics-informed” là cách gọi phương pháp phù hợp hơn “physical model chính xác”, vì nhiều config record tự ghi `PROJECT_DESIGN_ASSUMPTION`, `INITIAL_PRIOR_TO_CALIBRATE` hoặc `TO_MEASURE`.
- Release V2 được thiết kế để tránh light temporal contradiction của V1 bằng explicit pre-command boundaries; schema/validator xác nhận contract, nhưng chỉ model implementation sau này mới chứng minh toàn bộ tensor alignment.

### UNKNOWN

- Exact V2 window builder, stride, scaler policy/artifact, tensor layout và model checkpoint.
- Nguồn khoa học/hiệu chuẩn thực nghiệm cho mọi coefficient scenario-specific ngoài provenance text hiện có.
- External validity với greenhouse thật, sensor bias/noise/drift/quantization và soil-probe adapter.
- Exact one-command clean-room reproduction của toàn bộ lịch sử parameter selection → B2 → B7.

## 18. Methodological Risks

| Issue | Severity | Evidence | Why it matters | Suggested later verification |
|---|---|---|---|---|
| Không có validation nhà kính thật | HIGH | release manifest `limitations`; `observation_mode=physics_true_state` | Accuracy trên synthetic domain không chứng minh deployment accuracy/control safety | Thu sensor PA1 và đánh giá external validation |
| Parameter-universe/selection bias | HIGH | manifest `upstream parameter-universe bias remains HIGH`; `final_approved_parameter_sets_v2.csv` | 24 constrained design points không đại diện thống kê cho greenhouse thật | Predeclare sampling/calibration study với measured systems |
| Near-saturation RH mất fidelity | MEDIUM | 23 scored target, 8 runs, 3 persistent runs; B6/B7 reports | RH bị cap 100%, mất thông tin latent moisture/condensation | Kiểm tra model condensation và sensor data gần saturation |
| Condensation closure operator-split | MEDIUM | `evaluate_system(... condensation_rate_kg_s=0)`; `rk4_step()` cap sau integration | Heat release term tồn tại nhưng closure mass được áp sau RK4, có thể làm thermal coupling chưa đầy đủ | Unit/energy audit và comparison với coupled condensation model |
| Action magnitude chưa hardware-calibrated | HIGH | `targeted_intervention_v2.yaml::calibration_status` | Duty–effect relationship synthetic có thể khác actuator thật | Bench-test pump flow, fan effective flow, grow-light lux/heat |
| V2 window/scaler/model chưa implement | HIGH | release README và validator `precomputed_windows_present=false` | Chưa thể khẳng định actual training contract/leakage-free implementation | Implement Milestone 08 với per-run/split assertions trước training |
| V1 results có blocking indirect leakage | HIGH (V1 only) | `ACTION_CONDITIONED_LSTM_V1_REPORT.md::No-Leakage Design` | V1 metrics không phải scientific result cho V2 | Không reuse V1 samples/checkpoints; test V2 boundary semantics |
| Validation chưa phải final test | MEDIUM | release không chứa TEST; held-out/2025 embargo | Model selection trên validation chưa cho unbiased final estimate | Chỉ mở held-out sau khi model/protocol được freeze |
| Reproducibility environment không khóa | MEDIUM | không có requirements/pyproject; manifest chỉ ghi writer versions | Solver/serialization/numeric changes có thể đổi hashes | Thêm lockfile/container mà không thay scientific artifacts |
| Global timestamp duplicates | LOW/not defect | 19.440 duplicates khi bỏ `run_id`; primary key duplicates=0 | Người dùng có thể nhầm release là một single trajectory | Luôn group/window theo `run_id`; assert no cross-run windows |
| Paired/context dependence | MEDIUM | 24 control runs và 144 intervention runs share scenario/window/reference-plan contexts | Rows/runs trong cùng context không phải independent experimental units | Group evaluation/uncertainty by `context_id`/`pair_id` và document weighting |
| Không có stochastic observation/process noise | MEDIUM | `sensor_noise_enabled=false`; no RNG in `physics/` | Dataset không đại diện sensor uncertainty hoặc unmodeled disturbances | External sensor validation và sensitivity/noise study riêng |

Không phát hiện scaler leakage trong V2 vì V2 chưa có scaler. Ở tầng transition release, validator xác nhận split/run rời nhau, `*_end` không nằm trong feature whitelist, realized exposure/audit fields bị cấm làm feature, và target là boundary kế tiếp nên không thấy off-by-one tại bước B3. Tuy nhiên future leakage, target leakage, cross-run window và scaler leakage **chưa thể được chứng nhận ở tensor/model V2** cho đến khi Milestone 08 tồn tại. Baseline notebook và Action LSTM V1 đều fit StandardScaler trên TRAIN only theo implementation; concern hiện tại là không được ngầm tái sử dụng artifact V1 cho V2.

### Consistency findings

| Bất nhất/khác phiên bản | Evidence | Cách ghi nhận, không tự hòa giải |
|---|---|---|
| Raw legacy có 17 cột, active raw có 13 cột | hai CSV root; `download_nha_trang_weather_2018_2025.py::CSV_COLUMNS` chỉ sinh 13 cột | Không xác định được từ repository hiện tại script nào sinh bản 17 cột; simulator hiện dùng bản 13 cột |
| B3 kết luận `FULL_CANDIDATE_FAIL`, B6/B7 kết luận release được | B3 execution/audit reports; B6 semantic decision; B7 release report | B6 đổi semantics thành limited fidelity và thêm annotation; không sửa/drop 43 scientific values |
| V1 report có model metrics nhưng cũng có `BLOCKING_CONTRADICTION` | `ACTION_CONDITIONED_LSTM_V1_REPORT.md::No-Leakage Design` | Metrics V1 chỉ diagnostic; không phải kết quả V2 |
| Passive canonical corpus và targeted action corpus đều được gọi là dataset ML ở tài liệu khác nhau | `outputs/full_generation/ml`, notebooks 01–04; B7 manifest | Đây là hai corpus/pipeline khác nhau, không nối lineage trực tiếp |
| Root `README.md` gần như trống trong khi milestone reports chứa contract chi tiết | root `README.md` (15 bytes) và các report/manifest | Không dùng root README làm source authority |
| `CURRENT_DATASET_READINESS_AUDIT.md` nói action dataset chưa sẵn sàng nhưng final V2 release đã có | file audit đang untracked; B7 manifest/report | Audit đó phản ánh thời điểm/phạm vi trước release V2; cần gắn version/date nếu tiếp tục dùng |
| Stored B7 report là `RELEASED`, validator không có test-count flags trả `VALIDATED_PENDING_TEST_EVIDENCE` | B7 stored report; read-only validator run 2026-08-30 | Data checks đều PASS; khác nhau do evidence counts đầu vào CLI, không phải data drift |
| Config/milestone trung gian còn status hoặc flag lịch sử không mô tả final package | `targeted_intervention_v2.yaml`; B3/B6/B7 reports | Ưu tiên final manifest cho release status, nhưng giữ nguyên stage status khi kể lineage |

## 19. Source Evidence Index

Nguồn quan trọng nhất:

- Raw acquisition: `download_nha_trang_weather_2018_2025.py::{fetch_year,validate_year_payload,build_summary,main}`.
- Weather validation/interpolation/integration: `physics/simulator.py::{load_and_validate_weather_window,interpolate_weather,evaluate_system,rk4_step,run_simulation}`.
- Dynamics: `physics/{atmosphere,radiation,ventilation,crop,greenhouse,soil}.py`.
- Base parameters/provenance: `config/greenhouse_parameters.yaml`; active scenario values: `final_approved_parameter_sets_v2.csv` và các `config_file` được index.
- B3 plan/transition construction: `targeted_intervention_generation_v2.py::{AssignedDutyPolicy,ControllerTracePolicy,transition_rows}`; `targeted_intervention_full_b3.py::{_schedule_for_context,run_full_candidate}`.
- B6/B7: `audit_targeted_v2_b6.py`; `build_targeted_v2_release.py::{join_annotations,validate_release_frame,build_release}`.
- Final machine-readable contract: `artifacts/targeted_intervention_v2/b7_final_release/schema_contract.json`; `TARGETED_INTERVENTION_DATASET_V2/07_DATASET_MANIFEST.json`.
- Historical model distinction: `action_conditioned_lstm_v1.py::{build_samples,ForecastDataset,ActionConditionedLSTM}` và `ACTION_CONDITIONED_LSTM_V1_REPORT.md`.

Claim-level lookup chi tiết nằm ở `DATA_PIPELINE_EVIDENCE_INDEX.md`.
