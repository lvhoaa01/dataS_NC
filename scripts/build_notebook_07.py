"""Build Notebook 07 and its synchronized concepts document."""

from __future__ import annotations

from pathlib import Path
import textwrap

import nbformat


ROOT = Path(__file__).resolve().parents[1]
NOTEBOOK_PATH = ROOT / "notebooks" / "07_action_conditioned_lstm.ipynb"
CONCEPTS_PATH = ROOT / "notebooks" / "07_action_conditioned_lstm_CONCEPTS.md"


BOOTSTRAP = """import os
from pathlib import Path
import sys

try:
    from google.colab import drive as colab_drive
except ImportError:
    colab_drive = None

if colab_drive is not None:
    colab_drive.mount("/content/drive")
    DATA_ROOT = Path("/content/drive/MyDrive/smart_greenhouse_dataset")
else:
    DATA_ROOT = Path(os.getenv("GREENHOUSE_DATA_ROOT", Path.cwd())).resolve()

HELPER = DATA_ROOT / "action_conditioned_lstm_v1.py"
assert HELPER.is_file(), f"Missing Milestone 07 helper: {HELPER}"
if str(DATA_ROOT) not in sys.path:
    sys.path.insert(0, str(DATA_ROOT))
ARTIFACT_ROOT = DATA_ROOT / "artifacts" / "action_conditioned_lstm_v1"
print("DATA_ROOT =", DATA_ROOT)
print("ARTIFACT_ROOT =", ARTIFACT_ROOT)"""


