"""Standalone validator for the frozen Targeted Intervention V2 release."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from action_conditioned_data_contract_v2 import (
    ASSIGNED_PLAN_COLUMNS,
    PROVENANCE_COLUMNS,
    REALIZED_DUTY_COLUMNS,
    REALIZED_ON_SECONDS_COLUMNS,
    REQUIRED_COLUMNS,
    cast_contract_dtypes,
    validate_contract_frame,
)


ROOT = Path(__file__).resolve().parent
DEFAULT_RELEASE_ROOT = ROOT / "dataset_release" / "targeted_intervention_v2"
EXPECTED_FILES = (
    "01_train.parquet",
    "02_validation.parquet",
    "03_all.parquet",
    "04_all.csv",
    "05_README.md",
    "06_DATA_DICTIONARY.md",
    "07_DATASET_MANIFEST.json",
    "08_SHA256SUMS.txt",
)
TRAIN_IDS = {
    "pa1_full_002",
    "pa1_full_004",
    "pa1_full_018",
    "pa1_full_021",
}
VALIDATION_IDS = {
    "pa1_full_003",
    "pa1_full_005",
    "pa1_v2_replacement_002",
    "pa1_v2_replacement_005",
}
HELDOUT_IDS = {
    "pa1_full_000_baseline",
    "pa1_full_001",
    "pa1_v2_replacement_003",
    "pa1_v2_replacement_008",
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _logical_equal(left: pd.DataFrame, right: pd.DataFrame) -> bool:
    if list(left.columns) != list(right.columns) or len(left) != len(right):
        return False
    for column in left.columns:
        if pd.api.types.is_numeric_dtype(left[column]) and pd.api.types.is_numeric_dtype(
            right[column]
        ):
            if not np.allclose(
                left[column].to_numpy(dtype=float),
                right[column].to_numpy(dtype=float),
                atol=1e-12,
                rtol=0.0,
                equal_nan=False,
            ):
                return False
        elif not np.array_equal(
            left[column].astype(str).to_numpy(), right[column].astype(str).to_numpy()
        ):
            return False
    return True


def validate_release(release_root: Path = DEFAULT_RELEASE_ROOT) -> dict[str, Any]:
    failures: list[str] = []
    observed = sorted(path.name for path in release_root.iterdir()) if release_root.is_dir() else []
    if observed != sorted(EXPECTED_FILES):
        failures.append(f"release root must contain exactly eight expected files: {observed}")
        return {"status": "FAIL", "failures": failures, "release_root": str(release_root)}

    sums: dict[str, str] = {}
    for line in (release_root / "08_SHA256SUMS.txt").read_text(encoding="ascii").splitlines():
        parts = line.split("  ", 1)
        if len(parts) != 2:
            failures.append(f"invalid SHA256SUMS line: {line}")
            continue
        sums[parts[1]] = parts[0]
    if set(sums) != set(EXPECTED_FILES[:-1]):
        failures.append("SHA256SUMS must cover exactly the first seven files")
    for name, expected in sums.items():
        if sha256_file(release_root / name) != expected:
            failures.append(f"release hash mismatch: {name}")

    manifest = json.loads(
        (release_root / "07_DATASET_MANIFEST.json").read_text(encoding="utf-8")
    )
    train = pd.read_parquet(release_root / "01_train.parquet")
    validation = pd.read_parquet(release_root / "02_validation.parquet")
    all_parquet = pd.read_parquet(release_root / "03_all.parquet")
    all_csv = pd.read_csv(release_root / "04_all.csv", low_memory=False)

    if not _logical_equal(all_parquet, all_csv):
        failures.append("all.parquet and all.csv are not logically identical")
    union = pd.concat([train, validation], ignore_index=True)
    if not _logical_equal(union, all_parquet):
        failures.append("TRAIN union VALIDATION does not equal ALL")
    if list(all_parquet.columns) != list(REQUIRED_COLUMNS):
        failures.append("release column order differs from Action-Conditioned Contract V2")
    contract = validate_contract_frame(cast_contract_dtypes(all_parquet.loc[:, REQUIRED_COLUMNS]))
    if not contract.passed:
        failures.extend(f"contract: {item}" for item in contract.errors)
    if all_parquet.duplicated(["run_id", "timestamp_start"]).any():
        failures.append("duplicate release row key")
    if set(train["split"].unique()) != {"TRAIN"} or set(train["scenario_id"].unique()) != TRAIN_IDS:
        failures.append("TRAIN release membership mismatch")
    if set(validation["split"].unique()) != {"VALIDATION"} or set(
        validation["scenario_id"].unique()
    ) != VALIDATION_IDS:
        failures.append("VALIDATION release membership mismatch")
    if set(train["run_id"]) & set(validation["run_id"]):
        failures.append("TRAIN and VALIDATION run membership overlap")
    if set(all_parquet["scenario_id"]) & HELDOUT_IDS:
        failures.append("held-out trajectory entered release")
    timestamps = pd.to_datetime(all_parquet["timestamp_start"], errors="coerce")
    if timestamps.isna().any() or (timestamps.dt.year == 2025).any():
        failures.append("year 2025 or invalid timestamp entered release")

    for run_id, group in all_parquet.groupby("run_id", sort=False):
        ordered = group.sort_values("timestamp_start")
        if len(ordered) != 120:
            failures.append(f"run does not contain 120 persisted rows: {run_id}")
            continue
        if ordered["is_scored"].tolist() != [0] * 72 + [1] * 48:
            failures.append(f"run lifecycle markers differ from 72/48: {run_id}")
        run_times = pd.to_datetime(ordered["timestamp_start"])
        if not (run_times.diff().dropna() == pd.Timedelta(hours=1)).all():
            failures.append(f"run timestamps are not contiguous: {run_id}")

    count_checks = {
        "run_count": all_parquet["run_id"].nunique(),
        "persisted_row_count": len(all_parquet),
        "scored_row_count": int(all_parquet["is_scored"].sum()),
        "train_row_count": len(train),
        "validation_row_count": len(validation),
    }
    for field, actual in count_checks.items():
        if int(manifest.get(field, -1)) != actual:
            failures.append(f"manifest count mismatch: {field}")
    if manifest.get("status") != "READY_FOR_ACTION_CONDITIONED_MODELING":
        failures.append("release manifest readiness status is not final")
    if manifest.get("dataset_type") != "PHYSICS_INFORMED_SYNTHETIC":
        failures.append("synthetic dataset disclosure missing")
    if manifest.get("claim_level") != "LEVEL_3":
        failures.append("claim level must remain LEVEL_3")
    if manifest.get("heldout_included") is not False or manifest.get("year_2025_used") is not False:
        failures.append("embargo flags are invalid")
    roles = manifest.get("feature_roles", {})
    for column in ASSIGNED_PLAN_COLUMNS:
        if roles.get(column, {}).get("role") != "ASSIGNED_ACTION":
            failures.append(f"assigned action role missing: {column}")
    for column in (*REALIZED_ON_SECONDS_COLUMNS, *REALIZED_DUTY_COLUMNS):
        if "FORBIDDEN_AS_FUTURE" not in roles.get(column, {}).get("model_use", ""):
            failures.append(f"realized exposure future-use prohibition missing: {column}")
    for column in PROVENANCE_COLUMNS:
        if roles.get(column, {}).get("role") != "PROVENANCE_METADATA":
            failures.append(f"provenance role missing: {column}")

    dictionary = (release_root / "06_DATA_DICTIONARY.md").read_text(encoding="utf-8")
    missing_dictionary = [column for column in REQUIRED_COLUMNS if f"`{column}`" not in dictionary]
    if missing_dictionary:
        failures.append(f"data dictionary omits columns: {missing_dictionary}")
    readme = (release_root / "05_README.md").read_text(encoding="utf-8")
    if "PHYSICS_INFORMED_SYNTHETIC" not in readme or "không phải" not in readme.lower():
        failures.append("README synthetic/non-measured disclosure is incomplete")

    return {
        "validator_version": "targeted_v2_release_validator_v1.0",
        "status": "PASS" if not failures else "FAIL",
        "failures": failures,
        "release_root": str(release_root),
        "file_count": len(observed),
        "run_count": all_parquet["run_id"].nunique(),
        "row_count": len(all_parquet),
        "scored_row_count": int(all_parquet["is_scored"].sum()),
        "heldout_included": False,
        "year_2025_used": False,
    }


def cli() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release_root", nargs="?", type=Path, default=DEFAULT_RELEASE_ROOT)
    args = parser.parse_args()
    result = validate_release(args.release_root.resolve())
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(cli())
