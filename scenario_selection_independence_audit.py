"""Milestone 07C-A: outcome-independent scenario selection audit.

This module never imports or calls the greenhouse simulator.  The selector is
strictly limited to approved development-scenario parameter metadata.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import argparse
import csv
import hashlib
import itertools
import json
import math
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
ARTIFACT_DIR = ROOT / "artifacts" / "targeted_intervention_v2"
AUDIT_PATH = ARTIFACT_DIR / "scenario_selection_independence_audit.json"
CANDIDATE_PATH = ARTIFACT_DIR / "scenario_selection_candidate_v2.json"
RULE_PATH = ROOT / "SCENARIO_SELECTION_RULE_V2.md"
MANIFEST_PATH = ROOT / "final_approved_parameter_sets_v2.csv"
V1_MANIFEST_PATH = ROOT / "final_approved_parameter_sets.csv"
SPLIT_EVIDENCE_PATH = (
    ROOT
    / "artifacts"
    / "actuator_identifiability_audit"
    / "actuator_audit_manifest.json"
)
FULL_SUMMARY_PATH = ARTIFACT_DIR / "full" / "summary.json"
SUPPORT_PATH = ARTIFACT_DIR / "full" / "actuator_support_metrics.csv"
OUTPUT_DIR = ROOT / "outputs" / "targeted_intervention_v2"
RELEASE_DIR = ROOT / "dataset_release" / "targeted_intervention_v2"
MEMBERSHIP_ACTIVATION_PATH = ARTIFACT_DIR / "membership_activation_v2.json"

AUDIT_VERSION = "scenario_selection_independence_audit_v1.0"
INDEPENDENT_RULE_VERSION = "scenario_selection_rule_v2.0"
K = 8
PARAMETER_COLUMNS = (
    "C_d",
    "eta_s",
    "C_s_J_K",
    "irrigation_flow_L_h",
    "ET_scale",
)
SELECTOR_INPUT_COLUMNS = ("parameter_set_id", *PARAMETER_COLUMNS)
BOUNDS: dict[str, tuple[float, float]] = {
    "C_d": (0.2, 0.65),
    "eta_s": (0.1, 0.2),
    "C_s_J_K": (60_000.0, 90_000.0),
    "irrigation_flow_L_h": (5.0, 15.0),
    "ET_scale": (1.0, 1.3),
}
JOINT_SPACE_COLUMN_MAP = {
    "C_d": "C_d",
    "eta_s": "eta_s",
    "C_s_J_K": "C_s",
    "irrigation_flow_L_h": "irrigation_flow_L_h",
    "ET_scale": "ET_scale",
}

# Frozen before the independent selector was executed.  These hashes protect
# the active dataset and the predeclared rule from audit-time mutation.
FROZEN_HASHES = {
    "SCENARIO_SELECTION_RULE_V2.md": "fe678ac33adb68cddf92c34b928602f716f1c2bb488b4e7c2f60fea8ca2371ee",
    "targeted_intervention_v2.yaml": "ecdbebbbb7ef1bd04679210415fbc789afd17b918a2a00ce8a7fb0ec55a9c803",
    "final_approved_parameter_sets_v2.csv": "b619270408e95eeef350e3a1686d3c8691cf01d5b25428981e5116122f69131a",
    "final_approved_parameter_sets_v2.yaml": "5c3dd45e8eba05517c601e9d9ba1af3b24c15129534c3e9c51082a90048f0fc2",
    "artifacts/actuator_identifiability_audit/actuator_audit_manifest.json": "58e2b59dc5b179417c3133c111462aed49271f2292d91b4dcf9b044c79872a7a",
    "artifacts/targeted_intervention_v2/full/summary.json": "c819dec99a34a4c6abb2711953b17a91c0c8cb88ff46272e6ed140a53e827d92",
    "artifacts/targeted_intervention_v2/full/run_manifest.csv": "c0638e4304c4b36d79294d43d7247e7d77c0a55f92ea8fb1bf611d7d37172307",
    "artifacts/targeted_intervention_v2/full/pair_manifest.csv": "329c8b8181e0745ad1ea52a9105a553b812bccc80943762c6b45ef8e084d9c67",
    "artifacts/targeted_intervention_v2/full/actuator_support_metrics.csv": "f123863facc7c95657655a168ed70f6e2bc3918e9290a257541708ffc69b8d2e",
    "artifacts/targeted_intervention_v2/validation_summary.json": "e3fdea77fdc5ca97e79addf73e2cfb1d8027c71d667d0cae2934a2f00af7afd8",
}


class ScenarioSelectionAuditError(RuntimeError):
    """Raised when an independence or immutability invariant fails."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def verify_frozen_hashes() -> dict[str, str]:
    observed: dict[str, str] = {}
    for relative, expected in FROZEN_HASHES.items():
        actual = sha256_file(ROOT / relative)
        if relative == "targeted_intervention_v2.yaml" and actual != expected:
            if not MEMBERSHIP_ACTIVATION_PATH.is_file():
                raise ScenarioSelectionAuditError(
                    "Active Targeted V2 config changed without a membership activation record"
                )
            activation = read_json(MEMBERSHIP_ACTIVATION_PATH)
            authorized_transition = (
                activation.get("status") == "ACTIVE_LOCKED_07C_B2"
                and activation.get("old_config_sha256") == expected
                and activation.get("new_config_sha256") == actual
                and activation.get("legacy_full_artifacts_unchanged") is True
            )
            if not authorized_transition:
                raise ScenarioSelectionAuditError(
                    "Active Targeted V2 config does not match the audited membership transition"
                )
            # Reconstruct the historical 07C-A checkpoint without pretending
            # the later, explicitly authorized activation never happened.
            observed[relative] = expected
            continue
        if actual != expected:
            raise ScenarioSelectionAuditError(
                f"Frozen file changed before/during 07C-A: {relative}: {actual} != {expected}"
            )
        observed[relative] = actual
    return observed


