"""Milestone 07C-B1: audit the approved parameter-universe provenance.

This audit reads parameter metadata and already-persisted provenance evidence.
It never imports or calls the greenhouse simulator, reads held-out trajectories,
or uses simulator outcomes in parameter-space coverage or membership approval.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import statistics
from typing import Any

import scenario_selection_independence_audit as selection_audit


ROOT = Path(__file__).resolve().parent
ARTIFACT_DIR = ROOT / "artifacts" / "targeted_intervention_v2"
AUDIT_PATH = ARTIFACT_DIR / "parameter_universe_provenance_audit.json"
MEMBERSHIP_PATH = ARTIFACT_DIR / "approved_scenario_membership_v2.json"
V1_MANIFEST_PATH = ROOT / "final_approved_parameter_sets.csv"
V2_MANIFEST_PATH = ROOT / "final_approved_parameter_sets_v2.csv"
JOINT_SPACE_PATH = ROOT / "joint_parameter_space.yaml"
V1_PREFLIGHT_PATH = ROOT / "outputs" / "final_parameter_preflight" / "preflight_summary.json"
REPLACEMENT_ATTEMPTS_PATH = (
    ROOT / "outputs" / "seasonal_stress_preflight" / "replacement_candidate_attempts.csv"
)
REPLACEMENT_VALIDATION_DIR = ROOT / "outputs" / "seasonal_stress_preflight" / "validation"
SELECTION_AUDIT_PATH = ARTIFACT_DIR / "scenario_selection_independence_audit.json"
SELECTION_CANDIDATE_PATH = ARTIFACT_DIR / "scenario_selection_candidate_v2.json"
SPLIT_EVIDENCE_PATH = (
    ROOT / "artifacts" / "actuator_identifiability_audit" / "actuator_audit_manifest.json"
)
FULL_SUMMARY_PATH = ARTIFACT_DIR / "full" / "summary.json"
SUPPORT_PATH = ARTIFACT_DIR / "full" / "actuator_support_metrics.csv"
ACTIVE_CONFIG_PATH = ROOT / "targeted_intervention_v2.yaml"
SIMULATION_OUTPUT_PATH = ROOT / "outputs" / "targeted_intervention_v2"
RELEASE_PATH = ROOT / "dataset_release" / "targeted_intervention_v2"

AUDIT_VERSION = "parameter_universe_provenance_audit_v1.0"
MEMBERSHIP_VERSION = "approved_scenario_membership_v2.0"
EXPECTED_RULE_HASH = "fe678ac33adb68cddf92c34b928602f716f1c2bb488b4e7c2f60fea8ca2371ee"
EXPECTED_V1_HASH = "194779c518d07182811449838250b1ce13f62da5634ce50b7b2594fba8ece9b8"
EXPECTED_V2_HASH = "b619270408e95eeef350e3a1686d3c8691cf01d5b25428981e5116122f69131a"
EXPECTED_ACTIVE_CONFIG_HASH = "ecdbebbbb7ef1bd04679210415fbc789afd17b918a2a00ce8a7fb0ec55a9c803"

PARAMETER_COLUMNS = selection_audit.PARAMETER_COLUMNS
BOUNDS = selection_audit.BOUNDS


class ParameterUniverseAuditError(RuntimeError):
    """Raised when provenance is incomplete or a frozen invariant changes."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def parameter_record(row: Mapping[str, Any], identifier: str | None = None) -> dict[str, Any]:
    record: dict[str, Any] = {
        "parameter_set_id": identifier or str(row["parameter_set_id"]),
    }
    for column in PARAMETER_COLUMNS:
        value = float(row[column])
        if not math.isfinite(value):
            raise ParameterUniverseAuditError(f"Non-finite {column} in {record['parameter_set_id']}")
        record[column] = value
    return record


def validate_parameter_records(
    records: Sequence[Mapping[str, Any]], *, expected_count: int
) -> list[dict[str, Any]]:
    if len(records) != expected_count:
        raise ParameterUniverseAuditError(
            f"Expected {expected_count} parameter records, found {len(records)}"
        )
    normalized = [parameter_record(record) for record in records]
    identifiers = [str(record["parameter_set_id"]) for record in normalized]
    vectors = [tuple(float(record[column]) for column in PARAMETER_COLUMNS) for record in normalized]
    if len(set(identifiers)) != len(identifiers):
        raise ParameterUniverseAuditError("Duplicate parameter-set ID")
    if len(set(vectors)) != len(vectors):
        raise ParameterUniverseAuditError("Duplicate physical parameter vector")
    for record in normalized:
        for column in PARAMETER_COLUMNS:
            lower, upper = BOUNDS[column]
            value = float(record[column])
            if not lower <= value <= upper:
                raise ParameterUniverseAuditError(
                    f"{record['parameter_set_id']}: {column}={value} outside [{lower}, {upper}]"
                )
    return sorted(normalized, key=lambda record: str(record["parameter_set_id"]))


