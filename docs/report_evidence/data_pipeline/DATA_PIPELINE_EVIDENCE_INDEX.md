# Data Pipeline Evidence Index

Status meanings: **CONFIRMED** = direct code/config/data evidence; **INFERRED** = strong interpretation from multiple sources; **UNKNOWN** = repository does not establish the claim.

| Claim | Status | Evidence |
|---|---|---|
| Final dataset is `TARGETED_INTERVENTION_DATASET_V2` v1.0.0 | CONFIRMED | `TARGETED_INTERVENTION_DATASET_V2/07_DATASET_MANIFEST.json::{release_name,release_version}`; stored B7 validator report |
| Final dataset is physics-informed synthetic, not greenhouse sensor measurements | CONFIRMED | manifest `dataset_type`; `05_README.md`; all rows `observation_mode=physics_true_state` |
| ALL dataset has 20,160 rows and 51 columns | CONFIRMED | manifest accounting; `validate_targeted_v2_release.py`; read-only Parquet check |
| Release source is B3 43-column transitions plus eight B6 annotations | CONFIRMED | `schema_contract.json::{source_column_order,b6_attached_columns}`; `build_targeted_v2_release.py::join_annotations()` |
| B7 changes no 43 scientific source values | CONFIRMED | `build_targeted_v2_release.py` exact series checks; B7 report `scientific_values_preserved=true` |
| Outdoor forcing comes from Open-Meteo Historical Weather API | CONFIRMED | `download_nha_trang_weather_2018_2025.py::{BASE_URL,fetch_year}` |
| Requested location is 12.24507, 109.19432 in Asia/Ho_Chi_Minh | CONFIRMED | downloader constants; raw metadata |
| API returned grid is about 12.200005, 109.20001, elevation 10 m | CONFIRMED | `nha_trang_weather_2018_2025_metadata.txt::api returned metadata by year` |
| Active raw data uses ERA5-Seamless and land cell selection | CONFIRMED | downloader `{MODEL,CELL_SELECTION}`; raw metadata |
| Raw active CSV spans 2018-01-01 through 2025-12-31 hourly | CONFIRMED | downloader expected boundaries; metadata; 70,128-row read-only check |
| Raw active CSV has 12 weather variables plus timestamp | CONFIRMED | `download_nha_trang_weather_2018_2025.py::HOURLY_VARIABLES,CSV_COLUMNS` |
| Raw active CSV has zero missing/duplicates/gaps | CONFIRMED | metadata PASS; downloader validation functions |
| API fields are reanalysis/model-based, not local weather station sensors | CONFIRMED | downloader `build_summary()` provenance notes; raw metadata |
| API external soil fields are not greenhouse root-zone measurements | CONFIRMED | raw metadata provenance notes; simulator uses them only as output context |
| API dew point/VPD/ET0 are not used in greenhouse state derivative | CONFIRMED | `physics.simulator.evaluate_system()` does not reference them; `_build_output_row()` labels reference/context |
| Weather is interpolated linearly inside hourly intervals | CONFIRMED | `physics.simulator.interpolate_weather()` |
| Internal dynamics timestep is 60 seconds; output is hourly | CONFIRMED | `targeted_intervention_v2.yaml::{internal_dt_seconds,interval_seconds}`; `run_simulation()` |
| Integrator is classical RK4 | CONFIRMED | `physics.simulator.rk4_step()` k1–k4 weighted derivative |
| Dynamic state is indoor T, vapor density, soil T and soil moisture | CONFIRMED | `physics.greenhouse.GreenhouseState` |
| Indoor temperature is synthetic | CONFIRMED | `physics.greenhouse.indoor_temperature_derivative()` and RK4 state |
| Indoor humidity is derived from synthetic T/vapor density | CONFIRMED | `physics.atmosphere.relative_humidity_from_state()` |
| Root-zone temperature/moisture are synthetic and not copied from Open-Meteo soil | CONFIRMED | `physics.soil`; simulator `evaluate_system()`; external soil only context |
| Indoor lux is derived from API direct/diffuse radiation and grow-light action | CONFIRMED | `physics.radiation.indoor_illuminance_lux()` |
| Sensor noise is disabled and no sensor observation model is applied | CONFIRMED | `targeted_intervention_v2.yaml::{sensor_noise_enabled,observation_mode}`; release README |
| Physics/action generation contains no stochastic noise term | CONFIRMED | no RNG in `physics/`; deterministic `AssignedDutyPolicy` |
| Parameter-universe sampling seed is 20260816 | CONFIRMED | `generate_final_parameter_sets.py::SAMPLING_SEED`; manifest rows |
| Eight active scenarios vary five approved axes | CONFIRMED | `final_approved_parameter_sets_v2.csv`; `generate_final_parameter_sets.py::CONFIG_PATHS` |
| Coefficients are fully calibrated for the real PA1 greenhouse | UNKNOWN | many config statuses say `TO_CALIBRATE`/`TO_MEASURE`; no real calibration dataset |
| Reference pump pulses occur 06:00 and 18:00 for 60 seconds | CONFIRMED | `config/greenhouse_parameters.yaml::controls`; `actuator_schedule()` |
| Reference fan is temperature/delta controlled | CONFIRMED | `physics.simulator.actuator_schedule()` thresholds 30°C and +0.5°C |
| Reference grow light is OFF | CONFIRMED | config `grow_light_baseline_state=0`; `actuator_schedule()` |
| Paired B3 runs use frozen open-loop reference plans | CONFIRMED | `ControllerTracePolicy`, `AssignedDutyPolicy.__call__()` discards state/weather; B3 hash checks |
| Interventions only increase the declared actuator above reference | CONFIRMED | `AssignedDutyPolicy._fallback_duties()/planned_states()` max logic; B3 pair validation |
| B3 has two duty levels for each of pump/fan/grow light | CONFIRMED | `targeted_intervention_v2.yaml::schedules`; B3 schedule list |
| Fan event selection used no physics/sensor outcome | CONFIRMED | fan feasibility JSON `forbidden_outcome_fields_used=[]`, `sensor_or_physics_outcome_used_for_timestamp_selection=false` |
| Each B3 context has one shared control and six interventions | CONFIRMED | `targeted_intervention_full_b3.py::run_full_candidate()`; execution record 24 controls/144 interventions |
| Each run evolves continuously for 504 warm-up + 48 scored hours | CONFIRMED | config lifecycle; B3 generation `total_hours`; no reset |
| Only final 72 warm-up hours plus 48 scored hours are persisted | CONFIRMED | `transition_rows()` filter and B3 validation; 120 rows/run |
| Initial indoor/soil temperature equals first outdoor temperature; theta=0.4 | CONFIRMED | `physics.simulator.create_initial_state()`; config `initial_theta` |
| Supersaturated vapor is capped after RK4 and recorded as condensation | CONFIRMED | `physics.simulator.rk4_step()` saturation closure |
| Current RK4 derivative does not couple post-step condensation heat | CONFIRMED | derivative accepts condensation rate but `evaluate_system()` calls default 0; closure occurs after step |
| Soil moisture is capped above 0.55; falling below 0.05 fails | CONFIRMED | `rk4_step()`; config bounds |
| Final state targets are next pre-command boundaries | CONFIRMED | `transition_rows()` `result_state_at(index+1)`; schema temporal boundary |
| Realized duty is post-interval audit, not future-known input | CONFIRMED | V2 contract; schema roles; validator feature safety |
| TRAIN/VALIDATION split is deterministic, not random | CONFIRMED | explicit scenario/window allocation in config/B3; no random split |
| TRAIN and VALIDATION are both scenario- and time-disjoint | CONFIRMED | config membership/windows; B7 validator split integrity |
| Held-out trajectories and year 2025 are absent | CONFIRMED | B7 validator `NO_HELDOUT`, `NO_2025` |
| Release has 23 saturated scored RH targets in 8 runs | CONFIRMED | B6/B7 stored reports; `validate_release_frame()` checkpoint |
| Saturated RH rows were not dropped, imputed or jittered | CONFIRMED | release README; B7 warning accounting `rows_dropped_due_to_warning=0` |
| Release has no missing values | CONFIRMED | schema contract non-null; read-only Parquet check |
| Release has no duplicate primary keys | CONFIRMED | B7 validator; read-only `(run_id,timestamp_start)` check |
| Duplicate wall-clock timestamps across runs are expected | CONFIRMED | 720 unique timestamps vs 20,160 rows; run is primary-key component |
| B7 performs no scaling or normalization | CONFIRMED | `build_targeted_v2_release.py::build_release()` only join/validate/sort/serialize |
| V2 scaler is fit on TRAIN only | UNKNOWN | no V2 scaler implementation/artifact exists |
| V2 release includes no precomputed sliding windows | CONFIRMED | release README; validator `precomputed_windows_present=false` |
| Intended V2 lookback is 24 hours and horizons are +1/+3 hours | CONFIRMED | release manifest and README |
| Exact V2 tensor shapes and stride are implemented | UNKNOWN | Milestone 08 code absent |
| No trained model on the current V2 release exists in repository | CONFIRMED | release excludes model; manifest recommends future Milestone 08 |
| Action LSTM V1 used `[B,24,8]`, `[B,3,3]` → `[B,2,5]` | CONFIRMED | `action_conditioned_lstm_v1.py::{build_samples,ForecastDataset,ActionConditionedLSTM}` |
| V1 action-model results are not valid final V2 results | CONFIRMED | V1 report `BLOCKING_CONTRADICTION`; different corpus/contract |
| Canonical baseline scaler was train-only | CONFIRMED | notebook 01 `fit_train_only_scalers`; report |
| Canonical baseline full GRU/LSTM scientific training remains incomplete | CONFIRMED | training/multi-horizon reports say full training pending |
| Full release cannot currently be reproduced with one command | CONFIRMED | multiple one-shot stages; no orchestration/lockfile |
| Current package checksums/schema can be revalidated | CONFIRMED | `validate_targeted_v2_release.py` read-only run PASS 2026-08-30 |
| No real greenhouse benchmark was identified in repository | CONFIRMED | release limitations; no sensor dataset identified |
| Synthetic dynamics is not established as a fully validated digital twin | CONFIRMED | manifest limitations; config calibration statuses |
| Readable V1 is a projection, not a regenerated scientific dataset | CONFIRMED | `build_readable_dataset_release.py` imports no simulator; `07_MANIFEST.json::{scientific_values_modified,simulation_executed}` are false |
| Readable model table has 19 columns and preserves all 13 scientific contract columns | CONFIRMED | `build_readable_dataset_release.py::MODEL_TRANSITION_COLUMNS,validate_views()`; readable manifest |
| Sensor/action view has 12 columns and explicitly labels its synthetic origin | CONFIRMED | `SENSOR_ACTION_COLUMNS`; all `source_type=synthetic_targeted_intervention_v2` |
| Run-level hashes/provenance are no longer repeated in the model table | CONFIRMED | `03_runs.csv`; `RUN_COLUMNS`; one-row-per-run assertion |
| All readable tabular artifacts use UTF-8 CSV | CONFIRMED | readable manifest `tabular_format`; builder `write_csv()` |

