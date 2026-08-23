# Milestone 07A Handoff

## 1. Purpose

Milestone 07A defines a leakage-safe transition corpus intended to replace
Targeted Intervention V1 for future action-conditioned modeling. It was started
after Milestone 07 found that the V1 row semantics exposed post-command values
as if they were available at decision time. This handoff freezes the current
blocked state; it does not authorize training or another remediation run.

## 2. Immutable Scientific History

- Canonical V2: `ML_DATA_CONTRACT.md`, `full_dataset_index.csv`, and the 24
  per-scenario canonical files remain scientific history. The persisted V2
  summaries report `canonical_v2_unchanged=true`.
- Targeted Intervention V1: `targeted_intervention_v1.yaml`,
  `targeted_intervention_v1_final.yaml`, and
  `outputs/targeted_intervention_v1/` remain scientific history. The persisted
  V2 summaries report `targeted_v1_unchanged=true`. Three V1 manifest files
  were already dirty before this handoff; their only Git diffs are prior
  runtime timestamps, and this handoff did not touch them.
- Milestone 07 V1: `action_conditioned_lstm_v1.py`,
  `action_conditioned_lstm_v1.json`, `ACTION_CONDITIONED_LSTM_V1_REPORT.md`,
  and Notebook 07 remain diagnostic history. The persisted V2 summaries report
  `m07_v1_unchanged=true`.
- Current dataset audit: `CURRENT_DATASET_READINESS_AUDIT.md`,
  `audit_current_dataset_readiness.py`, and
  `artifacts/current_dataset_readiness_audit/` are preserved. Its decision was
  that canonical V2 is conditionally usable for passive synthetic forecasting,
  but no then-current dataset was ready for three-actuator identification.
- Exact immutable hashes are recorded in
  `artifacts/targeted_intervention_v2/full/summary.json` under
  `immutable_history_hashes`.

## 3. Contract V2

The contract is:

```text
S_t^- + U_t^assigned + E_t^historical -> S_(t+1)^-
```

- `S_t^-`: all five observations immediately before the command at `t`.
- `U_t^assigned`: pump, fan, and grow-light duty plans known at `t`.
- `E_t^historical`: realized on-seconds/duty and interval diagnostics; these are
  historical/audit fields, never future action inputs.
- `S_(t+1)^-`: all five observations at the next pre-command boundary.
- `light_lux_start` and `light_lux_end` use the same pre-action boundaries as
  the other states. `light_lux_interval_mean` is an audit-only interval value.
- Each run is self-contained with 72 persisted lead-in hours and 48 scored
  hours. The full transition schema has 43 columns.
- Before paired runs, the validated PA1 controller trajectory is frozen as an
  exact minute-level open-loop plan. The intervention changes only its declared
  actuator by elementwise maximum; no hidden state-dependent override is used
  inside the pair.

Authoritative sources are `ACTION_CONDITIONED_DATA_CONTRACT_V2.md`,
`action_conditioned_data_contract_v2.py`, and
`targeted_intervention_v2.yaml`.

## 4. Files Created / Modified

Committed implementation and contract (`11d68d6`):

- `ACTION_CONDITIONED_DATA_CONTRACT_V2.md`: scientific data contract.
- `action_conditioned_data_contract_v2.py`: 43-column schema and validators.
- `targeted_intervention_generation_v2.py`: deterministic paired generator.
- `targeted_intervention_v2.yaml`: frozen V2 design and unchanged guards.
- `tests/test_targeted_intervention_v2.py`: focused contract/generator tests.

Committed reporting and evidence (`4322d8d`):

- `TARGETED_INTERVENTION_V2_REPORT.md`: current readiness decision.
- `validate_targeted_intervention_v2.py`: persisted-evidence validator.
- `scripts/build_notebook_07a.py`: authoritative notebook builder.
- `notebooks/07A_targeted_intervention_dataset_v2.ipynb`: audit notebook.
- `notebooks/07A_targeted_intervention_dataset_v2_CONCEPTS.md`: concepts.
- `artifacts/targeted_intervention_v2/pilot/`: summary, run/pair manifests,
  and actuator support metrics.
- `artifacts/targeted_intervention_v2/full/`: summary, run/pair manifests,
  and actuator support metrics.
- `artifacts/targeted_intervention_v2/validation_summary.json`: final
  persisted-evidence validation.

Preserved runtime evidence (untracked by Git policy):

- `outputs/targeted_intervention_v2/pilot/`: 24 physics, 24 transition, 24
  validation, and 8 reference-plan files (80 files total).
- `outputs/targeted_intervention_v2/full/`: 288 physics, 288 transition, 288
  validation, and 45 reference-plan files (909 files total).

