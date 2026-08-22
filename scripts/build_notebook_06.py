"""Build source-controlled Notebook 06 deterministically."""

from __future__ import annotations

from pathlib import Path
import textwrap

import nbformat


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "notebooks" / "06_targeted_actuator_intervention_dataset.ipynb"


COLAB_BOOTSTRAP = """import os
from pathlib import Path
import sys

try:
    from google.colab import drive as colab_drive
except ImportError:
    colab_drive = None

IN_GOOGLE_COLAB = colab_drive is not None
if IN_GOOGLE_COLAB:
    colab_drive.mount("/content/drive")
    DATA_ROOT = Path("/content/drive/MyDrive/smart_greenhouse_dataset")
else:
    DATA_ROOT = Path(os.getenv("GREENHOUSE_DATA_ROOT", Path.cwd())).resolve()

HELPER_MODULE_PATH = DATA_ROOT / "targeted_intervention_generation.py"
assert HELPER_MODULE_PATH.is_file(), (
    "Notebook 06 cannot locate targeted_intervention_generation.py at "
    f"{HELPER_MODULE_PATH}. Place the project source in DATA_ROOT before running."
)
if str(DATA_ROOT) not in sys.path:
    sys.path.insert(0, str(DATA_ROOT))
print("DATA_ROOT =", DATA_ROOT)
"""


