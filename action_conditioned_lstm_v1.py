"""Milestone 07 action-conditioned LSTM experiment for Smart Greenhouse PA1.

The module keeps all scientific gates, data alignment, training, and evaluation in
one reusable implementation. Notebook 07 only orchestrates these functions.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
import hashlib
import json
import math
import os
from pathlib import Path
import random
import time
from typing import Any, Iterable, Mapping, Sequence

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler
import torch
from torch import nn
from torch.utils.data import DataLoader, Dataset

import targeted_intervention_generation as targeted
from physics.simulator import load_and_validate_weather_window, run_simulation


ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "action_conditioned_lstm_v1.json"

HISTORY_CONTRACT = "ACTION_CONDITIONED_HISTORY_CONTRACT_V1"
SENSOR_COLUMNS = (
    "air_temperature",
    "air_humidity",
    "soil_temperature",
    "soil_moisture",
    "light_lux",
)
DUTY_COLUMNS = (
    "pump_duty_fraction",
    "fan_duty_fraction",
    "grow_light_duty_fraction",
)
HISTORY_FEATURES = SENSOR_COLUMNS + (
    "pump_past_duty",
    "fan_past_duty",
    "grow_light_past_duty",
)
HORIZONS = (1, 3)
LOOKBACK = 24
FUTURE_INTERVALS = 3
PROHIBITED_FEATURE_TOKENS = (
    "intervention_id",
    "pair_id",
    "scenario_id",
    "parameter_set_id",
    "window_id",
    "schedule_id",
    "split",
    "intervention_type",
    "source_type",
    "natural_light",
    "hour_of_day",
)


class ActionConditionedError(RuntimeError):
    """Raised when a scientific, provenance, or execution gate fails."""


def load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ActionConditionedError(f"Missing required JSON file: {path}")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ActionConditionedError(f"Expected JSON object: {path}")
    return value


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical_hash(value: Any) -> str:
    encoded = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def write_json_atomic(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, indent=2, sort_keys=True, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def write_csv_atomic(path: Path, frame: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    frame.to_csv(temporary, index=False, lineterminator="\n")
    temporary.replace(path)


def save_joblib_atomic(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    joblib.dump(value, temporary)
    temporary.replace(path)


def save_torch_atomic(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    torch.save(value, temporary)
    temporary.replace(path)


def resolve_path(value: str | Path) -> Path:
    path = Path(str(value).replace("\\", "/"))
    return path if path.is_absolute() else ROOT / path


def load_experiment_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    config = load_json(path)
    required = {
        "lookback_hours": LOOKBACK,
        "forecast_horizons_hours": list(HORIZONS),
        "future_action_intervals": FUTURE_INTERVALS,
        "history_contract": HISTORY_CONTRACT,
    }
    for field, expected in required.items():
        if config.get(field) != expected:
            raise ActionConditionedError(
                f"Locked config mismatch for {field}: {config.get(field)!r} != {expected!r}"
            )
    if tuple(config["sensor_columns"]) != SENSOR_COLUMNS:
        raise ActionConditionedError("Sensor order differs from the locked contract")
    if tuple(config["past_duty_columns"]) != DUTY_COLUMNS:
        raise ActionConditionedError("Duty order differs from the locked contract")
    if config["embargo"] != {
        "held_out_csv_loaded": False,
        "year_2025_used": False,
        "final_tests_executed": False,
    }:
        raise ActionConditionedError("Final-test embargo is not locked")
    if config.get("llm_used") or config.get("mpc_implemented"):
        raise ActionConditionedError("LLM/MPC is outside Milestone 07")
    return config


def verify_notebook06_readiness(config: Mapping[str, Any]) -> dict[str, Any]:
    source = config["source"]
    readiness_path = resolve_path(source["targeted_readiness"])
    manifest_path = resolve_path(source["targeted_manifest"])
    run_manifest_path = resolve_path(source["run_manifest"])
    pair_manifest_path = resolve_path(source["pair_manifest"])
    readiness = load_json(readiness_path)
    manifest = load_json(manifest_path)
    run_manifest = json.loads(run_manifest_path.read_text(encoding="utf-8"))
    pair_manifest = json.loads(pair_manifest_path.read_text(encoding="utf-8"))
    if readiness.get("final_targeted_dataset_readiness") != (
        "READY_FOR_ACTION_CONDITIONED_MODELING"
    ):
        raise ActionConditionedError("Notebook 06 final readiness is not READY")
    gates = {
        "canonical_v2_unchanged": manifest.get("canonical_hashes_before_after", {}).get(
            "status"
        )
        == "PASS",
        "held_out_csv_loaded": bool(manifest.get("held_out_csv_loaded")),
        "year_2025_used": any(
            datetime.fromisoformat(window["score_start"]).year == 2025
            for window in manifest.get("windows", [])
        ),
        "model_training_executed": bool(manifest.get("model_training_executed")),
        "final_tests_executed": bool(manifest.get("final_tests_executed")),
        "llm_used": bool(manifest.get("llm_used")),
        "mpc_implemented": bool(manifest.get("mpc_implemented")),
    }
    if not gates["canonical_v2_unchanged"]:
        raise ActionConditionedError("Notebook 06 canonical V2 immutability gate failed")
    if any(
        gates[name]
        for name in (
            "held_out_csv_loaded",
            "year_2025_used",
            "model_training_executed",
            "final_tests_executed",
            "llm_used",
            "mpc_implemented",
        )
    ):
        raise ActionConditionedError(f"Notebook 06 embargo/protocol gate failed: {gates}")
    if not isinstance(run_manifest, list) or len(run_manifest) != 108:
        raise ActionConditionedError("Notebook 06 final run manifest must contain 108 runs")
    if not isinstance(pair_manifest, list) or len(pair_manifest) != 72:
        raise ActionConditionedError("Notebook 06 pair manifest must contain 72 pairs")
    if len({item["intervention_id"] for item in run_manifest}) != 108:
        raise ActionConditionedError("Notebook 06 run IDs are not unique")
    if any(item.get("validation", {}).get("status") != "PASS" for item in run_manifest):
        raise ActionConditionedError("Notebook 06 run manifest contains a failed run")
    return {
        "NOTEBOOK_06_READINESS": "READY_FOR_ACTION_CONDITIONED_MODELING",
        **gates,
        "run_count": len(run_manifest),
        "pair_count": len(pair_manifest),
        "readiness_file": str(readiness_path.relative_to(ROOT)),
        "readiness_sha256": sha256_file(readiness_path),
        "targeted_manifest_file": str(manifest_path.relative_to(ROOT)),
        "targeted_manifest_sha256": sha256_file(manifest_path),
        "run_manifest_file": str(run_manifest_path.relative_to(ROOT)),
        "run_manifest_sha256": sha256_file(run_manifest_path),
        "pair_manifest_file": str(pair_manifest_path.relative_to(ROOT)),
        "pair_manifest_sha256": sha256_file(pair_manifest_path),
    }


@dataclass(frozen=True)
class RunSeries:
    run_id: str
    pair_context_id: str
    scenario_id: str
    parameter_set_id: str
    window_id: str
    schedule_id: str
    split: str
    timestamps: np.ndarray
    sensors: np.ndarray
    duties: np.ndarray
    scored_start_index: int


@dataclass(frozen=True)
class SampleBundle:
    x_sensors: np.ndarray
    x_duties: np.ndarray
    u_future: np.ndarray
    y_raw: np.ndarray
    current_raw: np.ndarray
    metadata: pd.DataFrame

    def __len__(self) -> int:
        return len(self.metadata)


def _load_list(path: Path) -> list[dict[str, Any]]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, list):
        raise ActionConditionedError(f"Expected JSON list: {path}")
    return value


def _read_targeted_csv(entry: Mapping[str, Any]) -> pd.DataFrame:
    path = resolve_path(entry["data_file"])
    if sha256_file(path) != entry["data_sha256"]:
        raise ActionConditionedError(f"Targeted source hash mismatch: {entry['intervention_id']}")
    frame = pd.read_csv(path)
    missing = set(("timestamp",) + SENSOR_COLUMNS + DUTY_COLUMNS).difference(frame)
    if missing:
        raise ActionConditionedError(f"Targeted source columns missing: {sorted(missing)}")
    if len(frame) != 72:
        raise ActionConditionedError(f"Targeted scored run is not 72 rows: {path}")
    frame["timestamp"] = pd.to_datetime(frame["timestamp"])
    if frame["timestamp"].duplicated().any():
        raise ActionConditionedError(f"Duplicate timestamp in targeted run: {path}")
    if not (frame["timestamp"].diff().dropna() == pd.Timedelta(hours=1)).all():
        raise ActionConditionedError(f"Non-hourly targeted run: {path}")
    values = frame[list(SENSOR_COLUMNS + DUTY_COLUMNS)].to_numpy(dtype=np.float64)
    if not np.isfinite(values).all():
        raise ActionConditionedError(f"Non-finite value in targeted run: {path}")
    duties = frame[list(DUTY_COLUMNS)].to_numpy(dtype=np.float64)
    if np.any((duties < 0.0) | (duties > 1.0)):
        raise ActionConditionedError(f"Duty outside [0,1] in targeted run: {path}")
    if (frame["timestamp"].dt.year == 2025).any():
        raise ActionConditionedError("Year 2025 entered the Milestone 07 source")
    return frame


def audit_algebraic_light_temporal_contract(
    *,
    run_manifest: Sequence[Mapping[str, Any]],
    pair_manifest: Sequence[Mapping[str, Any]],
    artifact_root: Path,
) -> dict[str, Any]:
    """Detect whether row-t light already encodes the row-t future action.

    Thermal and moisture states are integrated across intervals. Illuminance is an
    algebraic output, so its timestamp/command ordering needs an explicit audit
    before the common five-target contract can be treated as leakage-safe.
    """

    by_run = {str(item["intervention_id"]): item for item in run_manifest}
    simultaneous_rows = 0
    duty_difference_rows = 0
    eligible_history_leak_rows = 0
    plus_1_target_requires_u1_rows = 0
    maximum_same_timestamp_light_delta = 0.0
    evidence: list[dict[str, Any]] = []
    for pair in sorted(pair_manifest, key=lambda item: item["pair_id"]):
        context = str(pair["context_id"])
        control_id = f"{context}__control_off"
        intervention_id = f"{context}__{pair['intervention_schedule_id']}"
        control = _read_targeted_csv(by_run[control_id])
        intervention = _read_targeted_csv(by_run[intervention_id])
        control_duty = control["grow_light_duty_fraction"].to_numpy(float)
        intervention_duty = intervention["grow_light_duty_fraction"].to_numpy(float)
        light_delta = (
            intervention["light_lux"].to_numpy(float)
            - control["light_lux"].to_numpy(float)
        )
        duty_diff = np.abs(intervention_duty - control_duty) > 1.0e-12
        light_diff = np.abs(light_delta) > 1.0e-9
        simultaneous = duty_diff & light_diff
        duty_difference_rows += int(duty_diff.sum())
        simultaneous_rows += int(simultaneous.sum())
        maximum_same_timestamp_light_delta = max(
            maximum_same_timestamp_light_delta,
            float(np.max(np.abs(light_delta))),
        )
        # Scored row positions 0..68 are eligible anchors after the reconstructed
        # history. A simultaneous row-t light/action difference means U0 is already
        # visible in the last sensor state of X_hist.
        eligible_history_leak_rows += int(simultaneous[:69].sum())
        # For Y(+1), compare row t+1 light with the action available as U0 at row t.
        # A target difference with equal U0 but a changed row-(t+1) duty proves the
        # algebraic light target requires U1 under the persisted row convention.
        for anchor in range(69):
            u0_diff = duty_diff[anchor]
            target_light_diff = light_diff[anchor + 1]
            u1_diff = duty_diff[anchor + 1]
            plus_1_target_requires_u1_rows += int(
                (not u0_diff) and target_light_diff and u1_diff
            )
        if simultaneous.any() and len(evidence) < 8:
            row_index = int(np.flatnonzero(simultaneous)[0])
            evidence.append(
                {
                    "pair_id": pair["pair_id"],
                    "split": pair["split"],
                    "timestamp": control.iloc[row_index]["timestamp"].isoformat(),
                    "control_grow_duty_t": float(control_duty[row_index]),
                    "intervention_grow_duty_t": float(intervention_duty[row_index]),
                    "control_light_lux_t": float(control.iloc[row_index]["light_lux"]),
                    "intervention_light_lux_t": float(
                        intervention.iloc[row_index]["light_lux"]
                    ),
                    "same_timestamp_light_delta_lux": float(light_delta[row_index]),
                }
            )
    blocking = eligible_history_leak_rows > 0 or plus_1_target_requires_u1_rows > 0
    result = {
        "status": "BLOCKING_CONTRADICTION" if blocking else "PASS",
        "scope": "ALGEBRAIC_LIGHT_TIMESTAMP_VS_INTERVAL_ACTION_SEMANTICS",
        "pairs_audited": len(pair_manifest),
        "duty_difference_rows": duty_difference_rows,
        "same_timestamp_duty_and_light_difference_rows": simultaneous_rows,
        "eligible_history_rows_where_u0_is_visible_through_light_t": (
            eligible_history_leak_rows
        ),
        "plus_1_targets_requiring_u1_under_persisted_light_semantics": (
            plus_1_target_requires_u1_rows
        ),
        "maximum_same_timestamp_light_delta_lux": (
            maximum_same_timestamp_light_delta
        ),
        "direct_duty_column_alignment_gate": "PASS",
        "indirect_sensor_mediation_gate": "FAIL" if blocking else "PASS",
        "reason": (
            "row-t light_lux changes with row-t grow-light duty even though duty[t] "
            "is declared as [t,t+1h); X_hist ending at t therefore mediates U0, "
            "and transition Y(+1) may require row-(t+1) action U1"
            if blocking
            else "no contemporaneous algebraic action leakage detected"
        ),
        "evidence": evidence,
    }
    path = artifact_root / "data" / "temporal_contract_contradiction.json"
    write_json_atomic(path, result)
    result["artifact_file"] = str(path.relative_to(ROOT))
    result["artifact_sha256"] = sha256_file(path)
    return result


def _reconstruct_lead_in(
    config: Mapping[str, Any],
    run_manifest: Sequence[Mapping[str, Any]],
    artifact_root: Path,
) -> tuple[dict[str, pd.DataFrame], dict[str, Any]]:
    """Reconstruct one immutable 24-hour control lead-in per scenario/window.

    Notebook 06 persisted only its scored rows. The same simulator call is replayed
    for each unique context, and the scored control tail must reproduce the persisted
    source before its lead-in is accepted for model history.
    """

    targeted_config = targeted.load_pilot_config(resolve_path(config["source"]["targeted_config"]))
    window_by_id = {window.window_id: window for window in targeted_config.windows}
    manifest_rows = {
        row["parameter_set_id"]: row for row in targeted.read_v2_manifest()
    }
    canonical_index = targeted.read_canonical_index()
    controls = [entry for entry in run_manifest if entry["schedule_id"] == "control_off"]
    if len(controls) != 36:
        raise ActionConditionedError("Expected exactly 36 unique control contexts")
    total_hours = (targeted_config.warmup_days + targeted_config.scored_days) * 24
    warmup_hours = targeted_config.warmup_days * 24
    lead_by_context: dict[str, pd.DataFrame] = {}
    audits: list[dict[str, Any]] = []
    persisted_rows: list[pd.DataFrame] = []

    for entry in sorted(controls, key=lambda item: item["pair_id"]):
        context_id = str(entry["pair_id"])
        scenario_id = str(entry["scenario_id"])
        window = window_by_id[str(entry["window_id"])]
        source_config, config_hash = targeted.load_verified_parameters(
            manifest_rows[scenario_id]
        )
        base_parameters = source_config.to_model_parameters()
        required_timestamps = {
            (window.simulation_start + timedelta(hours=offset)).isoformat(
                timespec="minutes"
            )
            for offset in range(total_hours)
        }
        reference = targeted.load_canonical_reference(
            canonical_index[scenario_id], required_timestamps
        )
        weather, weather_quality = load_and_validate_weather_window(
            targeted.WEATHER_PATH,
            window.simulation_start,
            targeted_config.warmup_days + targeted_config.scored_days,
        )
        weather_hash = targeted.forcing_hash(weather)
        if weather_hash != entry["weather_hash"]:
            raise ActionConditionedError(f"Lead-in weather hash mismatch: {context_id}")
        parameters = replace(
            base_parameters,
            simulation=replace(
                base_parameters.simulation,
                parameter_set_id=scenario_id,
                simulation_id=str(entry["intervention_id"]),
                start_timestamp=window.simulation_start.isoformat(timespec="minutes"),
                duration_days=targeted_config.warmup_days + targeted_config.scored_days,
                internal_timestep_s=targeted_config.internal_timestep_s,
                output_interval_s=targeted_config.output_interval_s,
            ),
        )
        initial_state = targeted.canonical_state(
            reference[window.simulation_start.isoformat(timespec="minutes")]
        )
        policy = targeted.GrowLightControlPolicy(window.score_start, ())
        result = run_simulation(
            weather,
            parameters,
            internal_timestep_s=targeted_config.internal_timestep_s,
            weather_quality=weather_quality,
            initial_state=initial_state,
            control_policy=policy,
            collect_interval_exposure=True,
        )
        metadata = {
            key: entry[key]
            for key in (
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
            )
        }
        replay_rows, _ = targeted.targeted_rows(
            result, warmup_hours=0, run_metadata=metadata
        )
        replay = pd.DataFrame(replay_rows)
        replay["timestamp"] = pd.to_datetime(replay["timestamp"])
        source = _read_targeted_csv(entry)
        replay_tail = replay.iloc[warmup_hours:].reset_index(drop=True)
        if not replay_tail["timestamp"].equals(source["timestamp"]):
            raise ActionConditionedError(f"Replayed score timestamps differ: {context_id}")
        maximum_difference = float(
            np.max(
                np.abs(
                    replay_tail[list(SENSOR_COLUMNS + DUTY_COLUMNS)].to_numpy(float)
                    - source[list(SENSOR_COLUMNS + DUTY_COLUMNS)].to_numpy(float)
                )
            )
        )
        if maximum_difference > 1.0e-10:
            raise ActionConditionedError(
                f"Lead-in replay does not reproduce scored control {context_id}: "
                f"max difference={maximum_difference}"
            )
        lead = replay.iloc[:warmup_hours][
            ["timestamp", *SENSOR_COLUMNS, *DUTY_COLUMNS]
        ].copy()
        lead.insert(0, "context_id", context_id)
        lead_by_context[context_id] = lead.reset_index(drop=True)
        persisted_rows.append(lead)
        audits.append(
            {
                "context_id": context_id,
                "scenario_id": scenario_id,
                "window_id": window.window_id,
                "split": window.split,
                "lead_in_rows": len(lead),
                "scored_rows_compared": len(source),
                "maximum_absolute_scored_difference": maximum_difference,
                "config_hash": config_hash,
                "weather_hash": weather_hash,
                "status": "PASS",
            }
        )

    lead_frame = pd.concat(persisted_rows, ignore_index=True)
    lead_path = artifact_root / "data" / "lead_in_context_rows.csv"
    audit_path = artifact_root / "data" / "lead_in_reconstruction_audit.json"
    write_csv_atomic(lead_path, lead_frame)
    audit = {
        "status": "PASS",
        "method": "REPLAY_NOTEBOOK_06_CONTROL_WITH_CANONICAL_INITIAL_STATE",
        "contexts": len(lead_by_context),
        "rows": len(lead_frame),
        "warmup_hours_per_context": warmup_hours,
        "maximum_absolute_scored_difference": max(
            item["maximum_absolute_scored_difference"] for item in audits
        ),
        "records": audits,
        "lead_in_file": str(lead_path.relative_to(ROOT)),
    }
    write_json_atomic(audit_path, audit)
    audit["lead_in_sha256"] = sha256_file(lead_path)
    audit["audit_file"] = str(audit_path.relative_to(ROOT))
    return lead_by_context, audit


def load_run_series(
    config: Mapping[str, Any], artifact_root: Path
) -> tuple[dict[str, RunSeries], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    run_manifest = _load_list(resolve_path(config["source"]["run_manifest"]))
    pair_manifest = _load_list(resolve_path(config["source"]["pair_manifest"]))
    lead_by_context, lead_audit = _reconstruct_lead_in(
        config, run_manifest, artifact_root
    )
    runs: dict[str, RunSeries] = {}
    source_hashes: dict[str, str] = {}
    unique_keys: set[tuple[str, str]] = set()
    held_out_ids = set(
        targeted.load_json(
            targeted.FULL_AUDIT_DIR / "actuator_audit_manifest.json"
        )["held_out_scenario_ids_provenance_only"]
    )

    for entry in sorted(run_manifest, key=lambda item: item["intervention_id"]):
        run_id = str(entry["intervention_id"])
        context_id = str(entry["pair_id"])
        if entry["scenario_id"] in held_out_ids:
            raise ActionConditionedError(f"Held-out scenario entered training: {run_id}")
        scored = _read_targeted_csv(entry)
        lead = lead_by_context[context_id].drop(columns="context_id").copy()
        combined = pd.concat(
            [lead, scored[["timestamp", *SENSOR_COLUMNS, *DUTY_COLUMNS]]],
            ignore_index=True,
        )
        if len(combined) != 96:
            raise ActionConditionedError(f"Combined run is not 96 rows: {run_id}")
        if not (combined["timestamp"].diff().dropna() == pd.Timedelta(hours=1)).all():
            raise ActionConditionedError(f"Lead-in/scored boundary is discontinuous: {run_id}")
        if combined["timestamp"].dt.year.max() >= 2025:
            raise ActionConditionedError(f"Year 2025 entered run: {run_id}")
        keys = {(run_id, stamp.isoformat()) for stamp in combined["timestamp"]}
        if unique_keys.intersection(keys):
            raise ActionConditionedError("Duplicate (run_id,timestamp) modeling key")
        unique_keys.update(keys)
        runs[run_id] = RunSeries(
            run_id=run_id,
            pair_context_id=context_id,
            scenario_id=str(entry["scenario_id"]),
            parameter_set_id=str(entry["parameter_set_id"]),
            window_id=str(entry["window_id"]),
            schedule_id=str(entry["schedule_id"]),
            split=str(entry["split"]),
            timestamps=combined["timestamp"].to_numpy(dtype="datetime64[ns]"),
            sensors=combined[list(SENSOR_COLUMNS)].to_numpy(dtype=np.float32),
            duties=combined[list(DUTY_COLUMNS)].to_numpy(dtype=np.float32),
            scored_start_index=24,
        )
        source_hashes[str(entry["data_file"])] = str(entry["data_sha256"])

    if len(runs) != 108 or len(unique_keys) != 108 * 96:
        raise ActionConditionedError("Unique-run modeling frame invariant failed")
    if {run.split for run in runs.values()} != {"TRAIN", "VALIDATION"}:
        raise ActionConditionedError("TRAIN/VALIDATION split is incomplete")
    if sum(run.split == "TRAIN" for run in runs.values()) != 54:
        raise ActionConditionedError("TRAIN must contain exactly 54 runs")
    if sum(run.split == "VALIDATION" for run in runs.values()) != 54:
        raise ActionConditionedError("VALIDATION must contain exactly 54 runs")
    provenance = {
        "final_dataset_only": True,
        "pilot_data_files_loaded": 0,
        "unique_runs": len(runs),
        "unique_run_timestamp_keys": len(unique_keys),
        "control_runs": sum(run.schedule_id == "control_off" for run in runs.values()),
        "pair_table_used_for_training_expansion": False,
        "held_out_csv_loaded": False,
        "year_2025_used": False,
        "source_data_hashes": source_hashes,
        "lead_in": lead_audit,
    }
    return runs, run_manifest, pair_manifest, provenance


def build_samples(runs: Mapping[str, RunSeries], split: str) -> SampleBundle:
    x_sensors: list[np.ndarray] = []
    x_duties: list[np.ndarray] = []
    future_actions: list[np.ndarray] = []
    targets: list[np.ndarray] = []
    current: list[np.ndarray] = []
    metadata: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for run_id in sorted(runs):
        run = runs[run_id]
        if run.split != split:
            continue
        if len(run.timestamps) != 96:
            raise ActionConditionedError(f"Unexpected run length: {run_id}")
        for anchor in range(run.scored_start_index, len(run.timestamps) - max(HORIZONS)):
            anchor_timestamp = pd.Timestamp(run.timestamps[anchor]).isoformat()
            key = (run_id, anchor_timestamp)
            if key in seen:
                raise ActionConditionedError("Pair expansion duplicated a training sample")
            seen.add(key)
            # Sensors at t-23..t align with duties from intervals ending there:
            # duty rows t-24..t-1. Duty[t] is reserved for U_future[0].
            history_sensor = run.sensors[anchor - LOOKBACK + 1 : anchor + 1]
            history_duty = run.duties[anchor - LOOKBACK : anchor]
            u_future = run.duties[anchor : anchor + FUTURE_INTERVALS]
            y = run.sensors[[anchor + horizon for horizon in HORIZONS]]
            if history_sensor.shape != (LOOKBACK, len(SENSOR_COLUMNS)):
                raise ActionConditionedError("Sensor lookback shape is invalid")
            if history_duty.shape != (LOOKBACK, len(DUTY_COLUMNS)):
                raise ActionConditionedError("Past-duty lookback shape is invalid")
            if u_future.shape != (FUTURE_INTERVALS, len(DUTY_COLUMNS)):
                raise ActionConditionedError("Future-action plan shape is invalid")
            trajectory = np.concatenate(
                ([history_duty[-1, 2]], u_future[:, 2])
            )
            x_sensors.append(history_sensor)
            x_duties.append(history_duty)
            future_actions.append(u_future)
            targets.append(y)
            current.append(run.sensors[anchor])
            metadata.append(
                {
                    "sample_id": f"{run_id}::{anchor_timestamp}",
                    "run_id": run_id,
                    "pair_context_id": run.pair_context_id,
                    "scenario_id": run.scenario_id,
                    "parameter_set_id": run.parameter_set_id,
                    "window_id": run.window_id,
                    "schedule_id": run.schedule_id,
                    "split": run.split,
                    "anchor_timestamp": anchor_timestamp,
                    "anchor_position": anchor,
                    "grow_future_off": bool(np.all(u_future[:, 2] == 0.0)),
                    "grow_future_active": bool(np.any(u_future[:, 2] > 0.0)),
                    "grow_transition": bool(np.any(np.diff(trajectory) != 0.0)),
                }
            )
    bundle = SampleBundle(
        x_sensors=np.asarray(x_sensors, dtype=np.float32),
        x_duties=np.asarray(x_duties, dtype=np.float32),
        u_future=np.asarray(future_actions, dtype=np.float32),
        y_raw=np.asarray(targets, dtype=np.float32),
        current_raw=np.asarray(current, dtype=np.float32),
        metadata=pd.DataFrame(metadata),
    )
    expected = 54 * 69
    if len(bundle) != expected:
        raise ActionConditionedError(
            f"Expected {expected} {split} samples, found {len(bundle)}"
        )
    if bundle.metadata[["run_id", "anchor_timestamp"]].duplicated().any():
        raise ActionConditionedError("Model samples contain duplicate run/timestamp keys")
    return bundle


def deterministic_toy_alignment_test() -> dict[str, Any]:
    sensors = np.arange(40 * 5, dtype=np.float32).reshape(40, 5)
    duties = np.zeros((40, 3), dtype=np.float32)
    anchor = 24
    duties[anchor, 2] = 1.0
    run = RunSeries(
        run_id="toy",
        pair_context_id="toy_context",
        scenario_id="toy_scenario",
        parameter_set_id="toy_scenario",
        window_id="toy_window",
        schedule_id="toy_schedule",
        split="TRAIN",
        timestamps=np.arange(40).astype("datetime64[h]"),
        sensors=sensors,
        duties=duties,
        scored_start_index=anchor,
    )
    history_duty = run.duties[anchor - LOOKBACK : anchor]
    future = run.duties[anchor : anchor + FUTURE_INTERVALS]
    passed = history_duty[-1, 2] == 0.0 and future[0, 2] == 1.0
    if not passed or np.any(history_duty[:, 2] == duties[anchor, 2]):
        raise ActionConditionedError("Hard duty[t] history leakage gate failed")
    return {
        "status": "PASS",
        "history_last_grow_duty": float(history_duty[-1, 2]),
        "future_interval_0_grow_duty": float(future[0, 2]),
        "duty_t_excluded_from_history": True,
    }


def fit_train_only_scalers(
    train: SampleBundle, artifact_root: Path
) -> tuple[StandardScaler, StandardScaler, dict[str, Any]]:
    sensor_scaler = StandardScaler().fit(train.x_sensors.reshape(-1, 5))
    target_scaler = StandardScaler().fit(train.y_raw.reshape(-1, 5))
    scaler_dir = artifact_root / "preprocessing"
    sensor_path = scaler_dir / "history_sensor_scaler.pkl"
    target_path = scaler_dir / "target_scaler.pkl"
    save_joblib_atomic(sensor_path, sensor_scaler)
    save_joblib_atomic(target_path, target_scaler)
    provenance = {
        "status": "PASS",
        "fit_split": "TRAIN_ONLY",
        "validation_rows_used_for_fit": 0,
        "history_sensor_fit_rows": int(train.x_sensors.reshape(-1, 5).shape[0]),
        "target_fit_rows": int(train.y_raw.reshape(-1, 5).shape[0]),
        "history_sensor_columns": list(SENSOR_COLUMNS),
        "target_columns": list(SENSOR_COLUMNS),
        "past_duty_scaling": "PASSTHROUGH_[0,1]",
        "future_duty_scaling": "PASSTHROUGH_[0,1]",
        "history_sensor_scaler": str(sensor_path.relative_to(ROOT)),
        "history_sensor_scaler_sha256": sha256_file(sensor_path),
        "target_scaler": str(target_path.relative_to(ROOT)),
        "target_scaler_sha256": sha256_file(target_path),
    }
    write_json_atomic(scaler_dir / "scaler_provenance.json", provenance)
    return sensor_scaler, target_scaler, provenance


class ForecastDataset(Dataset[tuple[torch.Tensor, torch.Tensor, torch.Tensor]]):
    def __init__(
        self,
        bundle: SampleBundle,
        sensor_scaler: StandardScaler,
        target_scaler: StandardScaler,
    ) -> None:
        sensor_scaled = sensor_scaler.transform(
            bundle.x_sensors.reshape(-1, len(SENSOR_COLUMNS))
        ).reshape(bundle.x_sensors.shape)
        self.x = np.concatenate((sensor_scaled, bundle.x_duties), axis=2).astype(
            np.float32
        )
        self.u = bundle.u_future.astype(np.float32)
        self.y = target_scaler.transform(
            bundle.y_raw.reshape(-1, len(SENSOR_COLUMNS))
        ).reshape(bundle.y_raw.shape).astype(np.float32)
        if self.x.shape[1:] != (24, 8):
            raise ActionConditionedError(f"X_hist shape invalid: {self.x.shape}")
        if self.u.shape[1:] != (3, 3):
            raise ActionConditionedError(f"U_future shape invalid: {self.u.shape}")
        if self.y.shape[1:] != (2, 5):
            raise ActionConditionedError(f"Y shape invalid: {self.y.shape}")
        if np.any((self.x[:, :, 5:] < 0.0) | (self.x[:, :, 5:] > 1.0)):
            raise ActionConditionedError("Historical duty was scaled or left [0,1]")
        if np.any((self.u < 0.0) | (self.u > 1.0)):
            raise ActionConditionedError("Future duty left [0,1]")

    def __len__(self) -> int:
        return len(self.x)

    def __getitem__(self, index: int) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        return (
            torch.from_numpy(self.x[index]),
            torch.from_numpy(self.u[index]),
            torch.from_numpy(self.y[index]),
        )


class PassiveLSTM(nn.Module):
    """Matched history-only baseline; U_future is accepted and ignored explicitly."""

    consumes_future_actions = False

    def __init__(self, hidden_size: int = 64, num_layers: int = 1) -> None:
        super().__init__()
        self.history_encoder = nn.LSTM(
            input_size=8,
            hidden_size=hidden_size,
            num_layers=num_layers,
            batch_first=True,
        )
        self.head_1h = nn.Linear(hidden_size, 5)
        self.head_3h = nn.Linear(hidden_size, 5)

    def forward(
        self, x_hist: torch.Tensor, u_future: torch.Tensor | None = None
    ) -> torch.Tensor:
        del u_future
        _, (hidden, _) = self.history_encoder(x_hist)
        history = hidden[-1]
        return torch.stack((self.head_1h(history), self.head_3h(history)), dim=1)


class ActionConditionedLSTM(nn.Module):
    """Horizon-safe future-action conditioning on a shared history encoder."""

    consumes_future_actions = True

    def __init__(
        self,
        hidden_size: int = 64,
        num_layers: int = 1,
        action_embedding_size: int = 16,
    ) -> None:
        super().__init__()
        self.history_encoder = nn.LSTM(
            input_size=8,
            hidden_size=hidden_size,
            num_layers=num_layers,
            batch_first=True,
        )
        self.action_1h = nn.Sequential(
            nn.Linear(3, action_embedding_size), nn.ReLU()
        )
        self.action_3h = nn.Sequential(
            nn.Linear(9, action_embedding_size), nn.ReLU()
        )
        self.head_1h = nn.Linear(hidden_size + action_embedding_size, 5)
        self.head_3h = nn.Linear(hidden_size + action_embedding_size, 5)

    def forward(self, x_hist: torch.Tensor, u_future: torch.Tensor) -> torch.Tensor:
        if u_future.shape[-2:] != (3, 3):
            raise ValueError(f"Expected U_future [B,3,3], found {tuple(u_future.shape)}")
        _, (hidden, _) = self.history_encoder(x_hist)
        history = hidden[-1]
        action_1h = self.action_1h(u_future[:, 0, :])
        action_3h = self.action_3h(u_future[:, :3, :].flatten(start_dim=1))
        prediction_1h = self.head_1h(torch.cat((history, action_1h), dim=1))
        prediction_3h = self.head_3h(torch.cat((history, action_3h), dim=1))
        return torch.stack((prediction_1h, prediction_3h), dim=1)


def horizon_isolation_test(model: ActionConditionedLSTM) -> dict[str, Any]:
    model.eval()
    generator = torch.Generator().manual_seed(20260816)
    x = torch.randn((4, 24, 8), generator=generator)
    u_left = torch.rand((4, 3, 3), generator=generator)
    u_right = u_left.clone()
    u_right[:, 1:, :] = torch.rand((4, 2, 3), generator=generator)
    with torch.no_grad():
        left = model(x, u_left)
        right = model(x, u_right)
    maximum_1h_difference = float(torch.max(torch.abs(left[:, 0] - right[:, 0])))
    maximum_3h_difference = float(torch.max(torch.abs(left[:, 1] - right[:, 1])))
    if maximum_1h_difference > 1.0e-7:
        raise ActionConditionedError("+1h head can access future intervals 1-2")
    return {
        "status": "PASS",
        "maximum_1h_difference": maximum_1h_difference,
        "maximum_3h_difference": maximum_3h_difference,
        "plus_1h_intervals_visible": [0],
        "plus_3h_intervals_visible": [0, 1, 2],
    }


def count_parameters(model: nn.Module) -> int:
    return sum(parameter.numel() for parameter in model.parameters() if parameter.requires_grad)


def seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    try:
        torch.use_deterministic_algorithms(True)
    except RuntimeError:
        pass


def build_model(model_name: str, config: Mapping[str, Any]) -> nn.Module:
    model_config = config["model"]
    if model_name == "passive":
        return PassiveLSTM(
            hidden_size=int(model_config["hidden_size"]),
            num_layers=int(model_config["num_layers"]),
        )
    if model_name == "action_conditioned":
        return ActionConditionedLSTM(
            hidden_size=int(model_config["hidden_size"]),
            num_layers=int(model_config["num_layers"]),
            action_embedding_size=int(model_config["action_embedding_size"]),
        )
    raise ValueError(f"Unsupported model: {model_name}")


def _model_prediction(
    model: nn.Module, x: torch.Tensor, u: torch.Tensor
) -> torch.Tensor:
    return model(x, u)


def train_one_model(
    *,
    model_name: str,
    seed: int,
    config: Mapping[str, Any],
    train_dataset: ForecastDataset,
    validation_dataset: ForecastDataset,
    device: torch.device,
    checkpoint_path: Path,
    checkpoint_provenance: Mapping[str, Any],
) -> tuple[nn.Module, dict[str, Any], pd.DataFrame]:
    seed_everything(seed)
    model = build_model(model_name, config).to(device)
    settings = config["training"]
    generator = torch.Generator().manual_seed(seed)
    train_loader = DataLoader(
        train_dataset,
        batch_size=int(settings["batch_size"]),
        shuffle=True,
        generator=generator,
        num_workers=int(settings["num_workers"]),
    )
    validation_loader = DataLoader(
        validation_dataset,
        batch_size=int(settings["batch_size"]),
        shuffle=False,
        num_workers=int(settings["num_workers"]),
    )
    optimizer = torch.optim.AdamW(
        model.parameters(),
        lr=float(settings["learning_rate"]),
        weight_decay=float(settings["weight_decay"]),
    )
    criterion = nn.MSELoss()
    best_loss = math.inf
    best_epoch = 0
    stale_epochs = 0
    best_state: dict[str, torch.Tensor] | None = None
    history_rows: list[dict[str, Any]] = []
    started = time.perf_counter()

    for epoch in range(1, int(settings["max_epochs"]) + 1):
        model.train()
        train_loss_sum = 0.0
        train_items = 0
        for x_hist, u_future, target in train_loader:
            x_hist = x_hist.to(device)
            u_future = u_future.to(device)
            target = target.to(device)
            optimizer.zero_grad(set_to_none=True)
            prediction = _model_prediction(model, x_hist, u_future)
            loss = criterion(prediction, target)
            if not torch.isfinite(loss):
                raise ActionConditionedError(
                    f"Non-finite training loss: {model_name} seed {seed}"
                )
            loss.backward()
            nn.utils.clip_grad_norm_(
                model.parameters(), float(settings["gradient_clip_norm"])
            )
            optimizer.step()
            train_loss_sum += loss.detach().item() * len(x_hist)
            train_items += len(x_hist)

        model.eval()
        validation_loss_sum = 0.0
        validation_items = 0
        with torch.no_grad():
            for x_hist, u_future, target in validation_loader:
                x_hist = x_hist.to(device)
                u_future = u_future.to(device)
                target = target.to(device)
                loss = criterion(_model_prediction(model, x_hist, u_future), target)
                if not torch.isfinite(loss):
                    raise ActionConditionedError(
                        f"Non-finite validation loss: {model_name} seed {seed}"
                    )
                validation_loss_sum += loss.detach().item() * len(x_hist)
                validation_items += len(x_hist)
        train_loss = train_loss_sum / train_items
        validation_loss = validation_loss_sum / validation_items
        history_rows.append(
            {
                "model": model_name,
                "seed": seed,
                "epoch": epoch,
                "train_scaled_mse": train_loss,
                "validation_scaled_mse": validation_loss,
            }
        )
        if validation_loss < best_loss - 1.0e-10:
            best_loss = validation_loss
            best_epoch = epoch
            stale_epochs = 0
            best_state = {
                name: tensor.detach().cpu().clone()
                for name, tensor in model.state_dict().items()
            }
        else:
            stale_epochs += 1
            if stale_epochs >= int(settings["early_stopping_patience"]):
                break
    runtime = time.perf_counter() - started
    if best_state is None or not math.isfinite(best_loss):
        raise ActionConditionedError(f"No finite checkpoint: {model_name} seed {seed}")
    model.load_state_dict(best_state)
    model.to(device).eval()
    metadata = {
        "status": "PASS",
        "model_name": model_name,
        "seed": seed,
        "best_epoch": best_epoch,
        "epochs_executed": len(history_rows),
        "best_validation_scaled_mse": best_loss,
        "runtime_seconds": runtime,
        "parameter_count": count_parameters(model),
        "history_contract": HISTORY_CONTRACT,
        "lookback_hours": LOOKBACK,
        "forecast_horizons_hours": list(HORIZONS),
        "history_shape": [None, 24, 8],
        "future_action_shape": [None, 3, 3],
        "output_shape": [None, 2, 5],
        "consumes_future_actions": bool(model.consumes_future_actions),
        **dict(checkpoint_provenance),
    }
    save_torch_atomic(
        checkpoint_path,
        {"metadata": metadata, "model_state_dict": best_state},
    )
    metadata["checkpoint_file"] = str(checkpoint_path.relative_to(ROOT))
    metadata["checkpoint_sha256"] = sha256_file(checkpoint_path)
    return model, metadata, pd.DataFrame(history_rows)


def predict_scaled(
    model: nn.Module,
    dataset: ForecastDataset,
    device: torch.device,
    *,
    u_override: np.ndarray | None = None,
    batch_size: int = 512,
) -> np.ndarray:
    if u_override is not None and u_override.shape != dataset.u.shape:
        raise ActionConditionedError("Action override shape differs from U_future")
    predictions: list[np.ndarray] = []
    model.eval()
    with torch.no_grad():
        for start in range(0, len(dataset), batch_size):
            stop = min(start + batch_size, len(dataset))
            x = torch.from_numpy(dataset.x[start:stop]).to(device)
            action_values = dataset.u[start:stop] if u_override is None else u_override[start:stop]
            u = torch.from_numpy(action_values.astype(np.float32)).to(device)
            predictions.append(_model_prediction(model, x, u).cpu().numpy())
    result = np.concatenate(predictions, axis=0)
    if result.shape != (len(dataset), 2, 5) or not np.isfinite(result).all():
        raise ActionConditionedError("Prediction tensor is invalid")
    return result


def inverse_targets(values: np.ndarray, scaler: StandardScaler) -> np.ndarray:
    return scaler.inverse_transform(values.reshape(-1, 5)).reshape(values.shape)


def subset_masks(bundle: SampleBundle) -> dict[str, np.ndarray]:
    return {
        "all": np.ones(len(bundle), dtype=bool),
        "grow_future_off": bundle.metadata["grow_future_off"].to_numpy(bool),
        "grow_future_active": bundle.metadata["grow_future_active"].to_numpy(bool),
        "grow_transition": bundle.metadata["grow_transition"].to_numpy(bool),
    }


def forecast_metric_rows(
    *,
    model_name: str,
    seed: int,
    prediction: np.ndarray,
    truth: np.ndarray,
    masks: Mapping[str, np.ndarray],
    ablation: str = "correct_action",
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for subset, mask in masks.items():
        if not np.any(mask):
            continue
        for horizon_index, horizon in enumerate(HORIZONS):
            for target_index, target in enumerate(SENSOR_COLUMNS):
                error = prediction[mask, horizon_index, target_index] - truth[
                    mask, horizon_index, target_index
                ]
                rows.append(
                    {
                        "model": model_name,
                        "seed": seed,
                        "ablation": ablation,
                        "subset": subset,
                        "horizon_h": horizon,
                        "target": target,
                        "n": int(mask.sum()),
                        "mae": float(np.mean(np.abs(error))),
                        "rmse": float(np.sqrt(np.mean(error**2))),
                        "bias": float(np.mean(error)),
                    }
                )
    return rows


def _prediction_frame(
    bundle: SampleBundle,
    predictions: Mapping[tuple[str, int, str], np.ndarray],
) -> pd.DataFrame:
    columns: dict[str, np.ndarray] = {}
    for horizon_index, horizon in enumerate(HORIZONS):
        for target_index, target in enumerate(SENSOR_COLUMNS):
            columns[f"actual_{target}_h{horizon}"] = bundle.y_raw[
                :, horizon_index, target_index
            ]
    for (model, seed, ablation), values in predictions.items():
        prefix = f"pred_{model}_seed{seed}_{ablation}"
        for horizon_index, horizon in enumerate(HORIZONS):
            for target_index, target in enumerate(SENSOR_COLUMNS):
                columns[f"{prefix}_{target}_h{horizon}"] = values[
                    :, horizon_index, target_index
                ]
    return pd.concat(
        (bundle.metadata.reset_index(drop=True), pd.DataFrame(columns)), axis=1
    )


def _pair_sample_indices(bundle: SampleBundle) -> dict[tuple[str, str], int]:
    return {
        (str(row.run_id), str(row.anchor_timestamp)): int(index)
        for index, row in bundle.metadata.iterrows()
    }


def paired_evaluation(
    *,
    bundle: SampleBundle,
    dataset: ForecastDataset,
    pair_manifest: Sequence[Mapping[str, Any]],
    raw_predictions: Mapping[tuple[str, int], np.ndarray],
    action_models: Mapping[int, nn.Module],
    target_scaler: StandardScaler,
    device: torch.device,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    lookup = _pair_sample_indices(bundle)
    records: list[dict[str, Any]] = []
    sensitivity_rows: list[dict[str, Any]] = []
    validation_pairs = [item for item in pair_manifest if item["split"] == "VALIDATION"]
    for pair in sorted(validation_pairs, key=lambda item: item["pair_id"]):
        context = str(pair["context_id"])
        control_run = f"{context}__control_off"
        intervention_run = f"{context}__{pair['intervention_schedule_id']}"
        control_times = bundle.metadata.loc[
            bundle.metadata["run_id"] == control_run, "anchor_timestamp"
        ]
        for timestamp in control_times:
            control_index = lookup[(control_run, str(timestamp))]
            intervention_index = lookup.get((intervention_run, str(timestamp)))
            if intervention_index is None:
                raise ActionConditionedError(f"Pair anchor missing: {pair['pair_id']}")
            action_diff = bool(
                np.any(
                    bundle.u_future[control_index]
                    != bundle.u_future[intervention_index]
                )
            )
            same_history = bool(
                np.array_equal(dataset.x[control_index], dataset.x[intervention_index])
            )
            for model_name in ("passive", "action_conditioned"):
                for seed in sorted(action_models):
                    prediction = raw_predictions[(model_name, seed)]
                    true_delta = (
                        bundle.y_raw[intervention_index] - bundle.y_raw[control_index]
                    )
                    predicted_delta = (
                        prediction[intervention_index] - prediction[control_index]
                    )
                    for horizon_index, horizon in enumerate(HORIZONS):
                        for target_index, target in enumerate(SENSOR_COLUMNS):
                            records.append(
                                {
                                    "pair_id": pair["pair_id"],
                                    "context_id": context,
                                    "control_run_id": control_run,
                                    "intervention_run_id": intervention_run,
                                    "anchor_timestamp": timestamp,
                                    "schedule_id": pair["intervention_schedule_id"],
                                    "model": model_name,
                                    "seed": seed,
                                    "horizon_h": horizon,
                                    "target": target,
                                    "future_action_diff": action_diff,
                                    "same_history": same_history,
                                    "true_delta": float(true_delta[horizon_index, target_index]),
                                    "predicted_delta": float(
                                        predicted_delta[horizon_index, target_index]
                                    ),
                                }
                            )
            if same_history and action_diff:
                x_same = torch.from_numpy(dataset.x[control_index : control_index + 1]).to(
                    device
                )
                u_control = torch.from_numpy(
                    dataset.u[control_index : control_index + 1]
                ).to(device)
                u_intervention = torch.from_numpy(
                    dataset.u[intervention_index : intervention_index + 1]
                ).to(device)
                true_delta = bundle.y_raw[intervention_index] - bundle.y_raw[control_index]
                for seed, model in action_models.items():
                    model.eval()
                    with torch.no_grad():
                        control_scaled = model(x_same, u_control).cpu().numpy()
                        intervention_scaled = model(x_same, u_intervention).cpu().numpy()
                    control_raw = inverse_targets(control_scaled, target_scaler)[0]
                    intervention_raw = inverse_targets(intervention_scaled, target_scaler)[0]
                    predicted_delta = intervention_raw - control_raw
                    for horizon_index, horizon in enumerate(HORIZONS):
                        for target_index, target in enumerate(SENSOR_COLUMNS):
                            sensitivity_rows.append(
                                {
                                    "pair_id": pair["pair_id"],
                                    "anchor_timestamp": timestamp,
                                    "seed": seed,
                                    "horizon_h": horizon,
                                    "target": target,
                                    "same_history_exact": True,
                                    "future_action_diff": True,
                                    "true_delta": float(true_delta[horizon_index, target_index]),
                                    "predicted_delta": float(
                                        predicted_delta[horizon_index, target_index]
                                    ),
                                }
                            )
    paired = pd.DataFrame(records)
    useful = paired.loc[paired["future_action_diff"]].copy()
    metric_rows: list[dict[str, Any]] = []
    for keys, group in useful.groupby(["model", "seed", "horizon_h", "target"]):
        model_name, seed, horizon, target = keys
        error = group["predicted_delta"].to_numpy() - group["true_delta"].to_numpy()
        meaningful = np.abs(group["true_delta"].to_numpy()) > 1.0e-9
        sign_agreement = (
            float(
                np.mean(
                    np.sign(group.loc[meaningful, "predicted_delta"])
                    == np.sign(group.loc[meaningful, "true_delta"])
                )
            )
            if meaningful.any()
            else math.nan
        )
        metric_rows.append(
            {
                "model": model_name,
                "seed": int(seed),
                "horizon_h": int(horizon),
                "target": target,
                "n": len(group),
                "meaningful_sign_n": int(meaningful.sum()),
                "paired_delta_mae": float(np.mean(np.abs(error))),
                "paired_delta_rmse": float(np.sqrt(np.mean(error**2))),
                "paired_delta_bias": float(np.mean(error)),
                "sign_agreement": sign_agreement,
            }
        )
    sensitivity = pd.DataFrame(sensitivity_rows)
    return paired, pd.DataFrame(metric_rows), sensitivity


def summarize_same_history(frame: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for keys, group in frame.groupby(["seed", "horizon_h", "target"]):
        seed, horizon, target = keys
        true_delta = group["true_delta"].to_numpy()
        predicted_delta = group["predicted_delta"].to_numpy()
        meaningful = np.abs(true_delta) > 1.0e-9
        rows.append(
            {
                "seed": int(seed),
                "horizon_h": int(horizon),
                "target": target,
                "n": len(group),
                "meaningful_sign_n": int(meaningful.sum()),
                "mean_absolute_true_delta": float(np.mean(np.abs(true_delta))),
                "mean_absolute_predicted_delta": float(
                    np.mean(np.abs(predicted_delta))
                ),
                "predicted_delta_bias": float(np.mean(predicted_delta - true_delta)),
                "sign_agreement": (
                    float(
                        np.mean(
                            np.sign(predicted_delta[meaningful])
                            == np.sign(true_delta[meaningful])
                        )
                    )
                    if meaningful.any()
                    else math.nan
                ),
            }
        )
    return pd.DataFrame(rows)


def scaled_rmse(prediction_scaled: np.ndarray, target_scaled: np.ndarray) -> float:
    return float(np.sqrt(np.mean((prediction_scaled - target_scaled) ** 2)))


def _mean_metric(
    frame: pd.DataFrame,
    *,
    model: str | None = None,
    subset: str | None = None,
    target: str | None = None,
    column: str = "rmse",
) -> float:
    selected = frame
    if model is not None:
        selected = selected.loc[selected["model"] == model]
    if subset is not None:
        selected = selected.loc[selected["subset"] == subset]
    if target is not None:
        selected = selected.loc[selected["target"] == target]
    if selected.empty:
        raise ActionConditionedError(
            f"Metric selection is empty: model={model}, subset={subset}, target={target}"
        )
    return float(selected[column].mean())


def classify_action_signal(
    *,
    config: Mapping[str, Any],
    scaled_scores: pd.DataFrame,
    forecast_metrics: pd.DataFrame,
    paired_metrics: pd.DataFrame,
    same_history_summary: pd.DataFrame,
    shuffle_metrics: pd.DataFrame,
) -> dict[str, Any]:
    thresholds = config["readiness_thresholds_predeclared_before_training"]
    scaled_means = scaled_scores.groupby("model")["scaled_rmse"].mean()
    overall_ratio = float(
        scaled_means["action_conditioned"] / scaled_means["passive"]
    )
    active_light_passive = _mean_metric(
        forecast_metrics,
        model="passive",
        subset="grow_future_active",
        target="light_lux",
    )
    active_light_action = _mean_metric(
        forecast_metrics,
        model="action_conditioned",
        subset="grow_future_active",
        target="light_lux",
    )
    active_light_ratio = active_light_action / active_light_passive
    paired_light = paired_metrics.loc[paired_metrics["target"] == "light_lux"]
    passive_paired = float(
        paired_light.loc[paired_light["model"] == "passive", "paired_delta_mae"].mean()
    )
    action_paired = float(
        paired_light.loc[
            paired_light["model"] == "action_conditioned", "paired_delta_mae"
        ].mean()
    )
    paired_ratio = action_paired / passive_paired
    light_sensitivity = same_history_summary.loc[
        same_history_summary["target"] == "light_lux"
    ]
    meaningful = light_sensitivity.loc[light_sensitivity["meaningful_sign_n"] > 0]
    sign_agreement = float(meaningful["sign_agreement"].mean())
    mean_absolute_delta = float(
        light_sensitivity["mean_absolute_predicted_delta"].mean()
    )
    correct_shuffle = shuffle_metrics.loc[
        (shuffle_metrics["subset"] == "grow_future_active")
        & (shuffle_metrics["target"] == "light_lux")
    ]
    correct_rmse = float(
        correct_shuffle.loc[
            correct_shuffle["ablation"] == "correct_action", "rmse"
        ].mean()
    )
    shuffled_rmse = float(
        correct_shuffle.loc[
            correct_shuffle["ablation"] == "shuffled_action", "rmse"
        ].mean()
    )
    shuffle_ratio = shuffled_rmse / correct_rmse
    checks = {
        "overall_quality": overall_ratio
        <= float(thresholds["maximum_action_to_passive_overall_scaled_rmse_ratio"]),
        "grow_active_light_improvement": active_light_ratio
        <= float(
            thresholds["maximum_action_to_passive_grow_active_light_rmse_ratio"]
        ),
        "paired_light_delta_improvement": paired_ratio
        <= float(
            thresholds["maximum_action_to_passive_paired_light_delta_mae_ratio"]
        ),
        "same_history_light_sign": sign_agreement
        >= float(thresholds["minimum_same_history_light_delta_sign_agreement"]),
        "same_history_light_magnitude": mean_absolute_delta
        >= float(thresholds["minimum_same_history_mean_absolute_light_delta_lux"]),
        "shuffle_degradation": shuffle_ratio
        >= float(
            thresholds["minimum_shuffled_to_correct_grow_active_light_rmse_ratio"]
        ),
    }
    action_specific = [
        checks[name]
        for name in (
            "grow_active_light_improvement",
            "paired_light_delta_improvement",
            "same_history_light_sign",
            "same_history_light_magnitude",
            "shuffle_degradation",
        )
    ]
    if all(checks.values()):
        status = "ACTION_SIGNAL_LEARNED"
    elif checks["overall_quality"] and sum(action_specific) >= 3:
        status = "PARTIAL"
    elif sum(action_specific) == 0:
        status = "ACTION_SIGNAL_NOT_LEARNED"
    else:
        status = "REVIEW_REQUIRED"
    return {
        "ACTION_SIGNAL_LEARNING_STATUS": status,
        "thresholds": dict(thresholds),
        "checks": checks,
        "observed": {
            "action_to_passive_overall_scaled_rmse_ratio": overall_ratio,
            "action_to_passive_grow_active_light_rmse_ratio": active_light_ratio,
            "action_to_passive_paired_light_delta_mae_ratio": paired_ratio,
            "same_history_light_delta_sign_agreement": sign_agreement,
            "same_history_mean_absolute_light_delta_lux": mean_absolute_delta,
            "shuffled_to_correct_grow_active_light_rmse_ratio": shuffle_ratio,
        },
        "synthetic_intervention_is_real_world_causal_proof": False,
        "validation_is_final_test": False,
    }


def create_plots(
    *,
    artifact_root: Path,
    histories: pd.DataFrame,
    forecast_metrics: pd.DataFrame,
    paired_predictions: pd.DataFrame,
    shuffle_metrics: pd.DataFrame,
) -> list[str]:
    plot_root = artifact_root / "plots"
    plot_root.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []

    figure, axes = plt.subplots(1, 2, figsize=(11, 4), constrained_layout=True)
    for (model, seed), group in histories.groupby(["model", "seed"]):
        axes[0].plot(group["epoch"], group["train_scaled_mse"], alpha=0.7, label=f"{model}-{seed}")
        axes[1].plot(group["epoch"], group["validation_scaled_mse"], alpha=0.7, label=f"{model}-{seed}")
    axes[0].set(title="Training loss", xlabel="Epoch", ylabel="Scaled MSE")
    axes[1].set(title="Validation loss", xlabel="Epoch", ylabel="Scaled MSE")
    axes[1].legend(fontsize=7, ncol=2)
    path = plot_root / "training_curves.png"
    figure.savefig(path, dpi=150)
    plt.close(figure)
    paths.append(path)

    selected = forecast_metrics.loc[
        (forecast_metrics["subset"] == "all")
        & (forecast_metrics["target"].isin(["air_temperature", "light_lux"]))
    ]
    summary = selected.groupby(["model", "target"])["rmse"].mean().unstack(0)
    axes = summary.plot(kind="bar", figsize=(8, 4), rot=0, title="Validation RMSE")
    axes.set_ylabel("RMSE in physical units")
    figure = axes.get_figure()
    figure.tight_layout()
    path = plot_root / "forecast_comparison.png"
    figure.savefig(path, dpi=150)
    plt.close(figure)
    paths.append(path)

    active = forecast_metrics.loc[
        (forecast_metrics["subset"] == "grow_future_active")
        & (forecast_metrics["target"] == "light_lux")
    ]
    summary = active.groupby(["model", "horizon_h"])["rmse"].mean().unstack(0)
    axes = summary.plot(kind="bar", figsize=(8, 4), rot=0, title="Grow-light-active light RMSE")
    axes.set_ylabel("lux")
    figure = axes.get_figure()
    figure.tight_layout()
    path = plot_root / "intervention_subset_comparison.png"
    figure.savefig(path, dpi=150)
    plt.close(figure)
    paths.append(path)

    for target, filename in (
        ("light_lux", "paired_delta_light_lux.png"),
        ("air_temperature", "paired_delta_air_temperature.png"),
    ):
        frame = paired_predictions.loc[
            (paired_predictions["target"] == target)
            & paired_predictions["future_action_diff"]
            & (paired_predictions["model"] == "action_conditioned")
        ]
        figure, axis = plt.subplots(figsize=(5, 5), constrained_layout=True)
        axis.scatter(frame["true_delta"], frame["predicted_delta"], s=7, alpha=0.25)
        limits = [
            min(frame["true_delta"].min(), frame["predicted_delta"].min()),
            max(frame["true_delta"].max(), frame["predicted_delta"].max()),
        ]
        axis.plot(limits, limits, color="black", linewidth=1)
        axis.set(title=f"Paired delta: {target}", xlabel="Simulator delta", ylabel="Predicted delta")
        path = plot_root / filename
        figure.savefig(path, dpi=150)
        plt.close(figure)
        paths.append(path)

    frame = shuffle_metrics.loc[
        (shuffle_metrics["subset"] == "grow_future_active")
        & (shuffle_metrics["target"] == "light_lux")
    ]
    summary = frame.groupby("ablation")["rmse"].mean()
    axes = summary.plot(kind="bar", figsize=(7, 4), rot=0, title="Action-plan ablation")
    axes.set_ylabel("Grow-active light RMSE (lux)")
    figure = axes.get_figure()
    figure.tight_layout()
    path = plot_root / "action_shuffle_comparison.png"
    figure.savefig(path, dpi=150)
    plt.close(figure)
    paths.append(path)
    return [str(path.relative_to(ROOT)) for path in paths]


def _markdown_table(frame: pd.DataFrame) -> str:
    def render(value: Any) -> str:
        if pd.isna(value):
            return "NA"
        if isinstance(value, (float, np.floating)):
            return f"{float(value):.6g}"
        return str(value).replace("|", "\\|")

    headers = [str(column) for column in frame.columns]
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    lines.extend(
        "| " + " | ".join(render(value) for value in row) + " |"
        for row in frame.itertuples(index=False, name=None)
    )
    return "\n".join(lines)


def _format_metric_table(metrics: pd.DataFrame, subset: str) -> str:
    frame = metrics.loc[metrics["subset"] == subset].copy()
    summary = (
        frame.groupby(["model", "horizon_h", "target"])[["mae", "rmse"]]
        .mean()
        .reset_index()
    )
    return _markdown_table(summary)


def write_scientific_report(
    *,
    manifest: Mapping[str, Any],
    forecast_metrics: pd.DataFrame,
    paired_metrics: pd.DataFrame,
    same_history: pd.DataFrame,
    shuffle_metrics: pd.DataFrame,
    zero_metrics: pd.DataFrame,
) -> Path:
    action_status = manifest["action_signal"]["ACTION_SIGNAL_LEARNING_STATUS"]
    diagnostic_action_signal = manifest["action_signal"].get(
        "diagnostic_results_before_contract_block", manifest["action_signal"]
    )
    observed = diagnostic_action_signal["observed"]
    temporal_audit = manifest.get("leakage_gates", {}).get(
        "algebraic_light_temporal_contract", {"status": "NOT_AUDITED"}
    )
    paired_summary = (
        paired_metrics.loc[paired_metrics["target"].isin(["light_lux", "air_temperature"])]
        .groupby(["model", "horizon_h", "target"])[
            ["paired_delta_mae", "paired_delta_rmse", "paired_delta_bias", "sign_agreement"]
        ]
        .mean()
        .reset_index()
    )
    sensitivity_summary = (
        same_history.loc[same_history["target"].isin(["light_lux", "air_temperature"])]
        .groupby(["horizon_h", "target"])[
            ["mean_absolute_predicted_delta", "sign_agreement"]
        ]
        .mean()
        .reset_index()
    )
    shuffle_summary = (
        shuffle_metrics.loc[
            (shuffle_metrics["subset"] == "grow_future_active")
            & (shuffle_metrics["target"].isin(["light_lux", "air_temperature"]))
        ]
        .groupby(["ablation", "horizon_h", "target"])["rmse"]
        .mean()
        .reset_index()
    )
    zero_summary = (
        zero_metrics.loc[
            (zero_metrics["subset"] == "grow_future_active")
            & (zero_metrics["target"].isin(["light_lux", "air_temperature"]))
        ]
        .groupby(["ablation", "horizon_h", "target"])["rmse"]
        .mean()
        .reset_index()
    )
    text = f"""# Action-Conditioned LSTM V1 Report

