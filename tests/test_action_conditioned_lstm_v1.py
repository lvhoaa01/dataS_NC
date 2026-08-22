from __future__ import annotations

import hashlib
import json
from pathlib import Path
import unittest

import joblib
import nbformat
import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler
import torch

import action_conditioned_lstm_v1 as experiment
import validate_action_conditioned_lstm_notebook as validator


ROOT = Path(__file__).resolve().parents[1]


class ActionConditionedLSTMV1Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.config = experiment.load_experiment_config()
        cls.artifact_root = experiment.resolve_path(cls.config["artifact_directory"])
        cls.manifest = experiment.load_json(cls.artifact_root / "manifest.json")
        cls.run_manifest = json.loads(
            experiment.resolve_path(cls.config["source"]["run_manifest"]).read_text(
                encoding="utf-8"
            )
        )
        cls.pair_manifest = json.loads(
            experiment.resolve_path(cls.config["source"]["pair_manifest"]).read_text(
                encoding="utf-8"
            )
        )
        cls.validation_predictions = pd.read_csv(
            cls.artifact_root / "predictions" / "validation_predictions.csv"
        )
        cls.paired_predictions = pd.read_csv(
            cls.artifact_root / "predictions" / "paired_predictions.csv"
        )
        cls.same_history_raw = pd.read_csv(
            cls.artifact_root / "metrics" / "same_history_sensitivity_raw.csv"
        )
        cls.notebook = validator.load_and_compile_notebook()

    def test_01_notebook06_readiness_artifact_resolves(self) -> None:
        gate = experiment.verify_notebook06_readiness(self.config)
        self.assertEqual(
            gate["NOTEBOOK_06_READINESS"], "READY_FOR_ACTION_CONDITIONED_MODELING"
        )

    def test_02_final_dataset_only_is_used(self) -> None:
        self.assertTrue(self.manifest["data"]["final_dataset_only"])
        self.assertEqual(self.manifest["data"]["pilot_data_files_loaded"], 0)
        self.assertTrue(
            all("targeted_intervention_v1\\final\\" in row["data_file"] for row in self.run_manifest)
        )

    def test_03_unique_run_timestamp_keys(self) -> None:
        self.assertEqual(self.manifest["data"]["unique_runs"], 108)
        self.assertEqual(self.manifest["data"]["unique_run_timestamp_keys"], 10_368)
        self.assertFalse(
            self.validation_predictions[["run_id", "anchor_timestamp"]].duplicated().any()
        )

    def test_04_control_runs_are_not_duplicated_through_pairs(self) -> None:
        self.assertEqual(self.manifest["data"]["control_runs"], 36)
        self.assertFalse(self.manifest["data"]["pair_table_used_for_training_expansion"])
        self.assertEqual(sum(row["schedule_id"] == "control_off" for row in self.run_manifest), 36)

    def test_05_train_validation_split_is_preserved(self) -> None:
        counts = pd.Series([row["split"] for row in self.run_manifest]).value_counts().to_dict()
        self.assertEqual(counts, {"TRAIN": 54, "VALIDATION": 54})
        self.assertEqual(set(self.validation_predictions["split"]), {"VALIDATION"})

    def test_06_year_2025_is_not_used(self) -> None:
        self.assertFalse(self.manifest["prior_checkpoint"]["year_2025_used"])
        years = pd.to_datetime(self.validation_predictions["anchor_timestamp"]).dt.year
        self.assertEqual(set(years), {2024})

    def test_07_heldout_scenarios_are_not_used(self) -> None:
        audit = targeted_manifest = experiment.load_json(
            experiment.targeted.FULL_AUDIT_DIR / "actuator_audit_manifest.json"
        )
        held = set(audit["held_out_scenario_ids_provenance_only"])
        used = {row["scenario_id"] for row in self.run_manifest}
        self.assertFalse(held & used)
        self.assertFalse(self.manifest["prior_checkpoint"]["held_out_csv_loaded"])

    def test_08_scored_anchor_rules_are_locked(self) -> None:
        self.assertEqual(self.validation_predictions["anchor_position"].min(), 24)
        self.assertEqual(self.validation_predictions["anchor_position"].max(), 92)
        self.assertEqual(self.manifest["data"]["validation_samples"], 54 * 69)

    def test_09_sequence_windows_do_not_cross_runs(self) -> None:
        counts = self.validation_predictions.groupby("run_id").size()
        self.assertTrue((counts == 69).all())

    def test_10_sequence_windows_do_not_cross_targeted_windows(self) -> None:
        counts = self.validation_predictions.groupby("run_id")["window_id"].nunique()
        self.assertTrue((counts == 1).all())

    def test_11_sequence_windows_do_not_cross_splits(self) -> None:
        counts = self.validation_predictions.groupby("run_id")["split"].nunique()
        self.assertTrue((counts == 1).all())

    def test_12_lookback_is_exactly_24(self) -> None:
        self.assertEqual(self.config["lookback_hours"], 24)
        self.assertEqual(self.manifest["contract"]["history_shape"], [None, 24, 8])

    def test_13_targets_are_exactly_plus_1h_and_plus_3h(self) -> None:
        self.assertEqual(tuple(self.config["forecast_horizons_hours"]), (1, 3))
        self.assertEqual(self.manifest["contract"]["target_horizons_hours"], [1, 3])

    def test_14_history_duty_uses_previous_interval(self) -> None:
        self.assertIn("duty[tau-1]", self.manifest["contract"]["history_action_alignment"])

    def test_15_direct_duty_gate_passes_but_indirect_light_gate_blocks(self) -> None:
        result = experiment.deterministic_toy_alignment_test()
        self.assertTrue(result["duty_t_excluded_from_history"])
        self.assertEqual(result["history_last_grow_duty"], 0.0)
        temporal = self.manifest["leakage_gates"][
            "algebraic_light_temporal_contract"
        ]
        self.assertEqual(temporal["direct_duty_column_alignment_gate"], "PASS")
        self.assertEqual(temporal["indirect_sensor_mediation_gate"], "FAIL")
        self.assertEqual(temporal["status"], "BLOCKING_CONTRADICTION")
        self.assertGreater(
            temporal["eligible_history_rows_where_u0_is_visible_through_light_t"],
            0,
        )

    def test_16_duty_t_is_future_interval_zero(self) -> None:
        result = experiment.deterministic_toy_alignment_test()
        self.assertEqual(result["future_interval_0_grow_duty"], 1.0)

    def _fixture_dataset(self) -> experiment.ForecastDataset:
        count = 4
        sensors = np.arange(count * 24 * 5, dtype=np.float32).reshape(count, 24, 5)
        duties = np.zeros((count, 24, 3), dtype=np.float32)
        future = np.zeros((count, 3, 3), dtype=np.float32)
        targets = np.arange(count * 2 * 5, dtype=np.float32).reshape(count, 2, 5)
        bundle = experiment.SampleBundle(
            x_sensors=sensors,
            x_duties=duties,
            u_future=future,
            y_raw=targets,
            current_raw=sensors[:, -1],
            metadata=pd.DataFrame({"sample_id": [f"s{i}" for i in range(count)]}),
        )
        sensor_scaler = StandardScaler().fit(sensors.reshape(-1, 5))
        target_scaler = StandardScaler().fit(targets.reshape(-1, 5))
        return experiment.ForecastDataset(bundle, sensor_scaler, target_scaler)

    def test_17_future_action_shape_is_b_3_3(self) -> None:
        self.assertEqual(self._fixture_dataset().u.shape, (4, 3, 3))

    def test_18_history_shape_is_b_24_8(self) -> None:
        self.assertEqual(self._fixture_dataset().x.shape, (4, 24, 8))

    def test_19_target_shape_is_b_2_5(self) -> None:
        self.assertEqual(self._fixture_dataset().y.shape, (4, 2, 5))

    def test_20_provenance_is_excluded_from_features(self) -> None:
        features = set(self.manifest["contract"]["history_features"])
        self.assertFalse(features & set(experiment.PROHIBITED_FEATURE_TOKENS))
        self.assertEqual(self.manifest["contract"]["provenance_feature_count"], 0)

    def test_21_natural_light_audit_context_is_excluded(self) -> None:
        features = " ".join(self.manifest["contract"]["history_features"]).lower()
        self.assertNotIn("natural_light", features)
        self.assertEqual(self.manifest["contract"]["natural_light_audit_feature_count"], 0)

    def test_22_scalers_are_fit_on_train_only(self) -> None:
        provenance = self.manifest["preprocessing"]
        self.assertEqual(provenance["fit_split"], "TRAIN_ONLY")
        self.assertEqual(provenance["validation_rows_used_for_fit"], 0)
        self.assertEqual(joblib.load(experiment.resolve_path(provenance["target_scaler"])).n_features_in_, 5)

    def test_23_duty_fractions_remain_bounded(self) -> None:
        dataset = self._fixture_dataset()
        self.assertTrue(np.all((dataset.x[:, :, 5:] >= 0) & (dataset.x[:, :, 5:] <= 1)))
        self.assertTrue(np.all((dataset.u >= 0) & (dataset.u <= 1)))

    def test_24_passive_model_ignores_future_actions(self) -> None:
        model = experiment.PassiveLSTM().eval()
        x = torch.randn(2, 24, 8)
        with torch.no_grad():
            left = model(x, torch.zeros(2, 3, 3))
            right = model(x, torch.ones(2, 3, 3))
        torch.testing.assert_close(left, right, rtol=0, atol=0)

    def test_25_action_model_consumes_future_actions(self) -> None:
        self.assertTrue(experiment.ActionConditionedLSTM.consumes_future_actions)

    def test_26_plus_1h_head_cannot_see_intervals_1_and_2(self) -> None:
        result = experiment.horizon_isolation_test(experiment.ActionConditionedLSTM())
        self.assertEqual(result["maximum_1h_difference"], 0.0)

    def test_27_plus_3h_head_can_use_all_intervals(self) -> None:
        result = self.manifest["leakage_gates"]["horizon_action_isolation"]
        self.assertGreater(result["maximum_3h_difference"], 0.0)
        self.assertEqual(result["plus_3h_intervals_visible"], [0, 1, 2])

    def test_28_model_output_shape_is_correct(self) -> None:
        x = torch.zeros(3, 24, 8)
        u = torch.zeros(3, 3, 3)
        self.assertEqual(tuple(experiment.PassiveLSTM()(x, u).shape), (3, 2, 5))
        self.assertEqual(tuple(experiment.ActionConditionedLSTM()(x, u).shape), (3, 2, 5))

    def test_29_seed_initialization_is_deterministic(self) -> None:
        def digest() -> str:
            experiment.seed_everything(42)
            model = experiment.ActionConditionedLSTM()
            blob = b"".join(value.detach().numpy().tobytes() for value in model.state_dict().values())
            return hashlib.sha256(blob).hexdigest()
        self.assertEqual(digest(), digest())

    def test_30_checkpoint_metadata_is_complete(self) -> None:
        checkpoints = self.manifest["models"]["checkpoints"]
        self.assertEqual(len(checkpoints), 6)
        required = {
            "model_name", "seed", "best_epoch", "parameter_count", "fit_split",
            "checkpoint_file", "checkpoint_sha256", "experiment_config_sha256",
        }
        self.assertTrue(all(required.issubset(item) for item in checkpoints))

    def test_31_paired_evaluation_preserves_pair_identity(self) -> None:
        grouped = self.paired_predictions.groupby("pair_id")
        self.assertTrue((grouped["control_run_id"].nunique() == 1).all())
        self.assertTrue((grouped["intervention_run_id"].nunique() == 1).all())

    def test_32_same_history_comparison_is_exact(self) -> None:
        self.assertTrue(self.same_history_raw["same_history_exact"].all())
        self.assertTrue(self.same_history_raw["future_action_diff"].all())
        self.assertEqual(
            self.same_history_raw[["pair_id", "anchor_timestamp"]].drop_duplicates().shape[0],
            self.manifest["data"]["same_history_action_different_anchors"],
        )

    def test_33_shuffle_ablation_is_deterministic(self) -> None:
        seed = self.config["shuffle_seed"]
        left = np.random.default_rng(seed).permutation(100)
        right = np.random.default_rng(seed).permutation(100)
        np.testing.assert_array_equal(left, right)

    def test_34_zero_action_ablation_shape_is_valid(self) -> None:
        zero = pd.read_csv(self.artifact_root / "metrics" / "zero_action_metrics.csv")
        self.assertEqual(set(zero["ablation"]), {"correct_action", "zero_action"})
        self.assertEqual(set(zero["horizon_h"]), {1, 3})

    def test_35_final_test_was_not_executed(self) -> None:
        self.assertFalse(self.manifest["FINAL_TESTS_EXECUTED"])
        self.assertFalse(self.manifest["completion_flags"]["final_test_executed"])
        self.assertFalse(self.manifest["completion_flags"]["scientific_contract_valid"])
        self.assertEqual(self.manifest["EXPERIMENT_STATUS"], "PARTIAL")
        self.assertEqual(
            self.manifest["action_signal"]["ACTION_SIGNAL_LEARNING_STATUS"],
            "REVIEW_REQUIRED",
        )

    def test_36_llm_was_not_used(self) -> None:
        self.assertFalse(self.manifest["LLM_USED"])

    def test_37_mpc_was_not_implemented(self) -> None:
        self.assertFalse(self.manifest["MPC_IMPLEMENTED"])

    def test_38_notebook_json_is_valid(self) -> None:
        nbformat.validate(self.notebook)
        self.assertEqual(len(self.notebook.cells), 44)

    def test_39_notebook_code_cells_compile(self) -> None:
        for cell in self.notebook.cells:
            if cell.cell_type == "code":
                compile(cell.source, "Notebook07", "exec")

    def test_40_artifact_validator_passes_without_retraining(self) -> None:
        result = validator.validate_all()
        self.assertEqual(result["status"], "PASS")
        self.assertFalse(result["retraining_executed"])


if __name__ == "__main__":
    unittest.main()
