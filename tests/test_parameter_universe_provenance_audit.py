"""Focused safeguards for Milestone 07C-B1."""

from __future__ import annotations

import ast
import json
import math
from pathlib import Path
import unittest

import parameter_universe_provenance_audit as audit


ROOT = Path(__file__).resolve().parents[1]


class ParameterUniverseProvenanceAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.persisted = json.loads(audit.AUDIT_PATH.read_text(encoding="utf-8"))
        cls.membership = json.loads(audit.MEMBERSHIP_PATH.read_text(encoding="utf-8"))
        cls.approved_rows = audit.validate_parameter_records(
            audit.read_csv(audit.V2_MANIFEST_PATH), expected_count=24
        )

    def test_01_audit_does_not_load_heldout_trajectory(self) -> None:
        self.assertFalse(self.persisted["heldout_loaded"])
        self.assertFalse(self.persisted["heldout_trajectory_loaded"])
        self.assertFalse(self.membership["heldout_loaded"])
        self.assertFalse(self.membership["heldout_trajectory_loaded"])

    def test_02_audit_does_not_use_2025(self) -> None:
        self.assertFalse(self.persisted["year_2025_used"])
        self.assertFalse(self.membership["year_2025_used"])

    def test_03_audit_does_not_import_or_call_simulator(self) -> None:
        source = (ROOT / "parameter_universe_provenance_audit.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        imports: list[str] = []
        calls: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imports.append(node.module or "")
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    calls.append(node.func.id)
                elif isinstance(node.func, ast.Attribute):
                    calls.append(node.func.attr)
        self.assertFalse(any(name.startswith("physics") for name in imports))
        self.assertNotIn("run_simulation", calls)
        self.assertNotIn("run_candidate", calls)
        self.assertFalse(self.persisted["simulation_executed"])

    def test_04_active_dataset_is_unchanged(self) -> None:
        immutability = self.persisted["immutability"]
        self.assertTrue(immutability["active_dataset_unchanged"])
        self.assertEqual(
            immutability["simulation_output_inventory_before"],
            immutability["simulation_output_inventory_after"],
        )

    def test_05_historical_yaml_checkpoint_has_authorized_activation(self) -> None:
        historical = audit.selection_audit.verify_frozen_hashes()
        self.assertEqual(
            historical["targeted_intervention_v2.yaml"],
            audit.EXPECTED_ACTIVE_CONFIG_HASH,
        )
        activation = audit.read_json(audit.selection_audit.MEMBERSHIP_ACTIVATION_PATH)
        self.assertEqual(
            audit.sha256_file(audit.ACTIVE_CONFIG_PATH),
            activation["new_config_sha256"],
        )
        self.assertEqual(activation["old_config_sha256"], audit.EXPECTED_ACTIVE_CONFIG_HASH)
        self.assertTrue(self.persisted["immutability"]["active_yaml_unchanged"])
        self.assertFalse(self.membership["active_generation_yaml_modified"])

    def test_06_parameter_counts_are_24_20_4(self) -> None:
        self.assertEqual(
            (
                self.persisted["approved_parameter_count"],
                self.persisted["development_count"],
                self.persisted["heldout_count"],
            ),
            (24, 20, 4),
        )

    def test_07_all_approved_parameter_vectors_are_finite(self) -> None:
        for row in self.approved_rows:
            for column in audit.PARAMETER_COLUMNS:
                self.assertTrue(math.isfinite(float(row[column])))

    def test_08_all_approved_parameter_vectors_are_inside_bounds(self) -> None:
        for row in self.approved_rows:
            for column in audit.PARAMETER_COLUMNS:
                lower, upper = audit.BOUNDS[column]
                self.assertLessEqual(lower, float(row[column]))
                self.assertLessEqual(float(row[column]), upper)

    def test_09_no_duplicate_approved_ids_or_vectors(self) -> None:
        identifiers = [str(row["parameter_set_id"]) for row in self.approved_rows]
        vectors = [
            tuple(float(row[column]) for column in audit.PARAMETER_COLUMNS)
            for row in self.approved_rows
        ]
        self.assertEqual(len(set(identifiers)), 24)
        self.assertEqual(len(set(vectors)), 24)

    def test_10_lineage_classification_exists(self) -> None:
        lineage = self.persisted["generation_lineage"]
        self.assertGreaterEqual(len(lineage), 8)
        self.assertTrue(all(item["classification"] for item in lineage))
        self.assertIn("OUTCOME_DEPENDENT", {item["classification"] for item in lineage})

    def test_11_replacement_process_classification_exists(self) -> None:
        replacement = self.persisted["replacement_process"]
        self.assertEqual(replacement["classification"], "OUTCOME_DEPENDENT")
        self.assertEqual(replacement["candidate_attempts"], 29)
        self.assertTrue(replacement["generate_until_seasonal_preflight_pass"])
        self.assertTrue(replacement["candidate_rejection_evidence_complete"])

    def test_12_joint_rule_classification_exists(self) -> None:
        rules = self.persisted["joint_rule_classification"]
        self.assertEqual(len(rules), 5)
        by_id = {item["constraint_id"]: item["classification"] for item in rules}
        self.assertEqual(by_id["couple_et_coefficients"], "PHYSICS_MOTIVATED")
        self.assertEqual(by_id["reject_low_cd_high_et_wedge"], "OUTCOME_SHAPED")
        self.assertEqual(by_id["post_sample_physics_gate"], "MIXED")

    def test_13_parameter_space_coverage_uses_no_rh_values(self) -> None:
        coverage = self.persisted["parameter_only_coverage"]
        self.assertEqual(coverage["coverage_input_columns"], list(audit.PARAMETER_COLUMNS))
        self.assertEqual(coverage["outcome_fields_used"], [])
        self.assertNotIn("RH", json.dumps(coverage))

    def test_14_independent_eight_approval_uses_locked_parameter_only_artifact(self) -> None:
        locked = audit.read_json(audit.SELECTION_CANDIDATE_PATH)
        self.assertEqual(
            self.persisted["approved_scenario_ids"], locked["selected_ids_order"]
        )
        self.assertIn("PARAMETER_ONLY", self.membership["membership_source"])
        self.assertNotIn("physics", self.membership["membership_source"].lower())
        self.assertNotIn("rh", self.membership["membership_source"].lower())

    def test_15_selected_eight_exactly_match_locked_07c_a_artifact(self) -> None:
        expected = [
            "pa1_v2_replacement_002",
            "pa1_v2_replacement_005",
            "pa1_full_004",
            "pa1_full_002",
            "pa1_full_003",
            "pa1_full_018",
            "pa1_full_005",
            "pa1_full_021",
        ]
        self.assertEqual(self.persisted["approved_scenario_ids"], expected)
        self.assertEqual(self.membership["approved_scenario_ids"], expected)

    def test_16_selector_hash_exactly_matches_locked_rule(self) -> None:
        self.assertEqual(audit.sha256_file(audit.selection_audit.RULE_PATH), audit.EXPECTED_RULE_HASH)
        self.assertEqual(self.persisted["scenario_selection_rule_hash"], audit.EXPECTED_RULE_HASH)
        self.assertEqual(self.membership["rule_hash"], audit.EXPECTED_RULE_HASH)

    def test_17_split_exactly_matches_07c_a_proposal_under_u1(self) -> None:
        self.assertEqual(self.persisted["case"], "U1_ACCEPT_WITH_LIMITATION")
        expected_train = [
            "pa1_full_002",
            "pa1_full_004",
            "pa1_full_018",
            "pa1_full_021",
        ]
        expected_validation = [
            "pa1_full_003",
            "pa1_full_005",
            "pa1_v2_replacement_002",
            "pa1_v2_replacement_005",
        ]
        self.assertEqual(self.membership["train_ids"], expected_train)
        self.assertEqual(self.membership["validation_ids"], expected_validation)

    def test_18_fan_blocker_is_untouched(self) -> None:
        blocker = self.persisted["fan_support_blocker"]
        self.assertTrue(self.persisted["fan_support_blocker_untouched"])
        self.assertEqual((blocker["observed"], blocker["required"]), (85, 96))
        self.assertEqual(blocker["scope"], "OLD_SCENARIO_MEMBERSHIP_EVIDENCE_ONLY")

    def test_19_no_release_created(self) -> None:
        self.assertFalse(self.persisted["ready_release"])
        self.assertTrue(self.persisted["immutability"]["no_release_artifact_generated"])
        self.assertFalse(audit.RELEASE_PATH.exists())

    def test_20_dataset_status_cannot_become_ready(self) -> None:
        self.assertEqual(
            self.persisted["dataset_status_recommendation"], "MORE_TARGETED_DATA_REQUIRED"
        )
        self.assertNotEqual(
            self.persisted["dataset_status_recommendation"],
            "READY_FOR_ACTION_CONDITIONED_MODELING",
        )
        self.assertFalse(self.membership["ready_release"])

    def test_21_markdown_and_json_conclusions_match(self) -> None:
        markdown = (ROOT / "PARAMETER_UNIVERSE_PROVENANCE_AUDIT.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("DECISION = U1_ACCEPT_WITH_LIMITATION", markdown)
        self.assertIn("LEGACY_APPROVED_DESIGN_UNIVERSE = ACCEPTED", markdown)
        self.assertIn("INDEPENDENT_8_APPROVED = true", markdown)
        self.assertIn("TARGETED_V2_DATASET_STATUS = MORE_TARGETED_DATA_REQUIRED", markdown)
        self.assertEqual(self.persisted["case"], "U1_ACCEPT_WITH_LIMITATION")
        self.assertTrue(self.persisted["legacy_design_universe_accepted"])

    def test_22_immutable_canonical_v1_m07_hashes_are_unchanged(self) -> None:
        immutable = self.persisted["immutability"]["immutable_history"]
        self.assertTrue(immutable["all_match"])
        self.assertTrue(immutable["canonical_v2_unchanged"])
        self.assertTrue(immutable["targeted_v1_unchanged"])
        self.assertTrue(immutable["m07_v1_unchanged"])

    def test_23_audit_records_no_generation_or_training(self) -> None:
        self.assertFalse(self.persisted["pilot_executed"])
        self.assertFalse(self.persisted["full_generation_executed"])
        self.assertFalse(self.persisted["dataset_generated"])
        self.assertFalse(self.persisted["model_training_executed"])
        self.assertFalse(self.persisted["sensor_noise_added"])

    def test_24_independent_eight_coverage_matches_locked_07c_a(self) -> None:
        locked = audit.read_json(audit.SELECTION_AUDIT_PATH)
        observed = self.persisted["parameter_only_coverage"][
            "independent_8_over_development_20"
        ]["empirical_coverage_over_development_20"]["coverage_radius"]
        expected = locked["coverage_metrics_independent"]["coverage_radius"]
        self.assertAlmostEqual(observed, expected, places=12)

    def test_25_recomputed_audit_matches_persisted_decision(self) -> None:
        recomputed, membership = audit.build_audit()
        fields = (
            "approved_parameter_count",
            "development_count",
            "heldout_count",
            "case",
            "upstream_parameter_universe_status",
            "independent_8_approved",
            "approved_scenario_ids",
            "train_ids",
            "validation_ids",
            "scenario_selection_rule_hash",
            "dataset_status_recommendation",
        )
        for field in fields:
            self.assertEqual(recomputed[field], self.persisted[field], field)
        self.assertEqual(membership, self.membership)


if __name__ == "__main__":
    unittest.main()
