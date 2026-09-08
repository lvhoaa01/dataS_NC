# Dataset Schema

## Scope

Dictionary này mô tả final artifact `TARGETED_INTERVENTION_DATASET_V2/03_all.parquet` (20.160 × 51). Dtype/unit/role chính thức đến từ `artifacts/targeted_intervention_v2/b7_final_release/schema_contract.json`; origin và generation method được đối chiếu với `targeted_intervention_generation_v2.py::transition_rows()` và `build_targeted_v2_release.py::join_annotations()`.

`API_OBSERVED` không xuất hiện trực tiếp trong final 51 columns: Open-Meteo fields chỉ làm forcing upstream. Năm greenhouse state đều là synthetic/derived true state. “Feature?” bên dưới nghĩa là thuộc explicit V2 whitelist; release chưa tạo tensor/model.

## Data Dictionary — State, Action and Target

| Column | Dtype | Meaning / unit | Origin | Generation / dependency | Preprocessing | Feature? | Target? |
|---|---|---|---|---|---|---|---|
| `timestamp_start` | string | Local transition start | IDENTIFIER | simulator boundary `t`; part of key with `run_id` | ISO string, canonical sort | No | No |
| `timestamp_end` | string | Next boundary / local time | IDENTIFIER | `timestamp_start + 1h` | Contract asserts exactly 1h | No | No |
| `air_temperature_start` | float64 | Indoor air temperature / °C | SYNTHETIC_DYNAMIC | `T_i(t)` from E7/RK4 | No scaling in release | Yes, history | No |
| `air_humidity_start` | float64 | Indoor RH / % | DERIVED | E0 from `T_i(t),rho_v,i(t)`, clip `[0,100]` | No scaling | Yes, history | No |
| `soil_temperature_start` | float64 | Root-zone temperature / °C | SYNTHETIC_DYNAMIC | `T_s(t)` from E8/RK4 | None | Yes, history | No |
| `soil_moisture_start` | float64 | Root-zone VWC / m³/m³ | SYNTHETIC_DYNAMIC | `theta(t)` from E9/RK4 | upper saturation closure 0.55 in simulator | Yes, history | No |
| `light_lux_start` | float64 | Pre-command illuminance / lux | DERIVED | E10 from direct/diffuse API radiation and previous-boundary grow action | nonnegative E10 | Yes, history | No |
| `assigned_pump_duty_fraction` | float64 | Known pump plan / [0,1] | CONTROL_ACTION | mean of 60 minute plan states for `[t,t+1)` | Exact float64 | Yes, future action | No |
| `assigned_fan_duty_fraction` | float64 | Known fan plan / [0,1] | CONTROL_ACTION | frozen reference plus intervention plan | Exact float64 | Yes, future action | No |
| `assigned_grow_light_duty_fraction` | float64 | Known light plan / [0,1] | CONTROL_ACTION | frozen reference plus intervention plan | Exact float64 | Yes, future action | No |
| `pump_on_seconds` | float64 | Realized pump exposure / s | DERIVED | accumulated internal-step ON time | bounded 0..3600 | No, audit | No |
| `fan_on_seconds` | float64 | Realized fan exposure / s | DERIVED | accumulated internal-step ON time | bounded 0..3600 | No, audit | No |
| `grow_light_on_seconds` | float64 | Realized light exposure / s | DERIVED | accumulated internal-step ON time | bounded 0..3600 | No, audit | No |
| `pump_duty_fraction` | float64 | Realized pump duty / [0,1] | DERIVED | `pump_on_seconds/3600` | exact contract check | No, audit | No |
| `fan_duty_fraction` | float64 | Realized fan duty / [0,1] | DERIVED | `fan_on_seconds/3600` | exact contract check | No, audit | No |
| `grow_light_duty_fraction` | float64 | Realized light duty / [0,1] | DERIVED | `grow_light_on_seconds/3600` | exact contract check | No, audit | No |
| `air_temperature_end` | float64 | Indoor air at next boundary / °C | TARGET | `T_i(t+1)` E7/RK4 | none in release | No | Yes |
| `air_humidity_end` | float64 | Indoor RH at next boundary / % | TARGET | E0 from next `T_i,rho_v`; saturation closure/clip applies | none; B6 warning attached | No | Yes |
| `soil_temperature_end` | float64 | Root-zone temperature at next boundary / °C | TARGET | `T_s(t+1)` E8/RK4 | none | No | Yes |
| `soil_moisture_end` | float64 | Root-zone VWC at next boundary / m³/m³ | TARGET | `theta(t+1)` E9/RK4 | upper closure may apply | No | Yes |
| `light_lux_end` | float64 | Next pre-command illuminance / lux | TARGET | E10 at weather boundary `t+1`, previous-minute plan state | nonnegative | No | Yes |
| `light_lux_interval_mean` | float64 | Mean interval illuminance / lux | DERIVED | mean of 60 E10 midpoint evaluations | none | No, audit | No |

