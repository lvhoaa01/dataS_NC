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
- Humid stress: score from `2022-11-10`, likewise weather-forcing selected.

## VALIDATION Windows

- Hot-solar stress: score from `2024-04-04`.
- Validated June reference: score from `2024-06-01`.

No 2025 data or final-test partition was used.

## Scenario Selection

Two locked development scenarios were selected deterministically by normalized
parameter geometry: nearest to the development-space center and farthest contrast.
They are `pa1_v2_replacement_002` and `pa1_v2_replacement_005`. No held-out path
was resolved or loaded.

## Pilot Result

The bounded execution produced 16 runs, 8 pairs and 1,152 scored rows: 576 TRAIN
and 576 VALIDATION. There are 80 grow-light ON hourly rows total. All run physics,
conservation, causal checks, exposure/schema checks and all pair checks pass.
Maximum scored soil temperature is `35.9584 degC`; RH saturation count is zero.
Canonical V2 index/manifest hashes are identical before and after generation.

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

TRAIN and VALIDATION each have ON fraction `0.0694444`, 16 OFF-to-ON and 16
ON-to-OFF transitions. Clean structural events are:

| Split | Clean +1h | Clean +3h |
|---|---:|---:|
| TRAIN | 20 | 10 |
| VALIDATION | 22 | 14 |

Grow-light sample-weighted state overlap is `0.256944` in TRAIN and `0.194444`
in VALIDATION; occupied-cell overlap is `0.30` and `0.222222`. Support spans two
parameter scenarios and four time-of-day strata.

## Fan Support Note

Notebook 05 fan overlap remains only `0.25`. The targeted pilot deliberately did
not add assigned fan interventions or expand into a combinatorial study. Fan stays
under its threshold controller, so observational comparisons remain policy
confounded and require descriptive wording.

## Limitations

This is a small deterministic synthetic pilot over two development scenarios and
four short windows. It repairs structural grow-light support for the next research
milestone but does not prove real greenhouse identifiability, deployment
calibration, universal support, or causal transportability. Grow-light lux and
heat parameters remain simulator assumptions pending hardware measurement.

## Readiness For Action-Conditioned Modeling

```text
TARGETED_INTERVENTION_V1_READINESS = READY_FOR_ACTION_CONDITIONED_MODELING
MODEL_TRAINING_EXECUTED = NO
FINAL_TESTS_EXECUTED = NO
LLM_USED = NO
MPC_IMPLEMENTED = NO
```

This readiness is a bounded structural gate: ON/OFF, both transition directions,
clean +1h/+3h events, multiple scenarios, multiple time strata, and independent
2024 replication are present. It does not overwrite Notebook 05's historical
`TARGETED_DATA_REQUIRED` result.

## Next Step

The next milestone may implement and evaluate an action-conditioned LSTM using
the explicit future hourly duty plan, while retaining embargoed final tests.
That model is outside this task.
