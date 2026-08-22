# Targeted Actuator Intervention Dataset V1 Report

Date: `2026-08-22` (`Asia/Saigon`)

## Background

Notebook 04 locked the forecasting baseline at 24 history hours, horizons
`(+1h,+3h)`, historical input `[B,24,8]`, and target `[B,2,5]`. This milestone
does not rewrite that contract and does not train a model.

## Notebook 05 FULL Result

The executed FULL Colab notebook and persisted full artifacts were cross-checked:

```text
NOTEBOOK_05_EXECUTION_VERIFIED = YES
NOTEBOOK_05_ARTIFACT_CONSISTENCY = PASS
ACTION_CONDITIONED_MODEL_READINESS = TARGETED_DATA_REQUIRED
```

The full audit used 20/20 development scenarios, verified temporal semantics,
did not load held-out CSVs, did not use final tests and did not train a model.
Pump and fan are `SUPPORTED`; grow light is `TARGETED_DATA_REQUIRED` with zero ON
rows, transitions, clean events and overlap. The reason is exactly missing
intervention support for `grow_light_state`. Full persisted artifacts are the
machine-readable authority; smoke artifacts are excluded.

## Why Targeted Data Is Required

The V2 observational dataset cannot support a three-actuator action-conditioned
model because grow light is always OFF. More rows from the same baseline policy
would preserve that structural absence. A bounded controlled synthetic design is
therefore required before considering model training.

## Actuator Temporal Semantics

At row timestamp `t`, the legacy state and sensor state are sampled at the start
of the hour. The controller is then evaluated at each 60-second integration
substep. Consequently, the legacy binary state does not necessarily describe the
whole following hour.

## Boundary State Limitation

The baseline pump pulse lasts 60 seconds but its boundary value can be `1`, just
like a hypothetical full-hour ON command. Fan can switch after the boundary when
the threshold condition changes. Treating either row value as a one-hour command
would discard meaningful exposure information.

## Interval Exposure Representation

Targeted V1 records both representations:

- Legacy boundary states: `pump_state`, `fan_state`, `grow_light_state`.
- Applied ON duration: `*_on_seconds`.
- Normalized exposure: `*_duty_fraction = *_on_seconds / interval_seconds`.

Exposure on row `t` describes `[t,t+1h)`. The accumulator uses the actual command
applied at every configurable internal substep; it does not hard-code 60 possible
levels. Pilot pump duty includes `1/60`, while fan duty includes partial-hour
fractions such as `0.15`, `0.55` and `0.9833`.

Candidate future actions for the next milestone have conceptual shape `[B,3,3]`:
three hourly duty vectors for `[t,t+1h)`, `[t+1h,t+2h)`, and `[t+2h,t+3h)` in
`pump, fan, grow_light` order. The +1h prediction consumes the first interval;
the +3h prediction consumes all three. This is a candidate architecture contract,
not a retroactive change to the locked 8-feature baseline.

## Grow-Light Physics Trace

Grow-light physics is implemented and the controlled `G_grow_light` test passes:

- E10 `physics/radiation.py`: ON adds `5,000 lux` canopy illuminance.
- E7 `physics/greenhouse.py`: ON adds `0.65 x 18 W = 11.7 W` thermal gain.
- E4 `physics/crop.py`: radiant power contributes to crop radiation and ET.

The intervention flag therefore changes both an observed output and coupled state
dynamics; no synthetic state flag was fabricated.

## Intervention Design

Configuration is centralized in `targeted_intervention_v1.yaml` with seed
`20260816`, 60-second internal dt, one-hour output, one-day lead-in, and three
scored days. Each intervention schedule includes a short early-morning episode,
a bounded daytime-shoulder probe, sustained evening/night exposure, sustained
night exposure, both transition directions, sustained OFF and sustained ON.
The daytime probe is for system identification and is not an operating
recommendation under high natural illumination.

The pilot config is deliberately separate from
`targeted_intervention_v1_final.yaml`. The latter preserves the same numerical
semantics and seed, expands deterministic coverage to six development scenarios
and six weather-state windows, and adds one complementary grow-light schedule.
No held-out scenario, 2025 row, or canonical V2 trajectory is used or changed.

## Paired Simulation Design

Each pair shares parameter config, weather, canonical initial state, integration
settings and deterministic baseline pump/fan policy. Control keeps grow light OFF;
intervention changes only grow-light policy assignment. All eight control runs
reproduced their canonical V2 state rows exactly (`max absolute difference = 0`).
Pump realized exposure stayed identical. Fan realized exposure differed in 12
rows because the grow-light response can endogenously cross the fan threshold;
that is a downstream physical/controller response, not a second assigned policy.
This paired synthetic design is not real-world causal proof.

## TRAIN Windows

- Dry-VPD stress: score from `2019-06-17`, derived from the deterministic climate
  stress-window study.
- Transition-mixed: score from `2019-08-27` (final targeted expansion only).
- Humid stress: score from `2022-11-10`, likewise weather-forcing selected.

## VALIDATION Windows

- Hot-solar stress: score from `2024-04-04`.
- Validated June reference: score from `2024-06-01`.
- Humid stress: score from `2024-10-10` (final targeted expansion only), selected
  deterministically from 2024 weather forcing.

No 2025 data or final-test partition was used.

## Scenario Selection

The pilot selected two locked development scenarios deterministically by
normalized parameter geometry: nearest to the development-space center and a
farthest contrast. The final targeted expansion kept those two and continued a
deterministic maximin selection to six scenarios (30% of the locked development
set): `pa1_v2_replacement_002`, `pa1_v2_replacement_005`, `pa1_full_002`,
`pa1_full_003`, `pa1_full_004`, and `pa1_full_018`. No held-out path was resolved
or loaded.

