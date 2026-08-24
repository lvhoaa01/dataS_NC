"""Milestone 07C-B5 read-only RH semantics and target-adequacy audit.

The module reads frozen B3/B4 evidence and writes decision artifacts.  It does
not import/call the simulator, regenerate data, or mutate scientific config.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd
import yaml


ROOT = Path(__file__).resolve().parent
B3_ARTIFACT = ROOT / "artifacts" / "targeted_intervention_v2" / "b3_full_candidate"
B3_OUTPUT = ROOT / "outputs" / "targeted_intervention_v2" / "b3_full_candidate"
B4_ARTIFACT = ROOT / "artifacts" / "targeted_intervention_v2" / "b4_pump_rh_audit"
B5_ARTIFACT = ROOT / "artifacts" / "targeted_intervention_v2" / "b5_rh_semantics_decision"
FRAMEWORK_PATH = ROOT / "RH_READINESS_DECISION_FRAMEWORK_V2.md"
REPORT_PATH = ROOT / "RH_READINESS_AND_MODEL_ADEQUACY_DECISION.md"

SOURCE_B4_COMMIT = "d3762638eec1de2abb489e17008fe81771f2e15e"
SOURCE_B3_COMMIT = "0b1ac252237a4a49dcc8d8bc9f480ee0e798dc26"
FRAMEWORK_COMMIT = "6026365ae234e861cfc014706a781fec9c17e883"
SATURATION_EPSILON = 1e-9
MODEL_HORIZONS = (1, 3)
LOOKBACK_HOURS = 24
VALID_DECISIONS = {
    "D1_KEEP_GUARD_AS_HARD_DATASET_GATE",
    "D2_RECLASSIFY_GUARD_AS_DOMAIN_WARNING",
    "D3_PHYSICS_UPGRADE_REQUIRED",
    "D4_RESTRICT_ACTION_STATE_DOMAIN",
    "D5_COMBINED",
    "D6_INSUFFICIENT_EVIDENCE",
}
VALID_AUTHORIZATIONS = {
    "ACTION_ENVELOPE_REDESIGN",
    "RH_READINESS_SEMANTICS_REDESIGN",
    "NEAR_SATURATION_PHYSICS_UPGRADE",
    "GENERAL_ACTION_STATE_DOMAIN_POLICY",
    "COMBINED_REMEDIATION",
    "MORE_EVIDENCE_REQUIRED",
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def finite(value: Any) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"Non-finite audit value: {value!r}")
    return result


def clean_json(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): clean_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean_json(item) for item in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        result = float(value)
        return result if math.isfinite(result) else None
    if isinstance(value, (pd.Timestamp, datetime)):
        return value.isoformat(sep=" ")
    return value


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(clean_json(value), indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def write_csv(path: Path, frame: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False, lineterminator="\n")


def assert_checkpoint() -> tuple[dict[str, Any], dict[str, Any], pd.DataFrame, pd.DataFrame]:
    b4 = load_json(B4_ARTIFACT / "pump_rh_root_cause_audit.json")
    b3 = load_json(B3_ARTIFACT / "final_readiness_audit.json")
    run_manifest = pd.read_csv(B3_ARTIFACT / "run_manifest.csv")
    pair_manifest = pd.read_csv(B3_ARTIFACT / "pair_manifest.csv")
    expected_failed = {
        "b3_run_0036_intervention",
        "b3_run_0037_intervention",
        "b3_run_0100_intervention",
    }
    checks = [
        b4["b3_dataset_status"] == "REVIEW_REQUIRED",
        b4["b3_checkpoint"]["runs"] == 168,
        b4["b3_checkpoint"]["pairs"] == 144,
        b4["b3_checkpoint"]["physics_pass"] == 165,
        b4["b3_checkpoint"]["physics_fail"] == 3,
        b4["b3_checkpoint"]["pair_pass"] == 144,
        b4["b3_checkpoint"]["readiness_pass"] == 26,
        b4["b3_checkpoint"]["readiness_fail"] == 1,
        b4["b3_checkpoint"]["only_failed_gate"] == "EVERY_REQUIRED_RUN_PHYSICS_PASS",
        set(b4["failed_run_ids"]) == expected_failed,
        b4["rh_guard_value"] == 0.05,
        b4["rh_guard_provenance"]["classification"] == "PROJECT_HEURISTIC",
        b4["rh_guard_role"]["role_match"] == "PARTIAL_MATCH",
        b4["pump_action_envelope_provenance"] == "SIMULATOR_PRIOR",
        b4["pump_action_envelope"]["hardware_calibrated"] is False,
        b4["condensation_analysis"]["model_fidelity"] == "LIMITED_NEAR_SATURATION",
        b4["primary_root_cause"]["aggregate_class"] == "INTERACTION_OF_A_B_C",
        b4["primary_root_cause"]["primary"] == "ACTION_ENVELOPE_DOMAIN_MISMATCH",
        b4["primary_root_cause"]["secondary"] == "RH_GUARD_READINESS_SEMANTICS_MISMATCH",
        b4["primary_root_cause"]["contributing"] == "SIMULATOR_NEAR_SATURATION_LIMITATION",
        b4["pump_identifiability_status"]["classification"] == "ADEQUATE_WITH_LIMITATION",
        b4["raw_pump_support"] == {"TRAIN": 96, "VALIDATION": 96},
        b4["matched_delta_pump_support"] == {"TRAIN": 84, "VALIDATION": 84},
        b3["dataset_status"] == "REVIEW_REQUIRED",
        b3["ready_release"] is False,
    ]
    if not all(checks):
        raise RuntimeError("B3/B4 checkpoint does not match the locked B5 prerequisite")
    if len(run_manifest) != 168 or len(pair_manifest) != 144:
        raise RuntimeError("B3 manifests do not match 168 runs / 144 pairs")
    return b4, b3, run_manifest, pair_manifest


def build_evidence_manifest(
    b4: Mapping[str, Any], b3: Mapping[str, Any], run_manifest: pd.DataFrame
) -> dict[str, Any]:
    config_path = ROOT / "targeted_intervention_v2.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    freeze = load_json(B3_ARTIFACT / "pre_run_freeze_manifest.json")
    pump_schedules = {name: config["schedules"][name] for name in ("pump_low", "pump_high")}
    saturated_run_ids = sorted(
        set(
            pd.read_csv(B3_OUTPUT / "all_transitions.csv")
            .loc[lambda x: (x["is_scored"].astype(int) == 1) & (x["air_humidity_end"].astype(float) >= 100 - SATURATION_EPSILON), "run_id"]
            .astype(str)
        )
    )
    evidence_paths = [
        FRAMEWORK_PATH,
        ROOT / "PUMP_RH_FAILURE_ROOT_CAUSE_AUDIT.md",
        ROOT / "TARGETED_INTERVENTION_V2_FINAL_READINESS_AUDIT.md",
        ROOT / "TARGETED_INTERVENTION_V2_B2_PILOT_REPORT.md",
        ROOT / "RH_FAILURE_ROOT_CAUSE_ANALYSIS.md",
        ROOT / "ACTION_CONDITIONED_DATA_CONTRACT_V2.md",
        ROOT / "TARGETED_V2_SCENARIO_MEMBERSHIP.md",
        ROOT / "PARAMETER_UNIVERSE_PROVENANCE_AUDIT.md",
        config_path,
        ROOT / "artifacts/targeted_intervention_v2/approved_scenario_membership_v2.json",
        ROOT / "artifacts/targeted_intervention_v2/membership_activation_v2.json",
        ROOT / "targeted_intervention_generation_v2.py",
        ROOT / "validate_targeted_intervention_v2.py",
        ROOT / "action_conditioned_data_contract_v2.py",
        ROOT / "action_conditioned_lstm_v1.py",
        ROOT / "physics/atmosphere.py",
        ROOT / "physics/greenhouse.py",
        ROOT / "physics/simulator.py",
        B4_ARTIFACT / "pump_rh_root_cause_audit.json",
        B4_ARTIFACT / "input_evidence_manifest.json",
        B4_ARTIFACT / "failed_pair_event_timeline.csv",
        B4_ARTIFACT / "pump_run_comparison.csv",
        B4_ARTIFACT / "pump_saturation_distribution.csv",
        B4_ARTIFACT / "pump_matched_support_breakdown.csv",
        B3_ARTIFACT / "final_readiness_audit.json",
        B3_ARTIFACT / "full_candidate_summary.json",
        B3_ARTIFACT / "run_manifest.csv",
        B3_ARTIFACT / "pair_manifest.csv",
        B3_ARTIFACT / "pre_run_freeze_manifest.json",
        B3_OUTPUT / "all_transitions.csv",
    ]
    for run_id in saturated_run_ids:
        evidence_paths.append(B3_OUTPUT / "physics" / f"{run_id}.csv")
        evidence_paths.append(B3_OUTPUT / "validation" / f"{run_id}.json")
    missing = [relative(path) for path in evidence_paths if not path.is_file()]
    if missing:
        raise RuntimeError(f"Missing B5 evidence: {missing}")
    hashes = {relative(path): sha256_file(path) for path in sorted(evidence_paths)}
    config_hash = sha256_file(config_path)
    membership_path = ROOT / "artifacts/targeted_intervention_v2/approved_scenario_membership_v2.json"
    physics_sources = freeze["physics_source_sha256"]
    manifest = {
        "manifest_version": "targeted_v2_b5_input_evidence_v1.0",
        "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_b4_commit": SOURCE_B4_COMMIT,
        "source_b3_commit": SOURCE_B3_COMMIT,
        "decision_framework": {
            "path": relative(FRAMEWORK_PATH),
            "version": "rh_readiness_decision_framework_v2.0",
            "commit": FRAMEWORK_COMMIT,
            "sha256": sha256_file(FRAMEWORK_PATH),
            "committed_before_decision_artifact": True,
        },
        "b4_root_cause_artifact": {
            "path": relative(B4_ARTIFACT / "pump_rh_root_cause_audit.json"),
            "sha256": sha256_file(B4_ARTIFACT / "pump_rh_root_cause_audit.json"),
        },
        "b3_final_readiness_artifact": {
            "path": relative(B3_ARTIFACT / "final_readiness_audit.json"),
            "sha256": sha256_file(B3_ARTIFACT / "final_readiness_audit.json"),
        },
        "rh_validator_sha256": {
            "targeted_intervention_generation_v2.py": sha256_file(ROOT / "targeted_intervention_generation_v2.py"),
            "validate_targeted_intervention_v2.py": sha256_file(ROOT / "validate_targeted_intervention_v2.py"),
        },
        "humidity_condensation_physics_sha256": {
            name: sha256_file(ROOT / name)
            for name in ("physics/atmosphere.py", "physics/greenhouse.py", "physics/simulator.py")
        },
        "physics_bundle_sha256": freeze["physics_bundle_sha256"],
        "physics_all_sources_match_b3_freeze": all(
            sha256_file(ROOT / name) == digest for name, digest in physics_sources.items()
        ),
        "contract": {
            "path": "ACTION_CONDITIONED_DATA_CONTRACT_V2.md",
            "sha256": sha256_file(ROOT / "ACTION_CONDITIONED_DATA_CONTRACT_V2.md"),
        },
        "config": {
            "path": "targeted_intervention_v2.yaml",
            "sha256": config_hash,
            "b3_locked_sha256": freeze["action_schedule_config"]["source_sha256"],
            "unchanged": config_hash == freeze["action_schedule_config"]["source_sha256"],
        },
        "membership": {
            "path": relative(membership_path),
            "sha256": sha256_file(membership_path),
            "b3_locked_sha256": freeze["locked_file_sha256"][relative(membership_path)],
            "unchanged": sha256_file(membership_path)
            == freeze["locked_file_sha256"][relative(membership_path)],
        },
        "pump_schedules": {
            "definition": pump_schedules,
            "canonical_sha256": canonical_hash(pump_schedules),
            "unchanged": b4["pump_action_envelope"]["pump_low"]["duty_fraction"]
            == pump_schedules["pump_low"]["duty_fraction"]
            and b4["pump_action_envelope"]["pump_high"]["duty_fraction"]
            == pump_schedules["pump_high"]["duty_fraction"],
        },
        "rh_guard_value": float(config["physics_guards"]["maximum_rh_saturation_fraction"]),
        "saturated_run_ids_for_latent_audit": saturated_run_ids,
        "relevant_file_hashes": hashes,
        "input_inventory_sha256": canonical_hash(hashes),
        "simulation_executed": False,
        "dataset_modified": False,
        "heldout_loaded": False,
        "year_2025_used": False,
    }
    invariants = [
        manifest["config"]["unchanged"],
        manifest["membership"]["unchanged"],
        manifest["pump_schedules"]["unchanged"],
        manifest["physics_all_sources_match_b3_freeze"],
        manifest["rh_guard_value"] == 0.05,
        len(run_manifest) == 168,
    ]
    if not all(invariants):
        raise RuntimeError("B5 evidence freeze invariant failed")
    return manifest


def target_saturation_analysis(
    pair_manifest: pd.DataFrame,
) -> tuple[dict[str, Any], pd.DataFrame, pd.DataFrame]:
    transitions = pd.read_csv(B3_OUTPUT / "all_transitions.csv")
    scored = transitions.loc[transitions["is_scored"].astype(int) == 1].copy()
    if len(scored) != 8064 or scored["run_id"].nunique() != 168:
        raise RuntimeError("B3 scored transition checkpoint mismatch")
    scored["timestamp_start"] = pd.to_datetime(scored["timestamp_start"])
    scored["timestamp_end"] = pd.to_datetime(scored["timestamp_end"])
    scored["target_rh_saturated"] = (
        scored["air_humidity_end"].astype(float) >= 100.0 - SATURATION_EPSILON
    )
    saturated = scored.loc[scored["target_rh_saturated"]].copy()

    latent_rows: list[pd.DataFrame] = []
    for run_id, run_saturated in saturated.groupby("run_id", sort=True):
        physics = pd.read_csv(B3_OUTPUT / "physics" / f"{run_id}.csv")
        physics["physics_timestamp"] = pd.to_datetime(physics["timestamp"])
        target_columns = [
            "physics_timestamp",
            "vapor_density_inside_true",
            "temperature_inside_true",
            "humidity_inside_true",
            "soil_temperature_inside_true",
            "soil_moisture_inside_true",
            "light_lux_inside_true",
        ]
        aligned = run_saturated.merge(
            physics[target_columns],
            left_on="timestamp_end",
            right_on="physics_timestamp",
            how="left",
            validate="many_to_one",
        )
        interval = physics[["physics_timestamp", "condensation_rate_kg_s"]].rename(
            columns={"physics_timestamp": "timestamp_start"}
        )
        aligned = aligned.merge(interval, on="timestamp_start", how="left", validate="many_to_one")
        latent_rows.append(aligned)
    latent = pd.concat(latent_rows, ignore_index=True).sort_values(
        ["run_id", "timestamp_end"]
    )
    latent_columns = ["vapor_density_inside_true", "condensation_rate_kg_s"]
    if latent[latent_columns].isna().any().any() or len(latent) != len(saturated):
        raise RuntimeError("Saturated target-to-latent alignment failed")

    horizon_rows: list[dict[str, Any]] = []
    for run_id, group in scored.groupby("run_id", sort=True):
        group = group.sort_values("timestamp_start").reset_index(drop=True)
        if len(group) != 48:
            raise RuntimeError(f"Expected 48 scored transitions for {run_id}")
        # Three complete hourly transitions are available for origins 0..45.
        for index in range(len(group) - max(MODEL_HORIZONS) + 1):
            path = group.loc[index : index + 2, "target_rh_saturated"].astype(bool).tolist()
            horizon_rows.append(
                {
                    "run_id": run_id,
                    "scenario_id": group.loc[index, "scenario_id"],
                    "window_id": group.loc[index, "window_id"],
                    "split": group.loc[index, "split"],
                    "pair_id": group.loc[index, "pair_id"],
                    "pair_role": group.loc[index, "pair_role"],
                    "schedule_id": group.loc[index, "schedule_id"],
                    "forecast_origin": group.loc[index, "timestamp_start"],
                    "plus_1h_rh_target_saturated": path[0],
                    "plus_3h_rh_endpoint_saturated": path[2],
                    "plus_3h_window_potentially_affected": any(path),
                    "saturated_states_in_3h_path": int(sum(path)),
                }
            )
    horizons = pd.DataFrame(horizon_rows)

    affected_run_ids = sorted(saturated["run_id"].unique().tolist())
    affected_pairs = sorted(saturated["pair_id"].dropna().astype(str).unique().tolist())
    saturated_by_run = (
        saturated.groupby(
            ["run_id", "scenario_id", "window_id", "split", "schedule_id"],
            dropna=False,
        )
        .size()
        .rename("saturated_target_rows")
        .reset_index()
    )
    other_target_columns = [
        "air_temperature_end",
        "soil_temperature_end",
        "soil_moisture_end",
        "light_lux_end",
    ]
    multivariate = {
        column: {
            "minimum": finite(latent[column].min()),
            "maximum": finite(latent[column].max()),
            "standard_deviation": finite(latent[column].std()),
            "unique_value_count": int(latent[column].nunique()),
            "all_finite": bool(np.isfinite(latent[column].astype(float)).all()),
        }
        for column in other_target_columns
    }
    same_rh_latent_variation = (
        latent["vapor_density_inside_true"].nunique() > 1
        and latent["condensation_rate_kg_s"].nunique() > 1
    )
    same_context_low_high = 0
    for _keys, group in latent.groupby(["scenario_id", "window_id", "timestamp_end"]):
        if {"pump_low", "pump_high"}.issubset(set(group["schedule_id"])):
            same_context_low_high += 1

    def horizon_scope(column: str) -> dict[str, Any]:
        subset = horizons.loc[horizons[column].astype(bool)]
        return {
            "affected_origins": int(len(subset)),
            "total_eligible_origins": int(len(horizons)),
            "affected_fraction": finite(len(subset) / len(horizons)),
            "affected_runs": int(subset["run_id"].nunique()),
            "affected_scenarios": int(subset["scenario_id"].nunique()),
            "affected_windows": int(subset["window_id"].nunique()),
            "affected_pairs": int(subset["pair_id"].dropna().nunique()),
        }

    result = {
        "total_scored_rows": int(len(scored)),
        "rh_100_target_rows": int(len(saturated)),
        "affected_scored_fraction": finite(len(saturated) / len(scored)),
        "affected_runs": int(saturated["run_id"].nunique()),
        "affected_run_ids": affected_run_ids,
        "affected_pairs": len(affected_pairs),
        "affected_pair_ids": affected_pairs,
        "affected_scenarios": int(saturated["scenario_id"].nunique()),
        "affected_scenario_ids": sorted(saturated["scenario_id"].unique().tolist()),
        "affected_windows": int(saturated["window_id"].nunique()),
        "affected_window_ids": sorted(saturated["window_id"].unique().tolist()),
        "affected_run_distribution": saturated_by_run.to_dict("records"),
        "short_isolated_runs_at_most_2h": int((saturated_by_run["saturated_target_rows"] <= 2).sum()),
        "persistent_plateau_runs_over_2h": int((saturated_by_run["saturated_target_rows"] > 2).sum()),
        "persistent_plateau_target_rows": int(
            saturated_by_run.loc[saturated_by_run["saturated_target_rows"] > 2, "saturated_target_rows"].sum()
        ),
        "latent_state_at_saturated_target": {
            "vapor_density_kg_m3": {
                "minimum": finite(latent["vapor_density_inside_true"].min()),
                "maximum": finite(latent["vapor_density_inside_true"].max()),
                "standard_deviation": finite(latent["vapor_density_inside_true"].std()),
                "unique_value_count": int(latent["vapor_density_inside_true"].nunique()),
            },
            "condensation_rate_kg_s": {
                "minimum": finite(latent["condensation_rate_kg_s"].min()),
                "maximum": finite(latent["condensation_rate_kg_s"].max()),
                "standard_deviation": finite(latent["condensation_rate_kg_s"].std()),
                "unique_value_count": int(latent["condensation_rate_kg_s"].nunique()),
                "positive_row_count": int((latent["condensation_rate_kg_s"] > 0).sum()),
            },
            "same_rh_has_latent_variation": bool(same_rh_latent_variation),
            "same_context_low_high_saturated_timestamp_count": same_context_low_high,
        },
        "target_saturation_information_loss": bool(same_rh_latent_variation),
        "target_degeneracy_risk": "MEDIUM",
        "multivariate_target_analysis": {
            "other_dimensions": multivariate,
            "all_other_dimensions_finite": all(item["all_finite"] for item in multivariate.values()),
            "whole_target_vector_invalid": False,
            "classification": "HUMIDITY_DIMENSION_LIMITED",
        },
        "horizon_impact": {
            "definition": "THREE_COMPLETE_TRANSITIONS_WITHIN_48H_SCORED_REGION",
            "plus_1h": horizon_scope("plus_1h_rh_target_saturated"),
            "plus_3h_endpoint": horizon_scope("plus_3h_rh_endpoint_saturated"),
            "plus_3h_potential_window": horizon_scope("plus_3h_window_potentially_affected"),
        },
    }
    if result["rh_100_target_rows"] != 23 or result["affected_runs"] != 8:
        raise RuntimeError("B5 target saturation reconstruction is not stable")
    if result["horizon_impact"]["plus_1h"]["affected_origins"] != 23:
        raise RuntimeError("+1h affected target reconstruction mismatch")
    if result["horizon_impact"]["plus_3h_endpoint"]["affected_origins"] != 23:
        raise RuntimeError("+3h endpoint reconstruction mismatch")
    if result["horizon_impact"]["plus_3h_potential_window"]["affected_origins"] != 45:
        raise RuntimeError("+3h potential-window reconstruction mismatch")
    return result, latent, horizons.loc[
        horizons[
            [
                "plus_1h_rh_target_saturated",
                "plus_3h_rh_endpoint_saturated",
                "plus_3h_window_potentially_affected",
            ]
        ].any(axis=1)
    ].reset_index(drop=True)


def build_decision() -> tuple[dict[str, Any], dict[str, Any], dict[str, pd.DataFrame]]:
    b4, b3, run_manifest, pair_manifest = assert_checkpoint()
    evidence = build_evidence_manifest(b4, b3, run_manifest)
    target, saturated_rows, affected_horizons = target_saturation_analysis(pair_manifest)
    config = yaml.safe_load((ROOT / "targeted_intervention_v2.yaml").read_text(encoding="utf-8"))

    role_matrix = {
        "NUMERICAL_PATHOLOGY_GUARD": {
            "decision": "NO",
            "evidence_supporting": ["predeclared conservative screen"],
            "evidence_against": [
                "all three >5% runs are finite and numerically stable",
                "mass/energy/water/vapor conservation PASS",
                "five other saturated pump runs remain below the same discrete boundary",
            ],
            "scientific_justification": "No direct relationship between >5% and numerical corruption is established.",
            "consequence_if_applied": "Would mislabel stable saturated trajectories as numerical failures.",
            "consequence_if_not_applied": "Numerical invalidity remains governed by finite/stability/conservation gates.",
        },
        "SIMULATOR_DOMAIN_WARNING": {
            "decision": "YES",
            "evidence_supporting": [
                "post-RK4 bulk saturation closure",
                "no same-step condensation latent-heat feedback",
                "no cover temperature or explicit mass-transfer law",
                "RH target loses latent moisture ordering at 100%",
            ],
            "evidence_against": ["closure remains bounded and mass-conserving"],
            "scientific_justification": "Persistence at saturation marks a lower-fidelity region, not impossible physics.",
            "consequence_if_applied": "Requires general limited-fidelity provenance/stratified audit.",
            "consequence_if_not_applied": "Would overstate exact near-saturation target fidelity.",
        },
        "DATASET_READINESS_EXCLUSION": {
            "decision": "NOT_JUSTIFIED",
            "evidence_supporting": ["humidity target plateau masks dose/latent differences"],
            "evidence_against": [
                "numerical/mass/causal validity PASS",
                "only humidity dimension is capped while four target dimensions remain finite and varying",
                "affected +1/+3 scope is explicit and auditable",
                "5% has no empirical/physical derivation as training-usability boundary",
            ],
            "scientific_justification": "Evidence supports LIMITED usability with flags, not binary whole-trajectory rejection.",
            "consequence_if_applied": "Would reject valid multivariate stress transitions using a heuristic boundary.",
            "consequence_if_not_applied": "A later semantics milestone must flag and stratify limited-fidelity humidity targets before training/release.",
        },
    }

    criteria = {
        "NUMERICAL_VALIDITY": {
            "status": "PASS",
            "evidence": "All affected runs have finite output, zero NaN/Inf and stable integration checks.",
        },
        "PHYSICAL_PLAUSIBILITY": {
            "status": "PASS",
            "evidence": "Saturation/condensation are physically possible; pump→ET→vapor and latent-cooling pathways are coherent.",
        },
        "MASS_BALANCE_VALIDITY": {
            "status": "PASS",
            "evidence": "Water, vapor and energy conservation gates PASS with near-zero residuals.",
        },
        "CAUSAL_VALIDITY": {
            "status": "PASS",
            "evidence": "Pair isolation, assigned actions, temporal contract and controlled-causality checks PASS.",
        },
        "NEAR_SATURATION_MODEL_FIDELITY": {
            "status": "LIMITED",
            "evidence": "Bounded mass-conserving closure omits cover-surface/mass-transfer dynamics and same-step latent feedback.",
        },
        "TARGET_INFORMATION_LOSS": {
            "status": "LIMITED",
            "evidence": "23 RH=100 targets map distinct vapor density/condensation/multivariate states to the same RH label.",
        },
        "SHORT_HORIZON_TARGET_USABILITY": {
            "status": "LIMITED",
            "evidence": "Targets are finite/causal; 23 +1h and 23 +3h endpoints are saturated, with 45 potentially affected 3h paths.",
        },
        "ACTION_ENVELOPE_PROVENANCE": {
            "status": "LIMITED",
            "evidence": "Pump levels are simulator priors and not hardware-calibrated; no independent evidence shows they are operationally invalid.",
        },
        "CLAIM_LEVEL_COMPATIBILITY": {
            "status": "LIMITED",
            "evidence": "Compatible with Level 3 only if near-saturation limitation is explicit; not hardware/digital-twin truth.",
        },
        "POST_HOC_BIAS_RISK": {
            "status": "PASS",
            "evidence": "Framework was committed first; no new threshold, scenario-specific filter, simulation or outcome-tuned action rule.",
        },
    }

    alternatives = [
        {
            "path": "RH_READINESS_SEMANTICS_REDESIGN",
            "scientific_rationale": "Separate hard numerical invalidity from limited-fidelity domain warning.",
            "solves": "Role mismatch and provenance/eligibility semantics for saturated targets.",
            "does_not_solve": "Does not improve condensation physics or calibrate pump hardware.",
            "post_hoc_bias_risk": "LOW if flags apply to every saturation observation and criterion remains locked.",
            "implementation_complexity": "MEDIUM",
            "requires_simulation": False,
            "requires_full_regeneration": False,
            "changes_physics": False,
            "changes_action_design": False,
            "changes_readiness_semantics": True,
            "changes_claim_level": False,
            "recommendation": "AUTHORIZED",
        },
        {
            "path": "GENERAL_ACTION_STATE_DOMAIN_POLICY",
            "scientific_rationale": "An otherwise valid action may be unsuitable in humid/wet/low-drying pre-states.",
            "solves": "Can restrict future use to independently validated operating combinations.",
            "does_not_solve": "Does not establish the missing state threshold or improve saturated target fidelity.",
            "post_hoc_bias_risk": "HIGH if derived from three failures; must use independent pre-action/hardware domain evidence.",
            "implementation_complexity": "MEDIUM_TO_HIGH",
            "requires_simulation": True,
            "requires_full_regeneration": True,
            "changes_physics": False,
            "changes_action_design": True,
            "changes_readiness_semantics": True,
            "changes_claim_level": False,
            "recommendation": "DEFERRED_PENDING_INDEPENDENT_DOMAIN_EVIDENCE",
        },
        {
            "path": "NEAR_SATURATION_PHYSICS_UPGRADE",
            "scientific_rationale": "Cover temperature, transfer law and thermal feedback would increase fidelity.",
            "solves": "Improves exact condensation/saturation dynamics if required by a stronger future claim.",
            "does_not_solve": "Does not calibrate sensor/hardware truth and is not required by current Level-3 minimum adequacy.",
            "post_hoc_bias_risk": "LOW if independently specified and validated before rerun.",
            "implementation_complexity": "HIGH",
            "requires_simulation": True,
            "requires_full_regeneration": True,
            "changes_physics": True,
            "changes_action_design": False,
            "changes_readiness_semantics": False,
            "changes_claim_level": False,
            "recommendation": "DEFERRED_FOR_CURRENT_CLAIM",
        },
        {
            "path": "ACTION_ENVELOPE_REDESIGN",
            "scientific_rationale": "Could be justified later from hardware/operational evidence.",
            "solves": "May avoid lower-fidelity action×state combinations.",
            "does_not_solve": "Does not resolve current guard-role mismatch or condensation limitation.",
            "post_hoc_bias_risk": "HIGH if pump is reduced because of observed 12.5/14.58% outcomes.",
            "implementation_complexity": "MEDIUM",
            "requires_simulation": True,
            "requires_full_regeneration": True,
            "changes_physics": False,
            "changes_action_design": True,
            "changes_readiness_semantics": False,
            "changes_claim_level": False,
            "recommendation": "REJECTED_IMMEDIATE",
        },
    ]

    primary_decision = "D2_RECLASSIFY_GUARD_AS_DOMAIN_WARNING"
    authorization = "RH_READINESS_SEMANTICS_REDESIGN"
    if primary_decision not in VALID_DECISIONS or authorization not in VALID_AUTHORIZATIONS:
        raise RuntimeError("Invalid B5 decision/authorization")

    decision = {
        "audit_version": "targeted_v2_b5_rh_readiness_model_adequacy_v1.0",
        "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_b4_commit": SOURCE_B4_COMMIT,
        "source_b3_commit": SOURCE_B3_COMMIT,
        "dataset_claim_level": "LEVEL_3",
        "dataset_type": "PHYSICS_INFORMED_SYNTHETIC",
        "intended_current_use": "ACTION_CONDITIONED_ENVIRONMENT_FORECASTING_AND_PLANNED_ACTION_CONSEQUENCE_COMPARISON",
        "future_possible_use": "OPTIMIZATION_OR_CONTROL_REQUIRES_SEPARATE_CALIBRATION_AND_DOMAIN_SAFETY_VALIDATION",
        "model_lookback_hours": LOOKBACK_HOURS,
        "model_horizons": list(MODEL_HORIZONS),
        "rh_guard_value": float(config["physics_guards"]["maximum_rh_saturation_fraction"]),
        "rh_guard_provenance": "PROJECT_HEURISTIC",
        "rh_guard_original_role": ["SIMULATOR_VALIDITY_GATE", "PARAMETER_QUALIFICATION_GATE"],
        "rh_guard_current_role": "DATASET_READINESS_EXCLUSION",
        "rh_guard_role_match_before_b5": "PARTIAL_MATCH",
        "decision_framework": {
            "version": "rh_readiness_decision_framework_v2.0",
            "commit": FRAMEWORK_COMMIT,
            "hash": sha256_file(FRAMEWORK_PATH),
            "committed_before_evidence_classification": True,
            "modified_after_evidence_classification": False,
            "weighted_score_used": False,
            "new_numeric_rh_threshold_defined": False,
        },
        "criteria": criteria,
        "numerical_validity": "PASS",
        "physical_plausibility": "PASS",
        "mass_balance_validity": "PASS",
        "causal_validity": "PASS",
        "near_saturation_model_fidelity": "LIMITED",
        "target_saturation_information_loss": target["target_saturation_information_loss"],
        "target_degeneracy_risk": target["target_degeneracy_risk"],
        "total_scored_rows": target["total_scored_rows"],
        "affected_scored_rows": target["rh_100_target_rows"],
        "affected_scored_fraction": target["affected_scored_fraction"],
        "affected_runs": target["affected_runs"],
        "affected_run_ids": target["affected_run_ids"],
        "affected_pairs": target["affected_pairs"],
        "affected_pair_ids": target["affected_pair_ids"],
        "affected_scenarios": target["affected_scenarios"],
        "affected_scenario_ids": target["affected_scenario_ids"],
        "affected_windows": target["affected_windows"],
        "affected_window_ids": target["affected_window_ids"],
        "target_saturation_analysis": target,
        "short_horizon_target_usability": {
            "classification": "LIMITED_BUT_USABLE_WITH_PREDECLARED_FLAGS",
            "plus_1h": target["horizon_impact"]["plus_1h"],
            "plus_3h_endpoint": target["horizon_impact"]["plus_3h_endpoint"],
            "plus_3h_potential_window": target["horizon_impact"]["plus_3h_potential_window"],
            "reason": "Targets are finite and causal; RH plateaus hide moisture ordering in affected samples but recovery and other dimensions remain represented.",
        },
        "multivariate_target_usability": target["multivariate_target_analysis"],
        "latent_vs_observed_state": {
            "observation_mode": "physics_true_state",
            "air_humidity_is_derived_observable": True,
            "latent_vapor_density_is_simulator_state": True,
            "excess_preclosure_vapor_persisted_as_state": False,
            "condensation_is_diagnostic_not_model_target": True,
            "implication": "RH=100 loses latent/dose information even though the simulator state and multivariate targets are not identical.",
        },
        "condensation_model_adequacy": {
            "classification": "ADEQUATE_WITH_LIMITATION",
            "adequate_for": "LEVEL_3_SHORT_HORIZON_BOUNDED_SYNTHETIC_DYNAMICS_WITH_FLAGS",
            "not_adequate_for": "EXACT_HARDWARE_CONDENSATION_DURATION_OR_UNQUALIFIED_NEAR_SATURATION_CONTROL",
            "mass_balance_closure": "PASS",
            "numerical_stability": "PASS",
            "same_step_latent_heat_feedback": False,
            "cover_surface_temperature": False,
            "explicit_mass_transfer_coefficient": False,
        },
        "action_envelope_validity": {
            "classification": "VALID_AS_SIMULATOR_PRIOR_NOT_HARDWARE_CALIBRATED",
            "independent_evidence_outside_hardware_operational_envelope": False,
            "action_itself_invalid": False,
        },
        "action_state_domain_interaction": {
            "present": True,
            "classification": "PLAUSIBLE_GENERAL_DIRECTION_BUT_NO_PREACTION_THRESHOLD_AUTHORIZED",
            "future_policy_methodologically_plausible": True,
            "scenario_specific_rule_allowed": False,
        },
        "pump_identifiability_status": {
            "classification": "ADEQUATE_WITH_LIMITATION",
            "raw_support": {"TRAIN": 96, "VALIDATION": 96},
            "matched_support": {"TRAIN": 84, "VALIDATION": 84},
            "converted_to_new_blocker": False,
            "direct_contradiction_with_target_usability_found": False,
        },
        "rh_guard_role_matrix": role_matrix,
        "extreme_state_policy_evaluation": {
            "E1_EXCLUDE_INVALID_SIMULATOR_STATES": "REQUIRED_FOR_HARD_FAILURES_NOT_TRIGGERED_BY_CURRENT_THREE",
            "E2_INCLUDE_VALID_BUT_FLAG_LIMITED_FIDELITY_STATES": "SUPPORTED_PENDING_SEMANTICS_IMPLEMENTATION",
            "E3_RESTRICT_DECLARED_DOMAIN": "NOT_AUTHORIZED_WITHOUT_INDEPENDENT_GENERAL_DOMAIN_RULE",
            "whole_run_rejection_supported": False,
        },
        "primary_decision": primary_decision,
        "decision_confidence": "HIGH",
        "decision_reason": (
            "Current >5% trajectories are numerically, mass-balance and causally valid; RH=100 is physically plausible, "
            "but its derived target loses latent information and current condensation fidelity is limited. The evidence "
            "supports a general domain warning/flagging semantics, not a binary numerical or whole-dataset exclusion."
        ),
        "remediation_authorization": authorization,
        "alternatives": alternatives,
        "rejected_options": [
            "NEW_NUMERIC_RH_THRESHOLD",
            "DELETE_EXACTLY_THREE_FAILED_RUNS",
            "SCENARIO_SPECIFIC_PUMP_RESTRICTION",
            "IMMEDIATE_PUMP_REDUCTION_FROM_OBSERVED_OUTCOME",
            "IMMEDIATE_PHYSICS_PATCH_WITH_LITERATURE_COEFFICIENT",
            "DIRECT_FAIL_TO_PASS_STATUS_FLIP",
            "DATASET_RELEASE_OR_MODEL_TRAINING_IN_B5",
        ],
        "post_hoc_bias_controls": [
            "framework committed before B5 evidence classification",
            "no new RH threshold",
            "all RH=100 observations included in scope, not only three >5% runs",
            "no scenario/run/window-specific eligibility rule",
            "no simulation, regeneration, model metric or action tuning",
            "next milestone must predeclare flags and eligibility before B3 re-audit",
        ],
        "external_evidence": {
            "used": True,
            "role": "INTERPRETATION_ONLY_NO_COEFFICIENT_TRANSFER",
            "sources": [
                {
                    "title": "Stanghellini and de Jong (1995), A model of humidity and its applications in a greenhouse",
                    "url": "https://doi.org/10.1016/0168-1923(95)02220-R",
                    "support": "Greenhouse vapor concentration is governed by transpiration, ventilation and cover condensation with feedbacks.",
                },
                {
                    "title": "FAO Good Agricultural Practices for greenhouse vegetable crops",
                    "url": "https://www.fao.org/4/i3284e/i3284e.pdf",
                    "support": "Condensation on cold surfaces is a physical high-humidity process and may be difficult to avoid entirely.",
                },
                {
                    "title": "Boulard et al. (1997), Performances of Greenhouses with Condensation on Cladding Materials",
                    "url": "https://doi.org/10.1006/jaer.1997.0187",
                    "support": "Cover condensation can be a dominant nighttime vapor sink and materially affect modeled RH.",
                },
            ],
        },
        "simulation_executed": False,
        "b3_rerun_executed": False,
        "dataset_modified": False,
        "physics_modified": False,
        "rh_guard_modified": False,
        "action_design_modified": False,
        "active_yaml_modified": False,
        "membership_modified": False,
        "heldout_loaded": False,
        "year_2025_used": False,
        "dataset_status": "REVIEW_REQUIRED",
        "ready_release": False,
        "model_training_executed": False,
        "next_recommended_work": {
            "recommended_milestone": "07C-B6_PREDECLARED_LIMITED_FIDELITY_FLAGS_AND_RH_READINESS_SEMANTICS_ACTIVATION",
            "primary_goal": "Define general near-saturation flags/training eligibility, activate the D2 role separation, and re-audit frozen B3 without simulation.",
            "why_this_should_be_next": "D2 authorizes semantics redesign; the warning cannot support release until its row/run flags, reporting and eligibility rules are predeclared and tested.",
            "evidence_supporting_it": [
                "numerical/mass/causal validity PASS",
                "23 saturated targets show medium RH target degeneracy",
                "condensation model is adequate with limitation for Level-3 short horizons",
                "hard 5% training exclusion is not justified",
            ],
            "decision_dependency": primary_decision,
            "prerequisites_already_satisfied": [
                "B3/B4 evidence frozen",
                "B5 framework locked before classification",
                "target/horizon scope quantified",
            ],
            "remaining_blockers": [
                "limited-fidelity flag schema",
                "general training eligibility semantics",
                "frozen B3 readiness re-audit",
            ],
            "remaining_risks": [
                "silent FAIL-to-PASS conversion",
                "humidity plateau underrepresented in evaluation",
                "future control use beyond validated synthetic domain",
            ],
            "what_should_be_done": (
                "Predeclare row/run warning flags applying to every saturation observation; separate numerical hard fail from domain warning; "
                "define stratified target reporting and training eligibility; test; re-audit frozen B3 exactly once without simulation."
            ),
            "what_should_not_be_done_yet": (
                "Do not release, train, change 5%, lower pump, alter physics, exclude three runs, or regenerate."
            ),
            "expected_outputs": [
                "RH readiness semantics specification",
                "limited-fidelity flag schema",
                "frozen B3 re-audit",
                "release authorization decision or exact remaining blocker",
            ],
            "would_it_require_simulation": False,
            "would_it_require_dataset_regeneration": False,
            "would_it_modify_physics": False,
            "would_it_modify_action_design": False,
            "would_it_modify_rh_readiness_semantics": True,
            "would_it_train_model": False,
            "confidence": "HIGH",
        },
        "artifact_tables": {
            "target_saturation_analysis": "target_saturation_analysis.csv",
            "affected_horizon_origins": "affected_horizon_origins.csv",
        },
    }
    return decision, evidence, {
        "target_saturation_analysis.csv": saturated_rows,
        "affected_horizon_origins.csv": affected_horizons,
    }


def markdown_report(decision: Mapping[str, Any]) -> str:
    target = decision["target_saturation_analysis"]
    h = decision["short_horizon_target_usability"]
    lines = [
        "# 1. Mục tiêu",
        "",
        "Milestone 07C-B5 quyết định ‘valid for training’ nghĩa là gì cho Targeted V2, claim Level 3 và forecast `+1h/+3h`. Đây là decision milestone: không simulation, remediation, threshold change, dataset change hoặc model training.",
        "",
        "# 2. B4 checkpoint",
        "",
        "B4 khóa `REVIEW_REQUIRED`, 168 runs, 144 pairs, 165 physics PASS/3 FAIL, 144/144 pair PASS và 26/27 readiness gates PASS. Ba failure là pump-induced RH guard only. Guard 5% là `PROJECT_HEURISTIC`; pump envelope là `SIMULATOR_PRIOR`; condensation `LIMITED_NEAR_SATURATION`; root cause aggregate `INTERACTION_OF_A_B_C`.",
        "",
        "# 3. Dataset claim Level 3",
        "",
        "Current claim là corpus `PHYSICS_INFORMED_SYNTHETIC` cho action-conditioned environment forecasting và planned-action consequence comparison trong selected PA1 simulator domain. Dataset không phải population estimate, hardware-calibrated digital twin hoặc external-validity proof. Optimization/control chỉ là future possible use và cần calibration/domain-safety audit riêng.",
        "",
        "# 4. Decision framework đã khóa",
        "",
        f"Framework `rh_readiness_decision_framework_v2.0` được commit trước classification tại `{FRAMEWORK_COMMIT[:7]}`; SHA-256 `{decision['decision_framework']['hash']}`. Framework khóa bốn tầng validity, hard-fail criteria, limited-fidelity review, target-degeneracy rule, horizon counting và decision D1–D6. Không weighted score, threshold mới hoặc scenario-specific rule.",
        "",
        "| Criterion | B5 classification |",
        "|---|---|",
    ]
    for name, value in decision["criteria"].items():
        lines.append(f"| `{name}` | `{value['status']}` |")
    lines.extend(
        [
            "",
            "# 5. Numerical validity",
            "",
            "`NUMERICAL_VALIDITY = PASS`. Ba >5% runs và toàn bộ tám runs có saturated targets đều finite; không NaN/Inf hoặc instability. Vì vậy 5% không được dùng như numerical hard-failure boundary.",
            "",
            "# 6. Physical plausibility của RH saturation",
            "",
            "`PHYSICAL_PLAUSIBILITY = PASS`. RH=100% và condensation có thể xảy ra vật lý. Current pathway pump→soil water→ET→vapor, ventilation removal, condensation sink và latent cooling nhất quán. FAO mô tả condensation khi moist greenhouse air gặp bề mặt lạnh và lưu ý hiện tượng có thể khó tránh hoàn toàn; literature greenhouse humidity cũng cân bằng transpiration, ventilation và cover condensation.",
            "",
            "# 7. RH guard provenance và role",
            "",
            "Guard 5% bắt đầu như simulator-validity/parameter-qualification heuristic, sau đó trở thành binary dataset-readiness exclusion. B5 quyết định: numerical gate `NO`; simulator-domain warning `YES`; hard dataset-readiness exclusion `NOT_JUSTIFIED`. Giá trị 5% không đổi trong B5.",
            "",
            "# 8. Near-saturation physics fidelity",
            "",
            "`NEAR_SATURATION_MODEL_FIDELITY = LIMITED`. Simulator giữ dynamics bounded và balances audit được, nhưng exact saturation persistence phụ thuộc simplified closure. Literature dùng cover condensation, surface transfer và feedback để ước lượng humidity; điều đó xác nhận fidelity gap, không cung cấp coefficient cho PA1.",
            "",
            "# 9. Condensation model adequacy",
            "",
            "`CONDENSATION_MODEL_ADEQUACY = ADEQUATE_WITH_LIMITATION` cho Level-3 short-horizon synthetic dynamics có flags. Nó không adequate cho exact hardware condensation duration hoặc unqualified near-saturation control. Excess vapor bị loại sau RK4; không có same-step latent feedback, cover temperature hoặc explicit mass-transfer coefficient.",
            "",
            "# 10. Target saturation / information loss",
            "",
            f"Có {decision['affected_scored_rows']}/{decision['total_scored_rows']} scored transition targets tại RH=100%, thuộc {decision['affected_runs']} runs, {decision['affected_pairs']} pairs, {decision['affected_scenarios']} scenarios và {decision['affected_windows']} windows. Tất cả 23 RH labels giống nhau nhưng target-state vapor density có 23 giá trị ({target['latent_state_at_saturated_target']['vapor_density_kg_m3']['minimum']:.6g}–{target['latent_state_at_saturated_target']['vapor_density_kg_m3']['maximum']:.6g} kg/m³) và interval condensation rate có 23 giá trị ({target['latent_state_at_saturated_target']['condensation_rate_kg_s']['minimum']:.6g}–{target['latent_state_at_saturated_target']['condensation_rate_kg_s']['maximum']:.6g} kg/s). Pump low/high cùng timestamp có RH=100 nhưng latent/soil/condensation khác tại {target['latent_state_at_saturated_target']['same_context_low_high_saturated_timestamp_count']} matched contexts/timestamps.",
            "",
            "`TARGET_SATURATION_INFORMATION_LOSS = true`; `TARGET_DEGENERACY_RISK = MEDIUM`. RH derived observable mất ordering của moisture/dose tại cap, nhưng scope xác định được và không làm toàn target vector hỏng.",
            "",
            "# 11. +1h / +3h target usability",
            "",
            f"Theo framework có {h['plus_1h']['total_eligible_origins']} eligible origins. `+1h`: {h['plus_1h']['affected_origins']} saturated endpoints. `+3h`: {h['plus_3h_endpoint']['affected_origins']} saturated endpoints; {h['plus_3h_potential_window']['affected_origins']} three-hour paths có ít nhất một saturated state. Năm runs chỉ có 1–2 saturated hours; ba runs có plateau >2h. Classification: `LIMITED_BUT_USABLE_WITH_PREDECLARED_FLAGS`, không phải 24h forecast assessment.",
            "",
            "# 12. Multivariate target implications",
            "",
            "Trong 23 saturated RH rows, air temperature, soil temperature, soil moisture và light targets đều finite và có variation. Do đó `WHOLE_VECTOR_INVALID = false`; limitation tập trung vào humidity dimension. Whole-run rejection không được hỗ trợ.",
            "",
            "# 13. Action × state domain interaction",
            "",
            "Pump actions vẫn valid như locked simulator priors và chưa hardware-calibrated. Không có evidence độc lập rằng low/high nằm ngoài hardware-operational envelope. Humid/wet/low-drying pre-state có thể tương tác với action và đi vào lower-fidelity region, nhưng B5 không đặt pre-state threshold hoặc rule theo scenario.",
            "",
            "# 14. Pump identifiability status",
            "",
            "Giữ nguyên B4: `ADEQUATE_WITH_LIMITATION`, raw 96/96 và matched 84/84. Không có mâu thuẫn trực tiếp mới với target usability; 84 không trở thành blocker mới.",
            "",
            "# 15. Dataset extreme-state policy",
            "",
            "E1 vẫn bắt buộc cho hard numerical/causal/corruption failures nhưng không bị kích hoạt bởi ba current runs. E2—giữ valid states kèm limited-fidelity flags—được evidence hỗ trợ, nhưng chỉ sau semantics milestone riêng. E3 chưa được authorize vì chưa có independent general action-state domain rule.",
            "",
            "# 16. Decision D1–D6",
            "",
            "`PRIMARY_DECISION = D2_RECLASSIFY_GUARD_AS_DOMAIN_WARNING`, confidence `HIGH`. Numerical/mass/causal validity PASS; saturation plausible; model/target fidelity LIMITED chứ không FAIL; và 5% không có derivation làm training-exclusion boundary. D1, D3 và D4 không đáp ứng rule đã khóa; D5 không cần thiết; evidence không UNKNOWN nên không chọn D6.",
            "",
            "# 17. Remediation authorization",
            "",
            "`REMEDIATION_AUTHORIZATION = RH_READINESS_SEMANTICS_REDESIGN`. Authorization chỉ cho milestone sau predeclare flags, eligibility và stratified audit rồi re-audit frozen B3. Nó không tự đổi FAIL→PASS, guard value, physics, action hoặc dataset.",
            "",
            "# 18. Các hướng bị bác bỏ",
            "",
            "Bác bỏ ngay: threshold mới; xóa đúng ba runs; rule riêng full_003/full_004; giảm pump theo observed 12.5/14.58%; copy condensation coefficient từ literature; trực tiếp đổi status; release/train trong B5. Physics upgrade và action-state policy chỉ deferred nếu future claim/domain evidence yêu cầu.",
            "",
            "# 19. Post-hoc bias controls",
            "",
            "Framework commit trước classification; audit bao phủ tất cả 23 saturated target rows, không chỉ ba guard failures; không threshold mới, scenario filter, simulation, model metric hoặc action tuning. B6 phải khóa flags/eligibility trước khi re-audit.",
            "",
            "# 20. Dataset readiness impact",
            "",
            "`TARGETED_V2_DATASET_STATUS = REVIEW_REQUIRED`; `READY_RELEASE = false`. B5 chỉ quyết định what must change next. Historical upstream bias vẫn `HIGH`, membership giữ khóa và claim không vượt Level 3.",
            "",
            "# 21. Limitations",
            "",
            "Kết luận chỉ bảo vệ current reduced simulator và +1/+3 Level-3 corpus. Nó không chứng minh hardware accuracy, disease-risk safety, external validity hoặc suitability cho autonomous control. B5 không train model nên target usability là structural audit, không phải performance claim.",
            "",
            "External evidence chỉ hỗ trợ interpretation: [Stanghellini & de Jong 1995](https://doi.org/10.1016/0168-1923(95)02220-R), [FAO greenhouse GAP](https://www.fao.org/4/i3284e/i3284e.pdf), và [Boulard et al. 1997](https://doi.org/10.1006/jaer.1997.0187). Không coefficient nào được copy vào simulator.",
            "",
            "# 22. Hướng công việc tiếp theo",
            "",
            "`RECOMMENDED: 07C-B6_PREDECLARED_LIMITED_FIDELITY_FLAGS_AND_RH_READINESS_SEMANTICS_ACTIVATION`. Khóa general row/run warning flags cho mọi saturation observation, tách numerical hard fail khỏi domain warning, định nghĩa training eligibility/stratified reporting và re-audit frozen B3 đúng một lần, không simulation. Chưa release, train, đổi 5%, pump hoặc physics.",
            "",
            "---",
            "",
            "Machine-readable decision: `artifacts/targeted_intervention_v2/b5_rh_semantics_decision/rh_readiness_model_adequacy_decision.json`.",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest-only", action="store_true")
    args = parser.parse_args()
    b4, b3, run_manifest, _pair_manifest = assert_checkpoint()
    evidence = build_evidence_manifest(b4, b3, run_manifest)
    write_json(B5_ARTIFACT / "input_evidence_manifest.json", evidence)
    if args.manifest_only:
        print(json.dumps({"status": "B5_INPUT_EVIDENCE_LOCKED", "files": len(evidence["relevant_file_hashes"])}))
        return 0

    decision, evidence_again, tables = build_decision()
    if evidence_again["input_inventory_sha256"] != evidence["input_inventory_sha256"]:
        raise RuntimeError("B5 input evidence changed during decision audit")
    for filename, frame in tables.items():
        write_csv(B5_ARTIFACT / filename, frame)
    decision["input_evidence_manifest_sha256"] = sha256_file(
        B5_ARTIFACT / "input_evidence_manifest.json"
    )
    decision["artifact_table_sha256"] = {
        filename: sha256_file(B5_ARTIFACT / filename) for filename in sorted(tables)
    }
    write_json(B5_ARTIFACT / "rh_readiness_model_adequacy_decision.json", decision)
    REPORT_PATH.write_text(markdown_report(decision), encoding="utf-8")
    print(
        json.dumps(
            {
                "status": "DECISION_COMPLETE",
                "primary_decision": decision["primary_decision"],
                "authorization": decision["remediation_authorization"],
                "affected_scored_rows": decision["affected_scored_rows"],
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
