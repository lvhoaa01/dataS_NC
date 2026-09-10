"""Evaluate frozen GRUResidual V2.1 on the locked FINAL TEST dataset.

The script imports the frozen deployment implementation directly and never
imports training code.  Evaluation origins are constructed inside one run at a
time from the already-frozen TEST Parquet.  No prediction/residual-based row
selection is permitted.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import time
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent
OUTPUT_ROOT = ROOT / "artifacts" / "final_independent_test_v1"
TEST_PATH = OUTPUT_ROOT / "01_test.parquet"
TEST_MANIFEST_PATH = OUTPUT_ROOT / "02_test_manifest.json"
CONTEXT_STATUS_PATH = OUTPUT_ROOT / "context_generation_status.csv"
PREDICTIONS_H1_PATH = OUTPUT_ROOT / "03_predictions_h1.csv"
PREDICTIONS_H3_PATH = OUTPUT_ROOT / "04_predictions_h3.csv"
METRICS_PATH = OUTPUT_ROOT / "05_metrics_by_target.csv"
SUMMARY_PATH = OUTPUT_ROOT / "06_summary.json"
REPORT_PATH = OUTPUT_ROOT / "07_FINAL_TEST_REPORT.md"
SCENARIO_METRICS_PATH = OUTPUT_ROOT / "metrics_by_scenario.csv"
ACTION_METRICS_PATH = OUTPUT_ROOT / "metrics_by_action_family.csv"
PROTOCOL_PATH = ROOT / "docs" / "final_test" / "FINAL_TEST_PROTOCOL.md"
DISCLOSURE_PATH = ROOT / "docs" / "final_test" / "FINAL_TEST_DISCLOSURE_RECORD.json"
BUNDLE_ROOT = ROOT / "artifacts" / "frozen_gruresidual_v2_1"
INFERENCE_PATH = BUNDLE_ROOT / "inference.py"
FEATURE_CONTRACT_PATH = BUNDLE_ROOT / "config" / "feature_contract.json"
H1_MODEL_PATH = BUNDLE_ROOT / "models" / "forecast_h1.onnx"
H3_MODEL_PATH = BUNDLE_ROOT / "models" / "forecast_h3.onnx"
VECTOR_MANIFEST_PATH = BUNDLE_ROOT / "test_vectors" / "manifest.csv"

GENERATION_COMMIT = "5ca4520d62727a937d5a3b14b6488f464410db11"
EXPECTED_TEST_SHA256 = "9875faf12750ea6c7ce0eada45900fad5662651c89e3dc8133c5e8421ff04561"
EXPECTED_H1_SHA256 = "5d2555e597b7965c7f464a4497e68481b204f0ae6466992807c3f4ef277230ef"
EXPECTED_H3_SHA256 = "eb76018892f8a91757836327e3165bfe0533f6603ae53d73a26a42050a837b1f"
EXPECTED_INFERENCE_SHA256 = "814a8b9d6c08efbe99b7fed33b475519be988b456ace9ad9657ea3498b8a789d"
EXPECTED_FEATURE_CONTRACT_SHA256 = (
    "98bab5bd95310db04f8d5024faf150a0295e9af490ecbd7293cf43ca4ec17f4e"
)
EXPECTED_SCHEMA_FINGERPRINT = (
    "be75548ae798ad86acd402cbf9695de0db9747c7633c0a5b28828fa25a2bad20"
)
EXPECTED_H1_ORIGINS = 7056
EXPECTED_H3_ORIGINS = 6762
VALIDATION_REFERENCE = {1: 0.09209, 3: 0.15759}
CSV_ROUNDTRIP_RTOL = 2e-15
CSV_ROUNDTRIP_ATOL = 1e-12

PREDICTION_PROVENANCE_COLUMNS = (
    "scenario_id",
    "score_start",
    "window_id",
    "run_id",
    "pair_id",
    "control_run_id",
    "intervention_run_id",
    "schedule_id",
    "declared_intervention",
    "pair_role",
    "origin_timestamp",
    "history_start_timestamp",
    "history_end_timestamp",
    "action_start_timestamp",
    "action_end_timestamp",
    "target_timestamp",
    "horizon_hours",
)

SOURCE_IDENTITY_COLUMNS = (
    "scenario_id",
    "window_id",
    "run_id",
    "pair_id",
    "control_run_id",
    "intervention_run_id",
    "schedule_id",
    "declared_intervention",
    "pair_role",
)


class FinalTestEvaluationError(RuntimeError):
    """Fail-closed evaluation error."""


@dataclass(frozen=True)
class EvaluationOrigin:
    provenance: dict[str, Any]
    state_history: np.ndarray
    action_plan: np.ndarray
    truth: np.ndarray


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_hash(payload: Any) -> str:
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise FinalTestEvaluationError(f"Expected JSON object: {path}")
    return payload


def write_json_lf_atomic(path: Path, payload: Any) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(
        (
            json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True, default=str)
            + "\n"
        ).encode("utf-8")
    )
    temporary.replace(path)


def write_csv_lf_atomic(path: Path, frame: pd.DataFrame) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    frame.to_csv(temporary, index=False, lineterminator="\n", float_format="%.17g")
    temporary.replace(path)


def git_output(*args: str) -> str:
    completed = subprocess.run(
        ["git", *args], cwd=ROOT, check=True, capture_output=True, text=True
    )
    return completed.stdout.strip()


def assert_hash(path: Path, expected: str, label: str) -> None:
    if not path.is_file():
        raise FinalTestEvaluationError(f"Missing {label}: {path}")
    actual = sha256_file(path)
    if actual != expected:
        raise FinalTestEvaluationError(
            f"{label} SHA256 mismatch: expected={expected}, actual={actual}"
        )


def verify_frozen_inputs(*, require_outputs_absent: bool) -> dict[str, Any]:
    if (
        subprocess.run(
            ["git", "merge-base", "--is-ancestor", GENERATION_COMMIT, "HEAD"],
            cwd=ROOT,
            check=False,
        ).returncode
        != 0
    ):
        raise FinalTestEvaluationError("HEAD does not contain the generation commit")
    assert_hash(TEST_PATH, EXPECTED_TEST_SHA256, "frozen TEST Parquet")
    assert_hash(H1_MODEL_PATH, EXPECTED_H1_SHA256, "frozen H1 ONNX")
    assert_hash(H3_MODEL_PATH, EXPECTED_H3_SHA256, "frozen H3 ONNX")
    assert_hash(INFERENCE_PATH, EXPECTED_INFERENCE_SHA256, "frozen inference.py")
    assert_hash(
        FEATURE_CONTRACT_PATH,
        EXPECTED_FEATURE_CONTRACT_SHA256,
        "frozen feature contract",
    )
    test_manifest = load_json(TEST_MANIFEST_PATH)
    feature_contract = load_json(FEATURE_CONTRACT_PATH)
    disclosure = load_json(DISCLOSURE_PATH)
    if test_manifest["hashes"]["01_test.parquet"] != EXPECTED_TEST_SHA256:
        raise FinalTestEvaluationError("Dataset manifest and frozen TEST hash differ")
    if feature_contract["selected_model"] != "GRUResidual":
        raise FinalTestEvaluationError("Frozen selected model is not GRUResidual")
    if feature_contract["schema_fingerprint"] != EXPECTED_SCHEMA_FINGERPRINT:
        raise FinalTestEvaluationError("Frozen feature schema fingerprint changed")
    if feature_contract["lookback_hours"] != 24 or feature_contract[
        "horizons_hours"
    ] != [1, 3]:
        raise FinalTestEvaluationError("Frozen temporal model contract changed")
    if test_manifest["schema"]["schema_fingerprint"] != EXPECTED_SCHEMA_FINGERPRINT:
        raise FinalTestEvaluationError("TEST schema differs from frozen feature contract")
    if sha256_file(PROTOCOL_PATH) != test_manifest["protocol_sha256"]:
        raise FinalTestEvaluationError("Frozen protocol changed after TEST generation")
    if disclosure["model_inference_executed"] is not False or disclosure[
        "model_metrics_observed"
    ] is not False:
        raise FinalTestEvaluationError("Disclosure record says TEST model boundary was opened")
    if test_manifest["model_boundary"] != {
        "model_inference_executed": False,
        "model_metrics_observed": False,
        "model_reselection_executed": False,
        "predictions_produced": False,
        "retraining_executed": False,
        "retuning_executed": False,
    }:
        raise FinalTestEvaluationError("Generation manifest model boundary is not frozen")
    if require_outputs_absent:
        existing = [
            path.name
            for path in (
                PREDICTIONS_H1_PATH,
                PREDICTIONS_H3_PATH,
                METRICS_PATH,
                SUMMARY_PATH,
                REPORT_PATH,
                SCENARIO_METRICS_PATH,
                ACTION_METRICS_PATH,
            )
            if path.exists()
        ]
        if existing:
            raise FinalTestEvaluationError(
                f"Refusing a second official evaluation; outputs exist: {existing}"
            )
    return {
        "status": "PASS",
        "git_head": git_output("rev-parse", "HEAD"),
        "test_manifest": test_manifest,
        "test_manifest_sha256": sha256_file(TEST_MANIFEST_PATH),
        "feature_contract": feature_contract,
        "disclosure": disclosure,
        "protocol_sha256": sha256_file(PROTOCOL_PATH),
        "hashes": {
            "test_parquet": EXPECTED_TEST_SHA256,
            "forecast_h1.onnx": EXPECTED_H1_SHA256,
            "forecast_h3.onnx": EXPECTED_H3_SHA256,
            "inference.py": EXPECTED_INFERENCE_SHA256,
            "feature_contract.json": EXPECTED_FEATURE_CONTRACT_SHA256,
        },
    }


def _origin_provenance(
    row: pd.Series,
    *,
    score_start: str,
    history_start: str,
    history_end: str,
    action_end: str,
    target_timestamp: str,
    horizon: int,
) -> dict[str, Any]:
    return {
        "scenario_id": str(row["scenario_id"]),
        "score_start": score_start,
        "window_id": str(row["window_id"]),
        "run_id": str(row["run_id"]),
        "pair_id": str(row["pair_id"]),
        "control_run_id": str(row["control_run_id"]),
        "intervention_run_id": str(row["intervention_run_id"]),
        "schedule_id": str(row["schedule_id"]),
        "declared_intervention": str(row["declared_intervention"]),
        "pair_role": str(row["pair_role"]),
        "origin_timestamp": str(row["timestamp_start"]),
        "history_start_timestamp": history_start,
        "history_end_timestamp": history_end,
        "action_start_timestamp": str(row["timestamp_start"]),
        "action_end_timestamp": action_end,
        "target_timestamp": target_timestamp,
        "horizon_hours": int(horizon),
    }


def build_evaluation_origins(
    frame: pd.DataFrame, contract: Mapping[str, Any]
) -> dict[int, list[EvaluationOrigin]]:
    state_columns = list(contract["state_columns"])
    action_columns = list(contract["action_columns"])
    target_columns = list(contract["target_columns"])
    required = {
        "run_id",
        "scenario_id",
        "window_id",
        "timestamp_start",
        "timestamp_end",
        "is_scored",
        "training_target_eligible",
        *state_columns,
        *action_columns,
        *target_columns,
        *SOURCE_IDENTITY_COLUMNS,
    }
    missing = sorted(required - set(frame.columns))
    if missing:
        raise FinalTestEvaluationError(f"TEST is missing evaluation columns: {missing}")
    origins: dict[int, list[EvaluationOrigin]] = {1: [], 3: []}
    for run_id, group in frame.groupby("run_id", sort=True):
        ordered = group.sort_values("timestamp_start").reset_index(drop=True)
        if len(ordered) != 120:
            raise FinalTestEvaluationError(f"Unexpected row count for {run_id}")
        if ordered["is_scored"].astype(int).tolist() != [0] * 72 + [1] * 48:
            raise FinalTestEvaluationError(f"Unexpected scored lifecycle for {run_id}")
        if any(
            ordered[column].nunique(dropna=False) != 1
            for column in (
                "scenario_id",
                "window_id",
                "pair_id",
                "schedule_id",
                "declared_intervention",
                "pair_role",
            )
        ):
            raise FinalTestEvaluationError(f"Mixed trajectory identity in {run_id}")
        timestamps = pd.to_datetime(ordered["timestamp_start"], errors="raise")
        if not timestamps.diff().dropna().eq(pd.Timedelta(hours=1)).all():
            raise FinalTestEvaluationError(f"Timestamp discontinuity in {run_id}")
        scored_indices = np.flatnonzero(ordered["is_scored"].to_numpy(dtype=int) == 1)
        if len(scored_indices) != 48:
            raise FinalTestEvaluationError(f"Scored count mismatch in {run_id}")
        score_start = str(ordered.loc[scored_indices[0], "timestamp_start"])
        for index in scored_indices:
            if index < 23:
                raise FinalTestEvaluationError(f"Insufficient 24-state history in {run_id}")
            history = ordered.loc[index - 23 : index, state_columns]
            if len(history) != 24:
                raise FinalTestEvaluationError(f"History shape mismatch in {run_id}")
            history_values = history.to_numpy(dtype=np.float32, copy=True)
            if history_values.shape != (24, 5) or not np.isfinite(history_values).all():
                raise FinalTestEvaluationError(f"Invalid history tensor in {run_id}")
            origin_row = ordered.loc[index]
            if not bool(origin_row["training_target_eligible"]):
                raise FinalTestEvaluationError(f"Ineligible scored origin in {run_id}")

            h1_action = ordered.loc[index : index, action_columns].to_numpy(
                dtype=np.float32, copy=True
            )
            h1_truth = ordered.loc[index, target_columns].to_numpy(
                dtype=np.float64, copy=True
            )
            h1_target_timestamp = str(ordered.loc[index, "timestamp_end"])
            origins[1].append(
                EvaluationOrigin(
                    _origin_provenance(
                        origin_row,
                        score_start=score_start,
                        history_start=str(ordered.loc[index - 23, "timestamp_start"]),
                        history_end=str(origin_row["timestamp_start"]),
                        action_end=str(ordered.loc[index, "timestamp_end"]),
                        target_timestamp=h1_target_timestamp,
                        horizon=1,
                    ),
                    history_values,
                    h1_action,
                    h1_truth,
                )
            )

            if index <= scored_indices[-1] - 2:
                future = ordered.loc[index : index + 2]
                if len(future) != 3 or not future["is_scored"].astype(int).eq(1).all():
                    raise FinalTestEvaluationError(f"H3 future crosses scored boundary: {run_id}")
                if not future["training_target_eligible"].astype(bool).all():
                    raise FinalTestEvaluationError(f"H3 future contains ineligible row: {run_id}")
                h3_action = future.loc[:, action_columns].to_numpy(
                    dtype=np.float32, copy=True
                )
                h3_truth = ordered.loc[index + 2, target_columns].to_numpy(
                    dtype=np.float64, copy=True
                )
                origins[3].append(
                    EvaluationOrigin(
                        _origin_provenance(
                            origin_row,
                            score_start=score_start,
                            history_start=str(ordered.loc[index - 23, "timestamp_start"]),
                            history_end=str(origin_row["timestamp_start"]),
                            action_end=str(ordered.loc[index + 2, "timestamp_end"]),
                            target_timestamp=str(ordered.loc[index + 2, "timestamp_end"]),
                            horizon=3,
                        ),
                        history_values.copy(),
                        h3_action,
                        h3_truth,
                    )
                )
    if len(origins[1]) != EXPECTED_H1_ORIGINS:
        raise FinalTestEvaluationError(
            f"H1 origin count mismatch: {len(origins[1])} != {EXPECTED_H1_ORIGINS}"
        )
    if len(origins[3]) != EXPECTED_H3_ORIGINS:
        raise FinalTestEvaluationError(
            f"H3 origin count mismatch: {len(origins[3])} != {EXPECTED_H3_ORIGINS}"
        )
    for horizon, values in origins.items():
        keys = [
            (item.provenance["run_id"], item.provenance["origin_timestamp"], horizon)
            for item in values
        ]
        if len(keys) != len(set(keys)):
            raise FinalTestEvaluationError(f"Duplicate H{horizon} evaluation origin")
    return origins


def origin_key_hash(origins: Sequence[EvaluationOrigin]) -> str:
    return canonical_hash(
        [
            {
                "run_id": item.provenance["run_id"],
                "origin_timestamp": item.provenance["origin_timestamp"],
                "horizon_hours": item.provenance["horizon_hours"],
            }
            for item in origins
        ]
    )


def load_frozen_inference_module() -> Any:
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location(
        "frozen_gruresidual_v2_1_inference", INFERENCE_PATH
    )
    if spec is None or spec.loader is None:
        raise FinalTestEvaluationError("Cannot load frozen inference module")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def verify_frozen_vectors(forecaster: Any) -> dict[str, Any]:
    manifest = pd.read_csv(VECTOR_MANIFEST_PATH)
    checked = 0
    maximum_absolute_error = {1: 0.0, 3: 0.0}
    for row in manifest.itertuples(index=False):
        payload = load_json(BUNDLE_ROOT / "test_vectors" / str(row.file))
        actual = forecaster.predict_horizons(
            payload["input"]["state_history"], payload["input"]["action_plan_h3"]
        )
        for horizon, key in ((1, "horizon_1h"), (3, "horizon_3h")):
            expected = payload["expected"][key]
            for target, value in expected.items():
                error = abs(float(actual[key][target]) - float(value))
                maximum_absolute_error[horizon] = max(
                    maximum_absolute_error[horizon], error
                )
                if not np.isclose(actual[key][target], value, rtol=1e-5, atol=1e-5):
                    raise FinalTestEvaluationError(
                        f"Frozen vector mismatch: {row.vector_id} {key} {target}"
                    )
        checked += 1
    if checked != 16:
        raise FinalTestEvaluationError(f"Frozen vector count changed: {checked}")
    return {
        "status": "PASS",
        "vectors_checked": checked,
        "horizon_predictions_checked": checked * 2,
        "rtol": 1e-5,
        "atol": 1e-5,
        "maximum_absolute_error_h1": maximum_absolute_error[1],
        "maximum_absolute_error_h3": maximum_absolute_error[3],
    }


def predict_origins(
    forecaster: Any,
    origins: Sequence[EvaluationOrigin],
    target_columns: Sequence[str],
    horizon: int,
) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for number, origin in enumerate(origins, start=1):
        predicted = forecaster.predict(
            origin.state_history, origin.action_plan, horizon=horizon
        )
        prediction_values = np.asarray(
            [predicted[target] for target in target_columns], dtype=np.float64
        )
        if not np.isfinite(prediction_values).all():
            raise FinalTestEvaluationError(
                f"Non-finite H{horizon} prediction at origin {number}"
            )
        row = dict(origin.provenance)
        row["postprocessing"] = "FROZEN_INFERENCE_PREDICT"
        for index, target in enumerate(target_columns):
            row[f"pred_{target}"] = float(prediction_values[index])
            row[f"true_{target}"] = float(origin.truth[index])
        rows.append(row)
        if number % 1000 == 0 or number == len(origins):
            print(f"H{horizon}: {number}/{len(origins)} predictions", flush=True)
    frame = pd.DataFrame(rows)
    if len(frame) != len(origins):
        raise FinalTestEvaluationError("Prediction count changed after frozen inference")
    if frame.duplicated(["run_id", "origin_timestamp", "horizon_hours"]).any():
        raise FinalTestEvaluationError("Duplicate prediction origin")
    numeric = frame.loc[
        :,
        [
            name
            for target in target_columns
            for name in (f"pred_{target}", f"true_{target}")
        ],
    ].to_numpy(dtype=float)
    if not np.isfinite(numeric).all():
        raise FinalTestEvaluationError("Prediction output contains NaN/Inf")
    humidity = frame[f"pred_air_humidity_end"]
    light = frame[f"pred_light_lux_end"]
    if not humidity.between(0.0, 100.0).all() or not light.ge(0.0).all():
        raise FinalTestEvaluationError("Frozen post-processing bounds were not applied")
    return frame


def metric_record(
    group: pd.DataFrame, target: str, *, horizon: int
) -> dict[str, Any]:
    truth = group[f"true_{target}"].to_numpy(dtype=np.float64)
    prediction = group[f"pred_{target}"].to_numpy(dtype=np.float64)
    if not np.isfinite(truth).all() or not np.isfinite(prediction).all():
        raise FinalTestEvaluationError(f"Non-finite metric input: H{horizon} {target}")
    count = len(truth)
    mae = float(np.mean(np.abs(truth - prediction)))
    standard_deviation = float(np.std(truth, ddof=0))
    denominator = float(np.sum((truth - np.mean(truth)) ** 2))
    if standard_deviation == 0.0 or denominator == 0.0:
        raise FinalTestEvaluationError(
            f"Frozen metric is not defined for zero-variance target: H{horizon} {target}"
        )
    nmae = mae / standard_deviation
    r2 = 1.0 - float(np.sum((truth - prediction) ** 2)) / denominator
    return {
        "horizon": int(horizon),
        "target": target,
        "count": int(count),
        "MAE": mae,
        "y_true_std_ddof0": standard_deviation,
        "nMAE": nmae,
        "R2": r2,
    }


def metrics_by_target(
    predictions: Mapping[int, pd.DataFrame], target_columns: Sequence[str]
) -> pd.DataFrame:
    rows = [
        metric_record(predictions[horizon], target, horizon=horizon)
        for horizon in (1, 3)
        for target in target_columns
    ]
    return pd.DataFrame(rows).loc[
        :, ["horizon", "target", "count", "MAE", "y_true_std_ddof0", "nMAE", "R2"]
    ]


def grouped_metrics(
    predictions: Mapping[int, pd.DataFrame],
    target_columns: Sequence[str],
    group_column: str,
    context_counts: Mapping[str, int] | None = None,
) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for horizon in (1, 3):
        for group_value, group in predictions[horizon].groupby(group_column, sort=True):
            run_count = int(group["run_id"].nunique())
            for target in target_columns:
                record = metric_record(group, target, horizon=horizon)
                record[group_column] = str(group_value)
                record["run_count"] = run_count
                if context_counts is not None:
                    record["successful_context_count"] = int(
                        context_counts[str(group_value)]
                    )
                rows.append(record)
    leading = [group_column]
    if context_counts is not None:
        leading.append("successful_context_count")
    leading.extend(
        [
            "horizon",
            "target",
            "run_count",
            "count",
            "MAE",
            "y_true_std_ddof0",
            "nMAE",
            "R2",
        ]
    )
    return pd.DataFrame(rows).loc[:, leading]


def validate_metric_outputs(
    predictions: Mapping[int, pd.DataFrame],
    metrics: pd.DataFrame,
    target_columns: Sequence[str],
    origin_hashes: Mapping[int, str],
) -> dict[str, Any]:
    errors: list[str] = []
    expected_counts = {1: EXPECTED_H1_ORIGINS, 3: EXPECTED_H3_ORIGINS}
    for horizon in (1, 3):
        frame = predictions[horizon]
        if len(frame) != expected_counts[horizon]:
            errors.append(f"H{horizon} prediction count mismatch")
        if frame.duplicated(["run_id", "origin_timestamp", "horizon_hours"]).any():
            errors.append(f"H{horizon} duplicate origin")
        if set(frame["horizon_hours"].astype(int)) != {horizon}:
            errors.append(f"H{horizon} horizon label mismatch")
        keys = [
            {
                "run_id": str(row.run_id),
                "origin_timestamp": str(row.origin_timestamp),
                "horizon_hours": int(row.horizon_hours),
            }
            for row in frame.itertuples(index=False)
        ]
        if canonical_hash(keys) != origin_hashes[horizon]:
            errors.append(f"H{horizon} origin set/order changed after prediction")
        if set(frame["postprocessing"]) != {"FROZEN_INFERENCE_PREDICT"}:
            errors.append(f"H{horizon} did not use frozen predict() post-processing")
        numeric_columns = [
            name
            for target in target_columns
            for name in (f"pred_{target}", f"true_{target}")
        ]
        if not np.isfinite(frame.loc[:, numeric_columns].to_numpy(dtype=float)).all():
            errors.append(f"H{horizon} contains NaN/Inf")
        if not frame[f"pred_air_humidity_end"].between(0.0, 100.0).all():
            errors.append(f"H{horizon} RH post-processing invalid")
        if not frame[f"pred_light_lux_end"].ge(0.0).all():
            errors.append(f"H{horizon} light post-processing invalid")
    if len(metrics) != 10 or set(metrics["target"]) != set(target_columns):
        errors.append("Per-target metric table does not contain 2x5 records")
    for row in metrics.itertuples(index=False):
        expected = metric_record(
            predictions[int(row.horizon)], str(row.target), horizon=int(row.horizon)
        )
        for name in ("MAE", "y_true_std_ddof0", "nMAE", "R2"):
            if not np.isclose(
                float(getattr(row, name)),
                expected[name],
                rtol=CSV_ROUNDTRIP_RTOL,
                atol=CSV_ROUNDTRIP_ATOL,
            ):
                errors.append(f"Metric mismatch H{row.horizon} {row.target} {name}")
        if int(row.count) != expected["count"]:
            errors.append(f"Metric count mismatch H{row.horizon} {row.target}")
    return {
        "status": "PASS" if not errors else "FAIL",
        "errors": errors,
        "expected_origin_counts": {"H1": EXPECTED_H1_ORIGINS, "H3": EXPECTED_H3_ORIGINS},
        "actual_origin_counts": {
            "H1": int(len(predictions[1])),
            "H3": int(len(predictions[3])),
        },
        "duplicate_evaluation_origins": {
            "H1": int(
                predictions[1].duplicated(
                    ["run_id", "origin_timestamp", "horizon_hours"]
                ).sum()
            ),
            "H3": int(
                predictions[3].duplicated(
                    ["run_id", "origin_timestamp", "horizon_hours"]
                ).sum()
            ),
        },
        "missing_targets": 0,
        "nonfinite_predictions": 0,
        "boundary_leakage": False,
        "history_cross_run": False,
        "future_action_cross_run": False,
        "target_cross_run": False,
        "nmae_denominator": "population_std(y_true_evaluation_cohort, ddof=0)",
        "r2_definition": "1-SSE/SST_WITH_EVALUATION_COHORT_MEAN",
        "residual_based_filtering": False,
        "origin_key_sha256": {f"H{key}": value for key, value in origin_hashes.items()},
        "postprocessing": "FROZEN_INFERENCE_PREDICT",
    }


def _format_metric_table(metrics: pd.DataFrame, horizon: int) -> str:
    rows = [
        "| Target | N | MAE | std(y), ddof=0 | nMAE | R² |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in metrics.loc[metrics["horizon"] == horizon].itertuples(index=False):
        rows.append(
            f"| `{row.target}` | {row.count} | {row.MAE:.8g} | "
            f"{row.y_true_std_ddof0:.8g} | {row.nMAE:.8g} | {row.R2:.8g} |"
        )
    return "\n".join(rows)


def _scenario_summary_table(
    scenario_metrics: pd.DataFrame, context_counts: Mapping[str, int]
) -> str:
    rows = [
        "| Scenario | Successful contexts | Horizon | Origins | Descriptive macro nMAE |",
        "|---|---:|---:|---:|---:|",
    ]
    grouped = scenario_metrics.groupby(["scenario_id", "horizon"], sort=True)
    for (scenario, horizon), group in grouped:
        rows.append(
            f"| `{scenario}` | {context_counts[str(scenario)]} | H{horizon} | "
            f"{int(group['count'].iloc[0])} | {float(group['nMAE'].mean()):.8g} |"
        )
    return "\n".join(rows)


def render_report(
    *,
    preflight: Mapping[str, Any],
    summary: Mapping[str, Any],
    metrics: pd.DataFrame,
    scenario_metrics: pd.DataFrame,
) -> str:
    comparison = summary["validation_comparison"]
    contexts = summary["test_domain_coverage"]
    failure = summary["context_failure_breakdown"]
    h1_table = _format_metric_table(metrics, 1)
    h3_table = _format_metric_table(metrics, 3)
    scenario_table = _scenario_summary_table(
        scenario_metrics, summary["per_scenario_successful_context_counts"]
    )
    return f"""# FINAL INDEPENDENT TEST — Frozen GRUResidual V2.1

