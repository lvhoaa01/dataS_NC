"""Validate Notebook 06 and persisted targeted-intervention V1 artifacts."""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
import re
from typing import Any

import nbformat

import targeted_intervention_generation as targeted


ROOT = Path(__file__).resolve().parent
NOTEBOOK_PATH = ROOT / "notebooks" / "06_targeted_actuator_intervention_dataset.ipynb"
CONCEPTS_PATH = (
    ROOT / "notebooks" / "06_targeted_actuator_intervention_dataset_CONCEPTS.md"
)
DEFAULT_ARTIFACT_ROOT = ROOT / "outputs" / "targeted_intervention_v1"
EXPECTED_SECTION_IDS = tuple(f"{index:02d}" for index in range(21))


def load_and_compile_notebook(path: Path = NOTEBOOK_PATH) -> nbformat.NotebookNode:
    notebook = nbformat.read(path, as_version=4)
    nbformat.validate(notebook)
    for index, cell in enumerate(notebook.cells):
        if cell.cell_type == "code":
            compile(cell.source, f"{path}#cell-{index}", "exec")
    return notebook


def notebook_code_source(notebook: nbformat.NotebookNode) -> str:
    return "\n".join(
        cell.source for cell in notebook.cells if cell.cell_type == "code"
    )


def notebook_section_ids(notebook: nbformat.NotebookNode) -> tuple[str, ...]:
    ordered: list[str] = []
    for cell in notebook.cells:
        section_id = str(cell.metadata.get("section_id", ""))
        if not section_id:
            raise AssertionError("Every Notebook 06 cell needs metadata.section_id")
        if section_id != "bootstrap" and section_id not in ordered:
            ordered.append(section_id)
    return tuple(ordered)


def concepts_section_ids(path: Path = CONCEPTS_PATH) -> tuple[str, ...]:
    return tuple(
        re.findall(
            r"^## Cell (\d{2})\b",
            path.read_text(encoding="utf-8"),
            flags=re.MULTILINE,
        )
    )


def validate_concepts_sync(
    notebook: nbformat.NotebookNode, concepts_path: Path = CONCEPTS_PATH
) -> dict[str, Any]:
    notebook_ids = notebook_section_ids(notebook)
    concepts_ids = concepts_section_ids(concepts_path)
    if notebook_ids != EXPECTED_SECTION_IDS or concepts_ids != notebook_ids:
        raise AssertionError(
            f"Notebook 06/concepts mismatch: notebook={notebook_ids}, concepts={concepts_ids}"
        )
    return {"status": "PASS", "logical_sections": len(notebook_ids)}


