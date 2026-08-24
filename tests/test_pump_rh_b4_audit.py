"""Focused invariants for the read-only Milestone 07C-B4 audit."""

from __future__ import annotations

import ast
import hashlib
import json
import math
import unittest
from pathlib import Path

import pandas as pd
import yaml

import audit_pump_rh_b4 as b4


ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / "artifacts" / "targeted_intervention_v2" / "b4_pump_rh_audit"
AUDIT_PATH = ARTIFACT / "pump_rh_root_cause_audit.json"
EVIDENCE_PATH = ARTIFACT / "input_evidence_manifest.json"
REPORT_PATH = ROOT / "PUMP_RH_FAILURE_ROOT_CAUSE_AUDIT.md"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def all_numbers(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from all_numbers(item)
    elif isinstance(value, list):
        for item in value:
            yield from all_numbers(item)
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        yield float(value)


class PumpRhB4AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.audit = json.loads(AUDIT_PATH.read_text(encoding="utf-8"))
        cls.evidence = json.loads(EVIDENCE_PATH.read_text(encoding="utf-8"))
        cls.report = REPORT_PATH.read_text(encoding="utf-8")
        cls.run_comparison = pd.read_csv(ARTIFACT / "pump_run_comparison.csv")
        cls.timeline = pd.read_csv(ARTIFACT / "failed_pair_event_timeline.csv")
        cls.support = pd.read_csv(ARTIFACT / "pump_matched_support_breakdown.csv")
        cls.distribution = pd.read_csv(ARTIFACT / "pump_saturation_distribution.csv")
        cls.final = json.loads(
            (ROOT / "artifacts/targeted_intervention_v2/b3_full_candidate/final_readiness_audit.json").read_text(
                encoding="utf-8"
            )
        )
        cls.config = yaml.safe_load((ROOT / "targeted_intervention_v2.yaml").read_text(encoding="utf-8"))

    def test_01_exactly_three_failed_b3_runs(self):
        self.assertEqual(len(self.audit["failed_run_ids"]), 3)

    def test_02_failed_ids_are_exact(self):
        self.assertEqual(set(self.audit["failed_run_ids"]), set(b4.EXPECTED_FAILED))

    def test_03_all_failures_are_pump_interventions(self):
        self.assertTrue(all(item["pump_level"].startswith("pump_") for item in self.audit["per_failure"]))

    def test_04_matched_control_ids_are_exact(self):
        expected = {value[1] for value in b4.EXPECTED_FAILED.values()}
        self.assertEqual(set(self.audit["matched_control_ids"]), expected)

    def test_05_matched_controls_have_zero_saturation(self):
        self.assertTrue(all(item["matched_control_fraction"] == 0 for item in self.audit["per_failure"]))

    def test_06_no_fan_failure(self):
        failed = self.final["failed_run_details"]
        self.assertFalse(any(item["intervention_axis"] == "fan_state" for item in failed))

    def test_07_no_grow_light_failure(self):
        failed = self.final["failed_run_details"]
        self.assertFalse(any(item["intervention_axis"] == "grow_light_state" for item in failed))

    def test_08_all_failed_pairs_pass_pair_validation(self):
        self.assertTrue(all(item["all_non_rh_guards"] == "PASS" for item in self.audit["per_failure"]))
        pair_manifest = pd.read_csv(ROOT / "artifacts/targeted_intervention_v2/b3_full_candidate/pair_manifest.csv")
        failed_pairs = {item["pair_id"] for item in self.audit["per_failure"]}
        self.assertTrue((pair_manifest.loc[pair_manifest.pair_id.isin(failed_pairs), "status"] == "PASS").all())

    def test_09_conservation_passes(self):
        self.assertEqual(self.audit["mass_balance_analysis"]["all_conservation_guards"], "PASS")
        for run_id in self.audit["failed_run_ids"]:
            validation = b4.read_validation(run_id)
            self.assertEqual(validation["physics"]["conservation"]["status"], "PASS")

    def test_10_causal_checks_pass(self):
        for run_id in self.audit["failed_run_ids"]:
            self.assertEqual(b4.read_validation(run_id)["physics"]["causal_checks"]["status"], "PASS")

    def test_11_no_numerical_failure(self):
        self.assertFalse(self.audit["mass_balance_analysis"]["numerical_instability_supported"])
        for run_id in self.audit["failed_run_ids"]:
            output = b4.read_validation(run_id)["physics"]["output_validation"]
            self.assertEqual((output["status"], output["nan_count"], output["inf_count"]), ("PASS", 0, 0))

    def test_12_rh_guard_unchanged(self):
        self.assertEqual(self.audit["rh_guard_value"], 0.05)
        self.assertEqual(self.config["physics_guards"]["maximum_rh_saturation_fraction"], 0.05)

    def test_13_audit_does_not_invoke_simulator(self):
        source = (ROOT / "audit_pump_rh_b4.py").read_text(encoding="utf-8")
        self.assertNotIn("from physics", source)
        self.assertNotIn("import physics", source)
        self.assertNotIn("run_simulation(", source)
        self.assertFalse(self.audit["simulation_executed"])

    def test_14_b3_not_rerun(self):
        self.assertFalse(self.audit["b3_rerun_executed"])
        self.assertEqual(self.audit["b3_checkpoint"]["full_scientific_attempt"], 1)

    def test_15_no_heldout_trajectory(self):
        self.assertFalse(self.audit["heldout_loaded"])
        self.assertFalse(self.evidence["heldout_loaded"])

    def test_16_no_2025(self):
        self.assertFalse(self.audit["year_2025_used"])
        self.assertFalse(self.evidence["year_2025_used"])
        self.assertFalse(self.timeline["timestamp"].astype(str).str.startswith("2025").any())

    def test_17_active_yaml_matches_b3_freeze(self):
        config = self.evidence["config"]
        self.assertTrue(config["unchanged_from_b3_freeze"])
        self.assertEqual(config["sha256"], config["locked_sha256"])
        self.assertEqual(sha256(ROOT / "targeted_intervention_v2.yaml"), config["locked_sha256"])

    def test_18_physics_sources_match_b3_freeze(self):
        self.assertTrue(self.evidence["physics"]["all_source_hashes_match_b3_freeze"])
        for name, digest in self.evidence["physics"]["source_sha256"].items():
            self.assertEqual(sha256(ROOT / name), digest)

    def test_19_pump_levels_unchanged(self):
        low = self.config["schedules"]["pump_low"]
        high = self.config["schedules"]["pump_high"]
        self.assertAlmostEqual(low["duty_fraction"], 1 / 60)
        self.assertAlmostEqual(high["duty_fraction"], 2 / 60)
        self.assertFalse(self.audit["pump_levels_modified"])

    def test_20_rh_threshold_not_modified(self):
        self.assertFalse(self.audit["rh_guard_modified"])
        self.assertEqual(self.audit["rh_guard_provenance"]["denominator"], "48_SCORED_HOURLY_ROWS")

    def test_21_event_timeline_is_deterministic(self):
        first = self.audit["per_failure"][0]
        offsets = [event["offset_hours"] for event in first["event_alignment"]["events"]]
        _alignment_a, timeline_a = b4.event_alignment(first["run_id"], first["matched_control_id"], offsets)
        _alignment_b, timeline_b = b4.event_alignment(first["run_id"], first["matched_control_id"], offsets)
        self.assertEqual(timeline_a.to_csv(index=False), timeline_b.to_csv(index=False))

    def test_22_saturation_counts_match_validator(self):
        for item in self.audit["per_failure"]:
            validation = b4.read_validation(item["run_id"])["physics"]
            self.assertEqual(item["saturation_hours"], validation["rh_100_count_scored"])
            self.assertAlmostEqual(item["saturation_fraction"], validation["rh_saturation_fraction_scored"])

    def test_23_full004_low_high_comparison_is_correct(self):
        rows = self.run_comparison.loc[
            (self.run_comparison.scenario_id == "pa1_full_004")
            & (self.run_comparison.weather_window == "train_humid_stress_2022")
        ].set_index("pump_level")
        self.assertAlmostEqual(rows.loc["pump_low", "intervention_saturation_fraction"], 6 / 48)
        self.assertAlmostEqual(rows.loc["pump_high", "intervention_saturation_fraction"], 7 / 48)
        self.assertGreater(rows.loc["pump_high", "delta_mean_rh_percent"], rows.loc["pump_low", "delta_mean_rh_percent"])

    def test_24_full003_low_high_near_boundary_is_correct(self):
        rows = self.run_comparison.loc[
            (self.run_comparison.scenario_id == "pa1_full_003")
            & (self.run_comparison.weather_window == "validation_humid_stress_2024")
        ].set_index("pump_level")
        self.assertAlmostEqual(rows.loc["pump_low", "intervention_saturation_fraction"], 2 / 48)
        self.assertAlmostEqual(rows.loc["pump_high", "intervention_saturation_fraction"], 4 / 48)
        self.assertEqual(rows.loc["pump_low", "physics_status"], "PASS")
        self.assertEqual(rows.loc["pump_high", "physics_status"], "FAIL")

    def test_25_all_pump_distribution_is_finite(self):
        numeric = self.run_comparison.select_dtypes(include="number").to_numpy().ravel()
        self.assertTrue(all(math.isfinite(float(value)) for value in numeric))
        self.assertEqual(len(self.run_comparison), 48)

    def test_26_mass_balance_metrics_are_finite(self):
        values = list(all_numbers(self.audit["mass_balance_analysis"]["per_failure"]))
        self.assertTrue(values)
        self.assertTrue(all(math.isfinite(value) for value in values))

    def test_27_condensation_audit_reads_source_only(self):
        checks = self.audit["condensation_analysis"]["implementation_checks"]
        self.assertTrue(checks["post_rk4_saturation_closure"])
        self.assertTrue(checks["excess_vapor_removed_and_mass_recorded"])
        self.assertEqual(self.audit["condensation_analysis"]["model_fidelity"], "LIMITED_NEAR_SATURATION")
        self.assertFalse(self.audit["physics_source_modified"])

    def test_28_matched_pump_delta_uses_assigned_actions(self):
        sample = self.support.iloc[0]
        control = ast.literal_eval(sample["control_assigned_pump_3h"])
        intervention = ast.literal_eval(sample["intervention_assigned_pump_3h"])
        observed = ast.literal_eval(sample["matched_delta_u_pump_3h"])
        self.assertEqual(len(observed), 3)
        for expected, actual in zip((b - a for a, b in zip(control, intervention)), observed):
            self.assertAlmostEqual(expected, actual)
        self.assertTrue(self.support["support_uses_assigned_actions"].astype(bool).all())

    def test_29_realized_exposure_not_used_for_support(self):
        self.assertFalse(self.support["realized_exposure_used_for_support"].astype(bool).any())

    def test_30_other_action_equality_is_required(self):
        self.assertTrue(self.support["other_action_assigned_plan_equal"].astype(bool).all())
        self.assertTrue(self.audit["pump_identifiability_status"]["other_action_equality_required"])

    def test_31_raw_and_matched_support_are_distinct(self):
        self.assertEqual(self.audit["raw_pump_support"], {"TRAIN": 96, "VALIDATION": 96})
        self.assertEqual(self.audit["matched_delta_pump_support"], {"TRAIN": 84, "VALIDATION": 84})
        self.assertNotEqual(self.audit["raw_pump_support"], self.audit["matched_delta_pump_support"])

    def test_32_value_84_is_recomputed_from_rows(self):
        for split in ("TRAIN", "VALIDATION"):
            rows = self.support.loc[self.support.split == split]
            recomputed = int(rows["matched_delta_clean_3h"].astype(bool).sum())
            self.assertEqual(recomputed, 84)
            self.assertEqual(recomputed, self.audit["matched_delta_pump_support"][split])

    def test_33_support_breakdown_sums_correctly(self):
        self.assertEqual(len(self.support), 192)
        for split in ("TRAIN", "VALIDATION"):
            rows = self.support.loc[self.support.split == split]
            self.assertEqual(int(rows["raw_clean_3h"].astype(bool).sum()), 96)
            self.assertEqual(int((rows["raw_clean_3h"].astype(bool) & ~rows["matched_delta_clean_3h"].astype(bool)).sum()), 12)

    def test_34_readiness_gate_not_changed(self):
        self.assertEqual(self.audit["pump_support_gate_provenance"]["primary_metric"], "EXISTING_ASSIGNED_PLAN_SUPPORT_GATE")
        self.assertFalse(self.audit["pump_support_gate_provenance"]["descriptive_matched_metric_promoted_to_gate"])
        self.assertFalse(self.audit["pump_identifiability_status"]["new_readiness_blocker"])

    def test_35_json_markdown_conclusions_match(self):
        primary = self.audit["primary_root_cause"]
        self.assertIn(primary["aggregate_class"], self.report)
        self.assertIn(primary["primary"], self.report)
        self.assertIn(self.audit["pump_identifiability_status"]["classification"], self.report)
        self.assertIn("REVIEW_REQUIRED", self.report)

    def test_36_input_evidence_manifest_covers_failed_runs(self):
        self.assertEqual(set(self.evidence["failed_run_ids"]), set(b4.EXPECTED_FAILED))
        for run_id in self.evidence["failed_run_ids"]:
            for kind, suffix in (("transitions", ".csv"), ("physics", ".csv"), ("validation", ".json")):
                path = f"outputs/targeted_intervention_v2/b3_full_candidate/{kind}/{run_id}{suffix}"
                self.assertIn(path, self.evidence["relevant_file_hashes"])

    def test_37_exactly_48_pump_interventions(self):
        self.assertEqual(self.audit["all_pump_distribution_summary"]["intervention_run_count"], 48)
        self.assertEqual((self.audit["all_pump_distribution_summary"]["pass_count"], self.audit["all_pump_distribution_summary"]["fail_count"]), (45, 3))

    def test_38_saturation_tail_distribution_is_exact(self):
        self.assertEqual(self.audit["all_pump_distribution_summary"]["saturation_hours_histogram"], {"0": 40, "1": 4, "2": 1, "4": 1, "6": 1, "7": 1})
        self.assertEqual(self.audit["all_pump_distribution_summary"]["interpretation"], "CONTINUOUS_RESPONSE_TAIL_NOT_ISOLATED_CORRUPTION")

    def test_39_first_event_pair_states_are_equal(self):
        self.assertTrue(self.audit["pre_intervention_state_analysis"]["all_pair_pre_event_control_intervention_state_equal"])
        self.assertTrue((self.run_comparison.pre_event_control_state_max_abs_delta <= 1e-12).all())

    def test_40_initialization_recurrence_is_false(self):
        initialization = self.audit["initialization_recurrence"]
        self.assertFalse(initialization["status"])
        self.assertEqual((initialization["physics_warmup_hours"], initialization["discarded_warmup_hours"], initialization["persisted_lead_in_hours"], initialization["scored_hours"]), (504, 432, 72, 48))
        self.assertFalse(initialization["state_reset_at_persistence_boundary"])

    def test_41_no_release_created(self):
        self.assertFalse(self.audit["ready_release"])
        self.assertFalse((ROOT / "dataset_release/targeted_intervention_v2").exists())

    def test_42_dataset_status_remains_review_required(self):
        self.assertEqual(self.audit["b3_dataset_status"], "REVIEW_REQUIRED")
        self.assertFalse(self.audit["dataset_modified"])

    def test_43_relevant_b3_file_hashes_recompute(self):
        for name, digest in self.evidence["relevant_file_hashes"].items():
            self.assertEqual(sha256(ROOT / name), digest, name)

    def test_44_pump_schedule_hash_recomputes(self):
        schedules = {key: self.config["schedules"][key] for key in ("pump_low", "pump_high")}
        self.assertEqual(b4.canonical_hash(schedules), self.evidence["pump_schedule"]["canonical_sha256"])

    def test_45_support_has_no_duplicate_pair_event(self):
        self.assertFalse(self.support.duplicated(["pair_id", "event_start"]).any())
        masked = self.support.loc[~self.support.matched_delta_clean_3h.astype(bool)]
        self.assertTrue((masked.masking_cause == "BASELINE_PUMP_ALREADY_ON").all())
        self.assertTrue((masked.event_offset_hours == 4).all())


if __name__ == "__main__":
    unittest.main()