SECTIONS: list[tuple[str, str, str, str]] = [
    (
        "00",
        "Scope",
        "Lock Milestone 07 as predictive dynamics modeling only, with no final test, LLM, or MPC.",
        """MILESTONE = "ACTION_CONDITIONED_LSTM_V1"
FINAL_TESTS_EXECUTED = False
LLM_USED = False
MPC_IMPLEMENTED = False""",
    ),
    (
        "01",
        "Notebook 06 Readiness Gate",
        "Read persisted final targeted readiness and embargo evidence before using any model artifact.",
        """from action_conditioned_lstm_v1 import load_experiment_config, verify_notebook06_readiness

EXPERIMENT_CONFIG = load_experiment_config(DATA_ROOT / "action_conditioned_lstm_v1.json")
NOTEBOOK_06_GATE = verify_notebook06_readiness(EXPERIMENT_CONFIG)
assert NOTEBOOK_06_GATE["NOTEBOOK_06_READINESS"] == "READY_FOR_ACTION_CONDITIONED_MODELING"
assert not NOTEBOOK_06_GATE["held_out_csv_loaded"]
assert not NOTEBOOK_06_GATE["year_2025_used"]
NOTEBOOK_06_GATE""",
    ),
    (
        "02",
        "Data Sources And Manifests",
        "Resolve the immutable Notebook 06 final run/pair manifests; pilot files never define training membership.",
        """import json

SOURCE_FILES = EXPERIMENT_CONFIG["source"]
TARGETED_RUN_MANIFEST = json.loads(
    (DATA_ROOT / SOURCE_FILES["run_manifest"]).read_text(encoding="utf-8")
)
TARGETED_PAIR_MANIFEST = json.loads(
    (DATA_ROOT / SOURCE_FILES["pair_manifest"]).read_text(encoding="utf-8")
)
assert len(TARGETED_RUN_MANIFEST) == 108
assert len(TARGETED_PAIR_MANIFEST) == 72
{"unique_runs": len(TARGETED_RUN_MANIFEST), "pair_comparisons": len(TARGETED_PAIR_MANIFEST)}""",
    ),
    (
        "03",
        "Temporal Semantics",
        "Separate sensor state at timestamp t from duty exposure applied over the following interval.",
        """TEMPORAL_SEMANTICS = {
    "sensor_row_t": "state at timestamp t",
    "duty_row_t": "exposure over [t,t+1h)",
    "history_duty": "row tau-1 aligned to sensor state tau",
    "future_interval_0": "duty row t",
}
TEMPORAL_SEMANTICS""",
    ),
    (
        "04",
        "Action-Conditioned Data Contract",
        "Name the new history contract explicitly and lock shapes, orders, targets, and horizons.",
        """from action_conditioned_lstm_v1 import (
    DUTY_COLUMNS, HISTORY_CONTRACT, HISTORY_FEATURES, HORIZONS, LOOKBACK,
    SENSOR_COLUMNS,
)

ACTION_CONTRACT = {
    "name": HISTORY_CONTRACT,
    "X_hist": "[B,24,8]",
    "U_future": "[B,3,3]",
    "Y": "[B,2,5]",
    "history_features": HISTORY_FEATURES,
    "action_order": DUTY_COLUMNS,
    "targets": SENSOR_COLUMNS,
    "horizons": HORIZONS,
}
assert HISTORY_CONTRACT == "ACTION_CONDITIONED_HISTORY_CONTRACT_V1"
ACTION_CONTRACT""",
    ),
    (
        "05",
        "Window Construction",
        "Use the replay-verified 24-hour lead-in but permit prediction anchors only in the 72-hour scored region.",
        """LEAD_IN_AUDIT = json.loads(
    (ARTIFACT_ROOT / "data" / "lead_in_reconstruction_audit.json").read_text(encoding="utf-8")
)
assert LEAD_IN_AUDIT["status"] == "PASS"
assert LEAD_IN_AUDIT["contexts"] == 36
assert LEAD_IN_AUDIT["warmup_hours_per_context"] == 24
LEAD_IN_AUDIT""",
    ),
    (
        "06",
        "Leakage Checks",
        "Separate the direct duty-column checks from the blocking row-level light/action temporal-contract audit.",
        """from action_conditioned_lstm_v1 import (
    ActionConditionedLSTM, deterministic_toy_alignment_test, horizon_isolation_test,
)

TOY_ALIGNMENT = deterministic_toy_alignment_test()
HORIZON_ISOLATION = horizon_isolation_test(ActionConditionedLSTM())
TEMPORAL_CONTRACT_AUDIT = json.loads(
    (ARTIFACT_ROOT / "data" / "temporal_contract_contradiction.json").read_text(
        encoding="utf-8"
    )
)
assert TOY_ALIGNMENT["status"] == "PASS"
assert HORIZON_ISOLATION["maximum_1h_difference"] == 0.0
assert TEMPORAL_CONTRACT_AUDIT["status"] == "BLOCKING_CONTRADICTION"
assert TEMPORAL_CONTRACT_AUDIT["indirect_sensor_mediation_gate"] == "FAIL"
{
    "direct_duty_column_alignment": TOY_ALIGNMENT,
    "horizon_isolation": HORIZON_ISOLATION,
    "algebraic_light_temporal_contract": TEMPORAL_CONTRACT_AUDIT,
}""",
    ),
    (
        "07",
        "TRAIN-Only Preprocessing",
        "Audit persisted scaler provenance: sensors and targets fit on TRAIN only, duty fractions pass through.",
        """SCALER_PROVENANCE = json.loads(
    (ARTIFACT_ROOT / "preprocessing" / "scaler_provenance.json").read_text(encoding="utf-8")
)
assert SCALER_PROVENANCE["fit_split"] == "TRAIN_ONLY"
assert SCALER_PROVENANCE["validation_rows_used_for_fit"] == 0
assert SCALER_PROVENANCE["past_duty_scaling"] == "PASSTHROUGH_[0,1]"
SCALER_PROVENANCE""",
    ),
    (
        "08",
        "Dataset Statistics",
        "Load the preserved diagnostic manifest and display unique-run sample/support counts without claiming scientific readiness.",
        """EXPERIMENT_MANIFEST = json.loads(
    (ARTIFACT_ROOT / "manifest.json").read_text(encoding="utf-8")
)
assert EXPERIMENT_MANIFEST["EXPERIMENT_STATUS"] == "PARTIAL"
assert not EXPERIMENT_MANIFEST["completion_flags"]["scientific_contract_valid"]
DATASET_STATISTICS = {
    key: EXPERIMENT_MANIFEST["data"][key]
    for key in (
        "unique_runs", "train_samples", "validation_samples",
        "grow_future_active_validation_samples", "paired_action_different_anchors",
        "same_history_action_different_anchors",
    )
}
DATASET_STATISTICS""",
    ),
    (
        "09",
        "Passive LSTM",
        "Document the matched history-only baseline and its explicit refusal of future actions.",
        """from action_conditioned_lstm_v1 import PassiveLSTM, count_parameters

PASSIVE_MODEL = PassiveLSTM()
assert not PASSIVE_MODEL.consumes_future_actions
{"parameter_count": count_parameters(PASSIVE_MODEL), "future_action_input": False}""",
    ),
    (
        "10",
        "Action-Conditioned LSTM",
        "Document the horizon-safe action model: +1h sees U0, while +3h sees U0 through U2.",
        """ACTION_MODEL = ActionConditionedLSTM()
assert ACTION_MODEL.consumes_future_actions
{"parameter_count": count_parameters(ACTION_MODEL), "future_action_input": True}""",
    ),
    (
        "11",
        "Training Protocol",
        "Load all six checkpoint records; no sweep or hidden seed selection is performed in this notebook.",
        """TRAINING = EXPERIMENT_MANIFEST["training"]
CHECKPOINTS = EXPERIMENT_MANIFEST["models"]["checkpoints"]
assert TRAINING["runs"] == 6
assert TRAINING["seeds"] == [42, 43, 44]
assert len(CHECKPOINTS) == 6
TRAINING""",
    ),
    (
        "12",
        "Standard Forecast Evaluation",
        "Inspect physical-unit MAE/RMSE for each target and horizon without raw-unit cross-target aggregation.",
        """import pandas as pd

FORECAST_METRICS = pd.read_csv(ARTIFACT_ROOT / "metrics" / "forecast_metrics.csv")
assert set(FORECAST_METRICS["horizon_h"]) == {1, 3}
assert set(FORECAST_METRICS["target"]) == set(SENSOR_COLUMNS)
display(FORECAST_METRICS)""",
    ),
    (
        "13",
        "Intervention Subset Evaluation",
        "Separate future-OFF, future-active, and transition samples so overall OFF prevalence cannot hide action behavior.",
        """SUBSET_METRICS = pd.read_csv(ARTIFACT_ROOT / "metrics" / "subset_metrics.csv")
assert set(SUBSET_METRICS["subset"]) == {
    "grow_future_off", "grow_future_active", "grow_transition"
}
display(SUBSET_METRICS)""",
    ),
    (
        "14",
        "Paired Response Evaluation",
        "Compare predicted and simulator deltas only within persisted matched synthetic intervention contexts.",
        """PAIRED_METRICS = pd.read_csv(ARTIFACT_ROOT / "metrics" / "paired_delta_metrics.csv")
assert {"light_lux", "air_temperature"}.issubset(PAIRED_METRICS["target"])
display(PAIRED_METRICS)""",
    ),
    (
        "15",
        "Same-History Action Sensitivity",
        "Isolate U_future by evaluating control and intervention plans against exactly identical X_hist.",
        """SAME_HISTORY = pd.read_csv(ARTIFACT_ROOT / "metrics" / "same_history_sensitivity.csv")
assert (SAME_HISTORY["n"] > 0).all()
display(SAME_HISTORY)""",
    ),
    (
        "16",
        "Action Shuffle Ablation",
        "Use a fixed permutation of validation plans without retraining to test dependence on correct action assignment.",
        """SHUFFLE_METRICS = pd.read_csv(ARTIFACT_ROOT / "metrics" / "action_shuffle_metrics.csv")
assert set(SHUFFLE_METRICS["ablation"]) == {"correct_action", "shuffled_action"}
display(SHUFFLE_METRICS)""",
    ),
    (
        "17",
        "Zero-Action Ablation",
        "Replace the plan by zeros as a model diagnostic, not a real-world causal counterfactual.",
        """ZERO_METRICS = pd.read_csv(ARTIFACT_ROOT / "metrics" / "zero_action_metrics.csv")
assert set(ZERO_METRICS["ablation"]) == {"correct_action", "zero_action"}
display(ZERO_METRICS)""",
    ),
    (
        "18",
        "Multi-Seed Summary",
        "Display all three seeds and mean/std summaries; no best seed is hidden.",
        """SEED_SUMMARY = pd.read_csv(ARTIFACT_ROOT / "metrics" / "seed_summary.csv")
assert set(EXPERIMENT_MANIFEST["training"]["seeds"]) == {42, 43, 44}
display(SEED_SUMMARY)""",
    ),
    (
        "19",
        "Action-Signal Learning Status",
        "Apply only the thresholds persisted before training and keep model success distinct from experiment completion.",
        """ACTION_SIGNAL = EXPERIMENT_MANIFEST["action_signal"]
ACTION_SIGNAL_LEARNING_STATUS = ACTION_SIGNAL["ACTION_SIGNAL_LEARNING_STATUS"]
assert ACTION_SIGNAL_LEARNING_STATUS in {
    "ACTION_SIGNAL_LEARNED", "PARTIAL", "ACTION_SIGNAL_NOT_LEARNED", "REVIEW_REQUIRED"
}
ACTION_SIGNAL""",
    ),
    (
        "20",
        "Final Protocol Summary",
        "Close with embargo and scope flags; validation remains development evidence and no next milestone starts automatically.",
        """FINAL_SUMMARY = {
    "experiment_status": EXPERIMENT_MANIFEST["EXPERIMENT_STATUS"],
    "action_signal_learning_status": ACTION_SIGNAL_LEARNING_STATUS,
    "model_training_executed": EXPERIMENT_MANIFEST["MODEL_TRAINING_EXECUTED"],
    "final_tests_executed": FINAL_TESTS_EXECUTED,
    "held_out_csv_loaded": EXPERIMENT_MANIFEST["prior_checkpoint"]["held_out_csv_loaded"],
    "year_2025_used": EXPERIMENT_MANIFEST["prior_checkpoint"]["year_2025_used"],
    "llm_used": LLM_USED,
    "mpc_implemented": MPC_IMPLEMENTED,
    "synthetic_intervention_is_real_world_causal_proof": False,
}
assert FINAL_SUMMARY["model_training_executed"]
assert not any(FINAL_SUMMARY[name] for name in (
    "final_tests_executed", "held_out_csv_loaded", "year_2025_used", "llm_used", "mpc_implemented",
))
FINAL_SUMMARY""",
    ),
]