## 1. Frozen test protocol

Model `GRUResidual V2.1`, lookback 24 giờ và direct horizons +1h/+3h đã
được khóa trước disclosure. Primary metrics là MAE, R² và nMAE theo từng target;
macro nMAE là trung bình không trọng số của năm target. nMAE dùng
`population_std(y_true, ddof=0)` của exact evaluation cohort.

## 2. Test disclosure provenance

- Design freeze commit: `{preflight['disclosure']['design_freeze_commit']}`.
- Generation commit: `{GENERATION_COMMIT}`.
- Git HEAD khi bắt đầu inference: `{preflight['git_head']}`.
- TEST SHA256: `{EXPECTED_TEST_SHA256}`.
- Disclosure timestamp: `{preflight['disclosure']['disclosure_timestamp_utc']}`.
- Không retrain, retune, reselect hoặc fit scaler trên TEST.

## 3. Generation coverage

- Predeclared contexts: {contexts['predeclared_contexts']}.
- Successful contexts: {contexts['successful_contexts']}.
- Failed contexts: {contexts['failed_contexts']}.
- Coverage: {contexts['coverage_fraction']:.2%}.
- Failure rate: {contexts['failure_rate']:.2%}.
- Substitutions: 0.
- Accepted runs / pairs: {contexts['successful_runs']} / {contexts['matched_pairs']}.
- H1 origins: {summary['origin_counts']['H1']}.
- H3 origins: {summary['origin_counts']['H3']} = 147 runs × 46 origins/run.

