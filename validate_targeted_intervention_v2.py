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
    load_config,
    snapshot_immutable_history,
)


NOTEBOOK = ROOT / "notebooks" / "07A_targeted_intervention_dataset_v2.ipynb"
CONCEPTS = ROOT / "notebooks" / "07A_targeted_intervention_dataset_v2_CONCEPTS.md"
REPORT = ROOT / "TARGETED_INTERVENTION_V2_REPORT.md"


def validate() -> dict[str, Any]:
    failures: list[str] = []
    config = load_config()
    physics_warmup_hours = int(config["physics_warmup_hours"])
    persisted_lead_in_hours = int(config["persisted_lead_in_hours"])
    scored_hours = int(config["scored_hours"])
    maximum_model_lookback_hours = int(config["maximum_model_lookback_hours"])
    discarded_warmup_hours = physics_warmup_hours - persisted_lead_in_hours
    full_stage = config["full"]
    expected_pairs = (
        int(full_stage["scenarios_total"])
        * int(full_stage["windows_per_split"])
        * len(full_stage["schedule_ids"])
    )
    expected_runs = expected_pairs * 2
    pilot_path = ARTIFACT_ROOT / "pilot" / "summary.json"
    full_path = ARTIFACT_ROOT / "full" / "summary.json"
    pilot = json.loads(pilot_path.read_text(encoding="utf-8"))
    full = json.loads(full_path.read_text(encoding="utf-8"))
    if pilot.get("status") != "PILOT_PASS":
        failures.append("pilot status is not PILOT_PASS")
    allowed_dataset_statuses = {
        "READY_FOR_ACTION_CONDITIONED_MODELING",
        "MORE_TARGETED_DATA_REQUIRED",
        "REVIEW_REQUIRED",
    }
    if full.get("status") not in allowed_dataset_statuses:
        failures.append(f"unsupported full dataset status: {full.get('status')}")

    run_manifest = pd.read_csv(ARTIFACT_ROOT / "full" / "run_manifest.csv")
    pair_manifest = pd.read_csv(ARTIFACT_ROOT / "full" / "pair_manifest.csv")
    support = pd.read_csv(ARTIFACT_ROOT / "full" / "actuator_support_metrics.csv")
    if len(run_manifest) != expected_runs:
        failures.append(f"expected {expected_runs} runs, found {len(run_manifest)}")
    if len(pair_manifest) != expected_pairs or not (pair_manifest["status"] == "PASS").all():
        failures.append("pair manifest is incomplete or contains failures")
    support_pass = len(support) == 6 and (support["status"] == "PASS").all()
    if len(support) != 6:
        failures.append("actuator/split support manifest is incomplete")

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
    expected_rows = expected_runs * (persisted_lead_in_hours + scored_hours)
    expected_scored_rows = expected_runs * scored_hours
    if len(frame) != expected_rows or int(frame["is_scored"].sum()) != expected_scored_rows:
        failures.append("persisted total/scored row count mismatch")
    run_sizes = frame.groupby("run_id")["is_scored"].agg(["size", "sum"])
    if not (
        (run_sizes["size"] == persisted_lead_in_hours + scored_hours)
        & (run_sizes["sum"] == scored_hours)
    ).all():
        failures.append(
            f"self-contained {persisted_lead_in_hours}h lead-in + {scored_hours}h scored invariant failed"
        )
    required_lifecycle_columns = {
        "physics_warmup_hours",
        "discarded_warmup_hours",
        "persisted_lead_in_hours",
    }
    if not required_lifecycle_columns.issubset(run_manifest.columns):
        failures.append("run manifest lacks warm-up/persistence lifecycle columns")
    else:
        lifecycle_ok = (
            (run_manifest["physics_warmup_hours"] == physics_warmup_hours)
            & (run_manifest["discarded_warmup_hours"] == discarded_warmup_hours)
            & (run_manifest["persisted_lead_in_hours"] == persisted_lead_in_hours)
        ).all()
        if not lifecycle_ok:
            failures.append("run manifest warm-up/persistence lifecycle mismatch")
    if persisted_lead_in_hours < maximum_model_lookback_hours:
        failures.append("persisted lead-in does not contain the configured lookback")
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
    failed_runs = int((run_manifest["status"] != "PASS").sum())
    failed_pairs = int((pair_manifest["status"] != "PASS").sum())
    readiness_blockers: list[str] = []
    if failed_runs:
        readiness_blockers.append(f"run_validation_fail={failed_runs}")
    if failed_pairs:
        readiness_blockers.append(f"pair_validation_fail={failed_pairs}")
    if not support_pass:
        for row in support.loc[support["status"] != "PASS"].to_dict(orient="records"):
            readiness_blockers.append(
                f"support:{row['split']}:{row['actuator']}:{row['failed_checks']}"
            )
    if full.get("contract_status") != "PASS":
        readiness_blockers.append("contract")
    if full.get("temporal_validation", {}).get("status") != "PASS":
        readiness_blockers.append("temporal")
    selection_bias_unresolved = (
        str(config["historical_seasonal_preflight_selection_bias_risk"]) == "HIGH"
        and not bool(
            config["seasonal_preflight_independent_domain_qualification_established"]
        )
    )
    if selection_bias_unresolved:
        readiness_blockers.append(
            "HISTORICAL_SEASONAL_PREFLIGHT_SELECTION_BIAS_UNRESOLVED"
        )
    if full.get("HISTORICAL_SEASONAL_PREFLIGHT_SELECTION_BIAS_RISK") != "HIGH":
        failures.append("full summary does not preserve historical selection-bias risk")
    if full.get("physics_warmup_hours") != physics_warmup_hours:
        failures.append("full summary physics warm-up mismatch")
    if full.get("persisted_lead_in_hours") != persisted_lead_in_hours:
        failures.append("full summary persisted lead-in mismatch")
    if full.get("warmup_only_rows_in_ml_accounting") != 0:
        failures.append("warm-up-only rows entered ML accounting")
    if full.get("simulator_state_reset_at_persistence_boundary") is not False:
        failures.append("simulator state reset at persistence boundary")
    if full.get("status") == "READY_FOR_ACTION_CONDITIONED_MODELING" and readiness_blockers:
        failures.append("ready status conflicts with scientific readiness blockers")
    if full.get("status") == "MORE_TARGETED_DATA_REQUIRED" and not readiness_blockers:
        failures.append("blocked status has no persisted scientific readiness blocker")
    if selection_bias_unresolved and full.get("status") != "REVIEW_REQUIRED":
        failures.append("unresolved seasonal-preflight selection bias requires REVIEW_REQUIRED")

    required_release_names = {
        "train.parquet",
        "validation.parquet",
        "all.parquet",
        "README.md",
        "DATA_DICTIONARY.md",
        "DATASET_MANIFEST.json",
        "SHA256SUMS.txt",
    }
    missing_release = sorted(
        name for name in required_release_names if not (RELEASE_ROOT / name).is_file()
    )
    release_exists = not missing_release
    present_release = sorted(
        name for name in required_release_names if (RELEASE_ROOT / name).is_file()
    )
    if full.get("status") == "READY_FOR_ACTION_CONDITIONED_MODELING" and missing_release:
        failures.append(f"release is incomplete: {missing_release}")
    if full.get("status") != "READY_FOR_ACTION_CONDITIONED_MODELING" and present_release:
        failures.append(f"blocked corpus has release files: {present_release}")
    if release_exists:
        release_manifest = json.loads(
            (RELEASE_ROOT / "DATASET_MANIFEST.json").read_text(encoding="utf-8")
        )
        expected_labels = {
            "DATA_TYPE": "PHYSICS_INFORMED_SYNTHETIC",
            "WEATHER_FORCING": "HISTORICAL_NHA_TRANG_2018_2025",
            "SENSOR_OBSERVATION_MODEL": "NOT_APPLIED",
        }
        for key, value in expected_labels.items():
            if release_manifest.get(key) != value:
                failures.append(f"release manifest label mismatch: {key}")
        for relative_name, expected_hash in release_manifest.get("files", {}).items():
            release_file = ROOT / relative_name
            if not release_file.is_file() or sha256_file(release_file) != expected_hash:
                failures.append(f"release manifest hash mismatch: {relative_name}")
        checksum_lines = (
            RELEASE_ROOT / "SHA256SUMS.txt"
        ).read_text(encoding="ascii").splitlines()
        for line in checksum_lines:
            expected_hash, name = line.split("  ", 1)
            release_file = RELEASE_ROOT / name
            if not release_file.is_file() or sha256_file(release_file) != expected_hash:
                failures.append(f"release checksum mismatch: {name}")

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
        "support_status": "PASS" if support_pass else "FAIL",
        "readiness_blockers": readiness_blockers,
        "schema_columns": len(frame.columns),
        "unique_run_timestamp": not frame.duplicated(["run_id", "timestamp_start"]).any(),
        "physics_warmup_hours": physics_warmup_hours,
        "discarded_warmup_hours": discarded_warmup_hours,
        "persisted_lead_in_hours": persisted_lead_in_hours,
        "maximum_model_lookback_hours": maximum_model_lookback_hours,
        "warmup_only_rows_in_ml_accounting": 0,
        "simulator_state_reset_at_persistence_boundary": False,
        "HISTORICAL_SEASONAL_PREFLIGHT_SELECTION_BIAS_RISK": "HIGH",
        "SEASONAL_PREFLIGHT_INDEPENDENT_DOMAIN_QUALIFICATION_ESTABLISHED": not selection_bias_unresolved,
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