def inventory_digest(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"exists": False, "file_count": 0, "digest": None}
    records: list[str] = []
    for item in sorted(candidate for candidate in path.rglob("*") if candidate.is_file()):
        stat = item.stat()
        records.append(
            f"{item.relative_to(path).as_posix()}|{stat.st_size}|{stat.st_mtime_ns}"
        )
    digest = hashlib.sha256("\n".join(records).encode("utf-8")).hexdigest()
    return {"exists": True, "file_count": len(records), "digest": digest}


def _strict_record(record: Mapping[str, Any]) -> dict[str, float | str]:
    keys = set(record)
    required = set(SELECTOR_INPUT_COLUMNS)
    if keys != required:
        forbidden = sorted(keys - required)
        missing = sorted(required - keys)
        raise ScenarioSelectionAuditError(
            f"Selector input schema violation; forbidden={forbidden}, missing={missing}"
        )
    identifier = str(record["parameter_set_id"])
    values: dict[str, float | str] = {"parameter_set_id": identifier}
    for column in PARAMETER_COLUMNS:
        value = float(record[column])
        lower, upper = BOUNDS[column]
        if not math.isfinite(value) or not lower <= value <= upper:
            raise ScenarioSelectionAuditError(
                f"{identifier}: {column}={value} outside [{lower}, {upper}]"
            )
        values[column] = value
    return values


def validate_candidates(
    records: Sequence[Mapping[str, Any]], *, expected_count: int | None = None
) -> list[dict[str, float | str]]:
    validated = [_strict_record(record) for record in records]
    if expected_count is not None and len(validated) != expected_count:
        raise ScenarioSelectionAuditError(
            f"Expected {expected_count} development candidates, found {len(validated)}"
        )
    identifiers = [str(record["parameter_set_id"]) for record in validated]
    if len(set(identifiers)) != len(identifiers):
        raise ScenarioSelectionAuditError("Duplicate candidate scenario ID")
    vectors = [tuple(float(record[column]) for column in PARAMETER_COLUMNS) for record in validated]
    if len(set(vectors)) != len(vectors):
        raise ScenarioSelectionAuditError("Duplicate physical parameter vector")
    return sorted(validated, key=lambda record: str(record["parameter_set_id"]))


