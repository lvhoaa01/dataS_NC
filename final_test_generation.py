"""Generate the locked 2025 held-out FINAL TEST corpus without model inference.

This is a test-only orchestration layer.  Scientific simulation, controller
replay, action construction, fan timestamp selection, transition construction,
and run/pair validation are delegated to the frozen Targeted V2 modules named
by the pre-disclosure design manifest.

The module intentionally does not import the frozen inference implementation,
ONNX Runtime, or any model-training/evaluation code.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import subprocess
import time
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from action_conditioned_data_contract_v2 import (
    ASSIGNED_PLAN_COLUMNS,
    END_OBSERVATION_COLUMNS,
    NUMERIC_COLUMNS as SOURCE_NUMERIC_COLUMNS,
    REQUIRED_COLUMNS,
    START_OBSERVATION_COLUMNS,
    cast_contract_dtypes,
    validate_contract_frame,
)
from physics.greenhouse import WeatherForcing
from physics.simulator import load_and_validate_weather_window, run_simulation
from targeted_intervention_fan_b2 import (
    _minute_plan_exact,
    _plan_frame,
    _replay_exact,
    load_design,
    select_fan_schedule,
)
from targeted_intervention_full_b3 import (
    _event_offsets,
    _metadata,
    _run_validation,
    validate_matched_pair,
)
from targeted_intervention_generation import (
    TargetedInterventionError,
    forcing_hash,
    load_verified_parameters,
    read_canonical_index,
    read_v2_manifest,
    resolve_config_path,
    sha256_file,
)
from targeted_intervention_generation_v2 import (
    ACTUATORS,
    CONFIG_PATH,
    ROOT,
    WEATHER_PATH,
    AssignedDutyPolicy,
    ControllerTracePolicy,
    ScheduleSpec,
    WindowSpec,
    load_config,
    parse_schedules,
    simulator_hash,
    temporal_chain_validation,
    transition_rows,
    write_frame_atomic,
)
from targeted_v2_release_contract import (
    ASSIGNED_ACTION_COLUMNS,
    BOOL_COLUMNS,
    B6_ATTACHED_COLUMNS,
    CANONICAL_SORT_ORDER,
    COLUMN_ORDER,
    FLOAT64_COLUMNS,
    HISTORICAL_STATE_FEATURE_COLUMNS,
    INT8_COLUMNS,
    PRIMARY_KEY,
    RELEASE_NAME as SOURCE_RELEASE_NAME,
    RELEASE_VERSION as SOURCE_RELEASE_VERSION,
    SOURCE_COLUMNS,
    STRING_COLUMNS,
    TARGET_COLUMNS,
    schema_contract,
)


DESIGN_FREEZE_COMMIT = "558d8d7c246cf190d0640da8115af42cc0125703"
LOCKED_DESIGN_MANIFEST_SHA256 = (
    "7c88eea155186015fffaa3ebd7b847bf4861472af2efc29ad57da190ed75b982"
)
DESIGN_PATH = ROOT / "docs" / "final_test" / "FINAL_TEST_DESIGN_MANIFEST.json"
PROTOCOL_PATH = ROOT / "docs" / "final_test" / "FINAL_TEST_PROTOCOL.md"
DISCLOSURE_PATH = ROOT / "docs" / "final_test" / "FINAL_TEST_DISCLOSURE_RECORD.json"
OUTPUT_ROOT = ROOT / "artifacts" / "final_independent_test_v1"
TEST_PATH = OUTPUT_ROOT / "01_test.parquet"
TEST_MANIFEST_PATH = OUTPUT_ROOT / "02_test_manifest.json"
CONTEXT_STATUS_PATH = OUTPUT_ROOT / "context_generation_status.csv"
RUN_STATUS_PATH = OUTPUT_ROOT / "run_validation_status.csv"
PAIR_STATUS_PATH = OUTPUT_ROOT / "pair_validation_status.csv"
REPORT_PATH = OUTPUT_ROOT / "GENERATION_REPORT.md"
CANONICAL_INDEX_PATH = ROOT / "full_dataset_index.csv"
PARAMETER_MANIFEST_PATH = ROOT / "final_approved_parameter_sets_v2.csv"
DEVELOPMENT_MANIFEST_PATH = (
    ROOT / "artifacts" / "actuator_identifiability_audit" / "actuator_audit_manifest.json"
)
MEMBERSHIP_PATH = ROOT / "artifacts" / "targeted_intervention_v2" / "approved_scenario_membership_v2.json"
FAN_DESIGN_PATH = ROOT / "artifacts" / "targeted_intervention_v2" / "fan_intervention_design_v2.json"
WRAPPER_PATH = ROOT / "final_test_generation.py"

STATUS_COLUMNS = (
    "scenario_id",
    "score_start",
    "simulation_start",
    "generation_status",
    "failure_stage",
    "failure_code",
    "failure_message",
    "generated_runs",
    "generated_pairs",
    "generated_rows",
    "generated_scored_rows",
    "attempted_runs",
    "attempted_pairs",
)


class ContextGenerationFailure(RuntimeError):
    """A deterministic rejection of one predeclared context."""

    def __init__(self, stage: str, code: str, message: str) -> None:
        super().__init__(message)
        self.stage = stage
        self.code = code


@dataclass
class ContextResult:
    order: int
    status: dict[str, Any]
    frames: list[pd.DataFrame]
    run_records: list[dict[str, Any]]
    pair_records: list[dict[str, Any]]
    fan_selections: list[dict[str, Any]]


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def git_output(*args: str) -> str:
    completed = subprocess.run(
        ["git", *args], cwd=ROOT, check=True, capture_output=True, text=True
    )
    return completed.stdout.strip()


def load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise TargetedInterventionError(f"Expected a JSON object: {path}")
    return payload


def write_json_lf_atomic(path: Path, payload: Any) -> None:
    """Write portable JSON bytes whose SHA256 survives Git checkout platforms."""

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    encoded = (
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True, default=str)
        + "\n"
    ).encode("utf-8")
    temporary.write_bytes(encoded)
    temporary.replace(path)


def _assert_file_hash(path: Path, expected: str, label: str) -> None:
    if not path.is_file():
        raise TargetedInterventionError(f"Missing {label}: {path}")
    actual = sha256_file(path)
    if actual != expected:
        raise TargetedInterventionError(
            f"{label} SHA256 mismatch: expected={expected}, actual={actual}"
        )


def _require(condition: bool, stage: str, code: str, message: str) -> None:
    if not condition:
        raise ContextGenerationFailure(stage, code, message)


def _context_specs(design: Mapping[str, Any]) -> list[dict[str, Any]]:
    calendar = design["context_calendar"]
    score_starts = design["score_starts"]
    if [item["score_start"] for item in calendar] != score_starts:
        raise TargetedInterventionError("Context calendar and score_starts differ")
    specs: list[dict[str, Any]] = []
    order = 0
    for scenario_id in design["held_out_scenario_ids"]:
        for item in calendar:
            score_start = datetime.fromisoformat(item["score_start"])
            simulation_start = datetime.fromisoformat(item["simulation_start"])
            specs.append(
                {
                    "order": order,
                    "scenario_id": str(scenario_id),
                    "score_start": score_start,
                    "simulation_start": simulation_start,
                    "score_end_exclusive": datetime.fromisoformat(
                        item["score_end_exclusive"]
                    ),
                    "window_id": f"final_test_{score_start:%Y_%m}",
                }
            )
            order += 1
    return specs


def verify_pre_disclosure_inputs(*, require_clean_output: bool) -> dict[str, Any]:
    """Verify locked design and source integrity without reading TEST trajectories."""

    if not DESIGN_PATH.is_file() or not PROTOCOL_PATH.is_file():
        raise TargetedInterventionError("Locked design manifest/protocol is missing")
    _assert_file_hash(
        DESIGN_PATH, LOCKED_DESIGN_MANIFEST_SHA256, "pre-disclosure design manifest"
    )
    if (
        subprocess.run(
            ["git", "merge-base", "--is-ancestor", DESIGN_FREEZE_COMMIT, "HEAD"],
            cwd=ROOT,
            check=False,
        ).returncode
        != 0
    ):
        raise TargetedInterventionError("HEAD does not contain the scientific freeze commit")

    design = load_json(DESIGN_PATH)
    if design.get("design_status") != "PRE_DISCLOSURE_AMENDMENT":
        raise TargetedInterventionError("Unexpected final-test design status")
    if design.get("test_disclosed_at_manifest_creation") is not False:
        raise TargetedInterventionError("Design manifest was not created pre-disclosure")
    if int(design["total_predeclared_contexts"]) != 48:
        raise TargetedInterventionError("Design does not contain 48 predeclared contexts")
    if int(design["contexts_per_scenario"]) != 12:
        raise TargetedInterventionError("Design does not contain 12 contexts per scenario")
    if len(design["held_out_scenario_ids"]) != 4 or len(
        set(design["held_out_scenario_ids"])
    ) != 4:
        raise TargetedInterventionError("Held-out scenario lock is not four unique IDs")
    if len(design["score_starts"]) != 12 or len(set(design["score_starts"])) != 12:
        raise TargetedInterventionError("Score-start lock is not 12 unique timestamps")
    score_starts = [datetime.fromisoformat(value) for value in design["score_starts"]]
    expected_months = list(range(1, 13))
    if [value.month for value in score_starts] != expected_months or any(
        value.year != 2025 or value.day != 22 or value.time() != datetime.min.time()
        for value in score_starts
    ):
        raise TargetedInterventionError("Score starts differ from the locked monthly calendar rule")
    if (
        int(design["warmup_hours"]),
        int(design["discard_hours"]),
        int(design["persisted_leadin_hours"]),
        int(design["scored_hours"]),
    ) != (504, 432, 72, 48):
        raise TargetedInterventionError("Locked 504/432/72/48 lifecycle changed")
    specs = _context_specs(design)
    if len(specs) != 48:
        raise TargetedInterventionError("Expanded context design is not exactly 48")
    for spec in specs:
        if spec["score_start"] - spec["simulation_start"] != timedelta(hours=504):
            raise TargetedInterventionError("Simulation start violates 504-hour warm-up")
        if spec["score_end_exclusive"] - spec["score_start"] != timedelta(hours=48):
            raise TargetedInterventionError("Scored interval violates 48-hour contract")
        if spec["simulation_start"].year != 2025 or spec["score_end_exclusive"].year != 2025:
            raise TargetedInterventionError("A locked context reaches outside 2025")

    for record in design["generator_authority"]:
        _assert_file_hash(ROOT / record["path"], record["sha256"], record["path"])
    config_record = design["active_v2_config_evidence"]
    _assert_file_hash(ROOT / config_record["path"], config_record["sha256"], "V2 config")
    fan_record = design["fan_selector_rule"]
    _assert_file_hash(
        ROOT / fan_record["design_artifact_path"],
        fan_record["design_artifact_file_sha256"],
        "locked fan design",
    )
    fan_design = load_design(ROOT / fan_record["design_artifact_path"])
    if fan_design["rule_hash"] != fan_record["locked_rule_sha256"]:
        raise TargetedInterventionError("Locked fan rule hash differs from design manifest")
    for field, relative in (
        ("forecast_h1_onnx_sha256", "models/forecast_h1.onnx"),
        ("forecast_h3_onnx_sha256", "models/forecast_h3.onnx"),
        ("inference_py_sha256", "inference.py"),
        ("feature_contract_sha256", "config/feature_contract.json"),
    ):
        _assert_file_hash(
            ROOT / design["frozen_model"]["bundle"] / relative,
            design["frozen_model"][field],
            f"frozen model evidence {relative}",
        )
    if require_clean_output:
        if OUTPUT_ROOT.exists():
            raise TargetedInterventionError(
                f"Refusing to overwrite an existing final-test artifact root: {OUTPUT_ROOT}"
            )
        if DISCLOSURE_PATH.exists():
            raise TargetedInterventionError(
                f"Disclosure record already exists; a second generation attempt is forbidden: {DISCLOSURE_PATH}"
            )
    return {
        "status": "PASS",
        "design": design,
        "design_manifest_sha256": sha256_file(DESIGN_PATH),
        "protocol_sha256": sha256_file(PROTOCOL_PATH),
        "contexts": specs,
        "head": git_output("rev-parse", "HEAD"),
    }


def write_first_disclosure_record(preflight: Mapping[str, Any]) -> dict[str, Any]:
    """Write the audit record before reading held-out configs or 2025 weather."""

    design = preflight["design"]
    payload = {
        "record_version": "final_test_disclosure_v1.0",
        "disclosure_timestamp_utc": utc_timestamp(),
        "git_head_at_disclosure": preflight["head"],
        "design_freeze_commit": DESIGN_FREEZE_COMMIT,
        "design_manifest_sha256": preflight["design_manifest_sha256"],
        "protocol_sha256": preflight["protocol_sha256"],
        "held_out_scenario_ids": design["held_out_scenario_ids"],
        "score_starts": design["score_starts"],
        "statement": "FINAL TEST data first accessed after pre-disclosure design freeze",
        "held_out_trajectory_payload_loaded_at_record_write": False,
        "year_2025_weather_loaded_at_record_write": False,
        "model_inference_executed": False,
        "model_metrics_observed": False,
        "model_predictions_produced": False,
        "retraining_executed": False,
        "retuning_executed": False,
        "model_reselection_executed": False,
    }
    write_json_lf_atomic(DISCLOSURE_PATH, payload)
    return payload


def validate_and_resolve_scenario_scope(
    design: Mapping[str, Any],
) -> dict[str, Any]:
    """Resolve canonical paths after disclosure without loading trajectory payloads."""

    heldout = list(design["held_out_scenario_ids"])
    canonical = read_canonical_index(CANONICAL_INDEX_PATH)
    development_manifest = load_json(DEVELOPMENT_MANIFEST_PATH)
    development = set(development_manifest["active_development_scenario_ids"])
    locked_heldout = list(development_manifest["held_out_scenario_ids_provenance_only"])
    membership = load_json(MEMBERSHIP_PATH)
    if heldout != locked_heldout or heldout != membership["heldout_ids"]:
        raise TargetedInterventionError("Design held-out IDs differ from locked provenance")
    if set(heldout) & development:
        raise TargetedInterventionError("A held-out TEST scenario belongs to development")
    if not set(heldout).issubset(canonical):
        raise TargetedInterventionError("A held-out TEST scenario is absent from canonical index")

    resolved: list[dict[str, Any]] = []
    for scenario_id in heldout:
        row = canonical[scenario_id]
        physics_path = resolve_config_path(row["physics_file"])
        ml_path = resolve_config_path(row["ml_file"])
        if not physics_path.is_file() or not ml_path.is_file():
            raise TargetedInterventionError(
                f"Canonical scenario path is missing for {scenario_id}"
            )
        resolved.append(
            {
                "scenario_id": scenario_id,
                "physics_path": physics_path.relative_to(ROOT).as_posix(),
                "ml_path": ml_path.relative_to(ROOT).as_posix(),
                "canonical_validation_status": row["validation_status"],
                "trajectory_payload_loaded_for_generation": False,
            }
        )
    return {
        "canonical_index_sha256": sha256_file(CANONICAL_INDEX_PATH),
        "development_ids": sorted(development),
        "heldout_ids": heldout,
        "resolved_paths": resolved,
        "canonical_trajectory_payload_loaded_for_generation": False,
    }


def _empty_status(spec: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "scenario_id": spec["scenario_id"],
        "score_start": spec["score_start"].isoformat(sep=" ", timespec="seconds"),
        "simulation_start": spec["simulation_start"].isoformat(
            sep=" ", timespec="seconds"
        ),
        "generation_status": "DESIGN_CONTEXT_GENERATION_FAILURE",
        "failure_stage": "UNKNOWN",
        "failure_code": "UNCLASSIFIED_EXCEPTION",
        "failure_message": "",
        "generated_runs": 0,
        "generated_pairs": 0,
        "generated_rows": 0,
        "generated_scored_rows": 0,
        "attempted_runs": 0,
        "attempted_pairs": 0,
    }


def _concise_run_record(
    *,
    frame: pd.DataFrame,
    result: Any,
    validation: Mapping[str, Any],
    role: str,
    schedule_id: str,
) -> dict[str, Any]:
    return {
        "run_id": str(frame["run_id"].iloc[0]),
        "scenario_id": str(frame["scenario_id"].iloc[0]),
        "window_id": str(frame["window_id"].iloc[0]),
        "split": str(frame["split"].iloc[0]),
        "role": role,
        "declared_intervention": str(frame["declared_intervention"].iloc[0]),
        "schedule_id": schedule_id,
        "rows": int(len(frame)),
        "scored_rows": int(frame["is_scored"].sum()),
        "status": str(validation["status"]),
        "physics_status": str(validation["physics"]["status"]),
        "rh_saturation_fraction_scored": float(
            validation["physics"]["rh_saturation_fraction_scored"]
        ),
        "soil_temperature_max_scored_c": float(
            validation["physics"]["soil_temperature_max_scored_c"]
        ),
        "runtime_seconds": float(result.runtime_seconds),
        "configuration_hash": str(frame["configuration_hash"].iloc[0]),
        "weather_hash": str(frame["weather_hash"].iloc[0]),
    }


def generate_one_context(spec: Mapping[str, Any]) -> ContextResult:
    """Generate one immutable context; return no rows when any required gate fails."""

    status = _empty_status(spec)
    frames: list[pd.DataFrame] = []
    run_records: list[dict[str, Any]] = []
    pair_records: list[dict[str, Any]] = []
    fan_selections: list[dict[str, Any]] = []
    stage = "CONTEXT_INITIALIZATION"
    try:
        config = load_config(CONFIG_PATH)
        design = load_design(FAN_DESIGN_PATH)
        schedules = parse_schedules(config)
        schedule_ids = [str(value) for value in config["full"]["schedule_ids"]]
        _require(
            len(schedule_ids) == 6,
            stage,
            "SCHEDULE_COUNT_MISMATCH",
            "Authoritative full schedule list does not contain six interventions",
        )

        stage = "PARAMETER_LOADING"
        manifest_by_id = {
            row["parameter_set_id"]: row for row in read_v2_manifest(PARAMETER_MANIFEST_PATH)
        }
        scenario_id = str(spec["scenario_id"])
        _require(
            scenario_id in manifest_by_id,
            stage,
            "SCENARIO_NOT_IN_APPROVED_PARAMETER_UNIVERSE",
            f"Approved parameter row missing: {scenario_id}",
        )
        parameter_config, configuration_hash = load_verified_parameters(
            manifest_by_id[scenario_id]
        )
        score_start = spec["score_start"]
        simulation_start = spec["simulation_start"]
        window = WindowSpec(
            window_id=str(spec["window_id"]),
            split="TEST",
            simulation_start=simulation_start,
            score_start=score_start,
        )
        total_hours = int(config["physics_warmup_hours"]) + int(config["scored_hours"])
        _require(
            total_hours == 552 and total_hours % 24 == 0,
            stage,
            "LIFECYCLE_DURATION_MISMATCH",
            "Authoritative V2 lifecycle is not 552 whole hours",
        )
        base = parameter_config.to_model_parameters()
        parameters = replace(
            base,
            simulation=replace(
                base.simulation,
                duration_days=total_hours // 24,
                internal_timestep_s=int(config["internal_dt_seconds"]),
            ),
        )

        stage = "WEATHER_LOADING"
        weather, quality = load_and_validate_weather_window(
            WEATHER_PATH, simulation_start, total_hours // 24
        )
        weather_timestamps = [datetime.fromisoformat(item.timestamp) for item in weather]
        _require(
            all(value.year == 2025 for value in weather_timestamps),
            stage,
            "NON_2025_SIMULATION_FORCING",
            "Selected TEST forcing contains a timestamp outside 2025",
        )
        _require(
            weather_timestamps[0] == simulation_start
            and weather_timestamps[-1] == score_start + timedelta(hours=48),
            stage,
            "WEATHER_BOUNDARY_MISMATCH",
            "Selected forcing does not match the locked lifecycle boundaries",
        )
        weather_hash = forcing_hash(weather)
        sim_hash = simulator_hash()

        context_token = f"{scenario_id}__{score_start:%Y_%m}"
        trace_id = f"final_test__{context_token}__controller_trace"
        control_id = f"final_test__{context_token}__control"
        persisted_start = score_start - timedelta(
            hours=int(config["persisted_lead_in_hours"])
        )

        stage = "CONTROLLER_TRACE"
        trace_policy = ControllerTracePolicy()
        trace_parameters = replace(
            parameters,
            simulation=replace(parameters.simulation, simulation_id=trace_id),
        )
        trace_result = run_simulation(
            weather,
            trace_parameters,
            internal_timestep_s=int(config["internal_dt_seconds"]),
            weather_quality=quality,
            control_policy=trace_policy,
            collect_interval_exposure=True,
        )
        reference_steps = trace_policy.steps

        stage = "CONTROL_REPLAY"
        control_policy = AssignedDutyPolicy(
            config, score_start, None, parameters, reference_steps
        )
        control_parameters = replace(
            parameters,
            simulation=replace(parameters.simulation, simulation_id=control_id),
        )
        control_result = run_simulation(
            weather,
            control_parameters,
            internal_timestep_s=int(config["internal_dt_seconds"]),
            weather_quality=quality,
            control_policy=control_policy,
            collect_interval_exposure=True,
        )
        _require(
            _minute_plan_exact(reference_steps, control_policy),
            stage,
            "MINUTE_PLAN_REPLAY_MISMATCH",
            "AssignedDutyPolicy does not exactly replay the controller minute plan",
        )
        _require(
            _replay_exact(trace_result, control_result),
            stage,
            "CONTROL_TRAJECTORY_REPLAY_MISMATCH",
            "Controller trace and open-loop replay trajectories differ",
        )

        stage = "CONTROL_TRANSITION_BUILD"
        control_metadata = _metadata(
            run_id=control_id,
            scenario_id=scenario_id,
            window=window,
            pair_id=f"final_test_shared_control__{context_token}",
            control_run_id=control_id,
            intervention_run_id="SHARED_BY_SIX_LOCKED_PAIRS",
            schedule_id="frozen_control",
            declared_intervention="shared_control",
            pair_role="CONTROL",
            configuration_hash=configuration_hash,
            weather_hash=weather_hash,
        )
        control_frame = cast_contract_dtypes(
            pd.DataFrame(
                transition_rows(
                    control_result,
                    weather,
                    control_policy,
                    control_parameters,
                    control_metadata,
                    persisted_start,
                    score_start,
                    sim_hash,
                )
            ).loc[:, REQUIRED_COLUMNS]
        )
        control_validation = _run_validation(
            control_id, control_frame, control_result, control_parameters, config
        )
        status["attempted_runs"] = 1
        _require(
            control_validation["status"] == "PASS",
            "CONTROL_VALIDATION",
            "CONTROL_RUN_REJECTED",
            json.dumps(
                {
                    "contract_errors": control_validation["contract_errors"],
                    "physics_failures": control_validation["physics"]["failures"],
                    "lifecycle": control_validation["data_lifecycle"]["status"],
                    "action_semantics": control_validation["assigned_action_semantics"]["status"],
                },
                separators=(",", ":"),
            ),
        )
        frames.append(control_frame)
        run_records.append(
            _concise_run_record(
                frame=control_frame,
                result=control_result,
                validation=control_validation,
                role="CONTROL",
                schedule_id="frozen_control",
            )
        )

        stage = "FAN_SELECTOR_INPUT"
        selector_plan = _plan_frame(
            scenario_id,
            "TEST",
            window,
            control_policy,
            configuration_hash,
            weather_hash,
            int(config["persisted_lead_in_hours"]),
            int(config["scored_hours"]),
        )
        scored_plan = selector_plan.loc[
            pd.to_datetime(selector_plan["timestamp_start"]) >= score_start
        ].reset_index(drop=True)

        for schedule_id in schedule_ids:
            stage = f"SCHEDULE_CONSTRUCTION:{schedule_id}"
            base_schedule = schedules[schedule_id]
            selected_offsets: tuple[int, ...] | None = None
            schedule = base_schedule
            if base_schedule.actuator == "fan_state":
                selection = select_fan_schedule(
                    scored_plan, score_start, float(base_schedule.duty_fraction), design
                )
                selected_offsets = selection.selected_start_offsets
                schedule = ScheduleSpec(
                    schedule_id=schedule_id,
                    actuator="fan_state",
                    duty_fraction=float(base_schedule.duty_fraction),
                    episodes=tuple(
                        (offset // 24, offset % 24, 3)
                        for offset in selection.selected_start_offsets
                    ),
                )
                fan_selections.append(
                    {
                        "scenario_id": scenario_id,
                        "window_id": window.window_id,
                        "score_start": score_start.isoformat(
                            sep=" ", timespec="seconds"
                        ),
                        "schedule_id": schedule_id,
                        "duty_level": float(base_schedule.duty_fraction),
                        "eligible_start_offsets": list(selection.eligible_start_offsets),
                        "selected_start_offsets": list(selection.selected_start_offsets),
                    }
                )
            offsets = _event_offsets(schedule)
            _require(
                len(offsets) == 4,
                stage,
                "LOCKED_EVENT_COUNT_MISMATCH",
                f"{schedule_id} does not contain four locked three-hour events",
            )
            if selected_offsets is not None:
                _require(
                    tuple(offsets) == tuple(selected_offsets),
                    stage,
                    "FAN_SELECTION_RECONSTRUCTION_MISMATCH",
                    f"{schedule_id} offsets differ after schedule reconstruction",
                )

            pair_id = f"final_test_pair__{context_token}__{schedule_id}"
            intervention_id = f"final_test__{context_token}__{schedule_id}"
            intervention_policy = AssignedDutyPolicy(
                config, score_start, schedule, parameters, reference_steps
            )
            intervention_parameters = replace(
                parameters,
                simulation=replace(
                    parameters.simulation, simulation_id=intervention_id
                ),
            )
            stage = f"INTERVENTION_SIMULATION:{schedule_id}"
            intervention_result = run_simulation(
                weather,
                intervention_parameters,
                internal_timestep_s=int(config["internal_dt_seconds"]),
                weather_quality=quality,
                control_policy=intervention_policy,
                collect_interval_exposure=True,
            )
            intervention_metadata = _metadata(
                run_id=intervention_id,
                scenario_id=scenario_id,
                window=window,
                pair_id=pair_id,
                control_run_id=control_id,
                intervention_run_id=intervention_id,
                schedule_id=schedule_id,
                declared_intervention=schedule.actuator,
                pair_role="INTERVENTION",
                configuration_hash=configuration_hash,
                weather_hash=weather_hash,
            )
            intervention_frame = cast_contract_dtypes(
                pd.DataFrame(
                    transition_rows(
                        intervention_result,
                        weather,
                        intervention_policy,
                        intervention_parameters,
                        intervention_metadata,
                        persisted_start,
                        score_start,
                        sim_hash,
                    )
                ).loc[:, REQUIRED_COLUMNS]
            )
            intervention_validation = _run_validation(
                intervention_id,
                intervention_frame,
                intervention_result,
                intervention_parameters,
                config,
            )
            status["attempted_runs"] = int(status["attempted_runs"]) + 1
            _require(
                intervention_validation["status"] == "PASS",
                f"RUN_VALIDATION:{schedule_id}",
                "INTERVENTION_RUN_REJECTED",
                json.dumps(
                    {
                        "contract_errors": intervention_validation["contract_errors"],
                        "physics_failures": intervention_validation["physics"]["failures"],
                        "lifecycle": intervention_validation["data_lifecycle"]["status"],
                        "action_semantics": intervention_validation["assigned_action_semantics"]["status"],
                    },
                    separators=(",", ":"),
                ),
            )

            stage = f"PAIR_VALIDATION:{schedule_id}"
            pair_validation = validate_matched_pair(
                control_frame,
                intervention_frame,
                schedule.actuator,
                offsets,
                score_start,
                same_initial_state=(
                    asdict(control_result.initial_state)
                    == asdict(intervention_result.initial_state)
                ),
            )
            status["attempted_pairs"] = int(status["attempted_pairs"]) + 1
            _require(
                pair_validation["status"] == "PASS",
                stage,
                "MATCHED_PAIR_REJECTED",
                json.dumps(pair_validation["failures"], separators=(",", ":")),
            )
            frames.append(intervention_frame)
            run_records.append(
                _concise_run_record(
                    frame=intervention_frame,
                    result=intervention_result,
                    validation=intervention_validation,
                    role="INTERVENTION",
                    schedule_id=schedule_id,
                )
            )
            pair_records.append(
                {
                    "pair_id": pair_id,
                    "control_run_id": control_id,
                    "intervention_run_id": intervention_id,
                    "scenario_id": scenario_id,
                    "window_id": window.window_id,
                    "split": "TEST",
                    "declared_intervention": schedule.actuator,
                    "schedule_id": schedule_id,
                    "duty_level": float(schedule.duty_fraction),
                    "event_offsets": json.dumps(list(offsets), separators=(",", ":")),
                    "status": pair_validation["status"],
                    "changed_plan_rows": int(pair_validation["changed_plan_rows"]),
                    "same_initial_state": bool(pair_validation["same_initial_state"]),
                    "same_history_before_first_intervention": bool(
                        pair_validation["same_history_before_first_intervention"]
                    ),
                    "only_declared_axis_differs": bool(
                        pair_validation["only_declared_axis_differs"]
                    ),
                    "raw_clean_3h_event_offsets": json.dumps(
                        pair_validation["raw_clean_3h_event_offsets"],
                        separators=(",", ":"),
                    ),
                    "matched_delta_clean_3h_event_offsets": json.dumps(
                        pair_validation["matched_delta_clean_3h_event_offsets"],
                        separators=(",", ":"),
                    ),
                }
            )

        stage = "CONTEXT_COMPLETENESS"
        _require(
            len(frames) == 7 and len(run_records) == 7 and len(pair_records) == 6,
            stage,
            "CONTEXT_STRUCTURE_MISMATCH",
            "Successful context does not contain 7 runs and 6 pairs",
        )
        generated_rows = sum(len(frame) for frame in frames)
        generated_scored_rows = sum(int(frame["is_scored"].sum()) for frame in frames)
        status.update(
            {
                "generation_status": "SUCCESS",
                "failure_stage": "NONE",
                "failure_code": "NONE",
                "failure_message": "",
                "generated_runs": 7,
                "generated_pairs": 6,
                "generated_rows": generated_rows,
                "generated_scored_rows": generated_scored_rows,
            }
        )
        return ContextResult(
            int(spec["order"]), status, frames, run_records, pair_records, fan_selections
        )
    except Exception as exc:  # one immutable context is rejected, never substituted
        if isinstance(exc, ContextGenerationFailure):
            status["failure_stage"] = exc.stage
            status["failure_code"] = exc.code
        else:
            status["failure_stage"] = stage
            status["failure_code"] = type(exc).__name__
        status["failure_message"] = str(exc)
        status["generated_runs"] = 0
        status["generated_pairs"] = 0
        status["generated_rows"] = 0
        status["generated_scored_rows"] = 0
        return ContextResult(int(spec["order"]), status, [], [], [], [])


def _cast_release_dtypes(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    for column in STRING_COLUMNS:
        result[column] = result[column].astype("string")
    for column in INT8_COLUMNS:
        result[column] = result[column].astype("int8")
    for column in BOOL_COLUMNS:
        result[column] = result[column].astype("bool")
    for column in FLOAT64_COLUMNS:
        result[column] = result[column].astype("float64")
    return result.loc[:, COLUMN_ORDER]


def attach_release_annotations(source: pd.DataFrame) -> pd.DataFrame:
    """Attach the already-predeclared V2 release flags to accepted TEST rows."""

    result = source.copy()
    saturation = (result["is_scored"].astype(int) == 1) & (
        result["air_humidity_end"].astype(float) >= 100.0 - 1e-9
    )
    result["rh_target_at_saturation_cap"] = saturation
    result["humidity_target_limited_fidelity"] = saturation
    result["near_saturation_domain_warning"] = saturation
    # Only fully run-valid, pair-valid contexts reach this function.
    result["hard_scientific_validity_pass"] = True
    result["required_pair_integrity_pass"] = True
    result["training_target_eligible"] = result["is_scored"].astype(int).eq(1)
    result["training_ineligibility_reason"] = np.where(
        result["is_scored"].astype(int).eq(1), "NONE", "NOT_SCORED_HISTORY"
    )
    result["default_model_feature"] = False
    result = result.sort_values(
        list(CANONICAL_SORT_ORDER), kind="mergesort"
    ).reset_index(drop=True)
    return _cast_release_dtypes(result)


def _empty_release_frame() -> pd.DataFrame:
    data: dict[str, pd.Series] = {}
    for column in COLUMN_ORDER:
        if column in STRING_COLUMNS:
            dtype = "string"
        elif column in INT8_COLUMNS:
            dtype = "int8"
        elif column in BOOL_COLUMNS:
            dtype = "bool"
        else:
            dtype = "float64"
        data[column] = pd.Series(dtype=dtype)
    return pd.DataFrame(data).loc[:, COLUMN_ORDER]


def _dtype_name(series: pd.Series) -> str:
    if pd.api.types.is_string_dtype(series.dtype):
        return "string"
    return str(series.dtype)


def validate_generated_dataset(
    frame: pd.DataFrame,
    statuses: pd.DataFrame,
    run_records: pd.DataFrame,
    pair_records: pd.DataFrame,
    design: Mapping[str, Any],
    development_ids: Sequence[str],
) -> dict[str, Any]:
    """Validate generation/scientific contract without constructing predictions."""

    errors: list[str] = []
    contract = schema_contract()
    if tuple(frame.columns) != tuple(COLUMN_ORDER):
        errors.append("release column order differs from Targeted V2")
    actual_dtypes = {column: _dtype_name(frame[column]) for column in frame.columns}
    expected_dtypes = {item["name"]: item["dtype"] for item in contract["columns"]}
    if actual_dtypes != expected_dtypes:
        errors.append("release dtypes differ from Targeted V2 schema contract")
    if contract["schema_fingerprint"] != "be75548ae798ad86acd402cbf9695de0db9747c7633c0a5b28828fa25a2bad20":
        errors.append("authoritative Targeted V2 schema fingerprint changed")

    heldout = set(design["held_out_scenario_ids"])
    observed = set(frame["scenario_id"].astype(str)) if not frame.empty else set()
    if not observed.issubset(heldout):
        errors.append(f"non-held-out scenario in TEST: {sorted(observed - heldout)}")
    if observed & set(development_ids):
        errors.append("development scenario entered TEST")
    if not frame.empty and set(frame["split"].astype(str)) != {"TEST"}:
        errors.append("TEST dataset contains a non-TEST split label")

    if len(statuses) != 48 or statuses[
        ["scenario_id", "score_start"]
    ].duplicated().any():
        errors.append("predeclared context accounting is not exactly 48 unique rows")
    allowed_status = {"SUCCESS", "DESIGN_CONTEXT_GENERATION_FAILURE"}
    if set(statuses["generation_status"]) - allowed_status:
        errors.append("unknown context generation status")
    planned_keys = {
        (spec["scenario_id"], spec["score_start"].isoformat(sep=" ", timespec="seconds"))
        for spec in _context_specs(design)
    }
    observed_keys = set(
        zip(statuses["scenario_id"], statuses["score_start"], strict=True)
    )
    if planned_keys != observed_keys:
        errors.append("context status keys differ from the locked design")

    failed = statuses["generation_status"] == "DESIGN_CONTEXT_GENERATION_FAILURE"
    if not (
        statuses.loc[failed, [
            "generated_runs",
            "generated_pairs",
            "generated_rows",
            "generated_scored_rows",
        ]]
        .eq(0)
        .all()
        .all()
    ):
        errors.append("failed context contributed rows/runs to TEST")
    successful = statuses["generation_status"] == "SUCCESS"
    expected_success = pd.DataFrame(
        {
            "generated_runs": 7,
            "generated_pairs": 6,
            "generated_rows": 840,
            "generated_scored_rows": 336,
        },
        index=statuses.index,
    )
    if successful.any() and not statuses.loc[
        successful,
        ["generated_runs", "generated_pairs", "generated_rows", "generated_scored_rows"],
    ].equals(
        expected_success.loc[
            successful,
            ["generated_runs", "generated_pairs", "generated_rows", "generated_scored_rows"],
        ]
    ):
        errors.append("successful context does not have exact 7/6/840/336 structure")

    successful_count = int(successful.sum())
    expected_counts = {
        "runs": successful_count * 7,
        "pairs": successful_count * 6,
        "rows": successful_count * 840,
        "scored_rows": successful_count * 336,
    }
    actual_counts = {
        "runs": int(frame["run_id"].nunique()) if not frame.empty else 0,
        "pairs": int(len(pair_records)),
        "rows": int(len(frame)),
        "scored_rows": int(frame["is_scored"].sum()) if not frame.empty else 0,
    }
    if actual_counts != expected_counts:
        errors.append(
            f"actual counts do not equal successful-context derivation: {actual_counts}"
        )
    if len(run_records) != actual_counts["runs"]:
        errors.append("run validation record count differs from dataset run count")
    if not run_records.empty and set(run_records["status"]) != {"PASS"}:
        errors.append("a persisted run did not pass authoritative validation")
    if not pair_records.empty and set(pair_records["status"]) != {"PASS"}:
        errors.append("a persisted pair did not pass authoritative validation")

    source_contract = validate_contract_frame(frame.loc[:, SOURCE_COLUMNS])
    if not source_contract.passed:
        errors.extend(f"source contract: {item}" for item in source_contract.errors)
    numeric = frame.loc[:, list(SOURCE_NUMERIC_COLUMNS)].to_numpy(dtype=float)
    if not np.isfinite(numeric).all():
        errors.append("source numeric fields contain NaN/Inf")
    if frame.isna().any().any():
        errors.append("release frame contains null values")
    if frame.duplicated(list(PRIMARY_KEY)).any():
        errors.append("duplicate (run_id, timestamp_start) primary key")
    for column in ASSIGNED_PLAN_COLUMNS:
        if not frame[column].between(0.0, 1.0).all():
            errors.append(f"assigned action outside [0,1]: {column}")

    timestamps = pd.to_datetime(frame["timestamp_start"], errors="coerce")
    ends = pd.to_datetime(frame["timestamp_end"], errors="coerce")
    if timestamps.isna().any() or ends.isna().any():
        errors.append("unparseable TEST timestamp")
    elif not frame.empty:
        if not timestamps.dt.year.eq(2025).all() or not ends.dt.year.eq(2025).all():
            errors.append("persisted TEST transition lies outside 2025")
        if not (ends - timestamps).eq(pd.Timedelta(hours=1)).all():
            errors.append("TEST transition does not span exactly one hour")

    continuity = temporal_chain_validation(frame.loc[:, SOURCE_COLUMNS])
    if continuity["status"] != "PASS":
        errors.extend(continuity["failures"])
    run_context_columns = (
        "scenario_id",
        "parameter_set_id",
        "window_id",
        "split",
        "configuration_hash",
        "weather_hash",
    )
    horizon_eligible = {"h1": 0, "h3": 0}
    planned_windows = {
        f"final_test_{datetime.fromisoformat(value):%Y_%m}": datetime.fromisoformat(value)
        for value in design["score_starts"]
    }
    for run_id, group in frame.groupby("run_id", sort=False):
        ordered = group.sort_values("timestamp_start").reset_index(drop=True)
        if len(ordered) != 120 or ordered["is_scored"].astype(int).tolist() != [0] * 72 + [1] * 48:
            errors.append(f"run lifecycle is not 72+48: {run_id}")
            continue
        if any(ordered[column].nunique(dropna=False) != 1 for column in run_context_columns):
            errors.append(f"trajectory context mixing within run: {run_id}")
        run_times = pd.to_datetime(ordered["timestamp_start"])
        if not run_times.diff().dropna().eq(pd.Timedelta(hours=1)).all():
            errors.append(f"non-contiguous timestamps within run: {run_id}")
        window_id = str(ordered["window_id"].iloc[0])
        if window_id not in planned_windows:
            errors.append(f"unplanned score window in TEST: {window_id}")
            continue
        score_start = planned_windows[window_id]
        scored_times = run_times[ordered["is_scored"].astype(int).eq(1)]
        expected_scored = pd.date_range(score_start, periods=48, freq="h")
        if not np.array_equal(scored_times.to_numpy(), expected_scored.to_numpy()):
            errors.append(f"scored timestamps differ from locked window: {run_id}")
        first_scored_index = int(np.flatnonzero(ordered["is_scored"].to_numpy())[0])
        if first_scored_index < 24:
            errors.append(f"24-hour lookback is not self-contained: {run_id}")
        else:
            horizon_eligible["h1"] += 48
            # Origins 0..45 have three in-run action intervals and t+3 truth.
            horizon_eligible["h3"] += 46
            for local in range(46):
                origin = first_scored_index + local
                block = run_times.iloc[origin : origin + 3]
                if len(block) != 3 or not block.diff().dropna().eq(pd.Timedelta(hours=1)).all():
                    errors.append(f"H3 construction would cross a run boundary: {run_id}")
                    break

    saturation = (frame["is_scored"].astype(int) == 1) & (
        frame["air_humidity_end"].astype(float) >= 100.0 - 1e-9
    )
    for column in (
        "rh_target_at_saturation_cap",
        "humidity_target_limited_fidelity",
        "near_saturation_domain_warning",
    ):
        if not np.array_equal(frame[column].to_numpy(dtype=bool), saturation.to_numpy()):
            errors.append(f"limited-fidelity annotation mismatch: {column}")
    if not frame["hard_scientific_validity_pass"].all():
        errors.append("persisted TEST contains a hard-invalid row")
    if not frame["required_pair_integrity_pass"].all():
        errors.append("persisted TEST contains a pair-invalid row")
    expected_eligible = frame["is_scored"].astype(int).eq(1)
    if not np.array_equal(
        frame["training_target_eligible"].to_numpy(dtype=bool),
        expected_eligible.to_numpy(),
    ):
        errors.append("target eligibility annotation differs from scored-row semantics")
    if frame["default_model_feature"].any():
        errors.append("audit annotations were enabled as default model features")

    failed_keys = set(
        zip(
            statuses.loc[failed, "scenario_id"],
            statuses.loc[failed, "score_start"],
            strict=True,
        )
    )
    dataset_keys = {
        (
            str(row.scenario_id),
            planned_windows[str(row.window_id)].isoformat(sep=" ", timespec="seconds"),
        )
        for row in frame[["scenario_id", "window_id"]].drop_duplicates().itertuples(index=False)
    }
    if failed_keys & dataset_keys:
        errors.append("a failed context was substituted or persisted")

    return {
        "status": "PASS" if not errors else "FAIL",
        "errors": errors,
        "scenario_isolation": "PASS" if not observed - heldout and not observed & set(development_ids) else "FAIL",
        "temporal_isolation": "PASS"
        if frame.empty or (timestamps.dt.year.eq(2025).all() and ends.dt.year.eq(2025).all())
        else "FAIL",
        "simulation_forcing_years": [2025],
        "year_2024_used_as_simulation_forcing": False,
        "authoritative_weather_loader_full_source_validation_scan": True,
        "design_conformance": "PASS" if planned_keys == observed_keys else "FAIL",
        "no_substitution": "PASS" if not failed_keys & dataset_keys else "FAIL",
        "run_boundaries": "PASS"
        if not any("run" in error.lower() or "trajectory" in error.lower() for error in errors)
        else "FAIL",
        "schema": "PASS" if tuple(frame.columns) == tuple(COLUMN_ORDER) and actual_dtypes == expected_dtypes else "FAIL",
        "schema_fingerprint": contract["schema_fingerprint"],
        "numeric_validity": "PASS"
        if np.isfinite(numeric).all() and not frame.isna().any().any()
        else "FAIL",
        "action_bounds": "PASS"
        if all(frame[column].between(0.0, 1.0).all() for column in ASSIGNED_PLAN_COLUMNS)
        else "FAIL",
        "row_lifecycle": "PASS"
        if actual_counts["rows"] == successful_count * 840
        and actual_counts["scored_rows"] == successful_count * 336
        else "FAIL",
        "ground_truth_availability": {
            "status": "PASS" if not any("H3" in error or "lookback" in error for error in errors) else "FAIL",
            "lookback_hours": 24,
            "h1_eligible_origins_without_crossing_run": horizon_eligible["h1"],
            "h3_eligible_origins_without_crossing_run": horizon_eligible["h3"],
            "windows_constructed": False,
            "model_inference_executed": False,
        },
        "expected_from_successful_contexts": expected_counts,
        "actual": actual_counts,
    }


def _write_report(
    *,
    disclosure: Mapping[str, Any],
    statuses: pd.DataFrame,
    counts: Mapping[str, Any],
    validation: Mapping[str, Any],
    parquet_sha256: str,
) -> None:
    successful = int((statuses["generation_status"] == "SUCCESS").sum())
    failed = len(statuses) - successful
    failure_rows = statuses.loc[
        statuses["generation_status"] == "DESIGN_CONTEXT_GENERATION_FAILURE"
    ]
    failure_lines = (
        ["- Không có context thất bại."]
        if failure_rows.empty
        else [
            "- "
            + f"`{row.scenario_id}` × `{row.score_start}`: "
            + f"`{row.failure_stage}` / `{row.failure_code}` — {row.failure_message}"
            for row in failure_rows.itertuples(index=False)
        ]
    )
    text = f"""# Báo cáo sinh FINAL INDEPENDENT TEST V1

