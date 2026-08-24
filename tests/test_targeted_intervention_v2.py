from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
import json
from pathlib import Path
import unittest

import nbformat
import numpy as np
import pandas as pd

from action_conditioned_data_contract_v2 import (
    ASSIGNED_PLAN_COLUMNS,
    CONTRACT_VERSION,
    END_OBSERVATION_COLUMNS,
    FORBIDDEN_FUTURE_FEATURES,
    OBSERVATION_MODE,
    REQUIRED_COLUMNS,
    START_OBSERVATION_COLUMNS,
    cast_contract_dtypes,
    model_feature_policy,
    validate_contract_frame,
)
from physics.simulator import load_and_validate_weather_window, run_simulation
from targeted_intervention_generation import load_verified_parameters, read_v2_manifest
from targeted_intervention_generation_v2 import (
    ACTUATORS,
    ARTIFACT_ROOT,
    RELEASE_ROOT,
    AssignedDutyPolicy,
    boundary_lux,
    dataset_readiness_status,
    load_config,
    parse_schedules,
    parse_windows,
    result_state_at,
    select_stage_partitions,
    select_stage_windows,
    snapshot_immutable_history,
    temporal_chain_validation,
)


ROOT = Path(__file__).resolve().parents[1]


def sample_frame() -> pd.DataFrame:
    values = {column: [0.0] for column in REQUIRED_COLUMNS}
    values["timestamp_start"] = ["2024-01-01 00:00:00"]
    values["timestamp_end"] = ["2024-01-01 01:00:00"]
    strings = {
        "run_id": "run",
        "scenario_id": "scenario",
        "parameter_set_id": "scenario",
        "window_id": "window",
        "pair_id": "pair",
        "control_run_id": "control",
        "intervention_run_id": "intervention",
        "schedule_id": "schedule",
        "declared_intervention": "pump_state",
        "pair_role": "CONTROL",
        "split": "TRAIN",
        "time_stratum": "NIGHT",
        "source_type": "synthetic_targeted_intervention_v2",
        "override_reason": "NONE",
        "simulator_sha256": "a" * 64,
        "configuration_hash": "b" * 64,
        "weather_hash": "c" * 64,
        "temporal_contract_version": CONTRACT_VERSION,
        "observation_mode": OBSERVATION_MODE,
    }
    for column, value in strings.items():
        values[column] = [value]
    values["assigned_plan_known_at_start"] = [1]
    values["is_scored"] = [0]
    return cast_contract_dtypes(pd.DataFrame(values).loc[:, REQUIRED_COLUMNS])


