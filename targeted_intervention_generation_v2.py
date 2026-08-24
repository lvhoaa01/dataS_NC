"""Generate the bounded action-conditioned transition corpus V2.

This module orchestrates the validated simulator. It does not duplicate or
modify E0-E10.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
import hashlib
import json
import math
from pathlib import Path
import shutil
import time
from typing import Any, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd
import yaml

from action_conditioned_data_contract_v2 import (
    ASSIGNED_PLAN_COLUMNS,
    CONTRACT_VERSION,
    END_OBSERVATION_COLUMNS,
    INTERVAL_SECONDS,
    OBSERVATION_MODE,
    REQUIRED_COLUMNS,
    START_OBSERVATION_COLUMNS,
    cast_contract_dtypes,
    validate_contract_frame,
)
from physics.atmosphere import relative_humidity_from_state
from physics.config import ModelParameters
from physics.greenhouse import ActuatorState, GreenhouseState, WeatherForcing
from physics.radiation import indoor_illuminance_lux
from physics.simulator import (
    SimulationResult,
    actuator_schedule,
    interpolate_weather,
    load_and_validate_weather_window,
    run_simulation,
)
from physics.validation import conservation_audit, run_causal_tests, validate_output_ranges
from targeted_intervention_generation import (
    TargetedInterventionError,
    canonical_hash,
    forcing_hash,
    load_verified_parameters,
    read_v2_manifest,
    sha256_file,
    verify_notebook05_full_evidence,
    write_json_atomic,
)


ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "targeted_intervention_v2.yaml"
WEATHER_PATH = ROOT / "nha_trang_weather_2018_2025.csv"
V2_MANIFEST_PATH = ROOT / "final_approved_parameter_sets_v2.csv"
AUDIT_MANIFEST_PATH = ROOT / "artifacts" / "actuator_identifiability_audit" / "actuator_audit_manifest.json"
OUTPUT_ROOT = ROOT / "outputs" / "targeted_intervention_v2"
ARTIFACT_ROOT = ROOT / "artifacts" / "targeted_intervention_v2"
RELEASE_ROOT = ROOT / "dataset_release" / "targeted_intervention_v2"

ACTUATORS = ("pump_state", "fan_state", "grow_light_state")
M07B_PHYSICS_WARMUP_HOURS = 21 * 24
M07B_PERSISTED_LEAD_IN_HOURS = 72
M07B_MAXIMUM_MODEL_LOOKBACK_HOURS = 24
ACTUATOR_PREFIX = {
    "pump_state": "pump",
    "fan_state": "fan",
    "grow_light_state": "grow_light",
}

IMMUTABLE_FILES = (
    ROOT / "ML_DATA_CONTRACT.md",
    ROOT / "final_approved_parameter_sets_v2.csv",
    ROOT / "final_approved_parameter_sets_v2.yaml",
    ROOT / "full_dataset_index.csv",
    ROOT / "targeted_intervention_v1.yaml",
    ROOT / "targeted_intervention_v1_final.yaml",
    ROOT / "TARGETED_INTERVENTION_FINAL_REPORT.md",
    ROOT / "MULTIHORIZON_OPERATIONAL_VALIDATION_REPORT.md",
    ROOT / "notebooks" / "06_targeted_actuator_intervention_dataset_EXECUTED.ipynb",
    ROOT / "notebooks" / "07_multihorizon_operational_forecasting_v1.ipynb",
)
IMMUTABLE_DIRECTORIES = (
    ROOT / "outputs" / "targeted_intervention_v1",
    ROOT / "artifacts" / "multihorizon_operational_v1",
)


@dataclass(frozen=True)
class WindowSpec:
    window_id: str
    split: str
    simulation_start: datetime
    score_start: datetime


@dataclass(frozen=True)
class ScheduleSpec:
    schedule_id: str
    actuator: str
    duty_fraction: float
    episodes: tuple[tuple[int, int, int], ...]

    def active(self, timestamp: datetime, score_start: datetime) -> bool:
        return any(
            score_start + timedelta(days=day, hours=hour)
            <= timestamp
            < score_start + timedelta(days=day, hours=hour + duration)
            for day, hour, duration in self.episodes
        )


class AssignedDutyPolicy:
    """Execute explicit hourly plans without state-dependent overrides."""

    def __init__(
        self,
        config: Mapping[str, Any],
        score_start: datetime,
        schedule: ScheduleSpec | None,
        parameters: ModelParameters,
        reference_steps: Mapping[str, Mapping[str, int]] | None = None,
    ) -> None:
        self.config = config
        self.score_start = score_start
        self.schedule = schedule
        self.parameters = parameters
        self.reference_steps = reference_steps or {}

    def planned_states(self, timestamp: datetime) -> dict[str, int]:
        minute_key = timestamp.replace(second=0, microsecond=0).isoformat(
            sep=" ", timespec="seconds"
        )
        if minute_key in self.reference_steps:
            states = dict(self.reference_steps[minute_key])
            if self.schedule is not None and self.schedule.active(
                timestamp, self.score_start
            ):
                elapsed = timestamp.minute * 60 + timestamp.second
                if elapsed < round(self.schedule.duty_fraction * INTERVAL_SECONDS):
                    states[self.schedule.actuator] = 1
            return states
        duties = self._fallback_duties(timestamp)
        elapsed = timestamp.minute * 60 + timestamp.second
        return {
            actuator: int(elapsed < round(duty * INTERVAL_SECONDS))
            for actuator, duty in duties.items()
        }

    def assigned_duties(self, timestamp: datetime) -> dict[str, float]:
        hour_start = timestamp.replace(minute=0, second=0, microsecond=0)
        if self.reference_steps:
            return {
                actuator: sum(
                    self.planned_states(hour_start + timedelta(minutes=minute))[
                        actuator
                    ]
                    for minute in range(60)
                )
                / 60.0
                for actuator in ACTUATORS
            }
        return self._fallback_duties(timestamp)

    def _fallback_duties(self, timestamp: datetime) -> dict[str, float]:
        hour = timestamp.hour
        reference = self.config["reference_plan"]
        pump = 0.0
        for pulse in reference["pump"]["daily_pulses"]:
            if hour == int(pulse["hour"]):
                pump = float(pulse["duty_fraction"])
        fan = 0.0
        for block in reference["fan"]["daily_blocks"]:
            if int(block["start_hour"]) <= hour < int(block["end_hour"]):
                fan = float(block["duty_fraction"])
        grow = float(reference["grow_light"]["duty_fraction"])
        duties = {
            "pump_state": pump,
            "fan_state": fan,
            "grow_light_state": grow,
        }
        if self.schedule is not None and self.schedule.active(timestamp, self.score_start):
            duties[self.schedule.actuator] = max(
                duties[self.schedule.actuator], self.schedule.duty_fraction
            )
        return duties

    def __call__(
        self,
        timestamp: datetime,
        state: GreenhouseState,
        weather: WeatherForcing,
        parameters: ModelParameters,
    ) -> ActuatorState:
        del state, weather, parameters
        states = self.planned_states(timestamp)
        return ActuatorState(
            pump_state=states["pump_state"],
            fan_state=states["fan_state"],
            grow_light_state=states["grow_light_state"],
            vent_state=self.parameters.controls.vent_state,
        )


class ControllerTracePolicy:
    """Record the validated controller's exact minute-level action sequence."""

    def __init__(self) -> None:
        self.steps: dict[str, dict[str, int]] = {}

    def __call__(
        self,
        timestamp: datetime,
        state: GreenhouseState,
        weather: WeatherForcing,
        parameters: ModelParameters,
    ) -> ActuatorState:
        controls = actuator_schedule(timestamp, state, weather, parameters)
        key = timestamp.replace(second=0, microsecond=0).isoformat(
            sep=" ", timespec="seconds"
        )
        self.steps[key] = {
            "pump_state": controls.pump_state,
            "fan_state": controls.fan_state,
            "grow_light_state": controls.grow_light_state,
        }
        return controls


