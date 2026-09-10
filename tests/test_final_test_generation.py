"""Read-only checks for the locked FINAL TEST dataset-generation stage."""

from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import unittest

import numpy as np
import pandas as pd

from action_conditioned_data_contract_v2 import ASSIGNED_PLAN_COLUMNS
from targeted_v2_release_contract import COLUMN_ORDER, schema_contract


ROOT = Path(__file__).resolve().parents[1]
DESIGN_PATH = ROOT / "docs" / "final_test" / "FINAL_TEST_DESIGN_MANIFEST.json"
PROTOCOL_PATH = ROOT / "docs" / "final_test" / "FINAL_TEST_PROTOCOL.md"
DISCLOSURE_PATH = ROOT / "docs" / "final_test" / "FINAL_TEST_DISCLOSURE_RECORD.json"
OUTPUT_ROOT = ROOT / "artifacts" / "final_independent_test_v1"
MANIFEST_PATH = OUTPUT_ROOT / "02_test_manifest.json"
STATUS_PATH = OUTPUT_ROOT / "context_generation_status.csv"
TEST_PATH = OUTPUT_ROOT / "01_test.parquet"
GENERATOR_PATH = ROOT / "final_test_generation.py"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class FinalTestGenerationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.design = json.loads(DESIGN_PATH.read_text(encoding="utf-8"))
        cls.disclosure = json.loads(DISCLOSURE_PATH.read_text(encoding="utf-8"))
        cls.manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        cls.statuses = pd.read_csv(STATUS_PATH, keep_default_na=False)
        cls.frame = pd.read_parquet(TEST_PATH, engine="pyarrow")

    def test_design_and_protocol_remain_locked(self) -> None:
        self.assertEqual(
            sha256(DESIGN_PATH),
            "7c88eea155186015fffaa3ebd7b847bf4861472af2efc29ad57da190ed75b982",
        )
        self.assertEqual(sha256(PROTOCOL_PATH), self.disclosure["protocol_sha256"])
        self.assertEqual(
            self.disclosure["design_freeze_commit"],
            "558d8d7c246cf190d0640da8115af42cc0125703",
        )

    def test_disclosure_precedes_test_generation(self) -> None:
        disclosure = datetime.fromisoformat(self.disclosure["disclosure_timestamp_utc"])
        generated = datetime.fromisoformat(self.manifest["created_at_utc"])
        self.assertLess(disclosure, generated)
        self.assertEqual(
            self.disclosure["statement"],
            "FINAL TEST data first accessed after pre-disclosure design freeze",
        )
        self.assertFalse(self.disclosure["model_inference_executed"])
        self.assertFalse(self.disclosure["model_metrics_observed"])

    def test_all_48_predeclared_contexts_are_accounted_for(self) -> None:
        self.assertEqual(len(self.statuses), 48)
        self.assertFalse(self.statuses.duplicated(["scenario_id", "score_start"]).any())
        expected = {
            (scenario, score_start)
            for scenario in self.design["held_out_scenario_ids"]
            for score_start in self.design["score_starts"]
        }
        actual = set(zip(self.statuses.scenario_id, self.statuses.score_start, strict=True))
        self.assertEqual(actual, expected)
        self.assertEqual(
            set(self.statuses.generation_status),
            {"SUCCESS", "DESIGN_CONTEXT_GENERATION_FAILURE"},
        )

    def test_failures_are_not_substituted_or_partially_persisted(self) -> None:
        failed = self.statuses.loc[
            self.statuses.generation_status == "DESIGN_CONTEXT_GENERATION_FAILURE"
        ]
        self.assertEqual(len(failed), 27)
        for column in (
            "generated_runs",
            "generated_pairs",
            "generated_rows",
            "generated_scored_rows",
        ):
            self.assertTrue(failed[column].eq(0).all())
        self.assertTrue(self.manifest["failure_policy"]["no_substitution_performed"])
        self.assertEqual(self.manifest["validation"]["no_substitution"], "PASS")

    def test_counts_are_exactly_derived_from_successful_contexts(self) -> None:
        successful = int(self.statuses.generation_status.eq("SUCCESS").sum())
        self.assertEqual(successful, 21)
        self.assertEqual(
            self.manifest["counts"],
            {
                "run_count": successful * 7,
                "pair_count": successful * 6,
                "row_count": successful * 7 * 120,
                "scored_row_count": successful * 7 * 48,
                "rows_per_run_distribution": {"120": successful * 7},
                "scored_rows_per_run_distribution": {"48": successful * 7},
            },
        )

    def test_heldout_and_temporal_isolation(self) -> None:
        heldout = set(self.design["held_out_scenario_ids"])
        development = set(
            self.manifest["scope"]["development_scenario_ids_excluded"]
        )
        observed = set(self.frame.scenario_id.astype(str))
        self.assertTrue(observed.issubset(heldout))
        self.assertFalse(observed & development)
        self.assertEqual(set(self.frame.split.astype(str)), {"TEST"})
        starts = pd.to_datetime(self.frame.timestamp_start)
        ends = pd.to_datetime(self.frame.timestamp_end)
        self.assertTrue(starts.dt.year.eq(2025).all())
        self.assertTrue(ends.dt.year.eq(2025).all())
        self.assertFalse(self.manifest["scope"]["year_2024_used_as_simulation_forcing"])
        self.assertFalse(self.manifest["scope"]["year_2026_used"])

    def test_schema_numeric_and_action_contract(self) -> None:
        contract = schema_contract()
        self.assertEqual(tuple(self.frame.columns), tuple(COLUMN_ORDER))
        self.assertEqual(
            self.manifest["schema"]["schema_fingerprint"],
            contract["schema_fingerprint"],
        )
        self.assertEqual(
            contract["schema_fingerprint"],
            "be75548ae798ad86acd402cbf9695de0db9747c7633c0a5b28828fa25a2bad20",
        )
        numeric = self.frame.select_dtypes(include=[np.number]).to_numpy(dtype=float)
        self.assertTrue(np.isfinite(numeric).all())
        self.assertFalse(self.frame.isna().any().any())
        for column in ASSIGNED_PLAN_COLUMNS:
            self.assertTrue(self.frame[column].between(0.0, 1.0).all())

    def test_run_lifecycle_and_boundaries(self) -> None:
        self.assertFalse(self.frame.duplicated(["run_id", "timestamp_start"]).any())
        for _, group in self.frame.groupby("run_id", sort=False):
            ordered = group.sort_values("timestamp_start").reset_index(drop=True)
            self.assertEqual(len(ordered), 120)
            self.assertEqual(ordered.is_scored.astype(int).tolist(), [0] * 72 + [1] * 48)
            times = pd.to_datetime(ordered.timestamp_start)
            self.assertTrue(times.diff().dropna().eq(pd.Timedelta(hours=1)).all())
            self.assertGreaterEqual(int(np.flatnonzero(ordered.is_scored.to_numpy())[0]), 24)
            for local in range(46):
                origin = 72 + local
                self.assertEqual(times.iloc[origin + 2] - times.iloc[origin], timedelta(hours=2))

    def test_artifact_hashes_match_manifest(self) -> None:
        for filename, expected in self.manifest["hashes"].items():
            self.assertEqual(sha256(OUTPUT_ROOT / filename), expected)
        self.assertEqual(sha256(TEST_PATH), self.manifest["hashes"]["01_test.parquet"])

    def test_active_config_and_frozen_bundle_are_unchanged(self) -> None:
        self.assertEqual(
            sha256(ROOT / "targeted_intervention_v2.yaml"),
            "058090c60f7723e174311b349711b7b5b92e8e606c97cde22512ed1b1e64c610",
        )
        frozen = self.design["frozen_model"]
        bundle = ROOT / frozen["bundle"]
        self.assertEqual(
            sha256(bundle / "models" / "forecast_h1.onnx"),
            frozen["forecast_h1_onnx_sha256"],
        )
        self.assertEqual(
            sha256(bundle / "models" / "forecast_h3.onnx"),
            frozen["forecast_h3_onnx_sha256"],
        )

    def test_model_boundary_is_unopened(self) -> None:
        boundary = self.manifest["model_boundary"]
        self.assertFalse(boundary["model_inference_executed"])
        self.assertFalse(boundary["predictions_produced"])
        self.assertFalse(boundary["model_metrics_observed"])
        self.assertFalse(boundary["retraining_executed"])
        self.assertFalse(boundary["retuning_executed"])
        self.assertFalse(boundary["model_reselection_executed"])
        for name in (
            "03_predictions_h1.csv",
            "04_predictions_h3.csv",
            "05_metrics_by_target.csv",
            "06_summary.json",
            "07_FINAL_TEST_REPORT.md",
        ):
            self.assertFalse((OUTPUT_ROOT / name).exists())
        source = GENERATOR_PATH.read_text(encoding="utf-8")
        for forbidden in ("onnxruntime", "GreenhouseForecaster", "mean_absolute_error", "r2_score"):
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
