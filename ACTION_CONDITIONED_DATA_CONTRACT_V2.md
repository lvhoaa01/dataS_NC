# Action-Conditioned Data Contract V2

## Status and Scope

This contract defines a new transition corpus for action-conditioned dynamics
modeling. It does not modify or supersede `ML_DATA_CONTRACT.md`, the canonical
V2 time series, Targeted Intervention V1, or Milestone 07 V1 artifacts. Those
remain immutable scientific history.

This milestone performs dataset construction and validation only. It does not
train a model, run final tests, implement MPC, use an LLM, use held-out
scenarios, or use calendar year 2025.

## Transition Contract

For each hourly interval `[t, t+1)`, the supervised transition is:

```text
S_t^- + U_t^assigned + E_t^historical -> S_(t+1)^-
```

`S_t^-` is the complete five-variable observation immediately before the
command at `t`. `U_t^assigned` is the exogenous actuator plan known at `t`.
`E_t^historical` is realized interval exposure and may only be used as
historical evidence after the interval has elapsed. `S_(t+1)^-` is the complete
observation immediately before the next command.

All five observations use the same boundary semantics:

```text
air_temperature_start       air_temperature_end
air_humidity_start          air_humidity_end
soil_temperature_start      soil_temperature_end
soil_moisture_start         soil_moisture_end
light_lux_start              light_lux_end
```

`light_lux_start` is pre-command illuminance at `t`. `light_lux_interval_mean`
is a diagnostic average over `[t, t+1)`. `light_lux_end` is pre-command
illuminance at `t+1`. The interval mean is never substituted for either
boundary observation.

## Assigned Plans

The only future action variables allowed as model inputs are:

```text
assigned_pump_duty_fraction
assigned_fan_duty_fraction
assigned_grow_light_duty_fraction
```

They are explicit, exogenous, hourly plans in `[0, 1]` and are known before the
interval begins. For each scenario/window, the validated PA1 controller is run
once to create a reference trajectory; its exposure is then frozen and
persisted as an open-loop assigned plan before any paired run starts.
Interventions can only increase the declared actuator duty above that frozen
reference. The intervention generator directly executes the resulting plans
for all three actuators. A thermostat, controller, or future physical state may
not silently replace the plan during a paired run. Any future safety override
must be persisted with its cause; V2 uses `override_reason = NONE`.

Realized exposure is stored separately:

```text
pump_on_seconds             pump_duty_fraction
fan_on_seconds              fan_duty_fraction
grow_light_on_seconds       grow_light_duty_fraction
```

These columns describe what happened during the interval. They are suitable
for audit and for histories whose intervals have already completed. They are
forbidden as future action features because doing so would leak post-command
information.

## Causal Timing Invariants

For paired runs sharing identical initial state, weather, parameter set, and
non-intervened plans:

1. Changing `U_t` cannot change `S_t^-`, including `light_lux_start`.
2. Changing `U_(t+1)` cannot change `S_(t+1)^-` when `S_t^-` and `U_t` are
   fixed.
3. Changing `U_(t+1)` may affect later boundary states.
4. `light_lux_interval_mean` may respond immediately to the grow-light plan in
   its own interval.
5. Realized interval exposure and interval-mean diagnostics are unavailable as
   future inputs at command time.

The dataset key `(run_id, timestamp_start)` is unique. Each intervention has a
single `pair_id`, `control_run_id`, and `intervention_run_id`; paired runs share
scenario, weather window, initialization, parameter hash, and all plans except
the declared intervention.

## Physics Warm-up and Persisted Self-Contained Episodes

`PHYSICS_WARMUP_HOURS` and `PERSISTED_LEAD_IN_HOURS` are distinct quantities:

```text
PHYSICS_WARMUP_HOURS       = 504
PERSISTED_LEAD_IN_HOURS    = 72
SCORED_HOURS               = 48
MAXIMUM_MODEL_LOOKBACK     = 24
DISCARDED_WARMUP_HOURS     = 432
```

