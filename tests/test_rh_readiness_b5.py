"""Focused tests for the read-only Milestone 07C-B5 decision."""

from __future__ import annotations

import hashlib
import json
import math
import re
import unittest
from pathlib import Path

import pandas as pd
import yaml

import audit_rh_readiness_b5 as b5


ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / "artifacts/targeted_intervention_v2/b5_rh_semantics_decision"
DECISION_PATH = ARTIFACT / "rh_readiness_model_adequacy_decision.json"
EVIDENCE_PATH = ARTIFACT / "input_evidence_manifest.json"
REPORT_PATH = ROOT / "RH_READINESS_AND_MODEL_ADEQUACY_DECISION.md"
FRAMEWORK_PATH = ROOT / "RH_READINESS_DECISION_FRAMEWORK_V2.md"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def numeric_values(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from numeric_values(item)
    elif isinstance(value, list):
        for item in value:
            yield from numeric_values(item)
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        yield float(value)


class RhReadinessB5Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.decision = json.loads(DECISION_PATH.read_text(encoding="utf-8"))
        cls.evidence = json.loads(EVIDENCE_PATH.read_text(encoding="utf-8"))
        cls.report = REPORT_PATH.read_text(encoding="utf-8")
        cls.framework = FRAMEWORK_PATH.read_text(encoding="utf-8")
        cls.config = yaml.safe_load((ROOT / "targeted_intervention_v2.yaml").read_text(encoding="utf-8"))
        cls.saturated = pd.read_csv(ARTIFACT / "target_saturation_analysis.csv")
        cls.horizons = pd.read_csv(ARTIFACT / "affected_horizon_origins.csv")

    def test_01_b4_root_cause_artifact_hash_matches(self):
        record = self.evidence["b4_root_cause_artifact"]
        self.assertEqual(sha256(ROOT / record["path"]), record["sha256"])

    def test_02_b3_final_audit_hash_matches(self):
        record = self.evidence["b3_final_readiness_artifact"]
        self.assertEqual(sha256(ROOT / record["path"]), record["sha256"])

    def test_03_rh_guard_remains_point_zero_five(self):
        self.assertEqual(self.decision["rh_guard_value"], 0.05)
        self.assertEqual(self.config["physics_guards"]["maximum_rh_saturation_fraction"], 0.05)

    def test_04_pump_schedules_unchanged(self):
        schedules = {name: self.config["schedules"][name] for name in ("pump_low", "pump_high")}
        self.assertTrue(self.evidence["pump_schedules"]["unchanged"])
        self.assertEqual(b5.canonical_hash(schedules), self.evidence["pump_schedules"]["canonical_sha256"])

    def test_05_physics_sources_unchanged(self):
        self.assertTrue(self.evidence["physics_all_sources_match_b3_freeze"])
        for name, digest in self.evidence["humidity_condensation_physics_sha256"].items():
            self.assertEqual(sha256(ROOT / name), digest)

    def test_06_active_yaml_unchanged(self):
        record = self.evidence["config"]
        self.assertTrue(record["unchanged"])
        self.assertEqual(record["sha256"], record["b3_locked_sha256"])

    def test_07_membership_unchanged(self):
        record = self.evidence["membership"]
        self.assertTrue(record["unchanged"])
        self.assertEqual(record["sha256"], record["b3_locked_sha256"])

    def test_08_no_simulator_invocation(self):
        source = (ROOT / "audit_rh_readiness_b5.py").read_text(encoding="utf-8")
        self.assertNotIn("from physics", source)
        self.assertNotIn("import physics", source)
        self.assertNotIn("run_simulation(", source)
        self.assertFalse(self.decision["simulation_executed"])

    def test_09_no_dataset_regeneration(self):
        self.assertFalse(self.decision["b3_rerun_executed"])
        self.assertFalse(self.decision["dataset_modified"])

    def test_10_no_heldout_trajectory(self):
        self.assertFalse(self.decision["heldout_loaded"])
        self.assertFalse(self.evidence["heldout_loaded"])

    def test_11_no_2025(self):
        self.assertFalse(self.decision["year_2025_used"])
        self.assertFalse(self.evidence["year_2025_used"])
        self.assertFalse(self.saturated["timestamp_end"].astype(str).str.startswith("2025").any())

    def test_12_framework_precedes_decision_artifact(self):
        framework = self.decision["decision_framework"]
        self.assertTrue(framework["committed_before_evidence_classification"])
        self.assertFalse(framework["modified_after_evidence_classification"])
        self.assertEqual(framework["commit"], b5.FRAMEWORK_COMMIT)

    def test_13_framework_hash_is_recorded_and_exact(self):
        digest = sha256(FRAMEWORK_PATH)
        self.assertEqual(self.decision["decision_framework"]["hash"], digest)
        self.assertEqual(self.evidence["decision_framework"]["sha256"], digest)

    def test_14_no_new_numeric_rh_threshold(self):
        self.assertFalse(self.decision["decision_framework"]["new_numeric_rh_threshold_defined"])
        self.assertIsNone(re.search(r"\b(?:10|15|20)%\b", self.framework))

    def test_15_no_scenario_specific_acceptance_rule(self):
        self.assertIn("Framework cấm filter", self.framework)
        self.assertFalse(self.decision["action_state_domain_interaction"]["scenario_specific_rule_allowed"])
        self.assertIn(
            "SCENARIO_SPECIFIC_PUMP_RESTRICTION",
            self.decision["rejected_options"],
        )

    def test_16_numerical_validity_criterion_is_explicit(self):
        self.assertIn("NUMERICAL_VALIDITY", self.decision["criteria"])
        self.assertIn("NaN/Inf", self.framework)

    def test_17_simulator_adequacy_criterion_is_explicit(self):
        self.assertIn("NEAR_SATURATION_MODEL_FIDELITY", self.decision["criteria"])
        self.assertIn("SIMULATOR_MODEL_ADEQUACY", self.framework)

    def test_18_dataset_usability_criterion_is_explicit(self):
        self.assertIn("SHORT_HORIZON_TARGET_USABILITY", self.decision["criteria"])
        self.assertIn("DATASET_TRAINING_USABILITY", self.framework)

    def test_19_target_degeneracy_recomputes_from_b3(self):
        _b4, _b3, _runs, pairs = b5.assert_checkpoint()
        recomputed, _rows, _horizons = b5.target_saturation_analysis(pairs)
        self.assertEqual(recomputed["target_degeneracy_risk"], self.decision["target_degeneracy_risk"])
        self.assertEqual(recomputed["target_saturation_information_loss"], self.decision["target_saturation_information_loss"])

    def test_20_affected_rows_are_recomputed(self):
        transitions = pd.read_csv(ROOT / "outputs/targeted_intervention_v2/b3_full_candidate/all_transitions.csv")
        scored = transitions.loc[transitions.is_scored.astype(int) == 1]
        count = int((scored.air_humidity_end.astype(float) >= 100 - b5.SATURATION_EPSILON).sum())
        self.assertEqual(count, 23)
        self.assertEqual(count, self.decision["affected_scored_rows"])

    def test_21_plus_1_and_plus_3_impact_is_exact(self):
        impact = self.decision["short_horizon_target_usability"]
        self.assertEqual(impact["plus_1h"]["affected_origins"], 23)
        self.assertEqual(impact["plus_3h_endpoint"]["affected_origins"], 23)
        self.assertEqual(impact["plus_3h_potential_window"]["affected_origins"], 45)
        self.assertEqual(impact["plus_1h"]["total_eligible_origins"], 7728)

    def test_22_multivariate_target_analysis_is_finite(self):
        analysis = self.decision["multivariate_target_usability"]
        self.assertTrue(analysis["all_other_dimensions_finite"])
        self.assertTrue(all(math.isfinite(value) for value in numeric_values(analysis)))

    def test_23_pump_identifiability_remains_separate(self):
        status = self.decision["pump_identifiability_status"]
        self.assertEqual(status["classification"], "ADEQUATE_WITH_LIMITATION")
        self.assertFalse(status["direct_contradiction_with_target_usability_found"])

    def test_24_84_is_not_automatically_a_blocker(self):
        status = self.decision["pump_identifiability_status"]
        self.assertEqual(status["matched_support"], {"TRAIN": 84, "VALIDATION": 84})
        self.assertFalse(status["converted_to_new_blocker"])

    def test_25_decision_is_exactly_one_valid_d_class(self):
        self.assertIn(self.decision["primary_decision"], b5.VALID_DECISIONS)
        self.assertEqual(self.decision["primary_decision"], "D2_RECLASSIFY_GUARD_AS_DOMAIN_WARNING")

    def test_26_remediation_authorization_is_valid(self):
        authorization = self.decision["remediation_authorization"]
        self.assertIn(authorization, b5.VALID_AUTHORIZATIONS)
        self.assertEqual(authorization, "RH_READINESS_SEMANTICS_REDESIGN")

    def test_27_dataset_cannot_become_ready_in_b5(self):
        self.assertEqual(self.decision["dataset_status"], "REVIEW_REQUIRED")
        self.assertFalse(self.decision["ready_release"])

    def test_28_no_release_generated(self):
        self.assertFalse((ROOT / "dataset_release/targeted_intervention_v2").exists())
        self.assertFalse(self.decision["ready_release"])

    def test_29_json_and_markdown_conclusions_match(self):
        self.assertIn(self.decision["primary_decision"], self.report)
        self.assertIn(self.decision["remediation_authorization"], self.report)
        self.assertIn(self.decision["target_degeneracy_risk"], self.report)
        self.assertIn("REVIEW_REQUIRED", self.report)

    def test_30_no_scientific_code_or_config_modification(self):
        self.assertFalse(self.decision["physics_modified"])
        self.assertFalse(self.decision["rh_guard_modified"])
        self.assertFalse(self.decision["action_design_modified"])
        self.assertFalse(self.decision["active_yaml_modified"])
        self.assertFalse(self.decision["membership_modified"])

    def test_31_scope_counts_are_exact(self):
        self.assertEqual(
            (
                self.decision["total_scored_rows"],
                self.decision["affected_scored_rows"],
                self.decision["affected_runs"],
                self.decision["affected_pairs"],
                self.decision["affected_scenarios"],
                self.decision["affected_windows"],
            ),
            (8064, 23, 8, 8, 4, 3),
        )

    def test_32_target_information_loss_is_true(self):
        self.assertTrue(self.decision["target_saturation_information_loss"])
        self.assertEqual(self.decision["target_degeneracy_risk"], "MEDIUM")

    def test_33_vapor_and_condensation_vary_at_same_rh(self):
        latent = self.decision["target_saturation_analysis"]["latent_state_at_saturated_target"]
        self.assertEqual(latent["vapor_density_kg_m3"]["unique_value_count"], 23)
        self.assertEqual(latent["condensation_rate_kg_s"]["unique_value_count"], 23)
        self.assertTrue(latent["same_rh_has_latent_variation"])

    def test_34_condensation_model_is_adequate_with_limitation(self):
        adequacy = self.decision["condensation_model_adequacy"]
        self.assertEqual(adequacy["classification"], "ADEQUATE_WITH_LIMITATION")
        self.assertFalse(adequacy["same_step_latent_heat_feedback"])
        self.assertFalse(adequacy["cover_surface_temperature"])
        self.assertFalse(adequacy["explicit_mass_transfer_coefficient"])

    def test_35_rh_guard_role_decisions_are_exact(self):
        roles = self.decision["rh_guard_role_matrix"]
        self.assertEqual(roles["NUMERICAL_PATHOLOGY_GUARD"]["decision"], "NO")
        self.assertEqual(roles["SIMULATOR_DOMAIN_WARNING"]["decision"], "YES")
        self.assertEqual(roles["DATASET_READINESS_EXCLUSION"]["decision"], "NOT_JUSTIFIED")

    def test_36_whole_vector_is_not_declared_invalid(self):
        target = self.decision["multivariate_target_usability"]
        self.assertFalse(target["whole_target_vector_invalid"])
        self.assertEqual(target["classification"], "HUMIDITY_DIMENSION_LIMITED")

    def test_37_action_is_not_declared_hardware_invalid(self):
        action = self.decision["action_envelope_validity"]
        self.assertFalse(action["independent_evidence_outside_hardware_operational_envelope"])
        self.assertFalse(action["action_itself_invalid"])

    def test_38_saturated_target_table_has_23_rows(self):
        self.assertEqual(len(self.saturated), 23)
        self.assertTrue((self.saturated.air_humidity_end.astype(float) >= 100 - b5.SATURATION_EPSILON).all())

    def test_39_affected_horizon_table_has_45_unique_origins(self):
        self.assertEqual(len(self.horizons), 45)
        self.assertFalse(self.horizons.duplicated(["run_id", "forecast_origin"]).any())

    def test_40_external_evidence_does_not_transfer_coefficients(self):
        evidence = self.decision["external_evidence"]
        self.assertTrue(evidence["used"])
        self.assertEqual(evidence["role"], "INTERPRETATION_ONLY_NO_COEFFICIENT_TRANSFER")


if __name__ == "__main__":
    unittest.main()