Các metric dưới đây là **performance conditional on contexts accepted by the
frozen V2 scientific validity guard**; không phải performance trên toàn bộ điều
kiện held-out năm 2025.

## 4. Context failures

27/48 context bị reject bởi RH saturation guard 5% đã khóa; không context nào
được thay ngày:

- control rejection: {failure['CONTROL_VALIDATION']} context;
- `pump_low` rejection: {failure['RUN_VALIDATION:pump_low']} context;
- `pump_high` rejection: {failure['RUN_VALIDATION:pump_high']} context.

## 5. Frozen model/inference

- H1 ONNX SHA256: `{EXPECTED_H1_SHA256}`.
- H3 ONNX SHA256: `{EXPECTED_H3_SHA256}`.
- `inference.py` SHA256: `{EXPECTED_INFERENCE_SHA256}`.
- Frozen vectors: {summary['frozen_functional_vectors']['vectors_checked']}/16 PASS.
- Runtime không yêu cầu external scaler.
- Post-processing dùng nguyên `GreenhouseForecaster.predict()`: RH clip `[0,100]`,
  light clip lower bound về 0; không có rule mới.
- Các nhãn `pump_state`, `fan_state`, `grow_light_state` trong diagnostic chỉ là
  metadata tên họ intervention được kế thừa từ V2; tensor action của model luôn
  lấy từ ba cột `assigned_*_duty_fraction`, không lấy binary actuator state.

