"""Milestone 07C-B3 controlled full generation and scientific audit helpers.

The module is intentionally separate from the historical V2 full generator.  It
reuses the exact B2 frozen minute plans and fan selections, writes only to the
B3 namespace, and represents each scenario/window control trajectory once.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import json
import math
from pathlib import Path
import subprocess
import time
from typing import Any, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd

from action_conditioned_data_contract_v2 import (
    ASSIGNED_PLAN_COLUMNS,
    END_OBSERVATION_COLUMNS,
    FORBIDDEN_FUTURE_FEATURES,
    INTERVAL_DIAGNOSTIC_COLUMNS,
    PROVENANCE_COLUMNS,
    REALIZED_DUTY_COLUMNS,
    REALIZED_ON_SECONDS_COLUMNS,
    REQUIRED_COLUMNS,
    START_OBSERVATION_COLUMNS,
    STRING_COLUMNS,
    cast_contract_dtypes,
    validate_contract_frame,
)
from physics.greenhouse import WeatherForcing
from physics.simulator import SimulationResult, load_and_validate_weather_window, run_simulation
from targeted_intervention_fan_b2 import (
    EXPECTED_RULE_HASH,
    _legacy_full_unchanged,
    _plan_frame,
    load_design,
)
from targeted_intervention_generation import (
    TargetedInterventionError,
    forcing_hash,
    load_verified_parameters,
    read_v2_manifest,
    sha256_file,
    write_json_atomic,
)
from targeted_intervention_generation_v2 import (
    ACTUATOR_PREFIX,
    ACTUATORS,
    ARTIFACT_ROOT,
    CONFIG_PATH,
    ROOT,
    WEATHER_PATH,
    AssignedDutyPolicy,
    ScheduleSpec,
    WindowSpec,
    assert_history_unchanged,
    load_config,
    parse_schedules,
    parse_windows,
    physics_validation,
    simulator_hash,
    snapshot_immutable_history,
    support_metrics,
    temporal_chain_validation,
    transition_rows,
    write_frame_atomic,
    write_physics_atomic,
)


B2_ARTIFACT_ROOT = ARTIFACT_ROOT / "b2_pilot"
B2_OUTPUT_ROOT = ROOT / "outputs" / "targeted_intervention_v2" / "b2_pilot"
B3_ARTIFACT_ROOT = ARTIFACT_ROOT / "b3_full_candidate"
B3_OUTPUT_ROOT = ROOT / "outputs" / "targeted_intervention_v2" / "b3_full_candidate"

FREEZE_PATH = B3_ARTIFACT_ROOT / "pre_run_freeze_manifest.json"
EXPECTATION_PATH = B3_ARTIFACT_ROOT / "full_design_expectation.json"
EXECUTION_PATH = B3_ARTIFACT_ROOT / "execution_record.json"
SUMMARY_PATH = B3_ARTIFACT_ROOT / "full_candidate_summary.json"

MEMBERSHIP_PATH = ARTIFACT_ROOT / "approved_scenario_membership_v2.json"
ACTIVATION_PATH = ARTIFACT_ROOT / "membership_activation_v2.json"
FAN_DESIGN_PATH = ARTIFACT_ROOT / "fan_intervention_design_v2.json"
FAN_FEASIBILITY_PATH = B2_ARTIFACT_ROOT / "fan_control_plan_feasibility.json"
CONTROL_SUMMARY_PATH = B2_ARTIFACT_ROOT / "control_sweep_summary.json"
B2_READINESS_PATH = B2_ARTIFACT_ROOT / "b2_readiness_summary.json"
PARAMETER_MANIFEST_PATH = ROOT / "final_approved_parameter_sets_v2.csv"
SCENARIO_RULE_PATH = ROOT / "SCENARIO_SELECTION_RULE_V2.md"
FAN_DESIGN_DOC_PATH = ROOT / "FAN_INTERVENTION_DESIGN_V2.md"

EXPECTED_CONFIG_HASH = "058090c60f7723e174311b349711b7b5b92e8e606c97cde22512ed1b1e64c610"
EXPECTED_MEMBERSHIP_HASH = "301e11576b611e1a51445a9f7e1b073d1de60bf6f87d42be858b0b7f472e3d08"
EXPECTED_PARAMETER_HASH = "b619270408e95eeef350e3a1686d3c8691cf01d5b25428981e5116122f69131a"
EXPECTED_SCENARIO_RULE_HASH = "fe678ac33adb68cddf92c34b928602f716f1c2bb488b4e7c2f60fea8ca2371ee"
EXPECTED_SUPPORT_THRESHOLD = 96

TRAIN_IDS = (
    "pa1_full_002",
    "pa1_full_004",
    "pa1_full_018",
    "pa1_full_021",
)
VALIDATION_IDS = (
    "pa1_full_003",
    "pa1_full_005",
    "pa1_v2_replacement_002",
    "pa1_v2_replacement_005",
)
HELDOUT_IDS = (
    "pa1_full_000_baseline",
    "pa1_full_001",
    "pa1_v2_replacement_003",
    "pa1_v2_replacement_008",
)


def canonical_hash(payload: Any) -> str:
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def git_output(*args: str) -> str:
    completed = subprocess.run(
        ["git", *args], cwd=ROOT, check=True, capture_output=True, text=True
    )
    return completed.stdout.strip()


def directory_inventory(path: Path) -> dict[str, Any]:
    records = []
    if path.is_dir():
        for item in sorted(candidate for candidate in path.rglob("*") if candidate.is_file()):
            records.append(
                {
                    "path": item.relative_to(ROOT).as_posix(),
                    "size": item.stat().st_size,
                    "sha256": sha256_file(item),
                }
            )
    return {
        "root": path.relative_to(ROOT).as_posix(),
        "file_count": len(records),
        "total_bytes": sum(record["size"] for record in records),
        "content_inventory_sha256": canonical_hash(records),
    }


def historical_inventories() -> dict[str, Any]:
    paths = {
        "artifact_full": ARTIFACT_ROOT / "full",
        "artifact_pilot": ARTIFACT_ROOT / "pilot",
        "artifact_b2_pilot": B2_ARTIFACT_ROOT,
        "output_full": ROOT / "outputs" / "targeted_intervention_v2" / "full",
        "output_pilot": ROOT / "outputs" / "targeted_intervention_v2" / "pilot",
        "output_b2_pilot": B2_OUTPUT_ROOT,
    }
    return {name: directory_inventory(path) for name, path in paths.items()}


def _assert_hash(path: Path, expected: str, label: str) -> None:
    if not path.is_file():
        raise TargetedInterventionError(f"Missing locked {label}: {path}")
    actual = sha256_file(path)
    if actual != expected:
        raise TargetedInterventionError(
            f"Locked {label} hash drift: expected {expected}, observed {actual}"
        )


def verify_b2_authority(*, verify_all_referenced_files: bool = True) -> dict[str, Any]:
    """Fail closed unless the exact B2 scientific authority remains intact."""

    config = load_config()
    design = load_design()
    membership = json.loads(MEMBERSHIP_PATH.read_text(encoding="utf-8"))
    activation = json.loads(ACTIVATION_PATH.read_text(encoding="utf-8"))
    readiness = json.loads(B2_READINESS_PATH.read_text(encoding="utf-8"))
    feasibility = json.loads(FAN_FEASIBILITY_PATH.read_text(encoding="utf-8"))
    controls = json.loads(CONTROL_SUMMARY_PATH.read_text(encoding="utf-8"))

    _assert_hash(CONFIG_PATH, EXPECTED_CONFIG_HASH, "active configuration")
    _assert_hash(MEMBERSHIP_PATH, EXPECTED_MEMBERSHIP_HASH, "membership manifest")
    _assert_hash(PARAMETER_MANIFEST_PATH, EXPECTED_PARAMETER_HASH, "parameter manifest")
    _assert_hash(SCENARIO_RULE_PATH, EXPECTED_SCENARIO_RULE_HASH, "scenario rule")
    if design["rule_hash"] != EXPECTED_RULE_HASH:
        raise TargetedInterventionError("Fan rule hash drift")
    if readiness.get("full_regeneration_authorized") is not True:
        raise TargetedInterventionError("B2 did not authorize full regeneration")
    gates = readiness.get("authorization_gates", [])
    if len(gates) != 17 or any(item.get("status") != "PASS" for item in gates):
        raise TargetedInterventionError("B2 authorization is not 17/17 PASS")
    active = config["active_scenario_membership"]["scenario_ids_by_split"]
    if tuple(active["TRAIN"]) != TRAIN_IDS or tuple(active["VALIDATION"]) != VALIDATION_IDS:
        raise TargetedInterventionError("Active membership/split drift")
    if set(TRAIN_IDS + VALIDATION_IDS) & set(HELDOUT_IDS):
        raise TargetedInterventionError("Held-out ID entered active membership")
    if membership["heldout_ids"] != list(HELDOUT_IDS):
        raise TargetedInterventionError("Held-out provenance IDs drift")
    if activation.get("status") != "ACTIVE_LOCKED_07C_B2":
        raise TargetedInterventionError("Membership activation is not locked")
    if controls.get("status") != "PASS" or controls.get("run_count") != 24:
        raise TargetedInterventionError("B2 control sweep is not 24/24 PASS")
    if not controls.get("all_frozen_minute_plans_exact"):
        raise TargetedInterventionError("B2 minute plan authority is not exact")
    if not controls.get("all_frozen_replay_trajectories_exact"):
        raise TargetedInterventionError("B2 frozen replay authority is not exact")
    if feasibility.get("status") != "PASS" or len(feasibility.get("records", [])) != 48:
        raise TargetedInterventionError("B2 fan feasibility is incomplete")
    if feasibility.get("theoretical_clean_3h_capacity") != {
        "TRAIN": EXPECTED_SUPPORT_THRESHOLD,
        "VALIDATION": EXPECTED_SUPPORT_THRESHOLD,
    }:
        raise TargetedInterventionError("B2 theoretical fan capacity drift")
    if not _legacy_full_unchanged():
        raise TargetedInterventionError("Historical full artifacts changed")

    referenced_checked = 0
    if verify_all_referenced_files:
        field_pairs = (
            ("assigned_reference_plan_file", "assigned_reference_plan_sha256"),
            ("assigned_reference_minute_plan_file", "assigned_reference_minute_plan_sha256"),
            ("transition_file", "transition_sha256"),
            ("physics_file", "physics_sha256"),
            ("validation_file", "validation_sha256"),
        )
        for record in controls["records"]:
            for path_field, hash_field in field_pairs:
                _assert_hash(ROOT / record[path_field], record[hash_field], path_field)
                referenced_checked += 1

    return {
        "config": config,
        "design": design,
        "membership": membership,
        "activation": activation,
        "readiness": readiness,
        "feasibility": feasibility,
        "controls": controls,
        "referenced_file_hashes_checked": referenced_checked,
    }


def compute_full_design_expectation(authority: Mapping[str, Any] | None = None) -> dict[str, Any]:
    authority = authority or verify_b2_authority(verify_all_referenced_files=False)
    config = authority["config"]
    design = authority["design"]
    windows = parse_windows(config)
    schedules = parse_schedules(config)
    full = config["full"]
    membership = full["scenario_ids_by_split"]
    window_counts = {
        split: sum(window.split == split for window in windows)
        for split in ("TRAIN", "VALIDATION")
    }
    scenario_counts = {split: len(membership[split]) for split in ("TRAIN", "VALIDATION")}
    schedule_ids = tuple(str(value) for value in full["schedule_ids"])
    if set(schedule_ids) != set(schedules):
        raise TargetedInterventionError("Active full schedule set is incomplete or contains extras")
    schedules_per_actuator = {
        actuator: sum(schedules[item].actuator == actuator for item in schedule_ids)
        for actuator in ACTUATORS
    }
    if any(value != 2 for value in schedules_per_actuator.values()):
        raise TargetedInterventionError("Full design must retain two schedules per actuator")
    contexts_by_split = {
        split: scenario_counts[split] * window_counts[split]
        for split in ("TRAIN", "VALIDATION")
    }
    context_count = sum(contexts_by_split.values())
    intervention_count = context_count * len(schedule_ids)
    unique_run_count = context_count + intervention_count
    pair_count = intervention_count
    persisted_per_run = int(config["persisted_lead_in_hours"]) + int(config["scored_hours"])
    fan_episodes = int(design["locked_rule"]["existing_episode_slots_per_fan_pair"])
    fan_events = {
        split: contexts_by_split[split]
        * schedules_per_actuator["fan_state"]
        * fan_episodes
        for split in ("TRAIN", "VALIDATION")
    }
    expectation = {
        "expectation_version": "targeted_v2_b3_full_design_expectation_v1.0",
        "status": "PRE_RUN_FROZEN_EXPECTATION",
        "derived_from_active_config": True,
        "control_reuse_policy": "ONE_UNIQUE_CONTROL_PER_SCENARIO_WINDOW_SHARED_BY_SIX_PAIRS",
        "expected_scenario_count": len(set(membership["TRAIN"] + membership["VALIDATION"])),
        "expected_train_scenarios": scenario_counts["TRAIN"],
        "expected_validation_scenarios": scenario_counts["VALIDATION"],
        "expected_weather_context_count": context_count,
        "expected_control_context_count": context_count,
        "expected_contexts_by_split": contexts_by_split,
        "expected_intervention_run_count": intervention_count,
        "expected_unique_run_count": unique_run_count,
        "expected_pair_count": pair_count,
        "expected_persisted_rows_per_run": persisted_per_run,
        "expected_scored_rows_per_run": int(config["scored_hours"]),
        "expected_persisted_rows": unique_run_count * persisted_per_run,
        "expected_scored_rows": unique_run_count * int(config["scored_hours"]),
        "expected_fan_events_train": fan_events["TRAIN"],
        "expected_fan_events_validation": fan_events["VALIDATION"],
        "expected_support_events_per_actuator_split": EXPECTED_SUPPORT_THRESHOLD,
        "schedule_ids": list(schedule_ids),
        "schedules_per_actuator": schedules_per_actuator,
        "lifecycle": {
            "physics_warmup_hours": int(config["physics_warmup_hours"]),
            "discarded_warmup_hours": int(config["physics_warmup_hours"])
            - int(config["persisted_lead_in_hours"]),
            "persisted_lead_in_hours": int(config["persisted_lead_in_hours"]),
            "scored_hours": int(config["scored_hours"]),
            "maximum_model_lookback_hours": int(config["maximum_model_lookback_hours"]),
            "simulator_state_reset_at_persistence_boundary": False,
            "warmup_only_rows_in_ml_accounting": 0,
        },
        "scientific_design_change_allowed_after_freeze": False,
    }
    return expectation


def _file_hash_map(paths: Iterable[Path]) -> dict[str, str]:
    return {path.relative_to(ROOT).as_posix(): sha256_file(path) for path in paths}


def prepare_pre_run_freeze() -> dict[str, Any]:
    if FREEZE_PATH.exists() or EXPECTATION_PATH.exists() or B3_OUTPUT_ROOT.exists():
        raise TargetedInterventionError("B3 pre-run/output namespace already exists; refusing overwrite")
    authority = verify_b2_authority(verify_all_referenced_files=True)
    expectation = compute_full_design_expectation(authority)
    physics_files = sorted((ROOT / "physics").glob("*.py"))
    generator_files = [
        ROOT / "targeted_intervention_full_b3.py",
        ROOT / "finalize_targeted_v2_b3.py",
        ROOT / "targeted_intervention_generation_v2.py",
        ROOT / "targeted_intervention_fan_b2.py",
        ROOT / "action_conditioned_data_contract_v2.py",
    ]
    support_validator_files = [
        ROOT / "targeted_intervention_full_b3.py",
        ROOT / "targeted_intervention_fan_b2.py",
        ROOT / "validate_targeted_intervention_v2.py",
    ]
    core_paths = [
        CONFIG_PATH,
        PARAMETER_MANIFEST_PATH,
        MEMBERSHIP_PATH,
        ACTIVATION_PATH,
        SCENARIO_RULE_PATH,
        FAN_DESIGN_DOC_PATH,
        FAN_DESIGN_PATH,
        B2_READINESS_PATH,
        FAN_FEASIBILITY_PATH,
        CONTROL_SUMMARY_PATH,
        WEATHER_PATH,
    ]
    plan_paths = []
    for record in authority["controls"]["records"]:
        plan_paths.extend(
            (
                ROOT / record["assigned_reference_plan_file"],
                ROOT / record["assigned_reference_minute_plan_file"],
            )
        )
    B3_ARTIFACT_ROOT.mkdir(parents=True, exist_ok=False)
    write_json_atomic(EXPECTATION_PATH, expectation)
    freeze = {
        "freeze_version": "targeted_v2_b3_pre_run_freeze_v1.0",
        "status": "FROZEN_BEFORE_SIMULATION",
        "created_at_utc": utc_timestamp(),
        "git_commit_before_full": git_output("rev-parse", "HEAD"),
        "git_dirty_files_before_full": git_output("status", "--porcelain").splitlines(),
        "locked_file_sha256": _file_hash_map(core_paths),
        "physics_source_sha256": _file_hash_map(physics_files),
        "physics_bundle_sha256": simulator_hash(),
        "generator_source_sha256": _file_hash_map(generator_files),
        "support_validator_source_sha256": _file_hash_map(support_validator_files),
        "weather_source": {
            "file": WEATHER_PATH.relative_to(ROOT).as_posix(),
            "sha256": sha256_file(WEATHER_PATH),
            "window_definition_sha256": canonical_hash(authority["config"]["windows"]),
            "year_2025_used": False,
        },
        "action_schedule_config": {
            "source": CONFIG_PATH.relative_to(ROOT).as_posix(),
            "source_sha256": sha256_file(CONFIG_PATH),
            "full_schedule_ids": list(authority["config"]["full"]["schedule_ids"]),
            "schedules_sha256": canonical_hash(authority["config"]["schedules"]),
        },
        "b2_frozen_control_plan_sha256": _file_hash_map(sorted(set(plan_paths))),
        "b2_frozen_control_plan_inventory_sha256": canonical_hash(
            _file_hash_map(sorted(set(plan_paths)))
        ),
        "b2_authorization": {
            "full_regeneration_authorized": True,
            "authorization_gate_pass": 17,
            "authorization_gate_fail": 0,
            "referenced_files_checked": authority["referenced_file_hashes_checked"],
        },
        "expected_design_file": EXPECTATION_PATH.relative_to(ROOT).as_posix(),
        "expected_design_sha256": sha256_file(EXPECTATION_PATH),
        "historical_namespace_inventories": historical_inventories(),
        "heldout_trajectory_loaded": False,
        "year_2025_used": False,
        "simulation_executed": False,
        "scientific_attempt_count": 0,
        "scientific_design_change_count": 0,
    }
    write_json_atomic(FREEZE_PATH, freeze)
    return {"freeze": freeze, "expectation": expectation}


def verify_pre_run_freeze() -> dict[str, Any]:
    if not FREEZE_PATH.is_file() or not EXPECTATION_PATH.is_file():
        raise TargetedInterventionError("B3 pre-run freeze is missing")
    freeze = json.loads(FREEZE_PATH.read_text(encoding="utf-8"))
    if freeze.get("status") != "FROZEN_BEFORE_SIMULATION":
        raise TargetedInterventionError("B3 pre-run freeze status is invalid")
    groups = (
        "locked_file_sha256",
        "physics_source_sha256",
        "generator_source_sha256",
        "support_validator_source_sha256",
        "b2_frozen_control_plan_sha256",
    )
    for group in groups:
        for name, expected in freeze[group].items():
            _assert_hash(ROOT / name, expected, f"{group}:{name}")
    if sha256_file(EXPECTATION_PATH) != freeze["expected_design_sha256"]:
        raise TargetedInterventionError("Pre-run expectation changed after freeze")
    if simulator_hash() != freeze["physics_bundle_sha256"]:
        raise TargetedInterventionError("Physics bundle changed after freeze")
    if historical_inventories() != freeze["historical_namespace_inventories"]:
        raise TargetedInterventionError("Historical artifact/output namespace changed")
    return freeze


def load_minute_plan(path: Path) -> dict[str, dict[str, int]]:
    frame = pd.read_csv(path, compression="gzip")
    expected = ["timestamp", "pump_state", "fan_state", "grow_light_state"]
    if list(frame.columns) != expected or frame.empty:
        raise TargetedInterventionError(f"Invalid frozen minute plan schema: {path}")
    if frame["timestamp"].duplicated().any():
        raise TargetedInterventionError(f"Duplicate timestamp in frozen minute plan: {path}")
    return {
        str(row.timestamp): {
            "pump_state": int(row.pump_state),
            "fan_state": int(row.fan_state),
            "grow_light_state": int(row.grow_light_state),
        }
        for row in frame.itertuples(index=False)
    }


def _control_record_map(controls: Mapping[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    result = {
        (str(record["scenario_id"]), str(record["window_id"])): dict(record)
        for record in controls["records"]
    }
    if len(result) != 24:
        raise TargetedInterventionError("B2 control record map is not 24 unique contexts")
    return result


def _selection_map(feasibility: Mapping[str, Any]) -> dict[tuple[str, str, float], tuple[int, ...]]:
    result = {
        (
            str(record["scenario_id"]),
            str(record["window_id"]),
            float(record["fan_level"]),
        ): tuple(int(value) for value in record["selected_start_offsets"])
        for record in feasibility["records"]
    }
    if len(result) != 48 or any(len(value) != 4 for value in result.values()):
        raise TargetedInterventionError("B2 selected fan timestamps are incomplete")
    return result


def _event_offsets(schedule: ScheduleSpec) -> tuple[int, ...]:
    return tuple(day * 24 + hour for day, hour, duration in schedule.episodes if duration == 3)


def _schedule_for_context(
    schedule_id: str,
    schedules: Mapping[str, ScheduleSpec],
    selections: Mapping[tuple[str, str, float], tuple[int, ...]],
    scenario_id: str,
    window_id: str,
) -> ScheduleSpec:
    schedule = schedules[schedule_id]
    if schedule.actuator != "fan_state":
        return schedule
    offsets = selections[(scenario_id, window_id, float(schedule.duty_fraction))]
    return ScheduleSpec(
        schedule_id=schedule_id,
        actuator="fan_state",
        duty_fraction=schedule.duty_fraction,
        episodes=tuple((offset // 24, offset % 24, 3) for offset in offsets),
    )


def _metadata(
    *,
    run_id: str,
    scenario_id: str,
    window: WindowSpec,
    pair_id: str,
    control_run_id: str,
    intervention_run_id: str,
    schedule_id: str,
    declared_intervention: str,
    pair_role: str,
    configuration_hash: str,
    weather_hash: str,
) -> dict[str, Any]:
    return {
        "run_id": run_id,
        "scenario_id": scenario_id,
        "parameter_set_id": scenario_id,
        "window_id": window.window_id,
        "pair_id": pair_id,
        "control_run_id": control_run_id,
        "intervention_run_id": intervention_run_id,
        "schedule_id": schedule_id,
        "declared_intervention": declared_intervention,
        "pair_role": pair_role,
        "split": window.split,
        "configuration_hash": configuration_hash,
        "weather_hash": weather_hash,
    }


def _run_validation(
    run_id: str,
    frame: pd.DataFrame,
    result: SimulationResult,
    parameters: Any,
    config: Mapping[str, Any],
) -> dict[str, Any]:
    contract = validate_contract_frame(frame)
    physics = physics_validation(
        result, parameters, int(config["scored_hours"]), config["physics_guards"]
    )
    expected_rows = int(config["persisted_lead_in_hours"]) + int(config["scored_hours"])
    continuity = temporal_chain_validation(frame)
    assigned_realized_max_abs_error = {
        prefix: float(
            np.max(
                np.abs(
                    frame[f"assigned_{prefix}_duty_fraction"].to_numpy(dtype=float)
                    - frame[f"{prefix}_duty_fraction"].to_numpy(dtype=float)
                )
            )
        )
        for prefix in ("pump", "fan", "grow_light")
    }
    assigned_exact = all(value <= 1e-12 for value in assigned_realized_max_abs_error.values())
    lifecycle_pass = (
        len(frame) == expected_rows
        and int(frame["is_scored"].sum()) == int(config["scored_hours"])
        and continuity["status"] == "PASS"
    )
    status = (
        "PASS"
        if contract.passed and physics["status"] == "PASS" and lifecycle_pass and assigned_exact
        else "FAIL"
    )
    return {
        "run_id": run_id,
        "status": status,
        "contract_errors": list(contract.errors),
        "physics": physics,
        "assigned_action_semantics": {
            "status": "PASS" if assigned_exact else "FAIL",
            "assigned_realized_max_abs_error": assigned_realized_max_abs_error,
            "assigned_plan_known_at_start": bool(
                (frame["assigned_plan_known_at_start"] == 1).all()
            ),
            "override_reason": sorted(frame["override_reason"].unique().tolist()),
        },
        "data_lifecycle": {
            "status": "PASS" if lifecycle_pass else "FAIL",
            "physics_warmup_hours": int(config["physics_warmup_hours"]),
            "discarded_warmup_hours": int(config["physics_warmup_hours"])
            - int(config["persisted_lead_in_hours"]),
            "persisted_lead_in_hours": int(config["persisted_lead_in_hours"]),
            "scored_hours": int(config["scored_hours"]),
            "maximum_model_lookback_hours": int(config["maximum_model_lookback_hours"]),
            "simulator_state_reset_at_persistence_boundary": False,
            "warmup_only_rows_in_support_or_ml_accounting": 0,
            "temporal_continuity": continuity,
        },
    }


def validate_matched_pair(
    control: pd.DataFrame,
    intervention: pd.DataFrame,
    actuator: str,
    event_offsets: Sequence[int],
    score_start: datetime,
    *,
    same_initial_state: bool,
) -> dict[str, Any]:
    failures: list[str] = []
    if len(control) != len(intervention):
        failures.append("paired row counts differ")
    if not np.array_equal(control["timestamp_start"], intervention["timestamp_start"]):
        failures.append("paired timestamps differ")
    for column in (
        "scenario_id",
        "parameter_set_id",
        "window_id",
        "split",
        "configuration_hash",
        "weather_hash",
    ):
        if control[column].iloc[0] != intervention[column].iloc[0]:
            failures.append(f"pair context differs: {column}")
    for other in ACTUATORS:
        if other == actuator:
            continue
        prefix = ACTUATOR_PREFIX[other]
        column = f"assigned_{prefix}_duty_fraction"
        if not np.array_equal(control[column].to_numpy(), intervention[column].to_numpy()):
            failures.append(f"non-intervened assigned plan differs: {other}")
    prefix = ACTUATOR_PREFIX[actuator]
    assigned_column = f"assigned_{prefix}_duty_fraction"
    control_plan = control[assigned_column].to_numpy(dtype=float)
    intervention_plan = intervention[assigned_column].to_numpy(dtype=float)
    delta = intervention_plan - control_plan
    if np.any(delta < -1e-12):
        failures.append("intervention reduced the declared assigned plan")
    timestamps = pd.to_datetime(control["timestamp_start"])
    by_timestamp = {stamp.to_pydatetime(): index for index, stamp in enumerate(timestamps)}
    intended = np.zeros(len(control), dtype=bool)
    raw_clean: list[int] = []
    matched_clean: list[int] = []
    for offset in event_offsets:
        start_time = score_start + timedelta(hours=int(offset))
        if start_time not in by_timestamp:
            failures.append(f"event start is absent: {offset}")
            continue
        start = by_timestamp[start_time]
        intended[start : start + 3] = True
        if start + 2 < len(control) and np.all(intervention_plan[start : start + 3] > 0.0):
            raw_clean.append(int(offset))
        if start + 2 < len(control) and np.all(delta[start : start + 3] > 0.0):
            matched_clean.append(int(offset))
    if np.any(np.abs(delta[~intended]) > 1e-12):
        failures.append("declared assigned plan differs outside locked events")
    changed = delta > 1e-12
    if not changed.any():
        failures.append("declared assigned plan never differs")
    else:
        first = int(np.flatnonzero(changed)[0])
        history_columns = list(START_OBSERVATION_COLUMNS) + list(END_OBSERVATION_COLUMNS)
        if first and not np.allclose(
            control.loc[: first - 1, history_columns].to_numpy(dtype=float),
            intervention.loc[: first - 1, history_columns].to_numpy(dtype=float),
            atol=1e-12,
            rtol=0.0,
        ):
            failures.append("state history differs before first changed action")
        if not np.allclose(
            control.loc[first, START_OBSERVATION_COLUMNS].to_numpy(dtype=float),
            intervention.loc[first, START_OBSERVATION_COLUMNS].to_numpy(dtype=float),
            atol=1e-12,
            rtol=0.0,
        ):
            failures.append("first changed action alters S_t^- boundary")
    if not same_initial_state:
        failures.append("simulation initial states differ")
    if len(raw_clean) != len(event_offsets):
        failures.append("raw assigned three-hour event is incomplete")
    if actuator == "fan_state" and len(matched_clean) != len(event_offsets):
        failures.append("fan matched delta is not positive for every locked three-hour event")
    return {
        "status": "PASS" if not failures else "FAIL",
        "failures": failures,
        "same_initial_state": same_initial_state,
        "same_history_before_first_intervention": not any(
            "history" in item or "S_t^-" in item for item in failures
        ),
        "only_declared_axis_differs": not any(
            "non-intervened" in item or "outside locked" in item for item in failures
        ),
        "raw_clean_3h_event_offsets": raw_clean,
        "matched_delta_clean_3h_event_offsets": matched_clean,
        "changed_plan_rows": int(changed.sum()),
        "first_changed_row": int(np.flatnonzero(changed)[0]) if changed.any() else None,
    }


def _persist_run(
    run_id: str,
    frame: pd.DataFrame,
    result: SimulationResult,
    validation: Mapping[str, Any],
) -> dict[str, str]:
    transition = B3_OUTPUT_ROOT / "transitions" / f"{run_id}.csv"
    physics = B3_OUTPUT_ROOT / "physics" / f"{run_id}.csv"
    validation_path = B3_OUTPUT_ROOT / "validation" / f"{run_id}.json"
    for path in (transition, physics, validation_path):
        if path.exists():
            raise TargetedInterventionError(f"Refusing to overwrite B3 run output: {path}")
    write_frame_atomic(transition, frame)
    write_physics_atomic(physics, result.rows[-len(frame) :])
    write_json_atomic(validation_path, dict(validation))
    return {
        "transition_file": transition.relative_to(ROOT).as_posix(),
        "transition_sha256": sha256_file(transition),
        "physics_file": physics.relative_to(ROOT).as_posix(),
        "physics_sha256": sha256_file(physics),
        "validation_file": validation_path.relative_to(ROOT).as_posix(),
        "validation_sha256": sha256_file(validation_path),
    }


def _support_event_summary(pair_records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    output: dict[str, Any] = {"per_actuator_split": {}, "distribution": []}
    for actuator in ACTUATORS:
        for split in ("TRAIN", "VALIDATION"):
            subset = [
                record
                for record in pair_records
                if record["declared_intervention"] == actuator and record["split"] == split
            ]
            raw_keys: set[tuple[str, int]] = set()
            matched_keys: set[tuple[str, int]] = set()
            for record in subset:
                raw = record["raw_clean_3h_event_offsets"]
                matched = record["matched_delta_clean_3h_event_offsets"]
                raw_keys.update((str(record["pair_id"]), int(value)) for value in raw)
                matched_keys.update((str(record["pair_id"]), int(value)) for value in matched)
                output["distribution"].append(
                    {
                        "split": split,
                        "scenario_id": record["scenario_id"],
                        "window_id": record["window_id"],
                        "actuator": actuator,
                        "schedule_id": record["schedule_id"],
                        "duty_level": record["duty_level"],
                        "pair_id": record["pair_id"],
                        "raw_clean_3h_event_count": len(raw),
                        "matched_delta_clean_3h_event_count": len(matched),
                    }
                )
            output["per_actuator_split"][f"{actuator}:{split}"] = {
                "pair_count": len({str(record["pair_id"]) for record in subset}),
                "scenario_count": len({str(record["scenario_id"]) for record in subset}),
                "window_count": len({str(record["window_id"]) for record in subset}),
                "raw_clean_3h": len(raw_keys),
                "matched_delta_clean_3h": len(matched_keys),
                "required": EXPECTED_SUPPORT_THRESHOLD,
            }
    return output


def _overlap_by_context(pair_analysis_frame: pd.DataFrame) -> list[dict[str, Any]]:
    scored = pair_analysis_frame.loc[pair_analysis_frame["is_scored"] == 1].copy()
    scored = scored.assign(
        _air_bin=np.floor(scored["air_temperature_start"] / 5.0),
        _rh_bin=np.floor(scored["air_humidity_start"] / 10.0),
        _soil_bin=np.floor(scored["soil_temperature_start"] / 5.0),
        _moisture_bin=np.floor(scored["soil_moisture_start"] / 0.05),
        _light_bin=(scored["light_lux_start"] > 1.0).astype(int),
    )
    keys = ["time_stratum", "_air_bin", "_rh_bin", "_soil_bin", "_moisture_bin", "_light_bin"]
    records: list[dict[str, Any]] = []
    for group_key, subset in scored.groupby(
        ["split", "declared_intervention", "scenario_id", "window_id"], sort=True
    ):
        grouped = subset.groupby(keys, dropna=False)["_treated"].agg(["any", "all", "size"])
        shared = grouped.loc[grouped["any"] & ~grouped["all"]]
        sample = float(shared["size"].sum() / grouped["size"].sum()) if len(grouped) else 0.0
        records.append(
            {
                "split": group_key[0],
                "actuator": group_key[1],
                "scenario_id": group_key[2],
                "window_id": group_key[3],
                "occupied_overlap_fraction": float(len(shared) / len(grouped)) if len(grouped) else 0.0,
                "sample_weighted_overlap_fraction": sample,
            }
        )
    return records


def feature_role_mapping(frame: pd.DataFrame) -> dict[str, Any]:
    mapping: dict[str, Any] = {}
    for column in frame.columns:
        if column in START_OBSERVATION_COLUMNS:
            role, model_use = "STATE_START", "HISTORICAL_STATE_INPUT"
        elif column in ASSIGNED_PLAN_COLUMNS:
            role, model_use = "ASSIGNED_ACTION", "FUTURE_PLANNED_ACTION_INPUT_ALLOWED"
        elif column in REALIZED_ON_SECONDS_COLUMNS or column in REALIZED_DUTY_COLUMNS:
            role, model_use = (
                "HISTORICAL_REALIZED_EXPOSURE",
                "HISTORY_OR_AUDIT_ONLY_FORBIDDEN_AS_FUTURE_KNOWN_INPUT",
            )
        elif column in END_OBSERVATION_COLUMNS:
            role, model_use = "STATE_END", "TRANSITION_TARGET"
        else:
            role, model_use = "PROVENANCE_METADATA", "NOT_A_NUMERICAL_MODEL_FEATURE_BY_DEFAULT"
        mapping[column] = {"role": role, "model_use": model_use}
    return {
        "mapping_version": "action_conditioned_feature_roles_v2.0",
        "columns": mapping,
        "future_assigned_action_columns": list(ASSIGNED_PLAN_COLUMNS),
        "future_realized_exposure_columns": [],
        "forbidden_future_columns": list(FORBIDDEN_FUTURE_FEATURES),
        "metadata_numeric_feature_count": 0,
        "status": "PASS",
    }


def _paired_response(pair_frames: Sequence[tuple[Mapping[str, Any], pd.DataFrame, pd.DataFrame]]) -> dict[str, Any]:
    columns = (
        "air_temperature_end",
        "air_humidity_end",
        "soil_temperature_end",
        "soil_moisture_end",
        "light_lux_end",
    )
    accum: dict[str, dict[str, list[float]]] = {}
    for record, control, intervention in pair_frames:
        key = f"{record['split']}:{record['declared_intervention']}:{record['schedule_id']}"
        scored = control["is_scored"].to_numpy(dtype=int) == 1
        bucket = accum.setdefault(key, {column: [] for column in columns})
        for column in columns:
            delta = intervention.loc[scored, column].to_numpy(dtype=float) - control.loc[
                scored, column
            ].to_numpy(dtype=float)
            bucket[column].extend(delta.tolist())
    return {
        "role": "DESCRIPTIVE_POST_SIMULATION_AUDIT_ONLY",
        "used_for_selection_or_tuning": False,
        "mean_intervention_minus_control": {
            key: {column: float(np.mean(values)) for column, values in bucket.items()}
            for key, bucket in accum.items()
        },
    }


def _assert_hourly_plan_exact(
    record: Mapping[str, Any],
    scenario_id: str,
    split: str,
    window: WindowSpec,
    policy: AssignedDutyPolicy,
    configuration_hash: str,
    weather_hash: str,
    config: Mapping[str, Any],
) -> None:
    expected = pd.read_csv(ROOT / record["assigned_reference_plan_file"])
    actual = _plan_frame(
        scenario_id,
        split,
        window,
        policy,
        configuration_hash,
        weather_hash,
        int(config["persisted_lead_in_hours"]),
        int(config["scored_hours"]),
    )
    try:
        pd.testing.assert_frame_equal(
            actual.reset_index(drop=True), expected.reset_index(drop=True), check_dtype=False
        )
    except AssertionError as exc:
        raise TargetedInterventionError(
            f"CONTROL_PLAN_DRIFT for {scenario_id} x {window.window_id}: {exc}"
        ) from exc


def run_full_candidate() -> dict[str, Any]:
    started = time.perf_counter()
    freeze = verify_pre_run_freeze()
    authority = verify_b2_authority(verify_all_referenced_files=True)
    expectation = json.loads(EXPECTATION_PATH.read_text(encoding="utf-8"))
    if EXECUTION_PATH.exists() or SUMMARY_PATH.exists() or B3_OUTPUT_ROOT.exists():
        raise TargetedInterventionError("B3 scientific attempt already exists; a second attempt is forbidden")
    execution = {
        "execution_version": "targeted_v2_b3_execution_v1.0",
        "status": "RUNNING",
        "execution_attempt_count": 1,
        "infrastructure_retry_count": 0,
        "scientific_design_change_count": 0,
        "started_at_utc": utc_timestamp(),
        "git_commit_at_generation_start": git_output("rev-parse", "HEAD"),
        "pre_run_freeze_sha256": sha256_file(FREEZE_PATH),
        "expectation_sha256": sha256_file(EXPECTATION_PATH),
        "config_sha256": sha256_file(CONFIG_PATH),
        "fan_rule_sha256": authority["design"]["rule_hash"],
        "resume_or_retry_used": False,
    }
    write_json_atomic(EXECUTION_PATH, execution)
    B3_OUTPUT_ROOT.mkdir(parents=True, exist_ok=False)

    config = authority["config"]
    history_before = snapshot_immutable_history()
    control_records = _control_record_map(authority["controls"])
    selections = _selection_map(authority["feasibility"])
    manifest_rows = read_v2_manifest(PARAMETER_MANIFEST_PATH)
    if len(manifest_rows) != 24:
        raise TargetedInterventionError("Approved parameter universe is not 24")
    manifest_by_id = {row["parameter_set_id"]: row for row in manifest_rows}
    windows = parse_windows(config)
    windows_by_split = {
        split: [window for window in windows if window.split == split]
        for split in ("TRAIN", "VALIDATION")
    }
    schedules = parse_schedules(config)
    schedule_ids = [str(value) for value in config["full"]["schedule_ids"]]
    total_hours = int(config["physics_warmup_hours"]) + int(config["scored_hours"])
    sim_hash = simulator_hash()
    weather_cache: dict[str, tuple[list[WeatherForcing], dict[str, Any], str]] = {}
    for window in windows:
        weather, quality = load_and_validate_weather_window(
            WEATHER_PATH, window.simulation_start, total_hours // 24
        )
        if any(datetime.fromisoformat(item.timestamp).year == 2025 for item in weather):
            raise TargetedInterventionError("Year 2025 entered B3 weather forcing")
        weather_cache[window.window_id] = (weather, quality, forcing_hash(weather))

    run_records: list[dict[str, Any]] = []
    pair_records: list[dict[str, Any]] = []
    all_frames: list[pd.DataFrame] = []
    support_analysis_frames: list[pd.DataFrame] = []
    response_pairs: list[tuple[Mapping[str, Any], pd.DataFrame, pd.DataFrame]] = []
    run_counter = 0
    pair_counter = 0
    for split, scenario_ids in (("TRAIN", TRAIN_IDS), ("VALIDATION", VALIDATION_IDS)):
        for scenario_id in scenario_ids:
            parameter_config, configuration_hash = load_verified_parameters(
                manifest_by_id[scenario_id]
            )
            base = parameter_config.to_model_parameters()
            parameters = replace(
                base,
                simulation=replace(
                    base.simulation,
                    duration_days=total_hours // 24,
                    internal_timestep_s=int(config["internal_dt_seconds"]),
                ),
            )
            for window in windows_by_split[split]:
                context_record = control_records[(scenario_id, window.window_id)]
                _assert_hash(
                    ROOT / context_record["assigned_reference_plan_file"],
                    context_record["assigned_reference_plan_sha256"],
                    "B2 hourly control plan",
                )
                _assert_hash(
                    ROOT / context_record["assigned_reference_minute_plan_file"],
                    context_record["assigned_reference_minute_plan_sha256"],
                    "B2 minute control plan",
                )
                reference_steps = load_minute_plan(
                    ROOT / context_record["assigned_reference_minute_plan_file"]
                )
                weather, quality, weather_hash = weather_cache[window.window_id]
                control_id = f"b3_run_{run_counter:04d}_control"
                run_counter += 1
                control_policy = AssignedDutyPolicy(
                    config, window.score_start, None, parameters, reference_steps
                )
                _assert_hourly_plan_exact(
                    context_record,
                    scenario_id,
                    split,
                    window,
                    control_policy,
                    configuration_hash,
                    weather_hash,
                    config,
                )
                control_parameters = replace(
                    parameters,
                    simulation=replace(parameters.simulation, simulation_id=control_id),
                )
                control_result = run_simulation(
                    weather,
                    control_parameters,
                    internal_timestep_s=int(config["internal_dt_seconds"]),
                    weather_quality=quality,
                    control_policy=control_policy,
                    collect_interval_exposure=True,
                )
                persisted_start = window.score_start - timedelta(
                    hours=int(config["persisted_lead_in_hours"])
                )
                control_metadata = _metadata(
                    run_id=control_id,
                    scenario_id=scenario_id,
                    window=window,
                    pair_id=f"b3_shared_control_{scenario_id}_{window.window_id}",
                    control_run_id=control_id,
                    intervention_run_id="SHARED_BY_SIX_LOCKED_PAIRS",
                    schedule_id="frozen_control",
                    declared_intervention="shared_control",
                    pair_role="CONTROL",
                    configuration_hash=configuration_hash,
                    weather_hash=weather_hash,
                )
                control_frame = cast_contract_dtypes(
                    pd.DataFrame(
                        transition_rows(
                            control_result,
                            weather,
                            control_policy,
                            control_parameters,
                            control_metadata,
                            persisted_start,
                            window.score_start,
                            sim_hash,
                        )
                    ).loc[:, REQUIRED_COLUMNS]
                )
                control_validation = _run_validation(
                    control_id, control_frame, control_result, control_parameters, config
                )
                control_paths = _persist_run(
                    control_id, control_frame, control_result, control_validation
                )
                run_records.append(
                    {
                        "run_id": control_id,
                        "role": "CONTROL",
                        "scenario_id": scenario_id,
                        "window_id": window.window_id,
                        "split": split,
                        "declared_intervention": "shared_control",
                        "schedule_id": "frozen_control",
                        "rows": len(control_frame),
                        "scored_rows": int(control_frame["is_scored"].sum()),
                        "status": control_validation["status"],
                        "runtime_seconds": control_result.runtime_seconds,
                        "b2_hourly_plan_sha256": context_record["assigned_reference_plan_sha256"],
                        "b2_minute_plan_sha256": context_record[
                            "assigned_reference_minute_plan_sha256"
                        ],
                        "control_plan_exact": True,
                        **control_paths,
                    }
                )
                all_frames.append(control_frame)

                for schedule_id in schedule_ids:
                    schedule = _schedule_for_context(
                        schedule_id,
                        schedules,
                        selections,
                        scenario_id,
                        window.window_id,
                    )
                    offsets = _event_offsets(schedule)
                    if len(offsets) != 4:
                        raise TargetedInterventionError(
                            f"Locked schedule {schedule_id} does not have four three-hour events"
                        )
                    pair_id = f"b3_pair_{pair_counter:04d}"
                    intervention_id = f"b3_run_{run_counter:04d}_intervention"
                    pair_counter += 1
                    run_counter += 1
                    intervention_policy = AssignedDutyPolicy(
                        config,
                        window.score_start,
                        schedule,
                        parameters,
                        reference_steps,
                    )
                    intervention_parameters = replace(
                        parameters,
                        simulation=replace(
                            parameters.simulation, simulation_id=intervention_id
                        ),
                    )
                    intervention_result = run_simulation(
                        weather,
                        intervention_parameters,
                        internal_timestep_s=int(config["internal_dt_seconds"]),
                        weather_quality=quality,
                        control_policy=intervention_policy,
                        collect_interval_exposure=True,
                    )
                    intervention_metadata = _metadata(
                        run_id=intervention_id,
                        scenario_id=scenario_id,
                        window=window,
                        pair_id=pair_id,
                        control_run_id=control_id,
                        intervention_run_id=intervention_id,
                        schedule_id=schedule_id,
                        declared_intervention=schedule.actuator,
                        pair_role="INTERVENTION",
                        configuration_hash=configuration_hash,
                        weather_hash=weather_hash,
                    )
                    intervention_frame = cast_contract_dtypes(
                        pd.DataFrame(
                            transition_rows(
                                intervention_result,
                                weather,
                                intervention_policy,
                                intervention_parameters,
                                intervention_metadata,
                                persisted_start,
                                window.score_start,
                                sim_hash,
                            )
                        ).loc[:, REQUIRED_COLUMNS]
                    )
                    intervention_validation = _run_validation(
                        intervention_id,
                        intervention_frame,
                        intervention_result,
                        intervention_parameters,
                        config,
                    )
                    intervention_paths = _persist_run(
                        intervention_id,
                        intervention_frame,
                        intervention_result,
                        intervention_validation,
                    )
                    run_records.append(
                        {
                            "run_id": intervention_id,
                            "role": "INTERVENTION",
                            "scenario_id": scenario_id,
                            "window_id": window.window_id,
                            "split": split,
                            "declared_intervention": schedule.actuator,
                            "schedule_id": schedule_id,
                            "rows": len(intervention_frame),
                            "scored_rows": int(intervention_frame["is_scored"].sum()),
                            "status": intervention_validation["status"],
                            "runtime_seconds": intervention_result.runtime_seconds,
                            "pair_id": pair_id,
                            "control_run_id": control_id,
                            "event_offsets": json.dumps(list(offsets)),
                            **intervention_paths,
                        }
                    )
                    pair = validate_matched_pair(
                        control_frame,
                        intervention_frame,
                        schedule.actuator,
                        offsets,
                        window.score_start,
                        same_initial_state=(
                            asdict(control_result.initial_state)
                            == asdict(intervention_result.initial_state)
                        ),
                    )
                    pair_record = {
                        **pair,
                        "pair_id": pair_id,
                        "control_run_id": control_id,
                        "intervention_run_id": intervention_id,
                        "scenario_id": scenario_id,
                        "window_id": window.window_id,
                        "split": split,
                        "declared_intervention": schedule.actuator,
                        "schedule_id": schedule_id,
                        "duty_level": schedule.duty_fraction,
                        "event_offsets": list(offsets),
                    }
                    pair_records.append(pair_record)
                    response_pairs.append((pair_record, control_frame, intervention_frame))
                    all_frames.append(intervention_frame)

                    control_analysis = control_frame.copy()
                    control_analysis["run_id"] = f"{control_id}__analysis__{pair_id}"
                    control_analysis["pair_id"] = pair_id
                    control_analysis["declared_intervention"] = schedule.actuator
                    control_analysis["schedule_id"] = schedule_id
                    control_analysis["pair_role"] = "CONTROL"
                    control_analysis["_treated"] = False
                    intervention_analysis = intervention_frame.copy()
                    prefix = ACTUATOR_PREFIX[schedule.actuator]
                    intervention_analysis["_treated"] = (
                        intervention_analysis[f"assigned_{prefix}_duty_fraction"].to_numpy(dtype=float)
                        - control_frame[f"assigned_{prefix}_duty_fraction"].to_numpy(dtype=float)
                    ) > 1e-12
                    support_analysis_frames.extend((control_analysis, intervention_analysis))

    combined = cast_contract_dtypes(
        pd.concat(all_frames, ignore_index=True).loc[:, REQUIRED_COLUMNS]
    )
    all_path = B3_OUTPUT_ROOT / "all_transitions.csv"
    write_frame_atomic(all_path, combined)
    contract = validate_contract_frame(combined)
    temporal = temporal_chain_validation(combined)
    pair_analysis = pd.concat(support_analysis_frames, ignore_index=True)
    legacy_metrics, legacy_support = support_metrics(
        pair_analysis.loc[:, REQUIRED_COLUMNS], config["full"]["thresholds"]
    )
    write_frame_atomic(B3_ARTIFACT_ROOT / "actuator_support_metrics.csv", legacy_metrics)
    event_support = _support_event_summary(pair_records)
    legacy_by_key = {
        f"{row['actuator']}:{row['split']}": row
        for row in legacy_support["rows"]
    }
    for key, value in event_support["per_actuator_split"].items():
        value["legacy_support_checks"] = legacy_by_key[key]
        actuator, _split = key.split(":", 1)
        if actuator == "fan_state":
            value["primary_metric"] = "MATCHED_DELTA_FAN_CLEAN_3H"
            value["status"] = (
                "PASS"
                if value["matched_delta_clean_3h"] >= value["required"]
                and value["raw_clean_3h"] == value["required"]
                else "FAIL"
            )
        else:
            value["primary_metric"] = "EXISTING_ASSIGNED_PLAN_SUPPORT_GATE"
            value["status"] = legacy_by_key[key]["status"]
    event_support.update(
        {
            "primary_fan_metric": "MATCHED_DELTA_FAN_CLEAN_3H",
            "descriptive_fan_metric": "RAW_FAN_3H",
            "fan_min_delta_definition": "STRICTLY_POSITIVE_ASSIGNED_DUTY_DIFFERENCE",
            "count_unit": "UNIQUE_PAIR_ID_AND_EVENT_START_TIMESTAMP",
            "duplicate_control_inflation": False,
            "analysis_only_control_reuse_expansion": True,
            "release_control_rows_are_unique": True,
            "status": "PASS"
            if all(value["status"] == "PASS" for value in event_support["per_actuator_split"].values())
            else "FAIL",
        }
    )
    write_json_atomic(B3_ARTIFACT_ROOT / "support_summary.json", event_support)
    distribution = pd.DataFrame(event_support["distribution"])
    write_frame_atomic(B3_ARTIFACT_ROOT / "support_distribution.csv", distribution)
    context_overlap = _overlap_by_context(pair_analysis)
    overlap_summary = {
        "threshold": float(config["full"]["thresholds"]["minimum_sample_weighted_overlap"]),
        "per_actuator_split": {
            key: {
                "sample_weighted_overlap_fraction": float(value["sample_weighted_overlap_fraction"]),
                "occupied_overlap_fraction": float(value["occupied_overlap_fraction"]),
                "status": "PASS"
                if float(value["sample_weighted_overlap_fraction"])
                >= float(config["full"]["thresholds"]["minimum_sample_weighted_overlap"])
                else "FAIL",
            }
            for key, value in legacy_by_key.items()
        },
        "per_context_distribution": context_overlap,
        "role": "POST_SIMULATION_VALIDATION_ONLY_NOT_SELECTION",
    }
    overlap_summary["per_split"] = {
        split: min(
            value["sample_weighted_overlap_fraction"]
            for key, value in overlap_summary["per_actuator_split"].items()
            if key.endswith(f":{split}")
        )
        for split in ("TRAIN", "VALIDATION")
    }
    overlap_summary["status"] = (
        "PASS"
        if all(value["status"] == "PASS" for value in overlap_summary["per_actuator_split"].values())
        else "FAIL"
    )
    write_json_atomic(B3_ARTIFACT_ROOT / "overlap_summary.json", overlap_summary)

    role_audit = feature_role_mapping(combined)
    write_json_atomic(B3_ARTIFACT_ROOT / "feature_role_audit.json", role_audit)
    response = _paired_response(response_pairs)
    write_json_atomic(B3_ARTIFACT_ROOT / "physics_response_summary.json", response)
    write_frame_atomic(B3_ARTIFACT_ROOT / "run_manifest.csv", pd.DataFrame(run_records))
    pair_frame = pd.DataFrame(pair_records).copy()
    for column in (
        "failures",
        "raw_clean_3h_event_offsets",
        "matched_delta_clean_3h_event_offsets",
        "event_offsets",
    ):
        pair_frame[column] = pair_frame[column].map(json.dumps)
    write_frame_atomic(B3_ARTIFACT_ROOT / "pair_manifest.csv", pair_frame)

    run_pass = sum(record["status"] == "PASS" for record in run_records)
    pair_pass = sum(record["status"] == "PASS" for record in pair_records)
    rh_values = [
        json.loads((ROOT / record["validation_file"]).read_text(encoding="utf-8"))[
            "physics"
        ]["rh_saturation_fraction_scored"]
        for record in run_records
    ]
    actual = {
        "scenario_count": combined["scenario_id"].nunique(),
        "weather_context_count": combined[["scenario_id", "window_id"]].drop_duplicates().shape[0],
        "control_context_count": sum(record["role"] == "CONTROL" for record in run_records),
        "intervention_run_count": sum(record["role"] == "INTERVENTION" for record in run_records),
        "unique_run_count": len(run_records),
        "pair_count": len(pair_records),
        "persisted_rows": len(combined),
        "scored_rows": int(combined["is_scored"].sum()),
    }
    expected_actual_pairs = (
        ("expected_scenario_count", "scenario_count"),
        ("expected_weather_context_count", "weather_context_count"),
        ("expected_control_context_count", "control_context_count"),
        ("expected_intervention_run_count", "intervention_run_count"),
        ("expected_unique_run_count", "unique_run_count"),
        ("expected_pair_count", "pair_count"),
        ("expected_persisted_rows", "persisted_rows"),
        ("expected_scored_rows", "scored_rows"),
    )
    counts_exact = all(actual[actual_key] == expectation[expected_key] for expected_key, actual_key in expected_actual_pairs)
    internal_hashes_consistent = all(
        sha256_file(ROOT / record[path_field]) == record[hash_field]
        for record in run_records
        for path_field, hash_field in (
            ("transition_file", "transition_sha256"),
            ("physics_file", "physics_sha256"),
            ("validation_file", "validation_sha256"),
        )
    )
    science_pass = all(
        (
            contract.passed,
            temporal["status"] == "PASS",
            run_pass == len(run_records),
            pair_pass == len(pair_records),
            event_support["status"] == "PASS",
            overlap_summary["status"] == "PASS",
            counts_exact,
            internal_hashes_consistent,
            not combined["timestamp_start"].str.startswith("2025").any(),
        )
    )
    summary = {
        "summary_version": "targeted_v2_b3_full_candidate_v1.0",
        "milestone": "07C-B3",
        "status": "AWAITING_FINAL_TEST_AND_RELEASE_AUDIT" if science_pass else "FULL_CANDIDATE_FAIL",
        "dataset_status": "MORE_TARGETED_DATA_REQUIRED" if science_pass else "REVIEW_REQUIRED",
        "scientific_candidate_gates_pass": science_pass,
        "execution_attempt_count": 1,
        "infrastructure_retry_count": 0,
        "scientific_design_change_count": 0,
        "pre_run_freeze_sha256": sha256_file(FREEZE_PATH),
        "expectation_sha256": sha256_file(EXPECTATION_PATH),
        "actual": actual,
        "expected_actual_counts_exact": counts_exact,
        "run_physics_pass": run_pass,
        "run_physics_fail": len(run_records) - run_pass,
        "pair_validation_pass": pair_pass,
        "pair_validation_fail": len(pair_records) - pair_pass,
        "contract_status": "PASS" if contract.passed else "FAIL",
        "contract_errors": list(contract.errors),
        "temporal_contract": temporal,
        "lifecycle_status": "PASS"
        if all(record["rows"] == 120 and record["scored_rows"] == 48 for record in run_records)
        else "FAIL",
        "warmup_only_ml_rows": 0,
        "support_status": event_support["status"],
        "overlap_status": overlap_summary["status"],
        "rh_saturation_fraction_scored": {
            "minimum": float(min(rh_values)),
            "mean": float(np.mean(rh_values)),
            "maximum": float(max(rh_values)),
            "runs_above_guard": int(sum(value > 0.05 for value in rh_values)),
            "zero_saturation_required": False,
        },
        "feature_role_audit": role_audit["status"],
        "heldout_trajectory_loaded": False,
        "year_2025_used": False,
        "model_training_executed": False,
        "sensor_noise_added": False,
        "llm_used": False,
        "mpc_implemented": False,
        "control_plan_drift": False,
        "historical_artifacts_unchanged": historical_inventories()
        == freeze["historical_namespace_inventories"],
        "internal_artifact_hashes_consistent": internal_hashes_consistent,
        "all_transitions_file": all_path.relative_to(ROOT).as_posix(),
        "all_transitions_sha256": sha256_file(all_path),
        "configuration_sha256": sha256_file(CONFIG_PATH),
        "parameter_manifest_sha256": sha256_file(PARAMETER_MANIFEST_PATH),
        "membership_manifest_sha256": sha256_file(MEMBERSHIP_PATH),
        "fan_rule_sha256": authority["design"]["rule_hash"],
        "physics_bundle_sha256": sim_hash,
        "weather_source_sha256": sha256_file(WEATHER_PATH),
        "runtime_seconds": time.perf_counter() - started,
        "ready_release": False,
    }
    write_json_atomic(SUMMARY_PATH, summary)
    execution.update(
        {
            "status": "COMPLETE" if science_pass else "COMPLETE_WITH_SCIENTIFIC_FAILURE",
            "completed_at_utc": utc_timestamp(),
            "runtime_seconds": summary["runtime_seconds"],
            "actual": actual,
            "scientific_candidate_gates_pass": science_pass,
        }
    )
    write_json_atomic(EXECUTION_PATH, execution)
    assert_history_unchanged(history_before)
    if historical_inventories() != freeze["historical_namespace_inventories"]:
        raise TargetedInterventionError("Historical namespaces changed during B3")
    return summary


def cli() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--prepare", action="store_true")
    group.add_argument("--verify", action="store_true")
    group.add_argument("--run", action="store_true")
    args = parser.parse_args()
    if args.prepare:
        payload = prepare_pre_run_freeze()
    elif args.verify:
        authority = verify_b2_authority(verify_all_referenced_files=True)
        payload = {
            "status": "PASS",
            "authorization_gate_pass": authority["readiness"]["authorization_gate_pass"],
            "referenced_files_checked": authority["referenced_file_hashes_checked"],
            "expectation": compute_full_design_expectation(authority),
        }
    else:
        payload = run_full_candidate()
    print(json.dumps(payload, indent=2, ensure_ascii=False, default=str))
    if args.run:
        return 0 if payload.get("scientific_candidate_gates_pass") else 2
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())
