"""Deterministic paired grow-light intervention pilot for Smart Greenhouse PA1."""

from __future__ import annotations

import argparse
import csv
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd

import actuator_identifiability_audit as actuator_audit
import generate_pilot_scenarios as pilot_utils
from physics.config import ModelParameters, ParameterConfig, load_parameter_config
from physics.greenhouse import ActuatorState, GreenhouseState, WeatherForcing
from physics.simulator import (
    IntervalActuatorExposure,
    SimulationResult,
    actuator_schedule,
    create_initial_state,
    load_and_validate_weather_window,
    run_simulation,
)
from physics.validation import conservation_audit, run_causal_tests, validate_output_ranges


ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "targeted_intervention_v1.yaml"
FINAL_CONFIG_PATH = ROOT / "targeted_intervention_v1_final.yaml"
WEATHER_PATH = ROOT / "nha_trang_weather_2018_2025.csv"
V2_MANIFEST_PATH = ROOT / "final_approved_parameter_sets_v2.csv"
CANONICAL_INDEX_PATH = ROOT / "full_dataset_index.csv"
FULL_AUDIT_DIR = ROOT / "artifacts" / "actuator_identifiability_audit"
EXECUTED_NOTEBOOK_PATH = (
    ROOT
    / "notebooks"
    / "05_actuator_intervention_identifiability_audit_EXECUTED_FULL.ipynb"
)
DEFAULT_OUTPUT_ROOT = ROOT / "outputs" / "targeted_intervention_v1"

SENSORS = (
    "air_temperature",
    "air_humidity",
    "soil_temperature",
    "soil_moisture",
    "light_lux",
)
LEGACY_ACTUATORS = ("pump_state", "fan_state", "grow_light_state")
EXPOSURE_SECONDS = (
    "pump_on_seconds",
    "fan_on_seconds",
    "grow_light_on_seconds",
)
DUTY_FRACTIONS = (
    "pump_duty_fraction",
    "fan_duty_fraction",
    "grow_light_duty_fraction",
)
MODEL_VARIABLES = SENSORS + LEGACY_ACTUATORS + EXPOSURE_SECONDS + DUTY_FRACTIONS
PROVENANCE_COLUMNS = (
    "intervention_id",
    "pair_id",
    "scenario_id",
    "parameter_set_id",
    "window_id",
    "schedule_id",
    "split",
    "intervention_type",
    "is_control",
    "source_type",
    "exposure_interval_start",
    "exposure_interval_end",
)
TARGETED_COLUMNS = ("timestamp",) + MODEL_VARIABLES + PROVENANCE_COLUMNS
PHYSICS_TO_SENSOR = {
    "air_temperature": "temperature_inside_true",
    "air_humidity": "humidity_inside_true",
    "soil_temperature": "soil_temperature_inside_true",
    "soil_moisture": "soil_moisture_inside_true",
    "light_lux": "light_lux_inside_true",
}
EXPECTED_NOTEBOOK_05_READINESS = {
    "status": "TARGETED_DATA_REQUIRED",
    "execution_scope": "FULL",
    "reason": "Critical intervention support is absent for: ['grow_light_state'].",
    "per_actuator": {
        "pump_state": {
            "status": "SUPPORTED",
            "on_fraction": 0.08333333333333333,
            "minimum_direction_transition_count": 87640,
            "clean_3h_event_count": 111770,
            "sample_weighted_overlap_fraction": 0.9991527841168416,
        },
        "fan_state": {
            "status": "SUPPORTED",
            "on_fraction": 0.2208837288909174,
            "minimum_direction_transition_count": 31092,
            "clean_3h_event_count": 34998,
            "sample_weighted_overlap_fraction": 0.25,
        },
        "grow_light_state": {
            "status": "TARGETED_DATA_REQUIRED",
            "on_fraction": 0.0,
            "minimum_direction_transition_count": 0,
            "clean_3h_event_count": 0,
            "sample_weighted_overlap_fraction": 0.0,
        },
    },
}


class TargetedInterventionError(RuntimeError):
    """Raised when a scientific or reproducibility gate fails."""


@dataclass(frozen=True)
class Episode:
    episode_id: str
    day_offset: int
    start_second_of_day: int
    duration_s: int
    time_stratum: str

    def bounds(self, score_start: datetime) -> tuple[datetime, datetime]:
        start = score_start + timedelta(
            days=self.day_offset, seconds=self.start_second_of_day
        )
        return start, start + timedelta(seconds=self.duration_s)


@dataclass(frozen=True)
class Window:
    window_id: str
    split: str
    simulation_start: datetime
    score_start: datetime


@dataclass(frozen=True)
class Schedule:
    schedule_id: str
    intervention_type: str
    episodes: tuple[Episode, ...]


@dataclass(frozen=True)
class PilotConfig:
    dataset_stage: str
    seed: int
    internal_timestep_s: int
    output_interval_s: int
    warmup_days: int
    scored_days: int
    selected_development_scenarios: int
    windows: tuple[Window, ...]
    schedules: tuple[Schedule, ...]
    readiness_heuristics: Mapping[str, Any]
    raw: Mapping[str, Any]


