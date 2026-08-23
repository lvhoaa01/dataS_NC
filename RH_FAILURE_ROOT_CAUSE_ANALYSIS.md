# Milestone 07B — RH Failure Root-Cause Analysis

Audit date: 2026-08-23

Audited checkpoint: `14cbfc3`

Dataset type: `PHYSICS_INFORMED_SYNTHETIC`

Observation layer: `physics_true_state` (`SENSOR_OBSERVATION_MODEL = NOT_APPLIED`)

This report was completed before changing the Targeted Intervention V2 generator,
configuration, RH threshold, scenario membership, weather windows, or persisted run
artifacts. The machine-readable evidence is
`artifacts/targeted_intervention_v2/rh_failure_root_cause.json`.

## 1. Current checkpoint

The handoff claims are independently reproduced from the source manifests and
persisted artifacts:

| Item | Verified value |
|---|---:|
| Historical regression | 408 PASS, 0 FAIL, 2 SKIP |
| Latest pilot | `PILOT_PASS` |
| Full runs | 288 |
| Run validations | 274 PASS, 14 FAIL |
| Pair validations | 144/144 PASS |
| Rows | 34,560 |
| Scored rows | 13,824 |
| Lead-in / score | 72 h / 48 h |
| Remaining failure class | `RH_GUARD_ONLY` |
| Dataset status | `MORE_TARGETED_DATA_REQUIRED` |
| Ready release | NO |

All 288 transition-file hashes, physics-file hashes, and run-validation hashes
match the full-run manifest. All 14 failures belong to the TRAIN window
`train_humid_stress_2022` and to three TRAIN scenarios. Schema, temporal
contract, leakage, light semantics, assigned/realized separation, pair
isolation, support, overlap, conservation, causality, numerical guards, soil
guards, and embargo checks pass. No release directory exists at this checkpoint.

The immutable-artifact snapshot verifies all 284 historical files. In
particular, Canonical V2, Targeted Intervention V1, and Milestone 07 V1 hashes
match their recorded checkpoint values.

## 2. Fourteen-run failure table

Saturation counts below use the validator's 48 hourly scored samples. A
"duration" is therefore a count of hourly saturated observations, not a claim
about exact minute-level continuous duration.

| Run suffix | Role | Scenario | Schedule | Fraction | Saturated h | Longest h | First saturation | Timing | RH min/mean/max (%) |
|---|---|---|---|---:|---:|---:|---|---|---|
| 0025 | intervention | replacement_004 | pump_low | 10.42% | 5 | 3 | 2022-11-10 08:00 | after intervention | 85.22 / 91.27 / 100 |
| 0027 | intervention | replacement_004 | pump_high | 10.42% | 5 | 3 | 2022-11-10 08:00 | after intervention | 85.22 / 91.27 / 100 |
| 0061 | intervention | replacement_006 | pump_low | 12.50% | 6 | 5 | 2022-11-10 08:00 | after intervention | 85.44 / 91.79 / 100 |
| 0063 | intervention | replacement_006 | pump_high | 12.50% | 6 | 5 | 2022-11-10 08:00 | after intervention | 85.47 / 91.80 / 100 |
| 0132 | control | pa1_full_012 | pump_low | 6.25% | 3 | 2 | 2022-11-10 08:00 | already in control | 82.01 / 90.94 / 100 |
| 0133 | intervention | pa1_full_012 | pump_low | 18.75% | 9 | 6 | 2022-11-10 08:00 | after intervention | 85.55 / 92.42 / 100 |
| 0134 | control | pa1_full_012 | pump_high | 6.25% | 3 | 2 | 2022-11-10 08:00 | already in control | 82.01 / 90.94 / 100 |
| 0135 | intervention | pa1_full_012 | pump_high | 18.75% | 9 | 6 | 2022-11-10 08:00 | after intervention | 85.63 / 92.71 / 100 |
| 0136 | control | pa1_full_012 | fan_low | 6.25% | 3 | 2 | 2022-11-10 08:00 | already in control | 82.01 / 90.94 / 100 |
| 0137 | intervention | pa1_full_012 | fan_low | 6.25% | 3 | 2 | 2022-11-10 08:00 | after intervention | 82.01 / 90.94 / 100 |
| 0138 | control | pa1_full_012 | fan_high | 6.25% | 3 | 2 | 2022-11-10 08:00 | already in control | 82.01 / 90.94 / 100 |
| 0140 | control | pa1_full_012 | grow_light_low | 6.25% | 3 | 2 | 2022-11-10 08:00 | already in control | 82.01 / 90.94 / 100 |
| 0141 | intervention | pa1_full_012 | grow_light_low | 6.25% | 3 | 2 | 2022-11-10 08:00 | after intervention | 81.93 / 90.83 / 100 |
| 0142 | control | pa1_full_012 | grow_light_high | 6.25% | 3 | 2 | 2022-11-10 08:00 | already in control | 82.01 / 90.94 / 100 |

