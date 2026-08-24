"""Independent validator for the final Targeted Intervention V2 release.

The validator reads the package, B7 freeze manifest, frozen B3 transitions and
B6 annotations directly from disk. It does not import or call the B7 builder.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from typing import Any, Iterable, Mapping

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent
DEFAULT_RELEASE_ROOT = ROOT / "TARGETED_INTERVENTION_DATASET_V2"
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

B7_ROOT = ROOT / "artifacts" / "targeted_intervention_v2" / "b7_final_release"
SCHEMA_CONTRACT_PATH = B7_ROOT / "schema_contract.json"
INPUT_FREEZE_PATH = B7_ROOT / "input_freeze_manifest.json"
B3_SOURCE_PATH = (
    ROOT
    / "outputs"
    / "targeted_intervention_v2"
    / "b3_full_candidate"
    / "all_transitions.csv"
)
B3_PAIR_MANIFEST_PATH = (
    ROOT
    / "artifacts"
    / "targeted_intervention_v2"
    / "b3_full_candidate"
    / "pair_manifest.csv"
)
B6_ROOT = ROOT / "artifacts" / "targeted_intervention_v2" / "b6_rh_semantics_activation"
B6_ROW_ANNOTATION_PATH = B6_ROOT / "row_fidelity_annotations.csv"
B6_PAIR_ANNOTATION_PATH = B6_ROOT / "pair_fidelity_annotations.csv"
B6_FINAL_AUDIT_PATH = B6_ROOT / "b6_final_readiness_audit.json"
MEMBERSHIP_PATH = (
    ROOT / "artifacts" / "targeted_intervention_v2" / "approved_scenario_membership_v2.json"
)

GROUP_NAMES = (
    "PACKAGE_STRUCTURE",
    "CHECKSUMS",
    "SCHEMA",
    "ROW_ACCOUNTING",
    "SPLIT_INTEGRITY",
    "SOURCE_VALUE_FREEZE",
    "ANNOTATION_INTEGRITY",
    "TEMPORAL_INTEGRITY",
    "FEATURE_ROLE_SAFETY",
    "WARNING_ACCOUNTING",
    "CLAIM_DOCUMENTATION",
    "NO_HELDOUT",
    "NO_2025",
)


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
    return json.loads(path.read_text(encoding="utf-8"))


def _new_groups() -> dict[str, dict[str, Any]]:
    return {
        name: {"status": "PASS", "failures": [], "evidence": {}}
        for name in GROUP_NAMES
    }


def _fail(groups: dict[str, dict[str, Any]], group: str, message: str) -> None:
    groups[group]["status"] = "FAIL"
    groups[group]["failures"].append(message)


def _dtype_name(series: pd.Series) -> str:
    if pd.api.types.is_string_dtype(series.dtype):
        return "string"
    if str(series.dtype) == "boolean":
        return "bool"
    return str(series.dtype)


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


def _frames_exact(left: pd.DataFrame, right: pd.DataFrame) -> bool:
    return (
        tuple(left.columns) == tuple(right.columns)
        and len(left) == len(right)
        and all(_series_exact(left[column], right[column]) for column in left.columns)
    )


def _read_release_csv(path: Path, dtypes: Mapping[str, str]) -> pd.DataFrame:
    return pd.read_csv(
        path,
        dtype=dict(dtypes),
        float_precision="round_trip",
        low_memory=False,
    )


def _read_frozen_source(
    path: Path, source_columns: Iterable[str], release_dtypes: Mapping[str, str]
) -> pd.DataFrame:
    columns = list(source_columns)
    return pd.read_csv(
        path,
        dtype={column: release_dtypes[column] for column in columns},
        float_precision="round_trip",
        low_memory=False,
    ).loc[:, columns]


def _read_annotations(path: Path, annotation_dtypes: Mapping[str, str]) -> pd.DataFrame:
    return pd.read_csv(
        path,
        dtype={
            "run_id": "string",
            "timestamp_start": "string",
            "timestamp_end": "string",
            "is_scored": "int8",
            "split": "string",
            "scenario_id": "string",
            "window_id": "string",
            "declared_intervention": "string",
            "schedule_id": "string",
            **annotation_dtypes,
        },
        float_precision="round_trip",
        low_memory=False,
    )


def _parse_checksums(path: Path) -> tuple[dict[str, str], list[str]]:
    sums: dict[str, str] = {}
    errors: list[str] = []
    for line in path.read_text(encoding="ascii").splitlines():
        parts = line.split("  ", 1)
        if len(parts) != 2 or len(parts[0]) != 64:
            errors.append(f"Invalid SHA256SUMS line: {line}")
            continue
        digest, name = parts
        if name in sums:
            errors.append(f"Duplicate SHA256SUMS filename: {name}")
        sums[name] = digest
    return sums, errors


def _validate_frozen_inventory(
    freeze: Mapping[str, Any], groups: dict[str, dict[str, Any]]
) -> None:
    for item in freeze.get("frozen_files", []):
        path = ROOT / item["path"]
        if not path.is_file():
            _fail(groups, "SOURCE_VALUE_FREEZE", f"Missing frozen input: {item['path']}")
            continue
        if path.stat().st_size != item["size"] or sha256_file(path) != item["sha256"]:
            _fail(groups, "SOURCE_VALUE_FREEZE", f"Frozen input hash mismatch: {item['path']}")
    inventory = freeze.get("b3_verified_raw_inventory", {})
    files = inventory.get("files", [])
    if len(files) != 505 or canonical_json_hash(files) != inventory.get(
        "canonical_b7_inventory_sha256"
    ):
        _fail(groups, "SOURCE_VALUE_FREEZE", "B3 frozen 505-file inventory is inconsistent")
    for item in files:
        path = ROOT / item["path"]
        if not path.is_file() or path.stat().st_size != item["size"] or sha256_file(
            path
        ) != item["sha256"]:
            _fail(groups, "SOURCE_VALUE_FREEZE", f"B3 raw inventory mismatch: {item['path']}")
    groups["SOURCE_VALUE_FREEZE"]["evidence"].update(
        {
            "frozen_file_count": len(freeze.get("frozen_files", [])),
            "b3_raw_inventory_file_count": len(files),
            "b3_raw_inventory_sha256": freeze.get("b3_locked_raw_inventory_sha256"),
        }
    )


def _dictionary_rows(text: str) -> dict[str, dict[str, str]]:
    rows: dict[str, dict[str, str]] = {}
    for line in text.splitlines():
        if not line.startswith("| `"):
            continue
        fields = [field.strip() for field in line.strip().strip("|").split("|")]
        if len(fields) < 13:
            continue
        name = fields[0].strip("`")
        rows[name] = {
            "dtype": fields[1].strip("`"),
            "unit": fields[2].strip("`"),
            "role": fields[3].strip("`"),
        }
    return rows


def validate_release(
    release_root: Path = DEFAULT_RELEASE_ROOT,
    *,
    focused_tests: Mapping[str, int] | None = None,
    full_regression: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    release_root = release_root.resolve()
    groups = _new_groups()
    observed = sorted(path.name for path in release_root.iterdir()) if release_root.is_dir() else []
    if observed != sorted(EXPECTED_FILES):
        _fail(
            groups,
            "PACKAGE_STRUCTURE",
            f"Package must contain exactly eight expected entries: {observed}",
        )
    elif any(not (release_root / name).is_file() for name in EXPECTED_FILES):
        _fail(groups, "PACKAGE_STRUCTURE", "Every expected package entry must be a regular file")
    groups["PACKAGE_STRUCTURE"]["evidence"] = {
        "file_count": len(observed),
        "observed_files": observed,
        "expected_files": list(EXPECTED_FILES),
    }

    if groups["PACKAGE_STRUCTURE"]["status"] == "FAIL":
        failures = [item for group in groups.values() for item in group["failures"]]
        return {
            "validator_version": "targeted_v2_release_validator_v2.0",
            "status": "FAIL",
            "failures": failures,
            "validation_groups": groups,
            "release_root": str(release_root),
            "file_count": len(observed),
            "release_validated": False,
            "released": False,
        }

    sums, checksum_errors = _parse_checksums(release_root / "08_SHA256SUMS.txt")
    for error in checksum_errors:
        _fail(groups, "CHECKSUMS", error)
    if set(sums) != set(EXPECTED_FILES[:-1]):
        _fail(groups, "CHECKSUMS", "SHA256SUMS must cover exactly files 01-07")
    for name, expected in sums.items():
        if not (release_root / name).is_file() or sha256_file(release_root / name) != expected:
            _fail(groups, "CHECKSUMS", f"Checksum mismatch: {name}")
    groups["CHECKSUMS"]["evidence"] = {
        "hashed_file_count": len(sums),
        "self_hashed": "08_SHA256SUMS.txt" in sums,
    }

    manifest = load_json(release_root / "07_DATASET_MANIFEST.json")
    schema = load_json(SCHEMA_CONTRACT_PATH)
    freeze = load_json(INPUT_FREEZE_PATH)
    membership = load_json(MEMBERSHIP_PATH)
    column_order = manifest.get("column_order", [])
    dtypes = manifest.get("column_dtypes", {})
    roles = manifest.get("column_roles", {})
    units = manifest.get("column_units", {})

    train = pd.read_parquet(release_root / "01_train.parquet", engine="pyarrow")
    validation = pd.read_parquet(release_root / "02_validation.parquet", engine="pyarrow")
    all_parquet = pd.read_parquet(release_root / "03_all.parquet", engine="pyarrow")
    all_csv = _read_release_csv(release_root / "04_all.csv", dtypes)

    fingerprint_payload = [
        {"name": name, "dtype": dtypes[name], "role": roles[name], "unit": units[name]}
        for name in column_order
        if name in dtypes and name in roles and name in units
    ]
    schema_fingerprint = hashlib.sha256(
        json.dumps(
            fingerprint_payload,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    if column_order != schema.get("column_order"):
        _fail(groups, "SCHEMA", "Manifest column order differs from locked schema contract")
    if tuple(all_parquet.columns) != tuple(column_order):
        _fail(groups, "SCHEMA", "ALL Parquet column order differs from manifest")
    if tuple(train.columns) != tuple(column_order) or tuple(validation.columns) != tuple(
        column_order
    ):
        _fail(groups, "SCHEMA", "TRAIN/VALIDATION schema differs from ALL")
    actual_dtypes = {column: _dtype_name(all_parquet[column]) for column in all_parquet.columns}
    if actual_dtypes != dtypes:
        _fail(groups, "SCHEMA", f"Parquet dtypes differ from manifest: {actual_dtypes}")
    if schema_fingerprint != manifest.get("schema_fingerprint") or schema_fingerprint != schema.get(
        "schema_fingerprint"
    ):
        _fail(groups, "SCHEMA", "Schema fingerprint mismatch")
    csv_parquet_equivalent = _frames_exact(all_parquet, all_csv)
    if not csv_parquet_equivalent:
        _fail(groups, "SCHEMA", "ALL CSV is not an exact dtype-safe round-trip of ALL Parquet")
    groups["SCHEMA"]["evidence"] = {
        "column_count": len(column_order),
        "schema_fingerprint": schema_fingerprint,
        "train_validation_all_same_schema": tuple(train.columns)
        == tuple(validation.columns)
        == tuple(all_parquet.columns),
        "csv_parquet_equivalent": csv_parquet_equivalent,
    }

    expected_counts = {
        "run_count": all_parquet["run_id"].nunique(),
        "persisted_row_count": len(all_parquet),
        "scored_row_count": int(all_parquet["is_scored"].sum()),
        "train_run_count": train["run_id"].nunique(),
        "validation_run_count": validation["run_id"].nunique(),
        "train_row_count": len(train),
        "validation_row_count": len(validation),
        "train_scored_row_count": int(train["is_scored"].sum()),
        "validation_scored_row_count": int(validation["is_scored"].sum()),
    }
    for field, actual in expected_counts.items():
        if int(manifest.get(field, -1)) != int(actual):
            _fail(groups, "ROW_ACCOUNTING", f"Manifest count mismatch: {field}")
    if (
        expected_counts["run_count"] != 168
        or expected_counts["persisted_row_count"] != 20_160
        or expected_counts["scored_row_count"] != 8_064
        or len(pd.read_csv(B3_PAIR_MANIFEST_PATH)) != 144
    ):
        _fail(groups, "ROW_ACCOUNTING", "Frozen B3 aggregate accounting mismatch")
    if manifest.get("pair_count") != 144:
        _fail(groups, "ROW_ACCOUNTING", "Pair count must come from 144-row pair manifest")
    if all_parquet.duplicated(manifest.get("primary_key", [])).any():
        _fail(groups, "ROW_ACCOUNTING", "Primary key is not unique")
    groups["ROW_ACCOUNTING"]["evidence"] = {
        **{key: int(value) for key, value in expected_counts.items()},
        "pair_count": 144,
        "primary_key_unique": not all_parquet.duplicated(["run_id", "timestamp_start"]).any(),
    }

    canonical_sort = manifest.get("canonical_sort_order", [])
    union = pd.concat([train, validation], ignore_index=True).sort_values(
        canonical_sort, kind="mergesort"
    ).reset_index(drop=True)
    all_sorted = all_parquet.sort_values(canonical_sort, kind="mergesort").reset_index(
        drop=True
    )
    split_disjoint = not bool(set(train["run_id"]) & set(validation["run_id"]))
    key_disjoint = not bool(
        set(map(tuple, train[["run_id", "timestamp_start"]].to_numpy()))
        & set(map(tuple, validation[["run_id", "timestamp_start"]].to_numpy()))
    )
    union_equals_all = _frames_exact(union, all_sorted)
    if set(train["split"]) != {"TRAIN"} or set(validation["split"]) != {"VALIDATION"}:
        _fail(groups, "SPLIT_INTEGRITY", "Split labels are not exact")
    if set(train["scenario_id"]) != set(membership["train_ids"]):
        _fail(groups, "SPLIT_INTEGRITY", "TRAIN membership differs from lock")
    if set(validation["scenario_id"]) != set(membership["validation_ids"]):
        _fail(groups, "SPLIT_INTEGRITY", "VALIDATION membership differs from lock")
    if not split_disjoint or not key_disjoint:
        _fail(groups, "SPLIT_INTEGRITY", "TRAIN and VALIDATION overlap")
    if not union_equals_all:
        _fail(groups, "SPLIT_INTEGRITY", "TRAIN union VALIDATION does not equal ALL")
    if not _frames_exact(all_parquet.reset_index(drop=True), all_sorted):
        _fail(groups, "SPLIT_INTEGRITY", "ALL is not in canonical sort order")
    groups["SPLIT_INTEGRITY"]["evidence"] = {
        "train_validation_run_disjoint": split_disjoint,
        "train_validation_key_disjoint": key_disjoint,
        "union_equals_all": union_equals_all,
        "train_scenarios": sorted(set(train["scenario_id"])),
        "validation_scenarios": sorted(set(validation["scenario_id"])),
    }

    _validate_frozen_inventory(freeze, groups)
    if sha256_file(INPUT_FREEZE_PATH) != manifest.get("source_freeze_manifest_hash"):
        _fail(groups, "SOURCE_VALUE_FREEZE", "Release manifest freeze hash mismatch")
    source_columns = schema.get("source_column_order", [])
    source = _read_frozen_source(B3_SOURCE_PATH, source_columns, dtypes).sort_values(
        ["split", "run_id", "timestamp_start"], kind="mergesort"
    ).reset_index(drop=True)
    released_source = all_parquet.loc[:, source_columns].reset_index(drop=True)
    scientific_values_preserved = _frames_exact(source, released_source)
    if not scientific_values_preserved:
        _fail(groups, "SOURCE_VALUE_FREEZE", "Released B3 fields differ from frozen source")
    groups["SOURCE_VALUE_FREEZE"]["evidence"].update(
        {
            "scientific_values_preserved": scientific_values_preserved,
            "source_transition_sha256": sha256_file(B3_SOURCE_PATH),
            "source_freeze_manifest_sha256": sha256_file(INPUT_FREEZE_PATH),
        }
    )

    attached = schema.get("b6_attached_columns", [])
    annotations = _read_annotations(
        B6_ROW_ANNOTATION_PATH, {column: dtypes[column] for column in attached}
    ).sort_values(["split", "run_id", "timestamp_start"], kind="mergesort").reset_index(
        drop=True
    )
    annotation_key_unique = not annotations.duplicated(["run_id", "timestamp_start"]).any()
    annotation_fields_preserved = _frames_exact(
        annotations.loc[:, ["run_id", "timestamp_start", *attached]],
        all_parquet.loc[:, ["run_id", "timestamp_start", *attached]],
    )
    duplicate_fields = [
        "timestamp_end",
        "is_scored",
        "split",
        "scenario_id",
        "window_id",
        "declared_intervention",
        "schedule_id",
    ]
    duplicate_fields_equal = all(
        _series_exact(annotations[column], all_parquet[column]) for column in duplicate_fields
    )
    semantic_warning = (all_parquet["is_scored"] == 1) & (
        all_parquet["air_humidity_end"] >= 100.0 - 1e-9
    )
    semantic_fields_equal = all(
        np.array_equal(semantic_warning.to_numpy(), all_parquet[column].to_numpy())
        for column in schema.get("limited_fidelity_columns", [])
    )
    if len(annotations) != len(all_parquet) or not annotation_key_unique:
        _fail(groups, "ANNOTATION_INTEGRITY", "B6 row annotation is not 1:1/complete")
    if not annotation_fields_preserved or not duplicate_fields_equal:
        _fail(groups, "ANNOTATION_INTEGRITY", "Released B6 annotations/provenance differ")
    if not semantic_fields_equal:
        _fail(groups, "ANNOTATION_INTEGRITY", "Warning flags disagree with semantic rule")
    groups["ANNOTATION_INTEGRITY"]["evidence"] = {
        "join_relationship": "1:1",
        "covered_rows": len(annotations),
        "key_unique": annotation_key_unique,
        "attached_fields_preserved": annotation_fields_preserved,
        "duplicate_provenance_fields_equal": duplicate_fields_equal,
        "semantic_rule_equal": semantic_fields_equal,
        "pair_annotations_flattened": False,
    }

    temporal_failures: list[str] = []
    for run_id, group in all_parquet.groupby("run_id", sort=False):
        if len(group) != 120:
            temporal_failures.append(f"{run_id}: persisted rows != 120")
            continue
        if group["is_scored"].tolist() != [0] * 72 + [1] * 48:
            temporal_failures.append(f"{run_id}: lifecycle markers != 72+48")
        starts = pd.to_datetime(group["timestamp_start"], errors="coerce")
        ends = pd.to_datetime(group["timestamp_end"], errors="coerce")
        if starts.isna().any() or ends.isna().any():
            temporal_failures.append(f"{run_id}: invalid timestamp")
        elif not ((ends - starts) == pd.Timedelta(hours=1)).all():
            temporal_failures.append(f"{run_id}: interval != 1h")
        elif not (starts.diff().dropna() == pd.Timedelta(hours=1)).all():
            temporal_failures.append(f"{run_id}: timestamp gap")
        elif not np.array_equal(ends.iloc[:-1].to_numpy(), starts.iloc[1:].to_numpy()):
            temporal_failures.append(f"{run_id}: end/start boundary discontinuity")
    for failure in temporal_failures:
        _fail(groups, "TEMPORAL_INTEGRITY", failure)
    groups["TEMPORAL_INTEGRITY"]["evidence"] = {
        "run_count_checked": all_parquet["run_id"].nunique(),
        "rows_per_run": 120,
        "lead_in_rows_per_run": 72,
        "scored_rows_per_run": 48,
        "lookback_documented_hours": manifest.get("lookback_intended_hours"),
        "horizons_documented_hours": manifest.get("forecast_horizons_hours"),
        "precomputed_windows_present": False,
    }

    role_enum = set(schema.get("role_enum", []))
    every_column_one_role = set(roles) == set(column_order) and all(
        isinstance(roles.get(column), str) and roles[column] in role_enum for column in column_order
    )
    expected_whitelists = (
        "historical_state_feature_columns",
        "assigned_action_columns",
        "target_columns",
        "audit_only_columns",
        "provenance_columns",
        "limited_fidelity_columns",
        "never_model_feature_columns",
    )
    whitelist_match = all(manifest.get(name) == schema.get(name) for name in expected_whitelists)
    state = set(manifest.get("historical_state_feature_columns", []))
    actions = set(manifest.get("assigned_action_columns", []))
    targets = set(manifest.get("target_columns", []))
    warnings = set(manifest.get("limited_fidelity_columns", []))
    provenance = set(manifest.get("provenance_columns", []))
    realized = set(manifest.get("historical_exposure_columns", []))
    leakage_free = (
        not warnings & state
        and not warnings & actions
        and not provenance & state
        and not targets & (state | actions)
        and not realized & actions
        and all(roles.get(column) == "ASSIGNED_ACTION" for column in actions)
        and all(roles.get(column) == "LIMITED_FIDELITY_METADATA" for column in warnings)
        and not all_parquet["default_model_feature"].any()
    )
    if not every_column_one_role:
        _fail(groups, "FEATURE_ROLE_SAFETY", "A column has missing/unknown/multiple role")
    if not whitelist_match:
        _fail(groups, "FEATURE_ROLE_SAFETY", "Manifest whitelists differ from locked schema")
    if not leakage_free:
        _fail(groups, "FEATURE_ROLE_SAFETY", "Feature-role leakage invariant failed")
    groups["FEATURE_ROLE_SAFETY"]["evidence"] = {
        "every_column_exactly_one_known_role": every_column_one_role,
        "manifest_whitelists_match_schema": whitelist_match,
        "leakage_intersections_empty": bool(leakage_free),
        "default_warning_feature": False,
    }

    warning_rows = int(semantic_warning.sum())
    warning_runs = int(all_parquet.loc[semantic_warning, "run_id"].nunique())
    fractions = all_parquet.groupby("run_id", sort=False).apply(
        lambda group: float(group["rh_target_at_saturation_cap"].sum())
        / float(group["is_scored"].sum()),
        include_groups=False,
    )
    persistent_runs = int((fractions > 0.05).sum())
    pair_annotations = pd.read_csv(B6_PAIR_ANNOTATION_PATH)
    warning_pairs = int(pair_annotations["pair_limited_fidelity_warning_present"].sum())
    if (warning_rows, warning_runs, warning_pairs, persistent_runs) != (23, 8, 8, 3):
        _fail(groups, "WARNING_ACCOUNTING", "Warning counts differ from frozen B6")
    if (
        manifest.get("rh_saturated_target_count") != warning_rows
        or manifest.get("rh_warning_run_count") != warning_runs
        or manifest.get("rh_warning_pair_count") != warning_pairs
        or manifest.get("rh_persistent_warning_run_count") != persistent_runs
    ):
        _fail(groups, "WARNING_ACCOUNTING", "Manifest warning accounting mismatch")
    groups["WARNING_ACCOUNTING"]["evidence"] = {
        "rh_warning_rows": warning_rows,
        "rh_warning_runs": warning_runs,
        "rh_warning_pairs": warning_pairs,
        "persistent_warning_runs": persistent_runs,
        "rows_dropped_due_to_warning": 0,
    }

    readme = (release_root / "05_README.md").read_text(encoding="utf-8")
    dictionary = (release_root / "06_DATA_DICTIONARY.md").read_text(encoding="utf-8")
    dict_rows = _dictionary_rows(dictionary)
    dictionary_match = set(dict_rows) == set(column_order) and all(
        dict_rows[column]
        == {"dtype": dtypes[column], "unit": units[column], "role": roles[column]}
        for column in column_order
    )
    required_readme_tokens = (
        "PHYSICS_INFORMED_SYNTHETIC",
        "không phải",
        "LEVEL_3",
        "HIGH",
        "simulator prior",
        "hardware calibrated",
        "LIMITED",
        "ADEQUATE_WITH_LIMITATION",
        "partial information loss",
        "DEFAULT_MODEL_FEATURE=false",
        "real greenhouse validation",
        "sensor observation",
        "embargoed",
        "2025",
        "LOOKBACK=24",
        "`+1h`",
        "`+3h`",
        "23/8.064",
        "168/168",
        "144/144",
    )
    missing_tokens = [token for token in required_readme_tokens if token.lower() not in readme.lower()]
    manifest_claims_valid = (
        manifest.get("claim_level") == "LEVEL_3"
        and manifest.get("dataset_type") == "PHYSICS_INFORMED_SYNTHETIC"
        and manifest.get("status") == "READY_FOR_ACTION_CONDITIONED_MODELING"
        and manifest.get("lookback_intended_hours") == 24
        and manifest.get("forecast_horizons_hours") == [1, 3]
    )
    if missing_tokens:
        _fail(groups, "CLAIM_DOCUMENTATION", f"README missing disclosures: {missing_tokens}")
    if not dictionary_match:
        _fail(groups, "CLAIM_DOCUMENTATION", "Data Dictionary does not exactly match schema roles")
    if not manifest_claims_valid:
        _fail(groups, "CLAIM_DOCUMENTATION", "Manifest claim/readiness/horizon fields are inconsistent")
    groups["CLAIM_DOCUMENTATION"]["evidence"] = {
        "readme_required_disclosures_present": not missing_tokens,
        "data_dictionary_covers_all_columns": dictionary_match,
        "manifest_claim_fields_valid": manifest_claims_valid,
    }

    heldout_intersection = sorted(set(all_parquet["scenario_id"]) & set(membership["heldout_ids"]))
    if heldout_intersection or manifest.get("heldout_included") is not False:
        _fail(groups, "NO_HELDOUT", f"Held-out contamination: {heldout_intersection}")
    groups["NO_HELDOUT"]["evidence"] = {
        "heldout_intersection": heldout_intersection,
        "heldout_trajectories_loaded_by_validator": False,
    }

    starts = pd.to_datetime(all_parquet["timestamp_start"], errors="coerce")
    ends = pd.to_datetime(all_parquet["timestamp_end"], errors="coerce")
    year_2025 = bool(
        starts.isna().any()
        or ends.isna().any()
        or (starts.dt.year == 2025).any()
        or (ends.dt.year == 2025).any()
        or all_parquet["window_id"].astype(str).str.contains("2025", regex=False).any()
    )
    if year_2025 or manifest.get("year_2025_included") is not False:
        _fail(groups, "NO_2025", "Year 2025 or invalid timestamp entered release")
    groups["NO_2025"]["evidence"] = {
        "year_2025_included": year_2025,
        "observed_years": sorted(int(year) for year in starts.dt.year.unique()),
    }

    failures = [failure for group in groups.values() for failure in group["failures"]]
    all_groups_pass = all(group["status"] == "PASS" for group in groups.values())
    focused = dict(focused_tests or {"pass": 0, "fail": 0, "skip": 0, "recorded": False})
    regression = dict(full_regression or {"pass": 0, "fail": 0, "skip": 0, "recorded": False})
    test_evidence_recorded = focused_tests is not None and full_regression is not None
    tests_pass = test_evidence_recorded and focused.get("fail", 1) == 0 and regression.get(
        "fail", 1
    ) == 0
    released = all_groups_pass and tests_pass

    return {
        "validator_version": "targeted_v2_release_validator_v2.0",
        "validation_created_at_utc": utc_now(),
        "milestone": "07C-B7",
        "release_name": manifest.get("release_name"),
        "release_version": manifest.get("release_version"),
        "source_b3_commit": manifest.get("source_b3_commit"),
        "source_b6_commit": manifest.get("source_b6_commit"),
        "source_freeze_manifest_hash": manifest.get("source_freeze_manifest_hash"),
        "package_path": str(release_root.relative_to(ROOT.resolve())).replace("\\", "/"),
        "package_file_count": len(observed),
        "train_rows": len(train),
        "validation_rows": len(validation),
        "all_rows": len(all_parquet),
        "scored_rows": int(all_parquet["is_scored"].sum()),
        "train_scored_rows": int(train["is_scored"].sum()),
        "validation_scored_rows": int(validation["is_scored"].sum()),
        "run_count": int(all_parquet["run_id"].nunique()),
        "pair_count": 144,
        "column_count": len(all_parquet.columns),
        "schema_fingerprint": schema_fingerprint,
        "primary_key": manifest.get("primary_key"),
        "canonical_sort_order": canonical_sort,
        "feature_role_validation": groups["FEATURE_ROLE_SAFETY"],
        "train_validation_disjoint": split_disjoint and key_disjoint,
        "union_equals_all": union_equals_all,
        "csv_parquet_equivalent": csv_parquet_equivalent,
        "scientific_values_preserved": scientific_values_preserved,
        "annotations_preserved": annotation_fields_preserved and duplicate_fields_equal,
        "rh_warning_rows": warning_rows,
        "rh_warning_runs": warning_runs,
        "rh_warning_pairs": warning_pairs,
        "persistent_warning_runs": persistent_runs,
        "heldout_included": bool(heldout_intersection),
        "year_2025_included": year_2025,
        "simulation_executed": False,
        "dataset_regenerated": False,
        "scientific_values_modified": not scientific_values_preserved,
        "focused_tests": focused,
        "full_regression": regression,
        "checksum_validation": groups["CHECKSUMS"]["status"],
        "package_structure_validation": groups["PACKAGE_STRUCTURE"]["status"],
        "data_validation": "PASS"
        if all(
            groups[name]["status"] == "PASS"
            for name in (
                "SCHEMA",
                "ROW_ACCOUNTING",
                "SPLIT_INTEGRITY",
                "SOURCE_VALUE_FREEZE",
                "ANNOTATION_INTEGRITY",
                "TEMPORAL_INTEGRITY",
                "WARNING_ACCOUNTING",
            )
        )
        else "FAIL",
        "feature_contract_validation": groups["FEATURE_ROLE_SAFETY"]["status"],
        "documentation_validation": groups["CLAIM_DOCUMENTATION"]["status"],
        "validation_groups": groups,
        "status": "PASS" if all_groups_pass else "FAIL",
        "failures": failures,
        "release_validated": all_groups_pass,
        "released": released,
        "dataset_status": "READY_FOR_ACTION_CONDITIONED_MODELING"
        if all_groups_pass
        else "REVIEW_REQUIRED",
        "final_dataset_release_status": "RELEASED"
        if released
        else ("VALIDATED_PENDING_TEST_EVIDENCE" if all_groups_pass else "FAILED_VALIDATION"),
        "next_recommended_work": {
            "recommended_milestone": "MILESTONE_08_ACTION_CONDITIONED_LSTM_V2",
            "primary_goal": "Train and evaluate the action-conditioned LSTM using the frozen release and explicit feature whitelists.",
            "lookback_hours": 24,
            "forecast_horizons_hours": [1, 3],
            "would_require_simulation": False,
            "would_require_dataset_regeneration": False,
            "would_modify_dataset": False,
            "would_train_model": True,
            "would_use_heldout": False,
            "would_use_2025": False,
        },
    }


def atomic_write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.validator.tmp")
    if temporary.exists():
        raise FileExistsError(f"Stale validator temp file: {temporary}")
    with temporary.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


def cli() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release_root", nargs="?", type=Path, default=DEFAULT_RELEASE_ROOT)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--focused-pass", type=int)
    parser.add_argument("--focused-fail", type=int)
    parser.add_argument("--focused-skip", type=int)
    parser.add_argument("--regression-pass", type=int)
    parser.add_argument("--regression-fail", type=int)
    parser.add_argument("--regression-skip", type=int)
    args = parser.parse_args()
    focused = None
    regression = None
    if args.focused_pass is not None:
        focused = {
            "pass": args.focused_pass,
            "fail": args.focused_fail or 0,
            "skip": args.focused_skip or 0,
            "recorded": True,
        }
    if args.regression_pass is not None:
        regression = {
            "pass": args.regression_pass,
            "fail": args.regression_fail or 0,
            "skip": args.regression_skip or 0,
            "recorded": True,
        }
    result = validate_release(
        args.release_root.resolve(), focused_tests=focused, full_regression=regression
    )
    if args.report:
        atomic_write_json(args.report.resolve(), result)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(cli())
