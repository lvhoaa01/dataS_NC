# Notebook 07 - Action-Conditioned LSTM V1 Concepts

This document is generated from the same section specification as the notebook.

## 00. Scope

Lock Milestone 07 as predictive dynamics modeling only, with no final test, LLM, or MPC.

**Notebook section:** `00`

## 01. Notebook 06 Readiness Gate

Read persisted final targeted readiness and embargo evidence before using any model artifact.

**Notebook section:** `01`

## 02. Data Sources And Manifests

Resolve the immutable Notebook 06 final run/pair manifests; pilot files never define training membership.

**Notebook section:** `02`

## 03. Temporal Semantics

Separate sensor state at timestamp t from duty exposure applied over the following interval.

**Notebook section:** `03`

## 04. Action-Conditioned Data Contract

Name the new history contract explicitly and lock shapes, orders, targets, and horizons.

**Notebook section:** `04`

## 05. Window Construction

Use the replay-verified 24-hour lead-in but permit prediction anchors only in the 72-hour scored region.

**Notebook section:** `05`

## 06. Leakage Checks

Separate the direct duty-column checks from the blocking row-level light/action temporal-contract audit.

**Notebook section:** `06`

## 07. TRAIN-Only Preprocessing

Audit persisted scaler provenance: sensors and targets fit on TRAIN only, duty fractions pass through.

**Notebook section:** `07`

## 08. Dataset Statistics

Load the preserved diagnostic manifest and display unique-run sample/support counts without claiming scientific readiness.

**Notebook section:** `08`

## 09. Passive LSTM

Document the matched history-only baseline and its explicit refusal of future actions.

**Notebook section:** `09`

## 10. Action-Conditioned LSTM

Document the horizon-safe action model: +1h sees U0, while +3h sees U0 through U2.

**Notebook section:** `10`

## 11. Training Protocol

Load all six checkpoint records; no sweep or hidden seed selection is performed in this notebook.

**Notebook section:** `11`

## 12. Standard Forecast Evaluation

Inspect physical-unit MAE/RMSE for each target and horizon without raw-unit cross-target aggregation.

**Notebook section:** `12`

## 13. Intervention Subset Evaluation

Separate future-OFF, future-active, and transition samples so overall OFF prevalence cannot hide action behavior.

**Notebook section:** `13`

## 14. Paired Response Evaluation

Compare predicted and simulator deltas only within persisted matched synthetic intervention contexts.

**Notebook section:** `14`

## 15. Same-History Action Sensitivity

Isolate U_future by evaluating control and intervention plans against exactly identical X_hist.

**Notebook section:** `15`

## 16. Action Shuffle Ablation

Use a fixed permutation of validation plans without retraining to test dependence on correct action assignment.

**Notebook section:** `16`

## 17. Zero-Action Ablation

Replace the plan by zeros as a model diagnostic, not a real-world causal counterfactual.

**Notebook section:** `17`

## 18. Multi-Seed Summary

Display all three seeds and mean/std summaries; no best seed is hidden.

**Notebook section:** `18`

## 19. Action-Signal Learning Status

Apply only the thresholds persisted before training and keep model success distinct from experiment completion.

**Notebook section:** `19`

## 20. Final Protocol Summary

Close with embargo and scope flags; validation remains development evidence and no next milestone starts automatically.

**Notebook section:** `20`