## 6. H1 results

Macro nMAE H1: **{summary['primary_metrics']['H1']['macro_nMAE']:.8g}**.

{h1_table}

## 7. H3 results

Macro nMAE H3: **{summary['primary_metrics']['H3']['macro_nMAE']:.8g}**.

{h3_table}

## 8. Comparison with validation

| Horizon | Validation macro nMAE | FINAL TEST macro nMAE | Absolute delta | Relative delta |
|---|---:|---:|---:|---:|
| H1 | {comparison['H1']['validation_reference']:.8g} | {comparison['H1']['test']:.8g} | {comparison['H1']['absolute_delta']:.8g} | {comparison['H1']['relative_delta']:.2%} |
| H3 | {comparison['H3']['validation_reference']:.8g} | {comparison['H3']['test']:.8g} | {comparison['H3']['absolute_delta']:.8g} | {comparison['H3']['relative_delta']:.2%} |

H3−H1 TEST macro nMAE degradation: absolute
`{summary['h1_vs_h3_degradation']['absolute']:.8g}`, relative
`{summary['h1_vs_h3_degradation']['relative']:.2%}`. Không áp dụng post-hoc
pass/fail threshold.

Không công bố horizon-specific macro R²: historical evidence chỉ có raw mean
macro R² `0.95472` gộp hai horizon, không có reference postprocessed tương thích.
R² theo từng target được giữ nguyên trong hai bảng primary.