## Pilot Result

The bounded execution produced 16 runs, 8 pairs and 1,152 scored rows: 576 TRAIN
and 576 VALIDATION. There are 80 grow-light ON hourly rows total. All run physics,
conservation, causal checks, exposure/schema checks and all pair checks pass.
Maximum scored soil temperature is `35.9584 degC`; RH saturation count is zero.
Canonical V2 index/manifest hashes are identical before and after generation.

This establishes:

```text
PILOT_READINESS = PILOT_PASS
FINAL_TARGETED_DATASET_READINESS = MORE_TARGETED_DATA_REQUIRED
```

The pilot is a successful implementation and structural-support proof. It is not
the final targeted intervention dataset. Its two scenarios, four windows, eight
pairs, 1,152 rows, 80 ON rows, and natural-light-conditioned overlap of
`0.50/0.708333` (occupied/sample-weighted) in TRAIN and `0.375/0.590278` in
VALIDATION do not provide sufficient breadth to declare final modeling readiness.

## Final Targeted Expansion

Before running the expansion, the modeling-stage gate was fixed at: six
development scenarios; three windows per split; at least 60 paired comparisons;
600 ON rows total; 120 transitions in each direction per split; 100 clean +1h
and 60 clean +3h events per split; four time strata; and occupied plus
sample-weighted overlap of at least `0.60` per split.

The smallest planned expansion that could materially clear those dimensions ran
six scenarios x six windows x three schedules. It produced 108 runs, 72 paired
comparisons and 7,776 scored rows, balanced as 3,888 TRAIN and 3,888 VALIDATION.
Grow-light support totals 720 ON rows (360 per split), and every run/pair
validation passed. Canonical V2 hashes remained unchanged.

## Data Schema

Model-variable candidates are 5 sensors, 3 legacy boundary states, 3 ON-second
columns and 3 duty-fraction columns. Provenance contains intervention/pair/scenario/
parameter/window/schedule/split/type IDs plus exposure interval bounds. Provenance
is explicitly separate from model variables. Targeted files live only under
`outputs/targeted_intervention_v1/`.

## Physical Sanity

Across paired runs, grow-light ON adds exactly `5,000 lux` at exposed rows. The
largest air-temperature delta is `0.30665 degC`; mean pair-level delta across all
hours is `0.04093 degC`. Humidity delta ranges from `-2.93645` to `0` percentage
points. Soil-temperature delta reaches `0.05451 degC`, and soil-moisture delta
reaches `-0.0005395 m3/m3`. These signs follow light heat/ET coupling. Tiny
near-zero air-temperature differences outside exposure reflect downstream fan
threshold interaction; no physics was altered to force a response.

## Grow-Light Support After Generation

The pilot TRAIN and VALIDATION splits each have ON fraction `0.0694444`, 16
OFF-to-ON and 16 ON-to-OFF transitions. Their clean structural events are:

| Split | Clean +1h | Clean +3h |
|---|---:|---:|
| TRAIN | 20 | 10 |
| VALIDATION | 22 | 14 |

Those original overlap values conditioned on observed `light_lux`, which contains
the contemporaneous 5,000-lux treatment response. The corrected audit conditions
on natural-light context by subtracting that known contemporaneous gain before
binning. Pilot occupied/sample-weighted overlap is then `0.50/0.708333` in TRAIN
and `0.375/0.590278` in VALIDATION, confirming why the pilot alone remains too
narrow.

Final targeted support is:

| Split | ON rows | OFF->ON | ON->OFF | Clean +1h | Clean +3h | Occupied overlap | Weighted overlap |
|---|---:|---:|---:|---:|---:|---:|---:|
| TRAIN | 360 | 162 | 162 | 217 | 141 | 0.875 | 0.972222 |
| VALIDATION | 360 | 162 | 162 | 220 | 142 | 0.875 | 0.972222 |

Support spans six parameter scenarios, three independent weather-state windows
per split, four time-of-day strata, and two complementary intervention schedules.

## Fan Support Note

Notebook 05 fan overlap remains only `0.25`. The targeted pilot deliberately did
not add assigned fan interventions or expand into a combinatorial study. Fan stays
under its threshold controller, so observational comparisons remain policy
confounded and require descriptive wording.

## Limitations

The final targeted set is still bounded synthetic evidence, not a substitute for
real intervention measurements. Its six development scenarios and six short
windows are sufficient only for the next action-conditioned modeling experiment;
they do not prove real greenhouse identifiability, deployment calibration,
universal support, or causal transportability. Grow-light lux and heat parameters
remain simulator assumptions pending hardware measurement. Readiness must be
revisited if the next model shows unstable split-level performance or unsupported
action/state regions.

## Readiness For Action-Conditioned Modeling

```text
PILOT_READINESS = PILOT_PASS
FINAL_TARGETED_DATASET_READINESS = READY_FOR_ACTION_CONDITIONED_MODELING
MODEL_TRAINING_EXECUTED = NO
FINAL_TESTS_EXECUTED = NO
LLM_USED = NO
MPC_IMPLEMENTED = NO
```

Final readiness is justified by clearing every predeclared quantitative gate,
balanced TRAIN/VALIDATION support, high natural-light-conditioned overlap, and
paired physical validation across 72 comparisons. It is a gate for attempting
the next action-conditioned modeling stage, not evidence that the eventual model
will pass or that effects transport to PA1 hardware. It does not overwrite
Notebook 05's historical `TARGETED_DATA_REQUIRED` result.

## Next Step

The next milestone may implement and evaluate an action-conditioned LSTM using
the explicit future hourly duty plan, while retaining embargoed final tests.
That model is outside this task.
