# Targeted Intervention Dataset V2 Report

## Milestone 07B Executive Result

```text
RH_ROOT_CAUSE_STATUS = ESTABLISHED
PILOT_READINESS = PILOT_PASS
FINAL_TARGETED_DATASET_READINESS = REVIEW_REQUIRED
READY_RELEASE = NO
```

The 14 Milestone 07A RH failures were traced to an insufficient 72-hour
initialization. A uniform 504-hour physics warm-up, selected by state convergence to the
pre-existing 30-day seasonal-preflight reference, removed the RH failure class
without changing the RH guard, scenarios, scored windows, action intensities,
or simulator equations.

The physics warm-up and ML persistence horizons are now explicitly separate:
the simulator evolves continuously for 504 warm-up hours, without reset, while
only the final 72 historical hours and 48 scored hours are persisted. The first
432 warm-up-only intervals do not enter ML or support accounting.

The one permitted full regeneration is nevertheless not ready for release. All
288 run physics validations and all 144 pair validations pass, but the
predeclared TRAIN fan support gate now finds only 85 clean three-hour events
against its minimum of 96. Independently, historical seasonal-preflight
qualification retains `SELECTION_BIAS_RISK = HIGH` and has not been established
as a predeclared independent simulation-domain rule. The run stopped before
release and was not retuned or repeated.

The complete root-cause evidence and audit gate are in
`RH_FAILURE_ROOT_CAUSE_ANALYSIS.md` and
`artifacts/targeted_intervention_v2/rh_failure_root_cause.json`.

## Contract and Temporal Semantics

V2 uses:

```text
S_t^- + assigned U_t -> S_(t+1)^-
```

All five observations use identical pre-command start/end boundaries. Assigned
pump, fan, and grow-light duty are future-available. Realized on-seconds/duty
and interval-mean lux are historical diagnostics only. Exact minute-level
controller traces are frozen before paired simulations and replayed open-loop;
there is no state-dependent override during a pair.

Every simulation contains a continuous 504-hour physics warm-up and 48 scored
hours. Only the final 72 warm-up hours are persisted with `is_scored=0`, followed
by the 48 scored rows. There is no state reset between discarded warm-up and
persisted history. `LOOKBACK=24` remains self-contained. Observation mode
remains `physics_true_state`; no sensor observation model is applied.

## Milestone 07B Bounded Pilot

The predeclared pilot included the formerly failing
`pa1_full_012 × train_humid_stress_2022` context, matched low pump/fan/light
actions, a passing dry TRAIN context, and two passing VALIDATION contexts.

| Metric | Result |
|---|---:|
| Total persisted rows | 2,880 |
| Scored rows | 1,152 |
| Runs | 24/24 PASS |
| Pairs | 12/12 PASS |
| Contract and temporal continuity | PASS |
| Pair isolation | PASS |
| Support and overlap | PASS |
| Physics and causality | PASS |
| Held-out / 2025 embargo | PASS |
| Scored RH saturation fraction | 0 for all 24 runs |

Pilot status: `PILOT_PASS`.

## Milestone 07B One Full Regeneration

The full design retained the audited eight scenarios, 4/4 disjoint split,
three windows per split, two schedules per actuator, 144 pairs, and 288 runs.

| Metric | Result |
|---|---:|
| Total persisted rows | 34,560 |
| Scored rows | 13,824 |
| Runs | 288/288 PASS |
| Pairs | 144/144 PASS |
| Contract / temporal | PASS |
| Support rows | 5/6 PASS |
| RH saturation distribution | 288 runs at 0.0 |
| Final readiness | `REVIEW_REQUIRED` |

All 14 previously failed run IDs now have scored RH-saturation fraction 0.0.
This supports the audit's initialization root cause; it is not evidence that
zero saturation is generally required.

The sole blocker is:

```text
split = TRAIN
actuator = fan_state
failed check = clean_3h
observed = 85
minimum = 96
```

The converged controller baseline has more fan activity near some intervention
episodes. Consequently, an intervention block may begin while the baseline fan
is already positive or may be partially masked. The persisted raw assigned-plan
metric reports 85 clean three-hour starts. A stricter matched
intervention-minus-control calculation finds 78 clean three-hour action
contrasts, confirming that the failure is not merely a row-count typo.

