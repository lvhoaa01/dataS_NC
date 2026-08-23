# Targeted Intervention Dataset V2 Report

## Executive Result

```text
PILOT_READINESS = PILOT_PASS
FINAL_TARGETED_DATASET_READINESS = MORE_TARGETED_DATA_REQUIRED
```

The V2 contract and bounded pilot are valid. The bounded full candidate corpus
is not released for training because 14 of 288 runs violate the unchanged
5% scored-window RH-saturation guard. No model training, final testing, LLM, or
MPC execution occurred.

## Contract and Temporal Repair

V2 replaces ambiguous row semantics with:

```text
S_t^- + assigned U_t -> S_(t+1)^-
```

All five observations use identical pre-command start/end boundaries. Assigned
pump, fan, and grow-light duty are future-available. Realized on-seconds/duty
and interval-mean lux are historical diagnostics only. Exact minute-level
controller traces are frozen before paired simulations and replayed open-loop;
there is no state-dependent override during a pair.

## Pilot

The final pilot used two development scenarios, two TRAIN and two VALIDATION
windows, three actuator axes, 12 pairs, 24 runs, 72 persisted lead-in hours,
and 48 scored hours per run.

| Metric | Result |
|---|---:|
| Total rows | 2,880 |
| Scored rows | 1,152 |
| Runs | 24 |
| Pairs | 12 |
| Contract / temporal / pair | PASS |
| All-actuator support and overlap | PASS |
| Physics and hard guards | PASS |

## Bounded Full Candidate Corpus

The full candidate study used eight seasonal-preflight-qualified development
scenarios split 4/4, three windows per split, two duty schedules per actuator,
144 pairs, and 288 runs.

| Metric | Result |
|---|---:|
| Total persisted candidate rows | 34,560 |
| Scored rows | 13,824 |
| Runs PASS | 274 |
| Runs FAIL | 14 |
| Pair checks | 144/144 PASS |
| Actuator/split support rows | 6/6 PASS |
| Schema and boundary continuity | PASS |
| Final readiness | MORE_TARGETED_DATA_REQUIRED |

The failures are exclusively scored-window RH saturation in
`train_humid_stress_2022`:

- `pa1_full_012`: several controls reach 6.25%; interventions range from 6.25%
  to 18.75%.
- `pa1_v2_replacement_004`: pump interventions reach 10.4167%.
- `pa1_v2_replacement_006`: pump interventions reach 12.5%.

Soil temperature, numerical output, conservation, and controlled causal tests
pass. This pattern is not a schema or integrator failure. It shows that some
otherwise seasonal-qualified parameter/action/window combinations are outside
the current targeted-corpus eligibility region.

## Action Support

All three assigned actuators have OFF and positive duty, both direction
transitions, four time strata, scenario/window diversity, paired controls, and
clean +1h/+3h events in both splits. Sample-weighted overlap ranges from about
0.61 to 0.90 in the final candidate corpus. Support is therefore not the
blocking issue.

## Physics and Calibration

E0-E10, `dt=60s`, RH guard, soil-temperature guard, and existing balance and
causal validators were unchanged. Observation mode is `physics_true_state`.
Pump effective delivery, fan effective flow, grow-light heat/lux response, and
the ES-SM-TH-01 soil-moisture adapter remain `TO_CALIBRATE`/`TO_MEASURE`.

## Preservation and Embargo

Canonical V2, Targeted Intervention V1, and Milestone 07 V1 hashes remained
unchanged. TRAIN and VALIDATION scenario IDs are disjoint. No held-out CSV or
2025 weather was loaded.

## Required Remediation

Do not train from the full candidate directory as though it were a released
dataset. The smallest defensible next iteration is:

1. Keep the complete V2 contract and passing pilot unchanged.
2. Treat the three failed scenario/action regions as explicit exclusion
   evidence, not rows to drop silently.
3. Deterministically substitute three unused seasonal-pass development
   scenarios while preserving maximin parameter coverage and split disjointness.
4. Run only the humidity-stress control plus pump low/high screening first.
5. Admit a replacement only if control and both pump levels pass the unchanged
   5% RH guard, then run its remaining fan/grow-light pairs and all windows.
6. Rebuild the full release only after 288/288 run validations pass.
7. Preserve failure artifacts and report both accepted and rejected support.

This is materially smaller than regenerating 24 scenarios across eight years
and directly targets the discovered weak region.

## Release Decision

No final `train.parquet`, `validation.parquet`, or `all.parquet` was published.
Persisted V2 output files are candidate/audit evidence. The validator records
the corpus as internally consistent but scientifically not ready.