def load_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise TargetedInterventionError("V2 configuration must be a mapping")
    if payload.get("contract_version") != CONTRACT_VERSION:
        raise TargetedInterventionError("V2 contract/config version mismatch")
    if int(payload["physics_warmup_hours"]) != M07B_PHYSICS_WARMUP_HOURS:
        raise TargetedInterventionError(
            "Milestone 07B requires the uniform 504-hour physics warm-up"
        )
    if int(payload["persisted_lead_in_hours"]) != M07B_PERSISTED_LEAD_IN_HOURS:
        raise TargetedInterventionError(
            "Milestone 07B requires the causally contiguous 72-hour persisted lead-in"
        )
    if int(payload["maximum_model_lookback_hours"]) != M07B_MAXIMUM_MODEL_LOOKBACK_HOURS:
        raise TargetedInterventionError("Milestone 07B locks the self-contained 24-hour lookback")
    if int(payload["persisted_lead_in_hours"]) < int(payload["maximum_model_lookback_hours"]):
        raise TargetedInterventionError("Persisted lead-in is shorter than the model lookback")
    if int(payload["physics_warmup_hours"]) < int(payload["persisted_lead_in_hours"]):
        raise TargetedInterventionError("Physics warm-up cannot be shorter than persisted lead-in")
    for stage_name in ("pilot", "full"):
        thresholds = payload[stage_name]["thresholds"]
        if int(thresholds["minimum_physics_warmup_hours"]) != M07B_PHYSICS_WARMUP_HOURS:
            raise TargetedInterventionError(
                f"{stage_name} physics warm-up threshold does not match the remediation rule"
            )
        if int(thresholds["minimum_persisted_lead_in_hours"]) != M07B_PERSISTED_LEAD_IN_HOURS:
            raise TargetedInterventionError(
                f"{stage_name} persisted lead-in threshold does not match the data contract"
            )
    if int(payload["internal_dt_seconds"]) != 60:
        raise TargetedInterventionError("Canonical integration timestep must remain 60 seconds")
    if payload.get("held_out_csv_loaded") or payload.get("year_2025_used"):
        raise TargetedInterventionError("Held-out scenarios and year 2025 are embargoed")
    if payload.get("historical_seasonal_preflight_selection_bias_risk") != "HIGH":
        raise TargetedInterventionError(
            "Historical seasonal-preflight selection-bias risk must remain HIGH"
        )
    if not isinstance(
        payload.get("seasonal_preflight_independent_domain_qualification_established"),
        bool,
    ):
        raise TargetedInterventionError(
            "Independent seasonal-preflight domain qualification flag must be boolean"
        )
    active = payload.get("active_scenario_membership")
    if not isinstance(active, dict) or active.get("status") != "ACTIVE_LOCKED_07C_B2":
        raise TargetedInterventionError("Targeted V2 membership is not actively locked")
    if active.get("scenario_selection_blocker") != "RESOLVED_FOR_DECLARED_SYNTHETIC_DOMAIN":
        raise TargetedInterventionError("Scenario-selection governance status is invalid")
    approved = json.loads(
        (ARTIFACT_ROOT / "approved_scenario_membership_v2.json").read_text(
            encoding="utf-8"
        )
    )
    expected = {
        "TRAIN": approved["train_ids"],
        "VALIDATION": approved["validation_ids"],
    }
    if active.get("rule_hash") != approved.get("rule_hash"):
        raise TargetedInterventionError("Active scenario-selection rule hash mismatch")
    if active.get("scenario_ids_by_split") != expected:
        raise TargetedInterventionError("Active membership differs from approved membership")
    for stage_name in ("pilot", "full"):
        stage = payload[stage_name]
        if stage.get("scenario_ids_by_split") != expected:
            raise TargetedInterventionError(
                f"{stage_name} membership differs from the active locked membership"
            )
        if int(stage["scenarios_total"]) != 8 or int(stage["scenarios_per_split"]) != 4:
            raise TargetedInterventionError(
                f"{stage_name} scenario allocation differs from the approved 4/4 split"
            )
    return payload


def parse_windows(config: Mapping[str, Any]) -> tuple[WindowSpec, ...]:
    windows = tuple(
        WindowSpec(
            window_id=str(item["window_id"]),
            split=str(item["split"]),
            simulation_start=datetime.fromisoformat(str(item["simulation_start"])),
            score_start=datetime.fromisoformat(str(item["score_start"])),
        )
        for item in config["windows"]
    )
    lead = timedelta(hours=int(config["physics_warmup_hours"]))
    for window in windows:
        if window.score_start - window.simulation_start != lead:
            raise TargetedInterventionError(f"Lead-in mismatch for {window.window_id}")
        if window.split == "TRAIN" and not 2018 <= window.score_start.year <= 2023:
            raise TargetedInterventionError("TRAIN window violates 2018-2023 policy")
        if window.split == "VALIDATION" and window.score_start.year != 2024:
            raise TargetedInterventionError("VALIDATION window must be in 2024")
        if window.score_start.year == 2025 or window.simulation_start.year == 2025:
            raise TargetedInterventionError("Year 2025 is embargoed")
    return windows


def parse_schedules(config: Mapping[str, Any]) -> dict[str, ScheduleSpec]:
    schedules: dict[str, ScheduleSpec] = {}
    for schedule_id, item in config["schedules"].items():
        actuator = str(item["actuator"])
        if actuator not in ACTUATORS:
            raise TargetedInterventionError(f"Unsupported actuator: {actuator}")
        duty = float(item["duty_fraction"])
        if not 0.0 < duty <= 1.0 or (duty * INTERVAL_SECONDS) % 60:
            raise TargetedInterventionError(f"Invalid 60-second-aligned duty: {schedule_id}")
        episodes = tuple(
            (
                int(episode["day_offset"]),
                int(episode["start_hour"]),
                int(episode["duration_hours"]),
            )
            for episode in item["episodes"]
        )
        if len({(day, hour) for day, hour, _ in episodes}) != len(episodes):
            raise TargetedInterventionError(f"Duplicate episode in {schedule_id}")
        schedules[str(schedule_id)] = ScheduleSpec(
            str(schedule_id), actuator, duty, episodes
        )
    return schedules


def snapshot_immutable_history() -> dict[str, str]:
    paths: list[Path] = [path for path in IMMUTABLE_FILES if path.is_file()]
    for directory in IMMUTABLE_DIRECTORIES:
        if directory.is_dir():
            paths.extend(path for path in directory.rglob("*") if path.is_file())
    return {
        path.relative_to(ROOT).as_posix(): sha256_file(path)
        for path in sorted(set(paths))
    }