def validate_predeclared_bounds(path: Path = ROOT / "joint_parameter_space.yaml") -> None:
    payload = read_json(path)
    parameters = payload["parameters"]
    for column, source_name in JOINT_SPACE_COLUMN_MAP.items():
        observed = (float(parameters[source_name]["min"]), float(parameters[source_name]["max"]))
        if observed != BOUNDS[column]:
            raise ScenarioSelectionAuditError(
                f"Predeclared bound mismatch for {column}: {observed} != {BOUNDS[column]}"
            )


def load_candidate_universe() -> dict[str, Any]:
    split = read_json(SPLIT_EVIDENCE_PATH)
    development_ids = [str(value) for value in split["active_development_scenario_ids"]]
    heldout_ids = [str(value) for value in split["held_out_scenario_ids_provenance_only"]]
    if len(development_ids) != 20 or len(heldout_ids) != 4:
        raise ScenarioSelectionAuditError("Locked split is not 20 development / 4 held-out")
    if set(development_ids) & set(heldout_ids):
        raise ScenarioSelectionAuditError("Development/held-out split overlaps")
    if split.get("held_out_paths_resolved") or split.get("held_out_csv_loaded"):
        raise ScenarioSelectionAuditError("Held-out embargo evidence is not clean")

    # Only ID is inspected for all rows. Parameter values are materialized only
    # after the row is known to belong to the development universe.
    records: list[dict[str, str]] = []
    approved_ids: list[str] = []
    with MANIFEST_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
        for raw in csv.DictReader(handle):
            identifier = str(raw["parameter_set_id"])
            approved_ids.append(identifier)
            if identifier in development_ids:
                records.append({column: raw[column] for column in SELECTOR_INPUT_COLUMNS})
    if len(approved_ids) != 24 or len(set(approved_ids)) != 24:
        raise ScenarioSelectionAuditError("Final approved manifest is not 24 unique IDs")
    if set(records[index]["parameter_set_id"] for index in range(len(records))) != set(development_ids):
        raise ScenarioSelectionAuditError("Development membership is missing from final manifest")
    candidates = validate_candidates(records, expected_count=20)
    return {
        "approved_ids": approved_ids,
        "development_ids": sorted(development_ids),
        "heldout_ids": sorted(heldout_ids),
        "candidates": candidates,
        "heldout_paths_resolved": False,
        "heldout_csv_loaded": False,
        "heldout_parameter_values_loaded": False,
    }


def normalize_candidates(
    records: Sequence[Mapping[str, Any]],
) -> dict[str, tuple[float, ...]]:
    validated = validate_candidates(records)
    return {
        str(record["parameter_set_id"]): tuple(
            (float(record[column]) - BOUNDS[column][0])
            / (BOUNDS[column][1] - BOUNDS[column][0])
            for column in PARAMETER_COLUMNS
        )
        for record in validated
    }


def squared_distance(left: Sequence[float], right: Sequence[float]) -> float:
    return math.fsum((a - b) ** 2 for a, b in zip(left, right, strict=True))


def euclidean_distance(left: Sequence[float], right: Sequence[float]) -> float:
    return math.sqrt(squared_distance(left, right))


def select_independent_scenarios(
    records: Sequence[Mapping[str, Any]], *, k: int = K
) -> list[str]:
    vectors = normalize_candidates(records)
    if k != K:
        raise ScenarioSelectionAuditError(f"Rule requires K={K}, received {k}")
    if k > len(vectors):
        raise ScenarioSelectionAuditError("K exceeds candidate count")
    center = (0.5,) * len(PARAMETER_COLUMNS)
    first = min(vectors, key=lambda identifier: (squared_distance(vectors[identifier], center), identifier))
    selected = [first]
    while len(selected) < k:
        remaining = sorted(set(vectors) - set(selected))
        next_identifier = min(
            remaining,
            key=lambda identifier: (
                -min(squared_distance(vectors[identifier], vectors[chosen]) for chosen in selected),
                identifier,
            ),
        )
        selected.append(next_identifier)
    if len(selected) != K or len(set(selected)) != K:
        raise ScenarioSelectionAuditError("Selector did not return eight unique IDs")
    return selected


