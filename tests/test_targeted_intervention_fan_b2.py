from __future__ import annotations

import json
from pathlib import Path
import unittest

import pandas as pd
import yaml

from activate_targeted_v2_membership import expanded_content_inventory, sha256_file
from targeted_intervention_fan_b2 import (
    EXPECTED_RULE_HASH,
    clean_three_hour_delta,
    count_unique_support_events,
    load_design,
    select_fan_schedule,
    temporal_maximin_select,
    validate_matched_fan_pair,
    validate_selector_input,
)
from targeted_intervention_generation import TargetedInterventionError
from targeted_intervention_generation_v2 import load_config, parse_windows
from tests.test_targeted_intervention_v2 import sample_frame


ROOT = Path(__file__).resolve().parents[1]
ARTIFACT_ROOT = ROOT / "artifacts" / "targeted_intervention_v2"
SCORE_START = pd.Timestamp("2024-06-01 00:00:00").to_pydatetime()


def selector_plan(hours: int = 48, fan: float = 0.0) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "scenario_id": ["pa1_full_003"] * hours,
            "split": ["VALIDATION"] * hours,
            "window_id": ["validation_reference_june_2024"] * hours,
            "timestamp_start": [
                (SCORE_START + pd.Timedelta(hours=index)).isoformat(sep=" ")
                for index in range(hours)
            ],
            "assigned_fan_duty_fraction": [fan] * hours,
        }
    )