This handoff adds only `MILESTONE_07A_HANDOFF.md` and
`artifacts/targeted_intervention_v2/handoff_state.json`.

## 5. Pilot History

1. Iteration 1 used a fixed 10:00-16:00 fan plan. The pilot failed physics
   because RH saturation exceeded the unchanged guard.
2. Iteration 2 froze the validated baseline controller trajectory into a known
   open-loop plan. The pilot passed.
3. The first bounded full run produced 27,648 rows and 47 RH failures.
4. Remediation changed replay fidelity to exact minute-level, increased the
   persisted lead-in to 72 hours, and restricted membership to
   seasonal-preflight-qualified development scenarios.
5. Iteration 3 pilot passed with 2 scenarios, 4 windows, 12 pairs, 24 runs,
   2,880 rows, and 1,152 scored rows (72-hour lead-in plus 48 scored hours).

The current persisted pilot evidence is in
`artifacts/targeted_intervention_v2/pilot/summary.json`. The first full corpus
was superseded by the second run and has no separate persisted manifest; its
27,648/47 figures are retained as execution-history evidence, not current data.
The implementation sequence is contained in commit `11d68d6`; the final frozen
evidence and readiness gate are in `4322d8d`.

## 6. Full Generation History

- First bounded full: 27,648 rows; 47 RH-guard failures.
- Second bounded full: 8 development scenarios (4 TRAIN, 4 VALIDATION), 6
  windows (3 per split), 144 pairs, 288 runs, 34,560 total rows, and 13,824
  scored rows.
- Second bounded full result: 274 run PASS, 14 run FAIL, 144/144 pair PASS,
  and 6/6 actuator/split support rows PASS.
- Runtime recorded by the persisted full summary: 765.8036044 seconds.

The second run is the current machine-readable source of truth:
`artifacts/targeted_intervention_v2/full/summary.json` and
`artifacts/targeted_intervention_v2/full/run_manifest.csv`.

## 7. Current Remaining Blocker

All 14 failures occur in TRAIN window `train_humid_stress_2022` and violate
only `RH saturation fraction <= 0.05` over 48 scored hours.

| Run | Role | Scenario | Actuator / schedule | RH count | RH fraction |
|---|---|---|---|---:|---:|
| `v2_full_run_0025_intervention` | intervention | `pa1_v2_replacement_004` | pump / low | 5 | 0.104167 |
| `v2_full_run_0027_intervention` | intervention | `pa1_v2_replacement_004` | pump / high | 5 | 0.104167 |
| `v2_full_run_0061_intervention` | intervention | `pa1_v2_replacement_006` | pump / low | 6 | 0.125000 |
| `v2_full_run_0063_intervention` | intervention | `pa1_v2_replacement_006` | pump / high | 6 | 0.125000 |
| `v2_full_run_0132_control` | control | `pa1_full_012` | pump / low | 3 | 0.062500 |
| `v2_full_run_0133_intervention` | intervention | `pa1_full_012` | pump / low | 9 | 0.187500 |
| `v2_full_run_0134_control` | control | `pa1_full_012` | pump / high | 3 | 0.062500 |
| `v2_full_run_0135_intervention` | intervention | `pa1_full_012` | pump / high | 9 | 0.187500 |
| `v2_full_run_0136_control` | control | `pa1_full_012` | fan / low | 3 | 0.062500 |
| `v2_full_run_0137_intervention` | intervention | `pa1_full_012` | fan / low | 3 | 0.062500 |
| `v2_full_run_0138_control` | control | `pa1_full_012` | fan / high | 3 | 0.062500 |
| `v2_full_run_0140_control` | control | `pa1_full_012` | grow light / low | 3 | 0.062500 |
| `v2_full_run_0141_intervention` | intervention | `pa1_full_012` | grow light / low | 3 | 0.062500 |
| `v2_full_run_0142_control` | control | `pa1_full_012` | grow light / high | 3 | 0.062500 |

Every failed run still has output validation PASS (0 NaN, 0 Inf), conservation
PASS, and all 8 causal checks PASS. Scored soil-temperature maxima are
29.7818-30.6331 C, below the unchanged 40 C guard. Per-run evidence is under
`outputs/targeted_intervention_v2/full/validation/`; hashes and paths are in
the full run manifest.

## 8. What Has Already Been Ruled Out

Persisted evidence rules out the following as the cause of the current block:

- NaN/Inf or malformed output: all 288 output checks pass.
- Energy, vapor, or root-zone water balance failure: conservation PASS.
- Soil-temperature guard failure: no failed run exceeds 40 C.
- Direct temporal leakage: all five boundary chains and the 43-column contract
  pass; `(run_id, timestamp_start)` is unique.
