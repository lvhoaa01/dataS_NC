# Action-Conditioned LSTM V1 Report

## Background

Notebook 05 found historical pump support, policy-confounded fan support, and no grow-light intervention support. Notebook 06 repaired grow-light support with 108 bounded, paired synthetic runs and reached `READY_FOR_ACTION_CONDITIONED_MODELING`. This milestone uses that final targeted dataset only.

## Notebook 04 Forecasting Contract

Notebook 04 is architecture and optimizer context only. Its boundary-state actuator contract is not reused. Milestone 07 explicitly introduces `ACTION_CONDITIONED_HISTORY_CONTRACT_V1`.

## Notebook 05 Actuator Audit Result

Pump was `SUPPORTED`; fan was `SUPPORTED` but policy-confounded; grow light was `TARGETED_DATA_REQUIRED`. These historical conclusions are preserved.

## Notebook 06 Targeted Intervention Result

Final targeted readiness is `READY_FOR_ACTION_CONDITIONED_MODELING`: 108 unique runs, 72 pair comparisons, 7,776 scored rows, no held-out CSV, and no 2025 data. The pilot and final readiness remain distinct.

## Why Future Actions Require A New Model Contract

Row `t` sensors are states at `t`, while row `t` duty is exposure over `[t,t+1h)`. Consequently duty at `t` is future plan interval zero and cannot enter history ending at `t`.

## Temporal Alignment

History sensors use `t-23..t`; their aligned duty values use rows `t-24..t-1`, representing intervals ending at each sensor timestamp. Future actions use rows `t..t+2`; targets are sensors at `t+1` and `t+3`.

## Action-Conditioned History Contract V1

`X_hist` has shape `[B,24,8]`: five scaled sensor states plus three unscaled previous-interval duty fractions. Provenance and natural-light audit context are excluded.

## Future Action Plan

`U_future` has shape `[B,3,3]` in pump, fan, grow-light order. The +1h head receives only interval zero; the +3h head receives all three intervals.

## No-Leakage Design

The deterministic toy gate proves the duty columns at `t` are absent from history and present at `U_future[0]`. The architecture gate proves changing intervals one and two leaves +1h output identical. Windows remain within one run, window, and split.

The post-training row-level audit nevertheless found a **blocking indirect leak**: persisted `light_lux[t]` changes contemporaneously with grow-light duty row `t`, although that duty is declared as future interval `[t,t+1h)`. It found `720` eligible history rows where U0 is visible through `light_lux[t]`, and `324` +1 target rows whose algebraic light response requires U1. Status: `BLOCKING_CONTRADICTION`. The direct duty-column toy test was necessary but not sufficient.

## Dataset Construction

Notebook 06 persisted 72 scored hours per run. Milestone 07 replayed each of 36 control contexts to recover its immutable 24-hour lead-in, and accepted it only after the scored tail reproduced the persisted control at maximum absolute difference `7.28e-12`. Pair tables were not expanded into training rows.

## Train / Validation

TRAIN uses 54 runs from 2019/2022 and `3726` forecast anchors. VALIDATION uses 54 runs from 2024 and `3726` anchors. Held-out scenarios and year 2025 remain embargoed.

## Preprocessing

History sensor and target `StandardScaler` objects were fit on TRAIN only. Past and future duty fractions remain in `[0,1]`.

## Passive LSTM Baseline

The matched passive model uses the same `[B,24,8]` history encoder, targets, split, scalers, seeds, optimizer, and stopping policy, but ignores `U_future`. Parameter count: `19594`.

## Action-Conditioned LSTM

The action model uses horizon-specific action encoders and has `19978` trainable parameters. It makes no real-world causal claim.

## Training Protocol

Three seeds `[42, 43, 44]` were trained with AdamW, learning rate 0.001, batch size 256, equal-weight scaled-target MSE, gradient clipping 1.0, and early stopping patience 7. Device: `cpu`. Total training runtime: `104.86` seconds.