def validate_static_protocol(notebook: nbformat.NotebookNode) -> dict[str, Any]:
    source = notebook_code_source(notebook)
    required = (
        "verify_notebook05_full_evidence()",
        "run_pilot(",
        '"shape": "[B,3,3]"',
        '"locked_8_feature_contract_changed": False',
        "MODEL_TRAINING_EXECUTED = False",
        "FINAL_TESTS_EXECUTED = False",
        "LLM_USED = False",
        "MPC_IMPLEMENTED = False",
        '"held_out_csv_loaded": False',
        '"year_2025_used": False',
    )
    missing = [fragment for fragment in required if fragment not in source]
    if missing:
        raise AssertionError(f"Notebook 06 required protocol missing: {missing}")
    forbidden = (
        "import torch",
        "from torch",
        "tensorflow",
        "keras",
        "optimizer.step",
        "loss.backward",
        "model.fit(",
        "openai",
        "chat." + "completions",
        "responses." + "create",
        "anthropic",
        "gemini",
        "transformers",
        "temporal_test_loader",
        "scenario_test_loader",
        "combined_test_loader",
    )
    found = [item for item in forbidden if item.lower() in source.lower()]
    if found:
        raise AssertionError(f"Notebook 06 forbidden implementation found: {found}")
    return {
        "status": "PASS",
        "model_training_paths": 0,
        "llm_api_clients": 0,
        "mpc_optimizers": 0,
        "final_test_loaders": 0,
    }


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def validate_artifacts(root: Path = DEFAULT_ARTIFACT_ROOT) -> dict[str, Any]:
    manifest = _load_json(root / "manifest" / "targeted_intervention_v1_manifest.json")
    runs = _load_json(root / "manifest" / "run_manifest.json")
    pairs = _load_json(root / "manifest" / "pair_validation.json")
    readiness = _load_json(root / "audit" / "targeted_readiness.json")
    failures: list[str] = []
    if manifest.get("status") != "PASS" or manifest.get("execution_scope") != "BOUNDED_PILOT":
        failures.append("pilot manifest is not bounded PASS")
    expected_counts = {
        "runs": 16,
        "pairs": 8,
        "rows": 1152,
        "train_rows": 576,
        "validation_rows": 576,
    }
    for field, expected in expected_counts.items():
        if int(manifest.get(field, -1)) != expected:
            failures.append(f"{field} expected {expected}, found {manifest.get(field)}")
    if len(runs) != 16 or len(pairs) != 8:
        failures.append("run/pair manifest lengths are incorrect")
    if any(item["validation"]["status"] != "PASS" for item in runs):
        failures.append("one or more targeted runs failed validation")
    if any(item["status"] != "PASS" for item in pairs):
        failures.append("one or more targeted pairs failed validation")
    if readiness.get("status") != "READY_FOR_ACTION_CONDITIONED_MODELING":
        failures.append("targeted intervention structural readiness is not READY")
    evidence = manifest.get("notebook_05_evidence", {})
    if evidence.get("NOTEBOOK_05_EXECUTION_VERIFIED") != "YES":
        failures.append("Notebook 05 execution is not verified")
    if evidence.get("NOTEBOOK_05_ARTIFACT_CONSISTENCY") != "PASS":
        failures.append("Notebook 05 artifacts are inconsistent")
    hashes = manifest.get("canonical_hashes_before_after", {})
    if hashes.get("status") != "PASS" or hashes.get("before") != hashes.get("after"):
        failures.append("canonical V2 hashes changed")
    if manifest.get("held_out_csv_loaded") or manifest.get("held_out_paths_resolved"):
        failures.append("held-out data was resolved or loaded")
    if any(datetime_year(item["score_start"]) == 2025 for item in manifest["windows"]):
        failures.append("2025 was used")

    row_count = 0
    grow_on_rows = 0
    for item in runs:
        path = ROOT / item["data_file"]
        if targeted.sha256_file(path) != item["data_sha256"]:
            failures.append(f"data hash mismatch: {item['intervention_id']}")
            continue
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if tuple(reader.fieldnames or ()) != targeted.TARGETED_COLUMNS:
                failures.append(f"schema mismatch: {item['intervention_id']}")
            rows = list(reader)
        if len(rows) != 72:
            failures.append(f"row count mismatch: {item['intervention_id']}")
        row_count += len(rows)
        for row in rows:
            for name in targeted.SENSORS + targeted.EXPOSURE_SECONDS + targeted.DUTY_FRACTIONS:
                if not math.isfinite(float(row[name])):
                    failures.append(f"non-finite {name}: {item['intervention_id']}")
            for name in targeted.EXPOSURE_SECONDS:
                if not 0.0 <= float(row[name]) <= 3600.0:
                    failures.append(f"exposure bound failure: {name}")
            for name in targeted.DUTY_FRACTIONS:
                if not 0.0 <= float(row[name]) <= 1.0:
                    failures.append(f"duty bound failure: {name}")
            grow_on_rows += int(float(row["grow_light_on_seconds"]) > 0.0)
    if row_count != 1152 or grow_on_rows != 80:
        failures.append(
            f"targeted row/support mismatch: rows={row_count}, grow_on={grow_on_rows}"
        )
    return {
        "status": "PASS" if not failures else "FAIL",
        "failures": sorted(set(failures)),
        "runs": len(runs),
        "pairs": len(pairs),
        "rows": row_count,
        "grow_light_on_rows": grow_on_rows,
        "readiness": readiness.get("status"),
        "canonical_v2_unchanged": hashes.get("before") == hashes.get("after"),
    }


def datetime_year(value: str) -> int:
    return int(str(value)[:4])


def validate_all(root: Path = DEFAULT_ARTIFACT_ROOT) -> dict[str, Any]:
    notebook = load_and_compile_notebook()
    concepts = validate_concepts_sync(notebook)
    static = validate_static_protocol(notebook)
    artifacts = validate_artifacts(root)
    status = "PASS" if artifacts["status"] == "PASS" else "FAIL"
    return {
        "status": status,
        "notebook_json": "PASS",
        "code_cell_compile": "PASS",
        "physical_cells": len(notebook.cells),
        "code_cells": sum(cell.cell_type == "code" for cell in notebook.cells),
        "concepts": concepts,
        "static_protocol": static,
        "artifacts": artifacts,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact-root", type=Path, default=DEFAULT_ARTIFACT_ROOT)
    args = parser.parse_args()
    result = validate_all(args.artifact_root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