## Background

Notebook 05 found historical pump support, policy-confounded fan support, and no grow-light intervention support. Notebook 06 repaired grow-light support with 108 bounded, paired synthetic runs and reached `READY_FOR_ACTION_CONDITIONED_MODELING`. This milestone uses that final targeted dataset only.

## Notebook 04 Forecasting Contract

Notebook 04 is architecture and optimizer context only. Its boundary-state actuator contract is not reused. Milestone 07 explicitly introduces `{HISTORY_CONTRACT}`.

## Notebook 05 Actuator Audit Result

Pump was `SUPPORTED`; fan was `SUPPORTED` but policy-confounded; grow light was `TARGETED_DATA_REQUIRED`. These historical conclusions are preserved.

## Notebook 06 Targeted Intervention Result

Final targeted readiness is `READY_FOR_ACTION_CONDITIONED_MODELING`: 108 unique runs, 72 pair comparisons, 7,776 scored rows, no held-out CSV, and no 2025 data. The pilot and final readiness remain distinct.

## Why Future Actions Require A New Model Contract

Row `t` sensors are states at `t`, while row `t` duty is exposure over `[t,t+1h)`. Consequently duty at `t` is future plan interval zero and cannot enter history ending at `t`.

## Temporal Alignment

History sensors use `t-23..t`; their aligned duty values use rows `t-24..t-1`, representing intervals ending at each sensor timestamp. Future actions use rows `t..t+2`; targets are sensors at `t+1` and `t+3`.

