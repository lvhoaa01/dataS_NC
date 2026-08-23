"""Uniformly reframe completed V2 simulations to the corrected persistence horizon.

This utility does not run the simulator. It verifies that each completed
504-hour-warm-up trajectory is continuous at score_start-72h, retains the final
72 historical plus 48 scored intervals, and rebuilds derived manifests and
support evidence. It never changes scenarios, windows, actions, scored values,
physics validation results, or guard thresholds.
"""

from __future__ import annotations

import argparse
from datetime import timedelta
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from action_conditioned_data_contract_v2 import (
    END_OBSERVATION_COLUMNS,
    REQUIRED_COLUMNS,
    START_OBSERVATION_COLUMNS,
    cast_contract_dtypes,
    validate_contract_frame,
)
from targeted_intervention_generation import sha256_file, write_json_atomic
from targeted_intervention_generation_v2 import (
    ARTIFACT_ROOT,
    CONFIG_PATH,
    OUTPUT_ROOT,
    ROOT,
    dataset_readiness_status,
    load_config,
    pair_validation,
    parse_windows,
    snapshot_immutable_history,
    support_metrics,
    temporal_chain_validation,
    write_frame_atomic,
)


class PersistenceReframeError(RuntimeError):
    """Raised when existing artifacts cannot be reframed without mutation."""


def _assert_boundary_continuity(frame: pd.DataFrame, first_persisted_index: int) -> None:
    if first_persisted_index <= 0:
        raise PersistenceReframeError("No discarded interval exists before persistence")
    previous = frame.iloc[first_persisted_index - 1]
    current = frame.iloc[first_persisted_index]
    for end_column, start_column in zip(
        END_OBSERVATION_COLUMNS,
        START_OBSERVATION_COLUMNS,
        strict=True,
    ):
        if not np.isclose(
            float(previous[end_column]),
            float(current[start_column]),
            atol=1e-12,
            rtol=0.0,
        ):
            raise PersistenceReframeError(
                f"State discontinuity at persistence boundary: {end_column}/{start_column}"
            )


def _reframe_run(
    record: dict[str, Any],
    *,
    window_score_start: pd.Timestamp,
    physics_warmup_hours: int,
    persisted_lead_in_hours: int,
    scored_hours: int,
) -> tuple[dict[str, Any], pd.DataFrame, dict[str, Any]]:
    expected_simulated_rows = physics_warmup_hours + scored_hours
    expected_persisted_rows = persisted_lead_in_hours + scored_hours
    discarded_warmup_hours = physics_warmup_hours - persisted_lead_in_hours
    transition_path = ROOT / str(record["transition_file"])
    physics_path = ROOT / str(record["physics_file"])
    validation_path = ROOT / str(record["validation_file"])

    original = pd.read_csv(transition_path)
    if len(original) not in {expected_simulated_rows, expected_persisted_rows}:
        raise PersistenceReframeError(
            f"Unexpected transition length for {record['run_id']}: {len(original)}"
        )
    original = original.sort_values("timestamp_start").reset_index(drop=True)
    if len(original) == expected_simulated_rows:
        first_persisted_index = discarded_warmup_hours
        _assert_boundary_continuity(original, first_persisted_index)
        persisted = original.iloc[first_persisted_index:].reset_index(drop=True)
    else:
        persisted = original.copy()

    persisted_start = window_score_start - pd.Timedelta(hours=persisted_lead_in_hours)
    if pd.Timestamp(persisted.iloc[0]["timestamp_start"]) != persisted_start:
        raise PersistenceReframeError(f"Wrong persistence start for {record['run_id']}")
    if len(persisted) != expected_persisted_rows:
        raise PersistenceReframeError(f"Wrong persisted length for {record['run_id']}")
    if int(persisted["is_scored"].sum()) != scored_hours:
        raise PersistenceReframeError(f"Wrong scored count for {record['run_id']}")
    if not (persisted.iloc[:persisted_lead_in_hours]["is_scored"] == 0).all():
        raise PersistenceReframeError(f"Lead-in scoring leak for {record['run_id']}")
    if not (persisted.iloc[persisted_lead_in_hours:]["is_scored"] == 1).all():
        raise PersistenceReframeError(f"Scored suffix mismatch for {record['run_id']}")
    original_scored = original.loc[original["is_scored"] == 1].reset_index(drop=True)
    persisted_scored = persisted.loc[persisted["is_scored"] == 1].reset_index(drop=True)
    pd.testing.assert_frame_equal(
        original_scored,
        persisted_scored,
        check_dtype=False,
        check_exact=True,
    )

    persisted = cast_contract_dtypes(persisted.loc[:, REQUIRED_COLUMNS])
    contract = validate_contract_frame(persisted)
    if not contract.passed:
        raise PersistenceReframeError(
            f"Contract failed after reframe for {record['run_id']}: {contract.errors}"
        )
    write_frame_atomic(transition_path, persisted)

    physics = pd.read_csv(physics_path).sort_values("timestamp").reset_index(drop=True)
    if len(physics) not in {expected_simulated_rows, expected_persisted_rows}:
        raise PersistenceReframeError(
            f"Unexpected physics length for {record['run_id']}: {len(physics)}"
        )
    physics = physics.iloc[-expected_persisted_rows:].reset_index(drop=True)
    if pd.Timestamp(physics.iloc[0]["timestamp"]) != persisted_start:
        raise PersistenceReframeError(f"Physics persistence start mismatch for {record['run_id']}")
    write_frame_atomic(physics_path, physics)

    validation = json.loads(validation_path.read_text(encoding="utf-8"))
    validation["data_lifecycle"] = {
        "physics_warmup_hours": physics_warmup_hours,
        "discarded_warmup_hours": discarded_warmup_hours,
        "persisted_lead_in_hours": persisted_lead_in_hours,
        "scored_hours": scored_hours,
        "simulator_state_reset_at_persistence_boundary": False,
        "warmup_only_rows_in_ml_accounting": 0,
        "reframed_without_simulation_rerun": True,
    }
    write_json_atomic(validation_path, validation)

    updated = dict(record)
    updated.update(
        {
            "rows": expected_persisted_rows,
            "scored_rows": scored_hours,
            "physics_warmup_hours": physics_warmup_hours,
            "discarded_warmup_hours": discarded_warmup_hours,
            "persisted_lead_in_hours": persisted_lead_in_hours,
            "transition_sha256": sha256_file(transition_path),
            "physics_sha256": sha256_file(physics_path),
            "validation_sha256": sha256_file(validation_path),
        }
    )
    evidence = {
        "run_id": record["run_id"],
        "original_rows": len(original),
        "persisted_rows": len(persisted),
        "discarded_rows": len(original) - len(persisted),
        "scored_rows_unchanged": True,
        "persistence_boundary_state_contiguous": True,
    }
    return updated, persisted, evidence