The threshold is unchanged. No second full run, action retuning, scenario
replacement, or outcome-based deletion was performed. The already-generated
trajectories were uniformly reframed to retain only their final 72 warm-up
hours; scored physics and support outcomes were not recomputed by simulation.

## Historical Milestone 07A Checkpoint — Preserved

Before the Milestone 07B audit and remediation, the full candidate had 34,560
rows, 13,824 scored rows, 274 passing runs, 14 failed runs, and 144/144 passing
pairs. Its 72-hour lead-in produced the following RH-only failures in
`train_humid_stress_2022`:

- `pa1_full_012`: duplicated controls reached 6.25%; interventions ranged from
  6.25% to 18.75%.
- `pa1_v2_replacement_004`: pump interventions reached 10.4167%.
- `pa1_v2_replacement_006`: pump interventions reached 12.5%.

At that checkpoint all six actuator/split support rows passed and overlap ranged
from about 0.61 to 0.90. The prior report proposed substituting seasonal-pass
scenarios until the RH screen passed. The independent 07B audit rejected that
proposal because seasonal qualification itself used the downstream RH guard and
had high selection-bias risk. This historical failure record is retained; it
has not been rewritten as if the failures never occurred.

## RH Guard Interpretation

The unchanged guard counts scored hourly rows with RH equal to 100% and requires
the 48-row fraction to be no greater than 5%. Lead-in rows are excluded. Git
history provides no empirical or thermodynamic derivation for the numerical 5%
value. It is a conservative project simulator-validity/operating heuristic, not
a physical invariant. More than 5% saturation does not necessarily establish
physical invalidity.

The simulator evolves absolute vapor density, derives saturation vapor pressure
from temperature, clips RH to 100%, and removes excess vapor as a recorded bulk
condensation sink. Water and vapor balances pass. The model does not represent
cover-surface temperature/mass transfer or couple the post-step condensation
mass into same-step latent thermal feedback; that limitation remains documented
and unchanged.

## Previous Remediation Review

| Item | Rating |
|---|---|
| Frozen baseline controller as future-known plan | JUSTIFIED |
| Exact minute-level open-loop replay | JUSTIFIED |
| Historical 72-hour lead-in | UNJUSTIFIED |
| Seasonal-preflight qualification | QUESTIONABLE |

Historical `SELECTION_BIAS_RISK = HIGH` because scenario qualification uses the
same downstream RH screen. The selected uniform initialization remediation has
`CHERRY_PICKING_RISK = LOW` because it retains all contexts and was selected by
state convergence rather than rerun RH outcome.

## Physics, Calibration, and Embargo

E0–E10, the 60-second internal step, RH and soil-temperature guards, action
levels, and balance/causal validators remain unchanged. Effective pump delivery,
fan flow, grow-light heat/lux response, and the ES-SM-TH-01 soil-moisture adapter
remain `TO_CALIBRATE`/`TO_MEASURE`.

Canonical V2, Targeted Intervention V1, and Milestone 07 V1 hashes remain
unchanged relative to the audited working checkpoint. TRAIN and VALIDATION IDs
are disjoint. No held-out scenario or 2025 weather is used. No model training,
sensor-noise work, LLM control, or MPC occurs in this milestone.

## Release Decision and Exact Blocker

No `train.parquet`, `validation.parquet`, or `all.parquet` release was
published. Persisted V2 run outputs are audit/candidate evidence, not a frozen
training release.

Two independent blockers remain:

1. insufficient clean three-hour TRAIN fan support under the converged frozen
   baseline: 85 observed versus 96 required; and
2. unresolved historical seasonal-preflight selection bias. A 288/288 physics
   PASS cannot erase that issue or imply READY.

A future milestone must predeclare and audit fan intervention timing relative
to the frozen baseline. It must also establish seasonal qualification as a
predeclared independent simulation-domain rule or retain `REVIEW_REQUIRED`.
Any new generation must start with a bounded pilot; it must not lower thresholds
post hoc or rerun the current full corpus merely to obtain a green result.
