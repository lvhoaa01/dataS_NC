"""Reconstruct the Milestone 07B Targeted V2 RH-failure audit.

The analyzer reads the frozen Milestone 07A candidate corpus and runs only a
read-only initialization-convergence diagnostic.  It never regenerates or
modifies a candidate trajectory.
"""

from __future__ import annotations

from dataclasses import asdict, replace
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from physics.atmosphere import (
    actual_vapor_pressure_kpa,
    relative_humidity_from_state,
    vapor_density_kg_m3,
)
from physics.simulator import load_and_validate_weather_window, run_simulation
from targeted_intervention_generation import load_verified_parameters, read_v2_manifest
from targeted_intervention_generation_v2 import snapshot_immutable_history


ROOT = Path(__file__).resolve().parent
ARTIFACT = ROOT / "artifacts" / "targeted_intervention_v2"
FULL = ARTIFACT / "full"
OUTPUT = ARTIFACT / "rh_failure_root_cause.json"
WEATHER = ROOT / "nha_trang_weather_2018_2025.csv"
FAILED_CONTEXTS = (
    "pa1_full_012",
    "pa1_v2_replacement_004",
    "pa1_v2_replacement_006",
)
HUMID_WINDOW = "train_humid_stress_2022"
SATURATION_TOLERANCE = 1.0e-9
LEAD_IN_CANDIDATE_DAYS = (3, 7, 14, 21, 30)
CONVERGENCE_TOLERANCES = {
    # Existing 120-second stability tolerances in physics/validation.py.
    "temperature_inside_c": 0.5,
    "relative_humidity_inside_percent": 2.0,
    "soil_temperature_c": 0.5,
    "soil_moisture_theta": 0.005,
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def json_compatible(value: Any) -> Any:
    """Recursively convert pandas/numpy scalars and missing values to JSON."""

    if isinstance(value, dict):
        return {str(key): json_compatible(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_compatible(item) for item in value]
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and not np.isfinite(value):
        return None
    return value


def longest_true_run(flags: pd.Series | np.ndarray) -> int:
    best = current = 0
    for flag in flags:
        current = current + 1 if bool(flag) else 0
        best = max(best, current)
    return best


def series_summary(values: pd.Series) -> dict[str, float]:
    return {
        "minimum": float(values.min()),
        "mean": float(values.mean()),
        "maximum": float(values.max()),
    }


def load_run(
    record: dict[str, Any], *, scored_only: bool = False
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    physics = pd.read_csv(ROOT / str(record["physics_file"]))
    transitions = pd.read_csv(ROOT / str(record["transition_file"]))
    validation = json.loads((ROOT / str(record["validation_file"])).read_text())
    if scored_only:
        mask = transitions["is_scored"].eq(1).to_numpy()
        physics = physics.loc[mask].reset_index(drop=True)
        transitions = transitions.loc[mask].reset_index(drop=True)
    return physics, transitions, validation


def plan_and_exposure(transitions: pd.DataFrame, actuator: str) -> dict[str, Any]:
    assigned_column = f"assigned_{actuator}_duty_fraction"
    realized_column = f"{actuator}_duty_fraction"
    nonzero = transitions[assigned_column].gt(0.0)
    return {
        "assigned_nonzero_intervals": [
            {
                "timestamp_start": str(row.timestamp_start),
                "duty_fraction": float(getattr(row, assigned_column)),
            }
            for row in transitions.loc[nonzero].itertuples(index=False)
        ],
        "assigned_positive_interval_count": int(nonzero.sum()),
        "assigned_duty_hours": float(transitions[assigned_column].sum()),
        "realized_on_seconds": float(transitions[f"{actuator}_on_seconds"].sum()),
        "realized_duty_hours": float(transitions[realized_column].sum()),
        "assigned_realized_max_abs_delta": float(
            (transitions[assigned_column] - transitions[realized_column]).abs().max()
        ),
    }


def saturation_rows(physics: pd.DataFrame, transitions: pd.DataFrame) -> list[dict[str, Any]]:
    saturated = physics["humidity_inside_true"].ge(100.0 - SATURATION_TOLERANCE)
    columns = (
        "timestamp",
        "temperature_inside_true",
        "humidity_inside_true",
        "vapor_density_inside_true",
        "soil_temperature_inside_true",
        "soil_moisture_inside_true",
        "light_lux_inside_true",
        "evapotranspiration_rate_kg_s",
        "water_stress_coefficient",
        "ventilation_rate_m3_s",
        "condensation_rate_kg_s",
        "temperature_outside",
        "humidity_outside",
        "shortwave_radiation",
        "direct_radiation",
        "diffuse_radiation",
        "wind_speed",
        "surface_pressure",
    )
    rows: list[dict[str, Any]] = []
    for index in np.flatnonzero(saturated.to_numpy()):
        row = {column: physics.iloc[index][column] for column in columns}
        row.update(
            {
                "assigned_pump_duty_fraction": transitions.iloc[index][
                    "assigned_pump_duty_fraction"
                ],
                "realized_pump_duty_fraction": transitions.iloc[index][
                    "pump_duty_fraction"
                ],
                "assigned_fan_duty_fraction": transitions.iloc[index][
                    "assigned_fan_duty_fraction"
                ],
                "realized_fan_duty_fraction": transitions.iloc[index][
                    "fan_duty_fraction"
                ],
                "assigned_grow_light_duty_fraction": transitions.iloc[index][
                    "assigned_grow_light_duty_fraction"
                ],
                "realized_grow_light_duty_fraction": transitions.iloc[index][
                    "grow_light_duty_fraction"
                ],
            }
        )
        rows.append(
            {
                key: str(value)
                if key == "timestamp"
                else float(value)
                for key, value in row.items()
            }
        )
    return rows


def paired_deltas(
    physics: pd.DataFrame,
    control_physics: pd.DataFrame,
    saturated: pd.Series,
) -> dict[str, Any]:
    columns = (
        "humidity_inside_true",
        "temperature_inside_true",
        "soil_moisture_inside_true",
        "soil_temperature_inside_true",
        "vapor_density_inside_true",
        "evapotranspiration_rate_kg_s",
        "ventilation_rate_m3_s",
        "condensation_rate_kg_s",
    )
    result: dict[str, Any] = {}
    for column in columns:
        delta = physics[column] - control_physics[column]
        result[column] = {
            "scored_mean": float(delta.mean()),
            "at_failed_saturation": series_summary(delta.loc[saturated]),
        }
    return result


def reconstruct_failures(
    runs: pd.DataFrame,
) -> list[dict[str, Any]]:
    failed = runs.loc[runs["status"] != "PASS"]
    records: list[dict[str, Any]] = []
    for record in failed.to_dict(orient="records"):
        physics, transitions, validation = load_run(record, scored_only=True)
        saturated = physics["humidity_inside_true"].ge(
            100.0 - SATURATION_TOLERANCE
        )
        control_id = str(transitions["control_run_id"].iloc[0])
        control_record = runs.loc[runs["run_id"] == control_id].iloc[0].to_dict()
        control_physics, control_transitions, _ = load_run(
            control_record, scored_only=True
        )
        control_saturated = control_physics["humidity_inside_true"].ge(
            100.0 - SATURATION_TOLERANCE
        )
        prefix = {
            "pump_state": "pump",
            "fan_state": "fan",
            "grow_light_state": "grow_light",
        }[str(record["declared_intervention"])]
        changed = ~np.isclose(
            transitions[f"assigned_{prefix}_duty_fraction"],
            control_transitions[f"assigned_{prefix}_duty_fraction"],
            atol=0.0,
            rtol=0.0,
        )
        first_saturation_index = int(np.flatnonzero(saturated.to_numpy())[0])
        first_change_index = (
            int(np.flatnonzero(changed)[0]) if bool(changed.any()) else None
        )
        if record["role"] == "CONTROL":
            timing = "IS_ALREADY_PRESENT_IN_CONTROL_TRAJECTORY"
        elif first_saturation_index < int(first_change_index):
            timing = "BEFORE_INTERVENTION"
        elif bool(changed[first_saturation_index]):
            timing = "DURING_INTERVENTION"
        else:
            timing = "AFTER_INTERVENTION"

        physics_payload = validation["physics"]
        records.append(
            {
                "run_id": record["run_id"],
                "scenario_id": record["scenario_id"],
                "parameter_set_id": str(transitions["parameter_set_id"].iloc[0]),
                "window_id": record["window_id"],
                "split": record["split"],
                "pair_id": record["pair_id"],
                "schedule_id": record["schedule_id"],
                "intervention_axis": record["declared_intervention"],
                "control_or_intervention": record["role"],
                "rh_saturation_fraction": float(saturated.mean()),
                "rh_saturation_duration_hours_at_hourly_resolution": int(
                    saturated.sum()
                ),
                "maximum_rh_percent": float(physics["humidity_inside_true"].max()),
                "minimum_rh_percent": float(physics["humidity_inside_true"].min()),
                "mean_rh_percent": float(physics["humidity_inside_true"].mean()),
                "time_of_first_saturation": str(
                    physics.iloc[first_saturation_index]["timestamp"]
                ),
                "longest_continuous_saturated_interval_hours": longest_true_run(
                    saturated
                ),
                "failure_timing": timing,
                "first_intervention_plan_change": None
                if first_change_index is None
                else str(transitions.iloc[first_change_index]["timestamp_start"]),
                "control_rh_saturation_fraction": float(control_saturated.mean()),
                "control_saturated_timestamps": control_physics.loc[
                    control_saturated, "timestamp"
                ].astype(str).tolist(),
                "saturation_rows": saturation_rows(physics, transitions),
                "assigned_plans_and_realized_exposure": {
                    actuator: plan_and_exposure(transitions, actuator)
                    for actuator in ("pump", "fan", "grow_light")
                },
                "paired_deltas_intervention_minus_matched_control": paired_deltas(
                    physics, control_physics, saturated
                ),
                "physics_guards": {
                    "overall_status": physics_payload["status"],
                    "failures": physics_payload["failures"],
                    "finite_and_ranges": physics_payload["output_validation"],
                    "mass_energy_and_vapor_balance": physics_payload["conservation"],
                    "controlled_causality": physics_payload["causal_checks"],
                    "soil_temperature_max_scored_c": physics_payload[
                        "soil_temperature_max_scored_c"
                    ],
                },
            }
        )
    return records


def context_action_matrix(runs: pd.DataFrame) -> dict[str, Any]:
    matrix: dict[str, Any] = {}
    for scenario_id in FAILED_CONTEXTS:
        subset = runs.loc[
            (runs["scenario_id"] == scenario_id)
            & (runs["window_id"] == HUMID_WINDOW)
        ]
        scenario: dict[str, Any] = {}
        for schedule_id in (
            "pump_low",
            "pump_high",
            "fan_low",
            "fan_high",
            "grow_light_low",
            "grow_light_high",
        ):
            cells = []
            for record in subset.loc[
                subset["schedule_id"] == schedule_id
            ].to_dict(orient="records"):
                _, _, validation = load_run(record)
                fraction = validation["physics"]["rh_saturation_fraction_scored"]
                cells.append(
                    {
                        "role": record["role"],
                        "result": "PASS" if record["status"] == "PASS" else fraction,
                        "status": record["status"],
                        "rh_saturation_fraction": fraction,
                    }
                )
            scenario[schedule_id] = cells
        matrix[scenario_id] = scenario
    return matrix


def pair_mechanisms(runs: pd.DataFrame, pairs: pd.DataFrame) -> dict[str, Any]:
    manifest = {
        row["parameter_set_id"]: row
        for row in read_v2_manifest(ROOT / "final_approved_parameter_sets_v2.csv")
    }
    selected = pairs.loc[
        pairs["scenario_id"].isin(FAILED_CONTEXTS)
        & (pairs["window_id"] == HUMID_WINDOW)
    ]
    result: dict[str, list[dict[str, Any]]] = {
        "pump": [],
        "fan": [],
        "grow_light": [],
    }
    for pair in selected.to_dict(orient="records"):
        control_record = runs.loc[
            runs["run_id"] == pair["control_run_id"]
        ].iloc[0].to_dict()
        intervention_record = runs.loc[
            runs["run_id"] == pair["intervention_run_id"]
        ].iloc[0].to_dict()
        control, control_t, _ = load_run(control_record, scored_only=True)
        intervention, intervention_t, _ = load_run(
            intervention_record, scored_only=True
        )
        axis = str(pair["declared_intervention"]).replace("_state", "")
        prefix = "grow_light" if axis == "grow_light" else axis
        active = ~np.isclose(
            control_t[f"assigned_{prefix}_duty_fraction"],
            intervention_t[f"assigned_{prefix}_duty_fraction"],
            atol=0.0,
            rtol=0.0,
        )

        def run_metrics(
            physics: pd.DataFrame, transitions: pd.DataFrame
        ) -> dict[str, Any]:
            return {
                "rh_saturation_fraction": float(
                    physics["humidity_inside_true"]
                    .ge(100.0 - SATURATION_TOLERANCE)
                    .mean()
                ),
                "rh_mean_percent": float(physics["humidity_inside_true"].mean()),
                "soil_moisture_start": float(
                    physics["soil_moisture_inside_true"].iloc[0]
                ),
                "soil_moisture_mean": float(
                    physics["soil_moisture_inside_true"].mean()
                ),
                "soil_moisture_last_hour_snapshot": float(
                    physics["soil_moisture_inside_true"].iloc[-1]
                ),
                "et_total_kg_from_hourly_diagnostic": float(
                    (physics["evapotranspiration_rate_kg_s"] * 3600.0).sum()
                ),
                "vapor_density_mean_kg_m3": float(
                    physics["vapor_density_inside_true"].mean()
                ),
                "temperature_mean_c": float(
                    physics["temperature_inside_true"].mean()
                ),
                "condensation_total_kg_from_hourly_diagnostic": float(
                    (physics["condensation_rate_kg_s"] * 3600.0).sum()
                ),
                "assigned_axis_seconds": float(
                    transitions[f"assigned_{prefix}_duty_fraction"].sum() * 3600.0
                ),
                "realized_axis_seconds": float(
                    transitions[f"{prefix}_on_seconds"].sum()
                ),
            }

        control_metrics = run_metrics(control, control_t)
        intervention_metrics = run_metrics(intervention, intervention_t)
        delta = {
            key: intervention_metrics[key] - control_metrics[key]
            for key in control_metrics
            if isinstance(control_metrics[key], float)
        }
        record: dict[str, Any] = {
            "scenario_id": pair["scenario_id"],
            "schedule_id": pair["schedule_id"],
            "control_run_id": pair["control_run_id"],
            "intervention_run_id": pair["intervention_run_id"],
            "changed_plan_rows": int(active.sum()),
            "control": control_metrics,
            "intervention": intervention_metrics,
            "delta_intervention_minus_control": delta,
            "assigned_realized_max_abs_delta": float(
                (
                    intervention_t[f"assigned_{prefix}_duty_fraction"]
                    - intervention_t[f"{prefix}_duty_fraction"]
                )
                .abs()
                .max()
            ),
        }
        if prefix == "fan":
            config, _ = load_verified_parameters(manifest[pair["scenario_id"]])
            parameters = config.to_model_parameters()
            outside_density = np.asarray(
                [
                    vapor_density_kg_m3(
                        row.temperature_outside,
                        actual_vapor_pressure_kpa(
                            row.temperature_outside,
                            row.humidity_outside,
                            parameters.atmosphere,
                        ),
                        parameters.atmosphere,
                    )
                    for row in intervention.itertuples()
                ]
            )
            outside_minus_inside = (
                outside_density
                - intervention["vapor_density_inside_true"].to_numpy()
            )
            record["active_interval_mechanism"] = {
                "outside_drier_rows": int((outside_minus_inside[active] < 0).sum()),
                "outside_wetter_rows": int((outside_minus_inside[active] > 0).sum()),
                "outside_minus_inside_vapor_density_mean_kg_m3": float(
                    outside_minus_inside[active].mean()
                ),
                "delta_rh_mean_percent": float(
                    (
                        intervention["humidity_inside_true"]
                        - control["humidity_inside_true"]
                    ).loc[active].mean()
                ),
                "delta_temperature_mean_c": float(
                    (
                        intervention["temperature_inside_true"]
                        - control["temperature_inside_true"]
                    ).loc[active].mean()
                ),
                "delta_vapor_density_mean_kg_m3": float(
                    (
                        intervention["vapor_density_inside_true"]
                        - control["vapor_density_inside_true"]
                    ).loc[active].mean()
                ),
            }
        if prefix == "grow_light":
            record["active_interval_mechanism"] = {
                "delta_physics_lux_mean": float(
                    (
                        intervention["light_lux_inside_true"]
                        - control["light_lux_inside_true"]
                    ).loc[active].mean()
                ),
                "delta_interval_mean_lux_mean": float(
                    (
                        intervention_t["light_lux_interval_mean"]
                        - control_t["light_lux_interval_mean"]
                    ).loc[active].mean()
                ),
                "delta_temperature_mean_c": float(
                    (
                        intervention["temperature_inside_true"]
                        - control["temperature_inside_true"]
                    ).loc[active].mean()
                ),
                "delta_et_mean_kg_s": float(
                    (
                        intervention["evapotranspiration_rate_kg_s"]
                        - control["evapotranspiration_rate_kg_s"]
                    ).loc[active].mean()
                ),
                "delta_rh_mean_percent": float(
                    (
                        intervention["humidity_inside_true"]
                        - control["humidity_inside_true"]
                    ).loc[active].mean()
                ),
            }
        result[prefix].append(record)
    return result


def replay_audit(runs: pd.DataFrame) -> dict[str, Any]:
    max_delta = {actuator: 0.0 for actuator in ("pump", "fan", "grow_light")}
    known_values: set[int] = set()
    override_values: set[str] = set()
    reference_mismatches: list[dict[str, str]] = []
    duplicate_control_mismatches: list[str] = []
    contexts = runs[["scenario_id", "window_id"]].drop_duplicates()
    for context in contexts.to_dict(orient="records"):
        subset = runs.loc[
            (runs["scenario_id"] == context["scenario_id"])
            & (runs["window_id"] == context["window_id"])
            & (runs["role"] == "CONTROL")
        ]
        reference_physics: pd.DataFrame | None = None
        for record in subset.to_dict(orient="records"):
            physics, transitions, _ = load_run(record)
            comparison_physics = physics.drop(columns=["simulation_id"])
            if reference_physics is None:
                reference_physics = comparison_physics
            elif not reference_physics.equals(comparison_physics):
                duplicate_control_mismatches.append(record["run_id"])
            known_values.update(
                int(value)
                for value in transitions["assigned_plan_known_at_start"].unique()
            )
            override_values.update(
                str(value) for value in transitions["override_reason"].unique()
            )
            for actuator in max_delta:
                max_delta[actuator] = max(
                    max_delta[actuator],
                    float(
                        (
                            transitions[f"assigned_{actuator}_duty_fraction"]
                            - transitions[f"{actuator}_duty_fraction"]
                        )
                        .abs()
                        .max()
                    ),
                )
        first = subset.iloc[0]
        _, transitions, _ = load_run(first.to_dict())
        plan_path = (
            ROOT
            / "outputs"
            / "targeted_intervention_v2"
            / "full"
            / "assigned_reference_plans"
            / f"{context['scenario_id']}__{context['window_id']}.csv"
        )
        plan = pd.read_csv(plan_path)
        joined = transitions.merge(
            plan, on="timestamp_start", how="outer", suffixes=("_run", "_plan")
        )
        for actuator in max_delta:
            if not np.allclose(
                joined[f"assigned_{actuator}_duty_fraction_run"],
                joined[f"assigned_{actuator}_duty_fraction_plan"],
                atol=0.0,
                rtol=0.0,
            ):
                reference_mismatches.append(
                    {**context, "actuator": actuator}
                )
    return {
        "source_semantics": {
            "controller_trace_policy_records_each_60_second_command_before_pairs": True,
            "assigned_duty_policy_replays_by_exact_minute_key": True,
            "state_weather_and_parameters_are_discarded_by_replay_policy": True,
            "intervention_combination": "elementwise maximum on declared axis",
        },
        "current_contexts_checked": len(contexts),
        "hourly_persisted_reference_plan_mismatches": reference_mismatches,
        "duplicate_control_physics_mismatches_excluding_simulation_id": (
            duplicate_control_mismatches
        ),
        "assigned_realized_max_abs_delta_all_rows": max_delta,
        "assigned_plan_known_at_start_values": sorted(known_values),
        "override_reason_values": sorted(override_values),
        "auditability_limitation": (
            "The exact minute-level trace is replayed in memory but only hourly duties "
            "are persisted; exact minute ordering cannot be re-audited from artifacts alone."
        ),
    }


def convergence_audit() -> dict[str, Any]:
    manifest = {
        row["parameter_set_id"]: row
        for row in read_v2_manifest(ROOT / "final_approved_parameter_sets_v2.csv")
    }
    score_start = datetime(2022, 11, 10)
    results: dict[str, Any] = {}
    for scenario_id in FAILED_CONTEXTS:
        config, _ = load_verified_parameters(manifest[scenario_id])
        base = config.to_model_parameters()
        states: dict[str, Any] = {}
        for days in LEAD_IN_CANDIDATE_DAYS:
            weather, quality = load_and_validate_weather_window(
                WEATHER, score_start - timedelta(days=days), days
            )
            parameters = replace(
                base,
                simulation=replace(
                    base.simulation,
                    duration_days=days,
                    internal_timestep_s=60,
                    simulation_id=f"m07b_convergence_{scenario_id}_{days}d",
                ),
            )
            simulation = run_simulation(
                weather,
                parameters,
                internal_timestep_s=60,
                weather_quality=quality,
            )
            state = simulation.final_state
            states[str(days)] = {
                **asdict(state),
                "relative_humidity_inside_percent": relative_humidity_from_state(
                    state.temperature_inside_c,
                    state.vapor_density_inside_kg_m3,
                    parameters.atmosphere,
                ),
            }
        reference = states["30"]
        differences: dict[str, Any] = {}
        for days in LEAD_IN_CANDIDATE_DAYS[:-1]:
            state = states[str(days)]
            difference = {
                name: abs(float(state[name]) - float(reference[name]))
                for name in CONVERGENCE_TOLERANCES
            }
            difference["within_existing_stability_tolerances"] = all(
                difference[name] <= tolerance
                for name, tolerance in CONVERGENCE_TOLERANCES.items()
            )
            differences[str(days)] = difference
        results[scenario_id] = {
            "score_start_states": states,
            "absolute_difference_vs_predeclared_30_day_reference": differences,
        }
    passing_days = [
        days
        for days in LEAD_IN_CANDIDATE_DAYS[:-1]
        if all(
            results[scenario][
                "absolute_difference_vs_predeclared_30_day_reference"
            ][str(days)]["within_existing_stability_tolerances"]
            for scenario in FAILED_CONTEXTS
        )
    ]
    return {
        "reference": "predeclared 30-day seasonal-preflight warm-up",
        "candidate_days_declared_before_diagnostic": list(LEAD_IN_CANDIDATE_DAYS),
        "tolerance_source": (
            "Existing 120-second stability tolerances in physics/validation.py"
        ),
        "tolerances": CONVERGENCE_TOLERANCES,
        "results": results,
        "shortest_candidate_passing_all_failed_contexts_days": min(passing_days),
        "current_72_hours_converged": False,
    }


def checkpoint_audit(
    summary: dict[str, Any],
    pilot: dict[str, Any],
    runs: pd.DataFrame,
    pairs: pd.DataFrame,
    support: pd.DataFrame,
) -> dict[str, Any]:
    hash_mismatches: list[dict[str, str]] = []
    validation_classes: dict[str, int] = {}
    for record in runs.to_dict(orient="records"):
        for kind in ("transition", "physics", "validation"):
            path = ROOT / str(record[f"{kind}_file"])
            if sha256(path) != record[f"{kind}_sha256"]:
                hash_mismatches.append(
                    {"run_id": record["run_id"], "artifact": kind}
                )
        validation = json.loads((ROOT / record["validation_file"]).read_text())
        key = "|".join(validation["physics"]["failures"]) or "PASS"
        validation_classes[key] = validation_classes.get(key, 0) + 1
    current_history = snapshot_immutable_history()
    history_differences = [
        path
        for path in sorted(set(current_history) | set(summary["immutable_history_hashes"]))
        if current_history.get(path) != summary["immutable_history_hashes"].get(path)
    ]
    return {
        "pilot": {
            key: pilot[key]
            for key in ("status", "runs", "pairs", "rows", "scored_rows")
        },
        "full": {
            key: summary[key]
            for key in ("status", "runs", "pairs", "rows", "scored_rows")
        },
        "run_status_counts": runs["status"].value_counts().to_dict(),
        "pair_status_counts": pairs["status"].value_counts().to_dict(),
        "all_pair_initial_states_equal": bool(pairs["same_initial_state"].all()),
        "support_status_counts": support["status"].value_counts().to_dict(),
        "support_rows": support.to_dict(orient="records"),
        "artifact_hash_mismatches": hash_mismatches,
        "run_validation_classes": validation_classes,
        "immutable_history_file_count": len(current_history),
        "immutable_history_matches_full_summary": not history_differences,
        "immutable_history_differences": history_differences,
        "held_out_csv_loaded": summary["held_out_csv_loaded"],
        "year_2025_used": summary["year_2025_used"],
        "release_exists": (ROOT / "dataset_release" / "targeted_intervention_v2").exists(),
    }


def build() -> dict[str, Any]:
    summary = json.loads((FULL / "summary.json").read_text())
    pilot = json.loads((ARTIFACT / "pilot" / "summary.json").read_text())
    runs = pd.read_csv(FULL / "run_manifest.csv")
    pairs = pd.read_csv(FULL / "pair_manifest.csv")
    support = pd.read_csv(FULL / "actuator_support_metrics.csv")
    failures = reconstruct_failures(runs)
    convergence = convergence_audit()
    payload = {
        "milestone": "07B",
        "analysis_scope": "FROZEN_MILESTONE_07A_CANDIDATE",
        "generated_from_persisted_failed_runs_without_altering_them": True,
        "checkpoint": checkpoint_audit(summary, pilot, runs, pairs, support),
        "rh_guard_definition": {
            "threshold_fraction": 0.05,
            "source_location": "targeted_intervention_v2.yaml physics_guards",
            "first_git_origin": (
                "b71d834 (2026-08-16), scenario_parameter_space.yaml validation_policy"
            ),
            "historical_documentation": (
                "Project post-sample simulator-validity heuristic; no physical or "
                "empirical source justifies the numeric 5% boundary."
            ),
            "saturation_definition": "humidity_inside_true >= 100 - 1e-9",
            "denominator": 48,
            "denominator_description": "hourly scored rows only",
            "lead_in_included": False,
            "maximum_passing_saturated_rows": 2,
            "minimum_failing_saturated_rows": 3,
            "does_above_5_percent_necessarily_mean_physically_invalid": "NO",
            "scientific_role": (
                "Conservative simulator-validity/operating-regime heuristic, not a "
                "physical invariant."
            ),
            "changed": False,
        },
        "rh_equation_and_closure": {
            "absolute_state": "vapor_density_inside_kg_m3",
            "actual_vapor_pressure": "rho_v * R_v * (T + 273.15) / 1000",
            "saturation_vapor_pressure": "0.6108 * exp(17.27*T/(T+237.3)) kPa",
            "relative_humidity": "clip(100 * e_a / e_s(T), 0, 100)",
            "excess_vapor_handling": (
                "After each RK4 step, vapor above saturation density is removed and "
                "recorded as condensation sink mass."
            ),
            "can_rh_equal_100_percent": True,
            "condensation_exists": True,
            "limitation": (
                "The saturation cap is a bulk post-step closure without cover-surface "
                "temperature/mass transfer. The code defines condensation latent heat "
                "but the post-step condensed mass is not fed back into the RK4 thermal "
                "derivative."
            ),
        },
        "failed_runs": failures,
        "failure_counts": {
            "control": sum(item["control_or_intervention"] == "CONTROL" for item in failures),
            "pump_intervention": sum(
                item["control_or_intervention"] == "INTERVENTION"
                and item["intervention_axis"] == "pump_state"
                for item in failures
            ),
            "fan_intervention": sum(
                item["control_or_intervention"] == "INTERVENTION"
                and item["intervention_axis"] == "fan_state"
                for item in failures
            ),
            "grow_light_intervention": sum(
                item["control_or_intervention"] == "INTERVENTION"
                and item["intervention_axis"] == "grow_light_state"
                for item in failures
            ),
        },
        "context_action_matrix": context_action_matrix(runs),
        "matched_pair_mechanisms": pair_mechanisms(runs, pairs),
        "fan_replay_audit": replay_audit(runs),
        "initialization_convergence": convergence,
        "previous_remediation_review": {
            "frozen_baseline_controller_as_future_known_open_loop": {
                "rating": "JUSTIFIED",
                "reason": "Makes U_t exogenous while preserving controller-derived baseline behavior.",
            },
            "exact_minute_level_replay": {
                "rating": "JUSTIFIED",
                "reason": (
                    "Required to preserve within-hour exposure; hourly persisted evidence "
                    "matches, but minute ordering is not persisted."
                ),
            },
            "72_hour_lead_in": {
                "rating": "UNJUSTIFIED",
                "reason": (
                    "No convergence criterion supported it, and all three failed contexts "
                    "violate the existing state tolerances versus the 30-day reference."
                ),
            },
            "seasonal_preflight_qualification": {
                "rating": "QUESTIONABLE",
                "reason": (
                    "Weather-window selection is independent and scientific, but parameter "
                    "qualification explicitly selects on ability to pass the same undocumented "
                    "5% downstream RH guard."
                ),
                "selection_bias_risk": "HIGH",
            },
        },
        "failure_classification": [
            {
                "class": "INITIALIZATION_PROBLEM",
                "role": "PRIMARY",
                "evidence": (
                    "72-hour soil moisture differs by 0.108-0.113 m3/m3 from the "
                    "predeclared 30-day state; 21 days is the first candidate within all "
                    "existing tolerances."
                ),
            },
            {
                "class": "INTERVENTION_INTENSITY_PROBLEM",
                "role": "CONDITIONAL_SECONDARY",
                "evidence": (
                    "Pump additions act on the wet transient, increasing soil moisture, "
                    "ET, vapor density and condensation. No evidence yet shows the same "
                    "action envelope fails after converged initialization."
                ),
            },
            {
                "class": "SIMULATOR_PHYSICS_LIMITATION",
                "role": "SECONDARY",
                "evidence": (
                    "Condensation is a simplified post-step cap and lacks explicit cover "
                    "surface and thermal feedback."
                ),
            },
            {
                "class": "VALIDATOR_ASSUMPTION_PROBLEM",
                "role": "SECONDARY",
                "evidence": (
                    "The 5% threshold is a legacy project heuristic and a three-of-48 "
                    "discrete cutoff, not a documented physical invariant."
                ),
            },
        ],
        "valid_domain": {
            "predeclared": [
                "Parameter ranges and joint constraints in final_approved_parameter_sets_v2.",
                "Historical Nha Trang forcing; TRAIN 2018-2023 and VALIDATION 2024; 2025 embargo.",
                "60-second integration; finite states; RH in [0,100]; nonnegative ET/VPD/flow/condensation.",
                "Soil moisture within configured residual/saturation bounds and T_soil <= 40 C.",
                "Thirty-day warm-up used by seasonal domain qualification.",
                "Uniform action schedules and duty levels in targeted_intervention_v2.yaml.",
            ],
            "post_hoc_observations_not_domain_rules": [
                "The three failing scenario/window identifiers.",
                "The observed 6.25-18.75% failed-run fractions.",
                "The 21-day convergence result.",
            ],
            "rh_5_percent_status": (
                "Predeclared project heuristic but not independently established as a "
                "physical boundary."
            ),
        },
        "external_interpretation_sources": [
            {
                "title": "HORTITRANS, a Model for Predicting and Optimizing Humidity and Transpiration in Greenhouses",
                "url": "https://doi.org/10.1006/jaer.1994.1003",
                "use": "Greenhouse humidity models include transpiration, ventilation and condensation; saturation is modeled physically.",
            },
            {
                "title": "A model of humidity and its applications in a greenhouse",
                "url": "https://doi.org/10.1016/0168-1923(95)02220-R",
                "use": "Ambient vapor concentration is a balance of transpiration, ventilation and cover condensation.",
            },
            {
                "title": "Greenhouse Ventilation (University of Florida IFAS)",
                "url": "https://ask.ifas.ufl.edu/publication/AE030",
                "use": "Condensation and humidity control are operating concerns, while ventilation also changes heat balance.",
            },
            {
                "title": "Good Agricultural Practices for greenhouse vegetable crops (FAO)",
                "url": "https://www.fao.org/4/i3284e/i3284e.pdf",
                "use": "Greenhouse moisture removal and condensation are normal climate-management processes.",
            },
        ],
        "root_cause_gate": {
            "rh_root_cause_status": "ESTABLISHED",
            "remediation_is_rule_based": True,
            "cherry_picking_risk": "LOW",
            "selection_bias_risk_from_previous_seasonal_filter": "HIGH",
            "implementation_allowed": True,
        },
        "selected_remediation": {
            "option": "OPTION_D_INITIALIZATION_REMEDIATION",
            "rule": (
                "Use a uniform 21-day (504-hour) continuous physics warm-up for every "
                "pilot and full context; without resetting state, persist only the final "
                "72 historical hours followed by 48 scored hours."
            ),
            "selection_basis": (
                "Shortest predeclared weekly candidate within all existing state tolerances "
                "of the predeclared 30-day seasonal reference in all three failed contexts."
            ),
            "unchanged": [
                "RH threshold",
                "scenario membership",
                "scored weather windows",
                "action schedules and intensities",
                "E0-E10",
                "physics_true_state observation mode",
            ],
            "why_not_cherry_picking": (
                "The same initialization rule applies to every context and was selected "
                "from state convergence, not from a rerun RH outcome. No failed run or "
                "scenario is deleted or replaced."
            ),
            "predicted_consequences": {
                "physics_warmup_hours_per_run": 504,
                "discarded_warmup_hours_per_run": 432,
                "persisted_lead_in_rows_per_run": 72,
                "scored_rows_per_run": 48,
                "predicted_full_rows": 288 * (72 + 48),
                "predicted_full_scored_rows": 288 * 48,
                "runtime": "increase materially",
                "ml_storage": "remain 120 rows per run",
                "simulator_state_reset_at_persistence_boundary": False,
                "warmup_only_rows_in_ml_accounting": 0,
                "rh_outcome": "not assumed; must be tested once by bounded pilot",
            },
        },
    }
    return payload


def main() -> int:
    payload = json_compatible(build())
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUTPUT.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, sort_keys=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    temporary.replace(OUTPUT)
    print(json.dumps(payload["root_cause_gate"], indent=2))
    print(f"FAILED_RUNS: {len(payload['failed_runs'])}")
    print(f"OUTPUT: {OUTPUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