def build() -> tuple[Path, Path]:
    cells = [
        nbformat.v4.new_markdown_cell(
            "# Notebook 07 - Action-Conditioned LSTM V1\n\n"
            "Matched passive/action LSTM diagnostics, a blocking algebraic-light "
            "temporal-contract audit, and a preserved final-test embargo."
        ),
        nbformat.v4.new_code_cell(textwrap.dedent(BOOTSTRAP).strip()),
    ]
    cells[0].metadata["section_id"] = "bootstrap"
    cells[1].metadata["section_id"] = "bootstrap"
    concepts = [
        "# Notebook 07 - Action-Conditioned LSTM V1 Concepts",
        "",
        "This document is generated from the same section specification as the notebook.",
        "",
    ]
    for section_id, title, explanation, code in SECTIONS:
        markdown = nbformat.v4.new_markdown_cell(
            f"## {section_id}. {title}\n\n{explanation}"
        )
        code_cell = nbformat.v4.new_code_cell(textwrap.dedent(code).strip())
        markdown.metadata["section_id"] = section_id
        code_cell.metadata["section_id"] = section_id
        cells.extend((markdown, code_cell))
        concepts.extend(
            (
                f"## {section_id}. {title}",
                "",
                explanation,
                "",
                f"**Notebook section:** `{section_id}`",
                "",
            )
        )
    notebook = nbformat.v4.new_notebook(
        cells=cells,
        metadata={
            "kernelspec": {
                "display_name": "Python 3",
                "language": "python",
                "name": "python3",
            },
            "language_info": {"name": "python", "version": "3"},
        },
    )
    NOTEBOOK_PATH.parent.mkdir(parents=True, exist_ok=True)
    nbformat.write(notebook, NOTEBOOK_PATH)
    CONCEPTS_PATH.write_text("\n".join(concepts), encoding="utf-8")
    return NOTEBOOK_PATH, CONCEPTS_PATH


if __name__ == "__main__":
    print("\n".join(str(path) for path in build()))
