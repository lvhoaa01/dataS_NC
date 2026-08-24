"""Predeclared schema and feature-role contract for the Targeted V2 release.

This module contains metadata only.  It must never read trajectories, call the
simulator, or infer a model feature from a column that is not explicitly
whitelisted below.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Final


RELEASE_NAME: Final = "TARGETED_INTERVENTION_DATASET_V2"
RELEASE_VERSION: Final = "1.0.0"
SCHEMA_CONTRACT_VERSION: Final = "targeted_v2_release_schema_v1.0"

EXPECTED_PACKAGE_FILES: Final = (
    "01_train.parquet",
    "02_validation.parquet",
    "03_all.parquet",
    "04_all.csv",
    "05_README.md",
    "06_DATA_DICTIONARY.md",
    "07_DATASET_MANIFEST.json",
    "08_SHA256SUMS.txt",
)

ROLE_ENUM: Final = (
    "PRIMARY_KEY",
    "SPLIT_METADATA",
    "PROVENANCE_METADATA",
    "STATE_START",
    "STATE_END_TARGET",
    "ASSIGNED_ACTION",
    "HISTORICAL_EXPOSURE_AUDIT",
    "SCORING_METADATA",
    "LIMITED_FIDELITY_METADATA",
    "AUDIT_ONLY",
)

# Exact authoritative order in the frozen B3 all_transitions.csv and Action-
# Conditioned Data Contract V2.  B7 does not rename or remove these fields.
SOURCE_COLUMNS: Final = (
    "timestamp_start",
    "timestamp_end",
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
    "light_lux_interval_mean",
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

# Only non-duplicating fields from the one-to-one B6 row annotation are
# attached.  Duplicate provenance columns are equality-checked during build.
B6_ATTACHED_COLUMNS: Final = (
    "rh_target_at_saturation_cap",
    "humidity_target_limited_fidelity",
    "near_saturation_domain_warning",
    "hard_scientific_validity_pass",
    "required_pair_integrity_pass",
    "training_target_eligible",
    "training_ineligibility_reason",
    "default_model_feature",
)

COLUMN_ORDER: Final = (*SOURCE_COLUMNS, *B6_ATTACHED_COLUMNS)
PRIMARY_KEY: Final = ("run_id", "timestamp_start")
CANONICAL_SORT_ORDER: Final = ("split", "run_id", "timestamp_start")

HISTORICAL_STATE_FEATURE_COLUMNS: Final = (
    "air_temperature_start",
    "air_humidity_start",
    "soil_temperature_start",
    "soil_moisture_start",
    "light_lux_start",
)
ASSIGNED_ACTION_COLUMNS: Final = (
    "assigned_pump_duty_fraction",
    "assigned_fan_duty_fraction",
    "assigned_grow_light_duty_fraction",
)
TARGET_COLUMNS: Final = (
    "air_temperature_end",
    "air_humidity_end",
    "soil_temperature_end",
    "soil_moisture_end",
    "light_lux_end",
)
HISTORICAL_EXPOSURE_COLUMNS: Final = (
    "pump_on_seconds",
    "fan_on_seconds",
    "grow_light_on_seconds",
    "pump_duty_fraction",
    "fan_duty_fraction",
    "grow_light_duty_fraction",
)
LIMITED_FIDELITY_COLUMNS: Final = (
    "rh_target_at_saturation_cap",
    "humidity_target_limited_fidelity",
    "near_saturation_domain_warning",
)
SCORING_METADATA_COLUMNS: Final = (
    "is_scored",
    "training_target_eligible",
    "training_ineligibility_reason",
)
AUDIT_ONLY_COLUMNS: Final = (
    "light_lux_interval_mean",
    "hard_scientific_validity_pass",
    "required_pair_integrity_pass",
    "default_model_feature",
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
    "training_ineligibility_reason",
)
INT8_COLUMNS: Final = ("is_scored", "assigned_plan_known_at_start")
BOOL_COLUMNS: Final = tuple(
    column for column in B6_ATTACHED_COLUMNS if column != "training_ineligibility_reason"
)
FLOAT64_COLUMNS: Final = tuple(
    column
    for column in SOURCE_COLUMNS
    if column not in STRING_COLUMNS and column not in INT8_COLUMNS
)


def _role(column: str) -> str:
    if column in PRIMARY_KEY:
        return "PRIMARY_KEY"
    if column == "split":
        return "SPLIT_METADATA"
    if column in HISTORICAL_STATE_FEATURE_COLUMNS:
        return "STATE_START"
    if column in TARGET_COLUMNS:
        return "STATE_END_TARGET"
    if column in ASSIGNED_ACTION_COLUMNS:
        return "ASSIGNED_ACTION"
    if column in HISTORICAL_EXPOSURE_COLUMNS:
        return "HISTORICAL_EXPOSURE_AUDIT"
    if column in SCORING_METADATA_COLUMNS:
        return "SCORING_METADATA"
    if column in LIMITED_FIDELITY_COLUMNS:
        return "LIMITED_FIDELITY_METADATA"
    if column in AUDIT_ONLY_COLUMNS:
        return "AUDIT_ONLY"
    return "PROVENANCE_METADATA"


def _dtype(column: str) -> str:
    if column in STRING_COLUMNS:
        return "string"
    if column in INT8_COLUMNS:
        return "int8"
    if column in BOOL_COLUMNS:
        return "bool"
    if column in FLOAT64_COLUMNS:
        return "float64"
    raise ValueError(f"No predeclared dtype for {column}")


def _unit(column: str) -> str:
    if "temperature" in column:
        return "degC"
    if "humidity" in column:
        return "percent_RH"
    if "moisture" in column:
        return "m3_m3"
    if column.startswith("light_lux"):
        return "lux"
    if column.endswith("_on_seconds"):
        return "s"
    if "duty_fraction" in column:
        return "fraction_0_1"
    if column.startswith("timestamp"):
        return "Asia_Ho_Chi_Minh_local_wall_clock"
    if _dtype(column) in {"bool", "int8"}:
        return "boolean_indicator"
    return "none"


def _source(column: str) -> str:
    return (
        "B6_ROW_FIDELITY_ANNOTATION"
        if column in B6_ATTACHED_COLUMNS
        else "FROZEN_B3_TRANSITION"
    )


def _boundary(column: str) -> str:
    if column == "timestamp_start":
        return "TRANSITION_START_t"
    if column == "timestamp_end":
        return "TRANSITION_END_t_plus_1h"
    if column in HISTORICAL_STATE_FEATURE_COLUMNS:
        return "PRE_COMMAND_STATE_S_t_minus"
    if column in ASSIGNED_ACTION_COLUMNS:
        return "ASSIGNED_AT_t_FOR_INTERVAL_t_to_t_plus_1h"
    if column in HISTORICAL_EXPOSURE_COLUMNS or column == "light_lux_interval_mean":
        return "REALIZED_OVER_INTERVAL_t_to_t_plus_1h"
    if column in TARGET_COLUMNS:
        return "NEXT_PRE_COMMAND_STATE_S_t_plus_1_minus"
    if column in LIMITED_FIDELITY_COLUMNS:
        return "SCORING_ANNOTATION_OF_NEXT_STATE"
    if column in SCORING_METADATA_COLUMNS or column in AUDIT_ONLY_COLUMNS:
        return "ROW_LEVEL_SCORING_OR_AUDIT"
    return "ROW_LEVEL_PROVENANCE"


def _description(column: str) -> str:
    descriptions = {
        "timestamp_start": "Thời điểm bắt đầu transition theo giờ địa phương.",
        "timestamp_end": "Thời điểm boundary kế tiếp, đúng một giờ sau timestamp_start.",
        "air_temperature_start": "Nhiệt độ không khí ngay trước command tại t.",
        "air_humidity_start": "Độ ẩm tương đối không khí ngay trước command tại t.",
        "soil_temperature_start": "Nhiệt độ vùng rễ ngay trước command tại t.",
        "soil_moisture_start": "Độ ẩm thể tích đất ngay trước command tại t.",
        "light_lux_start": "Độ rọi ngay trước command tại t.",
        "air_temperature_end": "Nhiệt độ không khí ở next pre-command boundary.",
        "air_humidity_end": "Độ ẩm tương đối không khí ở next pre-command boundary.",
        "soil_temperature_end": "Nhiệt độ vùng rễ ở next pre-command boundary.",
        "soil_moisture_end": "Độ ẩm thể tích đất ở next pre-command boundary.",
        "light_lux_end": "Độ rọi ở next pre-command boundary.",
        "light_lux_interval_mean": "Độ rọi trung bình interval, chỉ dùng audit.",
        "is_scored": "1 cho scored target; 0 cho lead-in history hợp lệ.",
        "assigned_plan_known_at_start": "Xác nhận assigned plan đã biết trước interval.",
        "rh_target_at_saturation_cap": "Scored RH target đạt canonical saturation cap.",
        "humidity_target_limited_fidelity": "Humidity target có fidelity hạn chế gần saturation.",
        "near_saturation_domain_warning": "Cảnh báo miền simulator gần saturation, không phải hard failure.",
        "hard_scientific_validity_pass": "Kết quả hard-validity B6 của parent run.",
        "required_pair_integrity_pass": "Mọi required matched pair của parent run đều PASS.",
        "training_target_eligible": "Scored row đủ điều kiện target theo semantics B6.",
        "training_ineligibility_reason": "Lý do row không phải eligible target; lead-in là NOT_SCORED_HISTORY.",
        "default_model_feature": "Luôn false cho annotation B6.",
    }
    if column in ASSIGNED_ACTION_COLUMNS:
        return "Duty plan exogenous được gán và biết tại đầu interval."
    if column.endswith("_on_seconds"):
        return "Exposure thực hiện trong interval; chỉ history/audit."
    if column in {"pump_duty_fraction", "fan_duty_fraction", "grow_light_duty_fraction"}:
        return "Duty thực hiện trong interval; không phải future-known action."
    return descriptions.get(column, "Metadata định danh, provenance hoặc thiết kế thí nghiệm.")


def _known_at_origin(column: str) -> bool:
    if column in TARGET_COLUMNS:
        return False
    if column in HISTORICAL_EXPOSURE_COLUMNS or column == "light_lux_interval_mean":
        return False
    if column in B6_ATTACHED_COLUMNS:
        return False
    return True


def column_spec(column: str) -> dict[str, Any]:
    role = _role(column)
    return {
        "name": column,
        "dtype": _dtype(column),
        "unit": _unit(column),
        "role": role,
        "source": _source(column),
        "temporal_boundary": _boundary(column),
        "model_feature": column
        in (*HISTORICAL_STATE_FEATURE_COLUMNS, *ASSIGNED_ACTION_COLUMNS),
        "target": column in TARGET_COLUMNS,
        "future_known_at_forecast_origin": _known_at_origin(column),
        "scoring_only": role == "SCORING_METADATA",
        "limited_fidelity_metadata": role == "LIMITED_FIDELITY_METADATA",
        "nullable": False,
        "description": _description(column),
    }


def schema_fingerprint(columns: list[dict[str, Any]] | None = None) -> str:
    specs = columns if columns is not None else [column_spec(c) for c in COLUMN_ORDER]
    payload = [
        {
            "name": item["name"],
            "dtype": item["dtype"],
            "role": item["role"],
            "unit": item["unit"],
        }
        for item in specs
    ]
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def schema_contract() -> dict[str, Any]:
    specs = [column_spec(column) for column in COLUMN_ORDER]
    roles = {item["name"]: item["role"] for item in specs}
    provenance = [name for name, role in roles.items() if role == "PROVENANCE_METADATA"]
    never_model = [
        name
        for name in COLUMN_ORDER
        if name
        not in (*HISTORICAL_STATE_FEATURE_COLUMNS, *ASSIGNED_ACTION_COLUMNS, *TARGET_COLUMNS)
    ]
    return {
        "schema_contract_version": SCHEMA_CONTRACT_VERSION,
        "release_name": RELEASE_NAME,
        "release_version": RELEASE_VERSION,
        "role_enum": list(ROLE_ENUM),
        "primary_key": list(PRIMARY_KEY),
        "canonical_sort_order": list(CANONICAL_SORT_ORDER),
        "source_column_order": list(SOURCE_COLUMNS),
        "b6_attached_columns": list(B6_ATTACHED_COLUMNS),
        "column_order": list(COLUMN_ORDER),
        "columns": specs,
        "schema_fingerprint": schema_fingerprint(specs),
        "historical_state_feature_columns": list(HISTORICAL_STATE_FEATURE_COLUMNS),
        "assigned_action_columns": list(ASSIGNED_ACTION_COLUMNS),
        "target_columns": list(TARGET_COLUMNS),
        "historical_exposure_columns": list(HISTORICAL_EXPOSURE_COLUMNS),
        "scoring_metadata_columns": list(SCORING_METADATA_COLUMNS),
        "audit_only_columns": list(AUDIT_ONLY_COLUMNS),
        "provenance_columns": provenance,
        "limited_fidelity_columns": list(LIMITED_FIDELITY_COLUMNS),
        "never_model_feature_columns": never_model,
        "default_model_feature_policy": "EXPLICIT_WHITELIST_ONLY",
        "expected_package_files": list(EXPECTED_PACKAGE_FILES),
    }


def validate_predeclared_contract() -> None:
    if len(COLUMN_ORDER) != len(set(COLUMN_ORDER)):
        raise ValueError("Duplicate predeclared release column")
    specs = [column_spec(column) for column in COLUMN_ORDER]
    if any(item["role"] not in ROLE_ENUM for item in specs):
        raise ValueError("Unknown feature role")
    if set(HISTORICAL_STATE_FEATURE_COLUMNS) & set(LIMITED_FIDELITY_COLUMNS):
        raise ValueError("Limited-fidelity metadata leaked into state whitelist")
    if set(ASSIGNED_ACTION_COLUMNS) & set(LIMITED_FIDELITY_COLUMNS):
        raise ValueError("Limited-fidelity metadata leaked into action whitelist")
    if set(TARGET_COLUMNS) & set(
        (*HISTORICAL_STATE_FEATURE_COLUMNS, *ASSIGNED_ACTION_COLUMNS)
    ):
        raise ValueError("Targets leaked into model input whitelist")


validate_predeclared_contract()


def cli() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-schema-contract", type=Path, required=True)
    args = parser.parse_args()
    path = args.write_schema_contract.resolve()
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite schema contract: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(schema_contract(), indent=2, ensure_ascii=False) + "\n"
    path.write_text(payload, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())