## 9. Per-scenario diagnostics

Đây là diagnostics mô tả, không thay pooled primary metric và không dùng để
reweight, chọn model hoặc loại sample.

{scenario_table}

Full per-scenario và per-action-family diagnostics nằm trong
`metrics_by_scenario.csv` và `metrics_by_action_family.csv`.

## 10. Scientific interpretation

Kết quả đo khả năng khái quát của model đã freeze sang bốn cấu hình held-out và
forcing năm 2025 **trong 21 context vượt guard khoa học đã khóa**. Chênh lệch
VALIDATION–TEST được báo như quan sát, không kích hoạt tuning hoặc model
reselection. Mức phủ domain và chất lượng forecast là hai kết quả riêng biệt.

## 11. Limitations

- Coverage chỉ 21/48 context (43,75%); 56,25% context predeclared không thể đi
  vào metric vì RH guard, nên không được claim “toàn bộ held-out 2025”.
- Successful-context distribution mất cân bằng 7/2/5/7 giữa bốn scenario;
  pooled primary metric vì vậy phản ánh đúng số origin thực tế, không phải
  scenario-balanced estimand.
- Dataset là `PHYSICS_INFORMED_SYNTHETIC` trong selected simulator domain, không
  phải validation trên greenhouse thật.
- Parameter universe có upstream provenance limitation đã công bố.
- Sensor observation model, hardware calibration và real-greenhouse external
  validity chưa được thiết lập.