class GrowLightControlPolicy:
    """Keep baseline pump/fan logic and assign only grow-light intervention."""

    def __init__(self, score_start: datetime, episodes: Sequence[Episode]) -> None:
        self.score_start = score_start
        self.episodes = tuple(episodes)

    def grow_light_state(self, timestamp: datetime) -> int:
        return int(
            any(
                start <= timestamp < end
                for start, end in (
                    episode.bounds(self.score_start) for episode in self.episodes
                )
            )
        )

    def __call__(
        self,
        timestamp: datetime,
        state: GreenhouseState,
        weather: WeatherForcing,
        parameters: ModelParameters,
    ) -> ActuatorState:
        baseline = actuator_schedule(timestamp, state, weather, parameters)
        return replace(
            baseline,
            grow_light_state=self.grow_light_state(timestamp),
        )


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical_hash(payload: Any) -> str:
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def _json_default(value: Any) -> str:
    if isinstance(value, datetime):
        return value.isoformat(timespec="minutes")
    if isinstance(value, Path):
        return str(value)
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def write_json_atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(
            payload,
            indent=2,
            sort_keys=True,
            ensure_ascii=True,
            default=_json_default,
        )
        + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def write_csv_atomic(
    path: Path, rows: Iterable[Mapping[str, Any]], columns: Sequence[str]
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(path)


def load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise TargetedInterventionError(f"Missing required JSON file: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise TargetedInterventionError(f"Expected JSON object: {path}")
    return payload


def _json_outputs_from_notebook(path: Path) -> list[dict[str, Any]]:
    try:
        import nbformat
    except ImportError as exc:  # pragma: no cover - project test dependency
        raise TargetedInterventionError("nbformat is required for evidence audit") from exc

    notebook = nbformat.read(path, as_version=4)
    payloads: list[dict[str, Any]] = []
    errors = []
    for cell in notebook.cells:
        if cell.cell_type != "code":
            continue
        for output in cell.get("outputs", []):
            if output.get("output_type") == "error":
                errors.append(output.get("ename", "UNKNOWN"))
            candidates: list[str] = []
            if output.get("output_type") == "stream":
                candidates.append(str(output.get("text", "")))
            data = output.get("data", {})
            if "text/plain" in data:
                value = data["text/plain"]
                candidates.append("".join(value) if isinstance(value, list) else str(value))
            for candidate in candidates:
                text = candidate.strip()
                if not text.startswith("{"):
                    continue
                try:
                    parsed = json.loads(text)
                except json.JSONDecodeError:
                    continue
                if isinstance(parsed, dict):
                    payloads.append(parsed)
    if errors:
        raise TargetedInterventionError(
            f"Executed Notebook 05 contains error outputs: {errors}"
        )
    return payloads


def _compare_value(
    label: str, notebook_value: Any, artifact_value: Any, mismatches: list[dict[str, Any]]
) -> None:
    if isinstance(notebook_value, float) or isinstance(artifact_value, float):
        try:
            equal = math.isclose(
                float(notebook_value), float(artifact_value), rel_tol=0.0, abs_tol=1e-12
            )
        except (TypeError, ValueError):
            equal = False
    else:
        equal = notebook_value == artifact_value
    if not equal:
        mismatches.append(
            {
                "field": label,
                "executed_notebook_value": notebook_value,
                "artifact_value": artifact_value,
            }
        )


def verify_notebook05_full_evidence(
    notebook_path: Path = EXECUTED_NOTEBOOK_PATH,
    artifact_dir: Path = FULL_AUDIT_DIR,
) -> dict[str, Any]:
    """Cross-check executed FULL notebook outputs and persisted artifacts."""

    if not notebook_path.is_file():
        raise TargetedInterventionError(
            f"Missing executed Notebook 05 evidence: {notebook_path}"
        )
    manifest_path = artifact_dir / "actuator_audit_manifest.json"
    readiness_path = artifact_dir / "actuator_readiness.json"
    temporal_path = artifact_dir / "actuator_temporal_semantics.json"
    manifest = load_json(manifest_path)
    readiness = load_json(readiness_path)
    temporal = load_json(temporal_path)
    payloads = _json_outputs_from_notebook(notebook_path)
    summaries = [
        item
        for item in payloads
        if item.get("execution_mode") == "FULL"
        and "active_development_scenarios" in item
    ]
    readiness_outputs = [
        item
        for item in payloads
        if item.get("status") == "TARGETED_DATA_REQUIRED"
        and "per_actuator" in item
    ]
    if not summaries or not readiness_outputs:
        raise TargetedInterventionError(
            "Executed Notebook 05 lacks the FULL summary or readiness output."
        )
    summary = summaries[-1]
    notebook_readiness = readiness_outputs[-1]
    mismatches: list[dict[str, Any]] = []
    checks = {
        "execution_mode": (summary.get("execution_mode"), manifest.get("execution_mode")),
        "development_scenarios": (
            summary.get("development_scenarios"),
            len(manifest.get("development_scenario_ids", [])),
        ),
        "active_development_scenarios": (
            summary.get("active_development_scenarios"),
            len(manifest.get("active_development_scenario_ids", [])),
        ),
        "temporal_semantics_verified": (
            summary.get("temporal_semantics_verified"), temporal.get("verified")
        ),
        "held_out_csv_loaded": (
            summary.get("held_out_csv_loaded"), manifest.get("held_out_csv_loaded")
        ),
        "final_tests_executed": (
            summary.get("final_tests_executed"), manifest.get("final_tests_executed")
        ),
        "model_training_executed": (
            summary.get("model_training_executed"), manifest.get("model_training_executed")
        ),
        "overall_readiness": (
            summary.get("action_conditioned_model_readiness"), readiness.get("status")
        ),
    }
    for label, values in checks.items():
        _compare_value(label, values[0], values[1], mismatches)
    for actuator, expected in EXPECTED_NOTEBOOK_05_READINESS["per_actuator"].items():
        notebook_values = notebook_readiness.get("per_actuator", {}).get(actuator, {})
        artifact_values = readiness.get("per_actuator", {}).get(actuator, {})
        for field, expected_value in expected.items():
            _compare_value(
                f"{actuator}.{field}.notebook_vs_artifact",
                notebook_values.get(field),
                artifact_values.get(field),
                mismatches,
            )
            _compare_value(
                f"{actuator}.{field}.artifact_vs_expected",
                artifact_values.get(field),
                expected_value,
                mismatches,
            )
    _compare_value(
        "readiness.reason.notebook_vs_artifact",
        notebook_readiness.get("reason"),
        readiness.get("reason"),
        mismatches,
    )
    _compare_value(
        "readiness.reason.artifact_vs_expected",
        readiness.get("reason"),
        EXPECTED_NOTEBOOK_05_READINESS["reason"],
        mismatches,
    )
    if mismatches:
        raise TargetedInterventionError(
            "Notebook 05 FULL evidence mismatch: " + json.dumps(mismatches)
        )
    return {
        "NOTEBOOK_05_EXECUTION_VERIFIED": "YES",
        "NOTEBOOK_05_ARTIFACT_CONSISTENCY": "PASS",
        "executed_notebook": str(notebook_path),
        "executed_notebook_sha256": sha256_file(notebook_path),
        "artifact_directory": str(artifact_dir),
        "manifest_sha256": sha256_file(manifest_path),
        "readiness_sha256": sha256_file(readiness_path),
        "readiness": readiness,
    }


def load_pilot_config(path: Path = CONFIG_PATH) -> PilotConfig:
    raw = load_json(path)
    if raw.get("execution_scope") not in {
        "BOUNDED_PILOT",
        "BOUNDED_TARGETED_GENERATION",
    }:
        raise TargetedInterventionError("Targeted execution must remain bounded")
    dataset_stage = str(raw.get("dataset_stage", "PILOT"))
    if dataset_stage not in {"PILOT", "FINAL_TARGETED_DATASET"}:
        raise TargetedInterventionError(f"Unsupported targeted dataset stage: {dataset_stage}")
    timestep = int(raw["internal_timestep_s"])
    output_interval = int(raw["output_interval_s"])
    if timestep <= 0 or output_interval % timestep != 0:
        raise TargetedInterventionError("Internal timestep must divide output interval")
    windows = tuple(
        Window(
            window_id=str(item["window_id"]),
            split=str(item["split"]),
            simulation_start=datetime.fromisoformat(item["simulation_start"]),
            score_start=datetime.fromisoformat(item["score_start"]),
        )
        for item in raw["windows"]
    )
    if {window.split for window in windows} != {"TRAIN", "VALIDATION"}:
        raise TargetedInterventionError("Pilot requires TRAIN and VALIDATION windows")
    warmup_days = int(raw["warmup_days"])
    scored_days = int(raw["scored_days"])
    for window in windows:
        if window.score_start != window.simulation_start + timedelta(days=warmup_days):
            raise TargetedInterventionError(f"Warm-up mismatch: {window.window_id}")
        if window.split == "TRAIN" and not 2018 <= window.score_start.year <= 2023:
            raise TargetedInterventionError("TRAIN window outside 2018-2023")
        if window.split == "VALIDATION" and window.score_start.year != 2024:
            raise TargetedInterventionError("VALIDATION window must use 2024")
    schedules: list[Schedule] = []
    for schedule_id, item in raw["schedules"].items():
        episodes = tuple(Episode(**episode) for episode in item["episodes"])
        previous_end: datetime | None = None
        anchor = datetime(2000, 1, 1)
        for episode in sorted(episodes, key=lambda value: value.bounds(anchor)[0]):
            start, end = episode.bounds(anchor)
            if episode.start_second_of_day % timestep or episode.duration_s % timestep:
                raise TargetedInterventionError(
                    f"Episode {episode.episode_id} is not timestep aligned"
                )
            if episode.day_offset < 0 or end > anchor + timedelta(days=scored_days):
                raise TargetedInterventionError(
                    f"Episode {episode.episode_id} exceeds scored window"
                )
            if previous_end is not None and start < previous_end:
                raise TargetedInterventionError("Grow-light episodes overlap")
            previous_end = end
        schedules.append(
            Schedule(
                schedule_id=str(schedule_id),
                intervention_type=str(item["intervention_type"]),
                episodes=episodes,
            )
        )
    schedule_ids = {schedule.schedule_id for schedule in schedules}
    if "control_off" not in schedule_ids or len(schedule_ids) < 2:
        raise TargetedInterventionError(
            "Targeted generation requires one control and at least one intervention"
        )
    if any(
        schedule.schedule_id != "control_off" and not schedule.episodes
        for schedule in schedules
    ):
        raise TargetedInterventionError("Every intervention schedule needs episodes")
    return PilotConfig(
        dataset_stage=dataset_stage,
        seed=int(raw["seed"]),
        internal_timestep_s=timestep,
        output_interval_s=output_interval,
        warmup_days=warmup_days,
        scored_days=scored_days,
        selected_development_scenarios=int(raw["selected_development_scenarios"]),
        windows=windows,
        schedules=tuple(schedules),
        readiness_heuristics=dict(raw["readiness_heuristics"]),
        raw=raw,
    )


def read_v2_manifest(path: Path = V2_MANIFEST_PATH) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    if len(rows) != 24 or len({row["parameter_set_id"] for row in rows}) != 24:
        raise TargetedInterventionError("V2 manifest is not the locked 24-set manifest")
    return rows


def read_canonical_index(path: Path = CANONICAL_INDEX_PATH) -> dict[str, dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    if len(rows) != 24 or len({row["parameter_set_id"] for row in rows}) != 24:
        raise TargetedInterventionError("Canonical V2 index is not the locked 24-set index")
    if any(row.get("validation_status") != "PASS" for row in rows):
        raise TargetedInterventionError("Canonical V2 index contains a non-PASS scenario")
    return {row["parameter_set_id"]: row for row in rows}


def load_canonical_reference(
    index_row: Mapping[str, str], required_timestamps: set[str]
) -> dict[str, dict[str, str]]:
    """Load only requested states from one immutable full-horizon physics trace."""

    physics_path = resolve_config_path(index_row["physics_file"])
    if sha256_file(physics_path) != index_row["physics_hash"]:
        raise TargetedInterventionError(
            f"Canonical physics hash mismatch: {index_row['parameter_set_id']}"
        )
    selected: dict[str, dict[str, str]] = {}
    with physics_path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["timestamp"] in required_timestamps:
                selected[row["timestamp"]] = row
    missing = required_timestamps.difference(selected)
    if missing:
        raise TargetedInterventionError(
            f"Canonical trace is missing requested timestamps: {sorted(missing)[:3]}"
        )
    return selected


def canonical_state(row: Mapping[str, str]) -> GreenhouseState:
    return GreenhouseState(
        temperature_inside_c=float(row["temperature_inside_true"]),
        vapor_density_inside_kg_m3=float(row["vapor_density_inside_true"]),
        soil_temperature_c=float(row["soil_temperature_inside_true"]),
        soil_moisture_theta=float(row["soil_moisture_inside_true"]),
    )


def validate_canonical_control_reproduction(
    result: SimulationResult,
    reference: Mapping[str, Mapping[str, str]],
    *,
    absolute_tolerance: float = 1.0e-10,
) -> dict[str, Any]:
    mappings = {
        "temperature_inside_true": "temperature_inside_true",
        "humidity_inside_true": "humidity_inside_true",
        "vapor_density_inside_true": "vapor_density_inside_true",
        "soil_temperature_inside_true": "soil_temperature_inside_true",
        "soil_moisture_inside_true": "soil_moisture_inside_true",
        "light_lux_inside_true": "light_lux_inside_true",
    }
    maximum_difference = 0.0
    control_mismatches = 0
    for row in result.rows:
        expected = reference[str(row["timestamp"])]
        for actual_name, expected_name in mappings.items():
            maximum_difference = max(
                maximum_difference,
                abs(float(row[actual_name]) - float(expected[expected_name])),
            )
        for actuator in LEGACY_ACTUATORS:
            control_mismatches += int(int(row[actuator]) != int(expected[actuator]))
    status = (
        "PASS"
        if maximum_difference <= absolute_tolerance and control_mismatches == 0
        else "FAIL"
    )
    return {
        "status": status,
        "rows_compared": len(result.rows),
        "maximum_absolute_state_difference": maximum_difference,
        "actuator_boundary_mismatches": control_mismatches,
        "absolute_tolerance": absolute_tolerance,
    }


def select_development_scenarios(
    manifest_rows: Sequence[Mapping[str, str]],
    development_ids: Sequence[str],
    count: int = 2,
) -> list[str]:
    """Select a central config followed by deterministic maximin contrasts."""

    if count < 2 or count > len(development_ids):
        raise TargetedInterventionError("Scenario selection count is outside development set")
    held = {row["parameter_set_id"]: row for row in manifest_rows}
    rows = [held[identifier] for identifier in development_ids if identifier in held]
    if len(rows) != len(development_ids):
        raise TargetedInterventionError("Development IDs are missing from V2 manifest")
    axes = ("C_d", "eta_s", "C_s_J_K", "irrigation_flow_L_h", "ET_scale")
    values = {axis: [float(row[axis]) for row in rows] for axis in axes}

    def vector(row: Mapping[str, str]) -> tuple[float, ...]:
        normalized: list[float] = []
        for axis in axes:
            minimum, maximum = min(values[axis]), max(values[axis])
            width = maximum - minimum
            normalized.append((float(row[axis]) - minimum) / width if width else 0.5)
        return tuple(normalized)

    vectors = {row["parameter_set_id"]: vector(row) for row in rows}
    central = min(
        vectors,
        key=lambda identifier: (
            sum((value - 0.5) ** 2 for value in vectors[identifier]),
            identifier,
        ),
    )
    selected = [central]
    while len(selected) < count:
        candidate = max(
            (identifier for identifier in vectors if identifier not in selected),
            key=lambda identifier: (
                min(
                    sum(
                        (left - right) ** 2
                        for left, right in zip(
                            vectors[identifier], vectors[chosen]
                        )
                    )
                    for chosen in selected
                ),
                identifier,
            ),
        )
        selected.append(candidate)
    return selected


def resolve_config_path(value: str) -> Path:
    path = Path(value.replace("\\", "/"))
    return path if path.is_absolute() else ROOT / path


def load_verified_parameters(row: Mapping[str, str]) -> tuple[ParameterConfig, str]:
    path = resolve_config_path(row["config_file"])
    config = load_parameter_config(path)
    actual = pilot_utils.canonical_hash(pilot_utils.model_value_payload(config))
    if actual != row["config_hash"]:
        raise TargetedInterventionError(
            f"V2 config hash mismatch for {row['parameter_set_id']}"
        )
    return config, actual


def forcing_hash(weather: Sequence[WeatherForcing]) -> str:
    return canonical_hash([asdict(item) for item in weather])


def exposure_to_dict(exposure: IntervalActuatorExposure) -> dict[str, float | str | int]:
    return {
        **asdict(exposure),
        "pump_duty_fraction": exposure.duty_fraction("pump"),
        "fan_duty_fraction": exposure.duty_fraction("fan"),
        "grow_light_duty_fraction": exposure.duty_fraction("grow_light"),
    }


def targeted_rows(
    result: SimulationResult,
    *,
    warmup_hours: int,
    run_metadata: Mapping[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if len(result.rows) != len(result.interval_actuator_exposures):
        raise TargetedInterventionError("Physics rows and interval exposures are misaligned")
    model_rows: list[dict[str, Any]] = []
    debug_rows: list[dict[str, Any]] = []
    for physics_row, exposure in zip(
        result.rows[warmup_hours:],
        result.interval_actuator_exposures[warmup_hours:],
    ):
        exposure_values = exposure_to_dict(exposure)
        if physics_row["timestamp"] != exposure.timestamp:
            raise TargetedInterventionError("Exposure timestamp does not match physics row")
        row: dict[str, Any] = {"timestamp": physics_row["timestamp"]}
        row.update(
            {
                target: float(physics_row[source])
                for target, source in PHYSICS_TO_SENSOR.items()
            }
        )
        row.update({name: int(physics_row[name]) for name in LEGACY_ACTUATORS})
        row.update({name: float(exposure_values[name]) for name in EXPOSURE_SECONDS})
        row.update({name: float(exposure_values[name]) for name in DUTY_FRACTIONS})
        row.update(run_metadata)
        row["exposure_interval_start"] = exposure.timestamp
        row["exposure_interval_end"] = exposure.interval_end_timestamp
        model_rows.append(row)
        debug_rows.append(
            {
                **physics_row,
                **exposure_values,
                **run_metadata,
            }
        )
    return model_rows, debug_rows


def _state_vector(row: Mapping[str, Any]) -> tuple[float, ...]:
    return tuple(float(row[name]) for name in SENSORS)


def validate_targeted_run(
    rows: Sequence[Mapping[str, Any]],
    result: SimulationResult,
    parameters: ModelParameters,
    expected_rows: int,
) -> dict[str, Any]:
    failures: list[str] = []
    if len(rows) != expected_rows:
        failures.append(f"expected {expected_rows} scored rows, found {len(rows)}")
    timestamps = [datetime.fromisoformat(str(row["timestamp"])) for row in rows]
    if any(right - left != timedelta(hours=1) for left, right in zip(timestamps, timestamps[1:])):
        failures.append("timestamps are not continuous hourly")
    for row in rows:
        for name in SENSORS + EXPOSURE_SECONDS + DUTY_FRACTIONS:
            if not math.isfinite(float(row[name])):
                failures.append(f"non-finite {name}")
        for name in LEGACY_ACTUATORS:
            if int(row[name]) not in (0, 1):
                failures.append(f"non-binary {name}")
        for name in EXPOSURE_SECONDS:
            if not 0.0 <= float(row[name]) <= parameters.simulation.output_interval_s:
                failures.append(f"exposure outside interval: {name}")
        for name in DUTY_FRACTIONS:
            if not 0.0 <= float(row[name]) <= 1.0:
                failures.append(f"duty outside [0,1]: {name}")
    output_validation = validate_output_ranges(result, parameters)
    conservation = conservation_audit(result, parameters)
    causal = run_causal_tests(parameters)
    if output_validation["status"] != "PASS":
        failures.append("physics output validation failed")
    if conservation["status"] != "PASS":
        failures.append("conservation audit failed")
    if causal["status"] != "PASS":
        failures.append("controlled physics checks failed")
    scored_physics = result.rows[-expected_rows:]
    soil_max = max(float(row["soil_temperature_inside_true"]) for row in scored_physics)
    saturated = sum(float(row["humidity_inside_true"]) >= 100.0 - 1e-9 for row in scored_physics)
    if soil_max > 40.0:
        failures.append(f"soil temperature guard exceeded: {soil_max}")
    return {
        "status": "PASS" if not failures else "FAIL",
        "failures": sorted(set(failures)),
        "rows": len(rows),
        "soil_temperature_max_c": soil_max,
        "rh_saturated_rows": saturated,
        "rh_saturation_fraction": saturated / expected_rows,
        "rh_saturation_interpretation": (
            "STRESSFUL_WINDOW_DIAGNOSTIC"
            if saturated
            else "NO_SATURATION_IN_SCORED_WINDOW"
        ),
        "physics_output_status": output_validation["status"],
        "conservation_status": conservation["status"],
        "causal_checks_status": causal["status"],
    }


def validate_pair(
    control_rows: Sequence[Mapping[str, Any]],
    intervention_rows: Sequence[Mapping[str, Any]],
    control_result: SimulationResult,
    intervention_result: SimulationResult,
    weather_hash_control: str,
    weather_hash_intervention: str,
    config_hash_control: str,
    config_hash_intervention: str,
) -> dict[str, Any]:
    failures: list[str] = []
    if asdict(control_result.initial_state) != asdict(intervention_result.initial_state):
        failures.append("paired initial states differ")
    if weather_hash_control != weather_hash_intervention:
        failures.append("paired weather forcing differs")
    if config_hash_control != config_hash_intervention:
        failures.append("paired parameter configuration differs")
    if _state_vector(control_rows[0]) != _state_vector(intervention_rows[0]):
        failures.append("paired scored-window initial states differ after warm-up")
    if any(
        float(left["pump_on_seconds"]) != float(right["pump_on_seconds"])
        for left, right in zip(control_rows, intervention_rows)
    ):
        failures.append("state-independent pump schedule differs within pair")
    on_positions = [
        index
        for index, row in enumerate(intervention_rows)
        if float(row["grow_light_on_seconds"]) > 0.0
    ]
    if not on_positions:
        failures.append("intervention contains no grow-light exposure")
        light_delta = 0.0
    else:
        light_delta = float(
            np.mean(
                [
                    float(intervention_rows[index]["light_lux"])
                    - float(control_rows[index]["light_lux"])
                    for index in on_positions
                ]
            )
        )
        if light_delta <= 0.0:
            failures.append("grow-light ON has no positive illuminance response")
    temperature_differences = [
        float(right["air_temperature"]) - float(left["air_temperature"])
        for left, right in zip(control_rows, intervention_rows)
    ]
    return {
        "status": "PASS" if not failures else "FAIL",
        "failures": failures,
        "initial_state_equal": asdict(control_result.initial_state)
        == asdict(intervention_result.initial_state),
        "score_start_state_equal": _state_vector(control_rows[0])
        == _state_vector(intervention_rows[0]),
        "weather_equal": weather_hash_control == weather_hash_intervention,
        "parameter_config_equal": config_hash_control == config_hash_intervention,
        "declared_policy_difference": "grow_light_state assignment only",
        "fan_realization_may_diverge": True,
        "grow_light_on_rows": len(on_positions),
        "mean_light_lux_difference_during_on": light_delta,
        "max_air_temperature_difference_c": max(temperature_differences),
        "min_air_temperature_difference_c": min(temperature_differences),
    }


def build_audit_frames(
    rows_by_run: Mapping[str, Sequence[Mapping[str, Any]]]
) -> dict[tuple[str, str], pd.DataFrame]:
    frames: dict[tuple[str, str], pd.DataFrame] = {}
    for run_id, rows in rows_by_run.items():
        frame = pd.DataFrame(rows)
        frame["timestamp"] = pd.to_datetime(frame["timestamp"])
        split = str(frame["split"].iloc[0])
        frames[(split, run_id)] = frame.reset_index(drop=True)
    return frames


def natural_light_overlap_frames(
    frames: Mapping[tuple[str, str], pd.DataFrame], canopy_lux_gain: float
) -> dict[tuple[str, str], pd.DataFrame]:
    """Remove the contemporaneous grow-light lux gain for overlap diagnostics."""

    adjusted: dict[tuple[str, str], pd.DataFrame] = {}
    for key, frame in frames.items():
        copy = frame.copy()
        copy["light_lux"] = (
            copy["light_lux"] - copy["grow_light_state"] * canopy_lux_gain
        ).clip(lower=0.0)
        adjusted[key] = copy
    return adjusted


def targeted_readiness(
    frames: Mapping[tuple[str, str], pd.DataFrame],
    events: pd.DataFrame,
    overlap: pd.DataFrame,
    run_manifest: Sequence[Mapping[str, Any]],
    pair_reports: Sequence[Mapping[str, Any]],
    schedules: Sequence[Schedule],
    dataset_stage: str,
    heuristics: Mapping[str, Any],
) -> dict[str, Any]:
    structural_failures: list[str] = []
    final_failures: list[str] = []
    evidence: dict[str, Any] = {}
    for split in ("TRAIN", "VALIDATION"):
        split_frames = [frame for (name, _), frame in frames.items() if name == split]
        on_count = int(sum(frame["grow_light_state"].sum() for frame in split_frames))
        subset = events.loc[
            (events["split"] == split)
            & (events["actuator"] == "grow_light_state")
        ]
        off_on = int((subset["direction"] == "01").sum())
        on_off = int((subset["direction"] == "10").sum())
        clean_1h = int(subset["clean_1h"].sum())
        clean_3h = int(subset["clean_3h"].sum())
        evidence[split] = {
            "on_count": on_count,
            "off_to_on": off_on,
            "on_to_off": on_off,
            "clean_1h": clean_1h,
            "clean_3h": clean_3h,
        }
        grow_overlap = overlap.loc[
            (overlap["split"] == split)
            & (overlap["actuator"] == "grow_light_state")
        ]
        if len(grow_overlap) != 1:
            structural_failures.append(f"{split} grow-light overlap row is missing")
            overlap_fraction = 0.0
            weighted_overlap = 0.0
        else:
            overlap_fraction = float(grow_overlap.iloc[0]["overlap_fraction"])
            weighted_overlap = float(
                grow_overlap.iloc[0]["sample_weighted_overlap_fraction"]
            )
        evidence[split].update(
            {
                "overlap_fraction": overlap_fraction,
                "sample_weighted_overlap_fraction": weighted_overlap,
            }
        )
        if min(on_count, off_on, on_off, clean_1h, clean_3h) <= 0:
            structural_failures.append(
                f"{split} lacks required grow-light structural support"
            )
    supported_scenarios = {
        str(row["scenario_id"])
        for row in run_manifest
        if row["schedule_id"] != "control_off"
        and int(row["grow_light_on_rows"]) > 0
    }
    supported_windows = {
        split: {
            str(row["window_id"])
            for row in run_manifest
            if row["split"] == split and row["schedule_id"] != "control_off"
        }
        for split in ("TRAIN", "VALIDATION")
    }
    supported_strata = {
        episode.time_stratum
        for schedule in schedules
        for episode in schedule.episodes
    }
    if len(supported_scenarios) < int(
        heuristics["minimum_underlying_scenarios_with_support"]
    ):
        structural_failures.append("insufficient underlying scenario support")
    if len(supported_strata) < int(heuristics["minimum_time_strata_with_support"]):
        structural_failures.append("insufficient time-of-day strata")
    if any(report["status"] != "PASS" for report in pair_reports):
        structural_failures.append("one or more paired validations failed")

    if dataset_stage == "FINAL_TARGETED_DATASET":
        minimum_windows = int(heuristics["minimum_windows_per_split"])
        minimum_direction = int(
            heuristics["minimum_direction_transitions_per_split"]
        )
        minimum_clean_1h = int(heuristics["minimum_clean_1h_events_per_split"])
        minimum_clean_3h = int(heuristics["minimum_clean_3h_events_per_split"])
        minimum_overlap = float(heuristics["minimum_overlap_fraction_per_split"])
        minimum_weighted = float(
            heuristics["minimum_sample_weighted_overlap_per_split"]
        )
        if len(pair_reports) < int(heuristics["minimum_intervention_pairs"]):
            final_failures.append("insufficient paired intervention comparisons")
        if sum(item["on_count"] for item in evidence.values()) < int(
            heuristics["minimum_total_grow_light_on_rows"]
        ):
            final_failures.append("insufficient grow-light ON rows")
        for split, values in evidence.items():
            if len(supported_windows[split]) < minimum_windows:
                final_failures.append(f"{split} has insufficient weather windows")
            if min(values["off_to_on"], values["on_to_off"]) < minimum_direction:
                final_failures.append(f"{split} has insufficient transition directions")
            if values["clean_1h"] < minimum_clean_1h:
                final_failures.append(f"{split} has insufficient clean +1h events")
            if values["clean_3h"] < minimum_clean_3h:
                final_failures.append(f"{split} has insufficient clean +3h events")
            if values["overlap_fraction"] < minimum_overlap:
                final_failures.append(f"{split} overlap fraction is below threshold")
            if values["sample_weighted_overlap_fraction"] < minimum_weighted:
                final_failures.append(
                    f"{split} sample-weighted overlap is below threshold"
                )

    pilot_readiness = "PILOT_PASS" if not structural_failures else "PILOT_FAIL"
    if dataset_stage == "PILOT":
        final_status = "MORE_TARGETED_DATA_REQUIRED"
        final_failures.append(
            "bounded pilot is a pipeline/support proof, not the final targeted dataset"
        )
        status = pilot_readiness
    else:
        final_failures = structural_failures + final_failures
        final_status = (
            "READY_FOR_ACTION_CONDITIONED_MODELING"
            if not final_failures
            else "MORE_TARGETED_DATA_REQUIRED"
        )
        status = final_status
    return {
        "status": status,
        "dataset_stage": dataset_stage,
        "scope": "TARGETED_INTERVENTION_V1_QUANTITATIVE_READINESS",
        "pilot_readiness": pilot_readiness,
        "final_targeted_dataset_readiness": final_status,
        "structural_failures": structural_failures,
        "final_readiness_failures": final_failures,
        "readiness_heuristics": dict(heuristics),
        "grow_light_support": evidence,
        "underlying_scenarios_with_support": sorted(supported_scenarios),
        "windows_with_support": {
            split: sorted(values) for split, values in supported_windows.items()
        },
        "intervention_pairs": len(pair_reports),
        "time_strata_with_support": sorted(supported_strata),
        "overlap_conditioning": (
            "natural-light context removes contemporaneous grow-light lux gain; "
            "hour-of-day remains audit-only"
        ),
        "causal_claim": False,
        "model_training_executed": False,
        "final_tests_executed": False,
        "llm_used": False,
        "mpc_implemented": False,
    }


def snapshot_canonical_inputs() -> dict[str, str]:
    paths = (
        CANONICAL_INDEX_PATH,
        V2_MANIFEST_PATH,
        ROOT / "final_approved_parameter_sets_v2.yaml",
    )
    return {str(path.relative_to(ROOT)): sha256_file(path) for path in paths}


def _run_targeted_experiment(
    *,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    config_path: Path = CONFIG_PATH,
) -> dict[str, Any]:
    started = datetime.now()
    evidence = verify_notebook05_full_evidence()
    config = load_pilot_config(config_path)
    canonical_before = snapshot_canonical_inputs()
    manifest_rows = read_v2_manifest()
    canonical_index = read_canonical_index()
    full_manifest = load_json(FULL_AUDIT_DIR / "actuator_audit_manifest.json")
    development_ids = list(full_manifest["development_scenario_ids"])
    held_out_ids = set(full_manifest["held_out_scenario_ids_provenance_only"])
    selected_ids = select_development_scenarios(
        manifest_rows,
        development_ids,
        config.selected_development_scenarios,
    )
    if held_out_ids.intersection(selected_ids):
        raise TargetedInterventionError("Held-out scenario selected for pilot")
    rows_by_id = {row["parameter_set_id"]: row for row in manifest_rows}
    schedule_by_id = {schedule.schedule_id: schedule for schedule in config.schedules}
    intervention_schedule_ids = sorted(
        identifier for identifier in schedule_by_id if identifier != "control_off"
    )
    phase_directory = "pilot" if config.dataset_stage == "PILOT" else "final"
    audit_leaf = "audit" if config.dataset_stage == "PILOT" else "final_audit"
    manifest_leaf = (
        "manifest" if config.dataset_stage == "PILOT" else "final_manifest"
    )
    total_days = config.warmup_days + config.scored_days
    warmup_hours = config.warmup_days * 24
    expected_scored_rows = config.scored_days * 24
    all_rows: dict[str, list[dict[str, Any]]] = {}
    run_reports: list[dict[str, Any]] = []
    pair_reports: list[dict[str, Any]] = []
    canopy_lux_gains: set[float] = set()

    for scenario_id in selected_ids:
        manifest_row = rows_by_id[scenario_id]
        index_row = canonical_index[scenario_id]
        if index_row["config_hash"] != manifest_row["config_hash"]:
            raise TargetedInterventionError(
                f"Canonical index/config mismatch for {scenario_id}"
            )
        source_config, source_config_hash = load_verified_parameters(manifest_row)
        base_parameters = source_config.to_model_parameters()
        canopy_lux_gains.add(float(base_parameters.grow_light.canopy_lux_gain))
        required_timestamps = {
            (window.simulation_start + timedelta(hours=offset)).isoformat(
                timespec="minutes"
            )
            for window in config.windows
            for offset in range(total_days * 24)
        }
        canonical_reference = load_canonical_reference(index_row, required_timestamps)
        for window in config.windows:
            weather, weather_quality = load_and_validate_weather_window(
                WEATHER_PATH, window.simulation_start, total_days
            )
            weather_digest = forcing_hash(weather)
            pair_id = f"{scenario_id}__{window.window_id}"
            initial_timestamp = window.simulation_start.isoformat(timespec="minutes")
            common_initial_state = canonical_state(canonical_reference[initial_timestamp])
            pair_runs: dict[str, tuple[list[dict[str, Any]], SimulationResult, dict[str, Any]]] = {}
            for schedule_id in ("control_off", *intervention_schedule_ids):
                schedule = schedule_by_id[schedule_id]
                intervention_id = f"{pair_id}__{schedule_id}"
                parameters = replace(
                    base_parameters,
                    simulation=replace(
                        base_parameters.simulation,
                        parameter_set_id=scenario_id,
                        simulation_id=intervention_id,
                        start_timestamp=window.simulation_start.isoformat(timespec="minutes"),
                        duration_days=total_days,
                        internal_timestep_s=config.internal_timestep_s,
                        output_interval_s=config.output_interval_s,
                    ),
                )
                policy = GrowLightControlPolicy(window.score_start, schedule.episodes)
                result = run_simulation(
                    weather,
                    parameters,
                    internal_timestep_s=config.internal_timestep_s,
                    weather_quality=weather_quality,
                    initial_state=common_initial_state,
                    control_policy=policy,
                    collect_interval_exposure=True,
                )
                metadata = {
                    "intervention_id": intervention_id,
                    "pair_id": pair_id,
                    "scenario_id": scenario_id,
                    "parameter_set_id": scenario_id,
                    "window_id": window.window_id,
                    "schedule_id": schedule_id,
                    "split": window.split,
                    "intervention_type": schedule.intervention_type,
                    "is_control": int(schedule_id == "control_off"),
                    "source_type": (
                        "synthetic_targeted_intervention_v1_pilot"
                        if config.dataset_stage == "PILOT"
                        else "synthetic_targeted_intervention_v1_final"
                    ),
                }
                rows, debug_rows = targeted_rows(
                    result,
                    warmup_hours=warmup_hours,
                    run_metadata=metadata,
                )
                validation = validate_targeted_run(
                    rows, result, parameters, expected_scored_rows
                )
                if schedule_id == "control_off":
                    reproduction = validate_canonical_control_reproduction(
                        result, canonical_reference
                    )
                    validation["canonical_control_reproduction"] = reproduction
                    if reproduction["status"] != "PASS":
                        validation["status"] = "FAIL"
                        validation["failures"].append(
                            "control does not reproduce canonical V2 trajectory"
                        )
                if validation["status"] != "PASS":
                    raise TargetedInterventionError(
                        f"Targeted run validation failed for {intervention_id}: {validation}"
                    )
                split_dir = output_root / phase_directory / window.split.lower()
                data_path = split_dir / f"{intervention_id}.csv"
                physics_path = (
                    output_root
                    / phase_directory
                    / "physics"
                    / f"{intervention_id}.csv"
                )
                write_csv_atomic(data_path, rows, TARGETED_COLUMNS)
                write_csv_atomic(physics_path, debug_rows, tuple(debug_rows[0]))
                report = {
                    **metadata,
                    "rows": len(rows),
                    "data_file": str(data_path.relative_to(ROOT)),
                    "data_sha256": sha256_file(data_path),
                    "physics_file": str(physics_path.relative_to(ROOT)),
                    "physics_sha256": sha256_file(physics_path),
                    "source_config_file": str(resolve_config_path(manifest_row["config_file"]).relative_to(ROOT)),
                    "source_config_hash": source_config_hash,
                    "weather_hash": weather_digest,
                    "initial_state": asdict(result.initial_state),
                    "initial_state_source": "canonical_full_horizon_physics_trace",
                    "grow_light_on_rows": sum(
                        float(row["grow_light_on_seconds"]) > 0.0 for row in rows
                    ),
                    "validation": validation,
                }
                run_reports.append(report)
                all_rows[intervention_id] = rows
                pair_runs[schedule_id] = (rows, result, report)

            control_rows, control_result, control_report = pair_runs["control_off"]
            for schedule_id in intervention_schedule_ids:
                intervention_rows, intervention_result, intervention_report = pair_runs[
                    schedule_id
                ]
                comparison_id = f"{pair_id}__{schedule_id}"
                pair_report = {
                    "pair_id": comparison_id,
                    "context_id": pair_id,
                    "intervention_schedule_id": schedule_id,
                    "scenario_id": scenario_id,
                    "window_id": window.window_id,
                    "split": window.split,
                    **validate_pair(
                        control_rows,
                        intervention_rows,
                        control_result,
                        intervention_result,
                        control_report["weather_hash"],
                        intervention_report["weather_hash"],
                        control_report["source_config_hash"],
                        intervention_report["source_config_hash"],
                    ),
                }
                if pair_report["status"] != "PASS":
                    raise TargetedInterventionError(
                        f"Pair validation failed for {comparison_id}: {pair_report}"
                    )
                pair_reports.append(pair_report)

    frames = build_audit_frames(all_rows)
    if len(canopy_lux_gains) != 1:
        raise TargetedInterventionError(
            "Grow-light canopy lux gain changed across selected parameter configs"
        )
    overlap_frames = natural_light_overlap_frames(frames, canopy_lux_gains.pop())
    audit_config = actuator_audit.AuditConfig()
    usage = actuator_audit.actuator_usage_summary(frames)
    transitions = actuator_audit.actuator_transition_summary(frames)
    dwell, _ = actuator_audit.actuator_dwell_summary(frames)
    joint = actuator_audit.joint_action_coverage(frames)
    overlap_edges = actuator_audit.derive_overlap_edges(overlap_frames, audit_config)
    overlap = actuator_audit.state_conditioned_overlap(
        overlap_frames, overlap_edges
    )
    overlap["conditioning_semantics"] = (
        "NATURAL_LIGHT_CONTEXT_EXCLUDES_CONTEMPORANEOUS_GROW_LIGHT_GAIN"
    )
    events = actuator_audit.build_transition_events(frames)
    responses = actuator_audit.aggregate_response(events)
    clean_responses = actuator_audit.aggregate_response(events, clean=True)
    support = actuator_audit.support_by_scenario(frames, events)
    shift = actuator_audit.train_validation_shift(
        usage, transitions, joint, responses
    )
    readiness = targeted_readiness(
        frames,
        events,
        overlap,
        run_reports,
        pair_reports,
        config.schedules,
        config.dataset_stage,
        config.readiness_heuristics,
    )
    audit_dir = output_root / audit_leaf
    metrics = {
        "actuator_usage_summary.csv": usage,
        "actuator_transition_summary.csv": transitions,
        "actuator_dwell_time_summary.csv": dwell,
        "joint_action_coverage.csv": joint,
        "state_conditioned_action_overlap.csv": overlap,
        "actuator_transition_response.csv": responses,
        "clean_transition_response.csv": clean_responses,
        "actuator_support_by_scenario.csv": support,
        "train_validation_actuator_shift.csv": shift,
    }
    for filename, frame in metrics.items():
        write_csv_atomic(
            audit_dir / "metrics" / filename,
            frame.to_dict(orient="records"),
            tuple(frame.columns),
        )
    write_json_atomic(audit_dir / "targeted_readiness.json", readiness)
    write_json_atomic(audit_dir / "overlap_edges.json", overlap_edges)
    manifest_dir = output_root / manifest_leaf
    write_json_atomic(manifest_dir / "pair_validation.json", pair_reports)
    write_json_atomic(manifest_dir / "run_manifest.json", run_reports)
    canonical_after = snapshot_canonical_inputs()
    if canonical_after != canonical_before:
        raise TargetedInterventionError("Canonical V2 source files changed during pilot")
    summary = {
        "status": "PASS",
        "milestone": "TARGETED_ACTUATOR_INTERVENTION_DATASET_V1",
        "dataset_stage": config.dataset_stage,
        "execution_scope": config.raw["execution_scope"],
        "targeted_config_file": str(config_path.resolve().relative_to(ROOT)),
        "targeted_config_sha256": sha256_file(config_path),
        "seed": config.seed,
        "selected_scenarios": selected_ids,
        "held_out_paths_resolved": False,
        "held_out_csv_loaded": False,
        "final_tests_executed": False,
        "model_training_executed": False,
        "llm_used": False,
        "mpc_implemented": False,
        "windows": [asdict(window) for window in config.windows],
        "pairs": len(pair_reports),
        "runs": len(run_reports),
        "rows": sum(int(report["rows"]) for report in run_reports),
        "train_rows": sum(
            int(report["rows"]) for report in run_reports if report["split"] == "TRAIN"
        ),
        "validation_rows": sum(
            int(report["rows"])
            for report in run_reports
            if report["split"] == "VALIDATION"
        ),
        "notebook_05_evidence": evidence,
        "canonical_hashes_before_after": {
            "before": canonical_before,
            "after": canonical_after,
            "status": "PASS",
        },
        "model_variables": list(MODEL_VARIABLES),
        "provenance_columns": list(PROVENANCE_COLUMNS),
        "exposure_alignment": "row t exposure describes [t,t+1h)",
        "future_action_candidate": {
            "shape": "[B,3,3]",
            "semantics": (
                "three planned hourly duty vectors for [t,t+1h), [t+1h,t+2h), "
                "and [t+2h,t+3h); +1h consumes the first interval and +3h the full plan"
            ),
            "status": "CANDIDATE_FOR_NEXT_MILESTONE_NOT_RETROACTIVE_8_FEATURE_CHANGE",
        },
        "readiness": readiness,
        "runtime_started": started.isoformat(timespec="seconds"),
        "runtime_finished": datetime.now().isoformat(timespec="seconds"),
    }
    summary_name = (
        "targeted_intervention_v1_pilot_manifest.json"
        if config.dataset_stage == "PILOT"
        else "targeted_intervention_v1_final_manifest.json"
    )
    write_json_atomic(manifest_dir / summary_name, summary)
    if config.dataset_stage == "PILOT":
        write_json_atomic(
            manifest_dir / "targeted_intervention_v1_manifest.json", summary
        )
    return summary


def run_pilot(
    *,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    config_path: Path = CONFIG_PATH,
) -> dict[str, Any]:
    config = load_pilot_config(config_path)
    if config.dataset_stage != "PILOT":
        raise TargetedInterventionError("run_pilot requires the PILOT config")
    return _run_targeted_experiment(
        output_root=output_root,
        config_path=config_path,
    )


def run_final_targeted_dataset(
    *,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    config_path: Path = FINAL_CONFIG_PATH,
) -> dict[str, Any]:
    config = load_pilot_config(config_path)
    if config.dataset_stage != "FINAL_TARGETED_DATASET":
        raise TargetedInterventionError(
            "run_final_targeted_dataset requires the final targeted config"
        )
    return _run_targeted_experiment(
        output_root=output_root,
        config_path=config_path,
    )


def dry_run(config_path: Path = CONFIG_PATH) -> dict[str, Any]:
    evidence = verify_notebook05_full_evidence()
    config = load_pilot_config(config_path)
    manifest_rows = read_v2_manifest()
    development_ids = load_json(
        FULL_AUDIT_DIR / "actuator_audit_manifest.json"
    )["development_scenario_ids"]
    selected = select_development_scenarios(
        manifest_rows, development_ids, config.selected_development_scenarios
    )
    return {
        "status": "PASS",
        "execution": "DRY_RUN",
        "dataset_stage": config.dataset_stage,
        "notebook_05_evidence": evidence,
        "selected_scenarios": selected,
        "windows": [asdict(window) for window in config.windows],
        "expected_pairs": (
            len(selected) * len(config.windows) * (len(config.schedules) - 1)
        ),
        "expected_runs": len(selected) * len(config.windows) * len(config.schedules),
        "expected_scored_rows": (
            len(selected)
            * len(config.windows)
            * len(config.schedules)
            * config.scored_days
            * 24
        ),
        "full_generation_executed": False,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--pilot", action="store_true")
    mode.add_argument("--final-targeted", action="store_true")
    mode.add_argument("--dry-run", action="store_true")
    parser.add_argument("--final-config", action="store_true")
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.pilot:
        result = run_pilot(output_root=args.output_root)
    elif args.final_targeted:
        result = run_final_targeted_dataset(output_root=args.output_root)
    else:
        result = dry_run(FINAL_CONFIG_PATH if args.final_config else CONFIG_PATH)
    print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
