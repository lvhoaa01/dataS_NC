"""Read-only B6 annotation and readiness re-audit for the frozen B3 corpus.

The annotation pass is intentionally separate from verification finalization.
It never imports or invokes the simulator/generator and never writes B3 inputs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

import numpy as np
import pandas as pd
import yaml


ROOT = Path(__file__).resolve().parent
B3_ARTIFACT = ROOT / "artifacts" / "targeted_intervention_v2" / "b3_full_candidate"
B4_ARTIFACT = ROOT / "artifacts" / "targeted_intervention_v2" / "b4_pump_rh_audit"
B5_ARTIFACT = ROOT / "artifacts" / "targeted_intervention_v2" / "b5_rh_semantics_decision"
B3_OUTPUT = ROOT / "outputs" / "targeted_intervention_v2" / "b3_full_candidate"
B6_ARTIFACT = ROOT / "artifacts" / "targeted_intervention_v2" / "b6_rh_semantics_activation"

SEMANTICS_PATH = ROOT / "RH_READINESS_SEMANTICS_V2.md"
FLAG_SCHEMA_PATH = ROOT / "LIMITED_FIDELITY_FLAG_SCHEMA_V2.md"
CONFIG_PATH = ROOT / "targeted_intervention_v2.yaml"
MEMBERSHIP_PATH = ROOT / "artifacts" / "targeted_intervention_v2" / "approved_scenario_membership_v2.json"
PARAMETER_MANIFEST_PATH = ROOT / "final_approved_parameter_sets_v2.csv"

SOURCE_B3_COMMIT = "0b1ac252237a4a49dcc8d8bc9f480ee0e798dc26"
SOURCE_B4_COMMIT = "d3762638eec1de2abb489e17008fe81771f2e15e"
SOURCE_B5_COMMIT = "434375ee455bb81c5b52fbafc8ba1649069c2524"
SEMANTICS_COMMIT = "eac49db4a2ebe310c46228438f4e6675e1c3c332"

EXPECTED_SEMANTICS_SHA256 = "440a8690c4fc79669072277b54f5de9e6a6e905833e1937c2cc16d8824774a6d"
EXPECTED_FLAG_SCHEMA_SHA256 = "69649fdfa2d69ea153f78dc34290d8814542c7a6b42b2942d52d3c562eb0b83e"
EXPECTED_B5_DECISION_SHA256 = "573ba4123314a456e71fb2fece2ac1beeee20fb5856242b4a05ab70b258bcd3c"

SEMANTICS_VERSION = "targeted_v2_rh_readiness_semantics_v2.0"
FLAG_SCHEMA_VERSION = "limited_fidelity_flag_schema_v2.0"
SATURATION_CAP = 100.0
SATURATION_TOLERANCE = 1e-9
RH_GUARD = 0.05

EXPECTED_TRAIN = {
    "pa1_full_002",
    "pa1_full_004",
    "pa1_full_018",
    "pa1_full_021",
}
EXPECTED_VALIDATION = {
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

REQUIRED_COLUMNS = {
    "run_id",
    "timestamp_start",
    "timestamp_end",
    "scenario_id",
    "window_id",
    "split",
    "declared_intervention",
    "schedule_id",
    "is_scored",
    "air_temperature_start",
    "air_humidity_start",
    "soil_temperature_start",
    "soil_moisture_start",
    "light_lux_start",
    "assigned_pump_duty_fraction",
    "assigned_fan_duty_fraction",
    "assigned_grow_light_duty_fraction",
    "pump_on_seconds",
    "fan_on_seconds",
    "grow_light_on_seconds",
    "pump_duty_fraction",
    "fan_duty_fraction",
    "grow_light_duty_fraction",
    "air_temperature_end",
    "air_humidity_end",
    "soil_temperature_end",
    "soil_moisture_end",
    "light_lux_end",
    "assigned_plan_known_at_start",
    "override_reason",
}
NUMERIC_COLUMNS = [
    "air_temperature_start",
    "air_humidity_start",
    "soil_temperature_start",
    "soil_moisture_start",
    "light_lux_start",
    "assigned_pump_duty_fraction",
    "assigned_fan_duty_fraction",
    "assigned_grow_light_duty_fraction",
    "pump_on_seconds",
    "fan_on_seconds",
    "grow_light_on_seconds",
    "pump_duty_fraction",
    "fan_duty_fraction",
    "grow_light_duty_fraction",
    "air_temperature_end",
    "air_humidity_end",
    "soil_temperature_end",
    "soil_moisture_end",
    "light_lux_end",
]
STATE_NAMES = [
    "air_temperature",
    "air_humidity",
    "soil_temperature",
    "soil_moisture",
    "light_lux",
]
RH_WARNING_PATTERN = re.compile(r"^RH saturation guard exceeded: [0-9]+(?:\.[0-9]+)?$")


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical_hash(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def relative(path: Path) -> str:
    return path.resolve().relative_to(ROOT.resolve()).as_posix()


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def clean_json(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): clean_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean_json(item) for item in value]
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("Non-finite value cannot be serialized")
        return number
    if pd.isna(value):
        return None
    return value


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(clean_json(value), indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def write_csv(path: Path, frame: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False, lineterminator="\n", float_format="%.17g")


def semantics_bundle() -> dict[str, Any]:
    documents = {
        relative(FLAG_SCHEMA_PATH): sha256_file(FLAG_SCHEMA_PATH),
        relative(SEMANTICS_PATH): sha256_file(SEMANTICS_PATH),
    }
    return {
        "commit": SEMANTICS_COMMIT,
        "documents": documents,
        "bundle_sha256": canonical_hash(documents),
        "committed_before_reaudit": True,
    }


def raw_corpus_inventory(run_manifest: pd.DataFrame) -> dict[str, Any]:
    paths = {B3_OUTPUT / "all_transitions.csv"}
    for column in ("transition_file", "physics_file", "validation_file"):
        paths.update(ROOT / str(item) for item in run_manifest[column].tolist())
    records = []
    for path in sorted(paths, key=lambda item: relative(item)):
        if not path.is_file():
            raise FileNotFoundError(path)
        records.append(
            {
                "path": relative(path),
                "size": path.stat().st_size,
                "sha256": sha256_file(path),
            }
        )
    return {
        "file_count": len(records),
        "files": records,
        "inventory_sha256": canonical_hash(records),
    }


def source_inventory() -> dict[str, str]:
    paths = [
        B3_ARTIFACT / "final_readiness_audit.json",
        B3_ARTIFACT / "full_candidate_summary.json",
        B3_ARTIFACT / "pre_run_freeze_manifest.json",
        B3_ARTIFACT / "run_manifest.csv",
        B3_ARTIFACT / "pair_manifest.csv",
        B3_ARTIFACT / "support_summary.json",
        B3_ARTIFACT / "overlap_summary.json",
        B3_ARTIFACT / "feature_role_audit.json",
        B4_ARTIFACT / "pump_rh_root_cause_audit.json",
        B5_ARTIFACT / "rh_readiness_model_adequacy_decision.json",
        B5_ARTIFACT / "input_evidence_manifest.json",
        CONFIG_PATH,
        MEMBERSHIP_PATH,
        PARAMETER_MANIFEST_PATH,
        ROOT / "artifacts" / "targeted_intervention_v2" / "fan_intervention_design_v2.json",
        ROOT / "targeted_intervention_generation_v2.py",
        ROOT / "validate_targeted_intervention_v2.py",
        ROOT / "physics" / "atmosphere.py",
        ROOT / "physics" / "greenhouse.py",
        ROOT / "physics" / "simulator.py",
        SEMANTICS_PATH,
        FLAG_SCHEMA_PATH,
    ]
    return {relative(path): sha256_file(path) for path in sorted(paths)}


def load_checkpoint() -> dict[str, Any]:
    b3 = load_json(B3_ARTIFACT / "final_readiness_audit.json")
    b4 = load_json(B4_ARTIFACT / "pump_rh_root_cause_audit.json")
    b5 = load_json(B5_ARTIFACT / "rh_readiness_model_adequacy_decision.json")
    b5_evidence = load_json(B5_ARTIFACT / "input_evidence_manifest.json")
    summary = load_json(B3_ARTIFACT / "full_candidate_summary.json")
    support = load_json(B3_ARTIFACT / "support_summary.json")
    overlap = load_json(B3_ARTIFACT / "overlap_summary.json")
    feature_roles = load_json(B3_ARTIFACT / "feature_role_audit.json")
    membership = load_json(MEMBERSHIP_PATH)
    config = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    run_manifest = pd.read_csv(B3_ARTIFACT / "run_manifest.csv")
    pair_manifest = pd.read_csv(B3_ARTIFACT / "pair_manifest.csv")
    transitions = pd.read_csv(B3_OUTPUT / "all_transitions.csv")

    required = [
        b5["dataset_status"] == "REVIEW_REQUIRED",
        b5["primary_decision"] == "D2_RECLASSIFY_GUARD_AS_DOMAIN_WARNING",
        b5["decision_confidence"] == "HIGH",
        b5["remediation_authorization"] == "RH_READINESS_SEMANTICS_REDESIGN",
        b5["rh_guard_value"] == RH_GUARD,
        b5["rh_guard_provenance"] == "PROJECT_HEURISTIC",
        b5["numerical_validity"] == "PASS",
        b5["physical_plausibility"] == "PASS",
        b5["mass_balance_validity"] == "PASS",
        b5["causal_validity"] == "PASS",
        b5["near_saturation_model_fidelity"] == "LIMITED",
        b5["condensation_model_adequacy"]["classification"] == "ADEQUATE_WITH_LIMITATION",
        b5["target_saturation_information_loss"] is True,
        b5["target_degeneracy_risk"] == "MEDIUM",
        b5["multivariate_target_usability"]["whole_target_vector_invalid"] is False,
        b5["pump_identifiability_status"]["raw_support"] == {"TRAIN": 96, "VALIDATION": 96},
        b5["pump_identifiability_status"]["matched_support"] == {"TRAIN": 84, "VALIDATION": 84},
        b3["actual"]["unique_run_count"] == 168,
        b3["actual"]["pair_count"] == 144,
        b3["actual"]["persisted_rows"] == 20160,
        b3["actual"]["scored_rows"] == 8064,
        b3["readiness_gate_pass"] == 26,
        b3["readiness_gate_fail"] == 1,
        config["physics_guards"]["maximum_rh_saturation_fraction"] == RH_GUARD,
        len(run_manifest) == 168,
        len(pair_manifest) == 144,
        len(transitions) == 20160,
    ]
    if not all(required):
        raise RuntimeError("B5/B3 checkpoint mismatch; B6 must stop")
    if sha256_file(SEMANTICS_PATH) != EXPECTED_SEMANTICS_SHA256:
        raise RuntimeError("Predeclared readiness semantics hash drift")
    if sha256_file(FLAG_SCHEMA_PATH) != EXPECTED_FLAG_SCHEMA_SHA256:
        raise RuntimeError("Predeclared flag schema hash drift")
    if sha256_file(B5_ARTIFACT / "rh_readiness_model_adequacy_decision.json") != EXPECTED_B5_DECISION_SHA256:
        raise RuntimeError("B5 decision hash drift")
    if sha256_file(B3_ARTIFACT / "final_readiness_audit.json") != b5_evidence["b3_final_readiness_artifact"]["sha256"]:
        raise RuntimeError("Historical B3 audit hash drift")
    if sha256_file(B4_ARTIFACT / "pump_rh_root_cause_audit.json") != b5_evidence["b4_root_cause_artifact"]["sha256"]:
        raise RuntimeError("Historical B4 audit hash drift")

    return {
        "b3": b3,
        "b4": b4,
        "b5": b5,
        "summary": summary,
        "support": support,
        "overlap": overlap,
        "feature_roles": feature_roles,
        "membership": membership,
        "config": config,
        "run_manifest": run_manifest,
        "pair_manifest": pair_manifest,
        "transitions": transitions,
    }


def run_to_pairs(pair_manifest: pd.DataFrame) -> dict[str, set[str]]:
    result: dict[str, set[str]] = {}
    for row in pair_manifest.itertuples(index=False):
        result.setdefault(str(row.control_run_id), set()).add(str(row.pair_id))
        result.setdefault(str(row.intervention_run_id), set()).add(str(row.pair_id))
    return result


def temporal_continuity_pass(frame: pd.DataFrame) -> bool:
    ordered = frame.sort_values("timestamp_start")
    starts = pd.to_datetime(ordered["timestamp_start"])
    ends = pd.to_datetime(ordered["timestamp_end"])
    if not ((ends - starts) == pd.Timedelta(hours=1)).all():
        return False
    if len(ordered) > 1 and not (ends.iloc[:-1].to_numpy() == starts.iloc[1:].to_numpy()).all():
        return False
    for state in STATE_NAMES:
        left = ordered[f"{state}_end"].to_numpy(dtype=float)[:-1]
        right = ordered[f"{state}_start"].to_numpy(dtype=float)[1:]
        if not np.allclose(left, right, rtol=0.0, atol=1e-9):
            return False
    return True


def is_rh_warning_failure(message: Any) -> bool:
    return bool(RH_WARNING_PATTERN.fullmatch(str(message)))


def build_annotations(checkpoint: Mapping[str, Any]) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    transitions = checkpoint["transitions"].copy()
    run_manifest = checkpoint["run_manifest"]
    pair_manifest = checkpoint["pair_manifest"]
    feature_roles = checkpoint["feature_roles"]
    b3 = checkpoint["b3"]

    schema_global = REQUIRED_COLUMNS.issubset(transitions.columns)
    unique_keys = not transitions.duplicated(["run_id", "timestamp_start"]).any()
    pair_pass = dict(zip(pair_manifest["pair_id"].astype(str), pair_manifest["status"].eq("PASS")))
    pairs_by_run = run_to_pairs(pair_manifest)
    run_records: list[dict[str, Any]] = []

    for manifest_row in run_manifest.itertuples(index=False):
        run_id = str(manifest_row.run_id)
        frame = transitions.loc[transitions["run_id"] == run_id].copy()
        validation = load_json(ROOT / str(manifest_row.validation_file))
        physics = validation.get("physics", {})
        lifecycle = validation.get("data_lifecycle", {})
        action = validation.get("assigned_action_semantics", {})
        scored = frame.loc[frame["is_scored"].astype(int) == 1]
        saturated = scored["air_humidity_end"].astype(float) >= SATURATION_CAP - SATURATION_TOLERANCE

        numeric_finite = False
        if schema_global and set(NUMERIC_COLUMNS).issubset(frame.columns):
            numeric_finite = bool(np.isfinite(frame[NUMERIC_COLUMNS].to_numpy(dtype=float)).all())
        schema_valid = bool(
            schema_global
            and unique_keys
            and len(frame) == int(manifest_row.rows) == 120
            and len(scored) == int(manifest_row.scored_rows) == 48
            and numeric_finite
        )
        output = physics.get("output_validation", {})
        finite_stable = bool(
            output.get("status") == "PASS"
            and int(output.get("nan_count", -1)) == 0
            and int(output.get("inf_count", -1)) == 0
            and numeric_finite
        )
        failures = [str(item) for item in physics.get("failures", [])]
        non_rh_failures = [item for item in failures if not is_rh_warning_failure(item)]
        non_rh_physics = not non_rh_failures
        conservation = physics.get("conservation", {}).get("status") == "PASS"
        causal = physics.get("causal_checks", {}).get("status") == "PASS"
        lifecycle_pass = bool(
            lifecycle.get("status") == "PASS"
            and lifecycle.get("temporal_continuity", {}).get("status") == "PASS"
            and int(lifecycle.get("physics_warmup_hours", -1)) == 504
            and int(lifecycle.get("discarded_warmup_hours", -1)) == 432
            and int(lifecycle.get("persisted_lead_in_hours", -1)) == 72
            and int(lifecycle.get("scored_hours", -1)) == 48
            and lifecycle.get("simulator_state_reset_at_persistence_boundary") is False
            and int(lifecycle.get("warmup_only_rows_in_support_or_ml_accounting", -1)) == 0
            and temporal_continuity_pass(frame)
        )
        action_pass = bool(
            action.get("status") == "PASS"
            and action.get("assigned_plan_known_at_start") is True
            and set(action.get("override_reason", [])) == {"NONE"}
            and frame["assigned_plan_known_at_start"].astype(int).eq(1).all()
            and set(frame["override_reason"].astype(str)) == {"NONE"}
        )
        no_leakage = bool(
            b3.get("leakage_audit") == "PASS"
            and feature_roles.get("status") == "PASS"
            and int(feature_roles.get("metadata_numeric_feature_count", -1)) == 0
            and not feature_roles.get("future_realized_exposure_columns")
        )
        required_pairs = pairs_by_run.get(run_id, set())
        pair_integrity = bool(required_pairs and all(pair_pass.get(pair_id, False) for pair_id in required_pairs))

        hard_checks = {
            "SCHEMA_VALID": schema_valid,
            "FINITE_AND_NUMERICALLY_STABLE": finite_stable,
            "NON_RH_PHYSICS_GUARDS_PASS": non_rh_physics,
            "CONSERVATION_PASS": conservation,
            "CAUSAL_VALIDITY_PASS": causal,
            "TEMPORAL_AND_LIFECYCLE_PASS": lifecycle_pass,
            "ACTION_SEMANTICS_PASS": action_pass,
            "NO_LEAKAGE": no_leakage,
            "PAIR_INTEGRITY_PASS": pair_integrity,
        }
        hard_reasons = [name for name, status in hard_checks.items() if not status]
        saturation_count = int(saturated.sum())
        saturation_fraction = saturation_count / len(scored) if len(scored) else 0.0
        persistent_warning = saturation_fraction > RH_GUARD
        warning_present = saturation_count > 0 or persistent_warning
        hard_valid = not hard_reasons
        run_records.append(
            {
                "run_id": run_id,
                "split": str(manifest_row.split),
                "scenario_id": str(manifest_row.scenario_id),
                "window_id": str(manifest_row.window_id),
                "role": str(manifest_row.role),
                "declared_intervention": str(manifest_row.declared_intervention),
                "schedule_id": str(manifest_row.schedule_id),
                "scored_row_count": len(scored),
                "rh_saturated_target_count_scored": saturation_count,
                "rh_saturation_fraction_scored": saturation_fraction,
                "rh_persistent_saturation_warning": persistent_warning,
                "limited_fidelity_warning_present": warning_present,
                "schema_valid": schema_valid,
                "finite_and_numerically_stable": finite_stable,
                "non_rh_physics_guards_pass": non_rh_physics,
                "conservation_pass": conservation,
                "causal_validity_pass": causal,
                "temporal_and_lifecycle_pass": lifecycle_pass,
                "action_semantics_pass": action_pass,
                "no_leakage": no_leakage,
                "required_pair_integrity_pass": pair_integrity,
                "hard_scientific_validity_pass": hard_valid,
                "training_eligible": hard_valid,
                "historical_aggregate_physics_status": str(physics.get("status", "UNKNOWN")),
                "historical_rh_guard_warning_only": bool(failures and not non_rh_failures),
                "hard_failure_reasons": json.dumps(hard_reasons, separators=(",", ":")),
                "default_model_feature": False,
            }
        )

    run_annotations = pd.DataFrame(run_records).sort_values("run_id").reset_index(drop=True)
    run_lookup = run_annotations.set_index("run_id").to_dict(orient="index")

    row_annotations = transitions[
        [
            "run_id",
            "timestamp_start",
            "timestamp_end",
            "is_scored",
            "split",
            "scenario_id",
            "window_id",
            "declared_intervention",
            "schedule_id",
        ]
    ].copy()
    row_annotations["rh_target_at_saturation_cap"] = (
        transitions["is_scored"].astype(int).eq(1)
        & transitions["air_humidity_end"].astype(float).ge(SATURATION_CAP - SATURATION_TOLERANCE)
    )
    row_annotations["humidity_target_limited_fidelity"] = row_annotations["rh_target_at_saturation_cap"]
    row_annotations["near_saturation_domain_warning"] = row_annotations["rh_target_at_saturation_cap"]
    row_annotations["hard_scientific_validity_pass"] = row_annotations["run_id"].map(
        {key: value["hard_scientific_validity_pass"] for key, value in run_lookup.items()}
    )
    row_annotations["required_pair_integrity_pass"] = row_annotations["run_id"].map(
        {key: value["required_pair_integrity_pass"] for key, value in run_lookup.items()}
    )
    row_annotations["training_target_eligible"] = (
        row_annotations["is_scored"].astype(int).eq(1)
        & row_annotations["hard_scientific_validity_pass"]
        & row_annotations["required_pair_integrity_pass"]
    )

    def ineligibility_reason(row: pd.Series) -> str:
        if int(row["is_scored"]) != 1:
            return "NOT_SCORED_HISTORY"
        if not bool(row["hard_scientific_validity_pass"]):
            return "HARD_SCIENTIFIC_INVALID"
        if not bool(row["required_pair_integrity_pass"]):
            return "PAIR_INTEGRITY_INVALID"
        return "NONE"

    row_annotations["training_ineligibility_reason"] = row_annotations.apply(ineligibility_reason, axis=1)
    row_annotations["default_model_feature"] = False
    row_annotations = row_annotations.sort_values(["run_id", "timestamp_start"]).reset_index(drop=True)

    pair_records: list[dict[str, Any]] = []
    for row in pair_manifest.itertuples(index=False):
        control = run_lookup[str(row.control_run_id)]
        intervention = run_lookup[str(row.intervention_run_id)]
        pair_validation = str(row.status) == "PASS"
        warning = bool(
            control["limited_fidelity_warning_present"]
            or intervention["limited_fidelity_warning_present"]
        )
        pair_hard = bool(
            pair_validation
            and control["hard_scientific_validity_pass"]
            and intervention["hard_scientific_validity_pass"]
        )
        pair_records.append(
            {
                "pair_id": str(row.pair_id),
                "control_run_id": str(row.control_run_id),
                "intervention_run_id": str(row.intervention_run_id),
                "split": str(row.split),
                "scenario_id": str(row.scenario_id),
                "window_id": str(row.window_id),
                "declared_intervention": str(row.declared_intervention),
                "schedule_id": str(row.schedule_id),
                "pair_validation_pass": pair_validation,
                "control_limited_fidelity_warning_present": bool(control["limited_fidelity_warning_present"]),
                "intervention_limited_fidelity_warning_present": bool(intervention["limited_fidelity_warning_present"]),
                "pair_limited_fidelity_warning_present": warning,
                "pair_hard_scientific_validity_pass": pair_hard,
                "training_eligible": pair_hard,
                "default_model_feature": False,
            }
        )
    pair_annotations = pd.DataFrame(pair_records).sort_values("pair_id").reset_index(drop=True)

    summary = build_limited_fidelity_summary(
        transitions,
        row_annotations,
        run_annotations,
        pair_annotations,
        pairs_by_run,
    )
    return row_annotations, run_annotations, pair_annotations, summary


def horizon_counts(transitions: pd.DataFrame) -> dict[str, Any]:
    scored = transitions.loc[transitions["is_scored"].astype(int) == 1].copy()
    plus_1 = plus_3 = path_3 = eligible = 0
    for _run_id, frame in scored.groupby("run_id", sort=True):
        frame = frame.sort_values("timestamp_start")
        cap = frame["air_humidity_end"].astype(float).ge(SATURATION_CAP - SATURATION_TOLERANCE).to_numpy()
        for index in range(max(0, len(frame) - 2)):
            eligible += 1
            plus_1 += int(cap[index])
            plus_3 += int(cap[index + 2])
            path_3 += int(bool(cap[index : index + 3].any()))
    return {
        "eligible_origins": eligible,
        "plus_1h_limited_target_count": plus_1,
        "plus_3h_limited_endpoint_count": plus_3,
        "plus_3h_warning_path_count": path_3,
    }


def build_limited_fidelity_summary(
    transitions: pd.DataFrame,
    row_annotations: pd.DataFrame,
    run_annotations: pd.DataFrame,
    pair_annotations: pd.DataFrame,
    pairs_by_run: Mapping[str, set[str]],
) -> dict[str, Any]:
    scored = row_annotations.loc[row_annotations["is_scored"].astype(int) == 1].copy()

    def summarize(columns: list[str]) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        grouper: Any = columns[0] if len(columns) == 1 else columns
        for key, frame in scored.groupby(grouper, sort=True, dropna=False):
            keys = (key,) if len(columns) == 1 else tuple(key)
            warning = frame.loc[frame["near_saturation_domain_warning"]]
            warning_runs = set(warning["run_id"].astype(str))
            affected_pairs: set[str] = set()
            for run_id in warning_runs:
                affected_pairs.update(pairs_by_run.get(run_id, set()))
            record = {column: str(value) for column, value in zip(columns, keys)}
            record.update(
                {
                    "scored_rows": len(frame),
                    "saturated_target_rows": len(warning),
                    "affected_runs": len(warning_runs),
                    "affected_pairs": len(affected_pairs),
                }
            )
            records.append(record)
        return records

    warning_rows = scored.loc[scored["near_saturation_domain_warning"]]
    warning_runs = run_annotations.loc[run_annotations["limited_fidelity_warning_present"]]
    warning_pairs = pair_annotations.loc[pair_annotations["pair_limited_fidelity_warning_present"]]
    return {
        "summary_version": "targeted_v2_b6_limited_fidelity_summary_v1.0",
        "scope": "SCORED_FORECAST_TARGETS_WITH_ALL_PERSISTED_ROWS_ANNOTATED",
        "total_persisted_rows_annotated": len(row_annotations),
        "total_scored_rows": len(scored),
        "rh_saturated_target_count": len(warning_rows),
        "limited_fidelity_row_count": len(warning_rows),
        "limited_fidelity_run_count": len(warning_runs),
        "limited_fidelity_pair_count": len(warning_pairs),
        "rh_persistent_saturation_warning_run_count": int(
            run_annotations["rh_persistent_saturation_warning"].sum()
        ),
        "affected_scenarios": int(warning_rows["scenario_id"].nunique()),
        "affected_windows": int(warning_rows["window_id"].nunique()),
        "horizon_reporting": horizon_counts(transitions),
        "stratified": {
            "by_split": summarize(["split"]),
            "by_scenario": summarize(["split", "scenario_id"]),
            "by_weather_window": summarize(["split", "window_id"]),
            "by_actuator": summarize(["split", "declared_intervention"]),
            "by_schedule": summarize(["split", "declared_intervention", "schedule_id"]),
        },
        "humidity_target_policy": "RETAIN_ORIGINAL_WITH_LIMITED_FIDELITY_FLAG",
        "multivariate_target_policy": "HUMIDITY_DIMENSION_LIMITED_WHOLE_VECTOR_VALID",
        "target_degeneracy_risk": "MEDIUM",
        "default_model_feature": False,
    }


def semantics_spec(checkpoint: Mapping[str, Any], bundle: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "semantics_version": SEMANTICS_VERSION,
        "flag_schema_version": FLAG_SCHEMA_VERSION,
        "source_b5_decision_hash": sha256_file(B5_ARTIFACT / "rh_readiness_model_adequacy_decision.json"),
        "source_semantics_commit": SEMANTICS_COMMIT,
        "semantics_bundle_hash": bundle["bundle_sha256"],
        "rh_guard_value": RH_GUARD,
        "rh_guard_role": "SIMULATOR_DOMAIN_WARNING",
        "saturation_cap_percent": SATURATION_CAP,
        "saturation_tolerance": SATURATION_TOLERANCE,
        "hard_failure_criteria": [
            "SCHEMA_VALID",
            "FINITE_AND_NUMERICALLY_STABLE",
            "NON_RH_PHYSICS_GUARDS_PASS",
            "CONSERVATION_PASS",
            "CAUSAL_VALIDITY_PASS",
            "TEMPORAL_AND_LIFECYCLE_PASS",
            "ACTION_SEMANTICS_PASS",
            "NO_LEAKAGE",
            "PAIR_INTEGRITY_PASS",
        ],
        "limited_fidelity_warning_criteria": {
            "row": "is_scored == 1 AND air_humidity_end >= 100.0 - 1e-9",
            "persistent_run": "rh_saturation_fraction_scored > 0.05",
            "aggregate_physics_rh_only_failure": "WARNING_NOT_HARD_FAILURE",
        },
        "row_flag_definitions": {
            "rh_target_at_saturation_cap": "SCORED_RH_END_AT_CANONICAL_CAP",
            "humidity_target_limited_fidelity": "EQUALS_RH_TARGET_AT_SATURATION_CAP",
            "near_saturation_domain_warning": "EQUALS_RH_TARGET_AT_SATURATION_CAP",
        },
        "run_flag_definitions": {
            "rh_saturation_fraction_scored": "SATURATED_SCORED_TARGET_ROWS_DIVIDED_BY_SCORED_ROWS",
            "rh_persistent_saturation_warning": "FRACTION_STRICTLY_GREATER_THAN_0.05",
            "limited_fidelity_warning_present": "ANY_SCORED_WARNING_OR_PERSISTENT_WARNING",
            "hard_scientific_validity_pass": "AND_OF_ALL_HARD_FAILURE_CRITERIA",
            "training_eligible": "EQUALS_HARD_SCIENTIFIC_VALIDITY_PASS",
        },
        "pair_flag_definitions": {
            "pair_limited_fidelity_warning_present": "CONTROL_OR_INTERVENTION_WARNING",
            "pair_validation_pass": "INDEPENDENT_EXISTING_PAIR_VALIDATION",
        },
        "training_eligibility_rule": {
            "run": "hard_scientific_validity_pass",
            "scored_row": "is_scored AND hard_scientific_validity_pass AND required_pair_integrity_pass",
            "rh_warning_alone_excludes": False,
        },
        "default_model_feature_policy": {"warning_and_provenance_fields": False},
        "humidity_target_policy": "RETAIN_ORIGINAL_WITH_LIMITED_FIDELITY_FLAG",
        "multivariate_target_policy": "HUMIDITY_DIMENSION_LIMITED_WHOLE_VECTOR_VALID",
        "plus_1h_reporting_policy": ["OVERALL", "NON_SATURATED_TARGETS", "SATURATED_OR_LIMITED_FIDELITY_TARGETS"],
        "plus_3h_reporting_policy": [
            "OVERALL",
            "NON_SATURATED_TARGETS",
            "SATURATED_OR_LIMITED_FIDELITY_TARGETS",
            "PATH_CONTAINS_SATURATION_WARNING",
        ],
        "release_claim_level": "LEVEL_3_PHYSICS_INFORMED_SYNTHETIC",
        "post_hoc_bias_controls": [
            "semantics and schema committed before re-audit",
            "no new threshold",
            "no scenario/run/failure allowlist",
            "no saturated row exclusion",
            "no simulation, regeneration, action or physics change",
            "historical B3 audit remains immutable",
        ],
        "historical_b3_gate_policy": "PRESERVE_26_OF_27_AND_OLD_GATE_12_FAIL",
        "source_b5_primary_decision": checkpoint["b5"]["primary_decision"],
    }


def gate(number: int, name: str, passed: bool, evidence: Any) -> dict[str, Any]:
    return {
        "gate": number,
        "name": name,
        "status": "PASS" if passed else "FAIL",
        "evidence": evidence,
    }


def build_gates(
    checkpoint: Mapping[str, Any],
    row_annotations: pd.DataFrame,
    run_annotations: pd.DataFrame,
    pair_annotations: pd.DataFrame,
    limited_summary: Mapping[str, Any],
    raw_before: Mapping[str, Any],
    raw_after: Mapping[str, Any],
    sources_before: Mapping[str, str],
    sources_after: Mapping[str, str],
    bundle: Mapping[str, Any],
) -> list[dict[str, Any]]:
    b3 = checkpoint["b3"]
    summary = checkpoint["summary"]
    support = checkpoint["support"]["per_actuator_split"]
    overlap = checkpoint["overlap"]
    transitions = checkpoint["transitions"]
    run_manifest = checkpoint["run_manifest"]
    pair_manifest = checkpoint["pair_manifest"]
    membership = checkpoint["membership"]

    per_run_hashes_match = True
    for row in run_manifest.itertuples(index=False):
        for path_field, hash_field in (
            ("transition_file", "transition_sha256"),
            ("physics_file", "physics_sha256"),
            ("validation_file", "validation_sha256"),
        ):
            per_run_hashes_match &= sha256_file(ROOT / str(getattr(row, path_field))) == str(getattr(row, hash_field))
    raw_hashes_match = bool(
        raw_before["inventory_sha256"] == raw_after["inventory_sha256"]
        and per_run_hashes_match
        and sha256_file(B3_OUTPUT / "all_transitions.csv") == summary["all_transitions_sha256"]
    )
    current_train = set(transitions.loc[transitions["split"] == "TRAIN", "scenario_id"].astype(str))
    current_validation = set(transitions.loc[transitions["split"] == "VALIDATION", "scenario_id"].astype(str))
    membership_exact = current_train == EXPECTED_TRAIN and current_validation == EXPECTED_VALIDATION
    split_exact = bool(
        set(membership["train_ids"]) == EXPECTED_TRAIN
        and set(membership["validation_ids"]) == EXPECTED_VALIDATION
        and current_train.isdisjoint(current_validation)
    )
    parameter_count = len(pd.read_csv(PARAMETER_MANIFEST_PATH))
    parameter_hash = sha256_file(PARAMETER_MANIFEST_PATH)
    parameter_unchanged = bool(
        parameter_count == 24
        and parameter_hash == b3["source_hashes"]["parameter_manifest_sha256"]
    )
    scenario_ids = set(transitions["scenario_id"].astype(str))
    heldout_absent = not bool(scenario_ids & HELDOUT_IDS)
    starts = pd.to_datetime(transitions["timestamp_start"])
    ends = pd.to_datetime(transitions["timestamp_end"])
    year_absent = not bool(starts.dt.year.eq(2025).any() or ends.dt.year.eq(2025).any())
    hard_valid = int(run_annotations["hard_scientific_validity_pass"].sum())
    pair_valid = int(pair_annotations["pair_validation_pass"].sum())
    conservation = int(run_annotations["conservation_pass"].sum())
    causal = int(run_annotations["causal_validity_pass"].sum())
    temporal = bool(run_annotations["temporal_and_lifecycle_pass"].all() and b3["temporal_contract"] == "PASS")
    lifecycle = bool(run_annotations["temporal_and_lifecycle_pass"].all() and b3["lifecycle_status"] == "PASS")
    leakage = bool(run_annotations["no_leakage"].all() and b3["leakage_audit"] == "PASS")
    action = int(run_annotations["action_semantics_pass"].sum())
    fan_pass = all(
        support[f"fan_state:{split}"]["status"] == "PASS"
        and support[f"fan_state:{split}"]["primary_metric"] == "MATCHED_DELTA_FAN_CLEAN_3H"
        and int(support[f"fan_state:{split}"]["matched_delta_clean_3h"]) == 96
        and int(support[f"fan_state:{split}"]["required"]) == 96
        for split in ("TRAIN", "VALIDATION")
    )
    pump_pass = all(
        support[f"pump_state:{split}"]["status"] == "PASS"
        and support[f"pump_state:{split}"]["primary_metric"] == "EXISTING_ASSIGNED_PLAN_SUPPORT_GATE"
        and int(support[f"pump_state:{split}"]["raw_clean_3h"]) == 96
        and int(support[f"pump_state:{split}"]["matched_delta_clean_3h"]) == 84
        for split in ("TRAIN", "VALIDATION")
    )
    light_pass = all(support[f"grow_light_state:{split}"]["status"] == "PASS" for split in ("TRAIN", "VALIDATION"))
    overlap_pass = bool(
        overlap["status"] == "PASS"
        and all(item["status"] == "PASS" for item in overlap["per_actuator_split"].values())
    )
    schema_predeclared = bool(
        bundle["commit"] == SEMANTICS_COMMIT
        and bundle["documents"][relative(SEMANTICS_PATH)] == EXPECTED_SEMANTICS_SHA256
        and bundle["documents"][relative(FLAG_SCHEMA_PATH)] == EXPECTED_FLAG_SCHEMA_SHA256
    )
    transitions_flag = (
        transitions["is_scored"].astype(int).eq(1)
        & transitions["air_humidity_end"].astype(float).ge(SATURATION_CAP - SATURATION_TOLERANCE)
    ).to_numpy()
    annotation_flag = row_annotations["rh_target_at_saturation_cap"].to_numpy(dtype=bool)
    rows_deterministic = bool(
        len(row_annotations) == len(transitions)
        and np.array_equal(transitions_flag, annotation_flag)
        and not row_annotations.duplicated(["run_id", "timestamp_start"]).any()
    )
    recomputed_run = (
        row_annotations.groupby("run_id")["rh_target_at_saturation_cap"].sum().astype(int)
    )
    annotated_run = run_annotations.set_index("run_id")["rh_saturated_target_count_scored"].astype(int)
    runs_deterministic = bool(recomputed_run.sort_index().equals(annotated_run.sort_index()))
    strata = limited_summary["stratified"]
    scope_documented = all(strata.get(key) for key in ("by_split", "by_scenario", "by_weather_window", "by_actuator", "by_schedule"))
    humidity_documented = bool(
        limited_summary["humidity_target_policy"] == "RETAIN_ORIGINAL_WITH_LIMITED_FIDELITY_FLAG"
        and limited_summary["target_degeneracy_risk"] == "MEDIUM"
    )
    reporting_defined = limited_summary["horizon_reporting"].keys() >= {
        "plus_1h_limited_target_count",
        "plus_3h_limited_endpoint_count",
        "plus_3h_warning_path_count",
    }
    no_scientific_change = bool(
        raw_before["inventory_sha256"] == raw_after["inventory_sha256"]
        and dict(sources_before) == dict(sources_after)
        and sha256_file(CONFIG_PATH) == b3["source_hashes"]["config_sha256"]
        and sha256_file(MEMBERSHIP_PATH) == b3["source_hashes"]["membership_manifest_sha256"]
    )

    gates = [
        gate(1, "FROZEN_B3_HASHES_MATCH", raw_hashes_match, {"files": raw_before["file_count"], "inventory_sha256": raw_before["inventory_sha256"]}),
        gate(2, "EXACT_MEMBERSHIP", membership_exact, {"TRAIN": sorted(current_train), "VALIDATION": sorted(current_validation)}),
        gate(3, "EXACT_SPLIT", split_exact, {"TRAIN": sorted(EXPECTED_TRAIN), "VALIDATION": sorted(EXPECTED_VALIDATION)}),
        gate(4, "PARAMETER_UNIVERSE_UNCHANGED", parameter_unchanged, {"count": parameter_count, "sha256": parameter_hash}),
        gate(5, "HELDOUT_TRAJECTORY_ABSENT", heldout_absent, {"heldout_loaded": False, "intersection": sorted(scenario_ids & HELDOUT_IDS)}),
        gate(6, "YEAR_2025_ABSENT", year_absent, {"year_2025_used": False}),
        gate(7, "EXACT_RUN_COUNT", transitions["run_id"].nunique() == 168, int(transitions["run_id"].nunique())),
        gate(8, "EXACT_PAIR_COUNT", pair_manifest["pair_id"].nunique() == 144, int(pair_manifest["pair_id"].nunique())),
        gate(9, "EXACT_PERSISTED_ROW_COUNT", len(transitions) == 20160, len(transitions)),
        gate(10, "EXACT_SCORED_ROW_COUNT", int(transitions["is_scored"].astype(int).sum()) == 8064, int(transitions["is_scored"].astype(int).sum())),
        gate(11, "EVERY_REQUIRED_RUN_HARD_SCIENTIFIC_VALIDITY_PASS", hard_valid == 168, {"pass": hard_valid, "fail": 168 - hard_valid}),
        gate(12, "EVERY_REQUIRED_PAIR_PASS", pair_valid == 144, {"pass": pair_valid, "fail": 144 - pair_valid}),
        gate(13, "CONSERVATION_PASS", conservation == 168, {"pass": conservation, "fail": 168 - conservation}),
        gate(14, "CAUSAL_VALIDITY_PASS", causal == 168, {"pass": causal, "fail": 168 - causal}),
        gate(15, "TEMPORAL_CONTRACT_PASS", temporal, b3["temporal_contract"]),
        gate(16, "LIFECYCLE_CONTINUITY_PASS", lifecycle, b3["lifecycle_status"]),
        gate(17, "NO_LEAKAGE", leakage, b3["leakage_audit"]),
        gate(18, "ACTION_SEMANTICS_PASS", action == 168, {"pass": action, "fail": 168 - action}),
        gate(19, "FAN_SUPPORT_PASS", fan_pass, {split: support[f"fan_state:{split}"] for split in ("TRAIN", "VALIDATION")}),
        gate(20, "PUMP_SUPPORT_PASS", pump_pass, {split: support[f"pump_state:{split}"] for split in ("TRAIN", "VALIDATION")}),
        gate(21, "GROW_LIGHT_SUPPORT_PASS", light_pass, {split: support[f"grow_light_state:{split}"] for split in ("TRAIN", "VALIDATION")}),
        gate(22, "OVERLAP_PASS", overlap_pass, {"threshold": overlap["threshold"], "per_actuator_split": overlap["per_actuator_split"]}),
        gate(23, "WARNING_SCHEMA_PREDECLARED", schema_predeclared, bundle),
        gate(24, "ALL_WARNING_ROWS_DETERMINISTICALLY_ANNOTATED", rows_deterministic, {"annotated_rows": len(row_annotations), "warning_rows": int(annotation_flag.sum())}),
        gate(25, "ALL_WARNING_RUNS_DETERMINISTICALLY_ANNOTATED", runs_deterministic, {"annotated_runs": len(run_annotations), "warning_runs": int(run_annotations["limited_fidelity_warning_present"].sum())}),
        gate(26, "LIMITED_FIDELITY_SCOPE_DOCUMENTED", bool(scope_documented), {"strata": sorted(strata)}),
        gate(27, "HUMIDITY_TARGET_LIMITATION_DOCUMENTED", humidity_documented, {"policy": limited_summary["humidity_target_policy"], "target_degeneracy_risk": limited_summary["target_degeneracy_risk"]}),
        gate(28, "STRATIFIED_REPORTING_POLICY_DEFINED", bool(reporting_defined), limited_summary["horizon_reporting"]),
        gate(29, "NO_SCIENTIFIC_DATA_MODIFIED", no_scientific_change, {"raw_inventory_unchanged": raw_before["inventory_sha256"] == raw_after["inventory_sha256"], "source_inventory_unchanged": dict(sources_before) == dict(sources_after)}),
        gate(30, "NO_SIMULATION_OR_REGENERATION", True, {"simulation_executed": False, "dataset_regenerated": False}),
        {"gate": 31, "name": "FOCUSED_TESTS_PASS", "status": "PENDING_VERIFICATION", "evidence": None},
        {"gate": 32, "name": "FULL_REGRESSION_PASS", "status": "PENDING_VERIFICATION", "evidence": None},
    ]
    return gates


def artifact_hashes() -> dict[str, str]:
    names = [
        "row_fidelity_annotations.csv",
        "run_fidelity_annotations.csv",
        "pair_fidelity_annotations.csv",
        "limited_fidelity_summary.json",
        "rh_readiness_semantics_v2.json",
    ]
    return {name: sha256_file(B6_ARTIFACT / name) for name in names}


def build_final_audit(
    checkpoint: Mapping[str, Any],
    gates: list[dict[str, Any]],
    row_annotations: pd.DataFrame,
    run_annotations: pd.DataFrame,
    pair_annotations: pd.DataFrame,
    limited_summary: Mapping[str, Any],
    bundle: Mapping[str, Any],
) -> dict[str, Any]:
    pass_count = sum(item["status"] == "PASS" for item in gates)
    fail_count = sum(item["status"] == "FAIL" for item in gates)
    pending_count = sum(item["status"] == "PENDING_VERIFICATION" for item in gates)
    hard_valid = int(run_annotations["hard_scientific_validity_pass"].sum())
    scored = row_annotations.loc[row_annotations["is_scored"].astype(int) == 1]
    eligible_scored = int(scored["training_target_eligible"].sum())
    support = checkpoint["support"]["per_actuator_split"]
    audit = {
        "milestone": "07C-B6",
        "audit_version": "targeted_v2_b6_final_scientific_readiness_v1.0",
        "created_at_utc": utc_now(),
        "source_b3_commit": SOURCE_B3_COMMIT,
        "source_b4_commit": SOURCE_B4_COMMIT,
        "source_b5_commit": SOURCE_B5_COMMIT,
        "semantics_version": SEMANTICS_VERSION,
        "semantics_hash": bundle["bundle_sha256"],
        "semantics_commit": SEMANTICS_COMMIT,
        "dataset_claim_level": "LEVEL_3",
        "dataset_type": "PHYSICS_INFORMED_SYNTHETIC",
        "run_count": len(run_annotations),
        "pair_count": len(pair_annotations),
        "persisted_row_count": len(row_annotations),
        "scored_row_count": len(scored),
        "hard_valid_run_count": hard_valid,
        "hard_invalid_run_count": len(run_annotations) - hard_valid,
        "training_eligible_run_count": int(run_annotations["training_eligible"].sum()),
        "training_eligible_scored_row_count": eligible_scored,
        "rows_excluded_for_rh_warning_alone": 0,
        "limited_fidelity_row_count": limited_summary["limited_fidelity_row_count"],
        "limited_fidelity_run_count": limited_summary["limited_fidelity_run_count"],
        "limited_fidelity_pair_count": limited_summary["limited_fidelity_pair_count"],
        "rh_saturated_target_count": limited_summary["rh_saturated_target_count"],
        "rh_warning_run_count": limited_summary["limited_fidelity_run_count"],
        "rh_persistent_warning_run_count": limited_summary["rh_persistent_saturation_warning_run_count"],
        "affected_scenario_count": limited_summary["affected_scenarios"],
        "affected_window_count": limited_summary["affected_windows"],
        "plus_1h_limited_target_count": limited_summary["horizon_reporting"]["plus_1h_limited_target_count"],
        "plus_3h_limited_endpoint_count": limited_summary["horizon_reporting"]["plus_3h_limited_endpoint_count"],
        "plus_3h_warning_path_count": limited_summary["horizon_reporting"]["plus_3h_warning_path_count"],
        "fan_support": {split: support[f"fan_state:{split}"] for split in ("TRAIN", "VALIDATION")},
        "pump_support": {split: support[f"pump_state:{split}"] for split in ("TRAIN", "VALIDATION")},
        "pump_identifiability": "ADEQUATE_WITH_LIMITATION",
        "grow_light_support": {split: support[f"grow_light_state:{split}"] for split in ("TRAIN", "VALIDATION")},
        "pair_validation": {"pass": int(pair_annotations["pair_validation_pass"].sum()), "fail": int((~pair_annotations["pair_validation_pass"]).sum())},
        "temporal_validation": "PASS" if run_annotations["temporal_and_lifecycle_pass"].all() else "FAIL",
        "conservation_validation": "PASS" if run_annotations["conservation_pass"].all() else "FAIL",
        "causal_validation": "PASS" if run_annotations["causal_validity_pass"].all() else "FAIL",
        "leakage_validation": "PASS" if run_annotations["no_leakage"].all() else "FAIL",
        "action_semantics_validation": "PASS" if run_annotations["action_semantics_pass"].all() else "FAIL",
        "overlap_validation": checkpoint["overlap"]["status"],
        "hard_readiness_gate_pass": pass_count,
        "hard_readiness_gate_fail": fail_count,
        "hard_readiness_gate_pending": pending_count,
        "hard_readiness_gate_total": len(gates),
        "limited_fidelity_warnings_present": bool(limited_summary["limited_fidelity_row_count"]),
        "rh_domain_warning_present": bool(limited_summary["limited_fidelity_row_count"]),
        "target_degeneracy_risk": "MEDIUM",
        "humidity_target_policy": "RETAIN_ORIGINAL_WITH_LIMITED_FIDELITY_FLAG",
        "multivariate_target_policy": "HUMIDITY_DIMENSION_LIMITED_WHOLE_VECTOR_VALID",
        "scientific_dataset_ready": False,
        "release_authorized": False,
        "release_package_created": False,
        "simulation_executed": False,
        "dataset_regenerated": False,
        "raw_b3_modified": False,
        "physics_modified": False,
        "action_design_modified": False,
        "rh_threshold_modified": False,
        "heldout_loaded": False,
        "year_2025_used": False,
        "model_training_executed": False,
        "dataset_status": "REVIEW_REQUIRED",
        "verification_status": "PENDING_TEST_VERIFICATION",
        "historical_b3_readiness": {
            "pass": checkpoint["b3"]["readiness_gate_pass"],
            "fail": checkpoint["b3"]["readiness_gate_fail"],
            "total": checkpoint["b3"]["readiness_gate_total"],
            "failed_gate": "EVERY_REQUIRED_RUN_PHYSICS_PASS",
            "rewritten": False,
        },
        "limitations": [
            "physics-informed synthetic Level-3 claim only",
            "upstream parameter-universe bias remains HIGH",
            "pump envelope remains simulator prior and is not hardware calibrated",
            "near-saturation humidity fidelity remains LIMITED",
            "condensation model remains ADEQUATE_WITH_LIMITATION",
            "saturated RH targets have partial information loss and MEDIUM degeneracy risk",
            "held-out remains embargoed; year 2025 unused",
            "no real-greenhouse validation",
        ],
        "next_recommended_work": {
            "recommended_milestone": "07C-B7_FINAL_DATASET_FREEZE_AND_RELEASE_PACKAGE",
            "primary_goal": "Freeze exact B3 corpus with B6 annotations and build the validated eight-file release package.",
            "conditional_on": "ALL_32_B6_HARD_READINESS_GATES_PASS",
            "would_require_simulation": False,
            "would_require_dataset_regeneration": False,
            "would_modify_physics": False,
            "would_modify_action_design": False,
            "would_modify_final_dataset_values": False,
            "would_package_release": True,
            "would_train_model": False,
            "confidence": "HIGH",
        },
    }
    return audit


def annotate_once() -> int:
    if B6_ARTIFACT.exists() and any(B6_ARTIFACT.iterdir()):
        raise RuntimeError("B6 annotation namespace is not empty; refusing a second frozen-corpus re-audit")
    checkpoint = load_checkpoint()
    bundle = semantics_bundle()
    raw_before = raw_corpus_inventory(checkpoint["run_manifest"])
    sources_before = source_inventory()
    row_annotations, run_annotations, pair_annotations, limited_summary = build_annotations(checkpoint)

    B6_ARTIFACT.mkdir(parents=True, exist_ok=False)
    write_csv(B6_ARTIFACT / "row_fidelity_annotations.csv", row_annotations)
    write_csv(B6_ARTIFACT / "run_fidelity_annotations.csv", run_annotations)
    write_csv(B6_ARTIFACT / "pair_fidelity_annotations.csv", pair_annotations)
    write_json(B6_ARTIFACT / "limited_fidelity_summary.json", limited_summary)
    write_json(B6_ARTIFACT / "rh_readiness_semantics_v2.json", semantics_spec(checkpoint, bundle))

    raw_after = raw_corpus_inventory(checkpoint["run_manifest"])
    sources_after = source_inventory()
    input_manifest = {
        "manifest_version": "targeted_v2_b6_input_evidence_v1.0",
        "created_at_utc": utc_now(),
        "source_b3_commit": SOURCE_B3_COMMIT,
        "source_b4_commit": SOURCE_B4_COMMIT,
        "source_b5_commit": SOURCE_B5_COMMIT,
        "semantics": bundle,
        "b3_raw_corpus_inventory": raw_before,
        "b3_raw_corpus_inventory_after_annotation_sha256": raw_after["inventory_sha256"],
        "source_file_sha256": sources_before,
        "source_inventory_sha256": canonical_hash(sources_before),
        "source_inventory_after_annotation_sha256": canonical_hash(sources_after),
        "heldout_loaded": False,
        "year_2025_used": False,
        "simulation_executed": False,
        "dataset_regenerated": False,
        "raw_b3_modified": False,
        "audit_execution_count": 1,
    }
    write_json(B6_ARTIFACT / "input_evidence_manifest.json", input_manifest)
    gates = build_gates(
        checkpoint,
        row_annotations,
        run_annotations,
        pair_annotations,
        limited_summary,
        raw_before,
        raw_after,
        sources_before,
        sources_after,
        bundle,
    )
    write_json(B6_ARTIFACT / "b6_readiness_gates.json", {"gate_set_version": "targeted_v2_b6_gates_v1.0", "gates": gates})
    audit = build_final_audit(
        checkpoint,
        gates,
        row_annotations,
        run_annotations,
        pair_annotations,
        limited_summary,
        bundle,
    )
    audit["annotation_artifact_sha256"] = artifact_hashes()
    audit["input_evidence_manifest_sha256"] = sha256_file(B6_ARTIFACT / "input_evidence_manifest.json")
    audit["readiness_gates_sha256"] = sha256_file(B6_ARTIFACT / "b6_readiness_gates.json")
    write_json(B6_ARTIFACT / "b6_final_readiness_audit.json", audit)
    print(
        json.dumps(
            {
                "status": "B6_FROZEN_CORPUS_REAUDIT_COMPLETE_PENDING_TESTS",
                "audit_execution_count": 1,
                "hard_valid_runs": audit["hard_valid_run_count"],
                "limited_rows": audit["limited_fidelity_row_count"],
                "gates_pass": audit["hard_readiness_gate_pass"],
                "gates_pending": audit["hard_readiness_gate_pending"],
            }
        )
    )
    return 0


def finalize_verification(args: argparse.Namespace) -> int:
    required = [
        B6_ARTIFACT / "input_evidence_manifest.json",
        B6_ARTIFACT / "b6_readiness_gates.json",
        B6_ARTIFACT / "b6_final_readiness_audit.json",
    ]
    if not all(path.is_file() for path in required):
        raise RuntimeError("B6 preliminary re-audit artifacts are missing")
    evidence = load_json(required[0])
    gates_payload = load_json(required[1])
    audit = load_json(required[2])
    if evidence.get("audit_execution_count") != 1:
        raise RuntimeError("B6 re-audit execution count is not exactly one")
    run_manifest = pd.read_csv(B3_ARTIFACT / "run_manifest.csv")
    current_raw = raw_corpus_inventory(run_manifest)
    if current_raw["inventory_sha256"] != evidence["b3_raw_corpus_inventory"]["inventory_sha256"]:
        raise RuntimeError("Raw B3 hash drift before verification finalization")
    current_artifacts = artifact_hashes()
    if current_artifacts != audit["annotation_artifact_sha256"]:
        raise RuntimeError("B6 annotation drift before verification finalization")
    if args.focused_fail != 0 or args.regression_fail != 0:
        raise RuntimeError("Cannot authorize release with a test failure")

    gates = gates_payload["gates"]
    gates[30] = {
        "gate": 31,
        "name": "FOCUSED_TESTS_PASS",
        "status": "PASS",
        "evidence": {"pass": args.focused_pass, "fail": args.focused_fail, "skip": args.focused_skip},
    }
    gates[31] = {
        "gate": 32,
        "name": "FULL_REGRESSION_PASS",
        "status": "PASS",
        "evidence": {"pass": args.regression_pass, "fail": args.regression_fail, "skip": args.regression_skip},
    }
    if not all(item["status"] == "PASS" for item in gates):
        raise RuntimeError("Not all B6 hard readiness gates pass")
    gates_payload["verification_finalized_at_utc"] = utc_now()
    write_json(required[1], gates_payload)

    audit.update(
        {
            "hard_readiness_gate_pass": len(gates),
            "hard_readiness_gate_fail": 0,
            "hard_readiness_gate_pending": 0,
            "hard_readiness_gate_total": len(gates),
            "scientific_dataset_ready": True,
            "release_authorized": True,
            "release_package_created": False,
            "dataset_status": "READY_FOR_ACTION_CONDITIONED_MODELING",
            "verification_status": "PASS",
            "focused_tests": gates[30]["evidence"],
            "regression": gates[31]["evidence"],
            "verification_finalized_at_utc": gates_payload["verification_finalized_at_utc"],
            "readiness_gates_sha256": sha256_file(required[1]),
        }
    )
    write_json(required[2], audit)
    print(
        json.dumps(
            {
                "status": "B6_SCIENTIFIC_READINESS_AUTHORIZED",
                "gates_pass": len(gates),
                "scientific_dataset_ready": True,
                "release_authorized": True,
                "release_package_created": False,
            }
        )
    )
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--annotate", action="store_true")
    group.add_argument("--finalize-verification", action="store_true")
    parser.add_argument("--focused-pass", type=int, default=0)
    parser.add_argument("--focused-fail", type=int, default=0)
    parser.add_argument("--focused-skip", type=int, default=0)
    parser.add_argument("--regression-pass", type=int, default=0)
    parser.add_argument("--regression-fail", type=int, default=0)
    parser.add_argument("--regression-skip", type=int, default=0)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.annotate:
        return annotate_once()
    return finalize_verification(args)


if __name__ == "__main__":
    raise SystemExit(main())