Each machine-readable run record also contains the full identifiers, pair and
window membership, saturation timestamps, state and weather at saturation,
assigned and realized actuator plans, complete guard results, and matched-pair
deltas. Across the 14 failures:

- six are duplicated control trajectories for `pa1_full_012`;
- six are pump interventions;
- one is a fan-low intervention inheriting its control's failure; and
- one is a grow-light-low intervention inheriting its control's failure.

All finite, range, soil, temperature, energy, water, vapor, and eight controlled
causality checks pass. Only `rh_saturation_fraction` fails.

## 3. Context × action matrix

Cells show `control → intervention`. `PASS` includes the observed fraction when
it is useful to expose proximity to the discrete cutoff.

| Scenario/context | CONTROL | PUMP | FAN | GROW_LIGHT |
|---|---|---|---|---|
| `pa1_full_012` × humid 2022 | 6.25% FAIL (all six duplicated controls) | low 6.25% → 18.75%; high 6.25% → 18.75% | low 6.25% → 6.25%; high 6.25% → 4.17% PASS | low 6.25% → 6.25%; high 6.25% → 4.17% PASS |
| `pa1_v2_replacement_004` × humid 2022 | 4.17% PASS | low 4.17% → 10.42%; high 4.17% → 10.42% | low/high 4.17% → 4.17% PASS | low 4.17% → 4.17% PASS; high 4.17% → 2.08% PASS |
| `pa1_v2_replacement_006` × humid 2022 | 4.17% PASS | low/high 4.17% → 12.50% | low/high 4.17% → 4.17% PASS | low/high 4.17% → 4.17% PASS |

Dominant pattern: **another mixed pattern**, not a single intervention class.
Two contexts have passing controls just one hourly sample below the cutoff and
only pump interventions fail. The third context has a failing baseline; pump
worsens it, weak fan/light interventions do not change the saturated-hour count,
and strong fan/light interventions reduce it to a passing count.

## 4. Failure timing

All first saturated scored samples occur at `2022-11-10T08:00:00`, after the
historical 72-hour physics warm-up. Every failed intervention starts its assigned action before
that observation: low schedules first act at 04:00 and high schedules at 00:00.
The correct causal interpretation differs by context:

- `pa1_full_012`: saturation is already present in each matched control. Pump
  adds later saturated observations; fan-low and grow-light-low inherit the
  control failure.
- replacements 004 and 006: the matched controls also touch saturation at
  08:00, but only twice in 48 samples and therefore pass. Pump adds subsequent
  saturated observations and crosses the guard.

All deltas in this report are computed only within matched pairs sharing the
same scenario, weather window, initial state, parameter set, and schedule except
for the declared action axis.

## 5. RH equation and saturation handling

The simulator evolves absolute water-vapor density, `rho_v` (kg m⁻³). It then
computes actual vapor pressure and saturation vapor pressure as:

```text
e_a = rho_v * R_v * (T_air + 273.15) / 1000
e_s = 0.6108 * exp(17.27 * T_air / (T_air + 237.3))
RH  = clip(100 * e_a / e_s, 0, 100)
```

After each 60-second RK4 candidate step, vapor above the saturation density at
the candidate air temperature is removed. The removed mass is recorded as a
condensation sink, and RH is capped at 100%. Vapor conservation accounts for
that sink and passes for every failed trajectory.

