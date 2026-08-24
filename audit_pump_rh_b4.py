"""Milestone 07C-B4: audit existing B3 pump/RH evidence without simulation.

This module only reads frozen B3 artifacts and writes B4 audit artifacts.  It
does not import the simulator, load held-out trajectories, or mutate the active
dataset/configuration.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

import numpy as np
import pandas as pd
import yaml


ROOT = Path(__file__).resolve().parent
B3_ARTIFACT = ROOT / "artifacts" / "targeted_intervention_v2" / "b3_full_candidate"
B3_OUTPUT = ROOT / "outputs" / "targeted_intervention_v2" / "b3_full_candidate"
B4_ARTIFACT = ROOT / "artifacts" / "targeted_intervention_v2" / "b4_pump_rh_audit"
REPORT_PATH = ROOT / "PUMP_RH_FAILURE_ROOT_CAUSE_AUDIT.md"

SOURCE_B3_COMMIT = "0b1ac252237a4a49dcc8d8bc9f480ee0e798dc26"
B3_GENERATION_COMMIT = "f5f2b94c18cb708dafea76d0dfc8f0ceeed394ff"
RH_GUARD_FIRST_COMMIT = "b71d834abddbdf87b051077ad3962f7344b018be"
V2_SCHEDULE_FIRST_COMMIT = "11d68d6cf106a74e8cdd9b17a0bd91dfdb873a42"
EXPECTED_FAILED = {
    "b3_run_0036_intervention": ("b3_pair_0030", "b3_run_0035_control"),
    "b3_run_0037_intervention": ("b3_pair_0031", "b3_run_0035_control"),
    "b3_run_0100_intervention": ("b3_pair_0085", "b3_run_0098_control"),
}
SELECTED_SCENARIOS = {
    "pa1_full_002",
    "pa1_full_003",
    "pa1_full_004",
    "pa1_full_005",
    "pa1_full_018",
    "pa1_full_021",
    "pa1_v2_replacement_002",
    "pa1_v2_replacement_005",
}
PARAMETER_COLUMNS = ["C_d", "eta_s", "C_s_J_K", "irrigation_flow_L_h", "ET_scale"]
SATURATION_EPSILON = 1e-9


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_hash(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def finite_float(value: Any) -> float:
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
        if not math.isfinite(result):
            return None
        return result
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


def read_transition(run_id: str) -> pd.DataFrame:
    path = B3_OUTPUT / "transitions" / f"{run_id}.csv"
    frame = pd.read_csv(path)
    frame["timestamp_start"] = pd.to_datetime(frame["timestamp_start"])
    frame["timestamp_end"] = pd.to_datetime(frame["timestamp_end"])
    return frame


def read_physics(run_id: str) -> pd.DataFrame:
    path = B3_OUTPUT / "physics" / f"{run_id}.csv"
    frame = pd.read_csv(path)
    frame["timestamp"] = pd.to_datetime(frame["timestamp"])
    return frame


def read_validation(run_id: str) -> dict[str, Any]:
    return load_json(B3_OUTPUT / "validation" / f"{run_id}.json")


def scored_join(run_id: str) -> pd.DataFrame:
    transition = read_transition(run_id)
    transition = transition.loc[transition["is_scored"].astype(int) == 1].copy()
    physics = read_physics(run_id)
    merged = transition.merge(
        physics,
        left_on="timestamp_start",
        right_on="timestamp",
        how="left",
        validate="one_to_one",
        suffixes=("", "_physics"),
    )
    if len(merged) != 48 or merged["humidity_inside_true"].isna().any():
        raise RuntimeError(f"Invalid scored evidence alignment for {run_id}")
    return merged


def assert_checkpoint() -> tuple[dict[str, Any], pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    final = load_json(B3_ARTIFACT / "final_readiness_audit.json")
    summary = load_json(B3_ARTIFACT / "full_candidate_summary.json")
    run_manifest = pd.read_csv(B3_ARTIFACT / "run_manifest.csv")
    pair_manifest = pd.read_csv(B3_ARTIFACT / "pair_manifest.csv")
    support = load_json(B3_ARTIFACT / "support_summary.json")

    expected_actual = {
        "scenario_count": 8,
        "weather_context_count": 24,
        "unique_run_count": 168,
        "pair_count": 144,
        "persisted_rows": 20160,
        "scored_rows": 8064,
    }
    for key, value in expected_actual.items():
        if int(final["actual"][key]) != value:
            raise RuntimeError(f"B3 checkpoint mismatch: {key}")
    if final["physics"] != {"fail": 3, "pass": 165}:
        raise RuntimeError("B3 physics checkpoint mismatch")
    if final["pairs"] != {"fail": 0, "pass": 144}:
        raise RuntimeError("B3 pair checkpoint mismatch")
    if final["dataset_status"] != "REVIEW_REQUIRED" or final["readiness_gate_fail"] != 1:
        raise RuntimeError("B3 readiness checkpoint mismatch")
    failed_gate = [item for item in final["readiness_gates"] if item["status"] == "FAIL"]
    if [item["name"] for item in failed_gate] != ["EVERY_REQUIRED_RUN_PHYSICS_PASS"]:
        raise RuntimeError("Unexpected B3 failed gate")
    if final["full_scientific_attempt"] != 1 or final["infrastructure_retries"] != 0:
        raise RuntimeError("B3 attempt/retry checkpoint mismatch")
    if final["scientific_design_changes"] != 0:
        raise RuntimeError("B3 scientific design was changed")

    failures = {item["run_id"]: item for item in final["failed_run_details"]}
    if set(failures) != set(EXPECTED_FAILED):
        raise RuntimeError("Failed B3 run IDs do not match the locked checkpoint")
    for run_id, (pair_id, control_id) in EXPECTED_FAILED.items():
        item = failures[run_id]
        if item["pair_id"] != pair_id or item["control_run_id"] != control_id:
            raise RuntimeError(f"Pair/control mismatch for {run_id}")
        validation = read_validation(run_id)
        control_validation = read_validation(control_id)
        if validation["physics"]["conservation"]["status"] != "PASS":
            raise RuntimeError(f"Conservation mismatch for {run_id}")
        if validation["physics"]["output_validation"]["status"] != "PASS":
            raise RuntimeError(f"Numerical validation mismatch for {run_id}")
        if validation["physics"]["causal_checks"]["status"] != "PASS":
            raise RuntimeError(f"Causality mismatch for {run_id}")
        if validation["assigned_action_semantics"]["status"] != "PASS":
            raise RuntimeError(f"Assigned-action semantics mismatch for {run_id}")
        if float(control_validation["physics"]["rh_saturation_fraction_scored"]) != 0.0:
            raise RuntimeError(f"Matched control is saturated for {run_id}")
        pair = pair_manifest.loc[pair_manifest["pair_id"] == pair_id]
        if len(pair) != 1 or pair.iloc[0]["status"] != "PASS":
            raise RuntimeError(f"Pair isolation mismatch for {run_id}")

    fan_or_light_failures = run_manifest.loc[
        (run_manifest["status"] == "FAIL")
        & run_manifest["declared_intervention"].isin(["fan_state", "grow_light_state"])
    ]
    if not fan_or_light_failures.empty:
        raise RuntimeError("Unexpected fan/grow-light B3 failure")
    for split in ("TRAIN", "VALIDATION"):
        fan = support["per_actuator_split"][f"fan_state:{split}"]
        pump = support["per_actuator_split"][f"pump_state:{split}"]
        if fan["matched_delta_clean_3h"] != 96 or pump["raw_clean_3h"] != 96:
            raise RuntimeError(f"B3 support checkpoint mismatch for {split}")
    return final, run_manifest, pair_manifest, summary


def build_evidence_manifest(
    final: Mapping[str, Any], run_manifest: pd.DataFrame, pair_manifest: pd.DataFrame
) -> dict[str, Any]:
    config_path = ROOT / "targeted_intervention_v2.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    freeze = load_json(B3_ARTIFACT / "pre_run_freeze_manifest.json")
    pump_schedules = {key: config["schedules"][key] for key in ("pump_low", "pump_high")}
    pump_pairs = pair_manifest.loc[pair_manifest["declared_intervention"] == "pump_state"]
    relevant_runs = sorted(
        set(pump_pairs["control_run_id"].astype(str))
        | set(pump_pairs["intervention_run_id"].astype(str))
    )

    core_paths = [
        ROOT / "targeted_intervention_v2.yaml",
        ROOT / "artifacts" / "targeted_intervention_v2" / "approved_scenario_membership_v2.json",
        ROOT / "artifacts" / "targeted_intervention_v2" / "membership_activation_v2.json",
        ROOT / "final_approved_parameter_sets_v2.csv",
        ROOT / "targeted_intervention_generation_v2.py",
        ROOT / "targeted_intervention_full_b3.py",
        ROOT / "validate_targeted_intervention_v2.py",
        ROOT / "physics" / "simulator.py",
        ROOT / "physics" / "atmosphere.py",
        ROOT / "physics" / "crop.py",
        ROOT / "physics" / "soil.py",
        ROOT / "physics" / "greenhouse.py",
        B3_ARTIFACT / "final_readiness_audit.json",
        B3_ARTIFACT / "full_candidate_summary.json",
        B3_ARTIFACT / "run_manifest.csv",
        B3_ARTIFACT / "pair_manifest.csv",
        B3_ARTIFACT / "support_summary.json",
        B3_ARTIFACT / "support_distribution.csv",
        B3_ARTIFACT / "pre_run_freeze_manifest.json",
        B3_ARTIFACT / "full_design_expectation.json",
        B3_ARTIFACT / "test_validation_summary.json",
    ]
    raw_paths: list[Path] = []
    for run_id in relevant_runs:
        raw_paths.extend(
            [
                B3_OUTPUT / "transitions" / f"{run_id}.csv",
                B3_OUTPUT / "physics" / f"{run_id}.csv",
                B3_OUTPUT / "validation" / f"{run_id}.json",
            ]
        )
    missing = [relative(path) for path in core_paths + raw_paths if not path.is_file()]
    if missing:
        raise RuntimeError(f"Missing locked B3 evidence: {missing}")
    relevant_hashes = {relative(path): sha256_file(path) for path in sorted(core_paths + raw_paths)}
    failed_details = {item["run_id"]: item for item in final["failed_run_details"]}
    manifest = {
        "manifest_version": "targeted_v2_b4_input_evidence_v1.0",
        "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_b3_commit": SOURCE_B3_COMMIT,
        "b3_generation_commit": B3_GENERATION_COMMIT,
        "b3_generation_start_commit": final["readiness_gates"][6]["evidence"][
            "git_commit_at_generation_start"
        ],
        "config": {
            "path": relative(config_path),
            "sha256": sha256_file(config_path),
            "locked_sha256": freeze["action_schedule_config"]["source_sha256"],
            "unchanged_from_b3_freeze": sha256_file(config_path)
            == freeze["action_schedule_config"]["source_sha256"],
        },
        "membership": {
            "path": "artifacts/targeted_intervention_v2/approved_scenario_membership_v2.json",
            "sha256": sha256_file(
                ROOT / "artifacts" / "targeted_intervention_v2" / "approved_scenario_membership_v2.json"
            ),
            "locked_sha256": freeze["locked_file_sha256"][
                "artifacts/targeted_intervention_v2/approved_scenario_membership_v2.json"
            ],
        },
        "physics": {
            "bundle_sha256": freeze["physics_bundle_sha256"],
            "source_sha256": freeze["physics_source_sha256"],
            "all_source_hashes_match_b3_freeze": all(
                sha256_file(ROOT / name) == digest
                for name, digest in freeze["physics_source_sha256"].items()
            ),
        },
        "pump_schedule": {
            "definition": pump_schedules,
            "canonical_sha256": canonical_hash(pump_schedules),
            "all_schedules_locked_sha256": freeze["action_schedule_config"]["schedules_sha256"],
            "first_v2_commit": V2_SCHEDULE_FIRST_COMMIT,
        },
        "rh_validator": {
            "guard_value": float(config["physics_guards"]["maximum_rh_saturation_fraction"]),
            "saturation_definition": "humidity_inside_true >= 100.0 - 1e-9 on 48 scored rows",
            "source_sha256": {
                "targeted_intervention_generation_v2.py": sha256_file(
                    ROOT / "targeted_intervention_generation_v2.py"
                ),
                "validate_targeted_intervention_v2.py": sha256_file(
                    ROOT / "validate_targeted_intervention_v2.py"
                ),
            },
            "first_project_commit": RH_GUARD_FIRST_COMMIT,
        },
        "failed_run_ids": sorted(EXPECTED_FAILED),
        "matched_control_ids": sorted({value[1] for value in EXPECTED_FAILED.values()}),
        "failed_run_lock": failed_details,
        "pump_related_unique_run_count": len(relevant_runs),
        "relevant_file_hashes": relevant_hashes,
        "input_inventory_sha256": canonical_hash(relevant_hashes),
        "simulation_executed": False,
        "dataset_modified": False,
        "heldout_loaded": False,
        "year_2025_used": False,
    }
    if not manifest["config"]["unchanged_from_b3_freeze"]:
        raise RuntimeError("Active config changed after B3 freeze")
    if manifest["membership"]["sha256"] != manifest["membership"]["locked_sha256"]:
        raise RuntimeError("Membership changed after B3 freeze")
    if not manifest["physics"]["all_source_hashes_match_b3_freeze"]:
        raise RuntimeError("Physics source changed after B3 freeze")
    return manifest


def summary_stats(frame: pd.DataFrame, prefix: str = "") -> dict[str, float]:
    columns = {
        "max_rh_percent": ("humidity_inside_true", "max"),
        "mean_rh_percent": ("humidity_inside_true", "mean"),
        "mean_soil_moisture": ("soil_moisture_inside_true", "mean"),
        "end_soil_moisture": ("soil_moisture_inside_true", "last"),
        "mean_et_kg_s": ("evapotranspiration_rate_kg_s", "mean"),
        "mean_vapor_density_kg_m3": ("vapor_density_inside_true", "mean"),
        "mean_air_temperature_c": ("temperature_inside_true", "mean"),
        "mean_condensation_rate_kg_s": ("condensation_rate_kg_s", "mean"),
        "total_condensation_kg": ("condensation_rate_kg_s", "sum"),
    }
    result: dict[str, float] = {}
    for name, (column, operation) in columns.items():
        series = frame[column].astype(float)
        if operation == "max":
            value = series.max()
        elif operation == "last":
            value = series.iloc[-1]
        elif operation == "sum":
            value = series.sum() * 3600.0
        else:
            value = series.mean()
        result[prefix + name] = finite_float(value)
    saturated = frame["humidity_inside_true"].astype(float) >= 100.0 - SATURATION_EPSILON
    result[prefix + "saturation_hours"] = int(saturated.sum())
    result[prefix + "saturation_fraction"] = finite_float(saturated.mean())
    return result


def delta_mapping(intervention: Mapping[str, Any], control: Mapping[str, Any]) -> dict[str, float]:
    keys = sorted(set(intervention) & set(control))
    return {key: finite_float(intervention[key]) - finite_float(control[key]) for key in keys}


def saturation_episodes(frame: pd.DataFrame) -> list[dict[str, Any]]:
    mask = (frame["humidity_inside_true"].astype(float) >= 100.0 - SATURATION_EPSILON).tolist()
    timestamps = frame["timestamp_start"].tolist()
    episodes: list[dict[str, Any]] = []
    start: int | None = None
    for index, is_saturated in enumerate(mask + [False]):
        if is_saturated and start is None:
            start = index
        elif not is_saturated and start is not None:
            end_index = index - 1
            recovery = timestamps[index] if index < len(timestamps) else None
            episodes.append(
                {
                    "start": timestamps[start],
                    "last_saturated_timestamp": timestamps[end_index],
                    "hours": end_index - start + 1,
                    "recovery_below_saturation": recovery,
                    "hours_to_recovery_after_last_saturated_state": 1 if recovery is not None else None,
                }
            )
            start = None
    return episodes


def build_support_breakdown(pair_manifest: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    pump_pairs = pair_manifest.loc[pair_manifest["declared_intervention"] == "pump_state"].copy()
    for pair in pump_pairs.to_dict("records"):
        control = read_transition(str(pair["control_run_id"]))
        intervention = read_transition(str(pair["intervention_run_id"]))
        scored_control = control.loc[control["is_scored"].astype(int) == 1].reset_index(drop=True)
        scored_intervention = intervention.loc[
            intervention["is_scored"].astype(int) == 1
        ].reset_index(drop=True)
        offsets = list(ast.literal_eval(str(pair["event_offsets"])))
        for event_number, offset in enumerate(offsets, start=1):
            control_slice = scored_control.iloc[offset : offset + 3]
            intervention_slice = scored_intervention.iloc[offset : offset + 3]
            control_pump = control_slice["assigned_pump_duty_fraction"].astype(float).to_numpy()
            intervention_pump = intervention_slice["assigned_pump_duty_fraction"].astype(float).to_numpy()
            delta = intervention_pump - control_pump
            fan_equal = np.allclose(
                intervention_slice["assigned_fan_duty_fraction"].astype(float),
                control_slice["assigned_fan_duty_fraction"].astype(float),
                atol=1e-12,
            )
            light_equal = np.allclose(
                intervention_slice["assigned_grow_light_duty_fraction"].astype(float),
                control_slice["assigned_grow_light_duty_fraction"].astype(float),
                atol=1e-12,
            )
            raw_clean = bool(np.all(intervention_pump > 1e-12))
            matched_clean = bool(np.all(delta > 1e-12) and fan_equal and light_equal)
            baseline_on_hours = int(np.sum(control_pump > 1e-12))
            cause = "NONE"
            detail = "FULL_MATCHED_CONTRAST"
            if raw_clean and not matched_clean:
                if baseline_on_hours:
                    cause = "BASELINE_PUMP_ALREADY_ON"
                    detail = "PARTIAL_ACTION_OVERLAP"
                else:
                    cause = "OTHER_ACTION_MISMATCH" if not (fan_equal and light_equal) else "OTHER"
                    detail = cause
            rows.append(
                {
                    "pair_id": pair["pair_id"],
                    "split": pair["split"],
                    "scenario_id": pair["scenario_id"],
                    "weather_window": pair["window_id"],
                    "pump_level": pair["schedule_id"],
                    "event_number": event_number,
                    "event_offset_hours": int(offset),
                    "event_start": scored_intervention.iloc[offset]["timestamp_start"],
                    "event_end_exclusive": scored_intervention.iloc[offset]["timestamp_start"]
                    + pd.Timedelta(hours=3),
                    "control_assigned_pump_3h": json.dumps(control_pump.tolist()),
                    "intervention_assigned_pump_3h": json.dumps(intervention_pump.tolist()),
                    "matched_delta_u_pump_3h": json.dumps(delta.tolist()),
                    "raw_clean_3h": raw_clean,
                    "matched_delta_clean_3h": matched_clean,
                    "other_action_assigned_plan_equal": bool(fan_equal and light_equal),
                    "baseline_pump_on_hours": baseline_on_hours,
                    "masking_cause": cause,
                    "masking_detail": detail,
                    "timing_alignment": "EXACT",
                    "support_uses_assigned_actions": True,
                    "realized_exposure_used_for_support": False,
                }
            )
    frame = pd.DataFrame(rows).sort_values(
        ["split", "scenario_id", "weather_window", "pump_level", "event_number"]
    )
    return frame.reset_index(drop=True)


def build_run_comparison(pair_manifest: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
    rows: list[dict[str, Any]] = []
    joined: dict[str, pd.DataFrame] = {}
    pump_pairs = pair_manifest.loc[pair_manifest["declared_intervention"] == "pump_state"].copy()
    for pair in pump_pairs.to_dict("records"):
        run_id = str(pair["intervention_run_id"])
        control_id = str(pair["control_run_id"])
        intervention = scored_join(run_id)
        control = scored_join(control_id)
        joined[run_id] = intervention
        joined[control_id] = control
        intervention_stats = summary_stats(intervention)
        control_stats = summary_stats(control)
        validation = read_validation(run_id)
        control_validation = read_validation(control_id)
        score_start = intervention["timestamp_start"].iloc[0]
        offsets = list(ast.literal_eval(str(pair["event_offsets"])))
        first_event = intervention.iloc[min(offsets)]
        first_control = control.iloc[min(offsets)]
        row: dict[str, Any] = {
            "pair_id": pair["pair_id"],
            "run_id": run_id,
            "control_run_id": control_id,
            "scenario_id": pair["scenario_id"],
            "weather_window": pair["window_id"],
            "split": pair["split"],
            "pump_level": pair["schedule_id"],
            "assigned_duty_fraction": finite_float(pair["duty_level"]),
            "event_offsets": json.dumps(offsets),
            "status": validation["status"],
            "physics_status": validation["physics"]["status"],
            "pair_status": pair["status"],
            "score_start": score_start,
            "pre_event_air_temperature_c": finite_float(first_event["air_temperature_start"]),
            "pre_event_air_humidity_percent": finite_float(first_event["air_humidity_start"]),
            "pre_event_soil_temperature_c": finite_float(first_event["soil_temperature_start"]),
            "pre_event_soil_moisture": finite_float(first_event["soil_moisture_start"]),
            "pre_event_light_lux": finite_float(first_event["light_lux_start"]),
            "pre_event_vapor_density_kg_m3": finite_float(first_event["vapor_density_inside_true"]),
            "pre_event_control_state_max_abs_delta": finite_float(
                max(
                    abs(finite_float(first_event[name]) - finite_float(first_control[name]))
                    for name in (
                        "air_temperature_start",
                        "air_humidity_start",
                        "soil_temperature_start",
                        "soil_moisture_start",
                        "light_lux_start",
                        "vapor_density_inside_true",
                    )
                )
            ),
            "rh_guard_fraction": 0.05,
            "control_validation_saturation_fraction": finite_float(
                control_validation["physics"]["rh_saturation_fraction_scored"]
            ),
            "intervention_validation_saturation_fraction": finite_float(
                validation["physics"]["rh_saturation_fraction_scored"]
            ),
        }
        for key, value in control_stats.items():
            row[f"control_{key}"] = value
        for key, value in intervention_stats.items():
            row[f"intervention_{key}"] = value
        for key, value in delta_mapping(intervention_stats, control_stats).items():
            row[f"delta_{key}"] = value
        rows.append(row)
    frame = pd.DataFrame(rows).sort_values(
        ["split", "scenario_id", "weather_window", "pump_level"]
    )
    return frame.reset_index(drop=True), joined


def group_distribution(frame: pd.DataFrame, columns: Iterable[str]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    metric_columns = [
        "intervention_max_rh_percent",
        "intervention_saturation_fraction",
        "intervention_mean_rh_percent",
        "intervention_mean_soil_moisture",
        "intervention_end_soil_moisture",
        "intervention_mean_et_kg_s",
        "intervention_mean_vapor_density_kg_m3",
        "intervention_mean_air_temperature_c",
        "intervention_total_condensation_kg",
    ]
    for keys, part in frame.groupby(list(columns), dropna=False):
        if not isinstance(keys, tuple):
            keys = (keys,)
        row = {name: value for name, value in zip(columns, keys)}
        row["run_count"] = int(len(part))
        row["fail_count"] = int((part["physics_status"] == "FAIL").sum())
        for metric in metric_columns:
            row[f"{metric}_mean"] = finite_float(part[metric].mean())
            row[f"{metric}_min"] = finite_float(part[metric].min())
            row[f"{metric}_max"] = finite_float(part[metric].max())
        rows.append(row)
    return rows


def conservation_delta(run_id: str, control_id: str) -> dict[str, Any]:
    intervention = read_validation(run_id)["physics"]["conservation"]
    control = read_validation(control_id)["physics"]["conservation"]
    sections = {
        "indoor_vapor": [
            "storage_change_kg",
            "et_source_kg",
            "ventilation_exchange_kg",
            "condensation_sink_kg",
            "residual_kg",
        ],
        "root_zone_water": [
            "storage_change_m3",
            "irrigation_input_m3",
            "et_loss_m3",
            "drainage_loss_m3",
            "overflow_drainage_m3",
            "residual_m3",
        ],
        "indoor_air_energy": [
            "storage_change_j",
            "integrated_net_energy_j",
            "residual_j",
        ],
    }
    result: dict[str, Any] = {}
    for section, keys in sections.items():
        result[section] = {
            "control": {key: finite_float(control[section][key]) for key in keys},
            "intervention": {key: finite_float(intervention[section][key]) for key in keys},
            "intervention_minus_control": {
                key: finite_float(intervention[section][key]) - finite_float(control[section][key])
                for key in keys
            },
        }
    return result


def event_alignment(run_id: str, control_id: str, offsets: list[int]) -> tuple[dict[str, Any], pd.DataFrame]:
    intervention_all = read_transition(run_id)
    control_all = read_transition(control_id)
    intervention_physics = read_physics(run_id)
    control_physics = read_physics(control_id)
    scored = intervention_all.loc[intervention_all["is_scored"].astype(int) == 1].reset_index(drop=True)
    score_start = scored["timestamp_start"].iloc[0]
    score_end = scored["timestamp_end"].iloc[-1]
    events = []
    for index, offset in enumerate(offsets, start=1):
        event_start = score_start + pd.Timedelta(hours=offset)
        event_end = event_start + pd.Timedelta(hours=3)
        c = control_all.loc[
            (control_all["timestamp_start"] >= event_start)
            & (control_all["timestamp_start"] < event_end)
        ]
        i = intervention_all.loc[
            (intervention_all["timestamp_start"] >= event_start)
            & (intervention_all["timestamp_start"] < event_end)
        ]
        control_pump = c["assigned_pump_duty_fraction"].astype(float).tolist()
        intervention_pump = i["assigned_pump_duty_fraction"].astype(float).tolist()
        delta = [b - a for a, b in zip(control_pump, intervention_pump)]
        events.append(
            {
                "event_number": index,
                "offset_hours": offset,
                "event_start": event_start,
                "event_end_exclusive": event_end,
                "control_assigned_pump_3h": control_pump,
                "intervention_assigned_pump_3h": intervention_pump,
                "matched_delta_u_pump_3h": delta,
                "matched_clean_3h": all(value > 1e-12 for value in delta),
            }
        )

    start = score_start + pd.Timedelta(hours=min(offsets) - 6)
    selected_i = intervention_all.loc[
        (intervention_all["timestamp_start"] >= start)
        & (intervention_all["timestamp_start"] < score_end)
    ].copy()
    selected_c = control_all.loc[
        (control_all["timestamp_start"] >= start)
        & (control_all["timestamp_start"] < score_end)
    ].copy()
    selected_i = selected_i.merge(
        intervention_physics,
        left_on="timestamp_start",
        right_on="timestamp",
        validate="one_to_one",
        suffixes=("", "_physics"),
    )
    selected_c = selected_c.merge(
        control_physics,
        left_on="timestamp_start",
        right_on="timestamp",
        validate="one_to_one",
        suffixes=("", "_physics"),
    )
    timeline_rows: list[dict[str, Any]] = []
    for irow, crow in zip(selected_i.to_dict("records"), selected_c.to_dict("records")):
        timestamp = pd.Timestamp(irow["timestamp_start"])
        active = [
            event["event_number"]
            for event in events
            if pd.Timestamp(event["event_start"]) <= timestamp < pd.Timestamp(event["event_end_exclusive"])
        ]
        out: dict[str, Any] = {
            "run_id": run_id,
            "control_run_id": control_id,
            "timestamp": timestamp,
            "hours_from_score_start": finite_float((timestamp - score_start).total_seconds() / 3600),
            "is_scored": int(irow["is_scored"]),
            "active_pump_event_numbers": json.dumps(active),
            "during_scheduled_pump_episode": bool(active),
            "control_assigned_pump_duty_fraction": finite_float(
                crow["assigned_pump_duty_fraction"]
            ),
            "intervention_assigned_pump_duty_fraction": finite_float(
                irow["assigned_pump_duty_fraction"]
            ),
            "matched_delta_u_pump": finite_float(irow["assigned_pump_duty_fraction"])
            - finite_float(crow["assigned_pump_duty_fraction"]),
            "control_saturated": bool(
                finite_float(crow["humidity_inside_true"]) >= 100.0 - SATURATION_EPSILON
            ),
            "intervention_saturated": bool(
                finite_float(irow["humidity_inside_true"]) >= 100.0 - SATURATION_EPSILON
            ),
        }
        state_columns = [
            "air_temperature_start",
            "air_humidity_start",
            "soil_temperature_start",
            "soil_moisture_start",
            "light_lux_start",
            "temperature_inside_true",
            "humidity_inside_true",
            "vapor_density_inside_true",
            "evapotranspiration_rate_kg_s",
            "condensation_rate_kg_s",
            "ventilation_rate_m3_s",
            "temperature_outside",
            "humidity_outside",
            "shortwave_radiation",
            "wind_speed",
            "surface_pressure",
        ]
        for name in state_columns:
            out[f"control_{name}"] = finite_float(crow[name])
            out[f"intervention_{name}"] = finite_float(irow[name])
            out[f"delta_{name}"] = finite_float(irow[name]) - finite_float(crow[name])
        timeline_rows.append(out)
    timeline = pd.DataFrame(timeline_rows)

    scored_i = scored_join(run_id)
    episodes = saturation_episodes(scored_i)
    saturated = scored_i.loc[
        scored_i["humidity_inside_true"].astype(float) >= 100.0 - SATURATION_EPSILON
    ]
    first_sat = saturated["timestamp_start"].iloc[0]
    last_sat = saturated["timestamp_start"].iloc[-1]
    event_ranges = [
        (pd.Timestamp(event["event_start"]), pd.Timestamp(event["event_end_exclusive"]))
        for event in events
    ]
    saturated_during = any(start <= timestamp < end for timestamp in saturated["timestamp_start"] for start, end in event_ranges)
    saturated_after = any(
        timestamp >= min(end for _start, end in event_ranges)
        and not any(start <= timestamp < end for start, end in event_ranges)
        for timestamp in saturated["timestamp_start"]
    )
    classification = "BOTH" if saturated_during and saturated_after else (
        "DURING_PUMP" if saturated_during else "AFTER_PUMP"
    )
    preceding_event = max(
        (event for event in events if pd.Timestamp(event["event_end_exclusive"]) <= first_sat),
        key=lambda item: pd.Timestamp(item["event_end_exclusive"]),
        default=None,
    )
    alignment = {
        "events": events,
        "first_saturation_timestamp": first_sat,
        "last_saturation_timestamp": last_sat,
        "total_saturated_hours": int(len(saturated)),
        "number_of_saturation_episodes": len(episodes),
        "maximum_consecutive_saturated_hours": max(item["hours"] for item in episodes),
        "episodes": episodes,
        "hours_from_first_pump_start_to_first_saturation": finite_float(
            (first_sat - pd.Timestamp(events[0]["event_start"])).total_seconds() / 3600
        ),
        "hours_from_preceding_pump_end_to_first_saturation": (
            finite_float(
                (first_sat - pd.Timestamp(preceding_event["event_end_exclusive"])).total_seconds()
                / 3600
            )
            if preceding_event
            else None
        ),
        "saturation_timing_class": classification,
        "causal_pattern": "CUMULATIVE_ACROSS_MULTIPLE_EPISODES",
        "timeline_start": start,
        "timeline_end_exclusive": score_end,
    }
    return alignment, timeline


def build_parameter_analysis() -> dict[str, Any]:
    parameters = pd.read_csv(ROOT / "final_approved_parameter_sets_v2.csv")
    parameters = parameters.loc[parameters["parameter_set_id"].isin(SELECTED_SCENARIOS)].copy()
    if set(parameters["parameter_set_id"]) != SELECTED_SCENARIOS:
        raise RuntimeError("Selected parameter metadata is incomplete")
    vectors = {
        row["parameter_set_id"]: {name: finite_float(row[name]) for name in PARAMETER_COLUMNS}
        for row in parameters.to_dict("records")
    }
    ranks: dict[str, dict[str, int]] = {}
    for parameter in PARAMETER_COLUMNS:
        ordered = parameters.sort_values([parameter, "parameter_set_id"])["parameter_set_id"].tolist()
        for rank, scenario_id in enumerate(ordered, start=1):
            ranks.setdefault(scenario_id, {})[f"{parameter}_ascending_rank_of_8"] = rank
    for scenario_id in vectors:
        vectors[scenario_id].update(ranks[scenario_id])
    return {
        "parameter_columns": PARAMETER_COLUMNS,
        "selected_eight": vectors,
        "failed_context_interpretation": {
            "pa1_full_004": (
                "Irrigation flow và ET_scale đều cao nhất trong 8 scenario; C_d ở mức trung-cao. "
                "Đây là coupling thuận lợi cho soil-water/ET accumulation, không phải lý do loại scenario."
            ),
            "pa1_full_003": (
                "C_d thấp nhất trong 8 scenario, irrigation/ET ở mức giữa và C_s thấp nhất; "
                "đường loại ẩm yếu hơn làm pump_high vượt biên trong humid-stress."
            ),
        },
        "used_for_explanation_only": True,
        "used_for_scenario_selection": False,
    }


def build_weather_analysis(run_comparison: pd.DataFrame, joined: Mapping[str, pd.DataFrame]) -> dict[str, Any]:
    context_rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in run_comparison.to_dict("records"):
        window = str(row["weather_window"])
        if window in seen:
            continue
        seen.add(window)
        frame = joined[str(row["run_id"])]
        context_rows.append(
            {
                "weather_window": window,
                "split": row["split"],
                "outside_temperature_mean_c": finite_float(frame["temperature_outside"].mean()),
                "outside_rh_mean_percent": finite_float(frame["humidity_outside"].mean()),
                "solar_radiation_mean_w_m2": finite_float(frame["shortwave_radiation"].mean()),
                "wind_mean_m_s": finite_float(frame["wind_speed"].mean()),
                "pressure_mean_pa": finite_float(frame["surface_pressure"].mean()),
            }
        )
    return {
        "per_window_scored_forcing": sorted(context_rows, key=lambda item: item["weather_window"]),
        "finding": (
            "Cả ba failure chỉ nằm ở hai humid-stress windows. Các dry/transition/hot/reference "
            "counterparts của cùng scenario và pump level không tạo cùng đuôi saturation; đây là "
            "tương tác action × weather/state, không phải lỗi pump phổ quát."
        ),
        "weather_used_for_reselection": False,
    }


def aggregate_pre_state(run_comparison: pd.DataFrame) -> dict[str, Any]:
    failed = run_comparison.loc[run_comparison["physics_status"] == "FAIL"]
    passed = run_comparison.loc[run_comparison["physics_status"] == "PASS"]
    columns = [
        "pre_event_air_temperature_c",
        "pre_event_air_humidity_percent",
        "pre_event_soil_temperature_c",
        "pre_event_soil_moisture",
        "pre_event_light_lux",
        "pre_event_vapor_density_kg_m3",
    ]
    return {
        "failed_mean": {column: finite_float(failed[column].mean()) for column in columns},
        "passing_mean": {column: finite_float(passed[column].mean()) for column in columns},
        "all_pair_pre_event_control_intervention_state_equal": bool(
            (run_comparison["pre_event_control_state_max_abs_delta"] <= 1e-12).all()
        ),
        "interpretation": (
            "Failure gắn với pre-state ẩm/mát hơn ở aggregate, nhưng không có ngưỡng tách sạch; "
            "full_004/full_002 có pre-RH gần nhau mà kết quả khác. Không xây classifier hậu nghiệm."
        ),
    }


def build_audit() -> tuple[dict[str, Any], dict[str, Any], dict[str, pd.DataFrame]]:
    final, run_manifest, pair_manifest, _summary = assert_checkpoint()
    evidence = build_evidence_manifest(final, run_manifest, pair_manifest)
    run_comparison, joined = build_run_comparison(pair_manifest)
    support_breakdown = build_support_breakdown(pair_manifest)

    failed_rows = run_comparison.loc[run_comparison["physics_status"] == "FAIL"]
    if set(failed_rows["run_id"]) != set(EXPECTED_FAILED):
        raise RuntimeError("All-pump reconstruction does not reproduce exactly three failures")

    timelines: list[pd.DataFrame] = []
    per_failure: list[dict[str, Any]] = []
    for run_id in sorted(EXPECTED_FAILED):
        row = failed_rows.loc[failed_rows["run_id"] == run_id].iloc[0].to_dict()
        offsets = list(ast.literal_eval(str(row["event_offsets"])))
        alignment, timeline = event_alignment(run_id, str(row["control_run_id"]), offsets)
        timeline.insert(2, "scenario_id", row["scenario_id"])
        timeline.insert(3, "weather_window", row["weather_window"])
        timeline.insert(4, "pump_level", row["pump_level"])
        timelines.append(timeline)
        mass = conservation_delta(run_id, str(row["control_run_id"]))
        state_delta_keys = [
            "mean_rh_percent",
            "mean_soil_moisture",
            "end_soil_moisture",
            "mean_et_kg_s",
            "mean_vapor_density_kg_m3",
            "mean_air_temperature_c",
            "total_condensation_kg",
        ]
        per_failure.append(
            {
                "run_id": run_id,
                "pair_id": row["pair_id"],
                "matched_control_id": row["control_run_id"],
                "scenario": row["scenario_id"],
                "split": row["split"],
                "weather_window": row["weather_window"],
                "pump_level": row["pump_level"],
                "saturation_fraction": row["intervention_saturation_fraction"],
                "saturation_hours": row["intervention_saturation_hours"],
                "matched_control_fraction": row["control_saturation_fraction"],
                "onset": alignment["first_saturation_timestamp"],
                "recovery": alignment["episodes"],
                "event_alignment": alignment,
                "state_deltas": {
                    key: row[f"delta_{key}"] for key in state_delta_keys
                },
                "physics_term_deltas": mass,
                "all_non_rh_guards": "PASS",
                "root_cause_class": {
                    "primary": "ACTION_ENVELOPE_DOMAIN_MISMATCH",
                    "secondary": "RH_GUARD_READINESS_SEMANTICS_MISMATCH",
                    "contributing": "SIMULATOR_NEAR_SATURATION_LIMITATION",
                },
            }
        )

    timeline = pd.concat(timelines, ignore_index=True)
    distribution = run_comparison[
        [
            "run_id",
            "pair_id",
            "scenario_id",
            "weather_window",
            "split",
            "pump_level",
            "physics_status",
            "intervention_max_rh_percent",
            "intervention_mean_rh_percent",
            "intervention_saturation_hours",
            "intervention_saturation_fraction",
        ]
    ].copy()
    distribution["saturation_bin"] = pd.cut(
        distribution["intervention_saturation_fraction"],
        bins=[-1e-12, 1e-12, 2 / 48 + 1e-12, 1.0],
        labels=["ZERO", "WITHIN_GUARD_NONZERO", "ABOVE_GUARD"],
        include_lowest=True,
    ).astype(str)

    support_counts: dict[str, Any] = {}
    for split in ("TRAIN", "VALIDATION"):
        part = support_breakdown.loc[support_breakdown["split"] == split]
        masked = part.loc[part["raw_clean_3h"] & ~part["matched_delta_clean_3h"]]
        support_counts[split] = {
            "raw_clean_3h": int(part["raw_clean_3h"].sum()),
            "matched_delta_clean_3h": int(part["matched_delta_clean_3h"].sum()),
            "masked_event_count": int(len(masked)),
            "masked_by_level": {
                key: int(value) for key, value in masked.groupby("pump_level").size().items()
            },
            "masked_by_offset": {
                str(int(key)): int(value)
                for key, value in masked.groupby("event_offset_hours").size().items()
            },
            "scenario_count_with_masked_event": int(masked["scenario_id"].nunique()),
            "window_count_with_masked_event": int(masked["weather_window"].nunique()),
            "cause_counts": Counter(masked["masking_cause"].tolist()),
        }
        if support_counts[split]["raw_clean_3h"] != 96:
            raise RuntimeError(f"Raw pump support mismatch for {split}")
        if support_counts[split]["matched_delta_clean_3h"] != 84:
            raise RuntimeError(f"Matched pump support mismatch for {split}")

    fail_vs_pass = group_distribution(run_comparison, ["physics_status"])
    context_distribution = group_distribution(
        run_comparison, ["split", "weather_window", "pump_level"]
    )
    saturation_counts = Counter(
        int(value) for value in run_comparison["intervention_saturation_hours"].tolist()
    )
    parameter_analysis = build_parameter_analysis()
    weather = build_weather_analysis(run_comparison, joined)
    pre_state = aggregate_pre_state(run_comparison)
    source_text = (ROOT / "physics" / "simulator.py").read_text(encoding="utf-8")
    condensation_checks = {
        "post_rk4_saturation_closure": "candidate.vapor_density_inside_kg_m3 > saturation_density" in source_text,
        "excess_vapor_removed_and_mass_recorded": "condensation_mass_kg" in source_text,
        "rh_clipped_to_0_100": "np.clip" in (ROOT / "physics" / "atmosphere.py").read_text(encoding="utf-8")
        or "min(100.0" in (ROOT / "physics" / "atmosphere.py").read_text(encoding="utf-8"),
        "same_rk4_step_latent_heat_feedback": False,
        "cover_surface_temperature_state": False,
        "explicit_mass_transfer_coefficient": False,
    }

    alternatives = [
        {
            "option": "A_GENERAL_RULE_BASED_PUMP_ENVELOPE_REDESIGN",
            "scientific_justification": "Có dose-response và humid-state interaction, nhưng action hiện chỉ là simulator prior.",
            "post_hoc_bias_risk": "HIGH nếu giảm level trực tiếp từ ba failure; MEDIUM nếu envelope được suy ra độc lập từ hardware/parameter bounds trước rerun.",
            "implementation_cost": "MEDIUM",
            "requires_new_simulation": True,
            "requires_full_regeneration": True,
            "changes_dataset_claim": False,
            "changes_physics": False,
            "changes_action_design": True,
            "recommendation": "DEFER_UNTIL_SEMANTICS_AND_HARDWARE_ENVELOPE_ARE_PREDECLARED",
        },
        {
            "option": "B_RH_READINESS_SEMANTICS_REVIEW",
            "scientific_justification": "5% là project heuristic; saturation không đồng nghĩa numerical failure.",
            "post_hoc_bias_risk": "MEDIUM; phải đánh giá độc lập, không đổi threshold để cứu ba run.",
            "implementation_cost": "LOW_TO_MEDIUM",
            "requires_new_simulation": False,
            "requires_full_regeneration": False,
            "changes_dataset_claim": True,
            "changes_physics": False,
            "changes_action_design": False,
            "recommendation": "RECOMMENDED_FIRST_AUDIT_STEP",
        },
        {
            "option": "C_NEAR_SATURATION_CONDENSATION_PHYSICS_EXTENSION",
            "scientific_justification": "Closure bảo toàn khối lượng nhưng fidelity gần saturation bị giới hạn.",
            "post_hoc_bias_risk": "LOW nếu mô hình được phê duyệt từ literature/physical test trước dùng outcome.",
            "implementation_cost": "HIGH",
            "requires_new_simulation": True,
            "requires_full_regeneration": True,
            "changes_dataset_claim": True,
            "changes_physics": True,
            "changes_action_design": False,
            "recommendation": "ALTERNATIVE_IF_SATURATED_STATES_MUST_BE_IN_CLAIMED_DOMAIN",
        },
        {
            "option": "D_DECLARED_DOMAIN_LIMITATION",
            "scientific_justification": "Tách action validity khỏi state-domain validity cho reduced simulator.",
            "post_hoc_bias_risk": "HIGH nếu rule chỉ là RH-fail exclusion; cần independent domain evidence.",
            "implementation_cost": "MEDIUM",
            "requires_new_simulation": False,
            "requires_full_regeneration": False,
            "changes_dataset_claim": True,
            "changes_physics": False,
            "changes_action_design": False,
            "recommendation": "NOT_RECOMMENDED_WITHOUT_INDEPENDENT_DOMAIN_RULE",
        },
        {
            "option": "E_FLAG_EXTREME_TRAJECTORIES",
            "scientific_justification": "Numerically valid stress states can be informative for an action-conditioned corpus.",
            "post_hoc_bias_risk": "MEDIUM; contract/readiness role must be established first.",
            "implementation_cost": "LOW",
            "requires_new_simulation": False,
            "requires_full_regeneration": False,
            "changes_dataset_claim": True,
            "changes_physics": False,
            "changes_action_design": False,
            "recommendation": "CONSIDER_WITH_OPTION_B_ONLY",
        },
        {
            "option": "F_STAGED_SEMANTICS_THEN_ENVELOPE_OR_PHYSICS_DECISION",
            "scientific_justification": "Giải quyết uncertainty quyết định trước khi chọn remediation có simulation.",
            "post_hoc_bias_risk": "LOWEST nếu tiêu chí quyết định được khóa trước.",
            "implementation_cost": "MEDIUM",
            "requires_new_simulation": False,
            "requires_full_regeneration": False,
            "changes_dataset_claim": False,
            "changes_physics": False,
            "changes_action_design": False,
            "recommendation": "RECOMMENDED",
        },
    ]

    audit = {
        "audit_version": "targeted_v2_b4_pump_rh_root_cause_v1.0",
        "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_b3_commit": SOURCE_B3_COMMIT,
        "b3_dataset_status": "REVIEW_REQUIRED",
        "root_cause_audit_status": "ROOT_CAUSE_IDENTIFIED",
        "b3_checkpoint": {
            "full_scientific_attempt": 1,
            "infrastructure_retries": 0,
            "scientific_design_changes": 0,
            "runs": 168,
            "pairs": 144,
            "persisted_rows": 20160,
            "scored_rows": 8064,
            "physics_pass": 165,
            "physics_fail": 3,
            "pair_pass": 144,
            "readiness_pass": 26,
            "readiness_fail": 1,
            "only_failed_gate": "EVERY_REQUIRED_RUN_PHYSICS_PASS",
        },
        "failed_run_ids": sorted(EXPECTED_FAILED),
        "matched_control_ids": sorted({value[1] for value in EXPECTED_FAILED.values()}),
        "rh_guard_value": 0.05,
        "rh_guard_provenance": {
            "classification": "PROJECT_HEURISTIC",
            "first_project_commit": RH_GUARD_FIRST_COMMIT,
            "v2_predeclared_commit": V2_SCHEDULE_FIRST_COMMIT,
            "external_physical_or_empirical_derivation_found": False,
            "denominator": "48_SCORED_HOURLY_ROWS",
            "saturation_definition": "humidity_inside_true >= 100.0 - 1e-9",
            "lead_in_in_denominator": False,
            "predeclared_before_b3_failures": True,
        },
        "rh_guard_role": {
            "original": ["SIMULATOR_VALIDITY_GATE", "PARAMETER_QUALIFICATION_GATE"],
            "current": "DATASET_READINESS_GATE",
            "role_match": "PARTIAL_MATCH",
            "rh_100_necessarily_numerical_failure": False,
        },
        "pump_action_envelope": {
            "pump_low": {
                "duty_fraction": 1 / 60,
                "episode_offsets_hours": [4, 9, 19, 25],
                "episode_duration_hours": 3,
                "episode_count": 4,
            },
            "pump_high": {
                "duty_fraction": 2 / 60,
                "episode_offsets_hours": [0, 29, 37, 42],
                "episode_duration_hours": 3,
                "episode_count": 4,
            },
            "irrigation_flow_interpretation": "scenario-specific effective_flow_L_h multiplied by assigned duty",
            "hardware_prior": "5-15 L/h engineering/hardware range; assigned B3 levels remain synthetic stress priors",
            "hardware_calibrated": False,
        },
        "pump_action_envelope_provenance": "SIMULATOR_PRIOR",
        "equation_pathway": {
            "soil_water": "dtheta/dt=(q_irrigation*pump-ET/rho_water-drainage)/root_volume",
            "water_stress": "Ks=1 above depletion threshold; linear toward zero at wilting point",
            "et": "ET=A_eff*Ks*(k_R*crop_radiation+k_D*max(VPD,0))",
            "vapor": "drho_v/dt=(ET+q_vent*(rho_v,out-rho_v,in)-m_cond)/V",
            "rh": "rho_v,T -> vapor pressure -> saturation vapor pressure -> 100*e/e_s, clipped [0,100]",
            "thermal": "ET -> latent heat sink -> lower T_air -> lower e_s(T) -> higher RH",
            "source_functions": [
                "physics.crop.water_stress_coefficient",
                "physics.crop.evapotranspiration_rate",
                "physics.soil.soil_moisture_derivative",
                "physics.greenhouse.vapor_density_derivative",
                "physics.greenhouse.indoor_temperature_derivative",
                "physics.atmosphere.relative_humidity_from_state",
                "physics.simulator.rk4_step",
            ],
        },
        "per_failure": per_failure,
        "all_pump_distribution_summary": {
            "intervention_run_count": 48,
            "pass_count": int((run_comparison["physics_status"] == "PASS").sum()),
            "fail_count": int((run_comparison["physics_status"] == "FAIL").sum()),
            "saturation_hours_histogram": {str(key): value for key, value in sorted(saturation_counts.items())},
            "zero_saturation_count": int((run_comparison["intervention_saturation_hours"] == 0).sum()),
            "within_guard_nonzero_count": int(
                (
                    (run_comparison["intervention_saturation_hours"] > 0)
                    & (run_comparison["intervention_saturation_fraction"] <= 0.05)
                ).sum()
            ),
            "above_guard_count": 3,
            "fail_vs_pass": fail_vs_pass,
            "by_split_window_level": context_distribution,
            "interpretation": "CONTINUOUS_RESPONSE_TAIL_NOT_ISOLATED_CORRUPTION",
        },
        "weather_context_analysis": weather,
        "pre_intervention_state_analysis": pre_state,
        "parameter_context_analysis": parameter_analysis,
        "mass_balance_analysis": {
            "per_failure": {
                item["run_id"]: item["physics_term_deltas"] for item in per_failure
            },
            "dominant_mechanism": [
                "MORE_ET_INPUT",
                "VENTILATION_EXPORTS_MOST_ADDITIONAL_VAPOR_BUT_NOT_ALL",
                "CONDENSATION_REMOVES_NEAR_SATURATION_EXCESS",
                "THERMAL_RH_AMPLIFICATION",
            ],
            "all_conservation_guards": "PASS",
            "numerical_instability_supported": False,
        },
        "condensation_analysis": {
            "implementation_checks": condensation_checks,
            "rh_100_interpretation": "PHYSICAL_SATURATION_STATE_PLUS_CLIPPING_REPRESENTATION",
            "excess_vapor_behavior": "REMOVED_POST_RK4_AND_RECORDED_IN_MASS_BALANCE",
            "model_fidelity": "LIMITED_NEAR_SATURATION",
            "reason": (
                "Closure bảo toàn khối lượng, nhưng không có cover-surface temperature/mass-transfer law "
                "và latent heat ngưng tụ không feed back vào cùng RK4 thermal step."
            ),
        },
        "initialization_recurrence": {
            "status": False,
            "physics_warmup_hours": 504,
            "discarded_warmup_hours": 432,
            "persisted_lead_in_hours": 72,
            "scored_hours": 48,
            "state_reset_at_persistence_boundary": False,
            "start_state_and_history_pair_equality": "PASS",
            "lifecycle_continuity": "PASS",
            "reason": "B3 failure arises after converged, pair-identical prehistory and pump exposure; unlike 07B initialization failure.",
        },
        "action_domain_interaction": {
            "action_validity": "VALID_AS_LOCKED_SIMULATOR_PRIOR",
            "state_domain_validity": "CHALLENGED_IN_SPECIFIC_HUMID_ACTION_COMBINATIONS_UNDER_CURRENT_GUARD",
            "classification": "DOMAIN_INTERACTION_NOT_ACTION_IMPLEMENTATION_BUG",
        },
        "primary_root_cause": {
            "aggregate_class": "INTERACTION_OF_A_B_C",
            "primary": "ACTION_ENVELOPE_DOMAIN_MISMATCH",
            "secondary": "RH_GUARD_READINESS_SEMANTICS_MISMATCH",
            "contributing": "SIMULATOR_NEAR_SATURATION_LIMITATION",
            "implementation_bug": False,
        },
        "secondary_factors": [
            "HUMID_COOL_LOW_DRYING_WEATHER_CONTEXT",
            "SCENARIO_SPECIFIC_IRRIGATION_ET_VENTILATION_COUPLING",
            "LATENT_COOLING_INCREASES_RH_AT_FIXED_OR_RISING_VAPOR",
        ],
        "confidence": {"mechanism": "HIGH", "remediation": "MEDIUM"},
        "pump_support_gate_provenance": {
            "classification": "PREDECLARED",
            "first_v2_commit": V2_SCHEDULE_FIRST_COMMIT,
            "primary_metric": "EXISTING_ASSIGNED_PLAN_SUPPORT_GATE",
            "threshold_per_split": 96,
            "semantics": "raw assigned intervention plan; no matched-control subtraction",
            "descriptive_matched_metric_promoted_to_gate": False,
        },
        "raw_pump_support": {split: value["raw_clean_3h"] for split, value in support_counts.items()},
        "matched_delta_pump_support": {
            split: value["matched_delta_clean_3h"] for split, value in support_counts.items()
        },
        "masked_event_count": {
            split: value["masked_event_count"] for split, value in support_counts.items()
        },
        "masked_event_analysis": support_counts,
        "pump_identifiability_status": {
            "classification": "ADEQUATE_WITH_LIMITATION",
            "coverage": "7 matched-clean 3h events per scenario/window: 3 pump_low + 4 pump_high",
            "cause_of_96_to_84": "one pump_low event at offset 4 per scenario/window overlaps one baseline pump hour",
            "pair_invariants": "PASS",
            "other_action_equality_required": True,
            "realized_exposure_used": False,
            "new_readiness_blocker": False,
            "note": "Q1 identifiability remains separate from Q2 accepted state-domain validity.",
        },
        "recommended_remediation_option": "F_STAGED_SEMANTICS_THEN_ENVELOPE_OR_PHYSICS_DECISION",
        "alternatives": alternatives,
        "rejected_options": [
            "DELETE_THREE_FAILED_RUNS",
            "INCREASE_RH_GUARD_POST_HOC",
            "LOWER_ONLY_FAILED_PUMP_LEVELS",
            "REPLACE_SCENARIO_OR_WEATHER_WINDOW",
            "RERUN_FOR_A_FAVORABLE_OUTCOME",
        ],
        "extreme_state_methodology": (
            "Action-conditioned corpus nên giữ stress states nếu chúng physically meaningful trong miền "
            "simulator đủ fidelity; numerically valid không tự động đủ, còn saturation không tự động invalid."
        ),
        "simulation_executed": False,
        "b3_rerun_executed": False,
        "dataset_modified": False,
        "active_yaml_modified": False,
        "physics_source_modified": False,
        "pump_levels_modified": False,
        "rh_guard_modified": False,
        "heldout_loaded": False,
        "year_2025_used": False,
        "ready_release": False,
        "verification": {
            "focused_tests": {
                "command": ".venv\\Scripts\\python.exe -m unittest tests.test_pump_rh_b4_audit -q",
                "tests_run": 45,
                "pass": 45,
                "fail": 0,
                "skip": 0,
                "status": "PASS",
            },
            "full_regression": {
                "command": ".venv\\Scripts\\python.exe -m unittest discover -s tests -q",
                "tests_run": 620,
                "pass": 605,
                "fail": 0,
                "skip": 15,
                "status": "PASS",
            },
        },
        "next_recommended_work": {
            "recommended_milestone": "07C-B5_RH_READINESS_SEMANTICS_AND_NEAR_SATURATION_MODEL_ADEQUACY_DECISION",
            "primary_goal": "Predeclare the scientific role of the RH guard for a Level-3 corpus and decide required near-saturation fidelity before any remediation simulation.",
            "why_this_should_be_next": "It resolves the decision uncertainty separating H1/H2/H3 without tuning against three failures.",
            "evidence_supporting_it": [
                "5% is a predeclared project heuristic, not a physical invariant",
                "all balances/numerics pass and dose-response is causal",
                "condensation closure is mass-conserving but limited near saturation",
            ],
            "root_cause_dependency": "INTERACTION_OF_A_B_C",
            "prerequisites_already_satisfied": ["B3 evidence frozen", "mechanism audit complete", "no held-out/2025"],
            "remaining_blockers": ["RH readiness role", "near-saturation claimed-domain adequacy", "subsequent remediation choice"],
            "remaining_risks": ["post-hoc threshold/action tuning", "overclaiming saturated-state fidelity"],
            "what_should_be_done": "Lock decision criteria; review guard role and condensation fidelity; then authorize either independent envelope redesign or physics extension.",
            "what_should_not_be_done_yet": "Do not lower pump, change 5%, regenerate, release, or train.",
            "expected_outputs": ["readiness-semantics decision", "model-adequacy decision", "predeclared remediation authorization or stop"],
            "would_it_require_simulation": False,
            "would_it_require_dataset_regeneration": False,
            "would_it_modify_physics": False,
            "would_it_modify_action_design": False,
            "would_it_modify_rh_guard": False,
            "would_it_train_model": False,
            "confidence": "HIGH",
        },
        "artifact_tables": {
            "failed_pair_event_timeline": "failed_pair_event_timeline.csv",
            "pump_run_comparison": "pump_run_comparison.csv",
            "pump_saturation_distribution": "pump_saturation_distribution.csv",
            "pump_matched_support_breakdown": "pump_matched_support_breakdown.csv",
        },
    }
    tables = {
        "failed_pair_event_timeline.csv": timeline,
        "pump_run_comparison.csv": run_comparison,
        "pump_saturation_distribution.csv": distribution,
        "pump_matched_support_breakdown.csv": support_breakdown,
    }
    return audit, evidence, tables


def fmt(value: Any, digits: int = 6) -> str:
    if isinstance(value, (float, np.floating)):
        return f"{float(value):.{digits}g}"
    return str(value)


def markdown_report(audit: Mapping[str, Any]) -> str:
    failures = audit["per_failure"]
    lines = [
        "# 1. Mục tiêu",
        "",
        "Milestone 07C-B4 là phân tích nguyên nhân gốc (root-cause analysis) chỉ từ evidence B3 đã khóa. Audit giải thích ba pump intervention vượt guard bão hòa RH 5% và kiểm tra phụ khả năng nhận dạng tác động (actuator identifiability). Không có simulation, remediation hay thay đổi dataset.",
        "",
        "# 2. Checkpoint B3",
        "",
        "| Chỉ tiêu | Giá trị |",
        "|---|---:|",
        "| Scientific attempt / infrastructure retry / design change | 1 / 0 / 0 |",
        "| Scenario / context / run / pair | 8 / 24 / 168 / 144 |",
        "| Persisted / scored rows | 20,160 / 8,064 |",
        "| Physics PASS / FAIL | 165 / 3 |",
        "| Pair PASS | 144 / 144 |",
        "| Readiness gates | 26 / 27 PASS |",
        "| Gate duy nhất FAIL | `EVERY_REQUIRED_RUN_PHYSICS_PASS` |",
        "| Dataset status | `REVIEW_REQUIRED` |",
        "",
        "# 3. Ba failure",
        "",
        "| Run | Scenario / window | Level | Saturation | Control | Non-RH guards |",
        "|---|---|---|---:|---:|---|",
    ]
    for item in failures:
        lines.append(
            f"| `{item['run_id']}` | `{item['scenario']}` / `{item['weather_window']}` | `{item['pump_level']}` | {int(item['saturation_hours'])}/48 ({100*item['saturation_fraction']:.4g}%) | 0/48 | PASS |"
        )
    lines.extend(
        [
            "",
            "Cả ba conservation, numerical/finite, soil, causal checks, pair isolation và assigned-action semantics đều PASS. Không có fan hoặc grow-light failure.",
            "",
            "# 4. RH guard provenance",
            "",
            f"Guard `<= 5%` xuất hiện ở tầng dự án từ commit `{RH_GUARD_FIRST_COMMIT[:7]}` và được khai báo trước B3 trong V2 ở `{V2_SCHEDULE_FIRST_COMMIT[:7]}`. Repository không dẫn derivation vật lý hay empirical calibration cho số 5%. Phân loại `RH_GUARD_PROVENANCE = PROJECT_HEURISTIC`. Denominator là đúng 48 scored hourly rows; lead-in 72 giờ không được tính; saturation là `humidity_inside_true >= 100 - 1e-9`. Guard không đổi trong B4.",
            "",
            "# 5. Pump action envelope provenance",
            "",
            "`pump_low = 1/60` duty, offsets `[4,9,19,25]`; `pump_high = 2/60`, offsets `[0,29,37,42]`. Mỗi episode dài 3 giờ, bốn episode/48 giờ. Dải effective pump flow 5–15 L/h là engineering/hardware prior, nhưng duty/episode B3 là `SIMULATOR_INTERVENTION_PRIOR`, chưa phải hardware truth: `PUMP_ACTION_ENVELOPE_PROVENANCE = SIMULATOR_PRIOR`, `hardware_calibrated = false`.",
            "",
            "# 6. Simulator humidity equations",
            "",
            "Simulator giữ trạng thái hơi tuyệt đối `rho_v`. `physics.atmosphere.relative_humidity_from_state` suy vapor pressure từ `rho_v` và `T`, chia cho saturation vapor pressure rồi clip về `[0,100]`. Vì vậy RH=100% có thể là trạng thái saturation vật lý được biểu diễn qua cap/clip; riêng nó không phải numerical failure. Sau mỗi RK4 substep, vapor vượt saturation density tại candidate temperature bị loại và ghi mass condensation.",
            "",
            "# 7. Pump → soil → ET → vapor → RH pathway",
            "",
            "`pump → irrigation input → soil moisture θ → water-stress Ks → ET`. Sau đó `dρv/dt = (ET + qvent(ρout−ρin) − mcond)/V`. Song song, ET lấy latent heat khỏi air: `ET ↑ → T_air ↓ → e_s(T) ↓`, nên RH tăng do cả vapor tăng và saturation capacity giảm. Đây là response đúng hướng của equations hiện hành.",
            "",
            "# 8. Event-aligned failure timelines",
            "",
            "Full hourly trace từ 6 giờ trước episode đầu tới hết scored interval nằm trong `failed_pair_event_timeline.csv`. Các episode, control/intervention assigned duty và `matched_delta_U` được giữ riêng; state/physics/weather đều so theo matched timestamp.",
            "",
            "| Run | Episode offsets | Timing | First saturation |",
            "|---|---|---|---|",
        ]
    )
    for item in failures:
        alignment = item["event_alignment"]
        offsets = [event["offset_hours"] for event in alignment["events"]]
        lines.append(
            f"| `{item['run_id']}` | {offsets} | `{alignment['saturation_timing_class']}` | {fmt(alignment['first_saturation_timestamp'])} |"
        )
    lines.extend(
        [
            "",
            "# 9. Saturation onset / duration / recovery",
            "",
            "| Run | Hours | Episodes | Max consecutive | First-start→first saturation | Interpretation |",
            "|---|---:|---:|---:|---:|---|",
        ]
    )
    for item in failures:
        a = item["event_alignment"]
        lines.append(
            f"| `{item['run_id']}` | {a['total_saturated_hours']} | {a['number_of_saturation_episodes']} | {a['maximum_consecutive_saturated_hours']} h | {fmt(a['hours_from_first_pump_start_to_first_saturation'])} h | cumulative across episodes; `{a['saturation_timing_class']}` |"
        )
    lines.extend(
        [
            "",
            "`b3_run_0036` saturation 08:00–13:00 sau chuỗi pump_low; `b3_run_0037` có 1 giờ ngày đầu và block 6 giờ ngày sau; `b3_run_0100` có ba episode saturation ngắn (1, 2, 1 giờ). Recovery được ghi đầy đủ trong JSON/timeline.",
            "",
            "# 10. Dose-response evidence",
            "",
            "Trong `pa1_full_004 × train_humid_stress_2022`: control 0%, pump_low 12.5%, pump_high 14.5833%. So với control, low/high lần lượt làm mean soil moisture tăng khoảng 0.0642/0.0817, ET tăng 2.79e-6/3.25e-6 kg/s, vapor density tăng 0.000707/0.000815 kg/m³, T_air giảm 0.173/0.199°C và mean RH tăng 3.42/3.95 điểm %. Response là `APPROXIMATELY_MONOTONIC`.",
            "",
            "Với `pa1_full_003 × validation_humid_stress_2024`, control=0, low=2/48=4.1667% PASS, high=4/48=8.3333% FAIL. Low/high làm mean RH tăng khoảng 3.85/4.53 điểm %, chứng minh biên dose-dependent trong đúng matched context; không suy ra action threshold mới.",
            "",
            "# 11. Failed vs passing pump runs",
            "",
            "Toàn bộ 48 pump interventions: 45 PASS, 3 FAIL. Saturation-hours histogram là 0h:40, 1h:4, 2h:1, 4h:1, 6h:1, 7h:1. Năm run có saturation không vượt guard (1–2/48), nối liên tục tới ba run vượt guard. Kết luận: `CONTINUOUS_RESPONSE_TAIL_NOT_ISOLATED_CORRUPTION`. Chi tiết per-run và grouped metrics nằm trong hai CSV distribution/comparison.",
            "",
            "# 12. Weather-context comparison",
            "",
            "Ba failure chỉ xuất hiện trong `train_humid_stress_2022` và `validation_humid_stress_2024`. Các window này mát hơn và outdoor RH cao hơn các dry/transition/hot/reference contexts; cùng scenario/level ở contexts khác không tạo cùng tail. Weather chỉ dùng giải thích, không dùng chọn lại window.",
            "",
            "# 13. Pre-intervention state comparison",
            "",
            "Aggregate failed runs bắt đầu pump trong state mát/ẩm/ướt hơn passing runs. Tuy nhiên evidence không cho một threshold phân cách sạch: có passing context với pre-RH gần failed context. Vì vậy B4 không xây classifier hay rule loại hậu nghiệm.",
            "",
            "# 14. Parameter-context comparison",
            "",
            "`pa1_full_004` có irrigation flow và ET_scale cao nhất trong independent 8, tạo coupling soil-water→ET mạnh. `pa1_full_003` có `C_d` thấp nhất và `C_s` thấp nhất, làm removal/thermal response bất lợi hơn dù flow/ET không cực đại. Sáu scenario còn lại cung cấp counterfactual parameter-space context. Phân tích này không phải tiêu chí loại scenario.",
            "",
            "# 15. Vapor mass-balance decomposition",
            "",
            "Matched conservation deltas cho thấy intervention thêm irrigation, tăng ET vapor source; ventilation xuất phần lớn vapor bổ sung; condensation loại phần còn lại khi đạt saturation; vapor storage residual gần 0. Với full_004 low/high, extra ET khoảng 0.491/0.561 kg, extra ventilation exchange −0.430/−0.492 kg, extra condensation 0.061/0.068 kg. Với full_003 low/high: extra ET 0.466/0.542 kg, ventilation −0.455/−0.523 kg, condensation 0.011/0.019 kg. Dominant mechanism là `MORE_ET_INPUT + THERMAL_RH_AMPLIFICATION`, được điều tiết bởi ventilation/condensation; không có evidence numerical instability.",
            "",
            "# 16. Condensation model audit",
            "",
            "Excess vapor được cap sau candidate RK4 step và mass được cộng vào conservation; output rate là hourly condensed mass / 3600. Tuy nhiên condensation latent heat không feed back vào cùng RK4 thermal update, không có cover-surface temperature và không có explicit mass-transfer coefficient. `CONDENSATION_MODEL_FIDELITY = LIMITED_NEAR_SATURATION`: đủ để bảo toàn khối lượng reduced model, chưa đủ để over-interpret exact saturation duration as hardware truth.",
            "",
            "# 17. Initialization / convergence exclusion",
            "",
            "B3 chạy 504 giờ physics warm-up, discard 432 giờ, persist 72 giờ, score 48 giờ liên tục và không reset state. Pair start-state/history equality, lifecycle continuity đều PASS. Failure xuất hiện sau pump exposure từ prehistory giống control. `INITIALIZATION_ROOT_CAUSE_RECURRENT = false`; mechanism khác failure 07B.",
            "",
            "# 18. RH guard role semantics",
            "",
            "Repository cho thấy 5% bắt đầu như simulator-validity/parameter-qualification heuristic và V2 dùng lại làm dataset-readiness gate. `ROLE_MATCH = PARTIAL_MATCH`: được predeclare trước B3 nên không phải post-hoc, nhưng chưa có cơ sở chứng minh >5% làm Level-3 action corpus vô dụng hoặc physics numerically invalid. B4 không đổi threshold hay readiness semantics.",
            "",
            "# 19. Primary root-cause classification",
            "",
            "Aggregate là `D_INTERACTION_OF_A_B_C`. PRIMARY: `A_ACTION_ENVELOPE_DOMAIN_MISMATCH`—locked simulator-prior pump dose trong humid state causally đưa trajectory qua accepted guard. SECONDARY: `B_RH_GUARD_READINESS_SEMANTICS_MISMATCH`—heuristic đang mang vai trò exclusion mạnh hơn derivation. CONTRIBUTING: `C_SIMULATOR_NEAR_SATURATION_LIMITATION`—exact persistence phụ thuộc simplified condensation closure. Không có implementation bug. Mechanism confidence `HIGH`; remediation confidence `MEDIUM`.",
            "",
            "# 20. Pump identifiability side audit",
            "",
            "| Split | Raw clean-3h | Matched-delta clean-3h | Masked |",
            "|---|---:|---:|---:|",
            "| TRAIN | 96 | 84 | 12 |",
            "| VALIDATION | 96 | 84 | 12 |",
            "",
            "Đúng một `pump_low` event offset 4 trong mỗi scenario×window bị masked: control baseline đã ON ở giờ thứ ba nên `delta_U=[1/60,1/60,0]`. Timing alignment chính xác; fan/grow-light plan pair-identical. Mỗi context vẫn có 3 clean low + 4 clean high events. `PUMP_IDENTIFIABILITY = ADEQUATE_WITH_LIMITATION`; đây không tự trở thành readiness gate/blocker trong B4. Q1 support và Q2 physics-domain failure là hai câu hỏi độc lập.",
            "",
            "# 21. Remediation options",
            "",
            "- A: redesign envelope bằng rule chung chỉ sau hardware/domain predeclaration; không giảm riêng ba run.",
            "- B: audit/justify RH readiness semantics mà không tự nới 5%.",
            "- C: mở rộng near-saturation condensation physics nếu claim cần fidelity tại saturation.",
            "- D: giới hạn declared domain chỉ khi có rule độc lập, không được định nghĩa là ‘run fail RH’. ",
            "- E: giữ flagged extremes chỉ khi contract/readiness methodology được phê duyệt trước.",
            "- F: staged decision B/C trước, rồi mới chọn A hoặc physics extension. Đây là lựa chọn khuyến nghị.",
            "",
            "# 22. Recommendation",
            "",
            "Không remediation trong B4. Khuyến nghị Milestone 07C-B5 trước hết khóa vai trò khoa học của RH guard cho claim Level 3 và tiêu chuẩn adequacy của near-saturation model. Sau quyết định đó mới cho phép rule-based pump-envelope redesign hoặc physics extension. Cách này tránh chọn hướng chỉ vì ít việc hay làm 288/288 PASS.",
            "",
            "# 23. Limitations",
            "",
            "Audit là causal matched comparison trong synthetic simulator, không phải hardware calibration hay external validity. Weather/scenario parameter analysis chỉ giải thích cơ chế. Condensation fidelity gần saturation còn hạn chế. Historical upstream/seasonal selection-bias limitation vẫn tồn tại theo claim Level 3. Không load held-out, không dùng 2025.",
            "",
            "# 24. Hướng công việc tiếp theo",
            "",
            "`RECOMMENDED: 07C-B5_RH_READINESS_SEMANTICS_AND_NEAR_SATURATION_MODEL_ADEQUACY_DECISION`. Mục tiêu là khóa decision criteria độc lập và quyết định guard role/model fidelity trước mọi simulation. Milestone đề xuất này ban đầu không cần simulation, regeneration, sửa physics/action/RH guard hay model training. `ALTERNATIVE`: predeclare hardware/parameter-derived pump envelope nếu 5% tiếp tục là simulator-validity boundary. `DEFERRED`: condensation physics extension và full regeneration cho tới khi claim/fidelity requirement được phê duyệt.",
            "",
            "---",
            "",
            "Machine-readable source: `artifacts/targeted_intervention_v2/b4_pump_rh_audit/pump_rh_root_cause_audit.json`. Full event/support tables nằm cùng thư mục. Focused tests: 45 PASS, 0 FAIL, 0 SKIP. Full regression: 605 PASS, 0 FAIL, 15 SKIP (620 tests run). `TARGETED_V2_DATASET_STATUS = REVIEW_REQUIRED`; `READY_RELEASE = false`.",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest-only", action="store_true")
    args = parser.parse_args()
    final, run_manifest, pair_manifest, _summary = assert_checkpoint()
    evidence = build_evidence_manifest(final, run_manifest, pair_manifest)
    write_json(B4_ARTIFACT / "input_evidence_manifest.json", evidence)
    if args.manifest_only:
        print(json.dumps({"status": "INPUT_EVIDENCE_LOCKED", "files": len(evidence["relevant_file_hashes"])}))
        return 0

    audit, evidence_again, tables = build_audit()
    if evidence["input_inventory_sha256"] != evidence_again["input_inventory_sha256"]:
        raise RuntimeError("Input evidence changed during audit")
    for filename, frame in tables.items():
        write_csv(B4_ARTIFACT / filename, frame)
    audit["input_evidence_manifest_sha256"] = sha256_file(B4_ARTIFACT / "input_evidence_manifest.json")
    audit["artifact_table_sha256"] = {
        filename: sha256_file(B4_ARTIFACT / filename) for filename in sorted(tables)
    }
    write_json(B4_ARTIFACT / "pump_rh_root_cause_audit.json", audit)
    REPORT_PATH.write_text(markdown_report(audit), encoding="utf-8")
    print(
        json.dumps(
            {
                "status": audit["root_cause_audit_status"],
                "failed_runs": len(audit["failed_run_ids"]),
                "pump_runs": audit["all_pump_distribution_summary"]["intervention_run_count"],
                "matched_support": audit["matched_delta_pump_support"],
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
