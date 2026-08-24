"""Focused invariants for the Milestone 07C-A scenario audit."""

from __future__ import annotations

import ast
import hashlib
import json
import math
from pathlib import Path
import unittest

import scenario_selection_independence_audit as audit


ROOT = Path(__file__).resolve().parents[1]
AUDIT_PATH = (
    ROOT
    / "artifacts"
    / "targeted_intervention_v2"
    / "scenario_selection_independence_audit.json"
)
CANDIDATE_PATH = (
    ROOT
    / "artifacts"
    / "targeted_intervention_v2"
    / "scenario_selection_candidate_v2.json"
)


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ScenarioSelectionIndependenceAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.persisted = json.loads(AUDIT_PATH.read_text(encoding="utf-8"))
        cls.candidate = json.loads(CANDIDATE_PATH.read_text(encoding="utf-8"))
        cls.universe = audit.load_candidate_universe()
        cls.recomputed, cls.recomputed_candidate = audit.build_audit()

    def test_01_heldout_ids_not_in_candidate_universe(self) -> None:
        candidate_ids = {row["parameter_set_id"] for row in self.universe["candidates"]}
        self.assertTrue(candidate_ids.isdisjoint(self.universe["heldout_ids"]))

    def test_02_heldout_data_not_loaded(self) -> None:
        self.assertFalse(self.persisted["heldout_loaded"])
        self.assertFalse(self.persisted["heldout_csv_loaded"])
        self.assertFalse(self.persisted["heldout_parameter_values_loaded"])
        self.assertFalse(self.persisted["heldout_paths_resolved"])

    def test_03_year_2025_not_used(self) -> None:
        self.assertFalse(self.persisted["year_2025_used"])

    def test_04_selector_uses_only_approved_parameter_columns(self) -> None:
        self.assertEqual(
            set(self.persisted["selector_input_columns"]),
            {"parameter_set_id", *audit.PARAMETER_COLUMNS},
        )
        self.assertTrue(
            all(set(record) == set(audit.SELECTOR_INPUT_COLUMNS) for record in self.universe["candidates"])
        )

    def _record_with_extra(self, field: str, value: object) -> dict[str, object]:
        record = dict(self.universe["candidates"][0])
        record[field] = value
        return record

    def test_05_selector_rejects_rh_fields(self) -> None:
        with self.assertRaises(audit.ScenarioSelectionAuditError):
            audit.select_independent_scenarios(
                [self._record_with_extra("air_humidity", 50.0), *self.universe["candidates"][1:]]
            )

    def test_06_selector_rejects_physics_pass_fail(self) -> None:
        with self.assertRaises(audit.ScenarioSelectionAuditError):
            audit.select_independent_scenarios(
                [self._record_with_extra("physics_status", "PASS"), *self.universe["candidates"][1:]]
            )

    def test_07_selector_rejects_intervention_response(self) -> None:
        with self.assertRaises(audit.ScenarioSelectionAuditError):
            audit.select_independent_scenarios(
                [self._record_with_extra("intervention_response", 0.0), *self.universe["candidates"][1:]]
            )

    def test_08_normalization_is_deterministic(self) -> None:
        first = audit.normalize_candidates(self.universe["candidates"])
        second = audit.normalize_candidates(list(reversed(self.universe["candidates"])))
        self.assertEqual(first, second)

    def _synthetic_tie_records(self) -> list[dict[str, float | str]]:
        normalized = {
            "scenario_a": (0.5, 0.5, 0.5, 0.5, 0.5),
            "scenario_b": (0.0, 0.5, 0.5, 0.5, 0.5),
            "scenario_c": (1.0, 0.5, 0.5, 0.5, 0.5),
            "scenario_d": (0.5, 0.4, 0.5, 0.5, 0.5),
            "scenario_e": (0.5, 0.6, 0.5, 0.5, 0.5),
            "scenario_f": (0.5, 0.5, 0.4, 0.5, 0.5),
            "scenario_g": (0.5, 0.5, 0.6, 0.5, 0.5),
            "scenario_h": (0.5, 0.5, 0.5, 0.4, 0.5),
        }
        records: list[dict[str, float | str]] = []
        for identifier, vector in normalized.items():
            row: dict[str, float | str] = {"parameter_set_id": identifier}
            for column, coordinate in zip(audit.PARAMETER_COLUMNS, vector, strict=True):
                lower, upper = audit.BOUNDS[column]
                row[column] = lower + coordinate * (upper - lower)
            records.append(row)
        return records

    def test_09_first_point_selection_is_deterministic(self) -> None:
        result = audit.select_independent_scenarios(self._synthetic_tie_records())
        self.assertEqual(result[0], "scenario_a")

    def test_10_farthest_point_iterations_are_deterministic(self) -> None:
        records = self.universe["candidates"]
        self.assertEqual(
            audit.select_independent_scenarios(records),
            audit.select_independent_scenarios(list(reversed(records))),
        )

    def test_11_tie_break_is_ascending_id(self) -> None:
        result = audit.select_independent_scenarios(self._synthetic_tie_records())
        self.assertEqual(result[:2], ["scenario_a", "scenario_b"])

    def test_12_k_is_exactly_eight(self) -> None:
        self.assertEqual(audit.K, 8)
        with self.assertRaises(audit.ScenarioSelectionAuditError):
            audit.select_independent_scenarios(self.universe["candidates"], k=7)

    def test_13_no_duplicate_selected_ids(self) -> None:
        selected = self.persisted["selected_ids_independent"]
        self.assertEqual(len(selected), len(set(selected)))

    def test_14_selected_ids_subset_of_development(self) -> None:
        self.assertTrue(
            set(self.persisted["selected_ids_independent"])
            <= set(self.universe["development_ids"])
        )

    def test_15_coverage_calculations_are_finite(self) -> None:
        def walk(value: object) -> None:
            if isinstance(value, dict):
                for item in value.values():
                    walk(item)
            elif isinstance(value, list):
                for item in value:
                    walk(item)
            elif isinstance(value, (int, float)) and not isinstance(value, bool):
                self.assertTrue(math.isfinite(float(value)))

        walk(self.persisted["coverage_metrics_current"])
        walk(self.persisted["coverage_metrics_independent"])

    def test_16_current_set_comparison_is_exact(self) -> None:
        observed = set(self.persisted["selected_ids_independent"]) == set(
            self.persisted["current_selected_ids"]
        )
        self.assertEqual(observed, self.persisted["exact_membership_match"])
        self.assertFalse(observed)

    def test_17_split_comparison_is_exact_and_not_applicable(self) -> None:
        self.assertFalse(self.persisted["split_match_applicable"])
        self.assertFalse(self.persisted["split_match"])
        self.assertEqual(self.persisted["split_match_label"], "NOT_APPLICABLE")

    def test_18_fan_blocker_is_unchanged(self) -> None:
        blocker = self.persisted["fan_support_blocker"]
        self.assertTrue(self.persisted["fan_support_blocker_untouched"])
        self.assertEqual((blocker["observed"], blocker["required"]), (85, 96))

    def test_19_historical_yaml_checkpoint_has_authorized_activation(self) -> None:
        path = ROOT / "targeted_intervention_v2.yaml"
        activation = audit.read_json(audit.MEMBERSHIP_ACTIVATION_PATH)
        self.assertEqual(activation["old_config_sha256"], audit.FROZEN_HASHES[path.name])
        self.assertEqual(file_hash(path), activation["new_config_sha256"])
        self.assertTrue(activation["legacy_full_artifacts_unchanged"])

    def test_20_no_simulation_artifact_generated(self) -> None:
        immutability = self.persisted["immutability"]
        self.assertFalse(self.persisted["simulation_executed"])
        self.assertTrue(immutability["no_simulation_artifact_generated"])
        self.assertEqual(
            immutability["simulation_output_inventory_before"],
            immutability["simulation_output_inventory_after"],
        )

    def test_21_no_release_artifact_generated(self) -> None:
        immutability = self.persisted["immutability"]
        self.assertFalse(self.persisted["ready_release"])
        self.assertTrue(immutability["no_release_artifact_generated"])
        self.assertEqual(
            immutability["release_inventory_before"],
            immutability["release_inventory_after"],
        )

    def test_22_immutable_canonical_v1_m07_hashes_unchanged(self) -> None:
        history = self.persisted["immutability"]["immutable_history"]
        self.assertTrue(history["all_match"])
        self.assertTrue(history["canonical_v2_unchanged"])
        self.assertTrue(history["targeted_v1_unchanged"])
        self.assertTrue(history["m07_v1_unchanged"])

    def test_23_audit_json_matches_markdown_conclusion(self) -> None:
        markdown = (ROOT / "SCENARIO_SELECTION_INDEPENDENCE_AUDIT.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("EXACT_MEMBERSHIP_MATCH = NO", markdown)
        self.assertIn("CURRENT_SCENARIO_SET_INDEPENDENTLY_REQUALIFIED = false", markdown)
        self.assertIn("SCENARIO_RESELECTION_REQUIRED = true", markdown)
        self.assertFalse(self.persisted["exact_membership_match"])
        self.assertFalse(self.persisted["current_set_independently_requalified"])
        self.assertTrue(self.persisted["scenario_reselection_required"])

    def test_24_dataset_status_never_becomes_ready(self) -> None:
        self.assertEqual(self.persisted["dataset_status_recommendation"], "REVIEW_REQUIRED")
        self.assertNotEqual(
            self.persisted["dataset_status_recommendation"],
            "READY_FOR_ACTION_CONDITIONED_MODELING",
        )

    def test_25_rule_hash_was_locked_before_selection(self) -> None:
        self.assertEqual(file_hash(audit.RULE_PATH), self.persisted["predeclared_rule_sha256"])
        self.assertEqual(
            self.persisted["predeclared_rule_commit"],
            "b053756fd066126f576eb21aff8ecdddb4843fed",
        )

    def test_26_parameter_bounds_match_predeclared_joint_space(self) -> None:
        audit.validate_predeclared_bounds()

    def test_27_preflight_impact_is_three_rh_only_exclusions(self) -> None:
        preflight = self.persisted["seasonal_preflight_definition"]
        self.assertEqual((preflight["development_before_preflight"], preflight["development_after_preflight"]), (20, 17))
        self.assertEqual(preflight["exclusion_reason_counts"]["RH_GUARD"], 3)
        self.assertEqual(
            set(preflight["excluded_ids"]),
            {"pa1_full_002", "pa1_full_003", "pa1_full_004"},
        )

    def test_28_candidate_manifest_is_proposal_only(self) -> None:
        self.assertEqual(self.candidate["case"], "CASE_C")
        self.assertEqual(self.candidate["status"], "PROPOSAL_ONLY_NOT_ACTIVE")
        self.assertFalse(self.candidate["active_targeted_intervention_v2_yaml_modified"])
        self.assertFalse(self.candidate["dataset_regeneration_executed"])

    def test_29_audit_source_has_no_simulator_import(self) -> None:
        source = (ROOT / "scenario_selection_independence_audit.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        imports = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imports.append(node.module or "")
        self.assertFalse(any(name.startswith("physics") for name in imports))
        self.assertNotIn("targeted_intervention_generation_v2", imports)

    def test_30_recomputed_audit_matches_persisted_conclusion(self) -> None:
        fields = (
            "selected_ids_independent_order",
            "exact_membership_match",
            "split_match_label",
            "current_set_independently_requalified",
            "scenario_reselection_required",
            "dataset_status_recommendation",
        )
        for field in fields:
            self.assertEqual(self.recomputed[field], self.persisted[field])
        self.assertEqual(self.recomputed_candidate, self.candidate)


if __name__ == "__main__":
    unittest.main()