**Can RH = 100% occur physically in this simulator? YES.** It is the represented
saturated state. Excess bulk-air vapor is removed as condensation. The model is
nevertheless simplified: it does not model a greenhouse-cover surface
temperature or a surface mass-transfer law, and the post-step condensation mass
is not coupled back into the same RK4 thermal update as latent heat. This is a
documented simulator-physics limitation, not evidence of a numerical explosion
in these runs.

## 6. Pump mechanism

The implemented pathway is coherent with the equations:

```text
pump → irrigation water → root-zone soil water → water-stress factor Ks
     → crop evapotranspiration/transpiration → indoor vapor density → RH
```

At the wet 72-hour initial state, irrigation raises soil water, sustains a
higher `Ks`, increases ET vapor input, slightly cools the air through latent
heat, and raises RH through both more absolute vapor and lower saturation vapor
pressure. Aggregate 48-hour matched-pair effects are:

| Context / pump | Δmean soil water | ΔET (kg) | Δmean rho_v (kg m⁻³) | Δmean T_air (°C) | RH saturation | Δcondensation (kg) |
|---|---:|---:|---:|---:|---|---:|
| replacement_004 low | +0.04107 | +0.13410 | +0.0002079 | −0.0474 | 4.17% → 10.42% | +0.00706 |
| replacement_004 high | +0.05312 | +0.13410 | +0.0002079 | −0.0474 | 4.17% → 10.42% | +0.00706 |
| replacement_006 low | +0.03493 | +0.14299 | +0.0002199 | −0.0513 | 4.17% → 12.50% | +0.02257 |
| replacement_006 high | +0.04532 | +0.14318 | +0.0002206 | −0.0514 | 4.17% → 12.50% | +0.02257 |
| pa1_full_012 low | +0.02741 | +0.23307 | +0.0002888 | −0.0849 | 6.25% → 18.75% | +0.08387 |
| pa1_full_012 high | +0.03540 | +0.27217 | +0.0003487 | −0.0990 | 6.25% → 18.75% | +0.09469 |

Low and high actions can converge to similar ET once `Ks` reaches its plateau;
the extra high-dose water then remains mainly in soil. The pump response follows
the implemented water, vapor, and energy balances. No implementation defect was
found, and the equations should not be weakened merely to reduce RH.

## 7. Fan mechanism and frozen-plan audit

The generator first runs the controller baseline, records its exact minute-keyed
fan actions, and then supplies an immutable replay policy to both members of the
pair. That policy reads the recorded minute key and ignores future simulated
state, weather, and parameters. The intervention is a declared overlay on the
fan axis only.

Audit results:

- all 24 persisted context/schedule hourly fan plans match their reference-plan
  artifacts exactly;
- duplicate control transition files are identical except for `simulation_id`;
- assigned and realized hourly exposure agree with maximum absolute error zero;
- `plan_known_at_interval_start` is always true; and
- the validator reports no controller override.

The stored transition tables contain hourly duties rather than every minute's
ordering, so exact minute ordering can be reconstructed from source generation
but is not independently re-auditable from the release-shaped transition rows
alone. This is an auditability caveat, not observed replay divergence.

Fan exchange uses the same physically computed indoor/outdoor air densities and
outdoor vapor density as the weather boundary. In every active fan comparison
the outdoor exchange lowers indoor absolute vapor. It can still increase RH
slightly if cooling lowers saturation density more strongly. Fan-low changes
active-hour RH by only about +0.003 to +0.006 percentage points in these
contexts; fan-high lowers mean RH by about 0.34–0.42 points and changes
`pa1_full_012` from three to two saturated hourly samples. Thus `fan ON ⇒ RH
down` is not assumed, but no replay or boundary-condition fault was found.

## 8. Grow-light mechanism

Grow light affects:

- illuminance (`+5000 lux` at full action);
- indoor thermal gain (`18 W × 0.65` at full action); and
- crop radiation and ET through the crop-energy pathway.

Low and high schedules produce the expected +2500 and +5000 lux mean exposure
during their assigned intervals. The low schedule warms active periods by about
0.04 °C and reduces RH about 0.19 percentage points there, but does not alter the
three saturated-hour count in `pa1_full_012`. The high schedule warms more and
reduces the saturated counts in `pa1_full_012` from three to two and in
replacement 004 from two to one. No RH failure is caused by grow light; the one
failed grow-light intervention inherits a failing control.