Source symbols: `action_conditioned_data_contract_v2::{START_OBSERVATION_COLUMNS,ASSIGNED_PLAN_COLUMNS,REALIZED_*,END_OBSERVATION_COLUMNS}`; `targeted_intervention_generation_v2::{boundary_lux,interval_mean_lux,dynamic_observation,transition_rows}`.

## Data Dictionary — Identity, Split and Provenance

| Column | Dtype | Meaning | Origin | Generation / dependency | Preprocessing | Feature? | Target? |
|---|---|---|---|---|---|---|---|
| `run_id` | string | Unique trajectory ID; primary key part | IDENTIFIER | B3 counter/role | canonical sort | No | No |
| `scenario_id` | string | Active PA1 parameter scenario | IDENTIFIER | one of eight locked IDs | none | No | No |
| `parameter_set_id` | string | Verified parameter config ID | IDENTIFIER | equals scenario ID in B3 | hash checked | No | No |
| `window_id` | string | Weather regime/window | IDENTIFIER | one of six config windows | none | No | No |
| `pair_id` | string | Matched intervention pair/reference ID | IDENTIFIER | unique for intervention; shared-control sentinel for controls | none | No | No |
| `control_run_id` | string | Matched control run | IDENTIFIER | B3 run design | none | No | No |
| `intervention_run_id` | string | Matched intervention run | IDENTIFIER | B3 run design; control sentinel where shared | none | No | No |
| `schedule_id` | string | `frozen_control` or low/high schedule | IDENTIFIER | selected B3 schedule | none | No | No |
| `declared_intervention` | string | pump/fan/grow/shared control | IDENTIFIER | schedule actuator | none | No | No |
| `pair_role` | string | `CONTROL`/`INTERVENTION` | IDENTIFIER | B3 role | none | No | No |
| `split` | string | `TRAIN`/`VALIDATION` | IDENTIFIER | locked scenario/window allocation before simulation | split filter in B7 | No | No |
| `time_stratum` | string | Four local-day categories | TIME_FEATURE | `time_stratum(timestamp_start)` | categorical; not encoded | No | No |
| `is_scored` | int8 | Scored interval indicator | DERIVED | 1 iff `timestamp_start >= score_start` | cast int8 | No | No |
| `source_type` | string | Source label | IDENTIFIER | constant `synthetic_targeted_intervention_v2` | none | No | No |
| `assigned_plan_known_at_start` | int8 | Known-plan invariant | DERIVED | constant 1 | contract requires `{1}` | No | No |
| `override_reason` | string | Action override audit | IDENTIFIER | constant `NONE` | none | No | No |
| `simulator_sha256` | string | Simulator bundle hash | IDENTIFIER | `simulator_hash()` | exact preservation | No | No |
| `configuration_hash` | string | Model-value config hash | IDENTIFIER | verified parameter config | exact preservation | No | No |
| `weather_hash` | string | Selected forcing hash | IDENTIFIER | `forcing_hash(weather)` | exact preservation | No | No |
| `temporal_contract_version` | string | Transition contract version | IDENTIFIER | constant `action_conditioned_v2.0` | contract check | No | No |
| `observation_mode` | string | Observation semantics | IDENTIFIER | constant `physics_true_state` | contract check | No | No |