The simulator initializes once 504 hours before the scored region and evolves
continuously through all 504 warm-up hours and the 48 scored hours. There is no
state reset at the boundary where persistence begins. Serialization discards
the first 432 warm-up-only hourly intervals and persists only the final 72
causally contiguous historical rows (`is_scored = 0`) followed by 48 scored
rows (`is_scored = 1`). No hidden state is inherited from canonical CSV files.

The 504-hour physics warm-up is the shortest predeclared weekly candidate that
converged to the existing 30-day preflight reference under existing state
tolerances. That evidence does not require all 504 hours to be ML rows. The
persisted 72-hour history is three times the 24-hour maximum model lookback and
is therefore self-contained for `LOOKBACK=24`.

Warm-up-only rows must not enter transition tables, release tables, scored-row
counts, actuator support, overlap, action-identifiability, or future ML feature
accounting. Full-warm-up state evolution may be used internally for physics and
conservation validation.

## Split and Embargo Policy

Only development scenarios listed by the verified Notebook 05 audit may be
used. Scenario IDs are disjoint between `TRAIN` and `VALIDATION`; validation
windows are in 2024. Held-out scenario CSV files are not loaded and year 2025
is forbidden. Window selection is predefined rather than optimized against V2
outcomes.

## Column Groups

| Group | Columns | Modeling policy |
|---|---|---|
| Keys | `timestamp_start`, `timestamp_end` | ordering only |
| Start observation | five `*_start` columns | historical state |
| Assigned action | three `assigned_*_duty_fraction` columns | future action input |
| Realized exposure | `*_on_seconds`, realized `*_duty_fraction` | historical/audit only |
| End observation | five `*_end` columns | one-step target |
| Interval diagnostic | `light_lux_interval_mean` | audit only |
| Provenance | run, pair, split, hashes, modes | never model features |

All continuous physical and action quantities are stored as `float64`.
`is_scored` and `assigned_plan_known_at_start` are `int8`. Identifiers,
timestamps, hashes, and labels are stored as strings. Timestamps are local
Asia/Ho_Chi_Minh wall-clock ISO strings and every interval is exactly one hour.

## Physics and Calibration Status

V2 reuses the validated E0-E10 simulator without changing equations, canonical
integration step, RH guard, root-zone temperature guard, or balance checks.
The current observation mode is `physics_true_state`; sensor noise is disabled.

The assigned duty levels are simulator interventions, not claims that the PA1
hardware has already been calibrated at every operating level. Hardware-backed
quantities retain their existing project provenance. Effective pump delivery,
fan flow, grow-light heat/radiation response, and the mapping from simulated
root-zone VWC to ES-SM-TH-01 moisture percent remain `TO_CALIBRATE` or
`TO_MEASURE` as documented by the project knowledge files.

## Readiness Gate

The release may be marked `READY_FOR_ACTION_CONDITIONED_MODELING` only if schema,
dtypes, uniqueness, complete boundary observations, temporal causality, assigned
plan availability, pair isolation, 504-hour continuous physics warm-up, 72-hour
persisted lead-in, no state reset, zero warm-up-only ML rows, split/embargo,
all-actuator intervention support in both splits, physics validation, hashes,
and artifact checks all pass.

In addition, historical seasonal-preflight qualification used the downstream RH
screen. Therefore:

```text
HISTORICAL_SEASONAL_PREFLIGHT_SELECTION_BIAS_RISK = HIGH
```

A physics PASS, including 288/288 passing trajectories, cannot by itself imply
READY. Before release, seasonal qualification must be established as a
predeclared, independent simulation-domain rule. Until that evidence exists,
dataset readiness is `REVIEW_REQUIRED` and the selection-bias blocker must
remain explicit.

## Immutable History

The generator snapshots canonical V2, Targeted Intervention V1, and Milestone
07 V1 hashes before work and verifies them after release. V2 writes only to its
dedicated output, artifact, release, notebook, report, configuration, module,
and test paths.
