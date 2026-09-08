# Forecast Dataset Contract

## 1. Current Release Boundary

`TARGETED_INTERVENTION_DATASET_V2` is a transition corpus, not a pre-windowed supervised tensor dataset. It contains one-hour causal transitions:

```text
S_t^- + U_t^assigned -> S_(t+1)^-
```

Source: `ACTION_CONDITIONED_DATA_CONTRACT_V2.md::Transition Contract`; `action_conditioned_data_contract_v2.py`; `targeted_intervention_generation_v2.py::transition_rows()`.

The package explicitly excludes sliding windows, tensors, scalers, model checkpoints and training logs (`TARGETED_INTERVENTION_DATASET_V2/05_README.md`). Therefore this document separates **implemented release schema** from **intended Milestone 08 contract** and historical model implementations.

`SMARTGARDEN_DATASET_READABLE_V1/01_model_transitions.csv` là projection 19 cột thuận tiện hơn của cùng transition contract. Nó không thay đổi whitelist, không tạo tensor và không phải evidence rằng Milestone 08 đã được implement. `02_sensor_action_view.csv` chỉ là view 12 cột tại start boundary; không dùng view đó để suy ra target cuối run nếu không xử lý boundary contract rõ ràng.

## 2. Implemented V2 Feature and Target Whitelist

Historical state candidates, exact order:

```text
air_temperature_start
air_humidity_start
soil_temperature_start
soil_moisture_start
light_lux_start
```

Future-known assigned actions, exact order:

```text
assigned_pump_duty_fraction
assigned_fan_duty_fraction
assigned_grow_light_duty_fraction
```

Targets, exact order:

```text
air_temperature_end
air_humidity_end
soil_temperature_end
soil_moisture_end
light_lux_end
```

Evidence: `schema_contract.json::{historical_state_feature_columns,assigned_action_columns,target_columns}` and release manifest. All realized exposure, timestamps, IDs, split/scoring/warning/audit fields are excluded by `never_model_feature_columns`.

## 3. Sampling and Episode Contract

- Sampling interval: 1 hour.
- Rows/run: 120 continuous transitions.
- Lead-in: first 72 rows, `is_scored=0`, valid causal history.
- Scored: next 48 rows, `is_scored=1`, `training_target_eligible=true` after B6.
- Intended maximum lookback: 24 hours.
- Intended forecast horizons: +1 hour and +3 hours.
- Windows must remain inside a single `run_id`; global timestamp alone is not unique.
- TRAIN/VALIDATION split is already assigned at row/run level; no random split after windowing.

Evidence: release manifest keys `lead_in_rows_per_run`, `scored_rows_per_run`, `lookback_intended_hours`, `forecast_horizons_hours`; `build_targeted_v2_release.py::validate_release_frame()`.

## 4. Timestamp Example

For an origin `t = 2024-04-04 12:00`, an intended 24-hour history is:

```text
Input state boundaries:
2024-04-03 13:00 ... 2024-04-04 12:00

Known assigned actions:
U_t       for [2024-04-04 12:00, 13:00)  -> needed by +1h and +3h
U_(t+1)   for [2024-04-04 13:00, 14:00)  -> needed only by +3h
U_(t+2)   for [2024-04-04 14:00, 15:00)  -> needed only by +3h

Targets:
S_(t+1)^- at 2024-04-04 13:00
S_(t+3)^- at 2024-04-04 15:00
```

This mapping follows the V2 boundary semantics and mirrors the horizon-safe concept used historically in V1. However, no V2 `Dataset` class currently assembles these arrays; exact row-index implementation remains UNKNOWN.

## 5. Current V2 Shapes

| Object | Confirmed shape/status |
|---|---|
| One transition state start | `[5]` |
| One assigned action interval | `[3]` |
| One transition target/end | `[5]` |
| Stored table | `[20,160, 51]` conceptually |
| Intended history | 24 steps × 5 state values, plus action conditioning per future interval |
| Actual `X_hist` V2 | UNKNOWN — not implemented |
| Actual `U_future` V2 | UNKNOWN — not implemented |
| Actual `y` V2 | UNKNOWN — not implemented |
| Stride/sample count | UNKNOWN — not implemented |
| Sequence type | Intended direct multi-horizon; actual V2 model absent |

It would be unsafe to copy V1 shapes into V2 documentation as fact. Milestone 08 must define whether historical assigned/realized actions join the recurrent history, how scored eligibility applies at +3h near episode end, and whether one common anchor set is used for both horizons.

## 6. Scaling Contract

**V2 release:** no scaler exists and no fit has occurred. Any future scaler must be fit on TRAIN only and preserve action fractions `[0,1]`; this is a methodological requirement inferred from earlier locked preprocessing patterns, not yet an implemented V2 fact.

Historical implementations:

