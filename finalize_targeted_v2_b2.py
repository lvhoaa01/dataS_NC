"""Finalize Milestone 07C-B2 readiness after post-pilot tests.

This command is metadata-only with respect to the scientific dataset: it runs
the required tests, verifies persisted B2 evidence, and updates readiness JSON.
It does not call the Targeted V2 generator or the B2 simulation runner.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
import unittest

import pandas as pd

from activate_targeted_v2_membership import sha256_file
from targeted_intervention_fan_b2 import (
    B2_ARTIFACT_ROOT,
    CONFIG_PATH,
    ROOT,
    _legacy_full_unchanged,
    load_design,
)
from targeted_intervention_generation import write_json_atomic
from targeted_intervention_generation_v2 import load_config


ACTIVATION_PATH = ROOT / "artifacts" / "targeted_intervention_v2" / "membership_activation_v2.json"
MEMBERSHIP_PATH = ROOT / "artifacts" / "targeted_intervention_v2" / "approved_scenario_membership_v2.json"
PARAMETER_MANIFEST_PATH = ROOT / "final_approved_parameter_sets_v2.csv"


def run_suite(suite: unittest.TestSuite) -> dict[str, object]:
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=1).run(suite)
    fail = len(result.failures) + len(result.errors) + len(result.unexpectedSuccesses)
    skip = len(result.skipped)
    passed = result.testsRun - fail - skip
    return {
        "pass": passed,
        "fail": fail,
        "skip": skip,
        "tests_run": result.testsRun,
        "successful": result.wasSuccessful(),
        "runner_output": stream.getvalue(),
    }


def finalize() -> dict[str, object]:
    focused = run_suite(
        unittest.defaultTestLoader.loadTestsFromName(
            "tests.test_targeted_intervention_fan_b2"
        )
    )
    regression = run_suite(
        unittest.defaultTestLoader.discover(str(ROOT / "tests"), pattern="test*.py")
    )
    test_summary = {
        "focused": focused,
        "regression": regression,
        "simulation_executed_by_finalizer": False,
        "dataset_generated_by_finalizer": False,
    }
    write_json_atomic(B2_ARTIFACT_ROOT / "test_validation_summary.json", test_summary)

    config = load_config()
    design = load_design()
    activation = json.loads(ACTIVATION_PATH.read_text(encoding="utf-8"))
    membership = json.loads(MEMBERSHIP_PATH.read_text(encoding="utf-8"))
    control = json.loads(
        (B2_ARTIFACT_ROOT / "control_sweep_summary.json").read_text(encoding="utf-8")
    )
    feasibility = json.loads(
        (B2_ARTIFACT_ROOT / "fan_control_plan_feasibility.json").read_text(
            encoding="utf-8"
        )
    )
    support = json.loads(
        (B2_ARTIFACT_ROOT / "fan_support_summary.json").read_text(encoding="utf-8")
    )
    validation = json.loads(
        (B2_ARTIFACT_ROOT / "validation_summary.json").read_text(encoding="utf-8")
    )
    previous = json.loads(
        (B2_ARTIFACT_ROOT / "b2_readiness_summary.json").read_text(encoding="utf-8")
    )
    pairs = pd.read_csv(B2_ARTIFACT_ROOT / "pilot_pair_manifest.csv")
    active = config["active_scenario_membership"]["scenario_ids_by_split"]
    approved = set(membership["approved_scenario_ids"])
    active_union = set(active["TRAIN"] + active["VALIDATION"])
    source = (ROOT / "targeted_intervention_generation_v2.py").read_text(
        encoding="utf-8"
    )
    lifecycle_pass = all(
        (
            control["physics_warmup_hours"] == 504,
            control["discarded_warmup_hours"] == 432,
            control["persisted_lead_in_hours"] == 72,
            control["scored_hours"] == 48,
            control["maximum_model_lookback_hours"] == 24,
            not control["simulator_state_reset_at_persistence_boundary"],
            all(record.get("rows") == 120 for record in control["records"]),
            all(record.get("scored_rows") == 48 for record in control["records"]),
        )
    )
    parameter_hash = activation["candidate_universe_version"].split("sha256:", 1)[1]
    gates = [
        (1, "EXACT_APPROVED_MEMBERSHIP_ACTIVE", active_union == approved),
        (
            2,
            "EXACT_APPROVED_SPLIT_ACTIVE",
            active["TRAIN"] == membership["train_ids"]
            and active["VALIDATION"] == membership["validation_ids"],
        ),
        (3, "SCENARIO_SELECTOR_NOT_RERUN", "select_development_scenarios(" not in source),
        (4, "PARAMETER_UNIVERSE_UNCHANGED", sha256_file(PARAMETER_MANIFEST_PATH) == parameter_hash),
        (5, "INDEPENDENT_EIGHT_CONTROL_SWEEP_PASS", control["status"] == "PASS" and control["physics_pass"] == 24),
        (6, "LIFECYCLE_CONTINUITY_504_432_72_48_PASS", lifecycle_pass),
        (7, "SUPPORT_GATE_PROVENANCE_DEFENSIBLE", design["support_gate_provenance"]["classification"] == "PREDECLARED" and not design["support_gate_provenance"]["threshold_review_required"]),
        (8, "FAN_RULE_PREDECLARED_BEFORE_SIMULATION", design["status"] == "PREDECLARED_LOCKED_BEFORE_CONTROL_SWEEP" and not design["predeclaration_evidence"]["new_simulation_executed_before_rule_lock"]),
        (9, "THEORETICAL_FAN_SUPPORT_CAPACITY_PASS", feasibility["status"] == "PASS" and all(value >= 96 for value in feasibility["theoretical_clean_3h_capacity"].values())),
        (10, "BOUNDED_FAN_PILOT_PHYSICS_PASS", validation["run_physics_validation"] == "PASS"),
        (11, "PILOT_PAIR_VALIDATION_PASS", validation["pair_validation"] == "PASS" and len(pairs) == 16),
        (12, "MATCHED_DELTA_CLEAN_3H_PASS", support["status"] == "PASS" and all(item["matched_delta_fan_clean_3h"] == 32 for item in support["per_split"].values())),
        (13, "PUMP_AND_GROW_LIGHT_PLANS_PAIR_IDENTICAL", bool(pairs["assigned_pump_plan_identical"].all()) and bool(pairs["assigned_grow_light_plan_identical"].all())),
        (14, "HELDOUT_NOT_LOADED", not validation["heldout_loaded"]),
        (15, "YEAR_2025_NOT_USED", not validation["year_2025_used"]),
        (16, "NO_SCIENTIFIC_RULE_TUNED_AFTER_OUTCOME", design["rule_hash"] == previous["fan_rule_hash"] and not previous["scientific_rule_changed_after_pilot"]),
        (17, "POST_PILOT_REGRESSION_PASS", bool(regression["successful"])),
    ]
    gate_records = [
        {"gate": number, "name": name, "status": "PASS" if passed else "FAIL"}
        for number, name, passed in gates
    ]
    authorized = all(passed for _, _, passed in gates)
    summary: dict[str, object] = {
        **previous,
        "status": "B2_PILOT_PASS" if validation["status"] == "PASS" else "B2_PILOT_FAIL",
        "old_config_hash": activation["old_config_sha256"],
        "new_config_hash": activation["new_config_sha256"],
        "membership_activation_status": activation["status"],
        "approved_scenario_ids": membership["approved_scenario_ids"],
        "train_ids": membership["train_ids"],
        "validation_ids": membership["validation_ids"],
        "legacy_full_artifacts_preserved": _legacy_full_unchanged(),
        "authorization_gates": gate_records,
        "authorization_gate_pass": sum(passed for _, _, passed in gates),
        "authorization_gate_fail": sum(not passed for _, _, passed in gates),
        "focused_tests": {key: focused[key] for key in ("pass", "fail", "skip")},
        "regression": {key: regression[key] for key in ("pass", "fail", "skip")},
        "full_regeneration_authorized": authorized,
        "full_generation_executed": False,
        "dataset_generated": False,
        "ready_release": False,
        "dataset_status": "MORE_TARGETED_DATA_REQUIRED",
        "remaining_blocker": (
            "CONTROLLED_FULL_REGENERATION_NOT_YET_EXECUTED"
            if authorized
            else "B2_AUTHORIZATION_GATE_FAILURE"
        ),
        "next_recommended_work": (
            "MILESTONE_07C_B3_ONE_CONTROLLED_FULL_REGENERATION_AND_FINAL_TARGETED_V2_READINESS_AUDIT"
            if authorized
            else "REVIEW_FAILED_B2_AUTHORIZATION_GATES_WITHOUT_TUNING_THE_SCIENTIFIC_RULE"
        ),
    }
    write_json_atomic(B2_ARTIFACT_ROOT / "b2_readiness_summary.json", summary)
    return summary


if __name__ == "__main__":
    print(json.dumps(finalize(), indent=2, ensure_ascii=False))