def assert_history_unchanged(before: Mapping[str, str]) -> None:
    after = snapshot_immutable_history()
    if dict(before) != after:
        changed = sorted(set(before) | set(after))
        differences = [name for name in changed if before.get(name) != after.get(name)]
        raise TargetedInterventionError(
            f"Immutable canonical/V1 history changed: {differences[:10]}"
        )


def simulator_hash() -> str:
    payload = {
        path.relative_to(ROOT).as_posix(): sha256_file(path)
        for path in sorted((ROOT / "physics").glob("*.py"))
    }
    return canonical_hash(payload)


def time_stratum(timestamp: datetime) -> str:
    if 4 <= timestamp.hour < 8:
        return "EARLY_MORNING"
    if 8 <= timestamp.hour < 17:
        return "DAYTIME"
    if 17 <= timestamp.hour < 22:
        return "EVENING"
    return "NIGHT"


def boundary_lux(
    weather: WeatherForcing,
    action_timestamp: datetime,
    policy: AssignedDutyPolicy,
    parameters: ModelParameters,
) -> float:
    controls = policy(action_timestamp, GreenhouseState(0.0, 0.0, 0.0, 0.0), weather, parameters)
    return indoor_illuminance_lux(
        weather.direct_radiation_w_m2,
        weather.diffuse_radiation_w_m2,
        controls.grow_light_state,
        parameters.cover,
        parameters.light,
        parameters.grow_light,
    )


def interval_mean_lux(
    left: WeatherForcing,
    right: WeatherForcing,
    hour_start: datetime,
    policy: AssignedDutyPolicy,
    parameters: ModelParameters,
) -> float:
    values: list[float] = []
    for minute in range(60):
        weather = interpolate_weather(left, right, (minute + 0.5) / 60.0)
        timestamp = hour_start + timedelta(minutes=minute)
        values.append(boundary_lux(weather, timestamp, policy, parameters))
    return float(np.mean(values))


def dynamic_observation(
    state: GreenhouseState, parameters: ModelParameters
) -> tuple[float, float, float, float]:
    return (
        state.temperature_inside_c,
        relative_humidity_from_state(
            state.temperature_inside_c,
            state.vapor_density_inside_kg_m3,
            parameters.atmosphere,
        ),
        state.soil_temperature_c,
        state.soil_moisture_theta,
    )


def result_state_at(result: SimulationResult, index: int) -> GreenhouseState:
    if index == len(result.rows):
        return result.final_state
    row = result.rows[index]
    return GreenhouseState(
        temperature_inside_c=float(row["temperature_inside_true"]),
        vapor_density_inside_kg_m3=float(row["vapor_density_inside_true"]),
        soil_temperature_c=float(row["soil_temperature_inside_true"]),
        soil_moisture_theta=float(row["soil_moisture_inside_true"]),
    )


def transition_rows(
    result: SimulationResult,
    weather: Sequence[WeatherForcing],
    policy: AssignedDutyPolicy,
    parameters: ModelParameters,
    metadata: Mapping[str, Any],
    persisted_start: datetime,
    score_start: datetime,
    sim_hash: str,
) -> list[dict[str, Any]]:
    if len(result.rows) != len(result.interval_actuator_exposures):
        raise TargetedInterventionError("Physics rows/exposure rows are misaligned")
    rows: list[dict[str, Any]] = []
    for index, (physics_row, exposure) in enumerate(
        zip(result.rows, result.interval_actuator_exposures, strict=True)
    ):
        start = datetime.fromisoformat(str(physics_row["timestamp"]))
        if start < persisted_start:
            continue
        end = start + timedelta(hours=1)
        start_state = result_state_at(result, index)
        end_state = result_state_at(result, index + 1)
        start_dynamic = dynamic_observation(start_state, parameters)
        end_dynamic = dynamic_observation(end_state, parameters)
        assigned = policy.assigned_duties(start)
        row: dict[str, Any] = {
            "timestamp_start": start.isoformat(sep=" ", timespec="seconds"),
            "timestamp_end": end.isoformat(sep=" ", timespec="seconds"),
            "air_temperature_start": start_dynamic[0],
            "air_humidity_start": start_dynamic[1],
            "soil_temperature_start": start_dynamic[2],
            "soil_moisture_start": start_dynamic[3],
            "light_lux_start": boundary_lux(
                weather[index], start - timedelta(minutes=1), policy, parameters
            ),
            "assigned_pump_duty_fraction": assigned["pump_state"],
            "assigned_fan_duty_fraction": assigned["fan_state"],
            "assigned_grow_light_duty_fraction": assigned["grow_light_state"],
            "pump_on_seconds": exposure.pump_on_seconds,
            "fan_on_seconds": exposure.fan_on_seconds,
            "grow_light_on_seconds": exposure.grow_light_on_seconds,
            "pump_duty_fraction": exposure.duty_fraction("pump"),
            "fan_duty_fraction": exposure.duty_fraction("fan"),
            "grow_light_duty_fraction": exposure.duty_fraction("grow_light"),
            "air_temperature_end": end_dynamic[0],
            "air_humidity_end": end_dynamic[1],
            "soil_temperature_end": end_dynamic[2],
            "soil_moisture_end": end_dynamic[3],
            "light_lux_end": boundary_lux(
                weather[index + 1], end - timedelta(minutes=1), policy, parameters
            ),
            "light_lux_interval_mean": interval_mean_lux(
                weather[index], weather[index + 1], start, policy, parameters
            ),
            **metadata,
            "time_stratum": time_stratum(start),
            "is_scored": int(start >= score_start),
            "source_type": "synthetic_targeted_intervention_v2",
            "assigned_plan_known_at_start": 1,
            "override_reason": "NONE",
            "simulator_sha256": sim_hash,
            "temporal_contract_version": CONTRACT_VERSION,
            "observation_mode": OBSERVATION_MODE,
        }
        rows.append(row)
    return rows


def physics_validation(
    result: SimulationResult,
    parameters: ModelParameters,
    scored_hours: int,
    guards: Mapping[str, Any],
) -> dict[str, Any]:
    output = validate_output_ranges(result, parameters)
    balance = conservation_audit(result, parameters)
    causal = run_causal_tests(parameters)
    scored = result.rows[-scored_hours:]
    rh_count = sum(float(row["humidity_inside_true"]) >= 100.0 - 1e-9 for row in scored)
    rh_fraction = rh_count / scored_hours
    soil_max = max(float(row["soil_temperature_inside_true"]) for row in scored)
    failures: list[str] = []
    if output["status"] != "PASS":
        failures.append("physics output validation failed")
    if balance["status"] != "PASS":
        failures.append("conservation audit failed")
    if causal["status"] != "PASS":
        failures.append("controlled causal checks failed")
    if rh_fraction > float(guards["maximum_rh_saturation_fraction"]):
        failures.append(f"RH saturation guard exceeded: {rh_fraction:.6f}")
    if soil_max > float(guards["maximum_soil_temperature_c"]):
        failures.append(f"soil-temperature guard exceeded: {soil_max:.6f}")
    return {
        "status": "PASS" if not failures else "FAIL",
        "failures": failures,
        "rows": len(result.rows),
        "runtime_seconds": result.runtime_seconds,
        "rh_100_count_scored": rh_count,
        "rh_saturation_fraction_scored": rh_fraction,
        "soil_temperature_max_scored_c": soil_max,
        "output_validation": output,
        "conservation": balance,
        "causal_checks": causal,
    }