## Data Dictionary — B6 Fidelity and Audit Annotations

| Column | Dtype | Meaning | Origin | Generation / dependency | Preprocessing | Feature? | Target? |
|---|---|---|---|---|---|---|---|
| `rh_target_at_saturation_cap` | bool | Scored RH target at cap | DERIVED | `is_scored==1 && air_humidity_end>=100-1e-9` | 1:1 B6 join | No | No |
| `humidity_target_limited_fidelity` | bool | Limited RH fidelity flag | DERIVED | same B6 row semantics | 1:1 join | No | No |
| `near_saturation_domain_warning` | bool | Simulator domain warning | DERIVED | same B6 row semantics | 1:1 join | No | No |
| `hard_scientific_validity_pass` | bool | Parent-run hard gate | DERIVED | B6 run annotation expanded to row | 1:1 row file | No | No |
| `required_pair_integrity_pass` | bool | Pair-integrity gate | DERIVED | B6 pair/run evidence | 1:1 row file | No | No |
| `training_target_eligible` | bool | Eligible scored target | DERIVED | B6: true for 8.064 scored rows | 1:1 join | No | Scoring selector, not physical target |
| `training_ineligibility_reason` | string | `NONE` or `NOT_SCORED_HISTORY` | DERIVED | B6 eligibility rule | 1:1 join | No | No |
| `default_model_feature` | bool | Annotation feature guard | DERIVED | constant false | contract asserts all false | No | No |

Source: `audit_targeted_v2_b6.py` annotation outputs; `build_targeted_v2_release.py::{read_annotations,join_annotations,validate_release_frame}`; `schema_contract.json::b6_attached_columns`.

## Upstream API Schema

Active raw CSV has timestamp plus 12 fields, all `API_OBSERVED` in the restricted sense “retrieved from API reanalysis”:

| Column | Unit | Simulator use |
|---|---|---|
| `temperature_2m` | °C | Dynamic forcing |
| `relative_humidity_2m` | % | Dynamic forcing |
| `shortwave_radiation` | W/m² | Dynamic forcing |
| `wind_speed_10m` | m/s | Dynamic forcing |
| `surface_pressure` | hPa | Dynamic forcing after ×100 to Pa |
| `direct_radiation` | W/m² | E10 light |
| `diffuse_radiation` | W/m² | E10 light |
| `dew_point_2m` | °C | Reference/context only |
| `vapour_pressure_deficit` | kPa | Reference/context only; indoor VPD recalculated from state |
| `et0_fao_evapotranspiration` | mm | Reference/context only; greenhouse ET calculated locally |
| `soil_temperature_0_to_7cm` | °C | External context only, not root-zone state |
| `soil_moisture_0_to_7cm` | m³/m³ | External context only, not root-zone state |

Source: `download_nha_trang_weather_2018_2025.py::HOURLY_VARIABLES`; `physics.simulator::{RAW_WEATHER_COLUMNS,_row_to_forcing,evaluate_system}`.

## Dataset Statistics

### Final release

| Metric | ALL | TRAIN | VALIDATION |
|---|---:|---:|---:|
| Rows | 20,160 | 10,080 | 10,080 |
| Columns | 51 | 51 | 51 |
| Runs | 168 | 84 | 84 |
| Scored rows | 8,064 | 4,032 | 4,032 |
| Scenarios | 8 | 4 | 4 |
| Missing values | 0 | 0 | 0 |
| Duplicate primary keys | 0 | 0 | 0 |