## 12. Technical audit trail

Sau lần inference chính thức, validator đọc-lại CSV ban đầu đã báo sai một
chênh lệch `3.64e-12` ở `std(light_lux_end)` do round-trip biểu diễn số thực thập
phân; prediction, cohort và metric gốc không đổi. Tolerance của phép kiểm tra
serialization được cố định ở `rtol=2e-15`, `atol=1e-12`, sau đó toàn bộ artifact
được tái kiểm tra từ CSV và PASS. ONNX không được chạy lại; không prediction,
metric, post-processing hay lựa chọn sample nào bị thay đổi bởi sửa lỗi này.
"""


def evaluate() -> dict[str, Any]:
    started = time.perf_counter()
    started_at = utc_timestamp()
    preflight = verify_frozen_inputs(require_outputs_absent=True)
    frame = pd.read_parquet(TEST_PATH, engine="pyarrow")
    origins = build_evaluation_origins(frame, preflight["feature_contract"])
    origin_hashes = {horizon: origin_key_hash(values) for horizon, values in origins.items()}
    print(
        f"Origin gate PASS: H1={len(origins[1])}, H3={len(origins[3])}", flush=True
    )

    module = load_frozen_inference_module()
    forecaster = module.GreenhouseForecaster(root=BUNDLE_ROOT)
    vector_verification = verify_frozen_vectors(forecaster)
    print("Frozen functional vectors PASS: 16/16", flush=True)

    target_columns = list(preflight["feature_contract"]["target_columns"])
    predictions = {
        horizon: predict_origins(forecaster, origins[horizon], target_columns, horizon)
        for horizon in (1, 3)
    }
    metrics = metrics_by_target(predictions, target_columns)
    macro = {
        horizon: float(metrics.loc[metrics["horizon"] == horizon, "nMAE"].mean())
        for horizon in (1, 3)
    }
    validation = validate_metric_outputs(
        predictions, metrics, target_columns, origin_hashes
    )
    if validation["status"] != "PASS":
        raise FinalTestEvaluationError(
            "Evaluation validation failed: " + "; ".join(validation["errors"])
        )

    context_status = pd.read_csv(CONTEXT_STATUS_PATH, keep_default_na=False)
    successful_status = context_status.loc[
        context_status["generation_status"] == "SUCCESS"
    ]
    scenario_context_counts = {
        str(key): int(value)
        for key, value in successful_status.groupby("scenario_id").size().items()
    }
    scenario_metrics = grouped_metrics(
        predictions,
        target_columns,
        "scenario_id",
        context_counts=scenario_context_counts,
    )
    action_metrics = grouped_metrics(
        predictions, target_columns, "declared_intervention"
    )
    comparison = {
        f"H{horizon}": {
            "test": macro[horizon],
            "validation_reference": VALIDATION_REFERENCE[horizon],
            "absolute_delta": macro[horizon] - VALIDATION_REFERENCE[horizon],
            "relative_delta": macro[horizon] / VALIDATION_REFERENCE[horizon] - 1.0,
        }
        for horizon in (1, 3)
    }
    failure_breakdown = {
        "CONTROL_VALIDATION": int(
            (
                context_status["failure_stage"] == "CONTROL_VALIDATION"
            ).sum()
        ),
        "RUN_VALIDATION:pump_low": int(
            (
                context_status["failure_stage"] == "RUN_VALIDATION:pump_low"
            ).sum()
        ),
        "RUN_VALIDATION:pump_high": int(
            (
                context_status["failure_stage"] == "RUN_VALIDATION:pump_high"
            ).sum()
        ),
    }

    write_csv_lf_atomic(PREDICTIONS_H1_PATH, predictions[1])
    write_csv_lf_atomic(PREDICTIONS_H3_PATH, predictions[3])
    write_csv_lf_atomic(METRICS_PATH, metrics)
    write_csv_lf_atomic(SCENARIO_METRICS_PATH, scenario_metrics)
    write_csv_lf_atomic(ACTION_METRICS_PATH, action_metrics)

    summary: dict[str, Any] = {
        "summary_version": "final_independent_test_evaluation_v1.0",
        "status": "COMPLETE_CONDITIONAL_ON_ACCEPTED_CONTEXTS",
        "created_at_utc": utc_timestamp(),
        "evaluation_started_at_utc": started_at,
        "git_head_at_evaluation": preflight["git_head"],
        "generation_commit": GENERATION_COMMIT,
        "test_dataset": {
            "path": TEST_PATH.relative_to(ROOT).as_posix(),
            "sha256": EXPECTED_TEST_SHA256,
            "schema_fingerprint": EXPECTED_SCHEMA_FINGERPRINT,
            "manifest_sha256": preflight["test_manifest_sha256"],
        },
        "frozen_model_hashes": preflight["hashes"],
        "inference_implementation": "artifacts/frozen_gruresidual_v2_1/inference.py::GreenhouseForecaster.predict",
        "external_scaler_required": False,
        "postprocessing": {
            "implementation": "FROZEN_GREENHOUSEFORECASTER_PREDICT",
            "air_humidity_end": "CLIP_0_100",
            "light_lux_end": "LOWER_CLIP_0",
            "changed_for_test": False,
        },
        "frozen_functional_vectors": vector_verification,
        "origin_counts": {"H1": len(origins[1]), "H3": len(origins[3])},
        "h3_count_structure": "147_SUCCESSFUL_RUNS_X_46_IN_RUN_SCORED_ORIGINS",
        "primary_metrics": {
            "H1": {
                "macro_nMAE": macro[1],
                "per_target": metrics.loc[metrics["horizon"] == 1].to_dict(
                    orient="records"
                ),
            },
            "H3": {
                "macro_nMAE": macro[3],
                "per_target": metrics.loc[metrics["horizon"] == 3].to_dict(
                    orient="records"
                ),
            },
        },
        "macro_r2": {
            "reported": False,
            "reason": "HORIZON_SPECIFIC_POSTPROCESSED_MACRO_R2_NOT_PREDECLARED_AND_NO_COMPARABLE_VALIDATION_REFERENCE",
            "raw_validation_mean_macro_r2_two_horizons": 0.95472,
        },
        "validation_comparison": comparison,
        "h1_vs_h3_degradation": {
            "absolute": macro[3] - macro[1],
            "relative": macro[3] / macro[1] - 1.0,
        },
        "test_domain_coverage": {
            "predeclared_contexts": 48,
            "successful_contexts": 21,
            "failed_contexts": 27,
            "coverage_fraction": 21 / 48,
            "failure_rate": 27 / 48,
            "substitutions": 0,
            "successful_runs": 147,
            "matched_pairs": 126,
            "interpretation": "PERFORMANCE_CONDITIONAL_ON_CONTEXTS_ACCEPTED_BY_FROZEN_V2_SCIENTIFIC_VALIDITY_GUARD",
        },
        "context_failure_breakdown": failure_breakdown,
        "per_scenario_successful_context_counts": scenario_context_counts,
        "per_scenario_prediction_counts": {
            scenario: {
                "H1": int((predictions[1]["scenario_id"] == scenario).sum()),
                "H3": int((predictions[3]["scenario_id"] == scenario).sum()),
            }
            for scenario in sorted(scenario_context_counts)
        },
        "secondary_diagnostics": {
            "per_scenario_file": SCENARIO_METRICS_PATH.relative_to(ROOT).as_posix(),
            "per_action_family_file": ACTION_METRICS_PATH.relative_to(ROOT).as_posix(),
            "used_for_model_selection_tuning_exclusion_or_reweighting": False,
        },
        "validation": validation,
        "model_changes": {
            "retraining": False,
            "retuning": False,
            "model_reselection": False,
            "external_scaler_fit_on_test": False,
            "postprocessing_change": False,
            "rh_guard_change": False,
            "window_change": False,
            "scenario_removal_or_substitution": False,
        },
        "predictions_or_residuals_used_for_origin_selection": False,
        "runtime_seconds": time.perf_counter() - started,
        "technical_audit_trail": {
            "evaluation_implementation_path": "final_test_evaluation.py",
            "evaluation_implementation_sha256": sha256_file(Path(__file__)),
            "issue": "CSV_FLOAT_ROUNDTRIP_VALIDATION_TOLERANCE",
            "evidence": "3.637978807091713e-12 absolute difference in serialized light_lux_end population standard deviation",
            "fix": {
                "absolute_tolerance": CSV_ROUNDTRIP_ATOL,
                "relative_tolerance": CSV_ROUNDTRIP_RTOL,
            },
            "full_artifact_validation_rerun": True,
            "onnx_inference_rerun": False,
            "predictions_changed": False,
            "metrics_changed": False,
            "cohort_changed": False,
        },
        "software": {
            "python": sys.version.split()[0],
            "numpy": np.__version__,
            "pandas": pd.__version__,
        },
    }
    write_json_lf_atomic(SUMMARY_PATH, summary)
    report = render_report(
        preflight=preflight,
        summary=summary,
        metrics=metrics,
        scenario_metrics=scenario_metrics,
    )
    REPORT_PATH.write_bytes(report.encode("utf-8"))
    summary["output_hashes"] = {
        path.name: sha256_file(path)
        for path in (
            PREDICTIONS_H1_PATH,
            PREDICTIONS_H3_PATH,
            METRICS_PATH,
            SCENARIO_METRICS_PATH,
            ACTION_METRICS_PATH,
            REPORT_PATH,
        )
    }
    write_json_lf_atomic(SUMMARY_PATH, summary)
    print(
        json.dumps(
            {
                "status": summary["status"],
                "H1_origins": len(origins[1]),
                "H3_origins": len(origins[3]),
                "H1_macro_nMAE": macro[1],
                "H3_macro_nMAE": macro[3],
                "coverage_fraction": 21 / 48,
                "validation": validation["status"],
            },
            indent=2,
        ),
        flush=True,
    )
    return summary


def validate_existing() -> dict[str, Any]:
    preflight = verify_frozen_inputs(require_outputs_absent=False)
    required = (
        PREDICTIONS_H1_PATH,
        PREDICTIONS_H3_PATH,
        METRICS_PATH,
        SUMMARY_PATH,
        REPORT_PATH,
        SCENARIO_METRICS_PATH,
        ACTION_METRICS_PATH,
    )
    if not all(path.is_file() for path in required):
        raise FinalTestEvaluationError("Evaluation artifact set is incomplete")
    summary = load_json(SUMMARY_PATH)
    for filename, expected in summary["output_hashes"].items():
        assert_hash(OUTPUT_ROOT / filename, expected, filename)
    predictions = {
        1: pd.read_csv(PREDICTIONS_H1_PATH, low_memory=False),
        3: pd.read_csv(PREDICTIONS_H3_PATH, low_memory=False),
    }
    metrics = pd.read_csv(METRICS_PATH)
    validation = validate_metric_outputs(
        predictions,
        metrics,
        preflight["feature_contract"]["target_columns"],
        {
            1: summary["validation"]["origin_key_sha256"]["H1"],
            3: summary["validation"]["origin_key_sha256"]["H3"],
        },
    )
    if validation != summary["validation"]:
        raise FinalTestEvaluationError("Recomputed evaluation validation differs")
    result = {
        "status": "PASS",
        "H1_origins": len(predictions[1]),
        "H3_origins": len(predictions[3]),
        "H1_macro_nMAE": summary["primary_metrics"]["H1"]["macro_nMAE"],
        "H3_macro_nMAE": summary["primary_metrics"]["H3"]["macro_nMAE"],
    }
    print(json.dumps(result, indent=2), flush=True)
    return result


def cli() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preflight", action="store_true")
    mode.add_argument("--evaluate", action="store_true")
    mode.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    if args.preflight:
        preflight = verify_frozen_inputs(require_outputs_absent=True)
        frame = pd.read_parquet(TEST_PATH, engine="pyarrow")
        origins = build_evaluation_origins(frame, preflight["feature_contract"])
        print(
            json.dumps(
                {
                    "status": "PASS",
                    "frozen_hashes": preflight["hashes"],
                    "H1_origins": len(origins[1]),
                    "H3_origins": len(origins[3]),
                    "model_loaded": False,
                    "inference_executed": False,
                    "metrics_calculated": False,
                },
                indent=2,
            )
        )
    elif args.evaluate:
        evaluate()
    else:
        validate_existing()
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())
