from __future__ import annotations

import json
from pathlib import Path
import unittest

import numpy as np
import pandas as pd
import yaml

from action_conditioned_data_contract_v2 import (
    ASSIGNED_PLAN_COLUMNS,
    END_OBSERVATION_COLUMNS,
    FORBIDDEN_FUTURE_FEATURES,
    PROVENANCE_COLUMNS,
    REALIZED_DUTY_COLUMNS,
    REALIZED_ON_SECONDS_COLUMNS,
    REQUIRED_COLUMNS,
    START_OBSERVATION_COLUMNS,
)
from targeted_intervention_generation import sha256_file
from targeted_intervention_full_b3 import (
    B3_ARTIFACT_ROOT,
    B3_OUTPUT_ROOT,
    CONFIG_PATH,
    EXPECTED_CONFIG_HASH,
    EXPECTED_MEMBERSHIP_HASH,
    EXPECTED_PARAMETER_HASH,
    EXPECTED_RULE_HASH,
    EXPECTATION_PATH,
    EXECUTION_PATH,
    FREEZE_PATH,
    HELDOUT_IDS,
    MEMBERSHIP_PATH,
    PARAMETER_MANIFEST_PATH,
    SUMMARY_PATH,
    TRAIN_IDS,
    VALIDATION_IDS,
    historical_inventories,
    validate_matched_pair,
    verify_b2_authority,
)
from validate_targeted_v2_release import DEFAULT_RELEASE_ROOT, EXPECTED_FILES, validate_release
from tests.test_targeted_intervention_v2 import sample_frame


ROOT = Path(__file__).resolve().parents[1]
FINAL_AUDIT_PATH = B3_ARTIFACT_ROOT / "final_readiness_audit.json"


def pair_sample() -> tuple[pd.DataFrame, pd.DataFrame, pd.Timestamp]:
    score_start = pd.Timestamp("2024-06-01 00:00:00")
    control = pd.concat([sample_frame() for _ in range(6)], ignore_index=True)
    intervention = control.copy()
    for index in range(6):
        start = score_start + pd.Timedelta(hours=index)
        end = start + pd.Timedelta(hours=1)
        for frame in (control, intervention):
            frame.loc[index, "timestamp_start"] = start.isoformat(sep=" ")
            frame.loc[index, "timestamp_end"] = end.isoformat(sep=" ")
            frame.loc[index, "scenario_id"] = "pa1_full_003"
            frame.loc[index, "parameter_set_id"] = "pa1_full_003"
            frame.loc[index, "window_id"] = "validation_reference_june_2024"
            frame.loc[index, "split"] = "VALIDATION"
            frame.loc[index, "assigned_pump_duty_fraction"] = 0.0
            frame.loc[index, "assigned_fan_duty_fraction"] = 0.0
            frame.loc[index, "assigned_grow_light_duty_fraction"] = 0.0
    intervention.loc[0:2, "assigned_fan_duty_fraction"] = 0.5
    return control, intervention, score_start