## Action-Conditioned History Contract V1

`X_hist` has shape `[B,24,8]`: five scaled sensor states plus three unscaled previous-interval duty fractions. Provenance and natural-light audit context are excluded.

## Future Action Plan

`U_future` has shape `[B,3,3]` in pump, fan, grow-light order. The +1h head receives only interval zero; the +3h head receives all three intervals.

## No-Leakage Design

The deterministic toy gate proves the duty columns at `t` are absent from history and present at `U_future[0]`. The architecture gate proves changing intervals one and two leaves +1h output identical. Windows remain within one run, window, and split.

The post-training row-level audit nevertheless found a **blocking indirect leak**: persisted `light_lux[t]` changes contemporaneously with grow-light duty row `t`, although that duty is declared as future interval `[t,t+1h)`. It found `{temporal_audit.get('eligible_history_rows_where_u0_is_visible_through_light_t', 0)}` eligible history rows where U0 is visible through `light_lux[t]`, and `{temporal_audit.get('plus_1_targets_requiring_u1_under_persisted_light_semantics', 0)}` +1 target rows whose algebraic light response requires U1. Status: `{temporal_audit.get('status')}`. The direct duty-column toy test was necessary but not sufficient.

## Dataset Construction

Notebook 06 persisted 72 scored hours per run. Milestone 07 replayed each of 36 control contexts to recover its immutable 24-hour lead-in, and accepted it only after the scored tail reproduced the persisted control at maximum absolute difference `{manifest['data']['lead_in_maximum_absolute_scored_difference']:.3g}`. Pair tables were not expanded into training rows.