def pair_frames(
    hours: int = 16,
    event_offsets: tuple[int, ...] = (3,),
    level: float = 0.5,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    control = pd.concat([sample_frame() for _ in range(hours)], ignore_index=True)
    intervention = control.copy()
    for index in range(hours):
        timestamp = SCORE_START + pd.Timedelta(hours=index)
        end = timestamp + pd.Timedelta(hours=1)
        for frame in (control, intervention):
            frame.loc[index, "timestamp_start"] = timestamp.isoformat(sep=" ")
            frame.loc[index, "timestamp_end"] = end.isoformat(sep=" ")
            frame.loc[index, "scenario_id"] = "pa1_full_003"
            frame.loc[index, "parameter_set_id"] = "pa1_full_003"
            frame.loc[index, "window_id"] = "validation_reference_june_2024"
            frame.loc[index, "split"] = "VALIDATION"
            frame.loc[index, "is_scored"] = 1
            frame.loc[index, "assigned_pump_duty_fraction"] = 0.0
            frame.loc[index, "assigned_fan_duty_fraction"] = 0.0
            frame.loc[index, "assigned_grow_light_duty_fraction"] = 0.0
    control["run_id"] = "control"
    intervention["run_id"] = "intervention"
    control["pair_role"] = "CONTROL"
    intervention["pair_role"] = "INTERVENTION"
    for offset in event_offsets:
        intervention.loc[offset : offset + 2, "assigned_fan_duty_fraction"] = level
    return control, intervention


class TargetedInterventionFanB2FocusedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.config = load_config()
        cls.design = load_design()
        cls.membership = json.loads(
            (ARTIFACT_ROOT / "approved_scenario_membership_v2.json").read_text(
                encoding="utf-8"
            )
        )
        cls.activation = json.loads(
            (ARTIFACT_ROOT / "membership_activation_v2.json").read_text(
                encoding="utf-8"
            )
        )
        cls.snapshot = json.loads(
            (ARTIFACT_ROOT / "membership_activation_prechange_snapshot.json").read_text(
                encoding="utf-8"
            )
        )

    # Membership 1-10
    def test_01_active_membership_exact_approved_eight(self) -> None:
        active = self.config["active_scenario_membership"]["scenario_ids_by_split"]
        self.assertEqual(set(active["TRAIN"] + active["VALIDATION"]), set(self.membership["approved_scenario_ids"]))

    def test_02_train_exact_approved_four(self) -> None:
        self.assertEqual(
            self.config["active_scenario_membership"]["scenario_ids_by_split"]["TRAIN"],
            self.membership["train_ids"],
        )

    def test_03_validation_exact_approved_four(self) -> None:
        self.assertEqual(
            self.config["active_scenario_membership"]["scenario_ids_by_split"]["VALIDATION"],
            self.membership["validation_ids"],
        )

    def test_04_heldout_disjoint(self) -> None:
        self.assertTrue(set(self.membership["approved_scenario_ids"]).isdisjoint(self.membership["heldout_ids"]))

    def test_05_scenario_selection_rule_hash_unchanged(self) -> None:
        self.assertEqual(self.membership["rule_hash"], "fe678ac33adb68cddf92c34b928602f716f1c2bb488b4e7c2f60fea8ca2371ee")

    def test_06_membership_manifest_hash_matches_activation(self) -> None:
        self.assertEqual(
            sha256_file(ARTIFACT_ROOT / "approved_scenario_membership_v2.json"),
            self.activation["approved_membership_manifest_sha256"],
        )

    def test_07_old_full_artifact_hashes_unchanged(self) -> None:
        self.assertEqual(expanded_content_inventory(ARTIFACT_ROOT / "full"), self.snapshot["legacy_full_artifacts"])

    def test_08_old_full_artifacts_classified_legacy(self) -> None:
        self.assertEqual(self.activation["legacy_evidence_status"], "LEGACY_OLD_MEMBERSHIP_EVIDENCE")

    def test_09_no_selector_rerun_in_active_generator(self) -> None:
        source = (ROOT / "targeted_intervention_generation_v2.py").read_text(encoding="utf-8")
        self.assertNotIn("select_development_scenarios(", source)

    def test_10_no_2025_window(self) -> None:
        self.assertTrue(all(window.score_start.year != 2025 and window.simulation_start.year != 2025 for window in parse_windows(self.config)))

    # Fan design 11-27
    def test_11_selector_rejects_rh(self) -> None:
        with self.assertRaises(TargetedInterventionError):
            validate_selector_input(selector_plan().assign(relative_humidity=80.0))

    def test_12_selector_rejects_temperature(self) -> None:
        with self.assertRaises(TargetedInterventionError):
            validate_selector_input(selector_plan().assign(air_temperature=30.0))

    def test_13_selector_rejects_soil(self) -> None:
        with self.assertRaises(TargetedInterventionError):
            validate_selector_input(selector_plan().assign(soil_moisture=0.3))

    def test_14_selector_rejects_physics_status(self) -> None:
        with self.assertRaises(TargetedInterventionError):
            validate_selector_input(selector_plan().assign(physics_pass_fail="PASS"))

    def test_15_selector_rejects_intervention_response(self) -> None:
        with self.assertRaises(TargetedInterventionError):
            validate_selector_input(selector_plan().assign(intervention_response=1.0))

    def test_16_selector_rejects_realized_future_exposure(self) -> None:
        with self.assertRaises(TargetedInterventionError):
            validate_selector_input(selector_plan().assign(realized_future_fan_duty=1.0))

    def test_17_selector_accepts_assigned_control_plan(self) -> None:
        validate_selector_input(selector_plan())

    def test_18_clean_three_hour_requires_all_three_hours(self) -> None:
        self.assertTrue(clean_three_hour_delta([0.0, 0.0, 0.0], 0.5))
        self.assertFalse(clean_three_hour_delta([0.0, 0.5, 0.0], 0.5))
        self.assertFalse(clean_three_hour_delta([0.0, 0.0], 0.5))

    def test_19_matched_delta_is_intervention_minus_control(self) -> None:
        control, intervention = pair_frames(event_offsets=(3,))
        control.loc[3:5, "assigned_fan_duty_fraction"] = 0.25
        result = validate_matched_fan_pair(control, intervention, [3], SCORE_START, same_initial_state=True)
        self.assertEqual(result["matched_delta_fan_clean_3h_event_count"], 1)

    def test_20_pump_plan_equality_required(self) -> None:
        control, intervention = pair_frames()
        intervention.loc[3, "assigned_pump_duty_fraction"] = 0.1
        result = validate_matched_fan_pair(control, intervention, [3], SCORE_START, same_initial_state=True)
        self.assertEqual(result["status"], "FAIL")
        self.assertFalse(result["assigned_pump_plan_identical"])

    def test_21_grow_light_plan_equality_required(self) -> None:
        control, intervention = pair_frames()
        intervention.loc[3, "assigned_grow_light_duty_fraction"] = 0.5
        result = validate_matched_fan_pair(control, intervention, [3], SCORE_START, same_initial_state=True)
        self.assertEqual(result["status"], "FAIL")
        self.assertFalse(result["assigned_grow_light_plan_identical"])

    def test_22_history_equality_before_intervention_required(self) -> None:
        control, intervention = pair_frames()
        intervention.loc[0, "air_temperature_start"] = 1.0
        result = validate_matched_fan_pair(control, intervention, [3], SCORE_START, same_initial_state=True)
        self.assertEqual(result["status"], "FAIL")
        self.assertFalse(result["same_history_before_first_intervention"])

    def test_23_insufficient_three_hour_tail_rejected(self) -> None:
        plan = selector_plan(hours=47)
        plan = plan.loc[plan.index >= 45].reset_index(drop=True)
        with self.assertRaises(TargetedInterventionError):
            select_fan_schedule(plan, SCORE_START, 0.5, self.design)

    def test_24_temporal_overlap_rule_enforced(self) -> None:
        with self.assertRaises(TargetedInterventionError):
            temporal_maximin_select([0, 1, 2], 2, minimum_separation_hours=3)

    def test_25_timestamp_selection_is_deterministic(self) -> None:
        first = select_fan_schedule(selector_plan(), SCORE_START, 0.5, self.design)
        second = select_fan_schedule(selector_plan(), SCORE_START, 0.5, self.design)
        self.assertEqual(first, second)
        self.assertEqual(first.selected_start_offsets, (24, 0, 45, 12))

    def test_26_timestamp_tie_break_is_earlier(self) -> None:
        self.assertEqual(temporal_maximin_select([23, 25], 1), (23,))

    def test_27_fan_rule_hash_is_immutable(self) -> None:
        self.assertEqual(self.design["rule_hash"], EXPECTED_RULE_HASH)

    # Support 28-35
    def test_28_raw_and_matched_clean_support_are_distinct(self) -> None:
        control, intervention = pair_frames(hours=16, event_offsets=(0, 3, 6, 9))
        intervention.loc[11, "assigned_fan_duty_fraction"] = 0.0
        result = validate_matched_fan_pair(control, intervention, [0, 3, 6, 9], SCORE_START, same_initial_state=True)
        self.assertEqual(result["raw_fan_3h_event_count"], 4)
        self.assertEqual(result["matched_delta_fan_clean_3h_event_count"], 3)

    def test_29_duplicate_records_do_not_inflate_unique_support(self) -> None:
        record = {"split": "TRAIN", "pair_id": "pair", "raw_event_offsets": [0, 3], "matched_clean_event_offsets": [0, 3]}
        counts = count_unique_support_events([record, dict(record)])
        self.assertEqual(counts["TRAIN"]["matched_delta_fan_clean_3h"], 2)

    def test_30_support_is_split_aware(self) -> None:
        records = [
            {"split": "TRAIN", "pair_id": "same", "raw_event_offsets": [0], "matched_clean_event_offsets": [0]},
            {"split": "VALIDATION", "pair_id": "same", "raw_event_offsets": [0], "matched_clean_event_offsets": [0]},
        ]
        counts = count_unique_support_events(records)
        self.assertEqual(counts["TRAIN"]["raw_fan_3h"], 1)
        self.assertEqual(counts["VALIDATION"]["raw_fan_3h"], 1)

    def test_31_realized_exposure_cannot_satisfy_assigned_support(self) -> None:
        control, intervention = pair_frames(event_offsets=())
        intervention.loc[3:5, "fan_duty_fraction"] = 1.0
        result = validate_matched_fan_pair(control, intervention, [3], SCORE_START, same_initial_state=True)
        self.assertEqual(result["matched_delta_fan_clean_3h_event_count"], 0)

    def test_32_old_85_is_not_new_observed_support(self) -> None:
        self.assertNotEqual(self.design["locked_rule"]["required_matched_clean_3h_per_split_full_design"], 85)
        self.assertNotIn("observed_support", self.design["locked_rule"])

    def test_33_required_minimum_comes_from_audited_provenance(self) -> None:
        provenance = self.design["support_gate_provenance"]
        self.assertEqual(provenance["classification"], "PREDECLARED")
        self.assertEqual(provenance["train_minimum_clean_3h"], 96)

    def test_34_threshold_is_not_automatically_lowered(self) -> None:
        self.assertFalse(self.design["support_gate_provenance"]["threshold_review_required"])
        self.assertEqual(self.config["full"]["thresholds"]["minimum_clean_event_count_per_horizon_split"], 96)

    def test_35_theoretical_capacity_precedes_pilot(self) -> None:
        rule = self.design["locked_rule"]
        self.assertTrue(rule["control_sweep"]["phase_a_must_pass_before_intervention"])
        self.assertEqual(rule["existing_raw_fan_3h_slots_per_split_full_design"], 96)

    # Lifecycle 36-42
    def test_36_physics_warmup_504(self) -> None:
        self.assertEqual(self.config["physics_warmup_hours"], 504)

    def test_37_discarded_warmup_432(self) -> None:
        self.assertEqual(self.config["physics_warmup_hours"] - self.config["persisted_lead_in_hours"], 432)

    def test_38_persisted_lead_in_72(self) -> None:
        self.assertEqual(self.config["persisted_lead_in_hours"], 72)

    def test_39_scored_hours_48(self) -> None:
        self.assertEqual(self.config["scored_hours"], 48)

    def test_40_maximum_lookback_24(self) -> None:
        self.assertEqual(self.config["maximum_model_lookback_hours"], 24)

    def test_41_no_state_reset(self) -> None:
        self.assertFalse(self.design["locked_rule"]["lifecycle"]["simulator_state_reset_at_persistence_boundary"])

    def test_42_warmup_only_rows_absent_from_accounting(self) -> None:
        self.assertEqual(self.design["locked_rule"]["lifecycle"]["warmup_only_rows_in_support_or_ml_accounting"], 0)


if __name__ == "__main__":
    unittest.main()
