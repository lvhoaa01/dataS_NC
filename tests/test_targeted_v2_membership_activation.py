from __future__ import annotations

import json
from pathlib import Path
import unittest

import yaml

from activate_targeted_v2_membership import (
    EXPECTED_PARAMETER_MANIFEST_HASH,
    EXPECTED_PRECHANGE_CONFIG_HASH,
    EXPECTED_RULE_HASH,
    expanded_content_inventory,
    load_membership,
    sha256_file,
)


ROOT = Path(__file__).resolve().parents[1]
ARTIFACT_ROOT = ROOT / "artifacts" / "targeted_intervention_v2"


class TargetedV2MembershipActivationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.membership = load_membership()
        cls.config = yaml.safe_load(
            (ROOT / "targeted_intervention_v2.yaml").read_text(encoding="utf-8")
        )
        cls.snapshot = json.loads(
            (ARTIFACT_ROOT / "membership_activation_prechange_snapshot.json").read_text(
                encoding="utf-8"
            )
        )
        cls.activation = json.loads(
            (ARTIFACT_ROOT / "membership_activation_v2.json").read_text(
                encoding="utf-8"
            )
        )

    def test_rule_hash_is_locked(self) -> None:
        self.assertEqual(self.membership["rule_hash"], EXPECTED_RULE_HASH)
        self.assertEqual(sha256_file(ROOT / "SCENARIO_SELECTION_RULE_V2.md"), EXPECTED_RULE_HASH)

    def test_parameter_manifest_hash_is_locked(self) -> None:
        self.assertEqual(
            sha256_file(ROOT / "final_approved_parameter_sets_v2.csv"),
            EXPECTED_PARAMETER_MANIFEST_HASH,
        )

    def test_prechange_config_hash_is_locked(self) -> None:
        self.assertEqual(
            self.snapshot["active_yaml"]["sha256"], EXPECTED_PRECHANGE_CONFIG_HASH
        )

    def test_activation_old_hash_matches_snapshot(self) -> None:
        self.assertEqual(
            self.activation["old_config_sha256"],
            self.snapshot["active_yaml"]["sha256"],
        )

    def test_activation_new_hash_matches_active_yaml(self) -> None:
        self.assertEqual(
            self.activation["new_config_sha256"],
            sha256_file(ROOT / "targeted_intervention_v2.yaml"),
        )

    def test_exact_train_membership(self) -> None:
        self.assertEqual(
            self.config["active_scenario_membership"]["scenario_ids_by_split"]["TRAIN"],
            self.membership["train_ids"],
        )

    def test_exact_validation_membership(self) -> None:
        self.assertEqual(
            self.config["active_scenario_membership"]["scenario_ids_by_split"]["VALIDATION"],
            self.membership["validation_ids"],
        )

    def test_splits_are_disjoint(self) -> None:
        self.assertFalse(set(self.membership["train_ids"]) & set(self.membership["validation_ids"]))

    def test_no_duplicate_approved_ids(self) -> None:
        values = self.membership["approved_scenario_ids"]
        self.assertEqual(len(values), len(set(values)))
        self.assertEqual(len(values), 8)

    def test_heldout_ids_are_excluded(self) -> None:
        self.assertTrue(
            set(self.membership["approved_scenario_ids"]).isdisjoint(
                self.membership["heldout_ids"]
            )
        )

    def test_historical_bias_remains_high(self) -> None:
        self.assertEqual(
            self.config["historical_seasonal_preflight_selection_bias_risk"], "HIGH"
        )

    def test_full_generation_remains_disabled(self) -> None:
        self.assertFalse(self.config["full_generation_execution_enabled"])

    def test_legacy_full_artifacts_match_snapshot(self) -> None:
        self.assertEqual(
            expanded_content_inventory(ARTIFACT_ROOT / "full"),
            self.snapshot["legacy_full_artifacts"],
        )

    def test_no_b2_namespace_existed_before_activation(self) -> None:
        self.assertEqual(
            self.snapshot["b2_namespace_preexisting"],
            {"artifact": False, "output": False},
        )

    def test_activation_did_not_run_simulation(self) -> None:
        self.assertFalse(self.activation["simulation_executed"])
        self.assertFalse(self.activation["dataset_generated"])
        self.assertFalse(self.activation["year_2025_used"])
        self.assertFalse(self.activation["heldout_trajectory_loaded"])


if __name__ == "__main__":
    unittest.main()