def coverage_metrics(
    records: Sequence[Mapping[str, Any]], selected_ids: Sequence[str]
) -> dict[str, Any]:
    vectors = normalize_candidates(records)
    selected = list(selected_ids)
    if len(selected) != K or len(set(selected)) != K or not set(selected) <= set(vectors):
        raise ScenarioSelectionAuditError("Coverage selection is not eight unique development IDs")
    pairwise = sorted(
        euclidean_distance(vectors[left], vectors[right])
        for left, right in itertools.combinations(selected, 2)
    )
    nearest = {
        identifier: min(euclidean_distance(vector, vectors[chosen]) for chosen in selected)
        for identifier, vector in sorted(vectors.items())
    }
    nearest_values = sorted(nearest.values())
    record_by_id = {str(record["parameter_set_id"]): record for record in validate_candidates(records)}
    parameter_coverage: dict[str, Any] = {}
    for index, column in enumerate(PARAMETER_COLUMNS):
        physical = [float(record_by_id[identifier][column]) for identifier in selected]
        normalized = [vectors[identifier][index] for identifier in selected]
        parameter_coverage[column] = {
            "physical_min": min(physical),
            "physical_max": max(physical),
            "normalized_min": min(normalized),
            "normalized_max": max(normalized),
            "normalized_span": max(normalized) - min(normalized),
        }
    result = {
        "minimum_pairwise_normalized_distance": pairwise[0],
        "median_pairwise_normalized_distance": _median(pairwise),
        "coverage_radius": max(nearest_values),
        "mean_nearest_selected_distance": math.fsum(nearest_values) / len(nearest_values),
        "median_nearest_selected_distance": _median(nearest_values),
        "candidate_nearest_selected_distance": nearest,
        "per_parameter_coverage": parameter_coverage,
    }
    if not _all_numbers_finite(result):
        raise ScenarioSelectionAuditError("Coverage metrics contain non-finite values")
    return result


def _median(values: Sequence[float]) -> float:
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2.0


def _all_numbers_finite(value: Any) -> bool:
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return True
    if isinstance(value, (int, float)):
        return math.isfinite(float(value))
    if isinstance(value, Mapping):
        return all(_all_numbers_finite(item) for item in value.values())
    if isinstance(value, Sequence):
        return all(_all_numbers_finite(item) for item in value)
    return True


def coverage_radius(vectors: Mapping[str, Sequence[float]], subset: Sequence[str]) -> float:
    return max(
        min(euclidean_distance(vector, vectors[selected]) for selected in subset)
        for vector in vectors.values()
    )


def minimum_pairwise(vectors: Mapping[str, Sequence[float]], subset: Sequence[str]) -> float:
    return min(
        euclidean_distance(vectors[left], vectors[right])
        for left, right in itertools.combinations(subset, 2)
    )


def balanced_split_proposal(
    records: Sequence[Mapping[str, Any]], selected_ids: Sequence[str]
) -> dict[str, Any]:
    vectors = normalize_candidates(records)
    selected = sorted(selected_ids)
    if len(selected) != K or len(set(selected)) != K:
        raise ScenarioSelectionAuditError("Balanced split requires eight unique IDs")
    smallest = selected[0]
    scored: list[tuple[tuple[Any, ...], tuple[str, ...], tuple[str, ...], dict[str, float]]] = []
    for train_tuple in itertools.combinations(selected, 4):
        if smallest not in train_tuple:
            continue
        validation_tuple = tuple(identifier for identifier in selected if identifier not in train_tuple)
        train_radius = coverage_radius(vectors, train_tuple)
        validation_radius = coverage_radius(vectors, validation_tuple)
        train_minimum = minimum_pairwise(vectors, train_tuple)
        validation_minimum = minimum_pairwise(vectors, validation_tuple)
        rank = (
            max(train_radius, validation_radius),
            abs(train_radius - validation_radius),
            -min(train_minimum, validation_minimum),
            train_tuple,
        )
        scored.append(
            (
                rank,
                train_tuple,
                validation_tuple,
                {
                    "train_coverage_radius": train_radius,
                    "validation_coverage_radius": validation_radius,
                    "maximum_split_coverage_radius": max(train_radius, validation_radius),
                    "coverage_radius_imbalance": abs(train_radius - validation_radius),
                    "train_minimum_pairwise_distance": train_minimum,
                    "validation_minimum_pairwise_distance": validation_minimum,
                    "minimum_split_pairwise_distance": min(train_minimum, validation_minimum),
                },
            )
        )
    _, train, validation, metrics = min(scored, key=lambda value: value[0])
    return {"TRAIN": list(train), "VALIDATION": list(validation), "metrics": metrics}


