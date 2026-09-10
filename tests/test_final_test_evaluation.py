"""Read-only scientific checks for the frozen FINAL TEST evaluation."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import unittest

import numpy as np
import pandas as pd

import final_test_evaluation as evaluation


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_ROOT = ROOT / "artifacts" / "final_independent_test_v1"
TEST_PATH = OUTPUT_ROOT / "01_test.parquet"
H1_PATH = OUTPUT_ROOT / "03_predictions_h1.csv"
H3_PATH = OUTPUT_ROOT / "04_predictions_h3.csv"
METRICS_PATH = OUTPUT_ROOT / "05_metrics_by_target.csv"
SUMMARY_PATH = OUTPUT_ROOT / "06_summary.json"
SCENARIO_METRICS_PATH = OUTPUT_ROOT / "metrics_by_scenario.csv"
STATUS_PATH = OUTPUT_ROOT / "context_generation_status.csv"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class FinalTestEvaluationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.summary = json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
        cls.contract = json.loads(
            evaluation.FEATURE_CONTRACT_PATH.read_text(encoding="utf-8")
        )
        cls.test = pd.read_parquet(TEST_PATH, engine="pyarrow")
        cls.predictions = {
            1: pd.read_csv(H1_PATH, low_memory=False),
            3: pd.read_csv(H3_PATH, low_memory=False),
        }
        cls.metrics = pd.read_csv(METRICS_PATH)
        cls.scenario_metrics = pd.read_csv(SCENARIO_METRICS_PATH)
        cls.statuses = pd.read_csv(STATUS_PATH, keep_default_na=False)

    def test_all_frozen_inputs_and_outputs_match_hashes(self) -> None:
        self.assertEqual(sha256(TEST_PATH), evaluation.EXPECTED_TEST_SHA256)
        self.assertEqual(sha256(evaluation.H1_MODEL_PATH), evaluation.EXPECTED_H1_SHA256)
        self.assertEqual(sha256(evaluation.H3_MODEL_PATH), evaluation.EXPECTED_H3_SHA256)
        self.assertEqual(
            sha256(evaluation.INFERENCE_PATH), evaluation.EXPECTED_INFERENCE_SHA256
        )
        self.assertEqual(
            sha256(evaluation.FEATURE_CONTRACT_PATH),
            evaluation.EXPECTED_FEATURE_CONTRACT_SHA256,
        )
        for filename, expected in self.summary["output_hashes"].items():
            self.assertEqual(sha256(OUTPUT_ROOT / filename), expected)
        self.assertEqual(
            sha256(Path(evaluation.__file__)),
            self.summary["technical_audit_trail"]
            ["evaluation_implementation_sha256"],
        )

    def test_origin_counts_and_uniqueness(self) -> None:
        expected = {1: 7_056, 3: 6_762}
        for horizon, frame in self.predictions.items():
            self.assertEqual(len(frame), expected[horizon])
            self.assertEqual(set(frame.horizon_hours.astype(int)), {horizon})
            self.assertFalse(
                frame.duplicated(
                    ["run_id", "origin_timestamp", "horizon_hours"]
                ).any()
            )
        self.assertTrue(
            self.predictions[3].groupby("run_id").size().eq(46).all()
        )

    def test_provenance_is_heldout_scored_and_inside_each_run(self) -> None:
        heldout = {
            "pa1_full_000_baseline",
            "pa1_full_001",
            "pa1_v2_replacement_003",
            "pa1_v2_replacement_008",
        }
        scored = self.test.loc[self.test.is_scored.astype(bool)]
        valid_keys = set(zip(scored.run_id, scored.timestamp_start, strict=True))
        for horizon, frame in self.predictions.items():
            self.assertEqual(set(frame.scenario_id), heldout)
            observed_keys = set(
                zip(frame.run_id, frame.origin_timestamp, strict=True)
            )
            if horizon == 1:
                self.assertEqual(observed_keys, valid_keys)
            else:
                self.assertTrue(observed_keys.issubset(valid_keys))
            origin = pd.to_datetime(frame.origin_timestamp)
            history_start = pd.to_datetime(frame.history_start_timestamp)
            target = pd.to_datetime(frame.target_timestamp)
            self.assertTrue((origin - history_start).eq(pd.Timedelta(hours=23)).all())
            self.assertTrue((target - origin).eq(pd.Timedelta(hours=horizon)).all())
            self.assertTrue(target.dt.year.eq(2025).all())

    def test_truth_matches_frozen_run_rows_at_each_horizon(self) -> None:
        target_columns = list(self.contract["target_columns"])
        expected = self.test.loc[:, ["run_id", "timestamp_end", *target_columns]]
        for horizon, frame in self.predictions.items():
            joined = frame.merge(
                expected,
                left_on=["run_id", "target_timestamp"],
                right_on=["run_id", "timestamp_end"],
                how="left",
                validate="many_to_one",
            )
            self.assertEqual(len(joined), len(frame))
            self.assertFalse(joined[target_columns].isna().any().any())
            for target in target_columns:
                np.testing.assert_allclose(
                    joined[f"true_{target}"].to_numpy(dtype=float),
                    joined[target].to_numpy(dtype=float),
                    rtol=evaluation.CSV_ROUNDTRIP_RTOL,
                    atol=evaluation.CSV_ROUNDTRIP_ATOL,
                )

    def test_predictions_are_finite_and_use_frozen_postprocessing(self) -> None:
        target_columns = list(self.contract["target_columns"])
        for frame in self.predictions.values():
            numeric = frame.loc[
                :,
                [
                    column
                    for target in target_columns
                    for column in (f"pred_{target}", f"true_{target}")
                ],
            ].to_numpy(dtype=float)
            self.assertTrue(np.isfinite(numeric).all())
            self.assertEqual(set(frame.postprocessing), {"FROZEN_INFERENCE_PREDICT"})
            self.assertTrue(frame.pred_air_humidity_end.between(0.0, 100.0).all())
            self.assertTrue(frame.pred_light_lux_end.ge(0.0).all())

    def test_primary_metric_semantics_recompute_exactly(self) -> None:
        self.assertEqual(len(self.metrics), 10)
        self.assertEqual(set(self.metrics.target), set(self.contract["target_columns"]))
        for row in self.metrics.itertuples(index=False):
            recomputed = evaluation.metric_record(
                self.predictions[int(row.horizon)],
                str(row.target),
                horizon=int(row.horizon),
            )
            self.assertEqual(int(row.count), recomputed["count"])
            for field in ("MAE", "y_true_std_ddof0", "nMAE", "R2"):
                self.assertTrue(
                    np.isclose(
                        float(getattr(row, field)),
                        recomputed[field],
                        rtol=evaluation.CSV_ROUNDTRIP_RTOL,
                        atol=evaluation.CSV_ROUNDTRIP_ATOL,
                    ),
                    f"H{row.horizon} {row.target} {field}",
                )
        for horizon in (1, 3):
            macro = float(
                self.metrics.loc[self.metrics.horizon == horizon, "nMAE"].mean()
            )
            self.assertAlmostEqual(
                macro,
                self.summary["primary_metrics"][f"H{horizon}"]["macro_nMAE"],
                places=15,
            )

    def test_context_coverage_is_reported_separately(self) -> None:
        coverage = self.summary["test_domain_coverage"]
        self.assertEqual(
            (coverage["predeclared_contexts"], coverage["successful_contexts"], coverage["failed_contexts"]),
            (48, 21, 27),
        )
        self.assertEqual(coverage["coverage_fraction"], 21 / 48)
        self.assertEqual(coverage["failure_rate"], 27 / 48)
        self.assertEqual(coverage["substitutions"], 0)
        self.assertEqual(
            self.statuses.generation_status.eq("SUCCESS").sum(), 21
        )

    def test_per_scenario_counts_keep_imbalanced_coverage_visible(self) -> None:
        self.assertEqual(
            self.summary["per_scenario_successful_context_counts"],
            {
                "pa1_full_000_baseline": 7,
                "pa1_full_001": 2,
                "pa1_v2_replacement_003": 5,
                "pa1_v2_replacement_008": 7,
            },
        )
        expected_origins = self.summary["per_scenario_prediction_counts"]
        for scenario, counts in expected_origins.items():
            for horizon in (1, 3):
                observed = int(
                    (self.predictions[horizon].scenario_id == scenario).sum()
                )
                self.assertEqual(observed, counts[f"H{horizon}"])

    def test_no_post_test_adaptation_or_residual_filtering(self) -> None:
        self.assertFalse(
            any(self.summary["model_changes"].values())
        )
        self.assertFalse(
            self.summary["predictions_or_residuals_used_for_origin_selection"]
        )
        self.assertFalse(
            self.summary["secondary_diagnostics"]
            ["used_for_model_selection_tuning_exclusion_or_reweighting"]
        )
        self.assertFalse(self.summary["macro_r2"]["reported"])

    def test_evaluator_uses_assigned_actions_and_no_training_path(self) -> None:
        self.assertEqual(
            self.contract["action_columns"],
            [
                "assigned_pump_duty_fraction",
                "assigned_fan_duty_fraction",
                "assigned_grow_light_duty_fraction",
            ],
        )
        source = Path(evaluation.__file__).read_text(encoding="utf-8")
        for forbidden in (
            "fit_transform(",
            "scaler.fit(",
            "model.fit(",
            "optimizer.step(",
        ):
            self.assertNotIn(forbidden, source)
        self.assertEqual(
            self.summary["inference_implementation"],
            "artifacts/frozen_gruresidual_v2_1/inference.py::GreenhouseForecaster.predict",
        )


if __name__ == "__main__":
    unittest.main()
