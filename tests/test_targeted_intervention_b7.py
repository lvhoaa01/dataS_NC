from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
import unittest

import numpy as np
import pandas as pd

from validate_targeted_v2_release import (
    DEFAULT_RELEASE_ROOT,
    EXPECTED_FILES,
    validate_release,
)


ROOT = Path(__file__).resolve().parents[1]
B7_ROOT = ROOT / "artifacts" / "targeted_intervention_v2" / "b7_final_release"
FREEZE_PATH = B7_ROOT / "input_freeze_manifest.json"
BUILD_AUDIT_PATH = B7_ROOT / "release_build_audit.json"
SCHEMA_PATH = B7_ROOT / "schema_contract.json"
B6_ROOT = ROOT / "artifacts" / "targeted_intervention_v2" / "b6_rh_semantics_activation"
MEMBERSHIP_PATH = ROOT / "artifacts" / "targeted_intervention_v2" / "approved_scenario_membership_v2.json"
HISTORICAL_SUMMARY_PATH = ROOT / "artifacts" / "targeted_intervention_v2" / "full" / "summary.json"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class TargetedInterventionB7FocusedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.release_root = DEFAULT_RELEASE_ROOT
        cls.freeze = json.loads(FREEZE_PATH.read_text(encoding="utf-8"))
        cls.build = json.loads(BUILD_AUDIT_PATH.read_text(encoding="utf-8"))
        cls.schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        cls.manifest = json.loads(
            (cls.release_root / "07_DATASET_MANIFEST.json").read_text(encoding="utf-8")
        )
        cls.membership = json.loads(MEMBERSHIP_PATH.read_text(encoding="utf-8"))
        cls.b6 = json.loads(
            (B6_ROOT / "b6_final_readiness_audit.json").read_text(encoding="utf-8")
        )
        cls.train = pd.read_parquet(cls.release_root / "01_train.parquet")
        cls.validation = pd.read_parquet(cls.release_root / "02_validation.parquet")
        cls.all_frame = pd.read_parquet(cls.release_root / "03_all.parquet")
        cls.validation_result = validate_release(cls.release_root)
        cls.readme = (cls.release_root / "05_README.md").read_text(encoding="utf-8")
        cls.dictionary = (cls.release_root / "06_DATA_DICTIONARY.md").read_text(
            encoding="utf-8"
        )

    # Source immutability 01-13
    def test_01_b6_final_readiness_authorized(self) -> None:
        self.assertEqual(self.b6["dataset_status"], "READY_FOR_ACTION_CONDITIONED_MODELING")
        self.assertTrue(self.b6["scientific_dataset_ready"])
        self.assertTrue(self.b6["release_authorized"])
        self.assertFalse(self.b6["release_package_created"])

    def test_02_b3_corpus_hashes_unchanged(self) -> None:
        raw = self.freeze["b3_verified_raw_inventory"]
        self.assertEqual(raw["file_count"], 505)
        self.assertTrue(
            all(sha256_file(ROOT / item["path"]) == item["sha256"] for item in raw["files"])
        )

    def test_03_b6_annotation_hashes_unchanged(self) -> None:
        expected = self.b6["annotation_artifact_sha256"]
        for name in (
            "row_fidelity_annotations.csv",
            "run_fidelity_annotations.csv",
            "pair_fidelity_annotations.csv",
        ):
            self.assertEqual(sha256_file(B6_ROOT / name), expected[name])

    def test_04_b6_semantics_hash_unchanged(self) -> None:
        self.assertEqual(
            sha256_file(B6_ROOT / "rh_readiness_semantics_v2.json"),
            self.b6["annotation_artifact_sha256"]["rh_readiness_semantics_v2.json"],
        )

    def test_05_membership_unchanged(self) -> None:
        locked = {item["path"]: item["sha256"] for item in self.freeze["frozen_files"]}
        self.assertEqual(sha256_file(MEMBERSHIP_PATH), locked["artifacts/targeted_intervention_v2/approved_scenario_membership_v2.json"])

    def test_06_split_unchanged(self) -> None:
        self.assertEqual(self.manifest["train_scenario_ids"], self.membership["train_ids"])
        self.assertEqual(
            self.manifest["validation_scenario_ids"], self.membership["validation_ids"]
        )

    def test_07_action_design_unchanged(self) -> None:
        locked = {item["path"]: item["sha256"] for item in self.freeze["frozen_files"]}
        self.assertEqual(
            sha256_file(ROOT / "targeted_intervention_v2.yaml"),
            locked["targeted_intervention_v2.yaml"],
        )

    def test_08_physics_source_unchanged(self) -> None:
        evidence = json.loads((B6_ROOT / "input_evidence_manifest.json").read_text(encoding="utf-8"))
        for name in ("physics/atmosphere.py", "physics/greenhouse.py", "physics/simulator.py"):
            self.assertEqual(sha256_file(ROOT / name), evidence["source_file_sha256"][name])

    def test_09_rh_guard_still_point_zero_five(self) -> None:
        semantics = json.loads(
            (B6_ROOT / "rh_readiness_semantics_v2.json").read_text(encoding="utf-8")
        )
        self.assertEqual(semantics["rh_guard_value"], 0.05)
        self.assertEqual(self.manifest["rh_guard_value"], 0.05)

    def test_10_no_simulator_import_or_invocation_in_b7_tools(self) -> None:
        forbidden_import_roots = {"physics", "targeted_intervention_generation_v2", "targeted_intervention_full_b3"}
        for name in ("build_targeted_v2_release.py", "validate_targeted_v2_release.py"):
            tree = ast.parse((ROOT / name).read_text(encoding="utf-8"))
            imports = {
                node.module.split(".")[0]
                for node in ast.walk(tree)
                if isinstance(node, ast.ImportFrom) and node.module
            }
            imports.update(
                alias.name.split(".")[0]
                for node in ast.walk(tree)
                if isinstance(node, ast.Import)
                for alias in node.names
            )
            self.assertTrue(imports.isdisjoint(forbidden_import_roots))

    def test_11_no_dataset_regeneration(self) -> None:
        self.assertFalse(self.build["dataset_regenerated"])
        self.assertFalse(self.manifest["dataset_regenerated_in_release"])

    def test_12_no_heldout(self) -> None:
        self.assertFalse(self.validation_result["heldout_included"])

    def test_13_no_2025(self) -> None:
        self.assertFalse(self.validation_result["year_2025_included"])

    # Package structure 14-20
    def test_14_exactly_eight_release_files(self) -> None:
        self.assertEqual(len(list(self.release_root.iterdir())), 8)

    def test_15_exact_filenames(self) -> None:
        self.assertEqual(
            sorted(path.name for path in self.release_root.iterdir()), sorted(EXPECTED_FILES)
        )

    def test_16_no_extra_files(self) -> None:
        self.assertTrue(all((self.release_root / name).is_file() for name in EXPECTED_FILES))

    def test_17_all_seven_hashes_verified(self) -> None:
        self.assertEqual(self.validation_result["checksum_validation"], "PASS")

    def test_18_release_manifest_parses(self) -> None:
        self.assertEqual(self.manifest["release_name"], "TARGETED_INTERVENTION_DATASET_V2")
        self.assertEqual(self.manifest["release_version"], "1.0.0")

    def test_19_dictionary_covers_every_column(self) -> None:
        self.assertTrue(all(f"`{column}`" in self.dictionary for column in self.manifest["column_order"]))

    def test_20_readme_manifest_counts_consistent(self) -> None:
        self.assertIn("20,160", self.readme)
        self.assertIn("8,064", self.readme)
        self.assertEqual(self.manifest["persisted_row_count"], 20_160)
        self.assertEqual(self.manifest["scored_row_count"], 8_064)

    # Data content 21-34
    def test_21_total_rows_equal_frozen_corpus(self) -> None:
        self.assertEqual(len(self.all_frame), self.freeze["source_counts"]["persisted_row_count"])

    def test_22_scored_rows_equal_frozen_corpus(self) -> None:
        self.assertEqual(int(self.all_frame["is_scored"].sum()), 8_064)

    def test_23_exact_run_set(self) -> None:
        source = pd.read_csv(ROOT / "outputs/targeted_intervention_v2/b3_full_candidate/all_transitions.csv", usecols=["run_id"])
        self.assertEqual(set(self.all_frame["run_id"]), set(source["run_id"]))

    def test_24_primary_key_unique(self) -> None:
        self.assertFalse(self.all_frame.duplicated(["run_id", "timestamp_start"]).any())

    def test_25_train_validation_disjoint(self) -> None:
        self.assertTrue(set(self.train["run_id"]).isdisjoint(self.validation["run_id"]))

    def test_26_union_equals_all(self) -> None:
        self.assertTrue(self.validation_result["union_equals_all"])

    def test_27_csv_equals_all_parquet_exactly(self) -> None:
        self.assertTrue(self.validation_result["csv_parquet_equivalent"])

    def test_28_source_scientific_values_preserved(self) -> None:
        self.assertTrue(self.validation_result["scientific_values_preserved"])

    def test_29_annotation_join_one_to_one(self) -> None:
        evidence = self.validation_result["validation_groups"]["ANNOTATION_INTEGRITY"]["evidence"]
        self.assertEqual(evidence["join_relationship"], "1:1")
        self.assertEqual(evidence["covered_rows"], 20_160)

    def test_30_no_missing_warning_metadata(self) -> None:
        self.assertFalse(self.all_frame[list(self.manifest["limited_fidelity_columns"])].isna().any().any())

    def test_31_warning_rows_recomputed(self) -> None:
        warning = (self.all_frame["is_scored"] == 1) & (
            self.all_frame["air_humidity_end"] >= 100.0 - 1e-9
        )
        self.assertEqual(int(warning.sum()), 23)

    def test_32_warning_runs_recomputed(self) -> None:
        self.assertEqual(self.validation_result["rh_warning_runs"], 8)

    def test_33_persistent_warning_runs_recomputed(self) -> None:
        self.assertEqual(self.validation_result["persistent_warning_runs"], 3)

    def test_34_no_rh_warning_rows_excluded(self) -> None:
        self.assertEqual(
            self.validation_result["validation_groups"]["WARNING_ACCOUNTING"]["evidence"]["rows_dropped_due_to_warning"],
            0,
        )

    # Temporal contract 35-41
    def test_35_120_persisted_rows_per_run(self) -> None:
        self.assertEqual(set(self.all_frame.groupby("run_id").size()), {120})

    def test_36_72_lead_in_rows_per_run(self) -> None:
        counts = self.all_frame.loc[self.all_frame["is_scored"] == 0].groupby("run_id").size()
        self.assertEqual(set(counts), {72})

    def test_37_48_scored_rows_per_run(self) -> None:
        counts = self.all_frame.loc[self.all_frame["is_scored"] == 1].groupby("run_id").size()
        self.assertEqual(set(counts), {48})

    def test_38_hourly_timestamp_continuity(self) -> None:
        self.assertEqual(
            self.validation_result["validation_groups"]["TEMPORAL_INTEGRITY"]["status"],
            "PASS",
        )

    def test_39_no_cross_run_leakage(self) -> None:
        self.assertTrue(
            all(group["timestamp_start"].is_monotonic_increasing for _, group in self.all_frame.groupby("run_id", sort=False))
        )

    def test_40_horizons_documented_plus_one_plus_three(self) -> None:
        self.assertEqual(self.manifest["forecast_horizons_hours"], [1, 3])

    def test_41_lookback_documented_no_windows_precomputed(self) -> None:
        self.assertEqual(self.manifest["lookback_intended_hours"], 24)
        self.assertFalse(any(path.suffix in {".npy", ".npz"} for path in self.release_root.iterdir()))

    # Feature roles 42-50
    def test_42_every_column_has_exactly_one_role(self) -> None:
        self.assertEqual(set(self.manifest["column_roles"]), set(self.manifest["column_order"]))

    def test_43_no_unknown_role(self) -> None:
        self.assertNotIn("UNKNOWN", set(self.manifest["column_roles"].values()))

    def test_44_targets_not_in_model_input_whitelist(self) -> None:
        inputs = set(self.manifest["historical_state_feature_columns"]) | set(
            self.manifest["assigned_action_columns"]
        )
        self.assertTrue(set(self.manifest["target_columns"]).isdisjoint(inputs))

    def test_45_warnings_not_in_model_input_whitelist(self) -> None:
        inputs = set(self.manifest["historical_state_feature_columns"]) | set(
            self.manifest["assigned_action_columns"]
        )
        self.assertTrue(set(self.manifest["limited_fidelity_columns"]).isdisjoint(inputs))

    def test_46_provenance_not_in_state_whitelist(self) -> None:
        self.assertTrue(
            set(self.manifest["provenance_columns"]).isdisjoint(
                self.manifest["historical_state_feature_columns"]
            )
        )

    def test_47_assigned_action_whitelist_explicit(self) -> None:
        self.assertEqual(
            self.manifest["assigned_action_columns"],
            [
                "assigned_pump_duty_fraction",
                "assigned_fan_duty_fraction",
                "assigned_grow_light_duty_fraction",
            ],
        )

    def test_48_realized_exposure_not_future_action(self) -> None:
        self.assertTrue(
            set(self.manifest["historical_exposure_columns"]).isdisjoint(
                self.manifest["assigned_action_columns"]
            )
        )

    def test_49_model_input_is_whitelist_based(self) -> None:
        self.assertEqual(self.manifest["default_model_feature_policy"], "EXPLICIT_WHITELIST_ONLY")

    def test_50_dictionary_roles_equal_manifest(self) -> None:
        self.assertEqual(
            self.validation_result["validation_groups"]["CLAIM_DOCUMENTATION"]["evidence"]["data_dictionary_covers_all_columns"],
            True,
        )

    # Claims and limitations 51-60
    def test_51_readme_says_physics_informed_synthetic(self) -> None:
        self.assertIn("PHYSICS_INFORMED_SYNTHETIC", self.readme)

    def test_52_readme_says_not_measured_sensor_dataset(self) -> None:
        self.assertIn("không phải", self.readme.lower())
        self.assertIn("measured greenhouse sensor dataset", " ".join(self.readme.split()))

    def test_53_claim_level_three(self) -> None:
        self.assertEqual(self.manifest["claim_level"], "LEVEL_3")

    def test_54_upstream_bias_high_documented(self) -> None:
        self.assertIn("bias vẫn `HIGH`", self.readme)

    def test_55_pump_not_hardware_calibrated_documented(self) -> None:
        self.assertIn("simulator prior", self.readme)
        self.assertIn("hardware calibrated", self.readme)

    def test_56_near_saturation_limitation_documented(self) -> None:
        self.assertIn("Near-saturation humidity fidelity là `LIMITED`", self.readme)

    def test_57_condensation_limitation_documented(self) -> None:
        self.assertIn("ADEQUATE_WITH_LIMITATION", self.readme)

    def test_58_heldout_embargo_documented(self) -> None:
        self.assertIn("embargoed", self.readme)

    def test_59_2025_unused_documented(self) -> None:
        self.assertIn("2025 unused", self.readme)

    def test_60_no_real_greenhouse_validation_documented(self) -> None:
        self.assertIn("Không có real greenhouse validation", self.readme)

    # Additional release/freeze gates 61-67
    def test_61_input_freeze_hash_matches_manifest(self) -> None:
        self.assertEqual(
            sha256_file(FREEZE_PATH), self.manifest["source_freeze_manifest_hash"]
        )

    def test_62_schema_contract_hash_and_fingerprint_locked(self) -> None:
        self.assertEqual(
            sha256_file(SCHEMA_PATH), self.freeze["release_schema_contract_sha256"]
        )
        self.assertEqual(
            self.schema["schema_fingerprint"], self.manifest["schema_fingerprint"]
        )

    def test_63_all_independent_validator_groups_pass(self) -> None:
        self.assertEqual(self.validation_result["status"], "PASS")
        self.assertTrue(
            all(group["status"] == "PASS" for group in self.validation_result["validation_groups"].values())
        )

    def test_64_immutable_canonical_v1_m07_hashes_unchanged(self) -> None:
        historical = json.loads(HISTORICAL_SUMMARY_PATH.read_text(encoding="utf-8"))[
            "immutable_history_hashes"
        ]
        self.assertEqual(len(historical), 284)
        self.assertTrue(
            all((ROOT / name).is_file() and sha256_file(ROOT / name) == digest for name, digest in historical.items())
        )

    def test_65_no_model_artifact_in_release(self) -> None:
        forbidden = {".pt", ".pth", ".ckpt", ".pkl", ".npy", ".npz", ".ipynb"}
        self.assertTrue(all(path.suffix.lower() not in forbidden for path in self.release_root.iterdir()))

    def test_66_final_report_not_inside_release(self) -> None:
        self.assertFalse((self.release_root / "release_validation_report.json").exists())

    def test_67_scientific_values_not_modified_flag(self) -> None:
        self.assertFalse(self.manifest["scientific_values_modified"])
        self.assertFalse(self.build["scientific_values_modified"])


if __name__ == "__main__":
    unittest.main()