Temporal coverage ALL: 2019-06-14 00:00 đến 2024-10-11 23:00 across six disjoint replicated windows. TRAIN ends 2022-11-11 23:00; VALIDATION begins 2024-04-01 00:00. Within each run timestamps are hourly, continuous and 120 rows long. There are only 720 unique wall-clock timestamps across 20.160 rows; 19.440 global timestamp duplicates are expected because multiple scenario/action runs share time. The correct key is `(run_id,timestamp_start)`.

Numerical min/max kiểm tra trực tiếp từ `03_all.parquet`:

| Variable group | Min | Max |
|---|---:|---:|
| air temperature start/end (°C) | 24.0106 | 40.0269 |
| air humidity start/end (%) | 40.1783 | 100 |
| soil temperature start/end (°C) | 27.9066 | 37.2422 |
| soil moisture start/end (m³/m³) | 0.181149 | 0.439434 |
| light start/end (lux) | 0 | 94,245.712 |
| light interval mean (lux) | 0 | 93,339.2592 |
| assigned/realized pump duty | 0 | 0.0333333 |
| assigned/realized fan duty | 0 | 1 |
| assigned/realized grow duty | 0 | 1 |

### Dataset versions and relationships

| Version/artifact | Shape | Period | Relationship/current use |
|---|---:|---|---|
| `nha_trang_weather_full_2018_2025.csv` | 70,128 × 17 | 2018–2025 | Legacy broader raw version; no current generator found |
| `nha_trang_weather_2018_2025.csv` | 70,128 × 13 | 2018–2025 | Active raw forcing |
| `outputs/greenhouse_simulation_30days.csv` | 720 × 33 | Jun 2024 | Early physics validation artifact |
| `outputs/greenhouse_ml_dataset_30days.csv` | 720 × 9 | Jun 2024 | Early canonical ML artifact |
| `outputs/full_generation/ml/*.csv` (24 indexed) | 70,128 × 9 each | 2018–2025 | Canonical passive/time-series V2; different modeling corpus |
| Targeted Intervention V1 | 108 runs/7,776 scored rows | selected 2019/2022/2024 | Historical action corpus; light-timing contradiction, not current |
| B3 `all_transitions.csv` | 20,160 × 43 | selected windows | Frozen scientific source for current release |
| Current B7 release | 20,160 × 51 | selected 2019/2022/2024 | B3 + eight B6 annotations; current final dataset |

### Readable normalized projection

`SMARTGARDEN_DATASET_READABLE_V1` là projection không làm thay đổi scientific values. Nó giải quyết việc schema audit 51 cột khó đọc bằng cách tách theo responsibility:

| File | Rows × columns | Purpose |
|---|---:|---|
| `01_model_transitions.csv` | 20,160 × 19 | 5 start states + 3 assigned actions → 5 end targets, cùng time/key/split/source/eligibility |
| `02_sensor_action_view.csv` | 20,160 × 12 | View sensor-like tại transition start; vẫn được gắn `source_type=synthetic_targeted_intervention_v2` |
| `03_runs.csv` | 168 × 17 | Scenario, pair, split, hashes và observation provenance; một row/run |
| `04_row_quality.csv` | 20,160 × 10 | Scoring eligibility, RH limited-fidelity và integrity flags |
| `05_interval_audit.csv` | 20,160 × 9 | Realized post-interval exposure và mean lux; không phải future feature |
| `06_DATA_DICTIONARY.csv` | 67 × 9 | Mapping column, dtype, unit, source, role và model usage |

Builder source: `build_readable_dataset_release.py::{make_views,validate_views,build_dictionary,build_release}`. Package manifest/source checksums chứng minh projection lấy trực tiếp từ B7 `04_all.csv`; không chạy simulation, windowing, scaler hoặc model.

Statistics evidence: `TARGETED_INTERVENTION_DATASET_V2/07_DATASET_MANIFEST.json`, stored B7 validation report, and read-only pandas checks on 2026-08-30. No dataset file was modified.
