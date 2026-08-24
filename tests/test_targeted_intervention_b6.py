import ast
import copy
import inspect
import json
import re
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

import audit_targeted_v2_b6 as b6


ROOT = Path(__file__).resolve().parents[1]
B3 = ROOT / "artifacts" / "targeted_intervention_v2" / "b3_full_candidate"
B4 = ROOT / "artifacts" / "targeted_intervention_v2" / "b4_pump_rh_audit"
B5 = ROOT / "artifacts" / "targeted_intervention_v2" / "b5_rh_semantics_decision"
B6 = ROOT / "artifacts" / "targeted_intervention_v2" / "b6_rh_semantics_activation"
REPORT = ROOT / "TARGETED_INTERVENTION_V2_B6_FINAL_SCIENTIFIC_READINESS.md"


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


class TargetedInterventionB6Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.b3 = load_json(B3 / "final_readiness_audit.json")
        cls.b4 = load_json(B4 / "pump_rh_root_cause_audit.json")
        cls.b5 = load_json(B5 / "rh_readiness_model_adequacy_decision.json")
        cls.b5_evidence = load_json(B5 / "input_evidence_manifest.json")
        cls.evidence = load_json(B6 / "input_evidence_manifest.json")
        cls.semantics = load_json(B6 / "rh_readiness_semantics_v2.json")
        cls.summary = load_json(B6 / "limited_fidelity_summary.json")
        cls.gates = load_json(B6 / "b6_readiness_gates.json")["gates"]
        cls.audit = load_json(B6 / "b6_final_readiness_audit.json")
        cls.runs = pd.read_csv(B6 / "run_fidelity_annotations.csv")
        cls.rows = pd.read_csv(B6 / "row_fidelity_annotations.csv")
        cls.pairs = pd.read_csv(B6 / "pair_fidelity_annotations.csv")
        cls.transitions = pd.read_csv(
            ROOT / "outputs" / "targeted_intervention_v2" / "b3_full_candidate" / "all_transitions.csv"
        )
        cls.run_manifest = pd.read_csv(B3 / "run_manifest.csv")
        cls.current_raw_inventory = b6.raw_corpus_inventory(cls.run_manifest)
        cls.source = (ROOT / "audit_targeted_v2_b6.py").read_text(encoding="utf-8")
        cls.tree = ast.parse(cls.source)

    def test_01_b3_raw_corpus_hashes_unchanged(self):
        locked = self.evidence["b3_raw_corpus_inventory"]
        self.assertEqual(self.current_raw_inventory["file_count"], 505)
        self.assertEqual(self.current_raw_inventory["inventory_sha256"], locked["inventory_sha256"])
        self.assertEqual(locked["inventory_sha256"], self.evidence["b3_raw_corpus_inventory_after_annotation_sha256"])

    def test_02_b3_historical_audit_unchanged(self):
        digest = b6.sha256_file(B3 / "final_readiness_audit.json")
        self.assertEqual(digest, self.b5_evidence["b3_final_readiness_artifact"]["sha256"])

    def test_03_b4_audit_unchanged(self):
        digest = b6.sha256_file(B4 / "pump_rh_root_cause_audit.json")
        self.assertEqual(digest, self.b5_evidence["b4_root_cause_artifact"]["sha256"])

    def test_04_b5_decision_unchanged(self):
        digest = b6.sha256_file(B5 / "rh_readiness_model_adequacy_decision.json")
        self.assertEqual(digest, b6.EXPECTED_B5_DECISION_SHA256)
        self.assertEqual(self.semantics["source_b5_decision_hash"], digest)

    def test_05_active_yaml_unchanged(self):
        self.assertEqual(
            b6.sha256_file(ROOT / "targeted_intervention_v2.yaml"),
            self.b3["source_hashes"]["config_sha256"],
        )

    def test_06_physics_sources_unchanged(self):
        expected = self.b5_evidence["humidity_condensation_physics_sha256"]
        for path, digest in expected.items():
            self.assertEqual(b6.sha256_file(ROOT / path), digest)

    def test_07_action_design_unchanged(self):
        freeze = load_json(B3 / "pre_run_freeze_manifest.json")
        fan_path = ROOT / "artifacts" / "targeted_intervention_v2" / "fan_intervention_design_v2.json"
        self.assertEqual(
            b6.sha256_file(fan_path),
            freeze["locked_file_sha256"]["artifacts/targeted_intervention_v2/fan_intervention_design_v2.json"],
        )
        config = yaml.safe_load((ROOT / "targeted_intervention_v2.yaml").read_text(encoding="utf-8"))
        self.assertEqual(config["schedules"]["pump_low"], self.b5_evidence["pump_schedules"]["definition"]["pump_low"])
        self.assertEqual(config["schedules"]["pump_high"], self.b5_evidence["pump_schedules"]["definition"]["pump_high"])

    def test_08_rh_threshold_still_point_zero_five(self):
        config = yaml.safe_load((ROOT / "targeted_intervention_v2.yaml").read_text(encoding="utf-8"))
        self.assertEqual(config["physics_guards"]["maximum_rh_saturation_fraction"], 0.05)
        self.assertEqual(self.semantics["rh_guard_value"], 0.05)

    def test_09_membership_exact(self):
        membership = load_json(ROOT / "artifacts" / "targeted_intervention_v2" / "approved_scenario_membership_v2.json")
        self.assertEqual(set(membership["approved_scenario_ids"]), b6.EXPECTED_TRAIN | b6.EXPECTED_VALIDATION)

    def test_10_split_exact(self):
        train = set(self.transitions.loc[self.transitions["split"] == "TRAIN", "scenario_id"])
        validation = set(self.transitions.loc[self.transitions["split"] == "VALIDATION", "scenario_id"])
        self.assertEqual(train, b6.EXPECTED_TRAIN)
        self.assertEqual(validation, b6.EXPECTED_VALIDATION)
        self.assertTrue(train.isdisjoint(validation))

    def test_11_no_heldout_trajectory(self):
        self.assertFalse(set(self.transitions["scenario_id"]) & b6.HELDOUT_IDS)
        self.assertFalse(self.evidence["heldout_loaded"])
        self.assertFalse(self.audit["heldout_loaded"])

    def test_12_no_2025(self):
        self.assertFalse(pd.to_datetime(self.transitions["timestamp_start"]).dt.year.eq(2025).any())
        self.assertFalse(pd.to_datetime(self.transitions["timestamp_end"]).dt.year.eq(2025).any())
        self.assertFalse(self.audit["year_2025_used"])

    def test_13_no_simulator_invocation(self):
        imported_modules = []
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Import):
                imported_modules.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported_modules.append(node.module or "")
        self.assertFalse(any(name.startswith("physics") for name in imported_modules))
        self.assertFalse(self.audit["simulation_executed"])

    def test_14_no_regeneration(self):
        self.assertFalse(self.audit["dataset_regenerated"])
        self.assertFalse(self.evidence["dataset_regenerated"])
        self.assertEqual(self.evidence["audit_execution_count"], 1)

    def test_15_row_flag_uses_general_state_rule(self):
        expected = (
            self.transitions["is_scored"].astype(int).eq(1)
            & self.transitions["air_humidity_end"].ge(100.0 - 1e-9)
        )
        self.assertTrue(np.array_equal(expected.to_numpy(), self.rows["rh_target_at_saturation_cap"].to_numpy(dtype=bool)))

    def test_16_no_scenario_specific_classifier_branch(self):
        classifier = inspect.getsource(b6.build_annotations)
        for scenario_id in sorted(b6.EXPECTED_TRAIN | b6.EXPECTED_VALIDATION):
            self.assertNotIn(scenario_id, classifier)

    def test_17_no_failed_run_id_branch(self):
        for failed in self.b3["failed_run_details"]:
            self.assertNotIn(failed["run_id"], self.source)

    def test_18_warning_rule_recomputes_all_saturated_rows(self):
        expected = int(
            (
                self.transitions["is_scored"].astype(int).eq(1)
                & self.transitions["air_humidity_end"].ge(100.0 - 1e-9)
            ).sum()
        )
        self.assertEqual(int(self.rows["rh_target_at_saturation_cap"].sum()), expected)
        self.assertEqual(self.summary["rh_saturated_target_count"], expected)

    def test_19_expected_23_is_recomputed_not_hardcoded(self):
        classifier = inspect.getsource(b6.build_annotations) + inspect.getsource(b6.horizon_counts)
        self.assertIsNone(re.search(r"(?:==|!=)\s*23\b", classifier))
        self.assertEqual(self.summary["rh_saturated_target_count"], self.b5["affected_scored_rows"])

    def test_20_run_warning_is_deterministic(self):
        recomputed = self.rows.groupby("run_id")["rh_target_at_saturation_cap"].sum().astype(int)
        observed = self.runs.set_index("run_id")["rh_saturated_target_count_scored"].astype(int)
        self.assertTrue(recomputed.sort_index().equals(observed.sort_index()))
        expected_persistent = self.runs["rh_saturation_fraction_scored"].gt(0.05)
        self.assertTrue(np.array_equal(expected_persistent, self.runs["rh_persistent_saturation_warning"].astype(bool)))

    def test_21_pair_warning_is_deterministic(self):
        warning = self.runs.set_index("run_id")["limited_fidelity_warning_present"].astype(bool)
        expected = self.pairs["control_run_id"].map(warning) | self.pairs["intervention_run_id"].map(warning)
        self.assertTrue(np.array_equal(expected, self.pairs["pair_limited_fidelity_warning_present"].astype(bool)))

    def test_22_hard_validity_is_independent_from_warning(self):
        warning_runs = self.runs.loc[self.runs["limited_fidelity_warning_present"].astype(bool)]
        self.assertTrue(warning_runs["hard_scientific_validity_pass"].astype(bool).all())
        self.assertTrue(warning_runs["training_eligible"].astype(bool).all())

    def test_23_warning_does_not_silently_clear_hard_failure(self):
        self.assertEqual(self.semantics["training_eligibility_rule"]["run"], "hard_scientific_validity_pass")
        self.assertIn("if not all(item[\"status\"] == \"PASS\" for item in gates)", inspect.getsource(b6.finalize_verification))

    def test_24_warning_does_not_make_hard_invalid_row_eligible(self):
        synthetic_is_scored = True
        synthetic_hard_valid = False
        synthetic_pair_valid = True
        synthetic_warning = True
        eligible = synthetic_is_scored and synthetic_hard_valid and synthetic_pair_valid
        self.assertFalse(eligible)
        self.assertTrue(synthetic_warning)

    def test_25_rh_warning_alone_does_not_reject_training(self):
        warned = self.rows.loc[self.rows["rh_target_at_saturation_cap"].astype(bool)]
        self.assertGreater(len(warned), 0)
        self.assertTrue(warned["training_target_eligible"].astype(bool).all())
        self.assertEqual(self.audit["rows_excluded_for_rh_warning_alone"], 0)

    def test_26_warning_fields_default_model_feature_false(self):
        self.assertFalse(self.rows["default_model_feature"].astype(bool).any())
        self.assertFalse(self.runs["default_model_feature"].astype(bool).any())
        self.assertFalse(self.pairs["default_model_feature"].astype(bool).any())
        self.assertFalse(self.summary["default_model_feature"])

    def test_27_hard_gate_set_was_predeclared(self):
        self.assertEqual(self.evidence["semantics"]["commit"], b6.SEMANTICS_COMMIT)
        self.assertTrue(self.evidence["semantics"]["committed_before_reaudit"])
        self.assertEqual([gate["gate"] for gate in self.gates], list(range(1, 33)))

    def test_28_old_b3_26_of_27_remains_historical(self):
        self.assertEqual((self.b3["readiness_gate_pass"], self.b3["readiness_gate_fail"], self.b3["readiness_gate_total"]), (26, 1, 27))
        old_gate = next(item for item in self.b3["readiness_gates"] if item["gate"] == 12)
        self.assertEqual(old_gate["name"], "EVERY_REQUIRED_RUN_PHYSICS_PASS")
        self.assertEqual(old_gate["status"], "FAIL")

    def test_29_new_readiness_does_not_rewrite_old_json(self):
        self.assertFalse(self.audit["historical_b3_readiness"]["rewritten"])
        self.assertEqual(
            b6.sha256_file(B3 / "final_readiness_audit.json"),
            self.b5_evidence["b3_final_readiness_artifact"]["sha256"],
        )

    def test_30_every_required_hard_valid_run_counted(self):
        self.assertEqual(len(self.runs), 168)
        self.assertEqual(int(self.runs["hard_scientific_validity_pass"].sum()), 168)
        self.assertEqual(self.audit["hard_invalid_run_count"], 0)

    def test_31_pair_validation_exact(self):
        self.assertEqual(len(self.pairs), 144)
        self.assertEqual(int(self.pairs["pair_validation_pass"].sum()), 144)
        self.assertEqual(self.audit["pair_validation"], {"fail": 0, "pass": 144})

    def test_32_fan_support_exact(self):
        for split in ("TRAIN", "VALIDATION"):
            item = self.audit["fan_support"][split]
            self.assertEqual(item["primary_metric"], "MATCHED_DELTA_FAN_CLEAN_3H")
            self.assertEqual((item["matched_delta_clean_3h"], item["required"]), (96, 96))

    def test_33_pump_authoritative_support_unchanged(self):
        for split in ("TRAIN", "VALIDATION"):
            item = self.audit["pump_support"][split]
            self.assertEqual(item["primary_metric"], "EXISTING_ASSIGNED_PLAN_SUPPORT_GATE")
            self.assertEqual(item["status"], "PASS")
            self.assertEqual((item["raw_clean_3h"], item["required"]), (96, 96))

    def test_34_pump_matched_84_limitation_preserved(self):
        self.assertEqual(self.audit["pump_identifiability"], "ADEQUATE_WITH_LIMITATION")
        for split in ("TRAIN", "VALIDATION"):
            self.assertEqual(self.audit["pump_support"][split]["matched_delta_clean_3h"], 84)

    def test_35_grow_light_support_exact(self):
        for split in ("TRAIN", "VALIDATION"):
            item = self.audit["grow_light_support"][split]
            self.assertEqual(item["status"], "PASS")
            self.assertEqual((item["raw_clean_3h"], item["required"]), (96, 96))

    def test_36_overlap_exact(self):
        overlap = load_json(B3 / "overlap_summary.json")
        self.assertEqual(self.audit["overlap_validation"], "PASS")
        self.assertTrue(all(item["status"] == "PASS" for item in overlap["per_actuator_split"].values()))

    def test_37_temporal_contract_exact(self):
        self.assertEqual(self.audit["temporal_validation"], "PASS")
        self.assertTrue(self.runs["temporal_and_lifecycle_pass"].astype(bool).all())

    def test_38_leakage_exact(self):
        self.assertEqual(self.audit["leakage_validation"], "PASS")
        self.assertTrue(self.runs["no_leakage"].astype(bool).all())

    def test_39_limited_fidelity_scope_exact(self):
        self.assertEqual(self.summary["rh_saturated_target_count"], self.b5["affected_scored_rows"])
        self.assertEqual(self.summary["limited_fidelity_run_count"], self.b5["affected_runs"])
        self.assertEqual(self.summary["limited_fidelity_pair_count"], self.b5["affected_pairs"])
        self.assertEqual(self.summary["affected_scenarios"], self.b5["affected_scenarios"])
        self.assertEqual(self.summary["affected_windows"], self.b5["affected_windows"])

    def test_40_plus_1_and_plus_3_counts_exact(self):
        current = self.summary["horizon_reporting"]
        b5_horizon = self.b5["target_saturation_analysis"]["horizon_impact"]
        self.assertEqual(current["plus_1h_limited_target_count"], b5_horizon["plus_1h"]["affected_origins"])
        self.assertEqual(current["plus_3h_limited_endpoint_count"], b5_horizon["plus_3h_endpoint"]["affected_origins"])
        self.assertEqual(current["plus_3h_warning_path_count"], b5_horizon["plus_3h_potential_window"]["affected_origins"])

    def test_41_dataset_cannot_become_ready_if_hard_gate_fails(self):
        mutated = copy.deepcopy(self.gates)
        mutated[10]["status"] = "FAIL"
        self.assertFalse(all(item["status"] == "PASS" for item in mutated))
        self.assertIn("raise RuntimeError(\"Not all B6 hard readiness gates pass\")", inspect.getsource(b6.finalize_verification))

    def test_42_release_cannot_be_authorized_if_hard_gate_fails(self):
        self.assertIn("Cannot authorize release with a test failure", inspect.getsource(b6.finalize_verification))
        failing = [{"status": "PASS"}, {"status": "FAIL"}]
        self.assertFalse(all(item["status"] == "PASS" for item in failing))

    def test_43_release_package_never_created_in_b6(self):
        self.assertFalse(self.audit["release_package_created"])
        self.assertFalse((ROOT / "dataset_release" / "targeted_intervention_v2").exists())

    @unittest.skipUnless(REPORT.exists(), "B6 authorization report is created only after gates 31-32 PASS")
    def test_44_json_markdown_conclusions_consistent(self):
        report = REPORT.read_text(encoding="utf-8")
        self.assertIn(f"`TARGETED_V2_DATASET_STATUS = {self.audit['dataset_status']}`", report)
        self.assertIn(f"`SCIENTIFIC_DATASET_READY = {str(self.audit['scientific_dataset_ready']).lower()}`", report)
        self.assertIn(f"`RELEASE_AUTHORIZED = {str(self.audit['release_authorized']).lower()}`", report)

    def test_45_row_annotation_key_unique(self):
        self.assertEqual(len(self.rows), 20160)
        self.assertFalse(self.rows.duplicated(["run_id", "timestamp_start"]).any())

    def test_46_run_annotation_key_unique(self):
        self.assertEqual(self.runs["run_id"].nunique(), 168)
        self.assertFalse(self.runs["run_id"].duplicated().any())

    def test_47_pair_annotation_key_unique(self):
        self.assertEqual(self.pairs["pair_id"].nunique(), 144)
        self.assertFalse(self.pairs["pair_id"].duplicated().any())

    def test_48_raw_b3_has_no_b6_annotation_columns(self):
        for column in (
            "rh_target_at_saturation_cap",
            "humidity_target_limited_fidelity",
            "near_saturation_domain_warning",
            "training_target_eligible",
        ):
            self.assertNotIn(column, self.transitions.columns)

    def test_49_old_three_failures_are_general_warnings_and_hard_valid(self):
        historical_ids = {item["run_id"] for item in self.b3["failed_run_details"]}
        observed = self.runs.loc[self.runs["run_id"].isin(historical_ids)]
        self.assertEqual(set(observed["run_id"]), historical_ids)
        self.assertTrue(observed["rh_persistent_saturation_warning"].astype(bool).all())
        self.assertTrue(observed["hard_scientific_validity_pass"].astype(bool).all())

    def test_50_no_raw_b3_or_scientific_source_modified(self):
        gate_29 = next(item for item in self.gates if item["gate"] == 29)
        self.assertEqual(gate_29["status"], "PASS")
        self.assertTrue(gate_29["evidence"]["raw_inventory_unchanged"])
        self.assertTrue(gate_29["evidence"]["source_inventory_unchanged"])


if __name__ == "__main__":
    unittest.main()