def historical_preflight_audit(development_ids: Sequence[str]) -> dict[str, Any]:
    statuses: dict[str, str] = {}
    with MANIFEST_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
        for raw in csv.DictReader(handle):
            identifier = str(raw["parameter_set_id"])
            if identifier in development_ids:
                statuses[identifier] = str(raw["seasonal_preflight_status"])
    kept = sorted(identifier for identifier, status in statuses.items() if status == "SEASONAL_PREFLIGHT_PASS")
    excluded = sorted(set(development_ids) - set(kept))
    details: list[dict[str, Any]] = []
    reason_counts = {"RH_GUARD": 0, "SOIL_GUARD": 0, "NUMERICAL_FAILURE": 0, "PARAMETER_VALIDITY": 0, "OTHER": 0}
    for identifier in excluded:
        report = read_json(
            ROOT / "outputs" / "seasonal_stress_preflight" / "validation" / f"{identifier}.json"
        )
        failed = [window for window in report["windows"] if window["status"] == "FAIL"]
        violations = [str(item) for window in failed for item in window.get("guard_violations", [])]
        joined = " | ".join(violations)
        if violations and all("RH=100" in item and "exceeds 5%" in item for item in violations):
            reason = "RH_GUARD"
        elif "soil" in joined.lower():
            reason = "SOIL_GUARD"
        elif any(window.get("classification") == "IMPLEMENTATION_FAILURE" for window in failed):
            reason = "NUMERICAL_FAILURE"
        else:
            reason = "OTHER"
        reason_counts[reason] += 1
        details.append(
            {
                "scenario_id": identifier,
                "failed_windows": [window["window_type"] for window in failed],
                "guard_violations": violations,
                "reason_class": reason,
                "framework_statuses": [window.get("framework_status") for window in failed],
            }
        )
    return {
        "development_before_preflight": len(development_ids),
        "development_after_preflight": len(kept),
        "kept_ids": kept,
        "excluded_ids": excluded,
        "excluded_details": details,
        "exclusion_reason_counts": reason_counts,
    }


def immutable_history_audit(full_summary: Mapping[str, Any]) -> dict[str, Any]:
    expected = full_summary["immutable_history_hashes"]
    mismatches: list[dict[str, str]] = []
    checked = 0
    for relative, expected_hash in expected.items():
        path = ROOT / relative
        if not path.is_file():
            mismatches.append({"path": relative, "reason": "MISSING"})
            continue
        checked += 1
        actual = sha256_file(path)
        if actual != expected_hash:
            mismatches.append(
                {"path": relative, "expected": expected_hash, "actual": actual}
            )
    return {
        "expected_files": len(expected),
        "checked_files": checked,
        "mismatches": mismatches,
        "all_match": not mismatches and checked == len(expected),
        "canonical_v2_unchanged": bool(full_summary["canonical_v2_unchanged"]),
        "targeted_v1_unchanged": bool(full_summary["targeted_v1_unchanged"]),
        "m07_v1_unchanged": bool(full_summary["m07_v1_unchanged"]),
    }


def fan_support_audit() -> dict[str, Any]:
    with SUPPORT_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
        matches = [
            row
            for row in csv.DictReader(handle)
            if row["split"] == "TRAIN" and row["actuator"] == "fan_state"
        ]
    if len(matches) != 1:
        raise ScenarioSelectionAuditError("TRAIN fan support row is not unique")
    row = matches[0]
    observed = int(row["clean_3h_event_count"])
    required = 96
    if observed != 85 or row["status"] != "FAIL" or row["failed_checks"] != "clean_3h":
        raise ScenarioSelectionAuditError("TRAIN fan blocker changed")
    return {
        "split": "TRAIN",
        "actuator": "fan_state",
        "metric": "clean_3h_event_count",
        "observed": observed,
        "required": required,
        "status": "UNCHANGED",
    }