class ContractV2Tests(unittest.TestCase):
    def test_contract_version_locked(self) -> None:
        self.assertEqual(CONTRACT_VERSION, "action_conditioned_v2.0")

    def test_contract_frame_passes(self) -> None:
        result = validate_contract_frame(sample_frame())
        self.assertTrue(result.passed, result.errors)

    def test_contract_rejects_duplicate_key(self) -> None:
        frame = pd.concat([sample_frame(), sample_frame()], ignore_index=True)
        self.assertIn("duplicate (run_id, timestamp_start) keys", validate_contract_frame(frame).errors)

    def test_contract_rejects_bad_interval(self) -> None:
        frame = sample_frame()
        frame.loc[0, "timestamp_end"] = "2024-01-01 02:00:00"
        self.assertFalse(validate_contract_frame(frame).passed)

    def test_contract_rejects_future_plan_outside_unit_interval(self) -> None:
        frame = sample_frame()
        frame.loc[0, ASSIGNED_PLAN_COLUMNS[0]] = 1.1
        self.assertFalse(validate_contract_frame(frame).passed)

    def test_realized_seconds_match_duty(self) -> None:
        frame = sample_frame()
        frame.loc[0, "pump_on_seconds"] = 60.0
        frame.loc[0, "pump_duty_fraction"] = 1.0 / 60.0
        self.assertTrue(validate_contract_frame(frame).passed)

    def test_realized_seconds_mismatch_rejected(self) -> None:
        frame = sample_frame()
        frame.loc[0, "pump_on_seconds"] = 60.0
        self.assertFalse(validate_contract_frame(frame).passed)

    def test_only_assigned_plans_are_future_actions(self) -> None:
        policy = model_feature_policy()
        self.assertEqual(policy["future_assigned_action"], ASSIGNED_PLAN_COLUMNS)
        self.assertTrue(set(FORBIDDEN_FUTURE_FEATURES).isdisjoint(ASSIGNED_PLAN_COLUMNS))

    def test_all_five_observations_have_start_and_end(self) -> None:
        self.assertEqual(len(START_OBSERVATION_COLUMNS), 5)
        self.assertEqual(len(END_OBSERVATION_COLUMNS), 5)
        self.assertEqual(
            [name.replace("_start", "") for name in START_OBSERVATION_COLUMNS],
            [name.replace("_end", "") for name in END_OBSERVATION_COLUMNS],
        )

    def test_light_boundary_not_interval_mean(self) -> None:
        self.assertIn("light_lux_start", START_OBSERVATION_COLUMNS)
        self.assertIn("light_lux_end", END_OBSERVATION_COLUMNS)
        self.assertNotIn("light_lux_interval_mean", START_OBSERVATION_COLUMNS + END_OBSERVATION_COLUMNS)

    def test_config_separates_physics_warmup_from_persisted_lead_in(self) -> None:
        config = load_config()
        self.assertEqual(int(config["physics_warmup_hours"]), 21 * 24)
        self.assertEqual(int(config["persisted_lead_in_hours"]), 72)
        self.assertEqual(int(config["maximum_model_lookback_hours"]), 24)
        self.assertGreaterEqual(
            int(config["persisted_lead_in_hours"]),
            int(config["maximum_model_lookback_hours"]),
        )

    def test_windows_obey_split_and_year_embargo(self) -> None:
        windows = parse_windows(load_config())
        self.assertTrue(
            all(window.score_start - window.simulation_start == timedelta(days=21) for window in windows)
        )
        self.assertTrue(all(window.score_start.year <= 2024 for window in windows))
        self.assertTrue(all(window.score_start.year <= 2023 for window in windows if window.split == "TRAIN"))
        self.assertTrue(all(window.score_start.year == 2024 for window in windows if window.split == "VALIDATION"))

    def test_historical_bias_is_preserved_but_locked_membership_is_independent(self) -> None:
        config = load_config()
        self.assertEqual(
            config["historical_seasonal_preflight_selection_bias_risk"],
            "HIGH",
        )
        self.assertFalse(
            config["seasonal_preflight_independent_domain_qualification_established"]
        )
        self.assertEqual(
            config["active_scenario_membership"]["scenario_selection_blocker"],
            "RESOLVED_FOR_DECLARED_SYNTHETIC_DOMAIN",
        )
        self.assertEqual(
            dataset_readiness_status("full", True, config),
            "MORE_TARGETED_DATA_REQUIRED",
        )
        self.assertEqual(dataset_readiness_status("pilot", True, config), "PILOT_PASS")

    def test_pilot_uses_exact_approved_membership(self) -> None:
        config = load_config()
        self.assertEqual(
            config["pilot"]["scenario_ids_by_split"],
            {
                "TRAIN": [
                    "pa1_full_002",
                    "pa1_full_004",
                    "pa1_full_018",
                    "pa1_full_021",
                ],
                "VALIDATION": [
                    "pa1_full_003",
                    "pa1_full_005",
                    "pa1_v2_replacement_002",
                    "pa1_v2_replacement_005",
                ],
            },
        )
        selected = select_stage_windows("pilot", config["pilot"], parse_windows(config))
        self.assertEqual(
            [window.window_id for window in selected["TRAIN"]],
            ["train_humid_stress_2022", "train_dry_vpd_2019"],
        )
        self.assertEqual(
            [window.window_id for window in selected["VALIDATION"]],
            ["validation_hot_solar_2024", "validation_reference_june_2024"],
        )

    def test_full_scenario_membership_matches_locked_approval(self) -> None:
        config = load_config()
        audit = json.loads(
            (ROOT / "artifacts" / "actuator_identifiability_audit" / "actuator_audit_manifest.json").read_text()
        )
        manifest = read_v2_manifest()
        selected = select_stage_partitions(
            "full",
            config["full"],
            manifest,
            audit["active_development_scenario_ids"],
            set(audit["held_out_scenario_ids_provenance_only"]),
        )
        self.assertEqual(
            {split: set(identifiers) for split, identifiers in selected.items()},
            {
                "TRAIN": {
                    "pa1_full_002",
                    "pa1_full_004",
                    "pa1_full_018",
                    "pa1_full_021",
                },
                "VALIDATION": {
                    "pa1_full_003",
                    "pa1_full_005",
                    "pa1_v2_replacement_002",
                    "pa1_v2_replacement_005",
                },
            },
        )

    def test_full_generation_is_disabled_during_b2(self) -> None:
        config = load_config()
        self.assertFalse(config["full_generation_execution_enabled"])
        self.assertEqual(config["dataset_status"], "MORE_TARGETED_DATA_REQUIRED")

    def test_schedule_duties_are_minute_aligned(self) -> None:
        self.assertTrue(all(schedule.duty_fraction * 3600 % 60 == 0 for schedule in parse_schedules(load_config()).values()))

    def test_all_actuators_have_two_full_schedules(self) -> None:
        config = load_config()
        schedules = parse_schedules(config)
        selected = [schedules[name].actuator for name in config["full"]["schedule_ids"]]
        self.assertEqual({actuator: selected.count(actuator) for actuator in ACTUATORS}, {actuator: 2 for actuator in ACTUATORS})

    def test_policy_is_state_independent(self) -> None:
        config = load_config()
        schedule = parse_schedules(config)["fan_low"]
        parameter_config, _ = load_verified_parameters(read_v2_manifest()[2])
        parameters = parameter_config.to_model_parameters()
        weather_points = load_and_validate_weather_window(ROOT / "nha_trang_weather_2018_2025.csv", datetime(2019, 6, 15), 1)[0]
        result = run_simulation(
            weather_points,
            replace(parameters, simulation=replace(parameters.simulation, duration_days=1)),
        )
        state_a = result_state_at(result, 0)
        state_b = replace(state_a, temperature_inside_c=state_a.temperature_inside_c + 10.0)
        policy = AssignedDutyPolicy(config, datetime(2019, 6, 17), schedule, parameters)
        timestamp = datetime(2019, 6, 17, 9)
        self.assertEqual(policy(timestamp, state_a, weather_points[0], parameters), policy(timestamp, state_b, weather_points[0], parameters))

    def test_light_interval_action_does_not_change_start_lux(self) -> None:
        config = load_config()
        schedule = parse_schedules(config)["grow_light_low"]
        parameter_config, _ = load_verified_parameters(read_v2_manifest()[2])
        parameters = parameter_config.to_model_parameters()
        weather = load_and_validate_weather_window(ROOT / "nha_trang_weather_2018_2025.csv", datetime(2019, 6, 15), 1)[0]
        control = AssignedDutyPolicy(config, datetime(2019, 6, 15), None, parameters)
        intervention = AssignedDutyPolicy(config, datetime(2019, 6, 15), schedule, parameters)
        timestamp = datetime(2019, 6, 15, 4)
        self.assertEqual(
            boundary_lux(weather[4], timestamp - timedelta(minutes=1), control, parameters),
            boundary_lux(weather[4], timestamp - timedelta(minutes=1), intervention, parameters),
        )

    def test_temporal_chain_detects_boundary_mismatch(self) -> None:
        frame = pd.concat([sample_frame(), sample_frame()], ignore_index=True)
        frame.loc[1, "timestamp_start"] = "2024-01-01 01:00:00"
        frame.loc[1, "timestamp_end"] = "2024-01-01 02:00:00"
        frame.loc[1, "air_temperature_start"] = 2.0
        self.assertEqual(temporal_chain_validation(frame)["status"], "FAIL")

    def test_immutable_history_snapshot_includes_canonical_index(self) -> None:
        self.assertIn("full_dataset_index.csv", snapshot_immutable_history())

    def test_no_history_output_path_points_to_v2(self) -> None:
        self.assertTrue(all("targeted_intervention_v2" not in name for name in snapshot_immutable_history()))

    @unittest.skipUnless((ARTIFACT_ROOT / "pilot" / "summary.json").is_file(), "pilot not generated yet")
    def test_pilot_gate_passes(self) -> None:
        summary = json.loads((ARTIFACT_ROOT / "pilot" / "summary.json").read_text())
        self.assertEqual(summary["status"], "PILOT_PASS")
        self.assertEqual(summary["physics_warmup_hours"], 504)
        self.assertEqual(summary["persisted_lead_in_hours"], 72)
        self.assertEqual(summary["warmup_only_rows_in_ml_accounting"], 0)
        self.assertFalse(summary["simulator_state_reset_at_persistence_boundary"])
        runs = pd.read_csv(ARTIFACT_ROOT / "pilot" / "run_manifest.csv")
        self.assertTrue((runs["rows"] == 120).all())
        self.assertTrue((runs["scored_rows"] == 48).all())

    @unittest.skipUnless((ARTIFACT_ROOT / "full" / "summary.json").is_file(), "full evidence not generated yet")
    def test_full_readiness_preserves_selection_bias_review(self) -> None:
        summary = json.loads((ARTIFACT_ROOT / "full" / "summary.json").read_text())
        self.assertEqual(summary["status"], "REVIEW_REQUIRED")
        self.assertEqual(
            summary["HISTORICAL_SEASONAL_PREFLIGHT_SELECTION_BIAS_RISK"],
            "HIGH",
        )
        self.assertFalse(
            summary["SEASONAL_PREFLIGHT_INDEPENDENT_DOMAIN_QUALIFICATION_ESTABLISHED"]
        )
        self.assertIn(
            "HISTORICAL_SEASONAL_PREFLIGHT_SELECTION_BIAS_UNRESOLVED",
            summary["readiness_blockers"],
        )
        self.assertEqual(summary["rows"], 288 * 120)

    @unittest.skipUnless((RELEASE_ROOT / "DATASET_MANIFEST.json").is_file(), "release not generated yet")
    def test_release_manifest_ready(self) -> None:
        manifest = json.loads((RELEASE_ROOT / "DATASET_MANIFEST.json").read_text())
        self.assertEqual(manifest["dataset_status"], "READY_FOR_ACTION_CONDITIONED_MODELING")
        self.assertEqual(manifest["DATA_TYPE"], "PHYSICS_INFORMED_SYNTHETIC")
        self.assertEqual(manifest["WEATHER_FORCING"], "HISTORICAL_NHA_TRANG_2018_2025")
        self.assertEqual(manifest["SENSOR_OBSERVATION_MODEL"], "NOT_APPLIED")
        self.assertEqual(manifest["candidate_model_interface"]["realized_exposure_future_feature_count"], 0)
        self.assertTrue((RELEASE_ROOT / "README.md").is_file())
        self.assertTrue((RELEASE_ROOT / "DATA_DICTIONARY.md").is_file())

    @unittest.skipUnless((RELEASE_ROOT / "all.parquet").is_file(), "release not generated yet")
    def test_release_parquet_schema(self) -> None:
        for name in ("train", "validation", "all"):
            frame = pd.read_parquet(RELEASE_ROOT / f"{name}.parquet")
            self.assertEqual(tuple(frame.columns), REQUIRED_COLUMNS)
            self.assertTrue(validate_contract_frame(frame).passed)

    def test_notebook_07a_json_when_present(self) -> None:
        path = ROOT / "notebooks" / "07A_targeted_intervention_dataset_v2.ipynb"
        if path.is_file():
            notebook = nbformat.read(path, as_version=4)
            self.assertGreaterEqual(len(notebook.cells), 26)


def make_column_test(column: str):
    def test(self: ContractV2Tests) -> None:
        self.assertEqual(REQUIRED_COLUMNS.count(column), 1)
        self.assertIn(column, sample_frame().columns)

    return test


for index, column in enumerate(REQUIRED_COLUMNS):
    setattr(
        ContractV2Tests,
        f"test_required_schema_{index:02d}_{column}",
        make_column_test(column),
    )


if __name__ == "__main__":
    unittest.main()
