from __future__ import annotations

import ast
from pathlib import Path
import tempfile
import unittest

import numpy as np

from build_readable_dataset_release import (
    ACTION_COLUMNS,
    MODEL_TRANSITION_COLUMNS,
    OUTPUT_FILES,
    SENSOR_ACTION_COLUMNS,
    SOURCE_CSV,
    STATE_START_COLUMNS,
    TARGET_COLUMNS,
    ReadableReleaseError,
    build_release,
    load_source,
    make_views,
    sha256_file,
    validate_release,
    validate_views,
)


ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = ROOT / "TARGETED_INTERVENTION_DATASET_V2"
BUILDER_PATH = ROOT / "build_readable_dataset_release.py"


class ReadableDatasetReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.source_hash_before = sha256_file(SOURCE_ROOT / SOURCE_CSV)
        cls.source, cls.source_manifest = load_source(SOURCE_ROOT)
        cls.views = make_views(cls.source)

    def test_01_builder_does_not_import_simulator(self) -> None:
        tree = ast.parse(BUILDER_PATH.read_text(encoding="utf-8"))
        imported_roots = {
            alias.name.split(".")[0]
            for node in ast.walk(tree)
            if isinstance(node, ast.Import)
            for alias in node.names
        }
        imported_roots.update(
            node.module.split(".")[0]
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module
        )
        self.assertTrue(
            imported_roots.isdisjoint(
                {
                    "physics",
                    "targeted_intervention_generation_v2",
                    "targeted_intervention_full_b3",
                }
            )
        )

    def test_02_compact_schemas_have_expected_width(self) -> None:
        self.assertEqual(len(MODEL_TRANSITION_COLUMNS), 19)
        self.assertEqual(len(SENSOR_ACTION_COLUMNS), 12)
        self.assertEqual(len(STATE_START_COLUMNS), 5)
        self.assertEqual(len(ACTION_COLUMNS), 3)
        self.assertEqual(len(TARGET_COLUMNS), 5)

    def test_03_projection_invariants_pass(self) -> None:
        validate_views(self.source, self.views)

    def test_04_all_row_level_views_preserve_row_count(self) -> None:
        for name in (
            "01_model_transitions.csv",
            "02_sensor_action_view.csv",
            "04_row_quality.csv",
            "05_interval_audit.csv",
        ):
            self.assertEqual(len(self.views[name]), 20_160)

    def test_05_run_table_has_one_row_per_run(self) -> None:
        runs = self.views["03_runs.csv"]
        self.assertEqual(len(runs), 168)
        self.assertTrue(runs["run_id"].is_unique)

    def test_06_model_numeric_values_are_exact_projections(self) -> None:
        model = self.views["01_model_transitions.csv"]
        for column in (*STATE_START_COLUMNS, *ACTION_COLUMNS, *TARGET_COLUMNS):
            self.assertTrue(
                np.array_equal(
                    self.source[column].to_numpy(),
                    model[column].to_numpy(),
                    equal_nan=True,
                )
            )

    def test_07_sensor_view_is_explicitly_synthetic(self) -> None:
        sensor = self.views["02_sensor_action_view.csv"]
        self.assertEqual(set(sensor["source_type"]), {"synthetic_targeted_intervention_v2"})

    def test_08_full_package_build_and_validation(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            temporary_path = Path(temporary)
            release = temporary_path / "release"
            staging = temporary_path / ".release.staging"
            manifest = build_release(SOURCE_ROOT, release, staging)
            self.assertEqual(tuple(sorted(path.name for path in release.iterdir())), tuple(sorted(OUTPUT_FILES)))
            self.assertEqual(manifest["source_row_count"], 20_160)
            self.assertFalse(manifest["scientific_values_modified"])

            result = validate_release(release, SOURCE_ROOT)
            self.assertEqual(result["status"], "PASS")
            self.assertEqual(result["model_transition_columns"], 19)
            self.assertEqual(result["sensor_action_columns"], 12)

            with self.assertRaises(ReadableReleaseError):
                build_release(SOURCE_ROOT, release, staging)

    def test_09_source_release_is_unchanged(self) -> None:
        self.assertEqual(sha256_file(SOURCE_ROOT / SOURCE_CSV), self.source_hash_before)


if __name__ == "__main__":
    unittest.main()