## Điểm khóa và disclosure

- Commit khóa thiết kế trước disclosure: `{DESIGN_FREEZE_COMMIT}`.
- Lần truy cập TEST đầu tiên: `{disclosure['disclosure_timestamp_utc']}`.
- Git HEAD tại disclosure: `{disclosure['git_head_at_disclosure']}`.
- Design manifest SHA256: `{disclosure['design_manifest_sha256']}`.
- Protocol SHA256: `{disclosure['protocol_sha256']}`.

## Phạm vi predeclared

- Context đã khóa: 48 (4 held-out scenarios × 12 mốc tháng).
- Context sinh thành công: {successful}.
- Context thất bại: {failed}.
- Tỷ lệ thất bại: {failed / 48:.6f}.
- Thay thế ngày/context: **KHÔNG**.
- Lifecycle: 504 giờ warm-up liên tục, bỏ 432 giờ, giữ 72 giờ lead-in,
  chấm điểm 48 giờ.

## Failure evidence

{chr(10).join(failure_lines)}

## Dataset thực tế

- Runs: {counts['run_count']} / expected maximum 336.
- Matched pairs: {counts['pair_count']} / expected maximum 288.
- Persisted rows: {counts['row_count']} / expected maximum 40,320.
- Scored rows: {counts['scored_row_count']} / expected maximum 16,128.
- Parquet SHA256: `{parquet_sha256}`.
- Schema fingerprint: `{validation['schema_fingerprint']}`.