## Standard Forecast Results

The following completed model outputs are retained as diagnostics only because the temporal contract audit blocked scientific readiness.

| model | horizon_h | target | mae | rmse |
| --- | --- | --- | --- | --- |
| action_conditioned | 1 | air_humidity | 3.51608 | 4.60027 |
| action_conditioned | 1 | air_temperature | 0.668866 | 0.848549 |
| action_conditioned | 1 | light_lux | 4731.34 | 6685.69 |
| action_conditioned | 1 | soil_moisture | 0.00177725 | 0.00239518 |
| action_conditioned | 1 | soil_temperature | 0.268757 | 0.34646 |
| action_conditioned | 3 | air_humidity | 4.20266 | 5.50043 |
| action_conditioned | 3 | air_temperature | 0.770837 | 1.00737 |
| action_conditioned | 3 | light_lux | 5648.61 | 8088.77 |
| action_conditioned | 3 | soil_moisture | 0.00177296 | 0.00235674 |
| action_conditioned | 3 | soil_temperature | 0.284449 | 0.367074 |
| passive | 1 | air_humidity | 3.31303 | 4.31827 |
| passive | 1 | air_temperature | 0.699699 | 0.89249 |
| passive | 1 | light_lux | 5151.8 | 7158.88 |
| passive | 1 | soil_moisture | 0.00188827 | 0.00251018 |
| passive | 1 | soil_temperature | 0.268837 | 0.348536 |
| passive | 3 | air_humidity | 4.01292 | 5.33253 |
| passive | 3 | air_temperature | 0.829582 | 1.06757 |
| passive | 3 | light_lux | 6482.49 | 9535.25 |
| passive | 3 | soil_moisture | 0.001947 | 0.00261129 |
| passive | 3 | soil_temperature | 0.270334 | 0.355444 |
| persistence | 1 | air_humidity | 2.83441 | 4.02709 |
| persistence | 1 | air_temperature | 0.708372 | 0.95656 |
| persistence | 1 | light_lux | 7349.11 | 10652.6 |
| persistence | 1 | soil_moisture | 0.00139979 | 0.00261406 |
| persistence | 1 | soil_temperature | 0.180798 | 0.213714 |
| persistence | 3 | air_humidity | 7.71817 | 10.4435 |
| persistence | 3 | air_temperature | 2.01742 | 2.66252 |
| persistence | 3 | light_lux | 20724.3 | 28822.3 |
| persistence | 3 | soil_moisture | 0.00383188 | 0.00499869 |
| persistence | 3 | soil_temperature | 0.523544 | 0.618458 |

## Grow-Light Active Results

| model | horizon_h | target | mae | rmse |
| --- | --- | --- | --- | --- |
| action_conditioned | 1 | air_humidity | 3.51127 | 4.6957 |
| action_conditioned | 1 | air_temperature | 0.558792 | 0.735645 |
| action_conditioned | 1 | light_lux | 4287.75 | 5485.68 |
| action_conditioned | 1 | soil_moisture | 0.00166588 | 0.00225022 |
| action_conditioned | 1 | soil_temperature | 0.231389 | 0.282128 |
| action_conditioned | 3 | air_humidity | 4.28971 | 5.45159 |
| action_conditioned | 3 | air_temperature | 0.596549 | 0.790531 |
| action_conditioned | 3 | light_lux | 4939.09 | 6483.5 |
| action_conditioned | 3 | soil_moisture | 0.0016191 | 0.00219694 |
| action_conditioned | 3 | soil_temperature | 0.251857 | 0.31216 |
| passive | 1 | air_humidity | 3.36357 | 4.33405 |
| passive | 1 | air_temperature | 0.602441 | 0.788351 |
| passive | 1 | light_lux | 4644.7 | 6034.55 |
| passive | 1 | soil_moisture | 0.00174575 | 0.00230976 |
| passive | 1 | soil_temperature | 0.238797 | 0.296268 |
| passive | 3 | air_humidity | 4.04911 | 5.06104 |
| passive | 3 | air_temperature | 0.700452 | 0.889782 |
| passive | 3 | light_lux | 5973.63 | 8413.79 |
| passive | 3 | soil_moisture | 0.0018025 | 0.00242286 |
| passive | 3 | soil_temperature | 0.236864 | 0.305536 |
| persistence | 1 | air_humidity | 2.33561 | 3.46366 |
| persistence | 1 | air_temperature | 0.608462 | 0.841139 |
| persistence | 1 | light_lux | 6967.07 | 9853.53 |
| persistence | 1 | soil_moisture | 0.00103314 | 0.00211491 |
| persistence | 1 | soil_temperature | 0.174863 | 0.200333 |
| persistence | 3 | air_humidity | 6.43925 | 8.95187 |
| persistence | 3 | air_temperature | 1.62647 | 2.26699 |
| persistence | 3 | light_lux | 16657.4 | 24792.7 |
| persistence | 3 | soil_moisture | 0.00323257 | 0.00453759 |
| persistence | 3 | soil_temperature | 0.518563 | 0.584433 |