## Train / Validation

TRAIN uses 54 runs from 2019/2022 and `{manifest['data']['train_samples']}` forecast anchors. VALIDATION uses 54 runs from 2024 and `{manifest['data']['validation_samples']}` anchors. Held-out scenarios and year 2025 remain embargoed.

## Preprocessing

History sensor and target `StandardScaler` objects were fit on TRAIN only. Past and future duty fractions remain in `[0,1]`.

## Passive LSTM Baseline

The matched passive model uses the same `[B,24,8]` history encoder, targets, split, scalers, seeds, optimizer, and stopping policy, but ignores `U_future`. Parameter count: `{manifest['models']['parameter_counts']['passive']}`.

## Action-Conditioned LSTM

The action model uses horizon-specific action encoders and has `{manifest['models']['parameter_counts']['action_conditioned']}` trainable parameters. It makes no real-world causal claim.

## Training Protocol

Three seeds `{manifest['training']['seeds']}` were trained with AdamW, learning rate 0.001, batch size 256, equal-weight scaled-target MSE, gradient clipping 1.0, and early stopping patience 7. Device: `{manifest['environment']['device']}`. Total training runtime: `{manifest['training']['runtime_seconds']:.2f}` seconds.

## Standard Forecast Results

The following completed model outputs are retained as diagnostics only because the temporal contract audit blocked scientific readiness.