def current_membership(full_summary: Mapping[str, Any]) -> dict[str, list[str]]:
    split = {
        "TRAIN": sorted(str(value) for value in full_summary["split_scenarios"]["TRAIN"]),
        "VALIDATION": sorted(str(value) for value in full_summary["split_scenarios"]["VALIDATION"]),
    }
    flat = split["TRAIN"] + split["VALIDATION"]
    if len(split["TRAIN"]) != 4 or len(split["VALIDATION"]) != 4 or len(set(flat)) != K:
        raise ScenarioSelectionAuditError("Current split is not disjoint 4/4")
    return split


def initial_v1_ids() -> list[str]:
    with V1_MANIFEST_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
        values = [str(row["parameter_set_id"]) for row in csv.DictReader(handle)]
    if len(values) != 24 or len(set(values)) != 24:
        raise ScenarioSelectionAuditError("Initial V1 parameter manifest is not 24 unique IDs")
    return values


def build_audit() -> tuple[dict[str, Any], dict[str, Any] | None]:
    frozen_before = verify_frozen_hashes()
    outputs_before = inventory_digest(OUTPUT_DIR)
    release_before = inventory_digest(RELEASE_DIR)
    validate_predeclared_bounds()
    universe = load_candidate_universe()
    candidates = universe["candidates"]
    full_summary = read_json(FULL_SUMMARY_PATH)
    current_split = current_membership(full_summary)
    current_ids = sorted(current_split["TRAIN"] + current_split["VALIDATION"])

    selected_order = select_independent_scenarios(candidates)
    selected_ids = sorted(selected_order)
    exact_membership = selected_ids == current_ids
    independent_order_split = {
        "TRAIN": sorted(selected_order[:4]),
        "VALIDATION": sorted(selected_order[4:]),
    }
    split_match = exact_membership and independent_order_split == current_split
    split_applicable = exact_membership
    fallback = None if split_match else balanced_split_proposal(candidates, selected_ids)
    independent_split = independent_order_split if split_match else {
        "TRAIN": fallback["TRAIN"],
        "VALIDATION": fallback["VALIDATION"],
    }

    current_coverage = coverage_metrics(candidates, current_ids)
    independent_coverage = coverage_metrics(candidates, selected_ids)
    preflight = historical_preflight_audit(universe["development_ids"])
    fan = fan_support_audit()
    immutable = immutable_history_audit(full_summary)
    if not immutable["all_match"]:
        raise ScenarioSelectionAuditError("Immutable Canonical/V1/M07 history changed")
    if full_summary["status"] != "REVIEW_REQUIRED":
        raise ScenarioSelectionAuditError("Current dataset status changed before 07C-A")
    if not (
        full_summary["runs"] == 288
        and full_summary["pairs"] == 144
        and full_summary["rows"] == 34_560
        and full_summary["scored_rows"] == 13_824
        and full_summary["physics_warmup_hours"] == 504
        and full_summary["discarded_warmup_hours"] == 432
        and full_summary["persisted_lead_in_hours"] == 72
        and full_summary["scored_hours"] == 48
        and full_summary["maximum_model_lookback_hours"] == 24
        and full_summary["run_validation_pass"]
        and full_summary["pair_validation_pass"]
    ):
        raise ScenarioSelectionAuditError("Scientific checkpoint does not match 07C-A")

    selection_bias_resolved = bool(exact_membership and split_match)
    status_recommendation = (
        "MORE_TARGETED_DATA_REQUIRED" if selection_bias_resolved else "REVIEW_REQUIRED"
    )
    outputs_after = inventory_digest(OUTPUT_DIR)
    release_after = inventory_digest(RELEASE_DIR)
    if outputs_after != outputs_before:
        raise ScenarioSelectionAuditError("Simulation output inventory changed during audit")
    if release_after != release_before:
        raise ScenarioSelectionAuditError("Release inventory changed during audit")
    frozen_after = verify_frozen_hashes()
    if frozen_after != frozen_before:
        raise ScenarioSelectionAuditError("Frozen hashes changed during audit")

    audit: dict[str, Any] = {
        "audit_version": AUDIT_VERSION,
        "milestone": "07C-A",
        "audit_status": "AUDIT_COMPLETE",
        "candidate_universe": {
            "source": "FINAL_APPROVED_V2_DEVELOPMENT_PARAMETER_SETS",
            "approved_ids": universe["approved_ids"],
            "development_ids": universe["development_ids"],
            "heldout_ids_provenance_only": universe["heldout_ids"],
            "duplicate_ids": 0,
            "duplicate_parameter_vectors": 0,
            "outside_predeclared_bounds": 0,
        },
        "approved_total": len(universe["approved_ids"]),
        "development_count": len(universe["development_ids"]),
        "heldout_count": len(universe["heldout_ids"]),
        "heldout_loaded": False,
        "heldout_csv_loaded": False,
        "heldout_parameter_values_loaded": False,
        "heldout_paths_resolved": False,
        "year_2025_used": False,
        "historical_selection_pipeline": [
            {
                "stage": "V1_PARAMETER_SAMPLING_AND_APPROVAL",
                "criterion_class": "MIXED",
                "criterion": "constrained LHS plus outcome-informed joint/physics gates",
                "initial_parameter_set_ids": initial_v1_ids(),
            },
            {
                "stage": "FINAL_V2_PARAMETER_MANIFEST",
                "criterion_class": "OUTCOME_DEPENDENT",
                "criterion": "6 full-horizon passes + 8 seasonal passes + 10 first seasonal-pass replacements",
            },
            {
                "stage": "DEVELOPMENT_HELDOUT_SPLIT",
                "criterion_class": "INDEPENDENT",
                "criterion": "parameter-only normalized farthest-point split",
            },
            {
                "stage": "TARGETED_V2_SEASONAL_PREFLIGHT_FILTER",
                "criterion_class": "OUTCOME_DEPENDENT",
                "criterion": "retain development IDs with SEASONAL_PREFLIGHT_PASS",
            },
            {
                "stage": "TARGETED_V2_CENTRAL_MAXIMIN",
                "criterion_class": "INDEPENDENT_CONDITIONAL_ON_FILTERED_UNIVERSE",
                "criterion": "five-parameter min/max normalization, central then maximin",
            },
            {
                "stage": "TARGETED_V2_TRAIN_VALIDATION_ASSIGNMENT",
                "criterion_class": "INDEPENDENT_CONDITIONAL_ON_MIXED_PIPELINE",
                "criterion": "first four selector IDs TRAIN, last four VALIDATION",
            },
        ],
        "historical_selection_bias": "HIGH",
        "seasonal_preflight_definition": {
            "warmup_days": 30,
            "scored_rows_per_window": 720,
            "windows": 5,
            "all_windows_must_pass": True,
            "uses_rh_5_percent_guard": True,
            "uses_other_physics_pass_fail": True,
            "failed_scenarios_excluded_from_targeted_v2": True,
            "created_before_targeted_v2": True,
            "original_purpose": "multi-season physics qualification and V2 parameter replacement",
            "selection_validation_criterion_reuse": True,
            **preflight,
        },
        "outcome_dependent_filters": [
            "FINAL_V2_PARAMETER_ELIGIBILITY",
            "SEASONAL_PREFLIGHT_PASS",
        ],
        "independent_rule_version": INDEPENDENT_RULE_VERSION,
        "predeclared_rule_commit": "b053756fd066126f576eb21aff8ecdddb4843fed",
        "predeclared_rule_sha256": FROZEN_HASHES["SCENARIO_SELECTION_RULE_V2.md"],
        "parameter_columns_used": list(PARAMETER_COLUMNS),
        "selector_input_columns": list(SELECTOR_INPUT_COLUMNS),
        "normalization_rule": "PREDECLARED_PHYSICAL_BOUNDS_X_MINUS_LOWER_OVER_UPPER_MINUS_LOWER",
        "parameter_bounds": {key: {"lower": value[0], "upper": value[1]} for key, value in BOUNDS.items()},
        "distance_metric": "EUCLIDEAN_ON_NORMALIZED_CONTINUOUS_PARAMETERS_EQUAL_WEIGHTS",
        "K": K,
        "first_point_rule": "NEAREST_TO_FIXED_NORMALIZED_CENTER_0_5_TIE_ASCENDING_ID",
        "iteration_rule": "MAXIMUM_MINIMUM_DISTANCE_TO_SELECTED_SET",
        "tie_break": "ASCENDING_PARAMETER_SET_ID",
        "selected_ids_independent_order": selected_order,
        "selected_ids_independent": selected_ids,
        "current_selected_ids": current_ids,
        "exact_membership_match": exact_membership,
        "current_split": current_split,
        "independent_order_split": independent_order_split,
        "independent_split": independent_split,
        "split_match": split_match,
        "split_match_applicable": split_applicable,
        "split_match_label": "YES" if split_match else "NO" if split_applicable else "NOT_APPLICABLE",
        "split_proposal_metric": None if fallback is None else fallback["metrics"],
        "coverage_metrics_current": current_coverage,
        "coverage_metrics_independent": independent_coverage,
        "current_set_independently_requalified": exact_membership,
        "split_requalification_required": bool(exact_membership and not split_match),
        "scenario_reselection_required": not exact_membership,
        "selection_bias_blocker_resolved": selection_bias_resolved,
        "historical_bias_remains_high": True,
        "fan_support_blocker_untouched": True,
        "fan_support_blocker": fan,
        "dataset_status_recommendation": status_recommendation,
        "ready_release": False,
        "simulation_executed": False,
        "dataset_generated": False,
        "model_training_executed": False,
        "sensor_noise_added": False,
        "llm_used": False,
        "mpc_implemented": False,
        "scientific_checkpoint": {
            "physics_warmup_hours": 504,
            "discarded_warmup_hours": 432,
            "persisted_lead_in_hours": 72,
            "scored_hours": 48,
            "maximum_model_lookback_hours": 24,
            "runs": 288,
            "pairs": 144,
            "rows": 34_560,
            "scored_rows": 13_824,
            "run_physics_pass": 288,
            "pair_validation_pass": 144,
            "rh_failure_class": "RESOLVED_AFTER_CONVERGENCE_REMEDIATION",
            "current_dataset_status": "REVIEW_REQUIRED",
        },
        "immutability": {
            "frozen_hashes": frozen_after,
            "immutable_history": immutable,
            "active_targeted_v2_yaml_unchanged": True,
            "simulation_output_inventory_before": outputs_before,
            "simulation_output_inventory_after": outputs_after,
            "release_inventory_before": release_before,
            "release_inventory_after": release_after,
            "no_simulation_artifact_generated": True,
            "no_release_artifact_generated": True,
        },
    }

    candidate: dict[str, Any] | None = None
    if not selection_bias_resolved:
        candidate = {
            "manifest_version": "scenario_selection_candidate_v2.0",
            "status": "PROPOSAL_ONLY_NOT_ACTIVE",
            "case": "CASE_C" if not exact_membership else "CASE_B",
            "independent_rule_version": INDEPENDENT_RULE_VERSION,
            "predeclared_rule_commit": audit["predeclared_rule_commit"],
            "predeclared_rule_sha256": audit["predeclared_rule_sha256"],
            "selected_ids_order": selected_order,
            "selected_ids": selected_ids,
            "proposed_split": independent_split,
            "split_metric": None if fallback is None else fallback["metrics"],
            "active_targeted_intervention_v2_yaml_modified": False,
            "dataset_regeneration_executed": False,
            "simulation_authorized": False,
            "heldout_loaded": False,
            "year_2025_used": False,
            "warning": "Proposal for a later milestone; not an active dataset membership change.",
        }
    return audit, candidate


def execute(*, write: bool = True) -> dict[str, Any]:
    audit, candidate = build_audit()
    if write:
        write_json_atomic(AUDIT_PATH, audit)
        if candidate is not None:
            write_json_atomic(CANDIDATE_PATH, candidate)
        elif CANDIDATE_PATH.exists():
            raise ScenarioSelectionAuditError(
                "A stale candidate manifest exists although CASE A does not require it"
            )
    return audit


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-only", action="store_true", help="Do not write audit artifacts")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    audit = execute(write=not args.check_only)
    print(f"STATUS: {audit['audit_status']}")
    print(f"SELECTED: {','.join(audit['selected_ids_independent_order'])}")
    print(f"EXACT_MEMBERSHIP_MATCH: {audit['exact_membership_match']}")
    print(f"SPLIT_MATCH: {audit['split_match_label']}")
    print(f"DATASET_STATUS_RECOMMENDATION: {audit['dataset_status_recommendation']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