## Transition Results

| model | horizon_h | target | mae | rmse |
| --- | --- | --- | --- | --- |
| action_conditioned | 1 | air_humidity | 3.56501 | 4.70584 |
| action_conditioned | 1 | air_temperature | 0.547978 | 0.719782 |
| action_conditioned | 1 | light_lux | 4303.9 | 5550.38 |
| action_conditioned | 1 | soil_moisture | 0.00171257 | 0.00229544 |
| action_conditioned | 1 | soil_temperature | 0.232127 | 0.284711 |
| action_conditioned | 3 | air_humidity | 4.35354 | 5.52085 |
| action_conditioned | 3 | air_temperature | 0.607054 | 0.800185 |
| action_conditioned | 3 | light_lux | 5144.8 | 6846.24 |
| action_conditioned | 3 | soil_moisture | 0.00164334 | 0.00220281 |
| action_conditioned | 3 | soil_temperature | 0.253462 | 0.315333 |
| passive | 1 | air_humidity | 3.42388 | 4.32368 |
| passive | 1 | air_temperature | 0.586343 | 0.772289 |
| passive | 1 | light_lux | 4676.5 | 6169.24 |
| passive | 1 | soil_moisture | 0.00181491 | 0.00238251 |
| passive | 1 | soil_temperature | 0.237932 | 0.296631 |
| passive | 3 | air_humidity | 4.13842 | 5.16474 |
| passive | 3 | air_temperature | 0.709154 | 0.8972 |
| passive | 3 | light_lux | 6180.87 | 8648.2 |
| passive | 3 | soil_moisture | 0.00183579 | 0.00245042 |
| passive | 3 | soil_temperature | 0.238806 | 0.308197 |
| persistence | 1 | air_humidity | 2.40156 | 3.50005 |
| persistence | 1 | air_temperature | 0.616716 | 0.840296 |
| persistence | 1 | light_lux | 6975.01 | 9856.42 |
| persistence | 1 | soil_moisture | 0.00119268 | 0.00236097 |
| persistence | 1 | soil_temperature | 0.178172 | 0.2035 |
| persistence | 3 | air_humidity | 6.65195 | 9.12413 |
| persistence | 3 | air_temperature | 1.68013 | 2.30777 |
| persistence | 3 | light_lux | 17567.3 | 25618.4 |
| persistence | 3 | soil_moisture | 0.00347284 | 0.00472015 |
| persistence | 3 | soil_temperature | 0.524308 | 0.590849 |

## Paired Response Results