Mọi chênh lệch so với expected maximum chỉ được phép bằng đúng số context
predeclared bị authoritative generator/validator từ chối; không có context thay
thế và không có dịch chuyển `score_start`.

## Validation

- Scenario isolation: `{validation['scenario_isolation']}`.
- Temporal isolation: `{validation['temporal_isolation']}`.
- Design conformance: `{validation['design_conformance']}`.
- No substitution: `{validation['no_substitution']}`.
- Run boundaries: `{validation['run_boundaries']}`.
- Schema: `{validation['schema']}`.
- Numeric validity: `{validation['numeric_validity']}`.
- Assigned action bounds: `{validation['action_bounds']}`.
- Row lifecycle: `{validation['row_lifecycle']}`.
- Ground-truth availability without crossing run: `{validation['ground_truth_availability']['status']}`.

`load_and_validate_weather_window()` kiểm tra tính liên tục của toàn bộ source
weather CSV theo implementation authoritative, nhưng slice forcing đưa vào mọi
simulation TEST chỉ chứa năm 2025. Không dùng một timestamp năm 2024 làm warm-up
hay forcing của trajectory TEST.

## Ranh giới milestone

- Frozen GRUResidual/ONNX inference: **KHÔNG CHẠY**.
- Prediction files: **KHÔNG TẠO**.
- MAE/R²/nMAE hoặc prediction residual: **KHÔNG TÍNH / KHÔNG XEM**.
- Retraining, retuning, model reselection: **KHÔNG**.
"""
    REPORT_PATH.write_text(text, encoding="utf-8", newline="\n")


def generate(*, workers: int) -> dict[str, Any]:
    started = time.perf_counter()
    preflight = verify_pre_disclosure_inputs(require_clean_output=True)
    disclosure = write_first_disclosure_record(preflight)
    # This is the first post-record access to held-out scope metadata.
    scope = validate_and_resolve_scenario_scope(preflight["design"])

    results: list[ContextResult] = []
    specs = preflight["contexts"]
    if workers == 1:
        for index, spec in enumerate(specs, start=1):
            result = generate_one_context(spec)
            results.append(result)
            print(
                f"[{index:02d}/48] {result.status['scenario_id']} "
                f"{result.status['score_start']} {result.status['generation_status']}",
                flush=True,
            )
    else:
        with ProcessPoolExecutor(max_workers=workers) as executor:
            futures = {executor.submit(generate_one_context, spec): spec for spec in specs}
            completed = 0
            for future in as_completed(futures):
                result = future.result()
                results.append(result)
                completed += 1
                print(
                    f"[{completed:02d}/48] {result.status['scenario_id']} "
                    f"{result.status['score_start']} {result.status['generation_status']}",
                    flush=True,
                )
    results.sort(key=lambda item: item.order)

    statuses = pd.DataFrame([item.status for item in results]).loc[:, STATUS_COLUMNS]
    successful_results = [
        item for item in results if item.status["generation_status"] == "SUCCESS"
    ]
    source_frames = [frame for item in successful_results for frame in item.frames]
    if source_frames:
        source = cast_contract_dtypes(
            pd.concat(source_frames, ignore_index=True).loc[:, REQUIRED_COLUMNS]
        )
        release_frame = attach_release_annotations(source)
    else:
        release_frame = _empty_release_frame()
    run_records = pd.DataFrame(
        [record for item in successful_results for record in item.run_records]
    )
    pair_records = pd.DataFrame(
        [record for item in successful_results for record in item.pair_records]
    )
    fan_selections = [
        record for item in successful_results for record in item.fan_selections
    ]

    validation = validate_generated_dataset(
        release_frame,
        statuses,
        run_records,
        pair_records,
        preflight["design"],
        scope["development_ids"],
    )
    if validation["status"] != "PASS":
        raise TargetedInterventionError(
            "FINAL TEST dataset validation failed: " + "; ".join(validation["errors"])
        )

    OUTPUT_ROOT.mkdir(parents=True, exist_ok=False)
    write_frame_atomic(CONTEXT_STATUS_PATH, statuses)
    write_frame_atomic(RUN_STATUS_PATH, run_records)
    write_frame_atomic(PAIR_STATUS_PATH, pair_records)
    write_frame_atomic(TEST_PATH, release_frame, parquet=True)
    parquet_sha256 = sha256_file(TEST_PATH)
    context_sha256 = sha256_file(CONTEXT_STATUS_PATH)
    run_status_sha256 = sha256_file(RUN_STATUS_PATH)
    pair_status_sha256 = sha256_file(PAIR_STATUS_PATH)

    successful_count = int(
        (statuses["generation_status"] == "SUCCESS").sum()
    )
    failed_count = 48 - successful_count
    counts = {
        "run_count": int(release_frame["run_id"].nunique()),
        "pair_count": int(len(pair_records)),
        "row_count": int(len(release_frame)),
        "scored_row_count": int(release_frame["is_scored"].sum()),
        "rows_per_run_distribution": {
            str(key): int(value)
            for key, value in release_frame.groupby("run_id").size().value_counts().sort_index().items()
        },
        "scored_rows_per_run_distribution": {
            str(key): int(value)
            for key, value in release_frame.groupby("run_id")["is_scored"].sum().value_counts().sort_index().items()
        },
    }
    contract = schema_contract()
    source_hashes = {
        record["path"]: record["sha256"]
        for record in preflight["design"]["generator_authority"]
    }
    source_hashes["final_test_generation.py"] = sha256_file(WRAPPER_PATH)
    source_hashes["targeted_intervention_v2.yaml"] = sha256_file(CONFIG_PATH)
    source_hashes["targeted_v2_release_contract.py"] = sha256_file(
        ROOT / "targeted_v2_release_contract.py"
    )
    manifest = {
        "manifest_version": "final_independent_test_dataset_v1.0",
        "release_name": "FINAL_INDEPENDENT_TEST_V1",
        "release_version": "1.0.0",
        "status": "PASS" if failed_count == 0 else "PASS_WITH_PREDECLARED_CONTEXT_FAILURES",
        "created_at_utc": utc_timestamp(),
        "source_release_name": SOURCE_RELEASE_NAME,
        "source_release_version": SOURCE_RELEASE_VERSION,
        "source_generator_paths_sha256": source_hashes,
        "git_commit_at_generation": preflight["head"],
        "design_freeze_commit": DESIGN_FREEZE_COMMIT,
        "design_manifest_sha256": preflight["design_manifest_sha256"],
        "protocol_sha256": preflight["protocol_sha256"],
        "disclosure_record_sha256": sha256_file(DISCLOSURE_PATH),
        "canonical_index": {
            "path": CANONICAL_INDEX_PATH.relative_to(ROOT).as_posix(),
            "sha256": scope["canonical_index_sha256"],
            "heldout_paths_resolved": True,
            "heldout_trajectory_payload_loaded_for_generation": False,
        },
        "parameter_manifest_sha256": sha256_file(PARAMETER_MANIFEST_PATH),
        "weather_source_sha256": sha256_file(WEATHER_PATH),
        "simulator_source_sha256": sha256_file(ROOT / "physics" / "simulator.py"),
        "physics_bundle_sha256": simulator_hash(),
        "scope": {
            "held_out_scenario_ids": preflight["design"]["held_out_scenario_ids"],
            "development_scenario_ids_excluded": scope["development_ids"],
            "temporal_domain": preflight["design"]["temporal_test_range"],
            "score_starts": preflight["design"]["score_starts"],
            "contexts_predeclared": 48,
            "successful_contexts": successful_count,
            "failed_contexts": failed_count,
            "failure_rate": failed_count / 48,
            "simulation_forcing_years": [2025],
            "year_2024_used_as_simulation_forcing": False,
            "year_2026_used": False,
        },
        "lifecycle": {
            "physics_warmup_hours": 504,
            "discarded_warmup_hours": 432,
            "persisted_lead_in_hours": 72,
            "scored_hours": 48,
            "simulator_state_reset_at_persistence_boundary": False,
        },
        "counts": counts,
        "expected_maximum": {
            "contexts": 48,
            "runs": 336,
            "pairs": 288,
            "rows": 40320,
            "scored_rows": 16128,
        },
        "schema": {
            "exact_columns": list(COLUMN_ORDER),
            "column_dtypes": {
                item["name"]: item["dtype"] for item in contract["columns"]
            },
            "schema_fingerprint": contract["schema_fingerprint"],
            "action_columns": list(ASSIGNED_ACTION_COLUMNS),
            "target_columns": list(TARGET_COLUMNS),
            "historical_state_columns": list(HISTORICAL_STATE_FEATURE_COLUMNS),
            "scoring_flags": [
                "is_scored",
                "training_target_eligible",
                "training_ineligibility_reason",
            ],
            "run_identifiers": [
                "run_id",
                "scenario_id",
                "parameter_set_id",
                "window_id",
                "pair_id",
                "control_run_id",
                "intervention_run_id",
            ],
        },
        "validation": validation,
        "fan_selections": fan_selections,
        "failure_policy": {
            "classification": "DESIGN_CONTEXT_GENERATION_FAILURE",
            "no_substitution_performed": True,
            "failed_contexts_contribute_dataset_rows": False,
            "status_file_accounts_for_all_48_contexts": True,
        },
        "hashes": {
            "01_test.parquet": parquet_sha256,
            "context_generation_status.csv": context_sha256,
            "run_validation_status.csv": run_status_sha256,
            "pair_validation_status.csv": pair_status_sha256,
        },
        "model_boundary": {
            "model_inference_executed": False,
            "predictions_produced": False,
            "model_metrics_observed": False,
            "retraining_executed": False,
            "retuning_executed": False,
            "model_reselection_executed": False,
        },
        "runtime_seconds": time.perf_counter() - started,
        "library_versions": {
            "pandas": pd.__version__,
            "numpy": np.__version__,
        },
    }
    write_json_lf_atomic(TEST_MANIFEST_PATH, manifest)
    _write_report(
        disclosure=disclosure,
        statuses=statuses,
        counts=counts,
        validation=validation,
        parquet_sha256=parquet_sha256,
    )
    manifest["hashes"]["GENERATION_REPORT.md"] = sha256_file(REPORT_PATH)
    write_json_lf_atomic(TEST_MANIFEST_PATH, manifest)
    print(json.dumps(manifest, indent=2, ensure_ascii=False), flush=True)
    return manifest


def validate_existing() -> dict[str, Any]:
    preflight = verify_pre_disclosure_inputs(require_clean_output=False)
    if not all(
        path.is_file()
        for path in (
            DISCLOSURE_PATH,
            TEST_PATH,
            TEST_MANIFEST_PATH,
            CONTEXT_STATUS_PATH,
            RUN_STATUS_PATH,
            PAIR_STATUS_PATH,
            REPORT_PATH,
        )
    ):
        raise TargetedInterventionError("Final-test generation artifact set is incomplete")
    manifest = load_json(TEST_MANIFEST_PATH)
    for filename, expected in manifest["hashes"].items():
        _assert_file_hash(OUTPUT_ROOT / filename, expected, filename)
    frame = pd.read_parquet(TEST_PATH, engine="pyarrow")
    statuses = pd.read_csv(CONTEXT_STATUS_PATH, keep_default_na=False)
    run_records = pd.read_csv(RUN_STATUS_PATH, keep_default_na=False)
    pair_records = pd.read_csv(PAIR_STATUS_PATH, keep_default_na=False)
    scope = validate_and_resolve_scenario_scope(preflight["design"])
    validation = validate_generated_dataset(
        frame,
        statuses,
        run_records,
        pair_records,
        preflight["design"],
        scope["development_ids"],
    )
    if validation != manifest["validation"]:
        raise TargetedInterventionError("Recomputed validation differs from dataset manifest")
    if sha256_file(TEST_PATH) != manifest["hashes"]["01_test.parquet"]:
        raise TargetedInterventionError("TEST Parquet hash mismatch")
    result = {
        "status": "PASS",
        "manifest_status": manifest["status"],
        "counts": manifest["counts"],
        "validation": validation,
        "model_inference_executed": False,
    }
    print(json.dumps(result, indent=2, ensure_ascii=False), flush=True)
    return result


def cli() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preflight", action="store_true")
    mode.add_argument("--generate", action="store_true")
    mode.add_argument("--validate-only", action="store_true")
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    if args.workers < 1 or args.workers > 8:
        parser.error("--workers must be in [1, 8]")
    if args.preflight:
        payload = verify_pre_disclosure_inputs(require_clean_output=True)
        print(
            json.dumps(
                {
                    "status": payload["status"],
                    "head": payload["head"],
                    "design_manifest_sha256": payload["design_manifest_sha256"],
                    "protocol_sha256": payload["protocol_sha256"],
                    "contexts": len(payload["contexts"]),
                    "test_data_loaded": False,
                    "model_inference_executed": False,
                },
                indent=2,
            )
        )
    elif args.generate:
        generate(workers=args.workers)
    else:
        validate_existing()
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())