def normalized_vector(record: Mapping[str, Any]) -> tuple[float, ...]:
    return tuple(
        (float(record[column]) - BOUNDS[column][0])
        / (BOUNDS[column][1] - BOUNDS[column][0])
        for column in PARAMETER_COLUMNS
    )


def euclidean(left: Sequence[float], right: Sequence[float]) -> float:
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(left, right)))


def quantile(values: Sequence[float], probability: float) -> float:
    ordered = sorted(float(value) for value in values)
    if not ordered:
        raise ParameterUniverseAuditError("Cannot summarize an empty distribution")
    position = (len(ordered) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    fraction = position - lower
    return ordered[lower] * (1.0 - fraction) + ordered[upper] * fraction


def distribution(values: Sequence[float]) -> dict[str, float | int]:
    numbers = [float(value) for value in values]
    return {
        "count": len(numbers),
        "min": min(numbers),
        "p05": quantile(numbers, 0.05),
        "p25": quantile(numbers, 0.25),
        "median": statistics.median(numbers),
        "mean": statistics.fmean(numbers),
        "p75": quantile(numbers, 0.75),
        "p95": quantile(numbers, 0.95),
        "max": max(numbers),
    }


def set_metrics(records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    if len(records) < 2:
        raise ParameterUniverseAuditError("At least two records are required for coverage metrics")
    by_id = {str(record["parameter_set_id"]): normalized_vector(record) for record in records}
    identifiers = sorted(by_id)
    pairwise: list[float] = []
    nearest: dict[str, float] = {}
    for index, left_id in enumerate(identifiers):
        distances = [
            euclidean(by_id[left_id], by_id[right_id])
            for right_id in identifiers
            if right_id != left_id
        ]
        nearest[left_id] = min(distances)
        for right_id in identifiers[index + 1 :]:
            pairwise.append(euclidean(by_id[left_id], by_id[right_id]))
    largest_gap_id = min(
        (identifier for identifier, value in nearest.items() if math.isclose(value, max(nearest.values()), rel_tol=0.0, abs_tol=1e-15)),
        default="",
    )
    per_parameter: dict[str, Any] = {}
    for column in PARAMETER_COLUMNS:
        values = [float(record[column]) for record in records]
        lower, upper = BOUNDS[column]
        per_parameter[column] = {
            "min": min(values),
            "max": max(values),
            "span": max(values) - min(values),
            "normalized_min": (min(values) - lower) / (upper - lower),
            "normalized_max": (max(values) - lower) / (upper - lower),
            "normalized_span": (max(values) - min(values)) / (upper - lower),
            "normalized_mean": statistics.fmean(
                (value - lower) / (upper - lower) for value in values
            ),
        }
    return {
        "count": len(records),
        "parameter_columns": list(PARAMETER_COLUMNS),
        "outcome_fields_used": [],
        "per_parameter": per_parameter,
        "pairwise_normalized_distance": distribution(pairwise),
        "nearest_neighbor_normalized_distance": distribution(list(nearest.values())),
        "largest_nearest_neighbor_gap": {
            "parameter_set_id": largest_gap_id,
            "distance": nearest[largest_gap_id],
        },
    }


def empirical_coverage(
    reference: Sequence[Mapping[str, Any]], selected: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    selected_vectors = {
        str(record["parameter_set_id"]): normalized_vector(record) for record in selected
    }
    distances: dict[str, dict[str, Any]] = {}
    for record in reference:
        identifier = str(record["parameter_set_id"])
        vector = normalized_vector(record)
        nearest_id, nearest_distance = min(
            (
                (selected_id, euclidean(vector, selected_vector))
                for selected_id, selected_vector in selected_vectors.items()
            ),
            key=lambda item: (item[1], item[0]),
        )
        distances[identifier] = {
            "nearest_selected_id": nearest_id,
            "distance": nearest_distance,
        }
    radius_id = min(
        (
            identifier
            for identifier, item in distances.items()
            if math.isclose(
                float(item["distance"]),
                max(float(value["distance"]) for value in distances.values()),
                rel_tol=0.0,
                abs_tol=1e-15,
            )
        ),
        default="",
    )
    return {
        "reference_count": len(reference),
        "selected_count": len(selected),
        "coverage_radius": distances[radius_id]["distance"],
        "coverage_radius_reference_id": radius_id,
        "distance_distribution": distribution(
            [float(item["distance"]) for item in distances.values()]
        ),
        "distance_by_reference_id": distances,
    }


def nearest_to_reference(
    records: Sequence[Mapping[str, Any]], reference: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    reference_vectors = {
        str(record["parameter_set_id"]): normalized_vector(record) for record in reference
    }
    details: dict[str, Any] = {}
    for record in records:
        identifier = str(record["parameter_set_id"])
        vector = normalized_vector(record)
        nearest_id, distance = min(
            (
                (reference_id, euclidean(vector, reference_vector))
                for reference_id, reference_vector in reference_vectors.items()
            ),
            key=lambda item: (item[1], item[0]),
        )
        details[identifier] = {"nearest_reference_id": nearest_id, "distance": distance}
    return {
        "distance_distribution": distribution(
            [float(item["distance"]) for item in details.values()]
        ),
        "by_id": details,
    }


def inventory_digest(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"exists": False, "file_count": 0, "digest": None}
    records: list[str] = []
    for item in sorted(candidate for candidate in path.rglob("*") if candidate.is_file()):
        stat = item.stat()
        records.append(f"{item.relative_to(path).as_posix()}|{stat.st_size}|{stat.st_mtime_ns}")
    return {
        "exists": True,
        "file_count": len(records),
        "digest": hashlib.sha256("\n".join(records).encode("utf-8")).hexdigest(),
    }


def joint_rule_classification(joint_space: Mapping[str, Any]) -> list[dict[str, Any]]:
    classifications = {
        "couple_et_coefficients": {
            "classification": "PHYSICS_MOTIVATED",
            "basis": "k_R and k_D are one coupled reduced-form ET axis and are not separately identifiable",
        },
        "reject_low_cd_high_et_wedge": {
            "classification": "OUTCOME_SHAPED",
            "basis": "boundary was encoded directly from RH outcomes in interaction scenarios 001/009/010",
        },
        "reject_low_cd_high_irrigation_region": {
            "classification": "OUTCOME_SHAPED",
            "basis": "boundary was encoded directly from RH outcomes in interaction scenarios 004/008",
        },
        "reject_moderate_low_cd_wet_high_et_corner": {
            "classification": "OUTCOME_SHAPED",
            "basis": "corner was encoded directly from RH outcomes in interaction scenarios 011/009",
        },
        "post_sample_physics_gate": {
            "classification": "MIXED",
            "basis": "combines numerical, causal, conservation and soil guards with the project RH heuristic",
        },
    }
    observed_ids = {str(item["constraint_id"]) for item in joint_space["joint_constraints"]}
    if observed_ids != set(classifications):
        raise ParameterUniverseAuditError(
            f"Joint-rule inventory changed: {sorted(observed_ids)}"
        )
    results = []
    for item in joint_space["joint_constraints"]:
        identifier = str(item["constraint_id"])
        results.append(
            {
                "constraint_id": identifier,
                "status": item["status"],
                "classification": classifications[identifier]["classification"],
                "basis": classifications[identifier]["basis"],
                "declared_before_final_lhs_sampling": True,
                "declared_before_interaction_outcomes": False if identifier.startswith("reject_") else None,
                "git_history_evidence": (
                    "joint rule and interaction outcomes first appear together in commit b71d834; "
                    "the reject rule's own reason/evidence explicitly cites those outcomes"
                ),
            }
        )
    return results


def replacement_process_audit(attempts: Sequence[Mapping[str, str]]) -> dict[str, Any]:
    if len(attempts) != 29:
        raise ParameterUniverseAuditError(f"Expected 29 replacement attempts, found {len(attempts)}")
    raw_indices = [int(row["raw_candidate_index"]) for row in attempts]
    if raw_indices != list(range(24, 53)):
        raise ParameterUniverseAuditError("Replacement raw-candidate stream is not contiguous 24..52")
    result_counts: dict[str, int] = {}
    for row in attempts:
        result_counts[row["result"]] = result_counts.get(row["result"], 0) + 1
    expected = {
        "APPROVED_REPLACEMENT": 10,
        "REJECTED_JOINT_CONSTRAINT": 1,
        "REJECTED_SEASONAL_PREFLIGHT": 18,
    }
    if result_counts != expected:
        raise ParameterUniverseAuditError(f"Replacement outcome counts changed: {result_counts}")

    reason_counts: dict[str, int] = {}
    failed_details: list[dict[str, Any]] = []
    validation_reports = 0
    for row in attempts:
        if not bool(row["known_joint_constraint_pass"].lower() == "true"):
            continue
        raw_index = int(row["raw_candidate_index"])
        report_path = REPLACEMENT_VALIDATION_DIR / f"pa1_v2_trial_{raw_index:06d}.json"
        report = read_json(report_path)
        validation_reports += 1
        if row["result"] != "REJECTED_SEASONAL_PREFLIGHT":
            continue
        failed_windows = [window for window in report["windows"] if window["status"] == "FAIL"]
        categories: set[str] = set()
        for window in failed_windows:
            for reason in window["guard_violations"]:
                category = "RH_GUARD" if str(reason).startswith("RH=100") else "OTHER"
                categories.add(category)
        for category in categories:
            reason_counts[category] = reason_counts.get(category, 0) + 1
        failed_details.append(
            {
                "raw_candidate_index": raw_index,
                "failed_windows": [window["window_type"] for window in failed_windows],
                "reason_categories": sorted(categories),
            }
        )
    if validation_reports != 28 or reason_counts != {"RH_GUARD": 18}:
        raise ParameterUniverseAuditError(
            f"Replacement validation evidence incomplete: reports={validation_reports}, reasons={reason_counts}"
        )
    return {
        "policy": "continue_pa1_constrained_lhs_v1_after_raw_000023",
        "generator": "same deterministic LHS stream, seed 20260816, starting raw index 24",
        "candidate_attempts": len(attempts),
        "raw_candidate_range": [min(raw_indices), max(raw_indices)],
        "result_counts": result_counts,
        "approved_raw_candidate_indices": [
            int(row["raw_candidate_index"])
            for row in attempts
            if row["result"] == "APPROVED_REPLACEMENT"
        ],
        "stopping_condition": "stop after ten seasonal-preflight-passing replacements; hard raw-index bound 500",
        "generate_until_seasonal_preflight_pass": True,
        "outcomes_used": [
            "known joint-constraint PASS/FAIL",
            "five-window seasonal physics PASS/FAIL including the 5% RH guard",
        ],
        "candidate_rejection_evidence_complete": True,
        "seasonal_validation_reports_present": validation_reports,
        "joint_rejects_not_simulated": 1,
        "seasonal_rejection_reason_counts": reason_counts,
        "seasonal_rejection_details": failed_details,
        "approval_rate_all_attempts": 10 / 29,
        "approval_rate_simulated_attempts": 10 / 28,
        "classification": "OUTCOME_DEPENDENT",
    }


def fan_support_audit() -> dict[str, Any]:
    matches = [
        row
        for row in read_csv(SUPPORT_PATH)
        if row["split"] == "TRAIN" and row["actuator"] == "fan_state"
    ]
    if len(matches) != 1:
        raise ParameterUniverseAuditError("Historical TRAIN fan row is not unique")
    row = matches[0]
    if int(row["clean_3h_event_count"]) != 85 or row["status"] != "FAIL":
        raise ParameterUniverseAuditError("Historical fan blocker changed")
    return {
        "status": "UNCHANGED",
        "metric": "TRAIN fan clean_3h_event_count",
        "observed": 85,
        "required": 96,
        "scope": "OLD_SCENARIO_MEMBERSHIP_EVIDENCE_ONLY",
        "must_not_be_used_to_design_final_independent_8_fan_experiment": True,
    }


def verify_checkpoint() -> dict[str, Any]:
    historical_frozen = selection_audit.verify_frozen_hashes()
    observed = {
        "final_approved_parameter_sets.csv": sha256_file(V1_MANIFEST_PATH),
        "final_approved_parameter_sets_v2.csv": sha256_file(V2_MANIFEST_PATH),
        "targeted_intervention_v2.yaml": historical_frozen[
            "targeted_intervention_v2.yaml"
        ],
        "SCENARIO_SELECTION_RULE_V2.md": sha256_file(selection_audit.RULE_PATH),
    }
    expected = {
        "final_approved_parameter_sets.csv": EXPECTED_V1_HASH,
        "final_approved_parameter_sets_v2.csv": EXPECTED_V2_HASH,
        "targeted_intervention_v2.yaml": EXPECTED_ACTIVE_CONFIG_HASH,
        "SCENARIO_SELECTION_RULE_V2.md": EXPECTED_RULE_HASH,
    }
    if observed != expected:
        raise ParameterUniverseAuditError(f"Frozen checkpoint changed: {observed}")
    full = read_json(FULL_SUMMARY_PATH)
    required = {
        "status": "REVIEW_REQUIRED",
        "runs": 288,
        "pairs": 144,
        "rows": 34_560,
        "scored_rows": 13_824,
        "physics_warmup_hours": 504,
        "discarded_warmup_hours": 432,
        "persisted_lead_in_hours": 72,
        "scored_hours": 48,
        "maximum_model_lookback_hours": 24,
    }
    mismatches = {
        key: {"expected": value, "observed": full.get(key)}
        for key, value in required.items()
        if full.get(key) != value
    }
    if mismatches or not full["run_validation_pass"] or not full["pair_validation_pass"]:
        raise ParameterUniverseAuditError(f"07C-B1 checkpoint mismatch: {mismatches}")
    immutable = selection_audit.immutable_history_audit(full)
    if not immutable["all_match"]:
        raise ParameterUniverseAuditError("Immutable Canonical/V1/M07 history changed")
    return {
        "frozen_hashes": observed,
        "scientific_checkpoint": required,
        "run_validation_pass": True,
        "pair_validation_pass": True,
        "immutable_history": immutable,
    }


def build_audit() -> tuple[dict[str, Any], dict[str, Any]]:
    simulation_before = inventory_digest(SIMULATION_OUTPUT_PATH)
    release_before = inventory_digest(RELEASE_PATH)
    checkpoint = verify_checkpoint()
    selection_audit.validate_predeclared_bounds()

    v1_rows_raw = read_csv(V1_MANIFEST_PATH)
    v2_rows_raw = read_csv(V2_MANIFEST_PATH)
    v1_rows = validate_parameter_records(v1_rows_raw, expected_count=24)
    approved_rows = validate_parameter_records(v2_rows_raw, expected_count=24)
    approved_by_id = {str(row["parameter_set_id"]): row for row in approved_rows}

    split = read_json(SPLIT_EVIDENCE_PATH)
    development_ids = sorted(str(value) for value in split["active_development_scenario_ids"])
    heldout_ids = sorted(str(value) for value in split["held_out_scenario_ids_provenance_only"])
    if len(development_ids) != 20 or len(heldout_ids) != 4:
        raise ParameterUniverseAuditError("Development/held-out split is not 20/4")
    if set(development_ids) & set(heldout_ids):
        raise ParameterUniverseAuditError("Development/held-out split overlaps")
    if set(development_ids) | set(heldout_ids) != set(approved_by_id):
        raise ParameterUniverseAuditError("Development/held-out split does not cover approved 24")
    if split.get("held_out_paths_resolved") or split.get("held_out_csv_loaded"):
        raise ParameterUniverseAuditError("Held-out trajectory embargo evidence changed")
    development_rows = [approved_by_id[identifier] for identifier in development_ids]

    locked_audit = read_json(SELECTION_AUDIT_PATH)
    locked_candidate = read_json(SELECTION_CANDIDATE_PATH)
    if locked_candidate["case"] != "CASE_C" or locked_audit["audit_status"] != "AUDIT_COMPLETE":
        raise ParameterUniverseAuditError("07C-A CASE_C evidence changed")
    if locked_candidate["predeclared_rule_sha256"] != EXPECTED_RULE_HASH:
        raise ParameterUniverseAuditError("07C-A candidate rule hash changed")
    if locked_audit["predeclared_rule_sha256"] != EXPECTED_RULE_HASH:
        raise ParameterUniverseAuditError("07C-A audit rule hash changed")
    approved_ids = [str(value) for value in locked_candidate["selected_ids_order"]]
    if len(approved_ids) != 8 or len(set(approved_ids)) != 8:
        raise ParameterUniverseAuditError("Locked 07C-A selection is not eight unique IDs")
    if not set(approved_ids) <= set(development_ids):
        raise ParameterUniverseAuditError("Locked independent eight are outside development universe")
    independent_rows = [approved_by_id[identifier] for identifier in approved_ids]
    train_ids = [str(value) for value in locked_candidate["proposed_split"]["TRAIN"]]
    validation_ids = [str(value) for value in locked_candidate["proposed_split"]["VALIDATION"]]
    if len(train_ids) != 4 or len(validation_ids) != 4 or set(train_ids) & set(validation_ids):
        raise ParameterUniverseAuditError("Locked 07C-A split is not disjoint 4/4")
    if set(train_ids) | set(validation_ids) != set(approved_ids):
        raise ParameterUniverseAuditError("Locked 07C-A split does not cover selected eight")

    joint_space = read_json(JOINT_SPACE_PATH)
    joint_rules = joint_rule_classification(joint_space)
    v1_preflight = read_json(V1_PREFLIGHT_PATH)
    if not (
        v1_preflight["raw_candidates_generated"] == 23
        and v1_preflight["joint_constraint_rejects"] == 0
        and v1_preflight["preflight_rejects"] == 0
        and v1_preflight["final_approved"] == 24
    ):
        raise ParameterUniverseAuditError("V1 realized sampling/preflight evidence changed")

    attempts_raw = read_csv(REPLACEMENT_ATTEMPTS_PATH)
    replacement = replacement_process_audit(attempts_raw)
    attempt_records = [
        parameter_record(row, f"raw_lhs_{int(row['raw_candidate_index']):06d}")
        for row in attempts_raw
    ]
    observed_stream = validate_parameter_records(
        [
            parameter_record(
                row,
                "raw_lhs_000000"
                if str(row["parameter_set_id"]).endswith("baseline")
                else f"raw_lhs_{int(row['sampling_index']):06d}",
            )
            for row in v1_rows_raw
        ]
        + attempt_records,
        expected_count=53,
    )

    replacement_rows = [row for row in approved_rows if str(row["parameter_set_id"]).startswith("pa1_v2_replacement_")]
    retained_original_rows = [row for row in approved_rows if not str(row["parameter_set_id"]).startswith("pa1_v2_replacement_")]
    if len(replacement_rows) != 10 or len(retained_original_rows) != 14:
        raise ParameterUniverseAuditError("Final V2 composition is not 14 retained + 10 replacements")

    coverage_24 = set_metrics(approved_rows)
    coverage_20 = set_metrics(development_rows)
    coverage_8 = set_metrics(independent_rows)
    coverage_24["empirical_coverage_over_observed_raw_stream_0_to_52"] = empirical_coverage(
        observed_stream, approved_rows
    )
    coverage_20["empirical_coverage_over_approved_24"] = empirical_coverage(
        approved_rows, development_rows
    )
    coverage_8["empirical_coverage_over_development_20"] = empirical_coverage(
        development_rows, independent_rows
    )

    locked_coverage = locked_audit["coverage_metrics_independent"]
    recomputed_independent_radius = coverage_8["empirical_coverage_over_development_20"]["coverage_radius"]
    if not math.isclose(
        recomputed_independent_radius,
        float(locked_coverage["coverage_radius"]),
        rel_tol=0.0,
        abs_tol=1e-12,
    ):
        raise ParameterUniverseAuditError("Independent-eight coverage no longer matches 07C-A")

    original_metrics = set_metrics(v1_rows)
    observed_stream_metrics = set_metrics(observed_stream)
    replacement_relative = {
        "replacement_to_original_v1_nearest_distance": nearest_to_reference(replacement_rows, v1_rows),
        "replacement_group_metrics": set_metrics(replacement_rows),
        "retained_original_group_metrics": set_metrics(retained_original_rows),
        "normalized_mean_shift_v1_to_final_v2": {
            column: coverage_24["per_parameter"][column]["normalized_mean"]
            - original_metrics["per_parameter"][column]["normalized_mean"]
            for column in PARAMETER_COLUMNS
        },
    }

    parameter_bound_provenance = {
        "C_d": {
            "classification": "MIXED",
            "basis": "literature/geometry prior plus one-factor outcome qualification",
        },
        "eta_s": {
            "classification": "MIXED",
            "basis": "engineering/root-zone prior with upper subrange selected after temperature outcome",
        },
        "C_s_J_K": {
            "classification": "MIXED",
            "basis": "E8 thermal-lag engineering prior plus one-factor outcome qualification",
        },
        "irrigation_flow_L_h": {
            "classification": "MIXED",
            "basis": "hardware operating envelope plus one-factor outcome qualification",
        },
        "ET_scale": {
            "classification": "MIXED",
            "basis": "reduced-form ET prior/literature structure plus one-factor outcome qualification",
        },
    }

    generation_lineage = [
        {
            "stage": "PHYSICAL_PARAMETER_BOUNDS",
            "classification": "MIXED",
            "criterion": "five uncertain axes bounded by engineering/literature/hardware priors and pilot outcomes",
            "realized_effect": "defined the finite synthetic design domain",
        },
        {
            "stage": "DETERMINISTIC_CONSTRAINED_LHS_CANDIDATE_GENERATION",
            "classification": "INDEPENDENT",
            "criterion": "inverse triangular LHS, seed 20260816, batch size 23",
            "realized_effect": "baseline plus raw candidates 1..23",
        },
        {
            "stage": "JOINT_PARAMETER_RULES",
            "classification": "MIXED",
            "criterion": "one physics-motivated coupling rule plus three outcome-shaped exclusions and one mixed post-sample gate",
            "realized_effect": "zero joint rejects among raw candidates 1..23; one reject at raw 38 during replacement",
        },
        {
            "stage": "V1_JUNE_30_DAY_PREFLIGHT_APPROVAL",
            "classification": "OUTCOME_DEPENDENT",
            "criterion": "physics validators and project guards including RH saturation <=5%",
            "realized_effect": "zero rejects; all baseline+23 LHS samples retained",
        },
        {
            "stage": "V1_FULL_HORIZON_EXECUTION",
            "classification": "OUTCOME_DEPENDENT",
            "criterion": "retain the six completed full-horizon PASS sets as final authority",
            "realized_effect": "pa1_full_000_baseline through pa1_full_005 retained; run stopped on pa1_full_006 RH guard",
        },
        {
            "stage": "V1_SEASONAL_PREFLIGHT_FILTER",
            "classification": "OUTCOME_DEPENDENT",
            "criterion": "for V1 IDs outside full-horizon-authority six, keep only all-window seasonal PASS",
            "realized_effect": "8 retained and 10 rejected",
        },
        {
            "stage": "V2_REPLACEMENT_SEARCH",
            "classification": "OUTCOME_DEPENDENT",
            "criterion": "continue deterministic LHS until ten joint-valid seasonal PASS replacements are found",
            "realized_effect": "29 attempts: 10 approved, 18 RH seasonal rejects, 1 joint reject",
        },
        {
            "stage": "FINAL_APPROVED_PARAMETER_UNIVERSE_V2",
            "classification": "MIXED",
            "criterion": "FULL_HORIZON_PASS OR (joint rules PASS and all seasonal windows PASS)",
            "realized_effect": "24 unique in-bound vectors: 6 full-horizon authority + 8 seasonal V1 + 10 replacements",
        },
        {
            "stage": "07C_A_INDEPENDENT_TARGETED_SUBSET_AND_SPLIT",
            "classification": "INDEPENDENT_CONDITIONAL_ON_FIXED_LEGACY_UNIVERSE",
            "criterion": "locked parameter-only central-start maximin selector and deterministic balanced 4/4 split",
            "realized_effect": "eight IDs and split proposed without downstream outcomes",
        },
    ]

    simulation_after = inventory_digest(SIMULATION_OUTPUT_PATH)
    release_after = inventory_digest(RELEASE_PATH)
    if simulation_after != simulation_before:
        raise ParameterUniverseAuditError("Simulation output inventory changed during audit")
    if release_after != release_before:
        raise ParameterUniverseAuditError("Dataset release inventory changed during audit")
    verify_checkpoint()

    fan = fan_support_audit()
    allowed_claims = [
        "The selected scenarios provide deterministic parameter-space coverage within the legacy approved synthetic design universe.",
        "The dataset is a physics-informed synthetic experimental corpus for action-conditioned modeling within the selected PA1 simulator design domain.",
        "The 24-set universe is a fixed legacy design universe with documented outcome-dependent provenance.",
    ]
    forbidden_claims = [
        "The 24 scenarios are statistically representative of all real greenhouses.",
        "The scenarios are unbiased samples of the true PA1 parameter distribution.",
        "Physics PASS proves real-greenhouse validity.",
        "Coverage within the 24-set universe establishes external validity outside that universe.",
    ]
    limitations = [
        "The five parameter bounds are engineering/literature/hardware priors partly qualified by simulator outcomes; they are not calibrated population distributions.",
        "Ten of 24 final V2 parameter sets were obtained by an outcome-dependent generate-until-seasonal-PASS replacement process.",
        "All 18 simulated replacement rejections were caused by the project 5% RH saturation guard; the guard is a project heuristic, not a physical invariant.",
        "The final universe is not a random or statistically representative sample of real greenhouses or of a true PA1 parameter distribution.",
        "The independent selector removes outcome dependence only from the 8-of-20 membership decision, not from upstream construction of the 24-set universe.",
        "The approved independent eight have not yet been simulated under the final targeted intervention design.",
    ]

    audit: dict[str, Any] = {
        "audit_version": AUDIT_VERSION,
        "milestone": "07C-B1",
        "audit_status": "AUDIT_COMPLETE",
        "approved_parameter_count": len(approved_rows),
        "development_count": len(development_rows),
        "heldout_count": len(heldout_ids),
        "physical_parameter_domain": {
            "parameter_columns": list(PARAMETER_COLUMNS),
            "bounds": {
                column: {"lower": BOUNDS[column][0], "upper": BOUNDS[column][1]}
                for column in PARAMETER_COLUMNS
            },
            "bound_provenance": parameter_bound_provenance,
            "status": "BOUNDED_SYNTHETIC_DOMAIN_NOT_CALIBRATED_POPULATION_DOMAIN",
        },
        "generation_lineage": generation_lineage,
        "parameter_only_steps": [
            "DETERMINISTIC_CONSTRAINED_LHS_CANDIDATE_GENERATION",
            "07C_A_INDEPENDENT_TARGETED_SUBSET_AND_SPLIT",
        ],
        "outcome_dependent_steps": [
            "V1_JUNE_30_DAY_PREFLIGHT_APPROVAL",
            "V1_FULL_HORIZON_EXECUTION",
            "V1_SEASONAL_PREFLIGHT_FILTER",
            "V2_REPLACEMENT_SEARCH",
        ],
        "mixed_steps": [
            "PHYSICAL_PARAMETER_BOUNDS",
            "JOINT_PARAMETER_RULES",
            "FINAL_APPROVED_PARAMETER_UNIVERSE_V2",
        ],
        "v1_realized_sampling": {
            "sampling_method": v1_preflight["sampling_method"],
            "sampling_version": v1_preflight["sampling_version"],
            "sampling_seed": v1_preflight["sampling_seed"],
            "baseline_count": 1,
            "lhs_count": 23,
            "raw_candidates_generated": v1_preflight["raw_candidates_generated"],
            "joint_constraint_rejects": v1_preflight["joint_constraint_rejects"],
            "physics_preflight_rejects": v1_preflight["preflight_rejects"],
            "important_distinction": "approval policy was outcome-dependent, but no V1 candidate was actually removed or replaced",
        },
        "replacement_process": replacement,
        "joint_rule_classification": joint_rules,
        "upstream_bias_present": True,
        "upstream_bias_severity": "HIGH",
        "upstream_bias_scope": "HIGH_FOR_RANDOM_STATISTICAL_OR_EXTERNAL_VALIDITY_CLAIMS; DOCUMENTABLE_FOR_A_FIXED_LEVEL_3_SYNTHETIC_DESIGN_CORPUS",
        "selection_bias_within_24": "ADDRESSED_BY_LOCKED_07C_A_PARAMETER_ONLY_RULE_FOR_THE_8_OF_20_DECISION",
        "upstream_parameter_universe_bias": "PRESENT_AND_NOT_ERASED",
        "dataset_claim_level": "LEVEL_3",
        "dataset_claim_reason": "The defensible claim is a synthetic experimental corpus in a selected fixed PA1 simulator design domain, not statistical representation of real greenhouses.",
        "case": "U1_ACCEPT_WITH_LIMITATION",
        "upstream_parameter_universe_status": "ACCEPT_WITH_LIMITATION",
        "legacy_design_universe_accepted": True,
        "upstream_provenance_limitation": "DOCUMENTED",
        "upstream_provenance_blocker": "RESOLVED_FOR_CURRENT_CLAIM",
        "independent_8_approved": True,
        "approved_scenario_ids": approved_ids,
        "train_ids": train_ids,
        "validation_ids": validation_ids,
        "scenario_selection_rule_hash": EXPECTED_RULE_HASH,
        "scenario_selection_rule_version": locked_candidate["independent_rule_version"],
        "scenario_selection_rule_commit": locked_candidate["predeclared_rule_commit"],
        "scenario_selection_blocker": "RESOLVED_FOR_DECLARED_SYNTHETIC_DOMAIN",
        "allowed_claims": allowed_claims,
        "forbidden_claims": forbidden_claims,
        "limitations": limitations,
        "parameter_only_coverage": {
            "coverage_input_columns": list(PARAMETER_COLUMNS),
            "outcome_fields_used": [],
            "approved_24": coverage_24,
            "development_20": coverage_20,
            "independent_8_over_development_20": coverage_8,
            "original_v1_24": original_metrics,
            "observed_raw_stream_0_to_52": observed_stream_metrics,
            "replacement_position_and_clustering": replacement_relative,
            "coverage_radius_definition": "empirical maximum nearest-selected distance over the explicitly named finite reference set; not a continuous-domain covering guarantee",
        },
        "candidate_universe_version": {
            "manifest": V2_MANIFEST_PATH.name,
            "manifest_sha256": EXPECTED_V2_HASH,
            "approved_count": 24,
            "development_count": 20,
            "heldout_count": 4,
        },
        "heldout_ids_provenance_only": heldout_ids,
        "heldout_loaded": False,
        "heldout_trajectory_loaded": False,
        "heldout_parameter_metadata_used_for_approved_24_coverage": True,
        "year_2025_used": False,
        "fan_support_blocker_untouched": True,
        "fan_support_blocker": fan,
        "dataset_status_recommendation": "MORE_TARGETED_DATA_REQUIRED",
        "ready_release": False,
        "simulation_executed": False,
        "pilot_executed": False,
        "full_generation_executed": False,
        "dataset_generated": False,
        "model_training_executed": False,
        "sensor_noise_added": False,
        "llm_used": False,
        "mpc_implemented": False,
        "immutability": {
            **checkpoint,
            "simulation_output_inventory_before": simulation_before,
            "simulation_output_inventory_after": simulation_after,
            "release_inventory_before": release_before,
            "release_inventory_after": release_after,
            "active_dataset_unchanged": True,
            "active_yaml_unchanged": True,
            "no_simulation_artifact_generated": True,
            "no_release_artifact_generated": True,
        },
        "next_step_recommendation": "MILESTONE_07C_B2_ACTIVATE_LOCKED_MEMBERSHIP_AND_DESIGN_RULE_BASED_CLEAN_FAN_INTERVENTIONS_WITH_BOUNDED_PILOT",
    }

    membership: dict[str, Any] = {
        "manifest_version": MEMBERSHIP_VERSION,
        "status": "APPROVED_NOT_ACTIVE",
        "rule_version": locked_candidate["independent_rule_version"],
        "rule_hash": EXPECTED_RULE_HASH,
        "rule_commit": locked_candidate["predeclared_rule_commit"],
        "candidate_universe_version": "final_approved_parameter_sets_v2.csv@sha256:" + EXPECTED_V2_HASH,
        "approved_scenario_ids": approved_ids,
        "train_ids": train_ids,
        "validation_ids": validation_ids,
        "membership_source": "LOCKED_07C_A_CASE_C_PARAMETER_ONLY_SELECTOR_PROPOSAL_APPROVED_AFTER_07C_B1_U1",
        "split_source": "LOCKED_07C_A_PARAMETER_SPACE_BALANCE_PROPOSAL_APPROVED_WITHOUT_REOPTIMIZATION",
        "upstream_provenance_status": "ACCEPT_WITH_LIMITATION",
        "upstream_provenance_blocker": "RESOLVED_FOR_CURRENT_LEVEL_3_CLAIM",
        "limitations": limitations,
        "heldout_ids": heldout_ids,
        "heldout_loaded": False,
        "heldout_trajectory_loaded": False,
        "heldout_parameter_metadata_used_for_approved_24_audit": True,
        "year_2025_used": False,
        "active_generation_yaml_modified": False,
        "simulation_authorized_by_this_manifest": False,
        "dataset_status_recommendation": "MORE_TARGETED_DATA_REQUIRED",
        "ready_release": False,
    }
    return audit, membership


def execute(*, write: bool = True) -> dict[str, Any]:
    audit, membership = build_audit()
    if write:
        write_json_atomic(AUDIT_PATH, audit)
        write_json_atomic(MEMBERSHIP_PATH, membership)
    return audit


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-only", action="store_true", help="Do not write audit artifacts")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    audit = execute(write=not args.check_only)
    print(f"STATUS: {audit['audit_status']}")
    print(f"DECISION: {audit['case']}")
    print(f"INDEPENDENT_8_APPROVED: {audit['independent_8_approved']}")
    print(f"DATASET_STATUS_RECOMMENDATION: {audit['dataset_status_recommendation']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