def pair_validation(
    control: pd.DataFrame,
    intervention: pd.DataFrame,
    actuator: str,
) -> dict[str, Any]:
    failures: list[str] = []
    context = (
        "scenario_id",
        "parameter_set_id",
        "window_id",
        "pair_id",
        "control_run_id",
        "intervention_run_id",
        "split",
        "configuration_hash",
        "weather_hash",
    )
    for column in context:
        if control[column].iloc[0] != intervention[column].iloc[0]:
            failures.append(f"pair context differs: {column}")
    if len(control) != len(intervention):
        failures.append("paired row counts differ")
    prefix = ACTUATOR_PREFIX[actuator]
    changed = ~np.isclose(
        control[f"assigned_{prefix}_duty_fraction"],
        intervention[f"assigned_{prefix}_duty_fraction"],
        atol=0.0,
        rtol=0.0,
    )
    if not changed.any():
        failures.append("declared actuator plan never differs")
    else:
        first = int(np.flatnonzero(changed)[0])
        if not np.allclose(
            control.loc[first, START_OBSERVATION_COLUMNS],
            intervention.loc[first, START_OBSERVATION_COLUMNS],
            atol=1e-12,
            rtol=0.0,
        ):
            failures.append("U_t changed S_t^- at first intervention boundary")
    for other in ACTUATORS:
        if other == actuator:
            continue
        other_prefix = ACTUATOR_PREFIX[other]
        column = f"assigned_{other_prefix}_duty_fraction"
        if not np.array_equal(control[column].to_numpy(), intervention[column].to_numpy()):
            failures.append(f"non-intervened plan differs: {other}")
    return {
        "status": "PASS" if not failures else "FAIL",
        "failures": failures,
        "changed_plan_rows": int(changed.sum()),
        "first_changed_row": int(np.flatnonzero(changed)[0]) if changed.any() else None,
    }


def temporal_chain_validation(frame: pd.DataFrame) -> dict[str, Any]:
    failures: list[str] = []
    for run_id, group in frame.groupby("run_id", sort=False):
        ordered = group.sort_values("timestamp_start")
        for start_column, end_column in zip(
            START_OBSERVATION_COLUMNS, END_OBSERVATION_COLUMNS, strict=True
        ):
            left = ordered[end_column].to_numpy()[:-1]
            right = ordered[start_column].to_numpy()[1:]
            if not np.allclose(left, right, atol=1e-12, rtol=0.0):
                failures.append(f"boundary handoff mismatch: {run_id}.{start_column}")
                break
    forbidden_future = [
        column
        for column in frame.columns
        if column.startswith("future_")
        or column.startswith("target_")
        or column.endswith("_realized_future")
    ]
    if forbidden_future:
        failures.append(f"future leakage columns present: {forbidden_future}")
    return {
        "status": "PASS" if not failures else "FAIL",
        "failures": failures,
        "future_realized_exposure_feature_count": 0,
        "boundary_columns_checked": 5,
    }