- Indirect light leakage: interval-mean light is audit-only and future realized
  exposure feature count is zero.
- Pair mismatch: 144/144 pairs pass, including identical initial state and
  declared-actuator isolation.
- Insufficient intervention support/overlap: all six actuator/split rows pass;
  sample-weighted overlap ranges from 0.6124 to 0.8989.
- Held-out or 2025 contamination: both flags are false; scenario splits are
  disjoint.
- Numerical or causal failure: output, conservation, and causal checks pass.

## 9. Current Scientific Status

```text
IMPLEMENTATION_STATUS = IMPLEMENTED_AND_REGRESSION_VALIDATED
TARGETED_V2_DATASET_STATUS = MORE_TARGETED_DATA_REQUIRED
READY_PARQUET_RELEASE = NO
MODEL_TRAINING_EXECUTED = NO
FINAL_TESTS_EXECUTED = NO
LLM_USED = NO
MPC_IMPLEMENTED = NO
```

`validation_status=PASS` in `validation_summary.json` means that persisted
evidence is internally consistent. It does not mean dataset readiness.

## 10. Why Work Stopped

The remaining 14 RH failures were treated as a scientific/data-design blocker.
Thresholds were NOT relaxed. No further remediation was attempted.

## 11. Open Scientific Questions For Next Agent

- Are the remaining failures legitimate unstable regions?
- Are the scenario/window combinations inappropriate?
- Is the humid-stress window too aggressive for these scenarios?
- Is the 72-hour initialization sufficient?
- Is seasonal preflight scientifically justified or selection-biased?
- Should failing contexts be excluded, redesigned, or retained as negative evidence?
- Does the frozen baseline/open-loop plan remain scientifically valid?
- Is another full regeneration necessary?

These questions remain open and require an independent audit.

## 12. Commands That Passed

Commands used in the existing `.venv`:

```powershell
.venv\Scripts\python.exe -m unittest tests.test_targeted_intervention_v2 -v
.venv\Scripts\python.exe targeted_intervention_generation_v2.py --pilot
.venv\Scripts\python.exe targeted_intervention_generation_v2.py --full
.venv\Scripts\python.exe validate_targeted_intervention_v2.py
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Recorded results:

- Focused V2 suite: 66 total, 64 pass, 0 fail, 2 intentional release-only
  skips because no Parquet release exists.
- Final pilot: `PILOT_PASS`, runtime 96.0387913 seconds.
- Current full candidate run: completed, runtime 765.8036044 seconds;
  scientific status `MORE_TARGETED_DATA_REQUIRED` because 14 runs failed RH.
- Persisted-evidence validator: `validation_status=PASS`, dataset status
  `MORE_TARGETED_DATA_REQUIRED`.
- Full regression: 410 total, 408 pass, 0 fail, 2 intentional skips. Runtime
  was not retained in a persisted log. A matplotlib font-cache write warning
  under `C:\Users\XPS\.matplotlib` did not change tests, artifacts, or
  scientific validity.

No validation or regression process was running when this handoff began.

## 13. Commands NOT To Run Automatically

Do not automatically rerun full generation, change the 5% RH threshold, alter
simulator physics, publish a dataset release, or train Milestone 07 again. The
next action must be an independent read-only audit.

## 14. Git State

Branch `main` is 13 commits ahead of `origin/main`. Before this handoff,
`git status --short` was:

```text
 M outputs/targeted_intervention_v1/final_manifest/targeted_intervention_v1_final_manifest.json
 M outputs/targeted_intervention_v1/manifest/targeted_intervention_v1_manifest.json
 M outputs/targeted_intervention_v1/manifest/targeted_intervention_v1_pilot_manifest.json
?? CURRENT_DATASET_READINESS_AUDIT.md
?? artifacts/current_dataset_readiness_audit/
?? audit_current_dataset_readiness.py
?? notebooks/04_operational_lookback_ablation_FULL_FIXED.ipynb
?? notebooks/06_targeted_actuator_intervention_dataset_EXECUTED.ipynb
?? outputs/targeted_intervention_v2/
```

Relevant commits:

```text
4322d8d document targeted intervention v2 readiness gate
11d68d6 add action-conditioned transition contract v2
8981a2a fix: block algebraic light temporal leakage
2744c4c docs: report action-conditioned LSTM results
f4d6175 test: validate action-conditioned temporal contract
1681d5b feat: add action-conditioned LSTM experiment
```

The three tracked diffs and the other untracked files predate this handoff and
were not modified, reset, cleaned, staged, or committed here.

## 15. Recommended Next Action

Perform an independent read-only scientific audit of the current V2 design
and the 14 remaining RH failures before making any additional modifications.