{_format_metric_table(forecast_metrics, 'all')}

## Grow-Light Active Results

{_format_metric_table(forecast_metrics, 'grow_future_active')}

## Transition Results

{_format_metric_table(forecast_metrics, 'grow_transition')}

## Paired Response Results

{_markdown_table(paired_summary)}

These deltas compare controlled synthetic intervention responses, not real-world causal effects.

## Same-History Action Sensitivity

{_markdown_table(sensitivity_summary)}

## Action Shuffle Ablation

{_markdown_table(shuffle_summary)}

The shuffled/correct grow-active light RMSE ratio is `{observed['shuffled_to_correct_grow_active_light_rmse_ratio']:.6g}`.

## Zero-Action Diagnostic

{_markdown_table(zero_summary)}

Zero-action results are a model diagnostic and are not causal counterfactual estimates.

## Multi-Seed Robustness

All seed-specific checkpoints and metrics are retained. The manifest and `seed_summary.csv` report means and standard deviations; no best seed is hidden.

## Limitations

- Validation is development evidence, not the final held-out generalization test.
- Fan remains policy-confounded; results describe action-conditioned predictive dynamics.
- Pump support is not interpreted as clean intervention identification here.
- Synthetic paired effects are not proof of real-world causality.
- Deployment still requires real sensor calibration, including the soil-moisture adapter.