| model | horizon_h | target | paired_delta_mae | paired_delta_rmse | paired_delta_bias | sign_agreement |
| --- | --- | --- | --- | --- | --- | --- |
| action_conditioned | 1 | air_temperature | 0.0901978 | 0.1298 | -0.0287414 | 0.812469 |
| action_conditioned | 1 | light_lux | 2546.14 | 3179.01 | -520.175 | 0.787037 |
| action_conditioned | 3 | air_temperature | 0.12976 | 0.166503 | -0.0178609 | 0.746939 |
| action_conditioned | 3 | light_lux | 2119.42 | 2574.2 | 130.524 | 0.940278 |
| passive | 1 | air_temperature | 0.113429 | 0.150272 | -0.0672057 | 0.821518 |
| passive | 1 | light_lux | 2606.3 | 3161.11 | -1495.76 | 0.812963 |
| passive | 3 | air_temperature | 0.181079 | 0.216295 | -0.0871386 | 0.645351 |
| passive | 3 | light_lux | 2138.96 | 2904.14 | -1014.66 | 0.669444 |

These deltas compare controlled synthetic intervention responses, not real-world causal effects.

## Same-History Action Sensitivity

| horizon_h | target | mean_absolute_predicted_delta | sign_agreement |
| --- | --- | --- | --- |
| 1 | air_temperature | 0 | NA |
| 1 | light_lux | 0 | 0 |
| 3 | air_temperature | 0.109005 | 0.916667 |
| 3 | light_lux | 1631.02 | 1 |

## Action Shuffle Ablation

| ablation | horizon_h | target | rmse |
| --- | --- | --- | --- |
| correct_action | 1 | air_temperature | 0.735645 |
| correct_action | 1 | light_lux | 5485.68 |
| correct_action | 3 | air_temperature | 0.790531 |
| correct_action | 3 | light_lux | 6483.5 |
| shuffled_action | 1 | air_temperature | 0.780647 |
| shuffled_action | 1 | light_lux | 6000.49 |
| shuffled_action | 3 | air_temperature | 0.950529 |
| shuffled_action | 3 | light_lux | 7569.63 |

The shuffled/correct grow-active light RMSE ratio is `1.13376`.

## Zero-Action Diagnostic

| ablation | horizon_h | target | rmse |
| --- | --- | --- | --- |
| correct_action | 1 | air_temperature | 0.735645 |
| correct_action | 1 | light_lux | 5485.68 |
| correct_action | 3 | air_temperature | 0.790531 |
| correct_action | 3 | light_lux | 6483.5 |
| zero_action | 1 | air_temperature | 0.770674 |
| zero_action | 1 | light_lux | 6463.15 |
| zero_action | 3 | air_temperature | 0.952235 |
| zero_action | 3 | light_lux | 7830.99 |

Zero-action results are a model diagnostic and are not causal counterfactual estimates.

## Multi-Seed Robustness

All seed-specific checkpoints and metrics are retained. The manifest and `seed_summary.csv` report means and standard deviations; no best seed is hidden.

## Limitations

- Validation is development evidence, not the final held-out generalization test.
- Fan remains policy-confounded; results describe action-conditioned predictive dynamics.
- Pump support is not interpreted as clean intervention identification here.
- Synthetic paired effects are not proof of real-world causality.
- Deployment still requires real sensor calibration, including the soil-moisture adapter.

## Action Signal Learning Status

`ACTION_SIGNAL_LEARNING_STATUS = REVIEW_REQUIRED`

The numerical thresholds were committed in `action_conditioned_lstm_v1.json` before training. The initial metric-only classification was `PARTIAL`, but it is superseded by `REVIEW_REQUIRED` because a hard temporal-alignment gate failed. Thresholds and completed diagnostics remain persisted; none were adjusted after the result.

## Next Step

Do not begin another milestone automatically. First resolve the light timestamp convention without changing the +1 horizon-safety rule: either persist interval-end/interval-average illuminance aligned to U0, or explicitly redefine the light target and regenerate only the bounded Notebook 06 intervention windows. Then rerun the unchanged V1 architecture. Do not add a custom causal/pairwise loss, relax thresholds, or proceed to candidate-action optimization while this contract is ambiguous.
