# Notebook 07A Concepts: Targeted Intervention Dataset V2

## Purpose

Notebook 07A audits a self-contained action-conditioned transition corpus. It
does not train a model or modify the canonical eight-feature ML contract.

## Boundary State

`S_t^-` is the five-sensor observation immediately before the action at `t`.
`S_(t+1)^-` is the same five-sensor observation immediately before the next
action. Temperature, humidity, soil temperature, soil moisture, and light all
share this boundary convention.

`light_lux_interval_mean` is an interval diagnostic. It is not a start or end
observation and is not a future input.

## Assigned Plan vs Realized Exposure

The assigned duty vector is frozen before each paired run and known at the
start of the interval. The reference portion comes from an exact minute-level
trace of the validated PA1 controller; interventions add ON exposure only for
the declared actuator. During paired simulation there is no hidden thermostat
override.

Realized seconds/duty document what physically occurred. They may be used in
the history after an interval completes, but never as future action features.

## Pair Semantics

Each intervention has one dedicated control and one intervention run. They
share parameter config, weather, initialization, reference plan, and all
non-intervened actuator plans. The first changed `U_t` must not change `S_t^-`.

## Self-Contained Runs

Each persisted run contains 72 lead-in hours (`is_scored=0`) and 48 scored
hours (`is_scored=1`). Simulation initializes once and remains continuous.

## Split and Embargo

TRAIN uses development scenarios and 2018-2023 windows. VALIDATION uses
different development scenarios and 2024 windows. Held-out scenarios and 2025
are excluded.

## Readiness Interpretation

The pilot passed. The bounded full candidate corpus passed schema, temporal,
pair, support, overlap, conservation, causal, and root-zone guards, but 14 of
288 runs exceeded the unchanged 5% RH-saturation guard in the 2022 humidity
stress window. Therefore:

```text
PILOT_READINESS = PILOT_PASS
FINAL_TARGETED_DATASET_READINESS = MORE_TARGETED_DATA_REQUIRED
```

The persisted candidate outputs are scientific failure evidence, not a final
training release. A non-zero action count is insufficient for readiness.

## Calibration Caveats

The observation mode remains `physics_true_state`. Effective pump delivery,
fan flow, grow-light heat/lux response, and conversion from simulated root-zone
VWC to the real ES-SM-TH-01 percentage remain calibration tasks.
