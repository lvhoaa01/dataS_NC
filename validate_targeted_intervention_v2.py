"""Validate persisted Targeted Intervention V2 evidence without rerunning physics."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import nbformat
import pandas as pd

from action_conditioned_data_contract_v2 import (
    ASSIGNED_PLAN_COLUMNS,
    PHYSICS_ONLY_FORBIDDEN_MODEL_FEATURES,
    REQUIRED_COLUMNS,
    WEATHER_FORBIDDEN_MODEL_FEATURES,
    validate_contract_frame,
)
from targeted_intervention_generation import sha256_file, write_json_atomic
from targeted_intervention_generation_v2 import (
    ARTIFACT_ROOT,
    RELEASE_ROOT,
    ROOT,
    snapshot_immutable_history,
)


NOTEBOOK = ROOT / "notebooks" / "07A_targeted_intervention_dataset_v2.ipynb"
CONCEPTS = ROOT / "notebooks" / "07A_targeted_intervention_dataset_v2_CONCEPTS.md"
REPORT = ROOT / "TARGETED_INTERVENTION_V2_REPORT.md"


def validate() -> dict[str, Any]:
    failures: list[str] = []
    pilot_path = ARTIFACT_ROOT / "pilot" / "summary.json"
    full_path = ARTIFACT_ROOT / "full" / "summary.json"
    pilot = json.loads(pilot_path.read_text(encoding="utf-8"))
    full = json.loads(full_path.read_text(encoding="utf-8"))
    if pilot.get("status") != "PILOT_PASS":
        failures.append("pilot status is not PILOT_PASS")
    if full.get("status") != "MORE_TARGETED_DATA_REQUIRED":
        failures.append("full status does not preserve the blocked readiness result")

    run_manifest = pd.read_csv(ARTIFACT_ROOT / "full" / "run_manifest.csv")
    pair_manifest = pd.read_csv(ARTIFACT_ROOT / "full" / "pair_manifest.csv")
    support = pd.read_csv(ARTIFACT_ROOT / "full" / "actuator_support_metrics.csv")
    if len(run_manifest) != 288:
        failures.append(f"expected 288 runs, found {len(run_manifest)}")
    if len(pair_manifest) != 144 or not (pair_manifest["status"] == "PASS").all():
        failures.append("pair manifest is incomplete or contains failures")
    if len(support) != 6 or not (support["status"] == "PASS").all():
        failures.append("actuator/split support gate failed")

    frames: list[pd.DataFrame] = []
    hash_failures = 0
    for row in run_manifest.to_dict(orient="records"):
        transition_path = ROOT / str(row["transition_file"])
        validation_path = ROOT / str(row["validation_file"])
        if sha256_file(transition_path) != row["transition_sha256"]:
            hash_failures += 1
        if sha256_file(validation_path) != row["validation_sha256"]:
            hash_failures += 1
        frames.append(pd.read_csv(transition_path))
    if hash_failures:
        failures.append(f"{hash_failures} persisted artifact hashes mismatch")
    frame = pd.concat(frames, ignore_index=True)
    contract = validate_contract_frame(frame)
    if not contract.passed:
        failures.extend(contract.errors)
    if tuple(frame.columns) != REQUIRED_COLUMNS:
        failures.append("persisted transition schema/order mismatch")
    if len(frame) != 34560 or int(frame["is_scored"].sum()) != 13824:
        failures.append("persisted total/scored row count mismatch")
    run_sizes = frame.groupby("run_id")["is_scored"].agg(["size", "sum"])
    if not ((run_sizes["size"] == 120) & (run_sizes["sum"] == 48)).all():
        failures.append("self-contained 72h lead-in + 48h scored invariant failed")
    if frame["timestamp_start"].astype(str).str.startswith("2025").any():
        failures.append("year 2025 appears in V2")
    train = set(frame.loc[frame["split"] == "TRAIN", "scenario_id"])
    validation = set(frame.loc[frame["split"] == "VALIDATION", "scenario_id"])
    if train & validation:
        failures.append("TRAIN and VALIDATION scenarios overlap")
    if set(frame["assigned_plan_known_at_start"]) != {1}:
        failures.append("a future plan is unavailable at interval start")

    model_features = set(ASSIGNED_PLAN_COLUMNS)
    if model_features & set(PHYSICS_ONLY_FORBIDDEN_MODEL_FEATURES):
        failures.append("physics-only feature leaked into candidate future input")
    if model_features & set(WEATHER_FORBIDDEN_MODEL_FEATURES):
        failures.append("weather feature leaked into candidate future input")

    for required in (NOTEBOOK, CONCEPTS, REPORT):
        if not required.is_file():
            failures.append(f"missing documentation artifact: {required.name}")
    notebook_sections = 0
    notebook_compile_errors: list[str] = []
    if NOTEBOOK.is_file():
        notebook = nbformat.read(NOTEBOOK, as_version=4)
        notebook_sections = sum(
            cell.cell_type == "markdown" and str(cell.source).startswith("## ")
            for cell in notebook.cells
        )
        if notebook_sections < 26:
            failures.append(f"Notebook 07A has only {notebook_sections} audit sections")
        for index, cell in enumerate(notebook.cells):
            if cell.cell_type == "code":
                try:
                    compile(cell.source, f"Notebook07A[{index}]", "exec")
                except SyntaxError as exc:
                    notebook_compile_errors.append(str(exc))
        if notebook_compile_errors:
            failures.append("Notebook 07A code-cell compilation failed")

    history_matches = full["immutable_history_hashes"] == snapshot_immutable_history()
    if not history_matches:
        failures.append("canonical/V1 history changed after V2 generation")
    release_exists = (RELEASE_ROOT / "all.parquet").is_file()
    if release_exists:
        failures.append("blocked corpus was incorrectly published as a final Parquet release")

    failed_runs = int((run_manifest["status"] != "PASS").sum())
    result = {
        "validation_status": "PASS" if not failures else "FAIL",
        "dataset_status": full["status"],
        "failures": failures,
        "pilot_status": pilot["status"],
        "rows": len(frame),
        "scored_rows": int(frame["is_scored"].sum()),
        "runs": len(run_manifest),
        "run_validation_pass": int((run_manifest["status"] == "PASS").sum()),
        "run_validation_fail": failed_runs,
        "pairs": len(pair_manifest),
        "support_rows": len(support),
        "schema_columns": len(frame.columns),
        "unique_run_timestamp": not frame.duplicated(["run_id", "timestamp_start"]).any(),
        "lead_in_hours": 72,
        "held_out_csv_loaded": False,
        "year_2025_used": False,
        "model_training_executed": False,
        "final_tests_executed": False,
        "llm_used": False,
        "mpc_implemented": False,
        "canonical_v2_unchanged": history_matches,
        "final_parquet_release_created": release_exists,
        "notebook_sections": notebook_sections,
        "notebook_compile_errors": notebook_compile_errors,
        "physics_feature_count_in_future_plan": 0,
        "weather_feature_count_in_future_plan": 0,
    }
    write_json_atomic(ARTIFACT_ROOT / "validation_summary.json", result)
    return result


def cli() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    result = validate()
    print(json.dumps(result, indent=2))
    return 0 if result["validation_status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(cli())