def support_metrics(frame: pd.DataFrame, thresholds: Mapping[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    scored = frame.loc[frame["is_scored"] == 1].copy()
    rows: list[dict[str, Any]] = []
    for split in ("TRAIN", "VALIDATION"):
        for actuator in ACTUATORS:
            prefix = ACTUATOR_PREFIX[actuator]
            plan_column = f"assigned_{prefix}_duty_fraction"
            subset = scored.loc[
                (scored["split"] == split)
                & (scored["declared_intervention"] == actuator)
            ].copy()
            intervention = subset.loc[subset["pair_role"] == "INTERVENTION"]
            direction_up = 0
            direction_down = 0
            clean_1h = 0
            clean_3h = 0
            for _, run in intervention.groupby("run_id"):
                values = run.sort_values("timestamp_start")[plan_column].to_numpy()
                previous = np.r_[0.0, values[:-1]]
                direction_up += int(np.sum((previous <= 0.0) & (values > 0.0)))
                direction_down += int(np.sum((previous > 0.0) & (values <= 0.0)))
                starts = np.flatnonzero((previous <= 0.0) & (values > 0.0))
                clean_1h += len(starts)
                clean_3h += sum(
                    index + 2 < len(values) and np.all(values[index : index + 3] > 0.0)
                    for index in starts
                )

            context = subset.assign(
                _treated=subset[plan_column] > 0.0,
                _air_bin=np.floor(subset["air_temperature_start"] / 5.0),
                _rh_bin=np.floor(subset["air_humidity_start"] / 10.0),
                _soil_bin=np.floor(subset["soil_temperature_start"] / 5.0),
                _moisture_bin=np.floor(subset["soil_moisture_start"] / 0.05),
                _light_bin=(subset["light_lux_start"] > 1.0).astype(int),
            )
            keys = ["time_stratum", "_air_bin", "_rh_bin", "_soil_bin", "_moisture_bin", "_light_bin"]
            grouped = context.groupby(keys, dropna=False)["_treated"].agg(["any", "all", "size"])
            shared = grouped.loc[grouped["any"] & ~grouped["all"]]
            occupied_overlap = len(shared) / len(grouped) if len(grouped) else 0.0
            sample_overlap = float(shared["size"].sum() / grouped["size"].sum()) if len(grouped) else 0.0
            row = {
                "split": split,
                "actuator": actuator,
                "rows": len(subset),
                "assigned_off_rows": int((subset[plan_column] == 0.0).sum()),
                "assigned_positive_rows": int((intervention[plan_column] > 0.0).sum()),
                "realized_positive_rows": int((intervention[f"{prefix}_duty_fraction"] > 0.0).sum()),
                "scenario_count": intervention["scenario_id"].nunique(),
                "window_count": intervention["window_id"].nunique(),
                "pair_count": intervention["pair_id"].nunique(),
                "duty_levels": ",".join(f"{value:.12g}" for value in sorted(intervention[plan_column].unique())),
                "off_to_on_count": direction_up,
                "on_to_off_count": direction_down,
                "minimum_direction_transition_count": min(direction_up, direction_down),
                "clean_1h_event_count": clean_1h,
                "clean_3h_event_count": clean_3h,
                "time_strata_count": intervention.loc[intervention[plan_column] > 0.0, "time_stratum"].nunique(),
                "occupied_overlap_fraction": occupied_overlap,
                "sample_weighted_overlap_fraction": sample_overlap,
            }
            checks = {
                "scenario": row["scenario_count"] >= int(thresholds["minimum_scenarios_per_actuator_split"]),
                "window": row["window_count"] >= int(thresholds["minimum_windows_per_actuator_split"]),
                "pair": row["pair_count"] >= int(thresholds["minimum_pairs_per_actuator_split"]),
                "positive": row["assigned_positive_rows"] >= int(thresholds["minimum_positive_plan_rows_per_actuator_split"]),
                "transition": row["minimum_direction_transition_count"] >= int(thresholds["minimum_direction_transition_count_per_actuator_split"]),
                "clean_1h": row["clean_1h_event_count"] >= int(thresholds["minimum_clean_event_count_per_horizon_split"]),
                "clean_3h": row["clean_3h_event_count"] >= int(thresholds["minimum_clean_event_count_per_horizon_split"]),
                "strata": row["time_strata_count"] >= int(thresholds["minimum_time_strata_per_actuator_split"]),
                "overlap": row["sample_weighted_overlap_fraction"] >= float(thresholds["minimum_sample_weighted_overlap"]),
            }
            row["status"] = "PASS" if all(checks.values()) else "FAIL"
            row["failed_checks"] = ",".join(name for name, passed in checks.items() if not passed)
            rows.append(row)
    metrics = pd.DataFrame(rows)
    return metrics, {
        "status": "PASS" if (metrics["status"] == "PASS").all() else "FAIL",
        "rows": metrics.to_dict(orient="records"),
    }


def write_frame_atomic(path: Path, frame: pd.DataFrame, *, parquet: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    if parquet:
        frame.to_parquet(temporary, index=False, engine="pyarrow")
    else:
        frame.to_csv(temporary, index=False, lineterminator="\n")
    temporary.replace(path)


def write_text_atomic(path: Path, text: str, *, encoding: str = "utf-8") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding=encoding)
    temporary.replace(path)


def write_physics_atomic(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    write_frame_atomic(path, pd.DataFrame(rows), parquet=False)


def dataset_hashes(paths: Iterable[Path]) -> dict[str, str]:
    return {path.relative_to(ROOT).as_posix(): sha256_file(path) for path in paths}


def select_stage_partitions(
    mode: str,
    stage: Mapping[str, Any],
    manifest_rows: Sequence[Mapping[str, str]],
    approved_development_ids: Sequence[str],
    heldout_ids: set[str],
) -> dict[str, list[str]]:
    del mode
    explicit = stage.get("scenario_ids_by_split")
    if not isinstance(explicit, Mapping) or set(explicit) != {"TRAIN", "VALIDATION"}:
        raise TargetedInterventionError(
            "Every Targeted V2 stage requires the explicit locked TRAIN/VALIDATION membership"
        )
    partitions = {
        split: [str(identifier) for identifier in explicit[split]]
        for split in ("TRAIN", "VALIDATION")
    }
    expected_per_split = int(stage["scenarios_per_split"])
    if any(len(partitions[split]) != expected_per_split for split in partitions):
        raise TargetedInterventionError("Locked scenario split allocation mismatch")
    flattened = partitions["TRAIN"] + partitions["VALIDATION"]
    if len(flattened) != int(stage["scenarios_total"]) or len(set(flattened)) != len(flattened):
        raise TargetedInterventionError("Locked scenarios are incomplete or duplicated")
    manifest_ids = {str(row["parameter_set_id"]) for row in manifest_rows}
    missing = sorted(set(flattened) - manifest_ids)
    if missing:
        raise TargetedInterventionError(f"Locked scenarios are absent from the manifest: {missing}")
    unapproved = sorted(set(flattened) - set(approved_development_ids))
    if unapproved:
        raise TargetedInterventionError(
            f"Locked scenarios are outside the approved development universe: {unapproved}"
        )
    if (set(partitions["TRAIN"]) | set(partitions["VALIDATION"])) & heldout_ids:
        raise TargetedInterventionError("Held-out scenario selected")
    return partitions


def select_stage_windows(
    mode: str,
    stage: Mapping[str, Any],
    windows: Sequence[WindowSpec],
) -> dict[str, list[WindowSpec]]:
    explicit = stage.get("window_ids_by_split") if mode == "pilot" else None
    if explicit is None:
        return {
            split: [window for window in windows if window.split == split][
                : int(stage["windows_per_split"])
            ]
            for split in ("TRAIN", "VALIDATION")
        }
    if set(explicit) != {"TRAIN", "VALIDATION"}:
        raise TargetedInterventionError("Explicit pilot windows require TRAIN and VALIDATION")
    by_id = {window.window_id: window for window in windows}
    selected: dict[str, list[WindowSpec]] = {}
    for split in ("TRAIN", "VALIDATION"):
        identifiers = [str(identifier) for identifier in explicit[split]]
        if len(identifiers) != int(stage["windows_per_split"]) or len(set(identifiers)) != len(identifiers):
            raise TargetedInterventionError("Explicit pilot window split allocation mismatch")
        missing = sorted(set(identifiers) - set(by_id))
        if missing:
            raise TargetedInterventionError(f"Explicit pilot windows are missing: {missing}")
        selected[split] = [by_id[identifier] for identifier in identifiers]
        if any(window.split != split for window in selected[split]):
            raise TargetedInterventionError("Explicit pilot window assigned to the wrong split")
    return selected


def release_readme(summary: Mapping[str, Any]) -> str:
    return f"""# Targeted Intervention Dataset V2

This is a physics-informed synthetic, action-conditioned greenhouse transition
dataset generated with historical Nha Trang weather forcing. Greenhouse state
trajectories are simulator true state; they are not eight years of measured
greenhouse sensor observations.

- `DATA_TYPE`: `PHYSICS_INFORMED_SYNTHETIC`
- `WEATHER_FORCING`: `HISTORICAL_NHA_TRANG_2018_2025`
- `SENSOR_OBSERVATION_MODEL`: `NOT_APPLIED`
- `OBSERVATION_MODE`: `physics_true_state`
- `DATASET_STATUS`: `{summary['status']}`
- Continuous physics warm-up per run: {summary['physics_warmup_hours']} hours
- Persisted lead-in per run: {summary['persisted_lead_in_hours']} hours
- Discarded warm-up-only interval: {summary['discarded_warmup_hours']} hours
- Scored interval per run: {summary['scored_hours']} hours
- Runs / pairs: {summary['runs']} / {summary['pairs']}
- Total / scored rows: {summary['rows']} / {summary['scored_rows']}
- Year 2025 used: NO
- Held-out scenarios used: NO

`train.parquet`, `validation.parquet`, and `all.parquet` are the authoritative
tables. CSV copies are provided for inspection. The assigned future plan columns
are the admissible future actions; realized exposure is retained for audit and
must not be treated as a known future model input.

Milestone 07B applies a uniform 504-hour continuous physics warm-up selected by
state convergence to the pre-existing 30-day preflight reference. Only the final
72 causally contiguous historical hours are persisted before the 48-hour scored
region; there is no state reset. Warm-up-only rows are excluded from ML,
support, overlap, and scored-row accounting. The scored windows, scenario
membership, action schedules, simulator equations, and 5% RH saturation guard
are unchanged.

Historical seasonal-preflight selection-bias risk remains HIGH. A release is
not READY unless seasonal qualification is independently established as a
predeclared simulation-domain rule.
"""


def release_data_dictionary(frame: pd.DataFrame) -> str:
    roles: dict[str, str] = {}
    for column in REQUIRED_COLUMNS:
        if column in START_OBSERVATION_COLUMNS:
            role = "start-of-interval observable state"
        elif column in END_OBSERVATION_COLUMNS:
            role = "end-of-interval target state"
        elif column in ASSIGNED_PLAN_COLUMNS:
            role = "future-known assigned action"
        elif column.endswith("_on_seconds") or column.endswith("_duty_fraction"):
            role = "realized exposure (audit only)"
        elif column.startswith("weather_"):
            role = "realized weather (audit only)"
        elif column in {"timestamp_start", "timestamp_end", "is_scored"}:
            role = "temporal contract"
        else:
            role = "identity, provenance, or audit metadata"
        roles[column] = role
    rows = [
        "# Targeted Intervention Dataset V2 — Data Dictionary",
        "",
        "All tables use the exact Action-Conditioned Data Contract V2 column order.",
        "",
        "| Column | Persisted dtype | Role |",
        "|---|---|---|",
    ]
    rows.extend(
        f"| `{column}` | `{frame[column].dtype}` | {roles[column]} |"
        for column in REQUIRED_COLUMNS
    )
    rows.extend(
        [
            "",
            "Only assigned-plan columns are admissible future actuator inputs. Realized",
            "exposure, physics diagnostics, and realized weather are audit fields, not",
            "future-known covariates.",
            "",
        ]
    )
    return "\n".join(rows)


def seasonal_preflight_review_required(config: Mapping[str, Any]) -> bool:
    active = config.get("active_scenario_membership", {})
    independent_membership_resolves_current_blocker = (
        active.get("status") == "ACTIVE_LOCKED_07C_B2"
        and active.get("scenario_selection_blocker")
        == "RESOLVED_FOR_DECLARED_SYNTHETIC_DOMAIN"
        and active.get("upstream_provenance_status") == "ACCEPT_WITH_LIMITATION"
    )
    return (
        str(config["historical_seasonal_preflight_selection_bias_risk"]) == "HIGH"
        and not bool(
            config["seasonal_preflight_independent_domain_qualification_established"]
        )
        and not independent_membership_resolves_current_blocker
    )


def dataset_readiness_status(
    mode: str,
    scientific_gates_pass: bool,
    config: Mapping[str, Any],
) -> str:
    if mode == "pilot":
        return "PILOT_PASS" if scientific_gates_pass else "MORE_TARGETED_DATA_REQUIRED"
    if seasonal_preflight_review_required(config):
        return "REVIEW_REQUIRED"
    if not bool(config.get("full_generation_execution_enabled", False)):
        return "MORE_TARGETED_DATA_REQUIRED"
    return (
        "READY_FOR_ACTION_CONDITIONED_MODELING"
        if scientific_gates_pass
        else "MORE_TARGETED_DATA_REQUIRED"
    )


def generate(mode: str, *, write_release: bool = True) -> dict[str, Any]:
    if mode not in {"pilot", "full"}:
        raise ValueError("mode must be pilot or full")
    started = time.perf_counter()
    config = load_config()
    if mode == "full" and not bool(config.get("full_generation_execution_enabled", False)):
        raise TargetedInterventionError(
            "Full regeneration is disabled during Milestone 07C-B2"
        )
    stage = config[mode]
    physics_warmup_hours = int(config["physics_warmup_hours"])
    persisted_lead_in_hours = int(config["persisted_lead_in_hours"])
    scored_hours = int(config["scored_hours"])
    discarded_warmup_hours = physics_warmup_hours - persisted_lead_in_hours
    history_before = snapshot_immutable_history()
    evidence = verify_notebook05_full_evidence()
    audit_manifest = json.loads(AUDIT_MANIFEST_PATH.read_text(encoding="utf-8"))
    development_ids = list(audit_manifest["active_development_scenario_ids"])
    heldout_ids = set(audit_manifest["held_out_scenario_ids_provenance_only"])
    manifest_rows = read_v2_manifest(V2_MANIFEST_PATH)
    manifest_by_id = {row["parameter_set_id"]: row for row in manifest_rows}
    partitions = select_stage_partitions(
        mode, stage, manifest_rows, development_ids, heldout_ids
    )
    windows = parse_windows(config)
    windows_by_split = select_stage_windows(mode, stage, windows)
    schedules = parse_schedules(config)
    schedule_ids = list(stage["schedule_ids"])
    schedules_by_actuator = {
        actuator: [schedules[name] for name in schedule_ids if schedules[name].actuator == actuator]
        for actuator in ACTUATORS
    }
    for actuator, values in schedules_by_actuator.items():
        if not values:
            raise TargetedInterventionError(f"No schedule selected for {actuator}")

    mode_output = OUTPUT_ROOT / mode
    mode_artifact = ARTIFACT_ROOT / mode
    transitions_dir = mode_output / "transitions"
    physics_dir = mode_output / "physics"
    validation_dir = mode_output / "validation"
    plans_dir = mode_output / "assigned_reference_plans"
    for directory in (
        transitions_dir,
        physics_dir,
        validation_dir,
        plans_dir,
        mode_artifact,
    ):
        directory.mkdir(parents=True, exist_ok=True)

    sim_hash = simulator_hash()
    weather_cache: dict[str, tuple[list[WeatherForcing], dict[str, Any], str]] = {}
    for window in windows_by_split["TRAIN"] + windows_by_split["VALIDATION"]:
        total_hours = physics_warmup_hours + scored_hours
        weather, quality = load_and_validate_weather_window(
            WEATHER_PATH, window.simulation_start, total_hours // 24
        )
        weather_cache[window.window_id] = (weather, quality, forcing_hash(weather))

    all_frames: list[pd.DataFrame] = []
    run_records: list[dict[str, Any]] = []
    pair_records: list[dict[str, Any]] = []
    run_counter = 0
    pair_counter = 0
    for split in ("TRAIN", "VALIDATION"):
        split_windows = windows_by_split[split]
        for scenario_id in partitions[split]:
            parameter_config, config_hash = load_verified_parameters(manifest_by_id[scenario_id])
            base_parameters = parameter_config.to_model_parameters()
            parameters = replace(
                base_parameters,
                simulation=replace(
                    base_parameters.simulation,
                    duration_days=(physics_warmup_hours + scored_hours) // 24,
                    internal_timestep_s=int(config["internal_dt_seconds"]),
                ),
            )
            for window in split_windows:
                persisted_start = window.score_start - timedelta(
                    hours=persisted_lead_in_hours
                )
                weather, quality, weather_hash = weather_cache[window.window_id]
                trace_policy = ControllerTracePolicy()
                reference_result = run_simulation(
                    weather,
                    parameters,
                    internal_timestep_s=int(config["internal_dt_seconds"]),
                    weather_quality=quality,
                    control_policy=trace_policy,
                    collect_interval_exposure=True,
                )
                reference_steps = trace_policy.steps
                reference_policy = AssignedDutyPolicy(
                    config,
                    window.score_start,
                    None,
                    parameters,
                    reference_steps,
                )
                reference_plan_frame = pd.DataFrame(
                    [
                        {
                            "timestamp_start": timestamp,
                            "assigned_pump_duty_fraction": duties["pump_state"],
                            "assigned_fan_duty_fraction": duties["fan_state"],
                            "assigned_grow_light_duty_fraction": duties[
                                "grow_light_state"
                            ],
                            "plan_source": "FROZEN_VALIDATED_CONTROLLER_TRAJECTORY",
                            "scenario_id": scenario_id,
                            "window_id": window.window_id,
                            "configuration_hash": config_hash,
                            "weather_hash": weather_hash,
                        }
                        for timestamp in sorted(
                            {
                                datetime.fromisoformat(key)
                                .replace(minute=0)
                                .isoformat(sep=" ", timespec="seconds")
                                for key in reference_steps
                            }
                        )
                        if datetime.fromisoformat(timestamp) >= persisted_start
                        for duties in [
                            reference_policy.assigned_duties(
                                datetime.fromisoformat(timestamp)
                            )
                        ]
                    ]
                )
                write_frame_atomic(
                    plans_dir / f"{scenario_id}__{window.window_id}.csv",
                    reference_plan_frame,
                )
                for actuator in ACTUATORS:
                    for schedule in schedules_by_actuator[actuator]:
                        pair_id = f"v2_{mode}_pair_{pair_counter:04d}"
                        control_id = f"v2_{mode}_run_{run_counter:04d}_control"
                        intervention_id = f"v2_{mode}_run_{run_counter + 1:04d}_intervention"
                        pair_counter += 1
                        pair_frames: dict[str, pd.DataFrame] = {}
                        pair_results: dict[str, SimulationResult] = {}
                        for role, run_id, active_schedule in (
                            ("CONTROL", control_id, None),
                            ("INTERVENTION", intervention_id, schedule),
                        ):
                            policy = AssignedDutyPolicy(
                                config,
                                window.score_start,
                                active_schedule,
                                parameters,
                                reference_steps,
                            )
                            run_parameters = replace(
                                parameters,
                                simulation=replace(parameters.simulation, simulation_id=run_id),
                            )
                            result = run_simulation(
                                weather,
                                run_parameters,
                                internal_timestep_s=int(config["internal_dt_seconds"]),
                                weather_quality=quality,
                                control_policy=policy,
                                collect_interval_exposure=True,
                            )
                            metadata = {
                                "run_id": run_id,
                                "scenario_id": scenario_id,
                                "parameter_set_id": scenario_id,
                                "window_id": window.window_id,
                                "pair_id": pair_id,
                                "control_run_id": control_id,
                                "intervention_run_id": intervention_id,
                                "schedule_id": schedule.schedule_id,
                                "declared_intervention": actuator,
                                "pair_role": role,
                                "split": split,
                                "configuration_hash": config_hash,
                                "weather_hash": weather_hash,
                            }
                            rows = transition_rows(
                                result,
                                weather,
                                policy,
                                run_parameters,
                                metadata,
                                persisted_start,
                                window.score_start,
                                sim_hash,
                            )
                            frame = cast_contract_dtypes(pd.DataFrame(rows).loc[:, REQUIRED_COLUMNS])
                            expected_persisted_rows = persisted_lead_in_hours + scored_hours
                            if len(frame) != expected_persisted_rows:
                                raise TargetedInterventionError(
                                    f"Persisted horizon mismatch for {run_id}: {len(frame)}"
                                )
                            if int(frame["is_scored"].sum()) != scored_hours:
                                raise TargetedInterventionError(
                                    f"Scored horizon mismatch for {run_id}"
                                )
                            contract = validate_contract_frame(frame)
                            physics = physics_validation(
                                result,
                                run_parameters,
                                int(config["scored_hours"]),
                                config["physics_guards"],
                            )
                            validation = {
                                "run_id": run_id,
                                "status": "PASS" if contract.passed and physics["status"] == "PASS" else "FAIL",
                                "contract_errors": list(contract.errors),
                                "physics": physics,
                                "data_lifecycle": {
                                    "physics_warmup_hours": physics_warmup_hours,
                                    "discarded_warmup_hours": discarded_warmup_hours,
                                    "persisted_lead_in_hours": persisted_lead_in_hours,
                                    "scored_hours": scored_hours,
                                    "simulator_state_reset_at_persistence_boundary": False,
                                    "warmup_only_rows_in_ml_accounting": 0,
                                },
                            }
                            transition_path = transitions_dir / f"{run_id}.csv"
                            physics_path = physics_dir / f"{run_id}.csv"
                            validation_path = validation_dir / f"{run_id}.json"
                            write_frame_atomic(transition_path, frame)
                            write_physics_atomic(
                                physics_path,
                                result.rows[-expected_persisted_rows:],
                            )
                            write_json_atomic(validation_path, validation)
                            run_records.append(
                                {
                                    "run_id": run_id,
                                    "pair_id": pair_id,
                                    "role": role,
                                    "scenario_id": scenario_id,
                                    "window_id": window.window_id,
                                    "split": split,
                                    "declared_intervention": actuator,
                                    "schedule_id": schedule.schedule_id,
                                    "rows": len(frame),
                                    "scored_rows": int(frame["is_scored"].sum()),
                                    "physics_warmup_hours": physics_warmup_hours,
                                    "discarded_warmup_hours": discarded_warmup_hours,
                                    "persisted_lead_in_hours": persisted_lead_in_hours,
                                    "status": validation["status"],
                                    "runtime_seconds": result.runtime_seconds,
                                    "transition_file": transition_path.relative_to(ROOT).as_posix(),
                                    "transition_sha256": sha256_file(transition_path),
                                    "physics_file": physics_path.relative_to(ROOT).as_posix(),
                                    "physics_sha256": sha256_file(physics_path),
                                    "validation_file": validation_path.relative_to(ROOT).as_posix(),
                                    "validation_sha256": sha256_file(validation_path),
                                }
                            )
                            pair_frames[role] = frame
                            pair_results[role] = result
                            all_frames.append(frame)
                            run_counter += 1
                        pair_result = pair_validation(
                            pair_frames["CONTROL"], pair_frames["INTERVENTION"], actuator
                        )
                        pair_result.update(
                            {
                                "pair_id": pair_id,
                                "control_run_id": control_id,
                                "intervention_run_id": intervention_id,
                                "scenario_id": scenario_id,
                                "window_id": window.window_id,
                                "split": split,
                                "declared_intervention": actuator,
                                "schedule_id": schedule.schedule_id,
                                "same_initial_state": asdict(pair_results["CONTROL"].initial_state)
                                == asdict(pair_results["INTERVENTION"].initial_state),
                            }
                        )
                        pair_records.append(pair_result)

    frame = cast_contract_dtypes(pd.concat(all_frames, ignore_index=True).loc[:, REQUIRED_COLUMNS])
    contract = validate_contract_frame(frame)
    temporal = temporal_chain_validation(frame)
    metrics, support = support_metrics(frame, stage["thresholds"])
    split_scenarios = {
        split: sorted(frame.loc[frame["split"] == split, "scenario_id"].unique())
        for split in ("TRAIN", "VALIDATION")
    }
    split_disjoint = not set(split_scenarios["TRAIN"]) & set(split_scenarios["VALIDATION"])
    pair_status = all(record["status"] == "PASS" for record in pair_records)
    run_status = all(record["status"] == "PASS" for record in run_records)
    no_2025 = not frame["timestamp_start"].str.startswith("2025").any()
    scientific_gates_pass = all(
        (
            contract.passed,
            temporal["status"] == "PASS",
            support["status"] == "PASS",
            split_disjoint,
            pair_status,
            run_status,
            no_2025,
        )
    )
    selection_bias_review_required = seasonal_preflight_review_required(config)
    readiness = dataset_readiness_status(
        mode,
        scientific_gates_pass,
        config,
    )
    readiness_blockers: list[str] = []
    if not contract.passed:
        readiness_blockers.append("CONTRACT")
    if temporal["status"] != "PASS":
        readiness_blockers.append("TEMPORAL")
    if support["status"] != "PASS":
        readiness_blockers.extend(
            f"SUPPORT:{row['split']}:{row['actuator']}:{row['failed_checks']}"
            for row in support["rows"]
            if row["status"] != "PASS"
        )
    if not split_disjoint:
        readiness_blockers.append("SPLIT_SCENARIO_OVERLAP")
    if not pair_status:
        readiness_blockers.append("PAIR_VALIDATION")
    if not run_status:
        readiness_blockers.append("RUN_PHYSICS_VALIDATION")
    if not no_2025:
        readiness_blockers.append("YEAR_2025")
    if selection_bias_review_required:
        readiness_blockers.append(
            "HISTORICAL_SEASONAL_PREFLIGHT_SELECTION_BIAS_UNRESOLVED"
        )

    write_frame_atomic(mode_artifact / "actuator_support_metrics.csv", metrics)
    write_frame_atomic(mode_artifact / "run_manifest.csv", pd.DataFrame(run_records))
    write_frame_atomic(mode_artifact / "pair_manifest.csv", pd.DataFrame(pair_records))
    summary = {
        "milestone": "TARGETED_INTERVENTION_DATASET_V2",
        "mode": mode.upper(),
        "status": readiness,
        "physics_warmup_hours": physics_warmup_hours,
        "discarded_warmup_hours": discarded_warmup_hours,
        "persisted_lead_in_hours": persisted_lead_in_hours,
        "scored_hours": scored_hours,
        "maximum_model_lookback_hours": int(config["maximum_model_lookback_hours"]),
        "simulator_state_reset_at_persistence_boundary": False,
        "warmup_only_rows_in_ml_accounting": 0,
        "rows": len(frame),
        "scored_rows": int(frame["is_scored"].sum()),
        "runs": len(run_records),
        "pairs": len(pair_records),
        "scenarios": len(set(frame["scenario_id"])),
        "windows": frame["window_id"].nunique(),
        "split_scenarios": split_scenarios,
        "scenario_eligibility_filter": "LOCKED_APPROVED_DEVELOPMENT_MEMBERSHIP_NO_OUTCOME_FILTER",
        "stage_selection_rule": "EXPLICIT_LOCKED_07C_B2_MEMBERSHIP",
        "scenario_selection_rule_hash": config["active_scenario_membership"]["rule_hash"],
        "scenario_membership_source": config["active_scenario_membership"]["source"],
        "initialization_rule": "UNIFORM_21_DAY_PHYSICS_WARMUP_72_HOUR_PERSISTENCE",
        "scientific_gates_pass": scientific_gates_pass,
        "readiness_blockers": readiness_blockers,
        "HISTORICAL_SEASONAL_PREFLIGHT_SELECTION_BIAS_RISK": str(
            config["historical_seasonal_preflight_selection_bias_risk"]
        ),
        "SEASONAL_PREFLIGHT_INDEPENDENT_DOMAIN_QUALIFICATION_ESTABLISHED": bool(
            config["seasonal_preflight_independent_domain_qualification_established"]
        ),
        "SELECTION_BIAS_REVIEW_REQUIRED": selection_bias_review_required,
        "split_scenarios_disjoint": split_disjoint,
        "contract_status": "PASS" if contract.passed else "FAIL",
        "contract_errors": list(contract.errors),
        "temporal_validation": temporal,
        "support_validation": support,
        "run_validation_pass": run_status,
        "pair_validation_pass": pair_status,
        "held_out_csv_loaded": False,
        "year_2025_used": False,
        "canonical_v2_unchanged": True,
        "targeted_v1_unchanged": True,
        "m07_v1_unchanged": True,
        "model_training_executed": False,
        "final_tests_executed": False,
        "llm_used": False,
        "mpc_implemented": False,
        "notebook_05_evidence": evidence,
        "runtime_seconds": time.perf_counter() - started,
        "configuration_sha256": sha256_file(CONFIG_PATH),
        "simulator_sha256": sim_hash,
        "reference_plan_source": "FROZEN_VALIDATED_CONTROLLER_TRAJECTORY",
        "immutable_history_hashes": history_before,
    }
    write_json_atomic(mode_artifact / "summary.json", summary)

    if mode == "full" and write_release:
        pilot_summary = json.loads((ARTIFACT_ROOT / "pilot" / "summary.json").read_text(encoding="utf-8"))
        if pilot_summary.get("status") != "PILOT_PASS":
            raise TargetedInterventionError("Full generation is blocked until pilot passes")
        if readiness != "READY_FOR_ACTION_CONDITIONED_MODELING":
            raise TargetedInterventionError(f"Full V2 readiness gates failed: {summary}")
        RELEASE_ROOT.mkdir(parents=True, exist_ok=True)
        train = frame.loc[frame["split"] == "TRAIN"].reset_index(drop=True)
        validation = frame.loc[frame["split"] == "VALIDATION"].reset_index(drop=True)
        release_paths = []
        for name, release_frame in (
            ("train", train),
            ("validation", validation),
            ("all", frame),
        ):
            parquet_path = RELEASE_ROOT / f"{name}.parquet"
            csv_path = RELEASE_ROOT / f"{name}.csv"
            write_frame_atomic(parquet_path, release_frame, parquet=True)
            write_frame_atomic(csv_path, release_frame)
            release_paths.extend((parquet_path, csv_path))
        readme_path = RELEASE_ROOT / "README.md"
        dictionary_path = RELEASE_ROOT / "DATA_DICTIONARY.md"
        write_text_atomic(readme_path, release_readme(summary))
        write_text_atomic(dictionary_path, release_data_dictionary(frame))
        release_paths.extend((readme_path, dictionary_path))
        hashes = dataset_hashes(release_paths)
        manifest = {
            **summary,
            "dataset_status": readiness,
            "DATA_TYPE": "PHYSICS_INFORMED_SYNTHETIC",
            "WEATHER_FORCING": "HISTORICAL_NHA_TRANG_2018_2025",
            "SENSOR_OBSERVATION_MODEL": "NOT_APPLIED",
            "contract_version": CONTRACT_VERSION,
            "schema_columns": list(REQUIRED_COLUMNS),
            "schema_dtypes": {column: str(frame[column].dtype) for column in REQUIRED_COLUMNS},
            "files": hashes,
            "candidate_model_interface": {
                "history_state": list(START_OBSERVATION_COLUMNS),
                "future_assigned_action": list(ASSIGNED_PLAN_COLUMNS),
                "targets": list(END_OBSERVATION_COLUMNS),
                "realized_exposure_future_feature_count": 0,
                "physics_feature_count": 0,
                "weather_feature_count": 0,
            },
        }
        write_json_atomic(RELEASE_ROOT / "DATASET_MANIFEST.json", manifest)
        release_paths.append(RELEASE_ROOT / "DATASET_MANIFEST.json")
        sums = "".join(
            f"{sha256_file(path)}  {path.name}\n" for path in sorted(release_paths)
        )
        (RELEASE_ROOT / "SHA256SUMS.txt").write_text(sums, encoding="ascii")
        write_json_atomic(mode_artifact / "summary.json", {**summary, "release_manifest": str(RELEASE_ROOT / "DATASET_MANIFEST.json")})

    assert_history_unchanged(history_before)
    return summary


def cli() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--pilot", action="store_true")
    group.add_argument("--full", action="store_true")
    group.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    config = load_config()
    if args.dry_run:
        print(json.dumps({"status": "PASS", "contract": CONTRACT_VERSION, "pilot": config["pilot"], "full": config["full"]}, indent=2))
        return 0
    summary = generate("pilot" if args.pilot else "full")
    print(json.dumps(summary, indent=2, default=str))
    return 0 if summary["status"] in {"PILOT_PASS", "READY_FOR_ACTION_CONDITIONED_MODELING"} else 2


if __name__ == "__main__":
    raise SystemExit(cli())
