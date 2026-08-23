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

Physics evolves continuously for 504 warm-up hours before the 48 scored hours.
The first 432 warm-up-only intervals are discarded; each ML run persists only
the final 72 causally contiguous historical hours (`is_scored=0`) and 48 scored
hours (`is_scored=1`). There is no state reset at the persistence boundary. The
uniform 21-day physics warm-up was selected as the shortest predeclared weekly
candidate that converged to the existing 30-day preflight state under existing
tolerances. The 72-hour persisted history remains self-contained for
`LOOKBACK=24`.

Warm-up-only rows do not enter support, overlap, action-identifiability,
scored-row, release, or future ML accounting.

## Split and Embargo

TRAIN uses development scenarios and 2018-2023 windows. VALIDATION uses
different development scenarios and 2024 windows. Held-out scenarios and 2025
are excluded.

## Readiness Interpretation

At the historical 72-hour checkpoint, 14 of 288 runs exceeded the unchanged 5%
RH-saturation guard. The Milestone 07B root-cause audit established insufficient
initialization and selected the uniform convergence rule without changing the
RH threshold, scenarios, windows, actions, or simulator equations.

The post-remediation pilot passed all gates. The one full regeneration has
288/288 passing run physics validations, 144/144 passing pairs, and zero scored
RH-saturation fraction in every run. It is still blocked because TRAIN fan
support provides 85 clean three-hour events against the predeclared minimum of
96. Therefore:

```text
PILOT_READINESS = PILOT_PASS
FINAL_TARGETED_DATASET_READINESS = REVIEW_REQUIRED
```

The persisted candidate outputs are scientific support evidence, not a final
training release. A non-zero action count and passing physics are insufficient
when the predeclared clean-event support gate fails. No second full run was
attempted.

Separately, historical seasonal-preflight scenario qualification used the RH
screen. `HISTORICAL_SEASONAL_PREFLIGHT_SELECTION_BIAS_RISK = HIGH` remains an
independent blocker. Even a future 288/288 physics PASS cannot imply READY until
seasonal qualification is established as a predeclared independent domain rule;
otherwise dataset readiness remains `REVIEW_REQUIRED`.

## Calibration Caveats

The observation mode remains `physics_true_state`. Effective pump delivery,
fan flow, grow-light heat/lux response, and conversion from simulated root-zone
VWC to the real ES-SM-TH-01 percentage remain calibration tasks.
