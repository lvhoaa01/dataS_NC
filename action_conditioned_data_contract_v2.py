"""Schema and temporal invariants for the action-conditioned V2 dataset."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

import numpy as np
import pandas as pd


CONTRACT_VERSION: Final = "action_conditioned_v2.0"
OBSERVATION_MODE: Final = "physics_true_state"
INTERVAL_SECONDS: Final = 3600

START_OBSERVATION_COLUMNS: Final = (
    "air_temperature_start",
    "air_humidity_start",
    "soil_temperature_start",
    "soil_moisture_start",
    "light_lux_start",
)

ASSIGNED_PLAN_COLUMNS: Final = (
    "assigned_pump_duty_fraction",
    "assigned_fan_duty_fraction",
    "assigned_grow_light_duty_fraction",
)

REALIZED_ON_SECONDS_COLUMNS: Final = (
    "pump_on_seconds",
    "fan_on_seconds",
    "grow_light_on_seconds",
)

REALIZED_DUTY_COLUMNS: Final = (
    "pump_duty_fraction",
    "fan_duty_fraction",
    "grow_light_duty_fraction",
)

END_OBSERVATION_COLUMNS: Final = (
    "air_temperature_end",
    "air_humidity_end",
    "soil_temperature_end",
    "soil_moisture_end",
    "light_lux_end",
)

INTERVAL_DIAGNOSTIC_COLUMNS: Final = ("light_lux_interval_mean",)

PROVENANCE_COLUMNS: Final = (
    "run_id",
    "scenario_id",
    "parameter_set_id",
    "window_id",
    "pair_id",
    "control_run_id",
    "intervention_run_id",
    "schedule_id",
    "declared_intervention",
    "pair_role",
    "split",
    "time_stratum",
    "is_scored",
    "source_type",
    "assigned_plan_known_at_start",
    "override_reason",
    "simulator_sha256",
    "configuration_hash",
    "weather_hash",
    "temporal_contract_version",
    "observation_mode",
)

REQUIRED_COLUMNS: Final = (
    "timestamp_start",
    "timestamp_end",
    *START_OBSERVATION_COLUMNS,
    *ASSIGNED_PLAN_COLUMNS,
    *REALIZED_ON_SECONDS_COLUMNS,
    *REALIZED_DUTY_COLUMNS,
    *END_OBSERVATION_COLUMNS,
    *INTERVAL_DIAGNOSTIC_COLUMNS,
    *PROVENANCE_COLUMNS,
)

# Only these columns may be offered as future controls to an action-conditioned
# model. Realized exposure belongs to historical evidence after the interval.
FUTURE_ACTION_FEATURES: Final = ASSIGNED_PLAN_COLUMNS
FORBIDDEN_FUTURE_FEATURES: Final = (
    *REALIZED_ON_SECONDS_COLUMNS,
    *REALIZED_DUTY_COLUMNS,
    *INTERVAL_DIAGNOSTIC_COLUMNS,
)

PHYSICS_ONLY_FORBIDDEN_MODEL_FEATURES: Final = (
    "vpd_inside",
    "vapor_density_inside",
    "evapotranspiration_rate",
    "ventilation_rate",
    "water_stress_coefficient",
    "condensation_rate",
    "drainage_rate",
    "air_density",
    "solar_inside",
)

WEATHER_FORBIDDEN_MODEL_FEATURES: Final = (
    "temperature_outside",
    "humidity_outside",
    "shortwave_radiation",
    "direct_radiation",
    "diffuse_radiation",
    "wind_speed",
    "surface_pressure",
    "dew_point",
)

STRING_COLUMNS: Final = (
    "timestamp_start",
    "timestamp_end",
    "run_id",
    "scenario_id",
    "parameter_set_id",
    "window_id",
    "pair_id",
    "control_run_id",
    "intervention_run_id",
    "schedule_id",
    "declared_intervention",
    "pair_role",
    "split",
    "time_stratum",
    "source_type",
    "override_reason",
    "simulator_sha256",
    "configuration_hash",
    "weather_hash",
    "temporal_contract_version",
    "observation_mode",
)

INTEGER_COLUMNS: Final = ("is_scored", "assigned_plan_known_at_start")
NUMERIC_COLUMNS: Final = tuple(
    column
    for column in REQUIRED_COLUMNS
    if column not in STRING_COLUMNS and column not in INTEGER_COLUMNS
)


@dataclass(frozen=True)
class ContractValidation:
    passed: bool
    errors: tuple[str, ...]


def cast_contract_dtypes(frame: pd.DataFrame) -> pd.DataFrame:
    """Return a copy with stable, release-oriented dtypes."""

    result = frame.copy()
    for column in STRING_COLUMNS:
        result[column] = result[column].astype("string")
    for column in INTEGER_COLUMNS:
        result[column] = result[column].astype("int8")
    for column in NUMERIC_COLUMNS:
        result[column] = result[column].astype("float64")
    return result


def validate_contract_frame(frame: pd.DataFrame) -> ContractValidation:
    """Validate schema and invariants that do not require paired simulations."""

    errors: list[str] = []
    missing = [column for column in REQUIRED_COLUMNS if column not in frame.columns]
    extra = [column for column in frame.columns if column not in REQUIRED_COLUMNS]
    if missing:
        errors.append(f"missing columns: {missing}")
    if extra:
        errors.append(f"unexpected columns: {extra}")
    if missing:
        return ContractValidation(False, tuple(errors))

    if frame.loc[:, REQUIRED_COLUMNS].isna().any().any():
        errors.append("required columns contain missing values")

    numeric = frame.loc[:, NUMERIC_COLUMNS].to_numpy(dtype=float)
    if not np.isfinite(numeric).all():
        errors.append("numeric columns contain NaN or Inf")

    starts = pd.to_datetime(frame["timestamp_start"], errors="coerce")
    ends = pd.to_datetime(frame["timestamp_end"], errors="coerce")
    if starts.isna().any() or ends.isna().any():
        errors.append("timestamps are not parseable")
    elif not ((ends - starts) == pd.Timedelta(hours=1)).all():
        errors.append("each transition must span exactly one hour")

    if frame.duplicated(["run_id", "timestamp_start"]).any():
        errors.append("duplicate (run_id, timestamp_start) keys")

    for column in (*ASSIGNED_PLAN_COLUMNS, *REALIZED_DUTY_COLUMNS):
        if not frame[column].between(0.0, 1.0).all():
            errors.append(f"{column} is outside [0, 1]")
    for column in REALIZED_ON_SECONDS_COLUMNS:
        if not frame[column].between(0.0, INTERVAL_SECONDS).all():
            errors.append(f"{column} is outside [0, {INTERVAL_SECONDS}]")

    for seconds_column, duty_column in zip(
        REALIZED_ON_SECONDS_COLUMNS, REALIZED_DUTY_COLUMNS, strict=True
    ):
        expected = frame[seconds_column] / INTERVAL_SECONDS
        if not np.allclose(expected, frame[duty_column], atol=1e-12, rtol=0.0):
            errors.append(f"{duty_column} does not match {seconds_column}")

    if set(frame["is_scored"].unique()) - {0, 1}:
        errors.append("is_scored must contain only 0 or 1")
    if set(frame["assigned_plan_known_at_start"].unique()) != {1}:
        errors.append("all assigned plans must be known at interval start")
    if set(frame["temporal_contract_version"].unique()) != {CONTRACT_VERSION}:
        errors.append("temporal contract version mismatch")
    if set(frame["observation_mode"].unique()) != {OBSERVATION_MODE}:
        errors.append("observation mode mismatch")

    return ContractValidation(not errors, tuple(errors))


def model_feature_policy() -> dict[str, tuple[str, ...]]:
    return {
        "history_state": START_OBSERVATION_COLUMNS,
        "future_assigned_action": FUTURE_ACTION_FEATURES,
        "targets": END_OBSERVATION_COLUMNS,
        "historical_realized_exposure_only": REALIZED_DUTY_COLUMNS,
        "forbidden_future": FORBIDDEN_FUTURE_FEATURES,
        "forbidden_physics": PHYSICS_ONLY_FORBIDDEN_MODEL_FEATURES,
        "forbidden_weather": WEATHER_FORBIDDEN_MODEL_FEATURES,
    }