## File/Symbol Quick Map

| Question | Primary source |
|---|---|
| API nào, biến nào? | `download_nha_trang_weather_2018_2025.py::{fetch_year,HOURLY_VARIABLES}` |
| State/forcing schema? | `physics.greenhouse::{GreenhouseState,WeatherForcing,ActuatorState}` |
| Phương trình? | `physics/{atmosphere,radiation,ventilation,crop,greenhouse,soil}.py` |
| Tích phân/bounds? | `physics.simulator::{interpolate_weather,evaluate_system,rk4_step,run_simulation}` |
| Parameter nào được dùng? | `physics.config.ParameterConfig.to_model_parameters()`; active config files indexed by manifest |
| Action plan? | `targeted_intervention_generation_v2::{AssignedDutyPolicy,ControllerTracePolicy}` |
| B3 corpus? | `targeted_intervention_full_b3.py::run_full_candidate()` |
| Transition timing? | `targeted_intervention_generation_v2::transition_rows()` |
| B6 annotation? | `audit_targeted_v2_b6.py`; B6 activation artifacts |
| B7 package? | `build_targeted_v2_release.py::{join_annotations,validate_release_frame,build_release}` |
| Final schema/roles? | `schema_contract.json`; release manifest |
| Historical forecasting code? | notebook 01–04; `action_conditioned_lstm_v1.py` |
| Readable/compact release? | `build_readable_dataset_release.py`; `SMARTGARDEN_DATASET_READABLE_V1/{07_MANIFEST.json,08_README.md}` |