The +5000-lux response remains a `SIMULATOR_PRIOR`, not measured hardware truth,
and is not tuned in this milestone.

## 9. Origin and role of the 5% RH guard

The exact implementation scores only the 48 post-lead-in hourly rows. A row is
saturated when `humidity_inside_true >= 100 - 1e-9`; the fraction is saturated
rows divided by 48. Lead-in rows are excluded. The guard passes when the fraction
is at most 0.05. At 48 samples this is a discontinuous boundary: two samples
(4.17%) pass and three (6.25%) fail.

Git history first introduces the value in commit `b71d834` as a
scenario/parameter-space validation policy. Later reports call it a
"persistent-saturation" simulator-physics gate, but neither source, config,
tests, reports, nor history cite an empirical derivation for 5%.

Classification: **D — conservative project heuristic**, used as a
simulator-validity/operating-quality screen. It is not a thermodynamic invariant
and is not established as a universal greenhouse validity boundary.

**Does RH saturation above 5% necessarily mean that a trajectory is physically
invalid? NO.** Saturation and condensation can physically occur, particularly
in humid greenhouse regimes. The failed runs conserve mass and remain finite;
the evidence instead shows a problematic initialization transient interacting
with a heuristic screening boundary.

The scientific literature supports interpreting greenhouse humidity through a
balance of crop transpiration, ventilation, and condensation, rather than a
universal saturation-duration cutoff:

- [Jolliet, 1994, HORTITRANS, *Journal of Agricultural Engineering Research*](https://doi.org/10.1006/jaer.1994.1003)
- [Stanghellini and de Jong, 1995, *Agricultural and Forest Meteorology*](https://doi.org/10.1016/0168-1923(95)02220-R)
- [University of Florida IFAS, Greenhouse Ventilation](https://ask.ifas.ufl.edu/publication/AE030)
- [FAO, Good Agricultural Practices for Greenhouse Vegetable Crops](https://www.fao.org/4/i3284e/i3284e.pdf)

These sources are used only to interpret the simulator behavior; no external
coefficient is copied into PA1.

## 10. Critical review of previous remediation

| Remediation | Rating | Reason |
|---|---|---|
| Frozen controller baseline as future-known open-loop plan | **JUSTIFIED** | Prevents state-dependent future action leakage while preserving a realistic baseline plan. |
| Exact minute-level replay | **JUSTIFIED** | Source semantics are open-loop and pair-identical; all persisted hourly exposure audits pass. Persisting minute-level traces would improve independent auditability. |
| Historical 72-hour physics warm-up | **UNJUSTIFIED** | No state-convergence criterion supported initializing physics for only 72 h, and the audit directly shows material departure from the project's 30-day reference state. This does not preclude persisting the final 72 h after a longer continuous warm-up. |
| Seasonal-preflight qualification | **QUESTIONABLE** | Weather-window selection is weather-only, but scenario qualification explicitly requires passing the same downstream 5% RH guard. |

`SELECTION_BIAS_RISK = HIGH` for the historical seasonal-preflight scenario
qualification. It is partly outcome-based selection, not solely a scientifically
defined simulation domain. This audit does not silently filter or replace any
scenario and does not use that mechanism for remediation.

## 11. Valid-domain analysis

### Predeclared domain

Before observing these 14 failures, the project had declared:

- parameter and joint-parameter ranges in the finalized V2 manifest;
- TRAIN/VALIDATION years and explicit 2025 and held-out embargoes;
- finite and state-range guards, including soil bounds and a 40 °C soil limit;
- 60-second integration and energy/water/vapor conservation tolerances;
- pump, fan, and grow-light duty/intensity envelopes;
- weather-only seasonal window construction; and
- a 30-day warm-up for seasonal scenario qualification.

The 5% scored-row guard was also predeclared, but its scientific status is the
project heuristic documented above.

### Post-hoc observations

The failing run identifiers, exact saturation fractions, and their concentration
in the humid 2022 window are post-hoc. So is the direct observation that the
72-hour states differ strongly from the predeclared 30-day preflight states.
Those observations cannot themselves define an exclusion rule.

At score start, the 72-hour soil-water states are 0.108–0.113 m³ m⁻³ wetter than
their corresponding 30-day seasonal-preflight states, and soil temperatures are
0.57–0.79 °C cooler. The persisted 30-day preflight trajectories for the same
three scenario/window contexts pass the guard, with saturation fractions
0.00972, 0.01806, and 0.01528 over their scored preflight periods.

To test initialization without optimizing the RH outcome, this audit declared
weekly warm-up candidates `{3, 7, 14, 21, 30}` days, treated the already
predeclared 30-day state as the reference, and used the existing validation
tolerances: air temperature 0.5 °C, RH 2 percentage points, soil temperature
0.5 °C, and volumetric soil water 0.005.

| Warm-up | Convergence result across all three contexts |
|---:|---|
| 3 days | FAIL: soil water differs by 0.108–0.113; soil temperature by 0.57–0.79 °C |
| 7 days | FAIL: soil water differs by 0.055–0.064 |
| 14 days | FAIL: soil water differs by 0.0109–0.0150 |
| 21 days | PASS: soil water differs by 0.00164–0.00260; all other state differences are well inside tolerance |
| 30 days | reference |

Twenty-one days is therefore the shortest predeclared weekly candidate that
converges under existing state tolerances. The convergence choice does not use
the downstream RH pass/fail result.

## 12. Primary root cause

`RH_ROOT_CAUSE_STATUS = ESTABLISHED`

Primary classification: **INITIALIZATION_PROBLEM**. The historical Targeted V2
72-hour physics warm-up does not reproduce the equilibrated soil-water and soil-temperature
state assumed by the project's own 30-day seasonal qualification. That wet
transient places controls on or immediately across a discrete RH heuristic and
makes pump interventions sustain additional ET and vapor.

Secondary classifications:

- **INTERVENTION_INTENSITY_PROBLEM (conditional):** the declared pump actions
  cross the current guard in the wet transient, but the action envelope should
  not be redesigned before testing it from a converged initial state.
- **SIMULATOR_PHYSICS_LIMITATION:** condensation is a bulk post-step vapor cap
  without cover-surface dynamics or same-step latent-heat coupling.
- **VALIDATOR_ASSUMPTION_PROBLEM:** the 5% value lacks a documented physical
  derivation and is a coarse three-versus-two-hour decision at this horizon.

No evidence supports `OPEN_LOOP_REPLAY_PROBLEM`, numerical instability,
conservation failure, or arbitrary parameter corruption as the primary cause.

## 13. Candidate remediation options

| Option | Audit decision |
|---|---|
| A — readiness semantics only | Not selected. The 5% threshold is heuristic, but changing readiness semantics would leave the demonstrated initialization mismatch unresolved. |
| B — domain-based context exclusion | Rejected. The contexts were predeclared and pass the project's 30-day preflight; excluding them would be outcome-based filtering. |
| C — intervention redesign | Deferred. Pump behavior follows the equations, and intensity should first be evaluated from a converged state. |
| D — initialization remediation | **Selected.** Direct convergence evidence shows 72 h is insufficient and 21 days is the shortest predeclared weekly candidate meeting existing state tolerances. |
| E — simulator extension | Not required for this minimal remediation. The condensation simplification should remain documented and can motivate a separate physics milestone. |

## 14. Selected smallest remediation

Apply one uniform initialization and persistence rule:

> Run a continuous 21-day (504-hour) physics warm-up for every Targeted
> Intervention V2 pilot and full context, selected as the shortest predeclared
> weekly candidate converged to the existing 30-day reference under existing
> state tolerances. Without resetting state, discard the first 432 warm-up-only
> intervals and persist the final 72 historical hours followed by 48 scored
> hours.

The convergence evidence justifies the physics initialization duration, not
persisting all 504 hours as ML history. Seventy-two persisted hours remain
self-contained for the declared 24-hour lookback. Warm-up-only rows are excluded
from support, overlap, identifiability, scored-row, and future ML accounting.

Keep unchanged:

- the 5% RH threshold and its denominator;
- all full-run scenario and weather-window memberships;
- the 48-hour scored interval;
- schedules, action levels, and intervention intensities;
- PA1/E0–E10 equations and parameters;
- true-state output without sensor noise; and
- held-out and 2025 embargoes.

The remediation is evaluated first in one bounded pilot containing a previously
failing humid context with matched actions and independently passing contexts.
Only a passing pilot permits one unchanged full regeneration.

## 15. Why this is not cherry-picking

`REMEDIATION_IS_RULE_BASED = true`

`CHERRY_PICKING_RISK = LOW`

The rule applies to every context, not to failed runs or only humid scenarios.
It retains every full-run scenario, window, pair, and action level. Its duration
was selected from a declared candidate grid by state convergence to a
pre-existing 30-day reference and pre-existing tolerances, without inspecting a
new RH rerun. It neither deletes failures, replaces scenarios until they pass,
raises the guard, nor tunes pump intensity case by case.

The historical seasonal-preflight selection bias remains explicitly high; it is
not reused or hidden by this remediation.

## 16. Predicted consequences

- Each ML run remains 120 hourly rows (72 persisted lead-in + 48 scored), after
  432 earlier physics-only warm-up intervals are discarded.
- A 288-run full dataset contains 34,560 persisted rows, 13,824 scored rows, and
  144 matched pairs; physics still evolves continuously for 552 hours per run.
- Score-start soil and thermal states should be consistent with the established
  preflight regime rather than a wet 72-hour transient.
- Pump RH effects may remain physically meaningful; zero saturation is neither
  predicted nor required.
- Runtime and artifact volume increase substantially.
- If a converged matched intervention still violates a justified validity gate,
  the run must not be individually removed. The result would require a new audit
  of the common action envelope or readiness semantics.

## 17. Hard acceptance gates

The pre-implementation audit gate is:

```text
RH_ROOT_CAUSE_STATUS       = ESTABLISHED
REMEDIATION_IS_RULE_BASED  = true
CHERRY_PICKING_RISK        = LOW
IMPLEMENTATION_ALLOWED     = true
```

Implementation must stop on any focused or regression failure. A bounded pilot
must pass temporal contract, pair isolation, support, overlap, physics,
causality, 2025 embargo, and held-out embargo. If it fails, no automatic tuning
or full run is allowed. If it passes, exactly one full regeneration may use the
identical rule. Release is permitted only if all scientific and artifact gates
pass. Model training, sensor-noise work, LLM control, and MPC remain outside
Milestone 07B.

## 18. Post-remediation outcome

This section records outcomes after the pre-implementation audit above; it does
not alter the audit gate or its predeclared remediation rule.

The bounded 24-run pilot passed every temporal, pair, support, overlap, physics,
causality, and embargo gate. Its 24 scored RH-saturation fractions were all
zero. The same committed configuration was then used for exactly one full
regeneration.

The full physics result contains 288 runs and 144 pairs. Following the explicit
warm-up/persistence design correction, it contains 34,560 persisted transition
rows and 13,824 scored rows: 504 continuous physics warm-up hours, the first 432
discarded, the final 72 persisted, and no state reset. All run physics
validations, pair validations, temporal checks,
and scored RH guards pass; all 288 RH-saturation fractions are zero, including
the 14 previously failed run IDs.

Release remains blocked because TRAIN fan support has 85 clean three-hour
events against the predeclared minimum of 96. A matched
intervention-minus-control calculation finds only 78 clean three-hour fan
contrasts because the converged frozen baseline partly masks some scheduled fan
overlays. This is a genuine targeted-support shortfall, not a reason to change
the RH conclusion. Independently,
`HISTORICAL_SEASONAL_PREFLIGHT_SELECTION_BIAS_RISK = HIGH` remains unresolved;
seasonal qualification has not been established as a predeclared independent
simulation-domain rule.

```text
FULL_REGENERATION_ATTEMPTS = 1
FULL_STATUS = REVIEW_REQUIRED
READY_RELEASE = NO
BLOCKER_1 = TRAIN fan_state clean_3h 85 < 96
BLOCKER_2 = HISTORICAL_SEASONAL_PREFLIGHT_SELECTION_BIAS_UNRESOLVED
```

No threshold, scenario, window, action level, simulator equation, or scored
trajectory was changed after observing the full outcome, and no second full run
was attempted. The already-generated continuous trajectories were uniformly
reframed without simulation: state continuity, scored-row identity, and
run/pair membership all passed explicit checks.
