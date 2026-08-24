"""Freeze B7 inputs and build the exact eight-file Targeted V2 release.

This module is a serialization tool.  It deliberately imports no simulator,
physics, controller, or dataset-generation module.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
from typing import Any, Iterable, Mapping

import numpy as np
import pandas as pd
import pyarrow
import yaml

from action_conditioned_data_contract_v2 import REQUIRED_COLUMNS
from targeted_v2_release_contract import (
    ASSIGNED_ACTION_COLUMNS,
    AUDIT_ONLY_COLUMNS,
    B6_ATTACHED_COLUMNS,
    BOOL_COLUMNS,
    CANONICAL_SORT_ORDER,
    COLUMN_ORDER,
    EXPECTED_PACKAGE_FILES,
    FLOAT64_COLUMNS,
    HISTORICAL_EXPOSURE_COLUMNS,
    HISTORICAL_STATE_FEATURE_COLUMNS,
    INT8_COLUMNS,
    LIMITED_FIDELITY_COLUMNS,
    PRIMARY_KEY,
    RELEASE_NAME,
    RELEASE_VERSION,
    SCHEMA_CONTRACT_VERSION,
    SCORING_METADATA_COLUMNS,
    SOURCE_COLUMNS,
    STRING_COLUMNS,
    TARGET_COLUMNS,
    schema_contract,
)


ROOT = Path(__file__).resolve().parent
B3_OUTPUT_ROOT = ROOT / "outputs" / "targeted_intervention_v2" / "b3_full_candidate"
B3_ARTIFACT_ROOT = ROOT / "artifacts" / "targeted_intervention_v2" / "b3_full_candidate"
B6_ROOT = ROOT / "artifacts" / "targeted_intervention_v2" / "b6_rh_semantics_activation"
B7_ROOT = ROOT / "artifacts" / "targeted_intervention_v2" / "b7_final_release"
SCHEMA_CONTRACT_PATH = B7_ROOT / "schema_contract.json"
INPUT_FREEZE_PATH = B7_ROOT / "input_freeze_manifest.json"
BUILD_AUDIT_PATH = B7_ROOT / "release_build_audit.json"
STAGING_ROOT = B7_ROOT / "package_staging"
RELEASE_ROOT = ROOT / RELEASE_NAME

ALL_TRANSITIONS_PATH = B3_OUTPUT_ROOT / "all_transitions.csv"
ROW_ANNOTATION_PATH = B6_ROOT / "row_fidelity_annotations.csv"
RUN_ANNOTATION_PATH = B6_ROOT / "run_fidelity_annotations.csv"
PAIR_ANNOTATION_PATH = B6_ROOT / "pair_fidelity_annotations.csv"
B6_FINAL_AUDIT_PATH = B6_ROOT / "b6_final_readiness_audit.json"
B6_INPUT_EVIDENCE_PATH = B6_ROOT / "input_evidence_manifest.json"
MEMBERSHIP_PATH = ROOT / "artifacts" / "targeted_intervention_v2" / "approved_scenario_membership_v2.json"
ACTIVATION_PATH = ROOT / "artifacts" / "targeted_intervention_v2" / "membership_activation_v2.json"
PARAMETER_UNIVERSE_PATH = ROOT / "final_approved_parameter_sets_v2.csv"
ACTIVE_CONFIG_PATH = ROOT / "targeted_intervention_v2.yaml"

EXPECTED_SOURCE_COUNTS = {
    "run_count": 168,
    "pair_count": 144,
    "persisted_row_count": 20_160,
    "scored_row_count": 8_064,
}

ANNOTATION_DUPLICATE_COLUMNS = (
    "run_id",
    "timestamp_start",
    "timestamp_end",
    "is_scored",
    "split",
    "scenario_id",
    "window_id",
    "declared_intervention",
    "schedule_id",
)


class ReleaseBuildError(RuntimeError):
    """Fail-closed packaging error."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json_hash(value: Any) -> str:
    encoded = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ReleaseBuildError(f"Missing required JSON: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def atomic_write_text(path: Path, text: str, *, encoding: str = "utf-8") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.b7.tmp")
    if temporary.exists():
        raise ReleaseBuildError(f"Stale temporary file: {temporary}")
    with temporary.open("x", encoding=encoding, newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


def atomic_write_json(path: Path, value: Any) -> None:
    atomic_write_text(path, json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def git_rev_parse(revision: str) -> str:
    completed = subprocess.run(
        ["git", "rev-parse", revision],
        cwd=ROOT,
        capture_output=True,
        check=True,
        text=True,
    )
    return completed.stdout.strip()


def relative(path: Path) -> str:
    return path.resolve().relative_to(ROOT.resolve()).as_posix()


def file_record(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ReleaseBuildError(f"Missing frozen input: {path}")
    return {
        "path": relative(path),
        "size": path.stat().st_size,
        "sha256": sha256_file(path),
    }


def _source_dtype_map() -> dict[str, str]:
    mapping: dict[str, str] = {}
    mapping.update({column: "string" for column in STRING_COLUMNS if column in SOURCE_COLUMNS})
    mapping.update({column: "int8" for column in INT8_COLUMNS})
    mapping.update({column: "float64" for column in FLOAT64_COLUMNS})
    return mapping


def _annotation_dtype_map() -> dict[str, str]:
    mapping = {
        "run_id": "string",
        "timestamp_start": "string",
        "timestamp_end": "string",
        "is_scored": "int8",
        "split": "string",
        "scenario_id": "string",
        "window_id": "string",
        "declared_intervention": "string",
        "schedule_id": "string",
        "training_ineligibility_reason": "string",
    }
    mapping.update({column: "bool" for column in BOOL_COLUMNS})
    return mapping


def read_source() -> pd.DataFrame:
    frame = pd.read_csv(
        ALL_TRANSITIONS_PATH,
        dtype=_source_dtype_map(),
        low_memory=False,
        float_precision="round_trip",
    )
    if tuple(frame.columns) != SOURCE_COLUMNS:
        raise ReleaseBuildError("Frozen B3 source columns/order differ from predeclared contract")
    return frame


def read_annotations() -> pd.DataFrame:
    frame = pd.read_csv(
        ROW_ANNOTATION_PATH,
        dtype=_annotation_dtype_map(),
        low_memory=False,
        float_precision="round_trip",
    )
    expected = (*ANNOTATION_DUPLICATE_COLUMNS, *B6_ATTACHED_COLUMNS)
    if tuple(frame.columns) != expected:
        raise ReleaseBuildError("B6 row annotation schema differs from predeclared join contract")
    return frame


def _dtype_name(series: pd.Series) -> str:
    if pd.api.types.is_string_dtype(series.dtype):
        return "string"
    if str(series.dtype) == "boolean":
        return "bool"
    return str(series.dtype)


def assert_frame_dtypes(frame: pd.DataFrame, contract: Mapping[str, Any]) -> None:
    expected = {item["name"]: item["dtype"] for item in contract["columns"]}
    actual = {column: _dtype_name(frame[column]) for column in frame.columns}
    if actual != expected:
        raise ReleaseBuildError(f"Canonical dtype mismatch: expected={expected}, actual={actual}")


def assert_b6_checkpoint() -> dict[str, Any]:
    audit = load_json(B6_FINAL_AUDIT_PATH)
    exact = {
        "dataset_status": "READY_FOR_ACTION_CONDITIONED_MODELING",
        "scientific_dataset_ready": True,
        "release_authorized": True,
        "release_package_created": False,
        "hard_readiness_gate_pass": 32,
        "hard_readiness_gate_fail": 0,
        "hard_readiness_gate_pending": 0,
        "run_count": 168,
        "pair_count": 144,
        "persisted_row_count": 20_160,
        "scored_row_count": 8_064,
        "hard_valid_run_count": 168,
        "training_eligible_run_count": 168,
        "training_eligible_scored_row_count": 8_064,
        "rh_saturated_target_count": 23,
        "rh_warning_run_count": 8,
        "rh_persistent_warning_run_count": 3,
        "target_degeneracy_risk": "MEDIUM",
        "dataset_claim_level": "LEVEL_3",
        "dataset_type": "PHYSICS_INFORMED_SYNTHETIC",
        "heldout_loaded": False,
        "year_2025_used": False,
        "simulation_executed": False,
        "dataset_regenerated": False,
    }
    mismatches = {
        key: {"expected": value, "actual": audit.get(key)}
        for key, value in exact.items()
        if audit.get(key) != value
    }
    if mismatches:
        raise ReleaseBuildError(f"B6 authorization checkpoint mismatch: {mismatches}")
    historical = audit.get("historical_b3_readiness", {})
    if historical != {
        "fail": 1,
        "failed_gate": "EVERY_REQUIRED_RUN_PHYSICS_PASS",
        "pass": 26,
        "rewritten": False,
        "total": 27,
    }:
        raise ReleaseBuildError("Historical B3 26/27 checkpoint was changed")
    return audit


def _verify_b3_inventory(evidence: Mapping[str, Any]) -> list[dict[str, Any]]:
    inventory = evidence.get("b3_raw_corpus_inventory", {})
    entries = inventory.get("files", [])
    if inventory.get("file_count") != 505 or len(entries) != 505:
        raise ReleaseBuildError("B6 frozen B3 inventory is not exactly 505 files")
    verified: list[dict[str, Any]] = []
    for locked in entries:
        path = ROOT / locked["path"]
        current = file_record(path)
        if current != locked:
            raise ReleaseBuildError(f"Frozen B3 inventory mismatch: {locked['path']}")
        verified.append(current)
    return verified


def _source_schema_record(frame: pd.DataFrame) -> dict[str, Any]:
    columns = [{"name": name, "dtype": _dtype_name(frame[name])} for name in frame.columns]
    return {
        "column_count": len(columns),
        "columns": columns,
        "fingerprint": canonical_json_hash(columns),
    }


def _required_freeze_files() -> tuple[Path, ...]:
    return (
        ALL_TRANSITIONS_PATH,
        B3_ARTIFACT_ROOT / "run_manifest.csv",
        B3_ARTIFACT_ROOT / "pair_manifest.csv",
        B3_ARTIFACT_ROOT / "full_candidate_summary.json",
        B3_ARTIFACT_ROOT / "final_readiness_audit.json",
        B3_ARTIFACT_ROOT / "feature_role_audit.json",
        B3_ARTIFACT_ROOT / "pre_run_freeze_manifest.json",
        MEMBERSHIP_PATH,
        ACTIVATION_PATH,
        ACTIVE_CONFIG_PATH,
        PARAMETER_UNIVERSE_PATH,
        ROW_ANNOTATION_PATH,
        RUN_ANNOTATION_PATH,
        PAIR_ANNOTATION_PATH,
        B6_ROOT / "rh_readiness_semantics_v2.json",
        B6_ROOT / "limited_fidelity_summary.json",
        B6_ROOT / "b6_readiness_gates.json",
        B6_FINAL_AUDIT_PATH,
        B6_INPUT_EVIDENCE_PATH,
        ROOT / "ACTION_CONDITIONED_DATA_CONTRACT_V2.md",
        ROOT / "TARGETED_INTERVENTION_V2_RELEASE_CONTRACT.md",
        ROOT / "targeted_v2_release_contract.py",
        SCHEMA_CONTRACT_PATH,
    )


def freeze_inputs() -> dict[str, Any]:
    if INPUT_FREEZE_PATH.exists():
        raise ReleaseBuildError(f"Input freeze already exists: {INPUT_FREEZE_PATH}")
    if RELEASE_ROOT.exists() or STAGING_ROOT.exists() or BUILD_AUDIT_PATH.exists():
        raise ReleaseBuildError("Release/staging/build audit already exists before input freeze")

    b6 = assert_b6_checkpoint()
    expected_schema = schema_contract()
    persisted_schema = load_json(SCHEMA_CONTRACT_PATH)
    if persisted_schema != expected_schema:
        raise ReleaseBuildError("Persisted B7 schema contract differs from predeclared code")
    if tuple(REQUIRED_COLUMNS) != SOURCE_COLUMNS:
        raise ReleaseBuildError("Action-Conditioned Python contract differs from B7 source schema")

    b6_evidence = load_json(B6_INPUT_EVIDENCE_PATH)
    raw_inventory = _verify_b3_inventory(b6_evidence)
    transition_inventory = [
        item
        for item in raw_inventory
        if item["path"].endswith("all_transitions.csv")
        or "/transitions/" in item["path"]
    ]
    if len(transition_inventory) != 169:
        raise ReleaseBuildError("Expected one aggregate plus 168 per-run transitions")

    source = read_source()
    source_schema = _source_schema_record(source)
    membership = load_json(MEMBERSHIP_PATH)
    activation = load_json(ACTIVATION_PATH)
    config = yaml.safe_load(ACTIVE_CONFIG_PATH.read_text(encoding="utf-8"))
    active_split = config["active_scenario_membership"]["scenario_ids_by_split"]
    if active_split["TRAIN"] != membership["train_ids"] or active_split[
        "VALIDATION"
    ] != membership["validation_ids"]:
        raise ReleaseBuildError("Active split differs from approved membership")
    if activation.get("status") != "ACTIVE_LOCKED_07C_B2":
        raise ReleaseBuildError("Approved membership is not locked active")
    if len(pd.read_csv(PARAMETER_UNIVERSE_PATH)) != 24:
        raise ReleaseBuildError("Approved parameter universe is not 24 records")

    run_manifest = pd.read_csv(B3_ARTIFACT_ROOT / "run_manifest.csv")
    pair_manifest = pd.read_csv(B3_ARTIFACT_ROOT / "pair_manifest.csv")
    counts = {
        "run_count": int(source["run_id"].nunique()),
        "pair_count": int(len(pair_manifest)),
        "persisted_row_count": int(len(source)),
        "scored_row_count": int(source["is_scored"].sum()),
        "run_manifest_count": int(len(run_manifest)),
        "parameter_universe_count": 24,
    }
    for name, expected in EXPECTED_SOURCE_COUNTS.items():
        if counts[name] != expected:
            raise ReleaseBuildError(f"Frozen source count mismatch: {name}={counts[name]}")
    if counts["run_manifest_count"] != counts["run_count"]:
        raise ReleaseBuildError("Run manifest count differs from transition run count")

    frozen_files = [file_record(path) for path in _required_freeze_files()]
    manifest = {
        "freeze_manifest_version": "targeted_v2_b7_input_freeze_v1.0",
        "milestone": "07C-B7",
        "created_at_utc": utc_now(),
        "source_git_commits": {
            "b3_audit": b6["source_b3_commit"],
            "b6_semantics": b6["semantics_commit"],
            "b6_release_authorization": git_rev_parse("ab013e1"),
            "b7_release_contract": git_rev_parse("HEAD"),
        },
        "git_head_at_freeze": git_rev_parse("HEAD"),
        "source_counts": counts,
        "source_schema": source_schema,
        "release_schema_contract_version": SCHEMA_CONTRACT_VERSION,
        "release_schema_fingerprint": persisted_schema["schema_fingerprint"],
        "release_schema_contract_sha256": sha256_file(SCHEMA_CONTRACT_PATH),
        "b3_locked_raw_inventory_sha256": b6_evidence["b3_raw_corpus_inventory"][
            "inventory_sha256"
        ],
        "b3_verified_raw_inventory": {
            "file_count": len(raw_inventory),
            "canonical_b7_inventory_sha256": canonical_json_hash(raw_inventory),
            "files": raw_inventory,
        },
        "b3_verified_transition_inventory": {
            "file_count": len(transition_inventory),
            "canonical_b7_inventory_sha256": canonical_json_hash(transition_inventory),
            "files": transition_inventory,
        },
        "frozen_files": frozen_files,
        "approved_membership": {
            "approved_scenario_ids": membership["approved_scenario_ids"],
            "train_ids": membership["train_ids"],
            "validation_ids": membership["validation_ids"],
            "rule_version": membership["rule_version"],
            "rule_hash": membership["rule_hash"],
            "upstream_provenance_status": membership["upstream_provenance_status"],
        },
        "source_checkpoint": {
            "dataset_status": b6["dataset_status"],
            "scientific_dataset_ready": b6["scientific_dataset_ready"],
            "release_authorized": b6["release_authorized"],
            "release_package_created": b6["release_package_created"],
            "b6_hard_gates": "32_PASS_0_FAIL",
            "historical_b3_gates": "26_PASS_1_FAIL_UNCHANGED",
        },
        "heldout_loaded": False,
        "year_2025_used": False,
        "simulation_executed": False,
        "dataset_regenerated": False,
        "scientific_values_modified": False,
        "inputs_immutable_after_freeze": True,
    }
    atomic_write_json(INPUT_FREEZE_PATH, manifest)
    return manifest


def verify_freeze() -> dict[str, Any]:
    freeze = load_json(INPUT_FREEZE_PATH)
    if freeze.get("inputs_immutable_after_freeze") is not True:
        raise ReleaseBuildError("B7 input freeze is not marked immutable")
    if freeze.get("release_schema_fingerprint") != schema_contract()["schema_fingerprint"]:
        raise ReleaseBuildError("Release schema fingerprint changed after freeze")
    if sha256_file(SCHEMA_CONTRACT_PATH) != freeze["release_schema_contract_sha256"]:
        raise ReleaseBuildError("Schema contract bytes changed after freeze")
    for item in freeze["frozen_files"]:
        if file_record(ROOT / item["path"]) != item:
            raise ReleaseBuildError(f"Frozen source changed after freeze: {item['path']}")
    raw = freeze["b3_verified_raw_inventory"]
    if len(raw["files"]) != 505 or canonical_json_hash(raw["files"]) != raw[
        "canonical_b7_inventory_sha256"
    ]:
        raise ReleaseBuildError("Stored raw inventory is internally inconsistent")
    for item in raw["files"]:
        if file_record(ROOT / item["path"]) != item:
            raise ReleaseBuildError(f"B3 raw corpus changed after freeze: {item['path']}")
    assert_b6_checkpoint()
    return freeze


def _series_exact(left: pd.Series, right: pd.Series) -> bool:
    if len(left) != len(right):
        return False
    if pd.api.types.is_float_dtype(left.dtype) or pd.api.types.is_float_dtype(right.dtype):
        return np.array_equal(
            left.to_numpy(dtype=np.float64), right.to_numpy(dtype=np.float64)
        )
    if pd.api.types.is_bool_dtype(left.dtype) or pd.api.types.is_bool_dtype(right.dtype):
        return np.array_equal(left.to_numpy(dtype=bool), right.to_numpy(dtype=bool))
    if pd.api.types.is_integer_dtype(left.dtype) or pd.api.types.is_integer_dtype(right.dtype):
        return np.array_equal(left.to_numpy(dtype=np.int64), right.to_numpy(dtype=np.int64))
    return np.array_equal(left.astype("string").to_numpy(), right.astype("string").to_numpy())


def join_annotations(source: pd.DataFrame, annotations: pd.DataFrame) -> pd.DataFrame:
    if source.duplicated(list(PRIMARY_KEY)).any() or annotations.duplicated(
        list(PRIMARY_KEY)
    ).any():
        raise ReleaseBuildError("Duplicate primary key blocks one-to-one annotation join")
    source_indexed = source.set_index(list(PRIMARY_KEY)).sort_index()
    annotations_indexed = annotations.set_index(list(PRIMARY_KEY)).sort_index()
    if not source_indexed.index.equals(annotations_indexed.index):
        raise ReleaseBuildError("B6 annotation key coverage differs from B3 transitions")
    for column in ANNOTATION_DUPLICATE_COLUMNS:
        if column in PRIMARY_KEY:
            continue
        if not _series_exact(source_indexed[column], annotations_indexed[column]):
            raise ReleaseBuildError(f"B6 duplicate annotation field disagrees: {column}")
    result = source_indexed.copy()
    for column in B6_ATTACHED_COLUMNS:
        result[column] = annotations_indexed[column]
    result = result.reset_index().loc[:, COLUMN_ORDER]
    result = result.sort_values(list(CANONICAL_SORT_ORDER), kind="mergesort").reset_index(
        drop=True
    )
    return result


def validate_release_frame(
    frame: pd.DataFrame, contract: Mapping[str, Any], membership: Mapping[str, Any]
) -> dict[str, Any]:
    if tuple(frame.columns) != COLUMN_ORDER:
        raise ReleaseBuildError("Release frame column order differs from predeclaration")
    assert_frame_dtypes(frame, contract)
    if frame.isna().any().any():
        raise ReleaseBuildError("Release frame contains null values")
    if frame.duplicated(list(PRIMARY_KEY)).any():
        raise ReleaseBuildError("Release primary key is not unique")
    if len(frame) != EXPECTED_SOURCE_COUNTS["persisted_row_count"]:
        raise ReleaseBuildError("Release row count differs from frozen source")
    if frame["run_id"].nunique() != EXPECTED_SOURCE_COUNTS["run_count"]:
        raise ReleaseBuildError("Release run count differs from frozen source")
    if int(frame["is_scored"].sum()) != EXPECTED_SOURCE_COUNTS["scored_row_count"]:
        raise ReleaseBuildError("Release scored count differs from frozen source")
    if list(frame.index) != list(
        frame.sort_values(list(CANONICAL_SORT_ORDER), kind="mergesort").index
    ):
        raise ReleaseBuildError("Release frame is not in canonical order")

    expected_split_ids = {
        "TRAIN": set(membership["train_ids"]),
        "VALIDATION": set(membership["validation_ids"]),
    }
    for split, expected_ids in expected_split_ids.items():
        observed_ids = set(frame.loc[frame["split"] == split, "scenario_id"])
        if observed_ids != expected_ids:
            raise ReleaseBuildError(f"{split} scenario membership differs from lock")
    if set(frame["split"]) != {"TRAIN", "VALIDATION"}:
        raise ReleaseBuildError("Unexpected release split label")
    train_runs = set(frame.loc[frame["split"] == "TRAIN", "run_id"])
    validation_runs = set(frame.loc[frame["split"] == "VALIDATION", "run_id"])
    if train_runs & validation_runs:
        raise ReleaseBuildError("TRAIN and VALIDATION run IDs overlap")
    if set(frame["scenario_id"]) & set(membership["heldout_ids"]):
        raise ReleaseBuildError("Held-out scenario entered release")

    timestamps = pd.to_datetime(frame["timestamp_start"], errors="coerce")
    ends = pd.to_datetime(frame["timestamp_end"], errors="coerce")
    if timestamps.isna().any() or ends.isna().any():
        raise ReleaseBuildError("Unparseable timestamp in release")
    if (timestamps.dt.year == 2025).any() or (ends.dt.year == 2025).any():
        raise ReleaseBuildError("Year 2025 entered release")
    if not ((ends - timestamps) == pd.Timedelta(hours=1)).all():
        raise ReleaseBuildError("Transition interval differs from one hour")

    for run_id, group in frame.groupby("run_id", sort=False):
        if len(group) != 120 or group["is_scored"].tolist() != [0] * 72 + [1] * 48:
            raise ReleaseBuildError(f"Run lifecycle is not 72+48: {run_id}")
        run_times = pd.to_datetime(group["timestamp_start"])
        if not (run_times.diff().dropna() == pd.Timedelta(hours=1)).all():
            raise ReleaseBuildError(f"Run timestamps are not contiguous: {run_id}")

    semantic_warning = (frame["is_scored"] == 1) & (
        frame["air_humidity_end"] >= 100.0 - 1e-9
    )
    for column in LIMITED_FIDELITY_COLUMNS:
        if not np.array_equal(semantic_warning.to_numpy(), frame[column].to_numpy()):
            raise ReleaseBuildError(f"Warning annotation disagrees with semantics: {column}")
    warning_runs = frame.loc[semantic_warning, "run_id"].nunique()
    warning_rows = int(semantic_warning.sum())
    fractions = frame.groupby("run_id", sort=False).apply(
        lambda group: float(group["rh_target_at_saturation_cap"].sum())
        / float(group["is_scored"].sum()),
        include_groups=False,
    )
    persistent_runs = int((fractions > 0.05).sum())
    if (warning_rows, warning_runs, persistent_runs) != (23, 8, 3):
        raise ReleaseBuildError(
            "B6 warning checkpoint changed: "
            f"rows={warning_rows}, runs={warning_runs}, persistent={persistent_runs}"
        )
    if frame["default_model_feature"].any():
        raise ReleaseBuildError("B6 annotations unexpectedly enabled as model features")
    if not frame["hard_scientific_validity_pass"].all() or not frame[
        "required_pair_integrity_pass"
    ].all():
        raise ReleaseBuildError("A released row is not hard-valid/pair-valid")
    if int(frame["training_target_eligible"].sum()) != 8_064:
        raise ReleaseBuildError("Training-target eligibility count differs from B6")

    return {
        "rows": len(frame),
        "runs": int(frame["run_id"].nunique()),
        "scored_rows": int(frame["is_scored"].sum()),
        "warning_rows": warning_rows,
        "warning_runs": int(warning_runs),
        "persistent_warning_runs": persistent_runs,
        "years": sorted(int(year) for year in timestamps.dt.year.unique()),
    }


def _yes_no(value: bool) -> str:
    return "YES" if value else "NO"


def render_data_dictionary(contract: Mapping[str, Any]) -> str:
    lines = [
        "# Từ điển dữ liệu Targeted Intervention Dataset V2",
        "",
        "Mỗi cột có đúng một feature role. `Model feature = YES` chỉ xuất hiện",
        "trong explicit whitelist của baseline Action-Conditioned LSTM V2.",
        "",
        "| Exact name | Dtype | Unit | Role | Source | Temporal boundary | Model feature? | Target? | Future-known at forecast origin? | Scoring-only? | Limited-fidelity metadata? | Nullable? | Description |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for item in contract["columns"]:
        description = item["description"].replace("|", "/")
        lines.append(
            f"| `{item['name']}` | `{item['dtype']}` | `{item['unit']}` | "
            f"`{item['role']}` | `{item['source']}` | `{item['temporal_boundary']}` | "
            f"{_yes_no(item['model_feature'])} | {_yes_no(item['target'])} | "
            f"{_yes_no(item['future_known_at_forecast_origin'])} | "
            f"{_yes_no(item['scoring_only'])} | "
            f"{_yes_no(item['limited_fidelity_metadata'])} | "
            f"{_yes_no(item['nullable'])} | {description} |"
        )
    lines.extend(
        [
            "",
            "## Whitelist cho Milestone 08",
            "",
            "- Historical state: " + ", ".join(f"`{x}`" for x in HISTORICAL_STATE_FEATURE_COLUMNS) + ".",
            "- Assigned future action: " + ", ".join(f"`{x}`" for x in ASSIGNED_ACTION_COLUMNS) + ".",
            "- Targets: " + ", ".join(f"`{x}`" for x in TARGET_COLUMNS) + ".",
            "- Warning/provenance/audit/realized exposure: không phải model feature mặc định.",
            "",
        ]
    )
    return "\n".join(lines)


def render_readme(
    counts: Mapping[str, Any], membership: Mapping[str, Any], schema_fingerprint: str
) -> str:
    train_ids = ", ".join(f"`{item}`" for item in membership["train_ids"])
    validation_ids = ", ".join(f"`{item}`" for item in membership["validation_ids"])
    return f"""# Targeted Intervention Dataset V2

Đây là bộ dữ liệu tổng hợp dựa trên mô hình vật lý
(`PHYSICS_INFORMED_SYNTHETIC`) từ reduced greenhouse physics simulator, dùng
historical Nha Trang weather forcing. Đây **không phải** measured greenhouse
sensor dataset và không phải tám năm trạng thái cảm biến nhà kính đo trực tiếp.

## Claim và provenance

Release `{RELEASE_NAME}` version `{RELEASE_VERSION}` giữ claim `LEVEL_3` cho
action-conditioned environment forecasting `+1h/+3h` trong selected PA1
simulator domain. Scientific corpus là frozen B3; readiness dùng B6 RH Readiness
Semantics V2. Scenario membership được chọn độc lập để phủ parameter space
trong legacy approved synthetic design universe.

- TRAIN: {train_ids}
- VALIDATION: {validation_ids}
- Held-out trajectories: embargoed và không nằm trong package.
- Năm 2025: không dùng.
- Không có real-greenhouse validation.

Upstream parameter-universe bias vẫn `HIGH`: 24 design points không phải mẫu
ngẫu nhiên hoặc đại diện thống kê cho greenhouse thực. Independent 8 selection
không xóa limitation upstream này.

## Package và accounting

- Runs / matched pairs: {counts['run_count']} / {counts['pair_count']}
- Persisted / scored transitions: {counts['persisted_row_count']:,} / {counts['scored_row_count']:,}
- TRAIN rows / scored: {counts['train_row_count']:,} / {counts['train_scored_row_count']:,}
- VALIDATION rows / scored: {counts['validation_row_count']:,} / {counts['validation_scored_row_count']:,}
- Schema columns / fingerprint: {counts['column_count']} / `{schema_fingerprint}`

`01_train.parquet`, `02_validation.parquet`, `03_all.parquet` và `04_all.csv`
chứa transition corpus. CSV là semantic mirror exact sau dtype-safe round-trip
của ALL Parquet. Release không chứa sliding windows, tensors, scaler, model,
notebook hoặc training log.

## Temporal semantics

```text
S_t^- + U_t^assigned -> S_(t+1)^-
```

`S_t^-` là năm observation ngay trước command. `U_t^assigned` là action plan
được gán và biết trước interval `[t,t+1h)`. `S_(t+1)^-` là observation ở next
pre-command boundary. Realized exposure chỉ biết sau interval và chỉ dùng làm
historical/audit evidence, không phải future-known action.

Mỗi run giữ 72 lead-in rows (`is_scored=0`) liền kề trước 48 scored rows
(`is_scored=1`). Lead-in là causal history hợp lệ, không phải invalid data, và
giữ `LOOKBACK=24` tự chứa. Release không chứa precomputed windows; Milestone 08
phải tự tạo windows trong từng run cho horizons `+1h` và `+3h`.

## Feature contract

Baseline model phải dùng whitelist trong `07_DATASET_MANIFEST.json`:

- historical state: năm exact `*_start` fields;
- assigned future action: ba exact `assigned_*_duty_fraction` fields;
- targets: năm exact `*_end` fields.

Realized duty/on-seconds, provenance, scoring, audit và warning flags không phải
model feature mặc định. Không dùng kiểu “mọi cột trừ target”.

## Limited-fidelity warning

Có 23/8.064 scored RH targets tại saturation cap, thuộc 8 runs, 8 matched pairs,
4 scenarios và 3 windows; 3 runs có persistent warning `>5%`. Target degeneracy
risk là `MEDIUM`. Tuy vậy, 168/168 runs hard-valid và 144/144 pairs PASS. Không
row nào bị drop vì RH warning.

Các field `rh_target_at_saturation_cap`, `humidity_target_limited_fidelity` và
`near_saturation_domain_warning` là `LIMITED_FIDELITY_METADATA`, luôn
`DEFAULT_MODEL_FEATURE=false`. Warning không phải numerical failure. RH target
gốc được giữ, không impute, jitter, unclip hoặc reconstruct.

## Limitations bắt buộc

- Claim chỉ là `LEVEL_3` / `PHYSICS_INFORMED_SYNTHETIC`.
- Upstream parameter-universe bias và historical selection bias vẫn `HIGH`.
- Pump/action envelope là simulator prior, chưa hardware calibrated.
- Near-saturation humidity fidelity là `LIMITED`; 23 RH labels tại cap có
  partial information loss.
- Condensation model là `ADEQUATE_WITH_LIMITATION`, không chứng minh exact
  hardware condensation duration.
- Dataset không phải physically accurate ground truth cho mọi greenhouse,
  không phải fully validated digital twin và không chứng minh autonomous-control
  safety.
- Không có sensor observation/noise, lag, bias, drift hoặc quantization model.
- Không có real greenhouse validation; held-out tiếp tục embargoed; 2025 unused.
"""


def _file_metadata(
    frame: pd.DataFrame, split_coverage: list[str], fingerprint: str
) -> dict[str, Any]:
    return {
        "row_count": int(len(frame)),
        "column_count": int(len(frame.columns)),
        "schema_fingerprint": fingerprint,
        "split_coverage": split_coverage,
    }


def build_manifest(
    frame: pd.DataFrame,
    train: pd.DataFrame,
    validation: pd.DataFrame,
    freeze: Mapping[str, Any],
    membership: Mapping[str, Any],
    b6: Mapping[str, Any],
    contract: Mapping[str, Any],
) -> dict[str, Any]:
    specs = contract["columns"]
    column_dtypes = {item["name"]: item["dtype"] for item in specs}
    column_roles = {item["name"]: item["role"] for item in specs}
    column_units = {item["name"]: item["unit"] for item in specs}
    fingerprint = contract["schema_fingerprint"]
    return {
        "release_name": RELEASE_NAME,
        "release_version": RELEASE_VERSION,
        "dataset_family": "TARGETED_INTERVENTION_V2",
        "claim_level": "LEVEL_3",
        "dataset_type": "PHYSICS_INFORMED_SYNTHETIC",
        "intended_use": "ACTION_CONDITIONED_ENVIRONMENT_FORECASTING",
        "selected_domain": "SELECTED_PA1_SIMULATOR_DOMAIN",
        "source_weather_forcing": "HISTORICAL_NHA_TRANG_WEATHER_FORCING",
        "source_weather_years_used": [2019, 2022, 2024],
        "source_b3_commit": b6["source_b3_commit"],
        "source_b6_commit": git_rev_parse("ab013e1"),
        "source_freeze_manifest_hash": sha256_file(INPUT_FREEZE_PATH),
        "data_contract_version": "action_conditioned_v2.0",
        "rh_readiness_semantics_version": b6["semantics_version"],
        "limited_fidelity_schema_version": "limited_fidelity_flag_schema_v2.0",
        "schema_contract_version": SCHEMA_CONTRACT_VERSION,
        "run_count": int(frame["run_id"].nunique()),
        "pair_count": int(b6["pair_count"]),
        "persisted_row_count": int(len(frame)),
        "scored_row_count": int(frame["is_scored"].sum()),
        "train_run_count": int(train["run_id"].nunique()),
        "validation_run_count": int(validation["run_id"].nunique()),
        "train_row_count": int(len(train)),
        "validation_row_count": int(len(validation)),
        "train_scored_row_count": int(train["is_scored"].sum()),
        "validation_scored_row_count": int(validation["is_scored"].sum()),
        "train_scenario_ids": membership["train_ids"],
        "validation_scenario_ids": membership["validation_ids"],
        "scenario_selection_rule_version": membership["rule_version"],
        "scenario_selection_rule_hash": membership["rule_hash"],
        "primary_key": list(PRIMARY_KEY),
        "canonical_sort_order": list(CANONICAL_SORT_ORDER),
        "column_order": list(COLUMN_ORDER),
        "column_dtypes": column_dtypes,
        "column_roles": column_roles,
        "column_units": column_units,
        "schema_fingerprint": fingerprint,
        "historical_state_feature_columns": contract[
            "historical_state_feature_columns"
        ],
        "assigned_action_columns": contract["assigned_action_columns"],
        "target_columns": contract["target_columns"],
        "historical_exposure_columns": contract["historical_exposure_columns"],
        "scoring_metadata_columns": contract["scoring_metadata_columns"],
        "audit_only_columns": contract["audit_only_columns"],
        "provenance_columns": contract["provenance_columns"],
        "limited_fidelity_columns": contract["limited_fidelity_columns"],
        "never_model_feature_columns": contract["never_model_feature_columns"],
        "default_model_feature_policy": "EXPLICIT_WHITELIST_ONLY",
        "lookback_intended_hours": 24,
        "forecast_horizons_hours": [1, 3],
        "physics_warmup_hours": 504,
        "discarded_warmup_hours": 432,
        "lead_in_rows_per_run": 72,
        "scored_rows_per_run": 48,
        "rh_guard_value": 0.05,
        "rh_guard_role": "SIMULATOR_DOMAIN_WARNING",
        "rh_saturated_target_count": int(b6["rh_saturated_target_count"]),
        "rh_warning_run_count": int(b6["rh_warning_run_count"]),
        "rh_warning_pair_count": int(b6["limited_fidelity_pair_count"]),
        "rh_persistent_warning_run_count": int(
            b6["rh_persistent_warning_run_count"]
        ),
        "target_degeneracy_risk": b6["target_degeneracy_risk"],
        "scientific_dataset_ready": True,
        "release_authorized": True,
        "release_package_created": True,
        "release_validation_required": True,
        "status": "READY_FOR_ACTION_CONDITIONED_MODELING",
        "heldout_included": False,
        "year_2025_included": False,
        "simulation_executed_in_release": False,
        "dataset_regenerated_in_release": False,
        "scientific_values_modified": False,
        "files": {
            "01_train.parquet": _file_metadata(train, ["TRAIN"], fingerprint),
            "02_validation.parquet": _file_metadata(
                validation, ["VALIDATION"], fingerprint
            ),
            "03_all.parquet": _file_metadata(
                frame, ["TRAIN", "VALIDATION"], fingerprint
            ),
            "04_all.csv": _file_metadata(
                frame, ["TRAIN", "VALIDATION"], fingerprint
            ),
        },
        "writer_library_versions": {
            "python": platform.python_version(),
            "pandas": pd.__version__,
            "numpy": np.__version__,
            "pyarrow": pyarrow.__version__,
            "parquet_engine": "pyarrow",
            "csv_float_format": "%.17g",
        },
        "limitations": [
            "LEVEL_3 PHYSICS_INFORMED_SYNTHETIC claim within selected PA1 simulator domain only",
            "upstream parameter-universe bias remains HIGH",
            "24 design points are not statistically representative samples of real greenhouses",
            "pump and other action envelopes are simulator priors, not fully hardware calibrated",
            "near-saturation humidity fidelity is LIMITED",
            "condensation model is ADEQUATE_WITH_LIMITATION",
            "23 saturated RH targets retain partial information loss; degeneracy risk MEDIUM",
            "warning, provenance, scoring, realized exposure and audit fields are not default model features",
            "no sensor observation model and no real-greenhouse validation",
            "held-out trajectories remain embargoed and year 2025 is unused",
        ],
        "freeze_git_head": freeze["git_head_at_freeze"],
    }


def _write_parquet(path: Path, frame: pd.DataFrame) -> None:
    frame.to_parquet(
        path,
        engine="pyarrow",
        index=False,
        compression="snappy",
    )


def _write_csv(path: Path, frame: pd.DataFrame) -> None:
    frame.to_csv(
        path,
        index=False,
        encoding="utf-8",
        lineterminator="\n",
        float_format="%.17g",
    )


def _semantic_csv_parquet_equal(parquet_path: Path, csv_path: Path) -> bool:
    parquet_frame = pd.read_parquet(parquet_path, engine="pyarrow")
    csv_frame = pd.read_csv(
        csv_path,
        dtype={
            **{column: "string" for column in STRING_COLUMNS},
            **{column: "int8" for column in INT8_COLUMNS},
            **{column: "bool" for column in BOOL_COLUMNS},
            **{column: "float64" for column in FLOAT64_COLUMNS},
        },
        float_precision="round_trip",
        low_memory=False,
    )
    if tuple(parquet_frame.columns) != tuple(csv_frame.columns) or len(
        parquet_frame
    ) != len(csv_frame):
        return False
    return all(
        _series_exact(parquet_frame[column], csv_frame[column])
        for column in parquet_frame.columns
    )


def _internal_package_checks(staging: Path, frame: pd.DataFrame) -> dict[str, Any]:
    observed = sorted(path.name for path in staging.iterdir())
    if observed != sorted(EXPECTED_PACKAGE_FILES):
        raise ReleaseBuildError(f"Staging package is not exact eight files: {observed}")
    sums: dict[str, str] = {}
    for line in (staging / "08_SHA256SUMS.txt").read_text(encoding="ascii").splitlines():
        digest, name = line.split("  ", 1)
        sums[name] = digest
    if set(sums) != set(EXPECTED_PACKAGE_FILES[:-1]):
        raise ReleaseBuildError("Checksum file does not cover exactly 01-07")
    for name, digest in sums.items():
        if sha256_file(staging / name) != digest:
            raise ReleaseBuildError(f"Staging checksum mismatch: {name}")
    train = pd.read_parquet(staging / "01_train.parquet", engine="pyarrow")
    validation = pd.read_parquet(staging / "02_validation.parquet", engine="pyarrow")
    all_parquet = pd.read_parquet(staging / "03_all.parquet", engine="pyarrow")
    if len(train) + len(validation) != len(all_parquet) or len(all_parquet) != len(frame):
        raise ReleaseBuildError("Staging split/all row accounting mismatch")
    if set(train["run_id"]) & set(validation["run_id"]):
        raise ReleaseBuildError("Staging TRAIN/VALIDATION overlap")
    if not _semantic_csv_parquet_equal(
        staging / "03_all.parquet", staging / "04_all.csv"
    ):
        raise ReleaseBuildError("Staging CSV/Parquet exact round-trip failed")
    return {
        "package_structure": "PASS",
        "checksum_validation": "PASS",
        "split_union": "PASS",
        "csv_parquet_exact_round_trip": "PASS",
    }


def build_release() -> dict[str, Any]:
    if RELEASE_ROOT.exists():
        raise ReleaseBuildError(f"Final release already exists; refusing overwrite: {RELEASE_ROOT}")
    if STAGING_ROOT.exists():
        raise ReleaseBuildError(f"Staging already exists; refusing overwrite: {STAGING_ROOT}")
    if BUILD_AUDIT_PATH.exists():
        raise ReleaseBuildError(f"Build audit already exists; refusing overwrite: {BUILD_AUDIT_PATH}")

    freeze = verify_freeze()
    b6 = assert_b6_checkpoint()
    contract = load_json(SCHEMA_CONTRACT_PATH)
    membership = load_json(MEMBERSHIP_PATH)
    source = read_source()
    annotations = read_annotations()
    release = join_annotations(source, annotations)
    frame_validation = validate_release_frame(release, contract, membership)

    train = release.loc[release["split"] == "TRAIN"].reset_index(drop=True)
    validation = release.loc[release["split"] == "VALIDATION"].reset_index(drop=True)
    counts = {
        "run_count": int(release["run_id"].nunique()),
        "pair_count": int(b6["pair_count"]),
        "persisted_row_count": int(len(release)),
        "scored_row_count": int(release["is_scored"].sum()),
        "train_row_count": int(len(train)),
        "validation_row_count": int(len(validation)),
        "train_scored_row_count": int(train["is_scored"].sum()),
        "validation_scored_row_count": int(validation["is_scored"].sum()),
        "column_count": int(len(COLUMN_ORDER)),
    }

    STAGING_ROOT.mkdir(parents=True, exist_ok=False)
    try:
        _write_parquet(STAGING_ROOT / "01_train.parquet", train)
        _write_parquet(STAGING_ROOT / "02_validation.parquet", validation)
        _write_parquet(STAGING_ROOT / "03_all.parquet", release)
        _write_csv(STAGING_ROOT / "04_all.csv", release)
        atomic_write_text(
            STAGING_ROOT / "05_README.md",
            render_readme(counts, membership, contract["schema_fingerprint"]),
        )
        atomic_write_text(
            STAGING_ROOT / "06_DATA_DICTIONARY.md", render_data_dictionary(contract)
        )
        manifest = build_manifest(
            release, train, validation, freeze, membership, b6, contract
        )
        atomic_write_json(STAGING_ROOT / "07_DATASET_MANIFEST.json", manifest)
        sums = "".join(
            f"{sha256_file(STAGING_ROOT / name)}  {name}\n"
            for name in EXPECTED_PACKAGE_FILES[:-1]
        )
        atomic_write_text(
            STAGING_ROOT / "08_SHA256SUMS.txt", sums, encoding="ascii"
        )
        internal = _internal_package_checks(STAGING_ROOT, release)
        package_hashes = {
            name: sha256_file(STAGING_ROOT / name)
            for name in EXPECTED_PACKAGE_FILES
        }
        STAGING_ROOT.replace(RELEASE_ROOT)
    except Exception:
        # A failed staging build is not a scientific artifact.  Remove only the
        # exact, verified B7 staging path; never touch final or source roots.
        if STAGING_ROOT.exists() and STAGING_ROOT.resolve().parent == B7_ROOT.resolve():
            shutil.rmtree(STAGING_ROOT)
        raise

    build_audit = {
        "build_audit_version": "targeted_v2_b7_release_build_v1.0",
        "milestone": "07C-B7",
        "created_at_utc": utc_now(),
        "release_name": RELEASE_NAME,
        "release_version": RELEASE_VERSION,
        "package_path": relative(RELEASE_ROOT),
        "package_file_count": 8,
        "source_freeze_manifest_hash": sha256_file(INPUT_FREEZE_PATH),
        "schema_fingerprint": contract["schema_fingerprint"],
        "counts": counts,
        "frame_validation": frame_validation,
        "annotation_join": {
            "relationship": "1:1",
            "covered_rows": len(release),
            "missing_rows": 0,
            "attached_columns": list(B6_ATTACHED_COLUMNS),
            "pair_annotations_flattened": False,
        },
        "internal_pre_release_checks": internal,
        "package_hashes": package_hashes,
        "package_promoted": True,
        "independent_release_validation": "PENDING",
        "heldout_included": False,
        "year_2025_included": False,
        "simulation_executed": False,
        "dataset_regenerated": False,
        "scientific_values_modified": False,
        "status": "PACKAGE_BUILT_PENDING_INDEPENDENT_VALIDATION",
    }
    atomic_write_json(BUILD_AUDIT_PATH, build_audit)
    return build_audit


def cli() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--freeze-inputs", action="store_true")
    action.add_argument("--verify-freeze", action="store_true")
    action.add_argument("--build", action="store_true")
    args = parser.parse_args()
    if args.freeze_inputs:
        result = freeze_inputs()
    elif args.verify_freeze:
        result = verify_freeze()
    else:
        result = build_release()
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())