class TargetedInterventionB3FocusedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.config = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
        cls.membership = json.loads(MEMBERSHIP_PATH.read_text(encoding="utf-8"))
        cls.expectation = json.loads(EXPECTATION_PATH.read_text(encoding="utf-8"))
        cls.freeze = json.loads(FREEZE_PATH.read_text(encoding="utf-8"))
        cls.authority = verify_b2_authority(verify_all_referenced_files=True)

    @classmethod
    def full_artifact(cls, name: str) -> dict:
        path = B3_ARTIFACT_ROOT / name
        if not path.is_file():
            raise unittest.SkipTest("B3 full candidate chưa được sinh")
        return json.loads(path.read_text(encoding="utf-8"))

    @classmethod
    def release_manifest(cls) -> dict:
        path = DEFAULT_RELEASE_ROOT / "07_DATASET_MANIFEST.json"
        if not path.is_file():
            raise unittest.SkipTest("Release chỉ được test sau khi READY")
        return json.loads(path.read_text(encoding="utf-8"))

    # Pre-run/full checkpoint 1-13
    def test_01_exact_active_membership(self) -> None:
        active = self.config["active_scenario_membership"]["scenario_ids_by_split"]
        self.assertEqual(tuple(active["TRAIN"] + active["VALIDATION"]), TRAIN_IDS + VALIDATION_IDS)

    def test_02_exact_split(self) -> None:
        active = self.config["active_scenario_membership"]["scenario_ids_by_split"]
        self.assertEqual(tuple(active["TRAIN"]), TRAIN_IDS)
        self.assertEqual(tuple(active["VALIDATION"]), VALIDATION_IDS)

    def test_03_membership_hash_locked(self) -> None:
        self.assertEqual(sha256_file(MEMBERSHIP_PATH), EXPECTED_MEMBERSHIP_HASH)

    def test_04_fan_rule_hash_locked(self) -> None:
        self.assertEqual(self.authority["design"]["rule_hash"], EXPECTED_RULE_HASH)

    def test_05_config_hash_locked(self) -> None:
        self.assertEqual(sha256_file(CONFIG_PATH), EXPECTED_CONFIG_HASH)

    def test_06_no_selector_rerun(self) -> None:
        source = (ROOT / "targeted_intervention_full_b3.py").read_text(encoding="utf-8")
        self.assertNotIn("select_development_scenarios(", source)

    def test_07_no_heldout_trajectory(self) -> None:
        selected = set(TRAIN_IDS + VALIDATION_IDS)
        self.assertTrue(selected.isdisjoint(HELDOUT_IDS))
        self.assertFalse(self.freeze["heldout_trajectory_loaded"])

    def test_08_no_2025(self) -> None:
        self.assertFalse(self.freeze["year_2025_used"])
        self.assertTrue(all("2025" not in str(item) for item in self.config["windows"]))

    def test_09_expected_full_design_frozen_before_generation(self) -> None:
        self.assertEqual(self.expectation["status"], "PRE_RUN_FROZEN_EXPECTATION")
        self.assertEqual(sha256_file(EXPECTATION_PATH), self.freeze["expected_design_sha256"])

    def test_10_control_plan_matches_b2_authority(self) -> None:
        self.assertEqual(self.authority["referenced_file_hashes_checked"], 120)
        self.assertEqual(len(self.freeze["b2_frozen_control_plan_sha256"]), 48)

    def test_11_one_scientific_design_attempt(self) -> None:
        if not EXECUTION_PATH.is_file():
            raise unittest.SkipTest("Scientific attempt chưa bắt đầu")
        execution = json.loads(EXECUTION_PATH.read_text(encoding="utf-8"))
        self.assertEqual(execution["execution_attempt_count"], 1)

    def test_12_no_scientific_mutation_after_full_start(self) -> None:
        if not EXECUTION_PATH.is_file():
            raise unittest.SkipTest("Scientific attempt chưa bắt đầu")
        execution = json.loads(EXECUTION_PATH.read_text(encoding="utf-8"))
        self.assertEqual(execution["scientific_design_change_count"], 0)

    def test_13_historical_artifacts_unchanged(self) -> None:
        self.assertEqual(historical_inventories(), self.freeze["historical_namespace_inventories"])

    # Support/pairs 14-25
    def test_14_raw_and_matched_fan_support_distinct(self) -> None:
        control, intervention, score_start = pair_sample()
        control.loc[2, "assigned_fan_duty_fraction"] = 0.5
        result = validate_matched_pair(control, intervention, "fan_state", [0], score_start.to_pydatetime(), same_initial_state=True)
        self.assertEqual(len(result["raw_clean_3h_event_offsets"]), 1)
        self.assertEqual(len(result["matched_delta_clean_3h_event_offsets"]), 0)

    def test_15_primary_support_is_matched_delta(self) -> None:
        support = self.full_artifact("support_summary.json")
        self.assertEqual(support["primary_fan_metric"], "MATCHED_DELTA_FAN_CLEAN_3H")

    def test_16_clean_event_requires_positive_delta_all_three_hours(self) -> None:
        control, intervention, score_start = pair_sample()
        passed = validate_matched_pair(control, intervention, "fan_state", [0], score_start.to_pydatetime(), same_initial_state=True)
        self.assertEqual(passed["matched_delta_clean_3h_event_offsets"], [0])
        intervention.loc[2, "assigned_fan_duty_fraction"] = 0.0
        failed = validate_matched_pair(control, intervention, "fan_state", [0], score_start.to_pydatetime(), same_initial_state=True)
        self.assertEqual(failed["matched_delta_clean_3h_event_offsets"], [])

    def test_17_unique_event_counting(self) -> None:
        support = self.full_artifact("support_summary.json")
        distribution = support["distribution"]
        keys = {(row["pair_id"], row["schedule_id"], row["window_id"]) for row in distribution}
        self.assertEqual(len(keys), len(distribution))

    def test_18_no_duplicate_control_inflation(self) -> None:
        support = self.full_artifact("support_summary.json")
        self.assertFalse(support["duplicate_control_inflation"])
        self.assertTrue(support["release_control_rows_are_unique"])

    def test_19_train_required_is_audited_gate(self) -> None:
        support = self.full_artifact("support_summary.json")["per_actuator_split"]["fan_state:TRAIN"]
        self.assertEqual(support["required"], 96)

    def test_20_validation_required_is_audited_gate(self) -> None:
        support = self.full_artifact("support_summary.json")["per_actuator_split"]["fan_state:VALIDATION"]
        self.assertEqual(support["required"], 96)

    def test_21_pump_plan_pair_equality_for_fan_pairs(self) -> None:
        pairs = pd.read_csv(B3_ARTIFACT_ROOT / "pair_manifest.csv") if (B3_ARTIFACT_ROOT / "pair_manifest.csv").is_file() else None
        if pairs is None:
            raise unittest.SkipTest("Pair manifest chưa tồn tại")
        self.assertTrue(pairs.loc[pairs["declared_intervention"] == "fan_state", "only_declared_axis_differs"].all())

    def test_22_grow_light_plan_pair_equality(self) -> None:
        pairs = pd.read_csv(B3_ARTIFACT_ROOT / "pair_manifest.csv") if (B3_ARTIFACT_ROOT / "pair_manifest.csv").is_file() else None
        if pairs is None:
            raise unittest.SkipTest("Pair manifest chưa tồn tại")
        self.assertTrue(pairs.loc[pairs["declared_intervention"] == "fan_state", "only_declared_axis_differs"].all())

    def test_23_initial_and_history_equality(self) -> None:
        pairs = pd.read_csv(B3_ARTIFACT_ROOT / "pair_manifest.csv") if (B3_ARTIFACT_ROOT / "pair_manifest.csv").is_file() else None
        if pairs is None:
            raise unittest.SkipTest("Pair manifest chưa tồn tại")
        self.assertTrue(pairs["same_initial_state"].all())
        self.assertTrue(pairs["same_history_before_first_intervention"].all())

    def test_24_pair_count_exact(self) -> None:
        summary = self.full_artifact("full_candidate_summary.json")
        self.assertEqual(summary["actual"]["pair_count"], self.expectation["expected_pair_count"])

    def test_25_overlap_threshold_exact(self) -> None:
        overlap = self.full_artifact("overlap_summary.json")
        self.assertEqual(overlap["threshold"], 0.20)
        self.assertEqual(overlap["status"], "PASS")

    # Data contract 26-35
    def test_26_all_five_start_sensors_same_boundary(self) -> None:
        self.assertEqual(len(START_OBSERVATION_COLUMNS), 5)
        if SUMMARY_PATH.is_file():
            self.assertEqual(self.full_artifact("full_candidate_summary.json")["temporal_contract"]["boundary_columns_checked"], 5)

    def test_27_all_five_end_sensors_same_boundary(self) -> None:
        self.assertEqual(len(END_OBSERVATION_COLUMNS), 5)

    def test_28_light_start_is_pre_command(self) -> None:
        source = (ROOT / "targeted_intervention_generation_v2.py").read_text(encoding="utf-8")
        self.assertIn("start - timedelta(minutes=1)", source)

    def test_29_future_assigned_action_allowed(self) -> None:
        roles = self.full_artifact("feature_role_audit.json") if SUMMARY_PATH.is_file() else None
        if roles is None:
            raise unittest.SkipTest("Feature-role artifact chưa tồn tại")
        self.assertTrue(all(roles["columns"][column]["role"] == "ASSIGNED_ACTION" for column in ASSIGNED_PLAN_COLUMNS))

    def test_30_future_realized_exposure_forbidden(self) -> None:
        self.assertTrue(set(REALIZED_ON_SECONDS_COLUMNS + REALIZED_DUTY_COLUMNS).issubset(FORBIDDEN_FUTURE_FEATURES))

    def test_31_no_metadata_feature_leakage(self) -> None:
        roles = self.full_artifact("feature_role_audit.json") if SUMMARY_PATH.is_file() else None
        if roles is None:
            raise unittest.SkipTest("Feature-role artifact chưa tồn tại")
        self.assertTrue(all(roles["columns"][column]["role"] == "PROVENANCE_METADATA" for column in PROVENANCE_COLUMNS))

    def test_32_lifecycle_504_432_72_48_exact(self) -> None:
        lifecycle = self.expectation["lifecycle"]
        self.assertEqual((lifecycle["physics_warmup_hours"], lifecycle["discarded_warmup_hours"], lifecycle["persisted_lead_in_hours"], lifecycle["scored_hours"]), (504, 432, 72, 48))

    def test_33_lookback_self_contained(self) -> None:
        lifecycle = self.expectation["lifecycle"]
        self.assertLessEqual(lifecycle["maximum_model_lookback_hours"], lifecycle["persisted_lead_in_hours"])

    def test_34_no_state_reset(self) -> None:
        self.assertFalse(self.expectation["lifecycle"]["simulator_state_reset_at_persistence_boundary"])

    def test_35_warmup_only_ml_rows_zero(self) -> None:
        self.assertEqual(self.expectation["lifecycle"]["warmup_only_rows_in_ml_accounting"], 0)

    # Release 36-48
    def test_36_exactly_eight_release_files(self) -> None:
        self.release_manifest()
        self.assertEqual(sorted(path.name for path in DEFAULT_RELEASE_ROOT.iterdir()), sorted(EXPECTED_FILES))

    def test_37_parquet_readable(self) -> None:
        self.release_manifest()
        self.assertGreater(len(pd.read_parquet(DEFAULT_RELEASE_ROOT / "03_all.parquet")), 0)

    def test_38_csv_readable(self) -> None:
        self.release_manifest()
        self.assertGreater(len(pd.read_csv(DEFAULT_RELEASE_ROOT / "04_all.csv", low_memory=False)), 0)

    def test_39_train_validation_disjoint(self) -> None:
        self.release_manifest()
        train = pd.read_parquet(DEFAULT_RELEASE_ROOT / "01_train.parquet")
        validation = pd.read_parquet(DEFAULT_RELEASE_ROOT / "02_validation.parquet")
        self.assertTrue(set(train["run_id"]).isdisjoint(validation["run_id"]))

    def test_40_all_is_train_validation_union(self) -> None:
        self.release_manifest()
        train = pd.read_parquet(DEFAULT_RELEASE_ROOT / "01_train.parquet")
        validation = pd.read_parquet(DEFAULT_RELEASE_ROOT / "02_validation.parquet")
        all_frame = pd.read_parquet(DEFAULT_RELEASE_ROOT / "03_all.parquet")
        self.assertEqual(len(train) + len(validation), len(all_frame))

    def test_41_manifest_counts_exact(self) -> None:
        manifest = self.release_manifest()
        all_frame = pd.read_parquet(DEFAULT_RELEASE_ROOT / "03_all.parquet")
        self.assertEqual(manifest["persisted_row_count"], len(all_frame))
        self.assertEqual(manifest["run_count"], all_frame["run_id"].nunique())

    def test_42_dictionary_covers_every_column(self) -> None:
        self.release_manifest()
        text = (DEFAULT_RELEASE_ROOT / "06_DATA_DICTIONARY.md").read_text(encoding="utf-8")
        self.assertTrue(all(f"`{column}`" in text for column in REQUIRED_COLUMNS))

    def test_43_readme_discloses_synthetic_nature(self) -> None:
        self.release_manifest()
        text = (DEFAULT_RELEASE_ROOT / "05_README.md").read_text(encoding="utf-8")
        self.assertIn("PHYSICS_INFORMED_SYNTHETIC", text)
        self.assertIn("không phải", text.lower())

    def test_44_manifest_claim_level_three(self) -> None:
        self.assertEqual(self.release_manifest()["claim_level"], "LEVEL_3")

    def test_45_heldout_absent(self) -> None:
        self.release_manifest()
        all_frame = pd.read_parquet(DEFAULT_RELEASE_ROOT / "03_all.parquet")
        self.assertTrue(set(all_frame["scenario_id"]).isdisjoint(HELDOUT_IDS))

    def test_46_year_2025_absent(self) -> None:
        self.release_manifest()
        all_frame = pd.read_parquet(DEFAULT_RELEASE_ROOT / "03_all.parquet")
        self.assertFalse((pd.to_datetime(all_frame["timestamp_start"]).dt.year == 2025).any())

    def test_47_sha256sums_exact(self) -> None:
        self.release_manifest()
        result = validate_release(DEFAULT_RELEASE_ROOT)
        self.assertNotIn("release hash mismatch", "\n".join(result["failures"]))

    def test_48_release_validator_pass(self) -> None:
        self.release_manifest()
        self.assertEqual(validate_release(DEFAULT_RELEASE_ROOT)["status"], "PASS")


if __name__ == "__main__":
    unittest.main()