- Canonical notebook 01: separate `StandardScaler` for five continuous features and five targets; binary actions passthrough; `partial_fit` on 20 development TRAIN trajectories from 2018–2023 only.
- Action LSTM V1: history-sensor and target `StandardScaler` fit on V1 TRAIN samples only; duty fractions passthrough.

Evidence: `notebooks/01_ml_preprocessing_and_windowing.ipynb::fit_train_only_scalers`; `action_conditioned_lstm_v1.py::fit_train_only_scalers()`. These scaler artifacts are not valid substitutes for V2 unless a future contract explicitly proves compatibility.

## 7. Temporal Split

| Split | Scenarios | Weather years/windows | Rows/scored |
|---|---|---|---:|
| TRAIN | pa1_full_002, 004, 018, 021 | two 2019 windows + one 2022 window | 10,080 / 4,032 |
| VALIDATION | pa1_full_003, 005, pa1_v2_replacement_002, 005 | three 2024 windows | 10,080 / 4,032 |
| TEST | none in package | held-out and 2025 embargoed | 0 |

This is both scenario-disjoint and temporally separated. `build_targeted_v2_release.py::validate_release_frame()` checks no run overlap, locked membership and absence of 2025.

## 8. Model Contracts in Repository

| Model/corpus | History input | Action input | Output | Strategy | Training status |
|---|---|---|---|---|---|
| Persistence, canonical V2 | last state in 24h history | ignored | `[B,5]` or `[B,H,5]` | one/direct multi | Implemented baseline; full scientific run pending in reports |
| GRU/LSTM one-step, canonical V2 | `[B,24,8]` | actions embedded in past rows only | `[B,5]` | seq-to-one | smoke validated; full training pending |
| GRU/LSTM multi-horizon, canonical V2 | `[B,24,8]` | no future action | `[B,5 horizons,5]` for 1/3/6/12/24h | direct | smoke validated; full training pending |
| Operational LSTM, canonical V2 | `[B,L,8]`, L=24/48/72 | no future action | `[B,2,5]` for 1/3h | direct | smoke validated; full ablation pending |
| Action LSTM V1, targeted V1 | `X_hist[B,24,8]` | `U_future[B,3,3]` | `[B,2,5]` | direct horizon-specific heads | Executed, but results diagnostic only due blocking light leak |
| Intended Action LSTM V2 | 24h V2 state history | assigned future actions only | five states at +1/+3h | direct intended | Not implemented/trained |

Canonical 8-feature order is five state variables plus `pump_state`, `fan_state`, `grow_light_state`. Action LSTM V1 aligned historical duty at rows `t-24..t-1`, future plan at `t..t+2`, targets at `t+1,t+3`; see `action_conditioned_lstm_v1.py::build_samples()`.

## 9. Historical V1 Model Details (Not the Final V2 Contract)

`ActionConditionedLSTM` uses an LSTM history encoder (`input_size=8`, hidden 64, one layer). The +1h action encoder sees three values from interval 0; +3h sees nine values across intervals 0–2; two heads each emit five scaled targets. Loss is equal-weight MSE, optimizer AdamW, LR 1e-3, weight decay 1e-4, batch 256, max 50 epochs, patience 7, gradient clip 1.0, seeds 42/43/44.

The V1 row-level audit found 720 anchors where future grow duty was indirectly visible through contemporaneous `light_lux[t]`, plus 324 misaligned +1 light targets. Status: `BLOCKING_CONTRADICTION`. Source: `ACTION_CONDITIONED_LSTM_V1_REPORT.md::No-Leakage Design`. V1 checkpoints/metrics must not be cited as validated performance of final V2.

## 10. Leakage Guard Checklist for Milestone 08

Before calling the V2 contract implemented, verify in code:

1. every window belongs to one `run_id` and one split;
2. history ends at `S_t^-`, never contains action/observation from `[t,t+1)`;
3. +1 head can see only `U_t`; +3 head can see `U_t..U_(t+2)`;
4. realized exposure and interval mean never enter future features;
5. target flags derived from `*_end` never enter inputs;
6. scaler fits TRAIN only and is applied unchanged to VALIDATION;
7. no window target crosses the persisted run end or split;
8. common anchor semantics across horizons are documented;
9. no duplicate sample expansion from shared controls/pairs;
10. final test/held-out remains closed until protocol freeze.

## 11. Confirmed / Inferred / Unknown

- CONFIRMED: stored one-step transition semantics, whitelist, hourly sampling, split, 72+48 lifecycle, intended 24h/+1/+3.
- INFERRED: a horizon-safe V2 implementation will likely resemble the V1 separate history/action tensors, but must use corrected pre-command boundaries.
- UNKNOWN: V2 tensor shapes, stride, scaler, sample count, architecture, loss, checkpoint and inference pipeline because Milestone 08 code is absent.