## Action Signal Learning Status

`ACTION_SIGNAL_LEARNING_STATUS = {action_status}`

The numerical thresholds were committed in `action_conditioned_lstm_v1.json` before training. The initial metric-only classification was `{diagnostic_action_signal['ACTION_SIGNAL_LEARNING_STATUS']}`, but it is superseded by `REVIEW_REQUIRED` because a hard temporal-alignment gate failed. Thresholds and completed diagnostics remain persisted; none were adjusted after the result.

## Next Step

Do not begin another milestone automatically. First resolve the light timestamp convention without changing the +1 horizon-safety rule: either persist interval-end/interval-average illuminance aligned to U0, or explicitly redefine the light target and regenerate only the bounded Notebook 06 intervention windows. Then rerun the unchanged V1 architecture. Do not add a custom causal/pairwise loss, relax thresholds, or proceed to candidate-action optimization while this contract is ambiguous.
"""
    path = ROOT / "ACTION_CONDITIONED_LSTM_V1_REPORT.md"
    path.write_text(text, encoding="utf-8")
    return path


def _seed_summary(
    forecast_metrics: pd.DataFrame, scaled_scores: pd.DataFrame
) -> pd.DataFrame:
    forecast = (
        forecast_metrics.groupby(["model", "subset", "horizon_h", "target"])[
            ["mae", "rmse"]
        ]
        .agg(["mean", "std"])
        .reset_index()
    )
    forecast.columns = [
        "_".join(str(part) for part in column if part).rstrip("_")
        if isinstance(column, tuple)
        else str(column)
        for column in forecast.columns
    ]
    forecast.insert(0, "summary_type", "physical_forecast")
    scaled = (
        scaled_scores.groupby("model")["scaled_rmse"]
        .agg(["mean", "std"])
        .reset_index()
    )
    scaled.insert(0, "summary_type", "overall_scaled_rmse")
    scaled["subset"] = "all"
    scaled["horizon_h"] = "all"
    scaled["target"] = "all_scaled_targets"
    scaled = scaled.rename(
        columns={"mean": "rmse_mean", "std": "rmse_std"}
    )
    scaled["mae_mean"] = math.nan
    scaled["mae_std"] = math.nan
    columns = [
        "summary_type",
        "model",
        "subset",
        "horizon_h",
        "target",
        "mae_mean",
        "mae_std",
        "rmse_mean",
        "rmse_std",
    ]
    return pd.concat((forecast[columns], scaled[columns]), ignore_index=True)


def _artifact_inventory(artifact_root: Path) -> list[dict[str, Any]]:
    files = []
    for path in sorted(item for item in artifact_root.rglob("*") if item.is_file()):
        if path.name == "manifest.json" or path.suffix == ".tmp":
            continue
        files.append(
            {
                "path": str(path.relative_to(ROOT)),
                "sha256": sha256_file(path),
                "bytes": path.stat().st_size,
            }
        )
    return files


def run_experiment(config_path: Path = CONFIG_PATH) -> dict[str, Any]:
    experiment_started = time.perf_counter()
    config = load_experiment_config(config_path)
    artifact_root = resolve_path(config["artifact_directory"])
    for leaf in (
        "checkpoints",
        "data",
        "histories",
        "metrics",
        "plots",
        "predictions",
        "preprocessing",
    ):
        (artifact_root / leaf).mkdir(parents=True, exist_ok=True)
    config_copy_path = artifact_root / "experiment_config.json"
    write_json_atomic(config_copy_path, config)
    config_hash = sha256_file(config_copy_path)

    prior_gate = verify_notebook06_readiness(config)
    toy_gate = deterministic_toy_alignment_test()
    runs, run_manifest, pair_manifest, data_provenance = load_run_series(
        config, artifact_root
    )
    train_bundle = build_samples(runs, "TRAIN")
    validation_bundle = build_samples(runs, "VALIDATION")
    temporal_contract_audit = audit_algebraic_light_temporal_contract(
        run_manifest=run_manifest,
        pair_manifest=pair_manifest,
        artifact_root=artifact_root,
    )
    if temporal_contract_audit["status"] != "PASS":
        raise ActionConditionedError(
            "ACTION_CONDITIONED_HISTORY_CONTRACT_V1 is blocked by persisted "
            "algebraic light timing: " + temporal_contract_audit["reason"]
        )
    sensor_scaler, target_scaler, scaler_provenance = fit_train_only_scalers(
        train_bundle, artifact_root
    )
    train_dataset = ForecastDataset(train_bundle, sensor_scaler, target_scaler)
    validation_dataset = ForecastDataset(
        validation_bundle, sensor_scaler, target_scaler
    )

    seed_everything(int(config["seeds"][0]))
    isolation_model = build_model("action_conditioned", config)
    if not isinstance(isolation_model, ActionConditionedLSTM):
        raise ActionConditionedError("Action model factory returned wrong type")
    isolation_gate = horizon_isolation_test(isolation_model)
    passive_probe = build_model("passive", config).eval()
    probe_x = torch.zeros((2, 24, 8))
    probe_u_1 = torch.zeros((2, 3, 3))
    probe_u_2 = torch.ones((2, 3, 3))
    with torch.no_grad():
        passive_difference = float(
            torch.max(torch.abs(passive_probe(probe_x, probe_u_1) - passive_probe(probe_x, probe_u_2)))
        )
    if passive_difference != 0.0:
        raise ActionConditionedError("Passive model unexpectedly consumes U_future")

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    checkpoint_provenance = {
        "experiment_config_sha256": config_hash,
        "targeted_run_manifest_sha256": prior_gate["run_manifest_sha256"],
        "targeted_pair_manifest_sha256": prior_gate["pair_manifest_sha256"],
        "history_sensor_scaler_sha256": scaler_provenance[
            "history_sensor_scaler_sha256"
        ],
        "target_scaler_sha256": scaler_provenance["target_scaler_sha256"],
        "train_samples": len(train_bundle),
        "validation_samples": len(validation_bundle),
        "fit_split": "TRAIN_ONLY",
        "held_out_csv_loaded": False,
        "year_2025_used": False,
        "final_tests_executed": False,
        "llm_used": False,
        "mpc_implemented": False,
        "torch_version": torch.__version__,
        "device": str(device),
    }
    models: dict[tuple[str, int], nn.Module] = {}
    checkpoints: list[dict[str, Any]] = []
    histories: list[pd.DataFrame] = []
    training_started = time.perf_counter()
    for seed in config["seeds"]:
        for model_name in ("passive", "action_conditioned"):
            checkpoint_path = (
                artifact_root / "checkpoints" / f"{model_name}_seed_{seed}.pt"
            )
            model, metadata, history = train_one_model(
                model_name=model_name,
                seed=int(seed),
                config=config,
                train_dataset=train_dataset,
                validation_dataset=validation_dataset,
                device=device,
                checkpoint_path=checkpoint_path,
                checkpoint_provenance=checkpoint_provenance,
            )
            models[(model_name, int(seed))] = model
            checkpoints.append(metadata)
            histories.append(history)
    training_runtime = time.perf_counter() - training_started
    history_frame = pd.concat(histories, ignore_index=True)
    write_csv_atomic(artifact_root / "histories" / "training_history.csv", history_frame)

    target_scaled = validation_dataset.y
    raw_predictions: dict[tuple[str, int], np.ndarray] = {}
    all_prediction_variants: dict[tuple[str, int, str], np.ndarray] = {}
    scaled_score_rows: list[dict[str, Any]] = []
    forecast_rows: list[dict[str, Any]] = []
    masks = subset_masks(validation_bundle)
    for (model_name, seed), model in models.items():
        prediction_scaled = predict_scaled(model, validation_dataset, device)
        prediction_raw = inverse_targets(prediction_scaled, target_scaler)
        raw_predictions[(model_name, seed)] = prediction_raw
        all_prediction_variants[(model_name, seed, "correct_action")] = prediction_raw
        scaled_score_rows.append(
            {
                "model": model_name,
                "seed": seed,
                "scaled_rmse": scaled_rmse(prediction_scaled, target_scaled),
            }
        )
        forecast_rows.extend(
            forecast_metric_rows(
                model_name=model_name,
                seed=seed,
                prediction=prediction_raw,
                truth=validation_bundle.y_raw,
                masks=masks,
            )
        )
    persistence = np.repeat(validation_bundle.current_raw[:, None, :], 2, axis=1)
    all_prediction_variants[("persistence", -1, "correct_action")] = persistence
    forecast_rows.extend(
        forecast_metric_rows(
            model_name="persistence",
            seed=-1,
            prediction=persistence,
            truth=validation_bundle.y_raw,
            masks=masks,
        )
    )
    scaled_scores = pd.DataFrame(scaled_score_rows)
    forecast_metrics_all = pd.DataFrame(forecast_rows)
    forecast_metrics = forecast_metrics_all.loc[
        forecast_metrics_all["subset"] == "all"
    ].reset_index(drop=True)
    subset_metrics = forecast_metrics_all.loc[
        forecast_metrics_all["subset"] != "all"
    ].reset_index(drop=True)

    permutation = np.random.default_rng(int(config["shuffle_seed"])).permutation(
        len(validation_dataset)
    )
    if np.array_equal(permutation, np.arange(len(permutation))):
        raise ActionConditionedError("Deterministic shuffle unexpectedly produced identity")
    shuffled_u = validation_dataset.u[permutation].copy()
    zero_u = np.zeros_like(validation_dataset.u)
    shuffle_rows: list[dict[str, Any]] = []
    zero_rows: list[dict[str, Any]] = []
    shuffled_raw: dict[tuple[str, int], np.ndarray] = {}
    zero_raw: dict[tuple[str, int], np.ndarray] = {}
    for seed in config["seeds"]:
        model = models[("action_conditioned", int(seed))]
        correct_raw = raw_predictions[("action_conditioned", int(seed))]
        shuffled_scaled = predict_scaled(
            model, validation_dataset, device, u_override=shuffled_u
        )
        zero_scaled = predict_scaled(model, validation_dataset, device, u_override=zero_u)
        shuffled = inverse_targets(shuffled_scaled, target_scaler)
        zero = inverse_targets(zero_scaled, target_scaler)
        shuffled_raw[("action_conditioned", int(seed))] = shuffled
        zero_raw[("action_conditioned", int(seed))] = zero
        all_prediction_variants[("action_conditioned", int(seed), "shuffled_action")] = shuffled
        all_prediction_variants[("action_conditioned", int(seed), "zero_action")] = zero
        shuffle_rows.extend(
            forecast_metric_rows(
                model_name="action_conditioned",
                seed=int(seed),
                prediction=correct_raw,
                truth=validation_bundle.y_raw,
                masks=masks,
                ablation="correct_action",
            )
        )
        shuffle_rows.extend(
            forecast_metric_rows(
                model_name="action_conditioned",
                seed=int(seed),
                prediction=shuffled,
                truth=validation_bundle.y_raw,
                masks=masks,
                ablation="shuffled_action",
            )
        )
        zero_rows.extend(
            forecast_metric_rows(
                model_name="action_conditioned",
                seed=int(seed),
                prediction=correct_raw,
                truth=validation_bundle.y_raw,
                masks=masks,
                ablation="correct_action",
            )
        )
        zero_rows.extend(
            forecast_metric_rows(
                model_name="action_conditioned",
                seed=int(seed),
                prediction=zero,
                truth=validation_bundle.y_raw,
                masks=masks,
                ablation="zero_action",
            )
        )
    shuffle_metrics = pd.DataFrame(shuffle_rows)
    zero_metrics = pd.DataFrame(zero_rows)

    action_models = {
        int(seed): models[("action_conditioned", int(seed))]
        for seed in config["seeds"]
    }
    paired_predictions, paired_metrics, same_history_raw = paired_evaluation(
        bundle=validation_bundle,
        dataset=validation_dataset,
        pair_manifest=pair_manifest,
        raw_predictions=raw_predictions,
        action_models=action_models,
        target_scaler=target_scaler,
        device=device,
    )
    same_history_summary = summarize_same_history(same_history_raw)

    shuffled_pair_inputs = {
        ("passive", int(seed)): raw_predictions[("passive", int(seed))]
        for seed in config["seeds"]
    }
    shuffled_pair_inputs.update(shuffled_raw)
    _, shuffled_paired_metrics, _ = paired_evaluation(
        bundle=validation_bundle,
        dataset=validation_dataset,
        pair_manifest=pair_manifest,
        raw_predictions=shuffled_pair_inputs,
        action_models=action_models,
        target_scaler=target_scaler,
        device=device,
    )
    shuffled_paired_metrics = shuffled_paired_metrics.loc[
        shuffled_paired_metrics["model"] == "action_conditioned"
    ].copy()
    shuffled_paired_metrics["ablation"] = "shuffled_action"
    zero_pair_inputs = {
        ("passive", int(seed)): raw_predictions[("passive", int(seed))]
        for seed in config["seeds"]
    }
    zero_pair_inputs.update(zero_raw)
    _, zero_paired_metrics, _ = paired_evaluation(
        bundle=validation_bundle,
        dataset=validation_dataset,
        pair_manifest=pair_manifest,
        raw_predictions=zero_pair_inputs,
        action_models=action_models,
        target_scaler=target_scaler,
        device=device,
    )
    zero_paired_metrics = zero_paired_metrics.loc[
        zero_paired_metrics["model"] == "action_conditioned"
    ].copy()
    zero_paired_metrics["ablation"] = "zero_action"

    action_signal = classify_action_signal(
        config=config,
        scaled_scores=scaled_scores,
        forecast_metrics=forecast_metrics_all,
        paired_metrics=paired_metrics,
        same_history_summary=same_history_summary,
        shuffle_metrics=shuffle_metrics,
    )
    seed_summary = _seed_summary(forecast_metrics_all, scaled_scores)
    prediction_frame = _prediction_frame(validation_bundle, all_prediction_variants)

    metric_root = artifact_root / "metrics"
    prediction_root = artifact_root / "predictions"
    outputs = {
        metric_root / "forecast_metrics.csv": forecast_metrics,
        metric_root / "subset_metrics.csv": subset_metrics,
        metric_root / "paired_delta_metrics.csv": paired_metrics,
        metric_root / "same_history_sensitivity.csv": same_history_summary,
        metric_root / "same_history_sensitivity_raw.csv": same_history_raw,
        metric_root / "action_shuffle_metrics.csv": shuffle_metrics,
        metric_root / "action_shuffle_paired_metrics.csv": shuffled_paired_metrics,
        metric_root / "zero_action_metrics.csv": zero_metrics,
        metric_root / "zero_action_paired_metrics.csv": zero_paired_metrics,
        metric_root / "scaled_scores.csv": scaled_scores,
        metric_root / "seed_summary.csv": seed_summary,
        prediction_root / "validation_predictions.csv": prediction_frame,
        prediction_root / "paired_predictions.csv": paired_predictions,
    }
    for path, frame in outputs.items():
        if frame.empty:
            raise ActionConditionedError(f"Refusing to persist empty artifact: {path}")
        write_csv_atomic(path, frame)

    plot_files = create_plots(
        artifact_root=artifact_root,
        histories=history_frame,
        forecast_metrics=forecast_metrics_all,
        paired_predictions=paired_predictions,
        shuffle_metrics=shuffle_metrics,
    )
    split_counts = validation_bundle.metadata[
        ["grow_future_off", "grow_future_active", "grow_transition"]
    ].sum()
    pair_action_rows = int(
        paired_predictions.loc[paired_predictions["future_action_diff"], [
            "pair_id", "anchor_timestamp"
        ]].drop_duplicates().shape[0]
    )
    same_history_rows = int(
        same_history_raw[["pair_id", "anchor_timestamp"]].drop_duplicates().shape[0]
    )
    parameter_counts = {
        name: count_parameters(models[(name, int(config["seeds"][0]))])
        for name in ("passive", "action_conditioned")
    }
    manifest = {
        "schema_version": "1.0",
        "milestone": "ACTION_CONDITIONED_LSTM_V1",
        "EXPERIMENT_STATUS": "SUCCESS",
        "MODEL_TRAINING_EXECUTED": True,
        "FINAL_TESTS_EXECUTED": False,
        "LLM_USED": False,
        "MPC_IMPLEMENTED": False,
        "prior_checkpoint": prior_gate,
        "contract": {
            "name": HISTORY_CONTRACT,
            "lookback_hours": LOOKBACK,
            "history_shape": [None, 24, 8],
            "history_features": list(HISTORY_FEATURES),
            "history_action_alignment": "sensor[tau] + duty[tau-1] for interval ending at tau",
            "future_action_shape": [None, 3, 3],
            "future_action_semantics": [
                "[t,t+1h)",
                "[t+1h,t+2h)",
                "[t+2h,t+3h)",
            ],
            "targets": list(SENSOR_COLUMNS),
            "target_horizons_hours": list(HORIZONS),
            "output_shape": [None, 2, 5],
            "provenance_feature_count": 0,
            "natural_light_audit_feature_count": 0,
        },
        "leakage_gates": {
            "toy_history_future_alignment": toy_gate,
            "horizon_action_isolation": isolation_gate,
            "algebraic_light_temporal_contract": temporal_contract_audit,
            "passive_action_difference": passive_difference,
            "cross_run": "PASS",
            "cross_window": "PASS",
            "cross_split": "PASS",
            "scaler_provenance": "TRAIN_ONLY",
        },
        "data": {
            **data_provenance,
            "train_runs": 54,
            "validation_runs": 54,
            "train_samples": len(train_bundle),
            "validation_samples": len(validation_bundle),
            "grow_future_off_validation_samples": int(split_counts["grow_future_off"]),
            "grow_future_active_validation_samples": int(split_counts["grow_future_active"]),
            "grow_transition_validation_samples": int(split_counts["grow_transition"]),
            "paired_validation_contexts": sum(
                item["split"] == "VALIDATION" for item in pair_manifest
            ),
            "paired_action_different_anchors": pair_action_rows,
            "same_history_action_different_anchors": same_history_rows,
            "lead_in_maximum_absolute_scored_difference": data_provenance[
                "lead_in"
            ]["maximum_absolute_scored_difference"],
        },
        "preprocessing": scaler_provenance,
        "models": {
            "primary_models": ["passive", "action_conditioned"],
            "parameter_counts": parameter_counts,
            "checkpoints": checkpoints,
            "persistence_reference": True,
        },
        "training": {
            "seeds": list(config["seeds"]),
            "runs": 6,
            "runtime_seconds": training_runtime,
            **dict(config["training"]),
        },
        "environment": {
            "device": str(device),
            "torch_version": torch.__version__,
            "cuda_available": torch.cuda.is_available(),
            "cuda_version": torch.version.cuda,
            "python_pid": os.getpid(),
        },
        "action_signal": action_signal,
        "plots": plot_files,
        "experiment_config_file": str(config_copy_path.relative_to(ROOT)),
        "experiment_config_sha256": config_hash,
        "runtime_seconds": time.perf_counter() - experiment_started,
        "completion_flags": {
            "training_complete": True,
            "forecast_evaluation_complete": True,
            "paired_evaluation_complete": True,
            "same_history_sensitivity_complete": True,
            "shuffle_ablation_complete": True,
            "zero_action_ablation_complete": True,
            "final_test_executed": False,
        },
    }
    manifest_path = artifact_root / "manifest.json"
    write_json_atomic(manifest_path, manifest)
    report_path = write_scientific_report(
        manifest=manifest,
        forecast_metrics=forecast_metrics_all,
        paired_metrics=paired_metrics,
        same_history=same_history_summary,
        shuffle_metrics=shuffle_metrics,
        zero_metrics=zero_metrics,
    )
    manifest["scientific_report"] = str(report_path.relative_to(ROOT))
    manifest["scientific_report_sha256"] = sha256_file(report_path)
    manifest["artifacts"] = _artifact_inventory(artifact_root)
    write_json_atomic(manifest_path, manifest)
    return manifest


def load_completed_manifest(config_path: Path = CONFIG_PATH) -> dict[str, Any]:
    config = load_experiment_config(config_path)
    path = resolve_path(config["artifact_directory"]) / "manifest.json"
    manifest = load_json(path)
    if manifest.get("EXPERIMENT_STATUS") != "SUCCESS":
        raise ActionConditionedError("Milestone 07 artifact manifest is incomplete")
    return manifest


def finalize_existing_artifacts(config_path: Path = CONFIG_PATH) -> dict[str, Any]:
    """Finish report/inventory after a non-scientific rendering interruption."""

    config = load_experiment_config(config_path)
    artifact_root = resolve_path(config["artifact_directory"])
    manifest_path = artifact_root / "manifest.json"
    manifest = load_json(manifest_path)
    required_flags = manifest.get("completion_flags", {})
    if manifest.get("EXPERIMENT_STATUS") != "SUCCESS" or not all(
        required_flags.get(name) is expected
        for name, expected in {
            "training_complete": True,
            "forecast_evaluation_complete": True,
            "paired_evaluation_complete": True,
            "same_history_sensitivity_complete": True,
            "shuffle_ablation_complete": True,
            "zero_action_ablation_complete": True,
            "final_test_executed": False,
        }.items()
    ):
        raise ActionConditionedError(
            "Existing artifacts are not complete enough for report-only finalization"
        )
    metric_root = artifact_root / "metrics"
    report_path = write_scientific_report(
        manifest=manifest,
        forecast_metrics=pd.concat(
            (
                pd.read_csv(metric_root / "forecast_metrics.csv"),
                pd.read_csv(metric_root / "subset_metrics.csv"),
            ),
            ignore_index=True,
        ),
        paired_metrics=pd.read_csv(metric_root / "paired_delta_metrics.csv"),
        same_history=pd.read_csv(metric_root / "same_history_sensitivity.csv"),
        shuffle_metrics=pd.read_csv(metric_root / "action_shuffle_metrics.csv"),
        zero_metrics=pd.read_csv(metric_root / "zero_action_metrics.csv"),
    )
    manifest["scientific_report"] = str(report_path.relative_to(ROOT))
    manifest["scientific_report_sha256"] = sha256_file(report_path)
    manifest["artifacts"] = _artifact_inventory(artifact_root)
    write_json_atomic(manifest_path, manifest)
    return manifest


def invalidate_existing_due_temporal_contradiction(
    config_path: Path = CONFIG_PATH,
) -> dict[str, Any]:
    """Preserve completed diagnostics while enforcing the newly found hard gate."""

    config = load_experiment_config(config_path)
    artifact_root = resolve_path(config["artifact_directory"])
    manifest_path = artifact_root / "manifest.json"
    manifest = load_json(manifest_path)
    run_manifest = _load_list(resolve_path(config["source"]["run_manifest"]))
    pair_manifest = _load_list(resolve_path(config["source"]["pair_manifest"]))
    audit = audit_algebraic_light_temporal_contract(
        run_manifest=run_manifest,
        pair_manifest=pair_manifest,
        artifact_root=artifact_root,
    )
    if audit["status"] != "BLOCKING_CONTRADICTION":
        raise ActionConditionedError(
            "Refusing to invalidate: blocking temporal contradiction was not reproduced"
        )
    previous_action_signal = dict(manifest["action_signal"])
    manifest["EXPERIMENT_STATUS"] = "PARTIAL"
    manifest["leakage_gates"]["algebraic_light_temporal_contract"] = audit
    manifest["leakage_gates"]["history_future_action"] = (
        "FAIL_INDIRECTLY_THROUGH_LIGHT_LUX_T"
    )
    manifest["completion_flags"]["scientific_contract_valid"] = False
    manifest["action_signal"] = {
        "ACTION_SIGNAL_LEARNING_STATUS": "REVIEW_REQUIRED",
        "reason": audit["reason"],
        "diagnostic_results_before_contract_block": previous_action_signal,
        "readiness_conclusion_available": False,
        "synthetic_intervention_is_real_world_causal_proof": False,
        "validation_is_final_test": False,
    }
    write_json_atomic(manifest_path, manifest)
    report_path = write_scientific_report(
        manifest=manifest,
        forecast_metrics=pd.concat(
            (
                pd.read_csv(artifact_root / "metrics" / "forecast_metrics.csv"),
                pd.read_csv(artifact_root / "metrics" / "subset_metrics.csv"),
            ),
            ignore_index=True,
        ),
        paired_metrics=pd.read_csv(
            artifact_root / "metrics" / "paired_delta_metrics.csv"
        ),
        same_history=pd.read_csv(
            artifact_root / "metrics" / "same_history_sensitivity.csv"
        ),
        shuffle_metrics=pd.read_csv(
            artifact_root / "metrics" / "action_shuffle_metrics.csv"
        ),
        zero_metrics=pd.read_csv(
            artifact_root / "metrics" / "zero_action_metrics.csv"
        ),
    )
    manifest["scientific_report"] = str(report_path.relative_to(ROOT))
    manifest["scientific_report_sha256"] = sha256_file(report_path)
    manifest["artifacts"] = _artifact_inventory(artifact_root)
    write_json_atomic(manifest_path, manifest)
    return manifest


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    parser.add_argument("--run", action="store_true", help="Run all six training jobs")
    parser.add_argument("--check-readiness", action="store_true")
    parser.add_argument("--finalize-existing", action="store_true")
    parser.add_argument("--invalidate-temporal-contradiction", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.run:
        result = run_experiment(args.config)
    elif args.finalize_existing:
        result = finalize_existing_artifacts(args.config)
    elif args.invalidate_temporal_contradiction:
        result = invalidate_existing_due_temporal_contradiction(args.config)
    elif args.check_readiness:
        config = load_experiment_config(args.config)
        result = verify_notebook06_readiness(config)
    else:
        result = load_completed_manifest(args.config)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
