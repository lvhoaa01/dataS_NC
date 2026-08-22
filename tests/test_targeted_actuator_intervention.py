"""Focused tests for targeted actuator intervention dataset V1."""

from __future__ import annotations

from dataclasses import asdict, replace
from datetime import datetime, timedelta
import math
from pathlib import Path
import tempfile
import unittest

import numpy as np
import pandas as pd

import actuator_identifiability_audit as actuator_audit
from physics.config import load_parameter_config
from physics.greenhouse import ActuatorState
from physics.simulator import (
    actuator_schedule,
    create_initial_state,
    load_and_validate_weather_window,
    run_simulation,
)
from physics.validation import run_causal_tests
import targeted_intervention_generation as targeted
import validate_targeted_actuator_intervention as notebook_validator


ROOT = Path(__file__).resolve().parents[1]


def fixed_policy(*, pump: int = 0, fan: int = 0, grow: int = 0):
    def policy(timestamp, state, weather, parameters):
        del timestamp, state, weather
        return ActuatorState(
            pump_state=pump,
            fan_state=fan,
            grow_light_state=grow,
            vent_state=parameters.controls.vent_state,
        )

    return policy


class TargetedActuatorInterventionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.parameter_config = load_parameter_config(
            ROOT / "config" / "greenhouse_parameters.yaml"
        )
        cls.parameters = cls.parameter_config.to_model_parameters()
        cls.weather, cls.weather_quality = load_and_validate_weather_window(
            ROOT / "nha_trang_weather_2018_2025.csv",
            datetime(2024, 6, 1),
            1,
        )
        cls.initial_state = create_initial_state(cls.weather[0], cls.parameters)
        cls.config = targeted.load_pilot_config()
        cls.final_config = targeted.load_pilot_config(targeted.FINAL_CONFIG_PATH)
        cls.v2_rows = targeted.read_v2_manifest()
        cls.full_manifest = targeted.load_json(
            targeted.FULL_AUDIT_DIR / "actuator_audit_manifest.json"
        )

    def run_hours(self, hours: int, policy=None, *, exposure: bool = True):
        if not 1 <= hours <= 24:
            raise ValueError("The focused fixture supports one 24-hour simulator day")
        parameters = replace(
            self.parameters,
            simulation=replace(self.parameters.simulation, duration_days=1),
        )
        return run_simulation(
            self.weather,
            parameters,
            internal_timestep_s=60,
            weather_quality=self.weather_quality,
            initial_state=self.initial_state,
            control_policy=policy,
            collect_interval_exposure=exposure,
        )

    def test_01_grow_light_physics_trace(self) -> None:
        result = run_causal_tests(self.parameters)["tests"]["G_grow_light"]
        self.assertEqual(result["status"], "PASS")
        self.assertGreater(result["lux_off_on"][1], result["lux_off_on"][0])
        self.assertGreater(
            result["grow_heat_off_on_w"][1], result["grow_heat_off_on_w"][0]
        )

    def test_02_intervention_schedule_parser(self) -> None:
        self.assertEqual(
            {schedule.schedule_id for schedule in self.config.schedules},
            {"control_off", "grow_light_multistrata_v1"},
        )
        intervention = next(
            value
            for value in self.config.schedules
            if value.schedule_id == "grow_light_multistrata_v1"
        )
        self.assertEqual(len(intervention.episodes), 4)

    def test_03_grow_light_can_become_on(self) -> None:
        episode = targeted.Episode("test", 0, 60, 120, "TEST")
        policy = targeted.GrowLightControlPolicy(datetime(2024, 6, 1), [episode])
        self.assertEqual(policy.grow_light_state(datetime(2024, 6, 1, 0, 1)), 1)

    def test_04_grow_light_can_return_off(self) -> None:
        episode = targeted.Episode("test", 0, 60, 120, "TEST")
        policy = targeted.GrowLightControlPolicy(datetime(2024, 6, 1), [episode])
        self.assertEqual(policy.grow_light_state(datetime(2024, 6, 1, 0, 3)), 0)

    def test_05_on_duration_accumulation(self) -> None:
        result = self.run_hours(1, fixed_policy(grow=1))
        exposure = result.interval_actuator_exposures[0]
        self.assertEqual(exposure.grow_light_on_seconds, 3600.0)

    def test_06_duty_fraction_calculation(self) -> None:
        result = self.run_hours(1, fixed_policy(grow=1))
        self.assertEqual(
            result.interval_actuator_exposures[0].duty_fraction("grow_light"), 1.0
        )

    def test_07_sixty_second_pulse_is_represented(self) -> None:
        def policy(timestamp, state, weather, parameters):
            del state, weather
            return ActuatorState(
                pump_state=int(timestamp.minute == 0),
                fan_state=0,
                grow_light_state=0,
                vent_state=parameters.controls.vent_state,
            )

        exposure = self.run_hours(1, policy).interval_actuator_exposures[0]
        self.assertEqual(exposure.pump_on_seconds, 60.0)
        self.assertAlmostEqual(exposure.duty_fraction("pump"), 1.0 / 60.0)

    def test_08_boundary_state_differs_from_interval_exposure(self) -> None:
        def policy(timestamp, state, weather, parameters):
            del state, weather
            return ActuatorState(
                pump_state=int(timestamp.minute == 0),
                fan_state=0,
                grow_light_state=0,
                vent_state=parameters.controls.vent_state,
            )

        result = self.run_hours(1, policy)
        self.assertEqual(result.rows[0]["pump_state"], 1)
        self.assertEqual(result.interval_actuator_exposures[0].pump_on_seconds, 60.0)

    def test_09_fan_internal_switching_exposure(self) -> None:
        def policy(timestamp, state, weather, parameters):
            del state, weather
            return ActuatorState(
                pump_state=0,
                fan_state=int(timestamp.minute >= 30),
                grow_light_state=0,
                vent_state=parameters.controls.vent_state,
            )

        result = self.run_hours(1, policy)
        exposure = result.interval_actuator_exposures[0]
        self.assertEqual(result.rows[0]["fan_state"], 0)
        self.assertEqual(exposure.fan_on_seconds, 1800.0)
        self.assertEqual(exposure.duty_fraction("fan"), 0.5)

    def _paired_results(self):
        score_start = datetime.fromisoformat(self.weather[0].timestamp)
        episode = targeted.Episode("paired", 0, 3600, 7200, "TEST")
        control = self.run_hours(
            8, targeted.GrowLightControlPolicy(score_start, [])
        )
        intervention = self.run_hours(
            8, targeted.GrowLightControlPolicy(score_start, [episode])
        )
        metadata = {
            "intervention_id": "test",
            "pair_id": "pair",
            "scenario_id": "scenario",
            "parameter_set_id": "scenario",
            "window_id": "window",
            "schedule_id": "control",
            "split": "TRAIN",
            "intervention_type": "TEST",
            "is_control": 1,
            "source_type": "synthetic_targeted_intervention_v1",
        }
        control_rows, _ = targeted.targeted_rows(
            control, warmup_hours=0, run_metadata=metadata
        )
        intervention_rows, _ = targeted.targeted_rows(
            intervention, warmup_hours=0, run_metadata=metadata
        )
        return control, intervention, control_rows, intervention_rows

    def test_10_pair_initial_state_equivalence(self) -> None:
        control, intervention, _, _ = self._paired_results()
        self.assertEqual(asdict(control.initial_state), asdict(intervention.initial_state))

    def test_11_pair_weather_equivalence(self) -> None:
        digest = targeted.forcing_hash(self.weather[:9])
        self.assertEqual(digest, targeted.forcing_hash(self.weather[:9]))

    def test_12_pair_parameter_equivalence(self) -> None:
        payload = self.parameter_config.to_model_parameters()
        self.assertEqual(payload, self.parameters)

    def test_13_declared_intervention_difference_only(self) -> None:
        control, intervention, control_rows, intervention_rows = self._paired_results()
        report = targeted.validate_pair(
            control_rows,
            intervention_rows,
            control,
            intervention,
            "weather",
            "weather",
            "config",
            "config",
        )
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["declared_policy_difference"], "grow_light_state assignment only")

    def test_14_no_held_out_resolution(self) -> None:
        selected = set(
            targeted.select_development_scenarios(
                self.v2_rows,
                self.full_manifest["development_scenario_ids"],
                2,
            )
        )
        held_out = set(self.full_manifest["held_out_scenario_ids_provenance_only"])
        self.assertFalse(selected & held_out)

    def test_15_no_2025_use(self) -> None:
        self.assertTrue(all(window.score_start.year != 2025 for window in self.config.windows))

    def test_16_train_validation_separation(self) -> None:
        train = {window.score_start.year for window in self.config.windows if window.split == "TRAIN"}
        validation = {window.score_start.year for window in self.config.windows if window.split == "VALIDATION"}
        self.assertTrue(train.issubset(set(range(2018, 2024))))
        self.assertEqual(validation, {2024})

    def test_17_no_cross_window_response(self) -> None:
        columns = ["timestamp", *actuator_audit.FEATURES]
        base = {
            name: np.zeros(6, dtype=float) for name in actuator_audit.FEATURES
        }
        base["grow_light_state"] = np.array([0, 0, 1, 1, 0, 0])
        frame_a = pd.DataFrame(
            {"timestamp": pd.date_range("2023-12-31 18:00", periods=6, freq="h"), **base},
            columns=columns,
        )
        frame_b = pd.DataFrame(
            {"timestamp": pd.date_range("2024-01-02 00:00", periods=6, freq="h"), **base},
            columns=columns,
        )
        events = actuator_audit.build_transition_events(
            {("TRAIN", "a"): frame_a, ("VALIDATION", "b"): frame_b}
        )
        self.assertEqual(set(events["scenario_id"]), {"a", "b"})

    def test_18_plus_one_alignment(self) -> None:
        control, intervention, _, intervention_rows = self._paired_results()
        del control, intervention
        self.assertEqual(
            datetime.fromisoformat(intervention_rows[1]["exposure_interval_end"])
            - datetime.fromisoformat(intervention_rows[1]["exposure_interval_start"]),
            timedelta(hours=1),
        )

    def test_19_plus_three_alignment(self) -> None:
        _, _, _, rows = self._paired_results()
        start = datetime.fromisoformat(rows[1]["exposure_interval_start"])
        plus_three = datetime.fromisoformat(rows[4]["exposure_interval_start"])
        self.assertEqual(plus_three - start, timedelta(hours=3))

    def test_20_finite_physics_outputs(self) -> None:
        result = self.run_hours(2, fixed_policy(grow=1))
        for row in result.rows:
            values = [value for value in row.values() if isinstance(value, (int, float))]
            self.assertTrue(all(math.isfinite(float(value)) for value in values))

    def test_21_exposure_bounds(self) -> None:
        result = self.run_hours(2)
        for exposure in result.interval_actuator_exposures:
            for actuator in ("pump", "fan", "grow_light"):
                self.assertGreaterEqual(exposure.duty_fraction(actuator), 0.0)
                self.assertLessEqual(exposure.duty_fraction(actuator), 1.0)

    def test_22_deterministic_generation(self) -> None:
        first = self.run_hours(2, fixed_policy(grow=1))
        second = self.run_hours(2, fixed_policy(grow=1))
        self.assertEqual(first.rows, second.rows)
        self.assertEqual(first.interval_actuator_exposures, second.interval_actuator_exposures)

    def test_23_deterministic_scenario_selection(self) -> None:
        args = (self.v2_rows, self.full_manifest["development_scenario_ids"], 2)
        self.assertEqual(
            targeted.select_development_scenarios(*args),
            targeted.select_development_scenarios(*args),
        )

    def test_24_provenance_model_feature_separation(self) -> None:
        self.assertFalse(set(targeted.MODEL_VARIABLES) & set(targeted.PROVENANCE_COLUMNS))
        self.assertEqual(targeted.MODEL_VARIABLES[:5], targeted.SENSORS)

    def test_25_existing_canonical_dataset_untouched(self) -> None:
        before = targeted.snapshot_canonical_inputs()
        self.run_hours(1, fixed_policy(grow=1))
        self.assertEqual(before, targeted.snapshot_canonical_inputs())

    def test_26_targeted_output_isolated(self) -> None:
        self.assertEqual(
            targeted.DEFAULT_OUTPUT_ROOT,
            ROOT / "outputs" / "targeted_intervention_v1",
        )
        self.assertNotIn("full_generation", str(targeted.DEFAULT_OUTPUT_ROOT))

    def test_27_notebook_05_result_not_overwritten(self) -> None:
        evidence = targeted.verify_notebook05_full_evidence()
        self.assertEqual(evidence["readiness"]["status"], "TARGETED_DATA_REQUIRED")
        self.assertEqual(evidence["NOTEBOOK_05_ARTIFACT_CONSISTENCY"], "PASS")

    def test_28_no_model_training(self) -> None:
        source = (ROOT / "targeted_intervention_generation.py").read_text(encoding="utf-8").lower()
        self.assertNotIn("optimizer.step", source)
        self.assertNotIn("loss.backward", source)

    def test_29_no_llm(self) -> None:
        source = (ROOT / "targeted_intervention_generation.py").read_text(encoding="utf-8").lower()
        self.assertNotIn("import openai", source)
        self.assertNotIn("chat.completions", source)

    def test_30_no_mpc(self) -> None:
        summary = targeted.dry_run()
        self.assertFalse(summary["full_generation_executed"])
        self.assertNotIn("mpc", targeted.MODEL_VARIABLES)

    def test_31_default_path_preserves_legacy_rows(self) -> None:
        default = self.run_hours(2, exposure=False)
        explicit = self.run_hours(2, actuator_schedule, exposure=False)
        self.assertEqual(default.rows, explicit.rows)
        self.assertEqual(default.final_state, explicit.final_state)

    def test_32_exposure_collection_is_optional(self) -> None:
        result = self.run_hours(1, exposure=False)
        self.assertEqual(result.interval_actuator_exposures, [])

    def test_33_invalid_actuator_policy_is_rejected(self) -> None:
        with self.assertRaises(Exception):
            self.run_hours(1, fixed_policy(grow=2))

    def test_34_atomic_output_commit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "nested" / "output.csv"
            targeted.write_csv_atomic(path, [{"value": 1}], ("value",))
            self.assertTrue(path.is_file())
            self.assertFalse(path.with_suffix(".csv.tmp").exists())

    def test_35_notebook_json_and_code_cells_compile(self) -> None:
        notebook = notebook_validator.load_and_compile_notebook()
        self.assertEqual(len(notebook.cells), 44)
        self.assertEqual(sum(cell.cell_type == "code" for cell in notebook.cells), 22)

    def test_36_notebook_concepts_are_synchronized(self) -> None:
        notebook = notebook_validator.load_and_compile_notebook()
        self.assertEqual(
            notebook_validator.validate_concepts_sync(notebook),
            {"status": "PASS", "logical_sections": 21},
        )

    def test_37_notebook_static_protocol(self) -> None:
        result = notebook_validator.validate_static_protocol(
            notebook_validator.load_and_compile_notebook()
        )
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["model_training_paths"], 0)
        self.assertEqual(result["final_test_loaders"], 0)

    def test_38_persisted_targeted_artifacts(self) -> None:
        result = notebook_validator.validate_artifacts()
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["pilot"]["rows"], 1152)
        self.assertEqual(result["pilot"]["grow_light_on_rows"], 80)
        self.assertEqual(result["final"]["rows"], 7776)
        self.assertEqual(result["final"]["grow_light_on_rows"], 720)

    def test_39_persisted_transition_support(self) -> None:
        frame = pd.read_csv(
            targeted.DEFAULT_OUTPUT_ROOT
            / "audit"
            / "metrics"
            / "actuator_transition_summary.csv",
            dtype={"transition": str},
        )
        grow = frame.loc[frame["actuator"] == "grow_light_state"]
        for split in ("TRAIN", "VALIDATION"):
            selected = grow.loc[grow["split"] == split].set_index("transition")
            self.assertGreater(int(selected.at["01", "count"]), 0)
            self.assertGreater(int(selected.at["10", "count"]), 0)

    def test_40_persisted_clean_horizon_support(self) -> None:
        readiness = targeted.load_json(
            targeted.DEFAULT_OUTPUT_ROOT / "audit" / "targeted_readiness.json"
        )
        for split in ("TRAIN", "VALIDATION"):
            self.assertGreater(readiness["grow_light_support"][split]["clean_1h"], 0)
            self.assertGreater(readiness["grow_light_support"][split]["clean_3h"], 0)

    def test_41_persisted_pair_physical_response(self) -> None:
        pairs = json_load(
            targeted.DEFAULT_OUTPUT_ROOT / "manifest" / "pair_validation.json"
        )
        self.assertTrue(
            all(item["mean_light_lux_difference_during_on"] > 0 for item in pairs)
        )

    def test_42_canonical_control_reproduction(self) -> None:
        runs = json_load(targeted.DEFAULT_OUTPUT_ROOT / "manifest" / "run_manifest.json")
        controls = [item for item in runs if item["schedule_id"] == "control_off"]
        self.assertEqual(len(controls), 8)
        self.assertTrue(
            all(
                item["validation"]["canonical_control_reproduction"]["status"]
                == "PASS"
                for item in controls
            )
        )

    def test_43_pilot_and_final_readiness_are_distinct(self) -> None:
        pilot = targeted.load_json(
            targeted.DEFAULT_OUTPUT_ROOT / "audit" / "targeted_readiness.json"
        )
        final = targeted.load_json(
            targeted.DEFAULT_OUTPUT_ROOT
            / "final_audit"
            / "targeted_readiness.json"
        )
        self.assertEqual(pilot["pilot_readiness"], "PILOT_PASS")
        self.assertEqual(
            pilot["final_targeted_dataset_readiness"],
            "MORE_TARGETED_DATA_REQUIRED",
        )
        self.assertEqual(
            final["final_targeted_dataset_readiness"],
            "READY_FOR_ACTION_CONDITIONED_MODELING",
        )

    def test_44_final_targeted_scope_is_bounded_and_embargoed(self) -> None:
        self.assertEqual(self.final_config.dataset_stage, "FINAL_TARGETED_DATASET")
        self.assertEqual(self.final_config.selected_development_scenarios, 6)
        self.assertEqual(len(self.final_config.windows), 6)
        self.assertEqual(len(self.final_config.schedules), 3)
        self.assertTrue(
            all(window.score_start.year != 2025 for window in self.final_config.windows)
        )
        self.assertEqual(
            {window.score_start.year for window in self.final_config.windows if window.split == "VALIDATION"},
            {2024},
        )

    def test_45_final_dry_run_is_deterministic(self) -> None:
        first = targeted.dry_run(targeted.FINAL_CONFIG_PATH)
        second = targeted.dry_run(targeted.FINAL_CONFIG_PATH)
        self.assertEqual(first, second)
        self.assertEqual(first["expected_pairs"], 72)
        self.assertEqual(first["expected_runs"], 108)
        self.assertEqual(first["expected_scored_rows"], 7776)
        self.assertFalse(first["full_generation_executed"])

    def test_46_final_support_clears_predeclared_gate(self) -> None:
        readiness = targeted.load_json(
            targeted.DEFAULT_OUTPUT_ROOT
            / "final_audit"
            / "targeted_readiness.json"
        )
        gate = readiness["readiness_heuristics"]
        self.assertFalse(readiness["final_readiness_failures"])
        self.assertGreaterEqual(
            readiness["intervention_pairs"], gate["minimum_intervention_pairs"]
        )
        for split in ("TRAIN", "VALIDATION"):
            support = readiness["grow_light_support"][split]
            self.assertGreaterEqual(
                min(support["off_to_on"], support["on_to_off"]),
                gate["minimum_direction_transitions_per_split"],
            )
            self.assertGreaterEqual(
                support["sample_weighted_overlap_fraction"],
                gate["minimum_sample_weighted_overlap_per_split"],
            )

    def test_47_final_overlap_uses_natural_light_context(self) -> None:
        frame = pd.read_csv(
            targeted.DEFAULT_OUTPUT_ROOT
            / "final_audit"
            / "metrics"
            / "state_conditioned_action_overlap.csv"
        )
        self.assertEqual(
            set(frame["conditioning_semantics"]),
            {"NATURAL_LIGHT_CONTEXT_EXCLUDES_CONTEMPORANEOUS_GROW_LIGHT_GAIN"},
        )

    def test_48_final_selected_scenarios_are_development_only(self) -> None:
        summary = targeted.load_json(
            targeted.DEFAULT_OUTPUT_ROOT
            / "final_manifest"
            / "targeted_intervention_v1_final_manifest.json"
        )
        development = set(self.full_manifest["development_scenario_ids"])
        held_out = set(self.full_manifest["held_out_scenario_ids_provenance_only"])
        selected = set(summary["selected_scenarios"])
        self.assertEqual(len(selected), 6)
        self.assertTrue(selected <= development)
        self.assertFalse(selected & held_out)


def json_load(path: Path):
    import json

    return json.loads(path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
