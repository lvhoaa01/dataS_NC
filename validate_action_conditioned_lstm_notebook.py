"""Validate Notebook 07 and Milestone 07 artifacts without retraining."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import joblib
import nbformat
import numpy as np
import pandas as pd
import torch

import action_conditioned_lstm_v1 as experiment


ROOT = Path(__file__).resolve().parent
NOTEBOOK_PATH = ROOT / "notebooks" / "07_action_conditioned_lstm.ipynb"
CONCEPTS_PATH = ROOT / "notebooks" / "07_action_conditioned_lstm_CONCEPTS.md"
REPORT_PATH = ROOT / "ACTION_CONDITIONED_LSTM_V1_REPORT.md"
EXPECTED_SECTIONS = tuple(f"{index:02d}" for index in range(21))


class ValidationError(RuntimeError):
    """Raised when a persisted Milestone 07 invariant fails."""


def load_and_compile_notebook(path: Path = NOTEBOOK_PATH) -> nbformat.NotebookNode:
    notebook = nbformat.read(path, as_version=4)
    nbformat.validate(notebook)
    for cell in notebook.cells:
        if cell.cell_type == "code":
            compile(cell.source, f"{path.name}:{cell.metadata.get('section_id')}", "exec")
    return notebook


def notebook_code_source(notebook: nbformat.NotebookNode) -> str:
    return "\n\n".join(
        cell.source for cell in notebook.cells if cell.cell_type == "code"
    )


def validate_notebook_structure(
    notebook: nbformat.NotebookNode,
) -> dict[str, Any]:
    code_cells = [cell for cell in notebook.cells if cell.cell_type == "code"]
    markdown_cells = [cell for cell in notebook.cells if cell.cell_type == "markdown"]
    section_ids = tuple(
        cell.metadata.get("section_id")
        for cell in code_cells
        if cell.metadata.get("section_id") != "bootstrap"
    )
    if len(notebook.cells) != 44 or len(code_cells) != 22 or len(markdown_cells) != 22:
        raise ValidationError("Notebook 07 cell structure differs from the generator")
    if section_ids != EXPECTED_SECTIONS:
        raise ValidationError(f"Notebook 07 sections differ: {section_ids}")
    source = notebook_code_source(notebook)
    required_tokens = (
        "ACTION_CONDITIONED_HISTORY_CONTRACT_V1",
        "deterministic_toy_alignment_test",
        "horizon_isolation_test",
        "temporal_contract_contradiction.json",
        "BLOCKING_CONTRADICTION",
        "paired_delta_metrics.csv",
        "action_shuffle_metrics.csv",
        "zero_action_metrics.csv",
        "FINAL_TESTS_EXECUTED = False",
        "LLM_USED = False",
        "MPC_IMPLEMENTED = False",
    )
    missing = [token for token in required_tokens if token not in source]
    if missing:
        raise ValidationError(f"Notebook 07 is missing protocol tokens: {missing}")
    return {
        "status": "PASS",
        "cells": len(notebook.cells),
        "code_cells": len(code_cells),
        "sections": len(section_ids),
    }


def validate_concepts_sync(
    notebook: nbformat.NotebookNode,
    concepts_path: Path = CONCEPTS_PATH,
) -> dict[str, Any]:
    concepts = concepts_path.read_text(encoding="utf-8")
    for section in EXPECTED_SECTIONS:
        title = next(
            cell.source.splitlines()[0]
            for cell in notebook.cells
            if cell.cell_type == "markdown"
            and cell.metadata.get("section_id") == section
        )
        if title not in concepts:
            raise ValidationError(f"Concepts document missing: {title}")
    return {"status": "PASS", "logical_sections": len(EXPECTED_SECTIONS)}


def _read_csv(path: Path, required_columns: set[str]) -> pd.DataFrame:
    frame = pd.read_csv(path)
    missing = required_columns.difference(frame.columns)
    if missing or frame.empty:
        raise ValidationError(f"Invalid artifact {path}: missing={sorted(missing)}")
    return frame


def validate_artifacts(
    config_path: Path = experiment.CONFIG_PATH,
) -> dict[str, Any]:
    config = experiment.load_experiment_config(config_path)
    artifact_root = experiment.resolve_path(config["artifact_directory"])
    manifest_path = artifact_root / "manifest.json"
    manifest = experiment.load_json(manifest_path)
    if manifest.get("EXPERIMENT_STATUS") != "PARTIAL":
        raise ValidationError("Experiment manifest must preserve the hard-stop PARTIAL state")
    if manifest.get("MODEL_TRAINING_EXECUTED") is not True:
        raise ValidationError("Training completion flag is false")
    if any(
        manifest.get(name) is not False
        for name in ("FINAL_TESTS_EXECUTED", "LLM_USED", "MPC_IMPLEMENTED")
    ):
        raise ValidationError("Milestone embargo/scope flags failed")
    prior = manifest["prior_checkpoint"]
    if prior["held_out_csv_loaded"] or prior["year_2025_used"]:
        raise ValidationError("Held-out or 2025 data entered the experiment")
    contract = manifest["contract"]
    if contract["name"] != experiment.HISTORY_CONTRACT:
        raise ValidationError("History contract mismatch")
    if contract["history_shape"] != [None, 24, 8]:
        raise ValidationError("History shape mismatch")
    if contract["future_action_shape"] != [None, 3, 3]:
        raise ValidationError("Future action shape mismatch")
    if contract["output_shape"] != [None, 2, 5]:
        raise ValidationError("Output shape mismatch")
    leakage = manifest["leakage_gates"]
    temporal_audit = leakage.get("algebraic_light_temporal_contract", {})
    if temporal_audit.get("status") != "BLOCKING_CONTRADICTION":
        raise ValidationError("Algebraic-light temporal contradiction is not preserved")
    if temporal_audit.get("direct_duty_column_alignment_gate") != "PASS":
        raise ValidationError("Direct duty-column alignment gate regressed")
    if temporal_audit.get("indirect_sensor_mediation_gate") != "FAIL":
        raise ValidationError("Indirect sensor-mediated leakage gate was not blocked")
    if temporal_audit.get(
        "eligible_history_rows_where_u0_is_visible_through_light_t", 0
    ) <= 0:
        raise ValidationError("Indirect U0 exposure evidence is missing")
    if temporal_audit.get(
        "plus_1_targets_requiring_u1_under_persisted_light_semantics", 0
    ) <= 0:
        raise ValidationError("+1 target/U1 contradiction evidence is missing")
    if manifest["completion_flags"].get("scientific_contract_valid") is not False:
        raise ValidationError("Blocked scientific contract is incorrectly marked valid")

    for item in manifest.get("artifacts", []):
        path = experiment.resolve_path(item["path"])
        if not path.is_file() or experiment.sha256_file(path) != item["sha256"]:
            raise ValidationError(f"Artifact hash mismatch: {path}")
    config_copy = experiment.resolve_path(manifest["experiment_config_file"])
    if experiment.sha256_file(config_copy) != manifest["experiment_config_sha256"]:
        raise ValidationError("Experiment config hash mismatch")

    scaler = manifest["preprocessing"]
    if scaler["fit_split"] != "TRAIN_ONLY" or scaler["validation_rows_used_for_fit"] != 0:
        raise ValidationError("Scaler provenance is not TRAIN-only")
    history_scaler = joblib.load(experiment.resolve_path(scaler["history_sensor_scaler"]))
    target_scaler = joblib.load(experiment.resolve_path(scaler["target_scaler"]))
    if history_scaler.n_features_in_ != 5 or target_scaler.n_features_in_ != 5:
        raise ValidationError("Scaler feature count is not five sensors")

    checkpoints = manifest["models"]["checkpoints"]
    if len(checkpoints) != 6:
        raise ValidationError("Expected six checkpoint records")
    identities = {(item["model_name"], item["seed"]) for item in checkpoints}
    expected = {
        (model, seed)
        for model in ("passive", "action_conditioned")
        for seed in (42, 43, 44)
    }
    if identities != expected:
        raise ValidationError("Checkpoint model/seed identities differ")
    for metadata in checkpoints:
        path = experiment.resolve_path(metadata["checkpoint_file"])
        if experiment.sha256_file(path) != metadata["checkpoint_sha256"]:
            raise ValidationError(f"Checkpoint hash mismatch: {path}")
        payload = torch.load(path, map_location="cpu", weights_only=False)
        if payload["metadata"]["fit_split"] != "TRAIN_ONLY":
            raise ValidationError("Checkpoint scaler provenance mismatch")
        if any(not torch.isfinite(value).all() for value in payload["model_state_dict"].values()):
            raise ValidationError(f"Non-finite checkpoint tensor: {path}")

    metric_root = artifact_root / "metrics"
    forecast = _read_csv(
        metric_root / "forecast_metrics.csv",
        {"model", "seed", "horizon_h", "target", "mae", "rmse"},
    )
    subset = _read_csv(
        metric_root / "subset_metrics.csv", {"subset", "target", "mae", "rmse"}
    )
    paired = _read_csv(
        metric_root / "paired_delta_metrics.csv",
        {"model", "seed", "target", "paired_delta_mae", "paired_delta_rmse"},
    )
    shuffle = _read_csv(
        metric_root / "action_shuffle_metrics.csv", {"ablation", "target", "rmse"}
    )
    zero = _read_csv(
        metric_root / "zero_action_metrics.csv", {"ablation", "target", "rmse"}
    )
    for frame, columns in (
        (forecast, ("mae", "rmse")),
        (subset, ("mae", "rmse")),
        (paired, ("paired_delta_mae", "paired_delta_rmse")),
        (shuffle, ("rmse",)),
        (zero, ("rmse",)),
    ):
        if not np.isfinite(frame[list(columns)].to_numpy(float)).all():
            raise ValidationError("A required metric contains NaN/Inf")
    if set(shuffle["ablation"]) != {"correct_action", "shuffled_action"}:
        raise ValidationError("Shuffle ablation is incomplete")
    if set(zero["ablation"]) != {"correct_action", "zero_action"}:
        raise ValidationError("Zero-action ablation is incomplete")
    if manifest["action_signal"]["ACTION_SIGNAL_LEARNING_STATUS"] != "REVIEW_REQUIRED":
        raise ValidationError("Blocked action-signal result must be REVIEW_REQUIRED")
    if manifest["action_signal"].get("readiness_conclusion_available") is not False:
        raise ValidationError("Readiness conclusion must be unavailable after hard stop")
    report = experiment.resolve_path(manifest["scientific_report"])
    if not report.is_file() or experiment.sha256_file(report) != manifest["scientific_report_sha256"]:
        raise ValidationError("Scientific report hash mismatch")
    return {
        "status": "PASS",
        "artifact_files": len(manifest.get("artifacts", [])),
        "checkpoints": len(checkpoints),
        "forecast_metric_rows": len(forecast),
        "subset_metric_rows": len(subset),
        "experiment_status": manifest["EXPERIMENT_STATUS"],
        "temporal_contract_status": temporal_audit["status"],
        "action_signal_learning_status": manifest["action_signal"][
            "ACTION_SIGNAL_LEARNING_STATUS"
        ],
    }


def validate_all() -> dict[str, Any]:
    notebook = load_and_compile_notebook()
    return {
        "status": "PASS",
        "notebook": validate_notebook_structure(notebook),
        "concepts": validate_concepts_sync(notebook),
        "artifacts": validate_artifacts(),
        "retraining_executed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = validate_all()
    print(json.dumps(result, indent=2, sort_keys=True) if args.json else result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