SECTIONS: list[tuple[str, str, str]] = [
    (
        "00",
        "Milestone Scope",
        """MILESTONE = "TARGETED_ACTUATOR_INTERVENTION_DATASET_V1"
MODEL_TRAINING_EXECUTED = False
FINAL_TESTS_EXECUTED = False
LLM_USED = False
MPC_IMPLEMENTED = False""",
    ),
    (
        "01",
        "Notebook 05 FULL Evidence Gate",
        """from targeted_intervention_generation import verify_notebook05_full_evidence

NOTEBOOK_05_EVIDENCE = verify_notebook05_full_evidence()
assert NOTEBOOK_05_EVIDENCE["NOTEBOOK_05_EXECUTION_VERIFIED"] == "YES"
assert NOTEBOOK_05_EVIDENCE["NOTEBOOK_05_ARTIFACT_CONSISTENCY"] == "PASS"
NOTEBOOK_05_EVIDENCE""",
    ),
    (
        "02",
        "Configuration And Reproducibility",
        """from targeted_intervention_generation import FINAL_CONFIG_PATH, load_pilot_config

PILOT_CONFIG = load_pilot_config(DATA_ROOT / "targeted_intervention_v1.yaml")
FINAL_CONFIG = load_pilot_config(DATA_ROOT / FINAL_CONFIG_PATH.name)
{
    "pilot": PILOT_CONFIG.raw,
    "final_targeted_dataset": FINAL_CONFIG.raw,
}""",
    ),
    (
        "03",
        "Canonical V2 Immutability Snapshot",
        """from targeted_intervention_generation import snapshot_canonical_inputs

CANONICAL_HASHES_BEFORE = snapshot_canonical_inputs()
CANONICAL_HASHES_BEFORE""",
    ),
    (
        "04",
        "Grow-Light Physics Trace",
        """from physics.config import load_parameter_config
from physics.validation import run_causal_tests

BASE_PARAMETERS = load_parameter_config(
    DATA_ROOT / "config" / "greenhouse_parameters.yaml"
).to_model_parameters()
GROW_LIGHT_PHYSICS = run_causal_tests(BASE_PARAMETERS)["tests"]["G_grow_light"]
assert GROW_LIGHT_PHYSICS["status"] == "PASS"
GROW_LIGHT_PHYSICS""",
    ),
    (
        "05",
        "Actuator Temporal Semantics",
        """TEMPORAL_SEMANTICS = {
    "legacy_boundary_state": "state and command sampled at interval start t",
    "internal_control": "controller evaluated at every configured integration substep",
    "interval_exposure": "actual ON seconds applied during [t,t+1h)",
    "alignment": "row t exposure is forward-looking over [t,t+1h)",
}
TEMPORAL_SEMANTICS""",
    ),
    (
        "06",
        "Targeted Data Schema",
        """from targeted_intervention_generation import (
    DUTY_FRACTIONS, EXPOSURE_SECONDS, LEGACY_ACTUATORS, MODEL_VARIABLES,
    PROVENANCE_COLUMNS, SENSORS, TARGETED_COLUMNS,
)

assert not set(MODEL_VARIABLES).intersection(PROVENANCE_COLUMNS)
{
    "sensors": SENSORS,
    "legacy_boundary_states": LEGACY_ACTUATORS,
    "on_seconds": EXPOSURE_SECONDS,
    "duty_fractions": DUTY_FRACTIONS,
    "provenance": PROVENANCE_COLUMNS,
    "columns": TARGETED_COLUMNS,
}""",
    ),
    (
        "07",
        "Candidate Future Action Representation",
        """FUTURE_ACTION_PLAN = {
    "shape": "[B,3,3]",
    "actuator_order": ["pump", "fan", "grow_light"],
    "intervals": ["[t,t+1h)", "[t+1h,t+2h)", "[t+2h,t+3h)"],
    "plus_1h": "consume first planned hourly duty vector",
    "plus_3h": "consume all three planned hourly duty vectors",
    "locked_8_feature_contract_changed": False,
}
FUTURE_ACTION_PLAN""",
    ),
    (
        "08",
        "Development Scenario Selection",
        """from targeted_intervention_generation import (
    FULL_AUDIT_DIR, load_json, read_v2_manifest, select_development_scenarios,
)

FULL_AUDIT_MANIFEST = load_json(FULL_AUDIT_DIR / "actuator_audit_manifest.json")
SELECTED_SCENARIOS = select_development_scenarios(
    read_v2_manifest(),
    FULL_AUDIT_MANIFEST["development_scenario_ids"],
    FINAL_CONFIG.selected_development_scenarios,
)
assert not set(SELECTED_SCENARIOS).intersection(
    FULL_AUDIT_MANIFEST["held_out_scenario_ids_provenance_only"]
)
SELECTED_SCENARIOS""",
    ),
    (
        "09",
        "TRAIN And VALIDATION Windows",
        """WINDOWS = [
    {
        "window_id": window.window_id,
        "split": window.split,
        "simulation_start": window.simulation_start,
        "score_start": window.score_start,
    }
    for window in FINAL_CONFIG.windows
]
assert all(item["score_start"].year != 2025 for item in WINDOWS)
WINDOWS""",
    ),
    (
        "10",
        "Paired Intervention Schedules",
        """SCHEDULES = {
    schedule.schedule_id: [episode.__dict__ for episode in schedule.episodes]
    for schedule in FINAL_CONFIG.schedules
}
SCHEDULES""",
    ),
    (
        "11",
        "Bounded Pilot Execution",
        """from targeted_intervention_generation import DEFAULT_OUTPUT_ROOT, run_pilot

TARGETED_OUTPUT_ROOT = Path(
    os.getenv("GREENHOUSE_TARGETED_INTERVENTION_ROOT", DEFAULT_OUTPUT_ROOT)
)
PILOT_SUMMARY = run_pilot(
    output_root=TARGETED_OUTPUT_ROOT,
    config_path=DATA_ROOT / "targeted_intervention_v1.yaml",
)
assert PILOT_SUMMARY["execution_scope"] == "BOUNDED_PILOT"
PILOT_SUMMARY""",
    ),
    (
        "12",
        "Pilot Manifest",
        """import json

TARGETED_MANIFEST = json.loads(
    (TARGETED_OUTPUT_ROOT / "manifest" / "targeted_intervention_v1_pilot_manifest.json")
    .read_text(encoding="utf-8")
)
assert TARGETED_MANIFEST["rows"] == 1152
PILOT_READINESS = TARGETED_MANIFEST["readiness"]["pilot_readiness"]
assert PILOT_READINESS == "PILOT_PASS"
assert TARGETED_MANIFEST["readiness"]["final_targeted_dataset_readiness"] == (
    "MORE_TARGETED_DATA_REQUIRED"
)
TARGETED_MANIFEST""",
    ),
    (
        "13",
        "Final Targeted Dataset Execution",
        """from targeted_intervention_generation import run_final_targeted_dataset

FINAL_TARGETED_SUMMARY = run_final_targeted_dataset(
    output_root=TARGETED_OUTPUT_ROOT,
    config_path=DATA_ROOT / FINAL_CONFIG_PATH.name,
)
assert FINAL_TARGETED_SUMMARY["execution_scope"] == "BOUNDED_TARGETED_GENERATION"
assert FINAL_TARGETED_SUMMARY["rows"] == 7776
FINAL_TARGETED_SUMMARY""",
    ),
    (
        "14",
        "Per-Run And Paired Validation",
        """FINAL_RUN_MANIFEST = json.loads(
    (TARGETED_OUTPUT_ROOT / "final_manifest" / "run_manifest.json")
    .read_text(encoding="utf-8")
)
FINAL_PAIR_VALIDATION = json.loads(
    (TARGETED_OUTPUT_ROOT / "final_manifest" / "pair_validation.json")
    .read_text(encoding="utf-8")
)
assert len(FINAL_RUN_MANIFEST) == 108
assert len(FINAL_PAIR_VALIDATION) == 72
assert all(item["validation"]["status"] == "PASS" for item in FINAL_RUN_MANIFEST)
assert all(item["status"] == "PASS" for item in FINAL_PAIR_VALIDATION)
FINAL_PAIR_VALIDATION""",
    ),
    (
        "15",
        "Grow-Light Usage And Transitions",
        """import pandas as pd

METRIC_ROOT = TARGETED_OUTPUT_ROOT / "final_audit" / "metrics"
USAGE = pd.read_csv(METRIC_ROOT / "actuator_usage_summary.csv")
TRANSITIONS = pd.read_csv(METRIC_ROOT / "actuator_transition_summary.csv")
GROW_USAGE = USAGE.loc[USAGE["actuator"] == "grow_light_state"]
GROW_TRANSITIONS = TRANSITIONS.loc[TRANSITIONS["actuator"] == "grow_light_state"]
display(GROW_USAGE)
display(GROW_TRANSITIONS)""",
    ),
    (
        "16",
        "Clean +1h/+3h Response Support",
        """CLEAN_RESPONSES = pd.read_csv(METRIC_ROOT / "clean_transition_response.csv")
GROW_CLEAN_RESPONSES = CLEAN_RESPONSES.loc[
    CLEAN_RESPONSES["actuator"] == "grow_light_state"
]
assert set(GROW_CLEAN_RESPONSES["horizon_h"]) == {1, 3}
display(GROW_CLEAN_RESPONSES)""",
    ),
    (
        "17",
        "Natural-Light-Conditioned Overlap",
        """OVERLAP = pd.read_csv(METRIC_ROOT / "state_conditioned_action_overlap.csv")
GROW_OVERLAP = OVERLAP.loc[OVERLAP["actuator"] == "grow_light_state"]
assert set(GROW_OVERLAP["conditioning_semantics"]) == {
    "NATURAL_LIGHT_CONTEXT_EXCLUDES_CONTEMPORANEOUS_GROW_LIGHT_GAIN"
}
display(GROW_OVERLAP)""",
    ),
    (
        "18",
        "Physical Response Sanity",
        """PHYSICAL_RESPONSE = pd.DataFrame(FINAL_PAIR_VALIDATION)[[
    "pair_id", "mean_light_lux_difference_during_on",
    "max_air_temperature_difference_c", "min_air_temperature_difference_c",
]]
assert (PHYSICAL_RESPONSE["mean_light_lux_difference_during_on"] > 0).all()
display(PHYSICAL_RESPONSE)""",
    ),
    (
        "19",
        "Pilot Versus Final Readiness",
        """TARGETED_READINESS = json.loads(
    (TARGETED_OUTPUT_ROOT / "final_audit" / "targeted_readiness.json")
    .read_text(encoding="utf-8")
)
FINAL_TARGETED_DATASET_READINESS = TARGETED_READINESS[
    "final_targeted_dataset_readiness"
]
assert PILOT_READINESS == "PILOT_PASS"
assert FINAL_TARGETED_DATASET_READINESS == "READY_FOR_ACTION_CONDITIONED_MODELING"
{
    "pilot_readiness": PILOT_READINESS,
    "final_targeted_dataset_readiness": FINAL_TARGETED_DATASET_READINESS,
    "quantitative_gate": TARGETED_READINESS["readiness_heuristics"],
    "observed_support": TARGETED_READINESS["grow_light_support"],
}""",
    ),
    (
        "20",
        "Final Protocol Summary",
        """CANONICAL_HASHES_AFTER = snapshot_canonical_inputs()
FINAL_SUMMARY = {
    "status": FINAL_TARGETED_SUMMARY["status"],
    "notebook_05_execution_verified": NOTEBOOK_05_EVIDENCE["NOTEBOOK_05_EXECUTION_VERIFIED"],
    "notebook_05_artifact_consistency": NOTEBOOK_05_EVIDENCE["NOTEBOOK_05_ARTIFACT_CONSISTENCY"],
    "pilot_readiness": PILOT_READINESS,
    "final_targeted_dataset_readiness": FINAL_TARGETED_DATASET_READINESS,
    "canonical_v2_unchanged": CANONICAL_HASHES_BEFORE == CANONICAL_HASHES_AFTER,
    "held_out_csv_loaded": False,
    "year_2025_used": False,
    "model_training_executed": MODEL_TRAINING_EXECUTED,
    "final_tests_executed": FINAL_TESTS_EXECUTED,
    "llm_used": LLM_USED,
    "mpc_implemented": MPC_IMPLEMENTED,
}
assert all(
    not FINAL_SUMMARY[name]
    for name in (
        "held_out_csv_loaded", "year_2025_used", "model_training_executed",
        "final_tests_executed", "llm_used", "mpc_implemented",
    )
)
FINAL_SUMMARY""",
    ),
]


def build() -> Path:
    cells = [
        nbformat.v4.new_markdown_cell(
            "# Notebook 06 - Targeted Actuator Intervention Dataset V1\n\n"
            "Pilot-first, bounded targeted grow-light interventions and interval "
            "action representation design. Pilot and final dataset readiness are "
            "separate gates. No model training or causal claim."
        ),
        nbformat.v4.new_code_cell(textwrap.dedent(COLAB_BOOTSTRAP).strip()),
    ]
    cells[0].metadata["section_id"] = "bootstrap"
    cells[1].metadata["section_id"] = "bootstrap"
    for section_id, title, code in SECTIONS:
        markdown = nbformat.v4.new_markdown_cell(f"## {section_id}. {title}")
        markdown.metadata["section_id"] = section_id
        code_cell = nbformat.v4.new_code_cell(textwrap.dedent(code).strip())
        code_cell.metadata["section_id"] = section_id
        cells.extend((markdown, code_cell))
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
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    nbformat.write(notebook, OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    print(build())