def reframe(mode: str) -> dict[str, Any]:
    if mode not in {"pilot", "full"}:
        raise ValueError("mode must be pilot or full")
    config = load_config()
    stage = config[mode]
    physics_warmup_hours = int(config["physics_warmup_hours"])
    persisted_lead_in_hours = int(config["persisted_lead_in_hours"])
    scored_hours = int(config["scored_hours"])
    discarded_warmup_hours = physics_warmup_hours - persisted_lead_in_hours
    windows = {window.window_id: window for window in parse_windows(config)}
    artifact_dir = ARTIFACT_ROOT / mode
    run_manifest_path = artifact_dir / "run_manifest.csv"
    pair_manifest_path = artifact_dir / "pair_manifest.csv"
    summary_path = artifact_dir / "summary.json"
    original_summary = json.loads(summary_path.read_text(encoding="utf-8"))
    original_configuration_sha256 = original_summary["configuration_sha256"]
    run_manifest = pd.read_csv(run_manifest_path)
    original_run_ids = list(run_manifest["run_id"])

    updated_records: list[dict[str, Any]] = []
    frames_by_run: dict[str, pd.DataFrame] = {}
    run_evidence: list[dict[str, Any]] = []
    for record in run_manifest.to_dict(orient="records"):
        window = windows[str(record["window_id"])]
        updated, frame, evidence = _reframe_run(
            record,
            window_score_start=pd.Timestamp(window.score_start),
            physics_warmup_hours=physics_warmup_hours,
            persisted_lead_in_hours=persisted_lead_in_hours,
            scored_hours=scored_hours,
        )
        updated_records.append(updated)
        frames_by_run[str(record["run_id"])] = frame
        run_evidence.append(evidence)
    if [record["run_id"] for record in updated_records] != original_run_ids:
        raise PersistenceReframeError("Run membership or order changed")

    old_pairs = pd.read_csv(pair_manifest_path)
    pair_records: list[dict[str, Any]] = []
    for old in old_pairs.to_dict(orient="records"):
        result = pair_validation(
            frames_by_run[str(old["control_run_id"])],
            frames_by_run[str(old["intervention_run_id"])],
            str(old["declared_intervention"]),
        )
        result.update(
            {
                "pair_id": old["pair_id"],
                "control_run_id": old["control_run_id"],
                "intervention_run_id": old["intervention_run_id"],
                "scenario_id": old["scenario_id"],
                "window_id": old["window_id"],
                "split": old["split"],
                "declared_intervention": old["declared_intervention"],
                "schedule_id": old["schedule_id"],
                "same_initial_state": bool(old["same_initial_state"]),
            }
        )
        pair_records.append(result)
    if [record["pair_id"] for record in pair_records] != list(old_pairs["pair_id"]):
        raise PersistenceReframeError("Pair membership or order changed")

    plans_dir = OUTPUT_ROOT / mode / "assigned_reference_plans"
    for plan_path in plans_dir.glob("*.csv"):
        plan = pd.read_csv(plan_path)
        if plan.empty:
            continue
        window_id = str(plan["window_id"].iloc[0])
        persisted_start = pd.Timestamp(windows[window_id].score_start) - pd.Timedelta(
            hours=persisted_lead_in_hours
        )
        plan = plan.loc[pd.to_datetime(plan["timestamp_start"]) >= persisted_start]
        write_frame_atomic(plan_path, plan.reset_index(drop=True))

    all_frame = cast_contract_dtypes(
        pd.concat(frames_by_run.values(), ignore_index=True).loc[:, REQUIRED_COLUMNS]
    )
    contract = validate_contract_frame(all_frame)
    temporal = temporal_chain_validation(all_frame)
    metrics, support = support_metrics(all_frame, stage["thresholds"])
    run_status = all(record["status"] == "PASS" for record in updated_records)
    pair_status = all(record["status"] == "PASS" for record in pair_records)
    split_scenarios = {
        split: sorted(all_frame.loc[all_frame["split"] == split, "scenario_id"].unique())
        for split in ("TRAIN", "VALIDATION")
    }
    split_disjoint = not set(split_scenarios["TRAIN"]) & set(split_scenarios["VALIDATION"])
    no_2025 = not all_frame["timestamp_start"].str.startswith("2025").any()
    scientific_gates_pass = all(
        (
            contract.passed,
            temporal["status"] == "PASS",
            support["status"] == "PASS",
            split_disjoint,
            pair_status,
            run_status,
            no_2025,
        )
    )
    blockers: list[str] = []
    if support["status"] != "PASS":
        blockers.extend(
            f"SUPPORT:{row['split']}:{row['actuator']}:{row['failed_checks']}"
            for row in support["rows"]
            if row["status"] != "PASS"
        )
    blockers.append("HISTORICAL_SEASONAL_PREFLIGHT_SELECTION_BIAS_UNRESOLVED")
    summary = {
        **original_summary,
        "status": dataset_readiness_status(mode, scientific_gates_pass, config),
        "physics_warmup_hours": physics_warmup_hours,
        "discarded_warmup_hours": discarded_warmup_hours,
        "persisted_lead_in_hours": persisted_lead_in_hours,
        "scored_hours": scored_hours,
        "maximum_model_lookback_hours": int(config["maximum_model_lookback_hours"]),
        "simulator_state_reset_at_persistence_boundary": False,
        "warmup_only_rows_in_ml_accounting": 0,
        "rows": len(all_frame),
        "scored_rows": int(all_frame["is_scored"].sum()),
        "scientific_gates_pass": scientific_gates_pass,
        "readiness_blockers": blockers,
        "HISTORICAL_SEASONAL_PREFLIGHT_SELECTION_BIAS_RISK": "HIGH",
        "SEASONAL_PREFLIGHT_INDEPENDENT_DOMAIN_QUALIFICATION_ESTABLISHED": False,
        "SELECTION_BIAS_REVIEW_REQUIRED": True,
        "scenario_eligibility_filter": "DEVELOPMENT_AND_SEASONAL_PREFLIGHT_PASS_HISTORICAL_UNDER_REVIEW",
        "initialization_rule": "UNIFORM_21_DAY_PHYSICS_WARMUP_72_HOUR_PERSISTENCE",
        "contract_status": "PASS" if contract.passed else "FAIL",
        "contract_errors": list(contract.errors),
        "temporal_validation": temporal,
        "support_validation": support,
        "run_validation_pass": run_status,
        "pair_validation_pass": pair_status,
        "configuration_sha256": sha256_file(CONFIG_PATH),
        "immutable_history_hashes": snapshot_immutable_history(),
        "persistence_reframe": {
            "simulation_rerun": False,
            "source_configuration_sha256": original_configuration_sha256,
            "uniform_rule": "retain final 72 historical plus 48 scored intervals",
            "scored_rows_unchanged": True,
            "run_membership_unchanged": True,
            "pair_membership_unchanged": True,
        },
    }
    summary.pop("lead_in_hours", None)
    write_frame_atomic(run_manifest_path, pd.DataFrame(updated_records))
    write_frame_atomic(pair_manifest_path, pd.DataFrame(pair_records))
    write_frame_atomic(artifact_dir / "actuator_support_metrics.csv", metrics)
    write_json_atomic(summary_path, summary)
    result = {
        "mode": mode.upper(),
        "status": summary["status"],
        "simulation_rerun": False,
        "runs": len(updated_records),
        "pairs": len(pair_records),
        "rows": len(all_frame),
        "scored_rows": int(all_frame["is_scored"].sum()),
        "physics_warmup_hours": physics_warmup_hours,
        "discarded_warmup_hours": discarded_warmup_hours,
        "persisted_lead_in_hours": persisted_lead_in_hours,
        "state_continuity_checks_pass": all(
            row["persistence_boundary_state_contiguous"] for row in run_evidence
        ),
        "scored_rows_unchanged": all(row["scored_rows_unchanged"] for row in run_evidence),
        "run_membership_unchanged": True,
        "pair_membership_unchanged": True,
        "support_status": support["status"],
        "readiness_blockers": blockers,
    }
    write_json_atomic(ARTIFACT_ROOT / f"{mode}_persistence_reframe.json", result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("pilot", "full"), required=True)
    args = parser.parse_args()
    result = reframe(args.mode)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
