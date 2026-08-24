"""Run Milestone 07C-B2 control-plan feasibility and one bounded fan pilot.

The timestamp selector is deliberately outcome-blind.  It consumes only the
frozen assigned fan plan of each control context and locked static metadata.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
import gzip
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from action_conditioned_data_contract_v2 import (
    REQUIRED_COLUMNS,
    START_OBSERVATION_COLUMNS,
    END_OBSERVATION_COLUMNS,
    cast_contract_dtypes,
    validate_contract_frame,
)
from physics.config import ModelParameters
from physics.greenhouse import WeatherForcing
from physics.simulator import SimulationResult, load_and_validate_weather_window, run_simulation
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
    ARTIFACT_ROOT,
    CONFIG_PATH,
    ROOT,
    WEATHER_PATH,
    AssignedDutyPolicy,
    ControllerTracePolicy,
    ScheduleSpec,
    WindowSpec,
    assert_history_unchanged,
    load_config,
    parse_windows,
    physics_validation,
    simulator_hash,
    snapshot_immutable_history,
    temporal_chain_validation,
    transition_rows,
    write_frame_atomic,
    write_physics_atomic,
)


DESIGN_PATH = ARTIFACT_ROOT / "fan_intervention_design_v2.json"
ACTIVATION_PATH = ARTIFACT_ROOT / "membership_activation_v2.json"
PRECHANGE_PATH = ARTIFACT_ROOT / "membership_activation_prechange_snapshot.json"
B2_ARTIFACT_ROOT = ARTIFACT_ROOT / "b2_pilot"
B2_OUTPUT_ROOT = ROOT / "outputs" / "targeted_intervention_v2" / "b2_pilot"
EXPECTED_RULE_HASH = "cecc1d663f1207d72494372a762bd16c68d9799a6087863b72fceec974f38585"

SELECTOR_REQUIRED_COLUMNS = (
    "scenario_id",
    "split",
    "window_id",
    "timestamp_start",
    "assigned_fan_duty_fraction",
)
SELECTOR_OPTIONAL_COLUMNS = (
    "configuration_hash",
    "weather_hash",
    "plan_source",
)
FORBIDDEN_SELECTOR_TOKENS = (
    "air_temperature",
    "air_humidity",
    "relative_humidity",
    "rh_saturation",
    "soil_temperature",
    "soil_moisture",
    "light_lux",
    "physics_status",
    "physics_pass",
    "physics_fail",
    "intervention_response",
    "target_delta",
    "realized",
    "model_prediction",
)


@dataclass(frozen=True)
class FanScheduleSelection:
    level: float
    eligible_start_offsets: tuple[int, ...]
    selected_start_offsets: tuple[int, ...]


@dataclass
class ControlContext:
    scenario_id: str
    split: str
    window: WindowSpec
    parameters: ModelParameters
    configuration_hash: str
    weather: list[WeatherForcing]
    weather_quality: dict[str, Any]
    weather_hash: str
    reference_steps: dict[str, dict[str, int]]
    result: SimulationResult
    policy: AssignedDutyPolicy
    frame: pd.DataFrame
    validation: dict[str, Any]
    run_record: dict[str, Any]
    selector_plan: pd.DataFrame


def canonical_hash(payload: Any) -> str:
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def load_design(path: Path = DESIGN_PATH) -> dict[str, Any]:
    design = json.loads(path.read_text(encoding="utf-8"))
    if design.get("status") != "PREDECLARED_LOCKED_BEFORE_CONTROL_SWEEP":
        raise TargetedInterventionError("Fan rule is not locked before simulation")
    if design.get("rule_hash") != EXPECTED_RULE_HASH:
        raise TargetedInterventionError("Unexpected fan design rule hash")
    if canonical_hash(design["locked_rule"]) != design["rule_hash"]:
        raise TargetedInterventionError("Fan design locked-rule content changed")
    if design["predeclaration_evidence"].get("new_simulation_executed_before_rule_lock"):
        raise TargetedInterventionError("Fan design was not predeclared before simulation")
    return design


def validate_selector_input(frame: pd.DataFrame) -> None:
    names = [str(column) for column in frame.columns]
    lower_names = [name.lower() for name in names]
    forbidden = sorted(
        name
        for name, lower in zip(names, lower_names, strict=True)
        if any(token in lower for token in FORBIDDEN_SELECTOR_TOKENS)
    )
    if forbidden:
        raise TargetedInterventionError(
            f"Fan selector received forbidden outcome fields: {forbidden}"
        )
    allowed = set(SELECTOR_REQUIRED_COLUMNS) | set(SELECTOR_OPTIONAL_COLUMNS)
    unknown = sorted(set(names) - allowed)
    if unknown:
        raise TargetedInterventionError(f"Fan selector received unknown fields: {unknown}")
    missing = sorted(set(SELECTOR_REQUIRED_COLUMNS) - set(names))
    if missing:
        raise TargetedInterventionError(f"Fan selector is missing required fields: {missing}")
    if frame.empty:
        raise TargetedInterventionError("Fan selector input is empty")
    for column in ("scenario_id", "split", "window_id"):
        if frame[column].nunique(dropna=False) != 1:
            raise TargetedInterventionError(f"Selector context is not unique: {column}")
    timestamps = pd.to_datetime(frame["timestamp_start"], errors="raise")
    if timestamps.duplicated().any() or not timestamps.is_monotonic_increasing:
        raise TargetedInterventionError("Selector timestamps must be unique and sorted")
    fan = pd.to_numeric(frame["assigned_fan_duty_fraction"], errors="coerce")
    if not np.isfinite(fan.to_numpy()).all() or not fan.between(0.0, 1.0).all():
        raise TargetedInterventionError("Assigned control fan plan must be finite in [0,1]")


def fan_delta(control_duty: Sequence[float], level: float) -> np.ndarray:
    values = np.asarray(control_duty, dtype=float)
    if not math.isfinite(level) or not 0.0 < level <= 1.0:
        raise TargetedInterventionError("Fan intervention level must be in (0,1]")
    if not np.isfinite(values).all():
        raise TargetedInterventionError("Control fan plan contains non-finite values")
    return np.maximum(values, level) - values


def clean_three_hour_delta(control_duty: Sequence[float], level: float) -> bool:
    values = np.asarray(control_duty, dtype=float)
    return len(values) == 3 and bool(np.all(fan_delta(values, level) > 0.0))


def temporal_maximin_select(
    eligible_offsets: Sequence[int],
    count: int,
    *,
    midpoint_offset: float = 24.0,
    minimum_separation_hours: int = 3,
) -> tuple[int, ...]:
    eligible = sorted({int(value) for value in eligible_offsets})
    if count <= 0:
        raise TargetedInterventionError("Episode count must be positive")
    if not eligible:
        raise TargetedInterventionError("No eligible fan start exists")
    first = min(eligible, key=lambda value: (abs(value - midpoint_offset), value))
    selected = [first]
    while len(selected) < count:
        candidates = [
            value
            for value in eligible
            if value not in selected
            and all(abs(value - chosen) >= minimum_separation_hours for chosen in selected)
        ]
        if not candidates:
            raise TargetedInterventionError(
                "Eligible fan starts cannot fill the locked non-overlapping slots"
            )
        next_value = min(
            candidates,
            key=lambda value: (
                -min(abs(value - chosen) for chosen in selected),
                value,
            ),
        )
        selected.append(next_value)
    return tuple(selected)


def select_fan_schedule(
    selector_frame: pd.DataFrame,
    score_start: datetime,
    level: float,
    design: Mapping[str, Any],
) -> FanScheduleSelection:
    validate_selector_input(selector_frame)
    rule = design["locked_rule"]
    starts = rule["candidate_start_hour_offsets"]
    first = int(starts["first"])
    last = int(starts["last"])
    step = int(starts["step"])
    indexed = selector_frame.copy()
    indexed["_timestamp"] = pd.to_datetime(indexed["timestamp_start"])
    by_timestamp = indexed.set_index("_timestamp")
    eligible: list[int] = []
    for offset in range(first, last + 1, step):
        timestamps = [score_start + timedelta(hours=offset + k) for k in range(3)]
        if not all(timestamp in by_timestamp.index for timestamp in timestamps):
            continue
        control = [
            float(by_timestamp.loc[timestamp, "assigned_fan_duty_fraction"])
            for timestamp in timestamps
        ]
        if clean_three_hour_delta(control, level):
            eligible.append(offset)
    algorithm = rule["selection_algorithm"]
    selected = temporal_maximin_select(
        eligible,
        int(algorithm["episodes_required"]),
        midpoint_offset=24.0,
        minimum_separation_hours=int(algorithm["minimum_start_separation_hours_within_run"]),
    )
    return FanScheduleSelection(level, tuple(eligible), selected)


def schedule_from_selection(selection: FanScheduleSelection) -> ScheduleSpec:
    label = "low" if math.isclose(selection.level, 0.5) else "high"
    episodes = tuple((offset // 24, offset % 24, 3) for offset in selection.selected_start_offsets)
    return ScheduleSpec(f"b2_fan_{label}", "fan_state", selection.level, episodes)


def _plan_frame(
    scenario_id: str,
    split: str,
    window: WindowSpec,
    policy: AssignedDutyPolicy,
    configuration_hash: str,
    weather_hash: str,
    persisted_lead_in_hours: int,
    scored_hours: int,
) -> pd.DataFrame:
    rows = []
    for offset in range(-persisted_lead_in_hours, scored_hours):
        timestamp = window.score_start + timedelta(hours=offset)
        duties = policy.assigned_duties(timestamp)
        rows.append(
            {
                "scenario_id": scenario_id,
                "split": split,
                "window_id": window.window_id,
                "timestamp_start": timestamp.isoformat(sep=" ", timespec="seconds"),
                "assigned_fan_duty_fraction": duties["fan_state"],
                "configuration_hash": configuration_hash,
                "weather_hash": weather_hash,
                "plan_source": "FROZEN_VALIDATED_CONTROLLER_TRAJECTORY",
            }
        )
    return pd.DataFrame(rows).loc[:, SELECTOR_REQUIRED_COLUMNS + SELECTOR_OPTIONAL_COLUMNS]


def _minute_plan_exact(
    reference_steps: Mapping[str, Mapping[str, int]], policy: AssignedDutyPolicy
) -> bool:
    for timestamp_text, expected in reference_steps.items():
        timestamp = datetime.fromisoformat(timestamp_text)
        if policy.planned_states(timestamp) != dict(expected):
            return False
    return True


def _replay_exact(trace: SimulationResult, replay: SimulationResult) -> bool:
    if asdict(trace.initial_state) != asdict(replay.initial_state):
        return False
    if asdict(trace.final_state) != asdict(replay.final_state):
        return False
    if len(trace.rows) != len(replay.rows):
        return False
    ignored = {"simulation_id"}
    for left, right in zip(trace.rows, replay.rows, strict=True):
        for key in set(left) | set(right):
            if key in ignored:
                continue
            left_value = left.get(key)
            right_value = right.get(key)
            if isinstance(left_value, (float, int)) and isinstance(right_value, (float, int)):
                if not math.isclose(float(left_value), float(right_value), rel_tol=0.0, abs_tol=1e-12):
                    return False
            elif left_value != right_value:
                return False
    for left, right in zip(
        trace.interval_actuator_exposures,
        replay.interval_actuator_exposures,
        strict=True,
    ):
        if asdict(left) != asdict(right):
            return False
    return True


def _write_minute_plan(path: Path, reference_steps: Mapping[str, Mapping[str, int]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with gzip.open(temporary, "wt", encoding="utf-8", newline="\n") as handle:
        handle.write("timestamp,pump_state,fan_state,grow_light_state\n")
        for timestamp, states in sorted(reference_steps.items()):
            handle.write(
                f"{timestamp},{states['pump_state']},{states['fan_state']},"
                f"{states['grow_light_state']}\n"
            )
    temporary.replace(path)


def _run_metadata(
    *,
    run_id: str,
    scenario_id: str,
    window: WindowSpec,
    pair_id: str,
    control_run_id: str,
    intervention_run_id: str,
    schedule_id: str,
    role: str,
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
        "declared_intervention": "fan_state",
        "pair_role": role,
        "split": window.split,
        "configuration_hash": configuration_hash,
        "weather_hash": weather_hash,
    }


def _run_validation_payload(
    run_id: str,
    frame: pd.DataFrame,
    result: SimulationResult,
    parameters: ModelParameters,
    config: Mapping[str, Any],
) -> dict[str, Any]:
    contract = validate_contract_frame(frame)
    physics = physics_validation(
        result, parameters, int(config["scored_hours"]), config["physics_guards"]
    )
    expected_rows = int(config["persisted_lead_in_hours"]) + int(config["scored_hours"])
    lifecycle_pass = (
        len(frame) == expected_rows
        and int(frame["is_scored"].sum()) == int(config["scored_hours"])
    )
    return {
        "run_id": run_id,
        "status": (
            "PASS"
            if contract.passed and physics["status"] == "PASS" and lifecycle_pass
            else "FAIL"
        ),
        "contract_errors": list(contract.errors),
        "physics": physics,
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
        },
    }


def _persist_run(
    run_id: str,
    frame: pd.DataFrame,
    result: SimulationResult,
    validation: Mapping[str, Any],
    subdirectory: str,
) -> dict[str, str]:
    transition_path = B2_OUTPUT_ROOT / subdirectory / "transitions" / f"{run_id}.csv"
    physics_path = B2_OUTPUT_ROOT / subdirectory / "physics" / f"{run_id}.csv"
    validation_path = B2_OUTPUT_ROOT / subdirectory / "validation" / f"{run_id}.json"
    write_frame_atomic(transition_path, frame)
    write_physics_atomic(physics_path, result.rows[-len(frame) :])
    write_json_atomic(validation_path, dict(validation))
    return {
        "transition_file": transition_path.relative_to(ROOT).as_posix(),
        "transition_sha256": sha256_file(transition_path),
        "physics_file": physics_path.relative_to(ROOT).as_posix(),
        "physics_sha256": sha256_file(physics_path),
        "validation_file": validation_path.relative_to(ROOT).as_posix(),
        "validation_sha256": sha256_file(validation_path),
    }


def validate_matched_fan_pair(
    control: pd.DataFrame,
    intervention: pd.DataFrame,
    selected_offsets: Sequence[int],
    score_start: datetime,
    *,
    same_initial_state: bool,
) -> dict[str, Any]:
    failures: list[str] = []
    if len(control) != len(intervention):
        failures.append("paired row counts differ")
    if not np.array_equal(
        control["timestamp_start"].to_numpy(), intervention["timestamp_start"].to_numpy()
    ):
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
    for prefix in ("pump", "grow_light"):
        column = f"assigned_{prefix}_duty_fraction"
        if not np.array_equal(control[column].to_numpy(), intervention[column].to_numpy()):
            failures.append(f"non-fan assigned plan differs: {prefix}")
    control_fan = control["assigned_fan_duty_fraction"].to_numpy(dtype=float)
    intervention_fan = intervention["assigned_fan_duty_fraction"].to_numpy(dtype=float)
    delta = intervention_fan - control_fan
    intended = np.zeros(len(control), dtype=bool)
    starts: list[int] = []
    timestamps = pd.to_datetime(control["timestamp_start"])
    by_timestamp = {timestamp.to_pydatetime(): index for index, timestamp in enumerate(timestamps)}
    clean_count = 0
    clean_offsets: list[int] = []
    for offset in selected_offsets:
        start_timestamp = score_start + timedelta(hours=int(offset))
        if start_timestamp not in by_timestamp:
            failures.append(f"selected start absent from pair: {offset}")
            continue
        start = by_timestamp[start_timestamp]
        starts.append(start)
        intended[start : start + 3] = True
        if start + 2 < len(delta) and np.all(delta[start : start + 3] > 0.0):
            clean_count += 1
            clean_offsets.append(int(offset))
        else:
            failures.append(f"matched fan delta is not positive for all three hours: {offset}")
    if np.any(delta < 0.0):
        failures.append("fan intervention reduces assigned fan duty")
    if np.any(delta[~intended] != 0.0):
        failures.append("fan assigned plan differs outside selected events")
    if len(starts) != len(selected_offsets):
        failures.append("selected event count is incomplete")
    changed = delta > 0.0
    if not changed.any():
        failures.append("fan assigned plan never differs")
    else:
        first = int(np.flatnonzero(changed)[0])
        history_columns = list(START_OBSERVATION_COLUMNS) + list(END_OBSERVATION_COLUMNS)
        if first and not np.allclose(
            control.loc[: first - 1, history_columns].to_numpy(dtype=float),
            intervention.loc[: first - 1, history_columns].to_numpy(dtype=float),
            atol=1e-12,
            rtol=0.0,
        ):
            failures.append("state history differs before first intervention")
        if not np.allclose(
            control.loc[first, START_OBSERVATION_COLUMNS].to_numpy(dtype=float),
            intervention.loc[first, START_OBSERVATION_COLUMNS].to_numpy(dtype=float),
            atol=1e-12,
            rtol=0.0,
        ):
            failures.append("first intervention changes the pre-action state boundary")
    if not same_initial_state:
        failures.append("simulation initial states differ")
    return {
        "status": "PASS" if not failures else "FAIL",
        "failures": failures,
        "same_initial_state": same_initial_state,
        "same_history_before_first_intervention": not any(
            "history" in failure or "pre-action" in failure for failure in failures
        ),
        "assigned_pump_plan_identical": not any("pump" in failure for failure in failures),
        "assigned_grow_light_plan_identical": not any(
            "grow_light" in failure for failure in failures
        ),
        "raw_fan_3h_event_count": len(selected_offsets),
        "matched_delta_fan_clean_3h_event_count": clean_count,
        "raw_event_offsets": [int(value) for value in selected_offsets],
        "matched_clean_event_offsets": clean_offsets,
        "changed_plan_rows": int(changed.sum()),
        "first_changed_row": int(np.flatnonzero(changed)[0]) if changed.any() else None,
    }


def count_unique_support_events(
    pair_records: Sequence[Mapping[str, Any]],
) -> dict[str, dict[str, int]]:
    raw: dict[str, set[tuple[str, int]]] = {"TRAIN": set(), "VALIDATION": set()}
    matched: dict[str, set[tuple[str, int]]] = {"TRAIN": set(), "VALIDATION": set()}
    for record in pair_records:
        split = str(record["split"])
        if split not in raw:
            raise TargetedInterventionError(f"Unknown support split: {split}")
        pair_id = str(record["pair_id"])
        raw_offsets = record["raw_event_offsets"]
        matched_offsets = record["matched_clean_event_offsets"]
        if isinstance(raw_offsets, str):
            raw_offsets = json.loads(raw_offsets)
        if isinstance(matched_offsets, str):
            matched_offsets = json.loads(matched_offsets)
        raw[split].update((pair_id, int(offset)) for offset in raw_offsets)
        matched[split].update((pair_id, int(offset)) for offset in matched_offsets)
    return {
        split: {
            "raw_fan_3h": len(raw[split]),
            "matched_delta_fan_clean_3h": len(matched[split]),
        }
        for split in ("TRAIN", "VALIDATION")
    }


def paired_state_overlap(pair_frames: Sequence[tuple[pd.DataFrame, pd.DataFrame]]) -> dict[str, Any]:
    rows: list[pd.DataFrame] = []
    for control, intervention in pair_frames:
        control_scored = control.loc[control["is_scored"] == 1].copy()
        intervention_scored = intervention.loc[intervention["is_scored"] == 1].copy()
        delta = (
            intervention_scored["assigned_fan_duty_fraction"].to_numpy(dtype=float)
            - control_scored["assigned_fan_duty_fraction"].to_numpy(dtype=float)
        )
        control_scored["_treated"] = False
        intervention_scored["_treated"] = delta > 0.0
        rows.extend((control_scored, intervention_scored))
    context = pd.concat(rows, ignore_index=True)
    context = context.assign(
        _air_bin=np.floor(context["air_temperature_start"] / 5.0),
        _rh_bin=np.floor(context["air_humidity_start"] / 10.0),
        _soil_bin=np.floor(context["soil_temperature_start"] / 5.0),
        _moisture_bin=np.floor(context["soil_moisture_start"] / 0.05),
        _light_bin=(context["light_lux_start"] > 1.0).astype(int),
    )
    keys = [
        "split",
        "time_stratum",
        "_air_bin",
        "_rh_bin",
        "_soil_bin",
        "_moisture_bin",
        "_light_bin",
    ]
    per_split: dict[str, Any] = {}
    for split, subset in context.groupby("split"):
        grouped = subset.groupby(keys[1:], dropna=False)["_treated"].agg(["any", "all", "size"])
        shared = grouped.loc[grouped["any"] & ~grouped["all"]]
        sample_fraction = float(shared["size"].sum() / grouped["size"].sum()) if len(grouped) else 0.0
        per_split[str(split)] = {
            "occupied_overlap_fraction": float(len(shared) / len(grouped)) if len(grouped) else 0.0,
            "sample_weighted_overlap_fraction": sample_fraction,
            "status": "PASS" if sample_fraction >= 0.20 else "FAIL",
        }
    return {
        "status": "PASS" if all(value["status"] == "PASS" for value in per_split.values()) else "FAIL",
        "minimum_sample_weighted_overlap": 0.20,
        "per_split": per_split,
        "role": "POST_SIMULATION_VALIDATION_ONLY_NOT_TIMESTAMP_SELECTION",
    }


def _legacy_full_unchanged() -> bool:
    snapshot = json.loads(PRECHANGE_PATH.read_text(encoding="utf-8"))
    for item in snapshot["legacy_full_artifacts"]["files"]:
        path = ROOT / item["path"]
        if not path.is_file() or path.stat().st_size != item["size"] or sha256_file(path) != item["sha256"]:
            return False
    return True


def _base_readiness(
    design: Mapping[str, Any],
    control_summary: Mapping[str, Any],
    feasibility: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "milestone": "07C-B2",
        "support_gate_provenance": design["support_gate_provenance"]["classification"],
        "support_threshold_value": 96,
        "support_threshold_predeclared": True,
        "support_threshold_review_required": False,
        "fan_rule_version": design["rule_version"],
        "fan_rule_hash": design["rule_hash"],
        "fan_min_delta_definition": design["locked_rule"]["fan_min_delta_definition"],
        "control_sweep_run_count": control_summary.get("run_count", 0),
        "control_sweep_physics_pass": control_summary.get("physics_pass", 0),
        "control_sweep_physics_fail": control_summary.get("physics_fail", 0),
        "eligible_clean_3h_count": feasibility.get("eligible_clean_3h_count", {}),
        "theoretical_clean_3h_capacity": feasibility.get("theoretical_clean_3h_capacity", {}),
        "pilot_run_count": 0,
        "pilot_pair_count": 0,
        "raw_fan_3h_support": {},
        "matched_delta_fan_clean_3h_support": {},
        "train_support": "NOT_EXECUTED",
        "validation_support": "NOT_EXECUTED",
        "pair_validation": "NOT_EXECUTED",
        "physics_validation": "NOT_EXECUTED",
        "heldout_loaded": False,
        "year_2025_used": False,
        "scientific_rule_changed_after_pilot": False,
        "full_generation_executed": False,
        "dataset_generated": False,
        "ready_release": False,
        "dataset_status": "MORE_TARGETED_DATA_REQUIRED",
    }


def run_b2() -> dict[str, Any]:
    config = load_config()
    design = load_design()
    activation = json.loads(ACTIVATION_PATH.read_text(encoding="utf-8"))
    if activation.get("status") != "ACTIVE_LOCKED_07C_B2":
        raise TargetedInterventionError("Approved membership activation is not locked")
    if sha256_file(CONFIG_PATH) != design["activated_config_hash"]:
        raise TargetedInterventionError("Active configuration changed after fan predeclaration")
    history_before = snapshot_immutable_history()
    if not _legacy_full_unchanged():
        raise TargetedInterventionError("Legacy full artifacts changed before B2 simulation")

    B2_ARTIFACT_ROOT.mkdir(parents=True, exist_ok=True)
    B2_OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    sim_hash = simulator_hash()
    manifest_rows = read_v2_manifest()
    manifest_by_id = {row["parameter_set_id"]: row for row in manifest_rows}
    windows_by_id = {window.window_id: window for window in parse_windows(config)}
    rule = design["locked_rule"]
    control_scope = rule["control_sweep"]
    pilot_scope = rule["pilot_scope"]
    pilot_context_keys = {
        (scenario_id, window_id)
        for split in ("TRAIN", "VALIDATION")
        for scenario_id in pilot_scope["scenario_ids_by_split"][split]
        for window_id in pilot_scope["window_ids_by_split"][split]
    }
    total_hours = int(config["physics_warmup_hours"]) + int(config["scored_hours"])
    weather_cache: dict[str, tuple[list[WeatherForcing], dict[str, Any], str]] = {}
    for split in ("TRAIN", "VALIDATION"):
        for window_id in control_scope["window_ids_by_split"][split]:
            window = windows_by_id[window_id]
            weather, quality = load_and_validate_weather_window(
                WEATHER_PATH, window.simulation_start, total_hours // 24
            )
            if any(datetime.fromisoformat(item.timestamp).year == 2025 for item in weather):
                raise TargetedInterventionError("Year 2025 entered the B2 weather slice")
            weather_cache[window_id] = (weather, quality, forcing_hash(weather))

    control_records: list[dict[str, Any]] = []
    feasibility_records: list[dict[str, Any]] = []
    pilot_controls: dict[tuple[str, str], ControlContext] = {}
    control_counter = 0
    for split in ("TRAIN", "VALIDATION"):
        for scenario_id in control_scope["scenario_ids_by_split"][split]:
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
            for window_id in control_scope["window_ids_by_split"][split]:
                window = windows_by_id[window_id]
                run_id = f"b2_control_{control_counter:03d}"
                trace_id = f"b2_trace_{control_counter:03d}"
                control_counter += 1
                weather, quality, weather_hash = weather_cache[window_id]
                try:
                    trace_policy = ControllerTracePolicy()
                    trace_parameters = replace(
                        parameters,
                        simulation=replace(parameters.simulation, simulation_id=trace_id),
                    )
                    trace_result = run_simulation(
                        weather,
                        trace_parameters,
                        internal_timestep_s=int(config["internal_dt_seconds"]),
                        weather_quality=quality,
                        control_policy=trace_policy,
                        collect_interval_exposure=True,
                    )
                    reference_steps = trace_policy.steps
                    replay_policy = AssignedDutyPolicy(
                        config, window.score_start, None, parameters, reference_steps
                    )
                    replay_parameters = replace(
                        parameters,
                        simulation=replace(parameters.simulation, simulation_id=run_id),
                    )
                    replay_result = run_simulation(
                        weather,
                        replay_parameters,
                        internal_timestep_s=int(config["internal_dt_seconds"]),
                        weather_quality=quality,
                        control_policy=replay_policy,
                        collect_interval_exposure=True,
                    )
                    minute_exact = _minute_plan_exact(reference_steps, replay_policy)
                    trajectory_exact = _replay_exact(trace_result, replay_result)
                    persisted_start = window.score_start - timedelta(
                        hours=int(config["persisted_lead_in_hours"])
                    )
                    metadata = _run_metadata(
                        run_id=run_id,
                        scenario_id=scenario_id,
                        window=window,
                        pair_id=f"b2_shared_control_{scenario_id}_{window_id}",
                        control_run_id=run_id,
                        intervention_run_id="SHARED_BY_LOCKED_LOW_HIGH_PAIRS",
                        schedule_id="frozen_control",
                        role="CONTROL",
                        configuration_hash=configuration_hash,
                        weather_hash=weather_hash,
                    )
                    frame = cast_contract_dtypes(
                        pd.DataFrame(
                            transition_rows(
                                replay_result,
                                weather,
                                replay_policy,
                                replay_parameters,
                                metadata,
                                persisted_start,
                                window.score_start,
                                sim_hash,
                            )
                        ).loc[:, REQUIRED_COLUMNS]
                    )
                    validation = _run_validation_payload(
                        run_id, frame, replay_result, replay_parameters, config
                    )
                    if not minute_exact or not trajectory_exact:
                        validation["status"] = "FAIL"
                        validation.setdefault("failures", []).append(
                            "frozen minute-level plan did not exactly reproduce controller baseline"
                        )
                    validation["frozen_minute_plan_exact"] = minute_exact
                    validation["frozen_replay_trajectory_exact"] = trajectory_exact
                    paths = _persist_run(run_id, frame, replay_result, validation, "control_sweep")
                    plan = _plan_frame(
                        scenario_id,
                        split,
                        window,
                        replay_policy,
                        configuration_hash,
                        weather_hash,
                        int(config["persisted_lead_in_hours"]),
                        int(config["scored_hours"]),
                    )
                    plan_path = (
                        B2_OUTPUT_ROOT
                        / "assigned_reference_plans"
                        / f"{scenario_id}__{window_id}.csv"
                    )
                    minute_path = (
                        B2_OUTPUT_ROOT
                        / "assigned_reference_plans"
                        / f"{scenario_id}__{window_id}__minute.csv.gz"
                    )
                    write_frame_atomic(plan_path, plan)
                    _write_minute_plan(minute_path, reference_steps)
                    scored_plan = plan.loc[
                        pd.to_datetime(plan["timestamp_start"]) >= window.score_start
                    ].reset_index(drop=True)
                    selections: dict[str, FanScheduleSelection] = {}
                    for level in rule["fan_intervention_levels"]:
                        selection = select_fan_schedule(scored_plan, window.score_start, float(level), design)
                        selections[f"{float(level):g}"] = selection
                        feasibility_records.append(
                            {
                                "scenario_id": scenario_id,
                                "split": split,
                                "window_id": window_id,
                                "fan_level": float(level),
                                "eligible_start_count": len(selection.eligible_start_offsets),
                                "eligible_start_offsets": list(selection.eligible_start_offsets),
                                "selected_start_offsets": list(selection.selected_start_offsets),
                                "raw_fan_3h_slots": int(rule["existing_episode_slots_per_fan_pair"]),
                                "theoretical_matched_clean_3h_capacity": len(selection.selected_start_offsets),
                                "status": "PASS",
                            }
                        )
                    record = {
                        "run_id": run_id,
                        "scenario_id": scenario_id,
                        "window_id": window_id,
                        "split": split,
                        "status": validation["status"],
                        "frozen_minute_plan_exact": minute_exact,
                        "frozen_replay_trajectory_exact": trajectory_exact,
                        "rows": len(frame),
                        "scored_rows": int(frame["is_scored"].sum()),
                        "runtime_seconds": replay_result.runtime_seconds,
                        "controller_trace_runtime_seconds": trace_result.runtime_seconds,
                        "assigned_reference_plan_file": plan_path.relative_to(ROOT).as_posix(),
                        "assigned_reference_plan_sha256": sha256_file(plan_path),
                        "assigned_reference_minute_plan_file": minute_path.relative_to(ROOT).as_posix(),
                        "assigned_reference_minute_plan_sha256": sha256_file(minute_path),
                        **paths,
                    }
                    control_records.append(record)
                    key = (scenario_id, window_id)
                    if key in pilot_context_keys:
                        pilot_controls[key] = ControlContext(
                            scenario_id,
                            split,
                            window,
                            replay_parameters,
                            configuration_hash,
                            weather,
                            quality,
                            weather_hash,
                            reference_steps,
                            replay_result,
                            replay_policy,
                            frame,
                            validation,
                            record,
                            scored_plan,
                        )
                except Exception as exc:  # preserve all context-level evidence
                    control_records.append(
                        {
                            "run_id": run_id,
                            "scenario_id": scenario_id,
                            "window_id": window_id,
                            "split": split,
                            "status": "FAIL",
                            "failure_class": "CONTROL_SWEEP_EXCEPTION",
                            "failure": f"{type(exc).__name__}: {exc}",
                        }
                    )
                    for level in rule["fan_intervention_levels"]:
                        feasibility_records.append(
                            {
                                "scenario_id": scenario_id,
                                "split": split,
                                "window_id": window_id,
                                "fan_level": float(level),
                                "eligible_start_count": 0,
                                "eligible_start_offsets": [],
                                "selected_start_offsets": [],
                                "raw_fan_3h_slots": int(rule["existing_episode_slots_per_fan_pair"]),
                                "theoretical_matched_clean_3h_capacity": 0,
                                "status": "FAIL",
                                "failure": f"{type(exc).__name__}: {exc}",
                            }
                        )

    write_frame_atomic(B2_ARTIFACT_ROOT / "control_sweep_run_manifest.csv", pd.DataFrame(control_records))
    physics_pass = sum(record["status"] == "PASS" for record in control_records)
    control_summary = {
        "status": "PASS" if physics_pass == int(control_scope["expected_context_count"]) else "FAIL",
        "expected_context_count": int(control_scope["expected_context_count"]),
        "run_count": len(control_records),
        "controller_trace_generation_count": len(control_records),
        "frozen_replay_validation_count": len(control_records),
        "physics_pass": physics_pass,
        "physics_fail": len(control_records) - physics_pass,
        "all_frozen_minute_plans_exact": all(
            bool(record.get("frozen_minute_plan_exact")) for record in control_records
        ),
        "all_frozen_replay_trajectories_exact": all(
            bool(record.get("frozen_replay_trajectory_exact")) for record in control_records
        ),
        "includes_historical_preflight_exclusions": all(
            any(record["scenario_id"] == scenario for record in control_records)
            for scenario in ("pa1_full_002", "pa1_full_003", "pa1_full_004")
        ),
        "physics_warmup_hours": int(config["physics_warmup_hours"]),
        "discarded_warmup_hours": int(config["physics_warmup_hours"])
        - int(config["persisted_lead_in_hours"]),
        "persisted_lead_in_hours": int(config["persisted_lead_in_hours"]),
        "scored_hours": int(config["scored_hours"]),
        "maximum_model_lookback_hours": int(config["maximum_model_lookback_hours"]),
        "simulator_state_reset_at_persistence_boundary": False,
        "heldout_loaded": False,
        "year_2025_used": False,
        "records": control_records,
    }
    write_json_atomic(B2_ARTIFACT_ROOT / "control_sweep_summary.json", control_summary)

    feasibility_by_split: dict[str, Any] = {}
    for split in ("TRAIN", "VALIDATION"):
        records = [record for record in feasibility_records if record["split"] == split]
        raw = sum(int(record["raw_fan_3h_slots"]) for record in records)
        capacity = sum(int(record["theoretical_matched_clean_3h_capacity"]) for record in records)
        eligible = sum(int(record["eligible_start_count"]) for record in records)
        feasibility_by_split[split] = {
            "raw_fan_3h_slots": raw,
            "eligible_candidate_start_count": eligible,
            "theoretical_matched_clean_3h_capacity": capacity,
            "required": 96,
            "status": "PASS" if capacity >= 96 else "FAIL",
        }
    feasibility = {
        "status": "PASS" if all(value["status"] == "PASS" for value in feasibility_by_split.values()) else "FAIL",
        "selector_rule_version": design["rule_version"],
        "selector_rule_hash": design["rule_hash"],
        "selector_input_columns_used": list(SELECTOR_REQUIRED_COLUMNS + SELECTOR_OPTIONAL_COLUMNS),
        "forbidden_outcome_fields_used": [],
        "eligible_clean_3h_count": {
            split: value["eligible_candidate_start_count"]
            for split, value in feasibility_by_split.items()
        },
        "theoretical_clean_3h_capacity": {
            split: value["theoretical_matched_clean_3h_capacity"]
            for split, value in feasibility_by_split.items()
        },
        "per_split": feasibility_by_split,
        "records": feasibility_records,
        "intervention_simulation_used_for_feasibility": False,
        "sensor_or_physics_outcome_used_for_timestamp_selection": False,
    }
    write_json_atomic(B2_ARTIFACT_ROOT / "fan_control_plan_feasibility.json", feasibility)

    readiness = _base_readiness(design, control_summary, feasibility)
    if control_summary["status"] != "PASS":
        readiness.update(
            {
                "status": "APPROVED_DESIGN_POINT_PHYSICS_REVIEW_REQUIRED",
                "pilot_executed": False,
                "full_regeneration_authorized": False,
                "remaining_blocker": "CONTROL_SWEEP_PHYSICS_FAILURE",
            }
        )
        write_json_atomic(B2_ARTIFACT_ROOT / "validation_summary.json", readiness)
        write_json_atomic(B2_ARTIFACT_ROOT / "b2_readiness_summary.json", readiness)
        assert_history_unchanged(history_before)
        return readiness
    if feasibility["status"] != "PASS":
        readiness.update(
            {
                "status": "FAN_DESIGN_CAPACITY_INSUFFICIENT",
                "pilot_executed": False,
                "full_regeneration_authorized": False,
                "remaining_blocker": "FAN_SUPPORT_CAPACITY_FAILURE",
            }
        )
        write_json_atomic(B2_ARTIFACT_ROOT / "validation_summary.json", readiness)
        write_json_atomic(B2_ARTIFACT_ROOT / "b2_readiness_summary.json", readiness)
        assert_history_unchanged(history_before)
        return readiness

    selection_by_key_level = {
        (record["scenario_id"], record["window_id"], float(record["fan_level"])): tuple(
            int(value) for value in record["selected_start_offsets"]
        )
        for record in feasibility_records
        if record["status"] == "PASS"
    }
    pilot_run_records: list[dict[str, Any]] = []
    pair_records: list[dict[str, Any]] = []
    all_frames: list[pd.DataFrame] = []
    pair_frames: list[tuple[pd.DataFrame, pd.DataFrame]] = []
    for context in pilot_controls.values():
        pilot_run_records.append(
            {
                **context.run_record,
                "role": "CONTROL",
                "pair_ids": "SHARED_BY_TWO_LOCKED_LEVEL_PAIRS",
            }
        )
        all_frames.append(context.frame)
    pair_counter = 0
    intervention_counter = 0
    for split in ("TRAIN", "VALIDATION"):
        for scenario_id in pilot_scope["scenario_ids_by_split"][split]:
            for window_id in pilot_scope["window_ids_by_split"][split]:
                context = pilot_controls[(scenario_id, window_id)]
                for level in rule["fan_intervention_levels"]:
                    pair_id = f"b2_fan_pair_{pair_counter:03d}"
                    intervention_id = f"b2_fan_intervention_{intervention_counter:03d}"
                    pair_counter += 1
                    intervention_counter += 1
                    offsets = selection_by_key_level[(scenario_id, window_id, float(level))]
                    selection = FanScheduleSelection(float(level), tuple(), offsets)
                    schedule = schedule_from_selection(selection)
                    policy = AssignedDutyPolicy(
                        config,
                        context.window.score_start,
                        schedule,
                        context.parameters,
                        context.reference_steps,
                    )
                    parameters = replace(
                        context.parameters,
                        simulation=replace(
                            context.parameters.simulation, simulation_id=intervention_id
                        ),
                    )
                    result = run_simulation(
                        context.weather,
                        parameters,
                        internal_timestep_s=int(config["internal_dt_seconds"]),
                        weather_quality=context.weather_quality,
                        control_policy=policy,
                        collect_interval_exposure=True,
                    )
                    metadata = _run_metadata(
                        run_id=intervention_id,
                        scenario_id=scenario_id,
                        window=context.window,
                        pair_id=pair_id,
                        control_run_id=context.run_record["run_id"],
                        intervention_run_id=intervention_id,
                        schedule_id=schedule.schedule_id,
                        role="INTERVENTION",
                        configuration_hash=context.configuration_hash,
                        weather_hash=context.weather_hash,
                    )
                    persisted_start = context.window.score_start - timedelta(
                        hours=int(config["persisted_lead_in_hours"])
                    )
                    frame = cast_contract_dtypes(
                        pd.DataFrame(
                            transition_rows(
                                result,
                                context.weather,
                                policy,
                                parameters,
                                metadata,
                                persisted_start,
                                context.window.score_start,
                                sim_hash,
                            )
                        ).loc[:, REQUIRED_COLUMNS]
                    )
                    validation = _run_validation_payload(
                        intervention_id, frame, result, parameters, config
                    )
                    paths = _persist_run(
                        intervention_id, frame, result, validation, "pilot_interventions"
                    )
                    pilot_run_records.append(
                        {
                            "run_id": intervention_id,
                            "role": "INTERVENTION",
                            "pair_ids": pair_id,
                            "scenario_id": scenario_id,
                            "window_id": window_id,
                            "split": split,
                            "fan_level": float(level),
                            "selected_start_offsets": json.dumps(list(offsets)),
                            "rows": len(frame),
                            "scored_rows": int(frame["is_scored"].sum()),
                            "status": validation["status"],
                            "runtime_seconds": result.runtime_seconds,
                            **paths,
                        }
                    )
                    pair = validate_matched_fan_pair(
                        context.frame,
                        frame,
                        offsets,
                        context.window.score_start,
                        same_initial_state=(
                            asdict(context.result.initial_state) == asdict(result.initial_state)
                        ),
                    )
                    pair.update(
                        {
                            "pair_id": pair_id,
                            "control_run_id": context.run_record["run_id"],
                            "intervention_run_id": intervention_id,
                            "scenario_id": scenario_id,
                            "window_id": window_id,
                            "split": split,
                            "fan_level": float(level),
                            "schedule_id": schedule.schedule_id,
                            "selected_start_offsets": json.dumps(list(offsets)),
                            "failures": json.dumps(pair["failures"]),
                        }
                    )
                    pair_records.append(pair)
                    pair_frames.append((context.frame, frame))
                    all_frames.append(frame)

    write_frame_atomic(B2_ARTIFACT_ROOT / "pilot_run_manifest.csv", pd.DataFrame(pilot_run_records))
    write_frame_atomic(B2_ARTIFACT_ROOT / "pilot_pair_manifest.csv", pd.DataFrame(pair_records))
    combined = cast_contract_dtypes(pd.concat(all_frames, ignore_index=True).loc[:, REQUIRED_COLUMNS])
    contract = validate_contract_frame(combined)
    temporal = temporal_chain_validation(combined)
    overlap = paired_state_overlap(pair_frames)
    unique_support = count_unique_support_events(pair_records)
    raw_by_split = {
        split: unique_support[split]["raw_fan_3h"]
        for split in ("TRAIN", "VALIDATION")
    }
    matched_by_split = {
        split: unique_support[split]["matched_delta_fan_clean_3h"]
        for split in ("TRAIN", "VALIDATION")
    }
    expected_pilot_events = 4 * 1 * 2 * 4
    support_per_split = {
        split: {
            "raw_fan_3h": raw_by_split[split],
            "matched_delta_fan_clean_3h": matched_by_split[split],
            "expected_in_bounded_pilot": expected_pilot_events,
            "full_design_theoretical_capacity": feasibility["theoretical_clean_3h_capacity"][split],
            "full_design_required": 96,
            "status": (
                "PASS"
                if raw_by_split[split] == matched_by_split[split] == expected_pilot_events
                and feasibility["theoretical_clean_3h_capacity"][split] >= 96
                else "FAIL"
            ),
        }
        for split in ("TRAIN", "VALIDATION")
    }
    support_summary = {
        "status": "PASS" if all(value["status"] == "PASS" for value in support_per_split.values()) else "FAIL",
        "primary_metric": "MATCHED_DELTA_FAN_CLEAN_3H",
        "descriptive_metric": "RAW_FAN_3H",
        "fan_min_delta_definition": rule["fan_min_delta_definition"],
        "count_unit": "UNIQUE_PAIR_ID_AND_EVENT_START_TIMESTAMP",
        "duplicate_control_inflation": False,
        "assigned_action_used": True,
        "realized_future_exposure_used": False,
        "per_split": support_per_split,
        "overlap": overlap,
    }
    write_json_atomic(B2_ARTIFACT_ROOT / "fan_support_summary.json", support_summary)

    run_status = all(record["status"] == "PASS" for record in pilot_run_records)
    pair_status = all(record["status"] == "PASS" for record in pair_records)
    no_2025 = not combined["timestamp_start"].str.startswith("2025").any()
    legacy_unchanged = _legacy_full_unchanged()
    validation_summary = {
        "status": "PASS"
        if all(
            (
                contract.passed,
                temporal["status"] == "PASS",
                support_summary["status"] == "PASS",
                overlap["status"] == "PASS",
                run_status,
                pair_status,
                no_2025,
                legacy_unchanged,
            )
        )
        else "FAIL",
        "contract_status": "PASS" if contract.passed else "FAIL",
        "contract_errors": list(contract.errors),
        "temporal_contract": temporal,
        "support": support_summary,
        "overlap": overlap,
        "run_physics_validation": "PASS" if run_status else "FAIL",
        "pair_validation": "PASS" if pair_status else "FAIL",
        "pair_count": len(pair_records),
        "run_count": len(pilot_run_records),
        "rows": len(combined),
        "scored_rows": int(combined["is_scored"].sum()),
        "heldout_loaded": False,
        "year_2025_used": not no_2025,
        "legacy_full_artifacts_unchanged": legacy_unchanged,
        "full_generation_executed": False,
        "dataset_generated": False,
    }
    write_json_atomic(B2_ARTIFACT_ROOT / "validation_summary.json", validation_summary)
    readiness.update(
        {
            "status": "B2_PILOT_PASS" if validation_summary["status"] == "PASS" else "B2_PILOT_FAIL",
            "pilot_executed": True,
            "pilot_attempt_count": 1,
            "pilot_run_count": len(pilot_run_records),
            "pilot_pair_count": len(pair_records),
            "raw_fan_3h_support": raw_by_split,
            "matched_delta_fan_clean_3h_support": matched_by_split,
            "train_support": support_per_split["TRAIN"]["status"],
            "validation_support": support_per_split["VALIDATION"]["status"],
            "pair_validation": "PASS" if pair_status else "FAIL",
            "physics_validation": "PASS" if run_status else "FAIL",
            "temporal_contract": temporal["status"],
            "overlap": overlap["status"],
            "full_regeneration_authorized": validation_summary["status"] == "PASS",
            "remaining_blocker": (
                "CONTROLLED_FULL_REGENERATION_NOT_YET_EXECUTED"
                if validation_summary["status"] == "PASS"
                else "BOUNDED_FAN_PILOT_VALIDATION_FAILURE"
            ),
        }
    )
    write_json_atomic(B2_ARTIFACT_ROOT / "b2_readiness_summary.json", readiness)
    assert_history_unchanged(history_before)
    if not _legacy_full_unchanged():
        raise TargetedInterventionError("Legacy full artifacts changed during B2")
    return readiness


def cli() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--run", action="store_true")
    group.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    design = load_design()
    if args.dry_run:
        payload = {
            "status": "PASS",
            "rule_version": design["rule_version"],
            "rule_hash": design["rule_hash"],
            "control_context_count": design["locked_rule"]["control_sweep"]["expected_context_count"],
            "pilot_context_count": design["locked_rule"]["pilot_scope"]["expected_context_count"],
            "full_generation_executed": False,
        }
    else:
        payload = run_b2()
    print(json.dumps(payload, indent=2, default=str, ensure_ascii=False))
    return 0 if payload["status"] in {"PASS", "B2_PILOT_PASS"} else 2


if __name__ == "__main__":
    raise SystemExit(cli())
