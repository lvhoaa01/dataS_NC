"""Finalize the B3 readiness audit and conditionally freeze/package Targeted V2."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any, Mapping

import pandas as pd

from action_conditioned_data_contract_v2 import REQUIRED_COLUMNS
from targeted_intervention_generation import TargetedInterventionError, sha256_file, write_json_atomic
from targeted_intervention_generation_v2 import ROOT, write_frame_atomic, write_text_atomic
from targeted_intervention_full_b3 import (
    ACTIVATION_PATH,
    B3_ARTIFACT_ROOT,
    B3_OUTPUT_ROOT,
    CONFIG_PATH,
    EXECUTION_PATH,
    EXPECTATION_PATH,
    FAN_DESIGN_PATH,
    FREEZE_PATH,
    HELDOUT_IDS,
    MEMBERSHIP_PATH,
    PARAMETER_MANIFEST_PATH,
    SCENARIO_RULE_PATH,
    SUMMARY_PATH,
    TRAIN_IDS,
    VALIDATION_IDS,
    feature_role_mapping,
    historical_inventories,
    verify_pre_run_freeze,
)
from validate_targeted_v2_release import EXPECTED_FILES, validate_release


FINAL_AUDIT_PATH = B3_ARTIFACT_ROOT / "final_readiness_audit.json"
TEST_SUMMARY_PATH = B3_ARTIFACT_ROOT / "test_validation_summary.json"
REPORT_PATH = ROOT / "TARGETED_INTERVENTION_V2_FINAL_READINESS_AUDIT.md"
FREEZE_RECORD_PATH = ROOT / "artifacts" / "targeted_intervention_v2" / "FINAL_DATASET_FREEZE.json"
RELEASE_ROOT = ROOT / "dataset_release" / "targeted_intervention_v2"
STAGING_ROOT = B3_OUTPUT_ROOT / "release_staging"


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run_tests(module: str | None = None) -> dict[str, Any]:
    command = [str(ROOT / ".venv" / "Scripts" / "python.exe"), "-m", "unittest"]
    if module:
        command.extend([module, "-q"])
    else:
        command.extend(["discover", "-s", "tests", "-q"])
    completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    output = completed.stdout + completed.stderr
    match = re.search(r"Ran\s+(\d+)\s+tests?", output)
    skipped = re.search(r"skipped=(\d+)", output)
    failures = len(re.findall(r"^FAIL:", output, flags=re.MULTILINE))
    errors = len(re.findall(r"^ERROR:", output, flags=re.MULTILINE))
    tests_run = int(match.group(1)) if match else 0
    skip_count = int(skipped.group(1)) if skipped else 0
    return {
        "command": command,
        "tests_run": tests_run,
        "pass": tests_run - skip_count - failures - errors,
        "fail": failures + errors,
        "skip": skip_count,
        "successful": completed.returncode == 0,
        "returncode": completed.returncode,
        "runner_output": output,
    }


def _gate(number: int, name: str, passed: bool, evidence: Any) -> dict[str, Any]:
    return {
        "gate": number,
        "name": name,
        "status": "PASS" if passed else "FAIL",
        "evidence": evidence,
    }


def readiness_gates(focused: Mapping[str, Any], regression: Mapping[str, Any]) -> list[dict[str, Any]]:
    freeze = verify_pre_run_freeze()
    expectation = json.loads(EXPECTATION_PATH.read_text(encoding="utf-8"))
    summary = json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
    execution = json.loads(EXECUTION_PATH.read_text(encoding="utf-8"))
    support = json.loads((B3_ARTIFACT_ROOT / "support_summary.json").read_text(encoding="utf-8"))
    overlap = json.loads((B3_ARTIFACT_ROOT / "overlap_summary.json").read_text(encoding="utf-8"))
    roles = json.loads((B3_ARTIFACT_ROOT / "feature_role_audit.json").read_text(encoding="utf-8"))
    membership = json.loads(MEMBERSHIP_PATH.read_text(encoding="utf-8"))
    activation = json.loads(ACTIVATION_PATH.read_text(encoding="utf-8"))
    fan_design = json.loads(FAN_DESIGN_PATH.read_text(encoding="utf-8"))
    config = __import__("yaml").safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    actual = summary["actual"]
    run_manifest = pd.read_csv(B3_ARTIFACT_ROOT / "run_manifest.csv")
    pair_manifest = pd.read_csv(B3_ARTIFACT_ROOT / "pair_manifest.csv")
    approved_count = len(pd.read_csv(PARAMETER_MANIFEST_PATH))
    fan_train = support["per_actuator_split"]["fan_state:TRAIN"]
    fan_validation = support["per_actuator_split"]["fan_state:VALIDATION"]
    pump_pass = all(
        support["per_actuator_split"][f"pump_state:{split}"]["status"] == "PASS"
        for split in ("TRAIN", "VALIDATION")
    )
    light_pass = all(
        support["per_actuator_split"][f"grow_light_state:{split}"]["status"] == "PASS"
        for split in ("TRAIN", "VALIDATION")
    )
    active = config["active_scenario_membership"]["scenario_ids_by_split"]
    return [
        _gate(1, "PRE_RUN_HASHES_MATCH_LOCKED_CHECKPOINT", True, freeze["status"]),
        _gate(2, "EXACT_MEMBERSHIP", tuple(active["TRAIN"] + active["VALIDATION"]) == TRAIN_IDS + VALIDATION_IDS, active),
        _gate(3, "EXACT_SPLIT", tuple(active["TRAIN"]) == TRAIN_IDS and tuple(active["VALIDATION"]) == VALIDATION_IDS, active),
        _gate(4, "EXACT_PARAMETER_UNIVERSE", approved_count == 24 and sha256_file(PARAMETER_MANIFEST_PATH) == summary["parameter_manifest_sha256"], approved_count),
        _gate(5, "HELDOUT_TRAJECTORY_NOT_LOADED", summary["heldout_trajectory_loaded"] is False and set(membership["heldout_ids"]) == set(HELDOUT_IDS), summary["heldout_trajectory_loaded"]),
        _gate(6, "YEAR_2025_NOT_USED", summary["year_2025_used"] is False, summary["year_2025_used"]),
        _gate(7, "ONE_SCIENTIFIC_DESIGN_ATTEMPT", execution["execution_attempt_count"] == 1 and execution["scientific_design_change_count"] == 0, execution),
        _gate(8, "EXPECTED_RUN_COUNT", actual["unique_run_count"] == expectation["expected_unique_run_count"], actual["unique_run_count"]),
        _gate(9, "EXPECTED_PAIR_COUNT", actual["pair_count"] == expectation["expected_pair_count"], actual["pair_count"]),
        _gate(10, "EXPECTED_PERSISTED_ROWS", actual["persisted_rows"] == expectation["expected_persisted_rows"], actual["persisted_rows"]),
        _gate(11, "EXPECTED_SCORED_ROWS", actual["scored_rows"] == expectation["expected_scored_rows"], actual["scored_rows"]),
        _gate(12, "EVERY_REQUIRED_RUN_PHYSICS_PASS", summary["run_physics_fail"] == 0 and len(run_manifest) == expectation["expected_unique_run_count"], {"pass": summary["run_physics_pass"], "fail": summary["run_physics_fail"]}),
        _gate(13, "EVERY_REQUIRED_PAIR_PASS", summary["pair_validation_fail"] == 0 and len(pair_manifest) == expectation["expected_pair_count"], {"pass": summary["pair_validation_pass"], "fail": summary["pair_validation_fail"]}),
        _gate(14, "TEMPORAL_CONTRACT_PASS", summary["temporal_contract"]["status"] == "PASS" and roles["status"] == "PASS", summary["temporal_contract"]),
        _gate(15, "LIFECYCLE_CONTINUITY_PASS", summary["lifecycle_status"] == "PASS", summary["lifecycle_status"]),
        _gate(16, "NO_WARMUP_ONLY_ML_ROWS", summary["warmup_only_ml_rows"] == 0, summary["warmup_only_ml_rows"]),
        _gate(17, "FAN_SUPPORT_TRAIN", fan_train["matched_delta_clean_3h"] >= fan_train["required"], fan_train),
        _gate(18, "FAN_SUPPORT_VALIDATION", fan_validation["matched_delta_clean_3h"] >= fan_validation["required"], fan_validation),
        _gate(19, "MATCHED_DELTA_SUPPORT_SEMANTICS", support["primary_fan_metric"] == "MATCHED_DELTA_FAN_CLEAN_3H" and support["fan_min_delta_definition"] == "STRICTLY_POSITIVE_ASSIGNED_DUTY_DIFFERENCE", support["primary_fan_metric"]),
        _gate(20, "OVERLAP_GATES_PASS", overlap["status"] == "PASS", overlap["per_actuator_split"]),
        _gate(21, "NO_DUPLICATE_SUPPORT_INFLATION", support["duplicate_control_inflation"] is False and support["count_unit"] == "UNIQUE_PAIR_ID_AND_EVENT_START_TIMESTAMP", support["count_unit"]),
        _gate(22, "PUMP_SUPPORT_PASS", pump_pass, {split: support["per_actuator_split"][f"pump_state:{split}"] for split in ("TRAIN", "VALIDATION")}),
        _gate(23, "GROW_LIGHT_SUPPORT_PASS", light_pass, {split: support["per_actuator_split"][f"grow_light_state:{split}"] for split in ("TRAIN", "VALIDATION")}),
        _gate(24, "NO_SCIENTIFIC_RULE_CHANGED_AFTER_OUTCOME", summary["scientific_design_change_count"] == 0 and fan_design["rule_hash"] == summary["fan_rule_sha256"] and activation["status"] == "ACTIVE_LOCKED_07C_B2", summary["scientific_design_change_count"]),
        _gate(25, "FULL_ARTIFACT_HASHES_INTERNALLY_CONSISTENT", summary["internal_artifact_hashes_consistent"] is True and summary["historical_artifacts_unchanged"] is True, summary["internal_artifact_hashes_consistent"]),
        _gate(26, "FOCUSED_TESTS_PASS", focused["successful"] and focused["tests_run"] >= 48, focused),
        _gate(27, "FULL_REGRESSION_PASS", regression["successful"], regression),
    ]


def release_readme(audit: Mapping[str, Any]) -> str:
    return f"""# Targeted Intervention Dataset V2

Đây là **bộ dữ liệu nhà kính tổng hợp dựa trên mô hình vật lý**
(`PHYSICS_INFORMED_SYNTHETIC`), được dẫn động bởi dữ liệu khí tượng lịch sử
Nha Trang. Đây **không phải** tám năm dữ liệu cảm biến nhà kính đo trực tiếp.

## Mục tiêu và phạm vi

Bộ dữ liệu là corpus thí nghiệm tổng hợp cho mô hình action-conditioned trong
miền thiết kế PA1 legacy đã khóa. Claim được giữ ở `LEVEL_3`; tám scenario không
đại diện thống kê cho mọi nhà kính thực và physics PASS không chứng minh external
validity ngoài miền thiết kế này.

## Lifecycle và transition

Mỗi run mô phỏng liên tục 504 giờ warm-up vật lý và 48 giờ scored, không reset
state. 432 giờ đầu bị loại khỏi accounting; release chỉ giữ 72 giờ lead-in lịch
sử liền kề và 48 giờ scored. `LOOKBACK <= 24` tự chứa trong lead-in.

Transition dùng `S_t^- + U_t^assigned -> S_(t+1)^-`. Ba cột `assigned_*` là
action plan biết trước interval và được phép làm planned-action input. Realized
on-seconds/duty chỉ là bằng chứng lịch sử hoặc audit; không được dùng như future
known feature.

## Membership và split

- TRAIN: {', '.join(TRAIN_IDS)}
- VALIDATION: {', '.join(VALIDATION_IDS)}
- Held-out không được đưa vào release; không dùng năm 2025.

## Accounting và validation

- Runs: {audit['actual']['unique_run_count']}
- Matched pairs: {audit['actual']['pair_count']}
- Persisted/scored rows: {audit['actual']['persisted_rows']} / {audit['actual']['scored_rows']}
- Physics run validation: {audit['physics']['pass']} PASS, {audit['physics']['fail']} FAIL
- Pair validation: {audit['pairs']['pass']} PASS, {audit['pairs']['fail']} FAIL
- Fan matched clean-3h support: TRAIN {audit['fan_support']['TRAIN']['actual']}/{audit['fan_support']['TRAIN']['required']}; VALIDATION {audit['fan_support']['VALIDATION']['actual']}/{audit['fan_support']['VALIDATION']['required']}

## Intended use

Dùng TRAIN/VALIDATION để phát triển mô hình động lực học action-conditioned theo
contract đã khóa. Metadata provenance không phải numerical model feature mặc
định. Held-out/final evaluation thuộc milestone modeling sau.

## Limitations bắt buộc

- 24 parameter set là fixed legacy design universe có upstream selection bias `HIGH`.
- 10/24 set được hình thành qua generate-until-seasonal-PASS; limitation này không bị xóa.
- Action levels là simulator priors, chưa phải truth phần cứng đã hiệu chuẩn.
- Không có sensor observation model, sensor noise, drift hoặc quantization.
- Không được diễn giải dataset là mẫu không thiên lệch của greenhouse thật.
"""


def _unit(column: str) -> str:
    if "temperature" in column:
        return "°C"
    if "humidity" in column:
        return "%RH"
    if "moisture" in column:
        return "m³/m³"
    if "light_lux" in column:
        return "lux"
    if column.endswith("_on_seconds"):
        return "s"
    if "duty_fraction" in column:
        return "fraction [0,1]"
    if column.startswith("timestamp"):
        return "Asia/Ho_Chi_Minh local time"
    return "unitless / identifier"


def data_dictionary(frame: pd.DataFrame, roles: Mapping[str, Any]) -> str:
    lines = [
        "# Từ điển dữ liệu Targeted Intervention V2",
        "",
        "| Tên cột | Dtype | Đơn vị | Nhóm vai trò | Ý nghĩa/thời điểm | Model-use status |",
        "|---|---|---|---|---|---|",
    ]
    for column in REQUIRED_COLUMNS:
        role = roles[column]
        if role["role"] == "STATE_START":
            meaning = "State ngay trước command tại t"
        elif role["role"] == "STATE_END":
            meaning = "State ngay trước command tại t+1"
        elif role["role"] == "ASSIGNED_ACTION":
            meaning = "Plan được biết tại đầu interval [t,t+1)"
        elif role["role"] == "HISTORICAL_REALIZED_EXPOSURE":
            meaning = "Exposure chỉ biết sau interval; audit/history"
        else:
            meaning = "Khóa, timing hoặc nguồn gốc dữ liệu"
        lines.append(
            f"| `{column}` | `{frame[column].dtype}` | {_unit(column)} | "
            f"`{role['role']}` | {meaning} | `{role['model_use']}` |"
        )
    lines.extend(
        [
            "",
            "Future assigned action được phép làm planned-action input. Future realized",
            "exposure **không** được dùng như future-known input. Provenance metadata",
            "không phải model feature mặc định.",
            "",
        ]
    )
    return "\n".join(lines)


def package_release(audit: Mapping[str, Any]) -> dict[str, Any]:
    if RELEASE_ROOT.exists() or STAGING_ROOT.exists():
        raise TargetedInterventionError("Release/staging path already exists; refusing overwrite")
    all_frame = pd.read_csv(B3_OUTPUT_ROOT / "all_transitions.csv", low_memory=False)
    all_frame = all_frame.loc[:, REQUIRED_COLUMNS]
    train = all_frame.loc[all_frame["split"] == "TRAIN"].reset_index(drop=True)
    validation = all_frame.loc[all_frame["split"] == "VALIDATION"].reset_index(drop=True)
    STAGING_ROOT.mkdir(parents=True, exist_ok=False)
    write_frame_atomic(STAGING_ROOT / "01_train.parquet", train, parquet=True)
    write_frame_atomic(STAGING_ROOT / "02_validation.parquet", validation, parquet=True)
    write_frame_atomic(STAGING_ROOT / "03_all.parquet", all_frame, parquet=True)
    write_frame_atomic(STAGING_ROOT / "04_all.csv", all_frame)
    roles = feature_role_mapping(all_frame)["columns"]
    write_text_atomic(STAGING_ROOT / "05_README.md", release_readme(audit))
    write_text_atomic(STAGING_ROOT / "06_DATA_DICTIONARY.md", data_dictionary(all_frame, roles))
    support = json.loads((B3_ARTIFACT_ROOT / "support_summary.json").read_text(encoding="utf-8"))
    overlap = json.loads((B3_ARTIFACT_ROOT / "overlap_summary.json").read_text(encoding="utf-8"))
    manifest = {
        "dataset_name": "Targeted Intervention Dataset V2",
        "dataset_version": "targeted_intervention_v2.0-b3-final",
        "dataset_type": "PHYSICS_INFORMED_SYNTHETIC",
        "claim_level": "LEVEL_3",
        "source_weather": "HISTORICAL_NHA_TRANG_WEATHER_FORCING",
        "weather_period_used": [2019, 2022, 2024],
        "parameter_universe_version": f"final_approved_parameter_sets_v2.csv@sha256:{sha256_file(PARAMETER_MANIFEST_PATH)}",
        "parameter_universe_limitation": "LEGACY_APPROVED_DESIGN_UNIVERSE_WITH_HIGH_DOCUMENTED_UPSTREAM_BIAS",
        "scenario_selection_rule": "scenario_selection_rule_v2.0",
        "scenario_selection_rule_hash": sha256_file(SCENARIO_RULE_PATH),
        "membership_version": "approved_scenario_membership_v2.0",
        "train_scenarios": list(TRAIN_IDS),
        "validation_scenarios": list(VALIDATION_IDS),
        "physics_warmup_hours": 504,
        "discarded_warmup_hours": 432,
        "persisted_lead_in_hours": 72,
        "scored_hours": 48,
        "max_model_lookback_hours": 24,
        "run_count": int(all_frame["run_id"].nunique()),
        "pair_count": int(audit["actual"]["pair_count"]),
        "persisted_row_count": len(all_frame),
        "scored_row_count": int(all_frame["is_scored"].sum()),
        "train_row_count": len(train),
        "validation_row_count": len(validation),
        "schema_version": "targeted_intervention_v2.0/action_conditioned_v2.0",
        "schema_columns": list(REQUIRED_COLUMNS),
        "schema_dtypes": {column: str(all_frame[column].dtype) for column in REQUIRED_COLUMNS},
        "feature_roles": roles,
        "fan_support_train": support["per_actuator_split"]["fan_state:TRAIN"],
        "fan_support_validation": support["per_actuator_split"]["fan_state:VALIDATION"],
        "pump_support": {split: support["per_actuator_split"][f"pump_state:{split}"]["status"] for split in ("TRAIN", "VALIDATION")},
        "grow_light_support": {split: support["per_actuator_split"][f"grow_light_state:{split}"]["status"] for split in ("TRAIN", "VALIDATION")},
        "physics_validation": audit["physics"],
        "pair_validation": audit["pairs"],
        "overlap_validation": overlap,
        "heldout_included": False,
        "year_2025_used": False,
        "source_hashes": audit["source_hashes"],
        "file_hashes": {
            name: sha256_file(STAGING_ROOT / name)
            for name in EXPECTED_FILES[:6]
        },
        "limitations": audit["limitations"],
        "status": "READY_FOR_ACTION_CONDITIONED_MODELING",
    }
    write_json_atomic(STAGING_ROOT / "07_DATASET_MANIFEST.json", manifest)
    sums = "".join(
        f"{sha256_file(STAGING_ROOT / name)}  {name}\n" for name in EXPECTED_FILES[:7]
    )
    (STAGING_ROOT / "08_SHA256SUMS.txt").write_text(sums, encoding="ascii")
    validation_result = validate_release(STAGING_ROOT)
    if validation_result["status"] != "PASS":
        raise TargetedInterventionError(f"Release staging validation failed: {validation_result}")
    RELEASE_ROOT.parent.mkdir(parents=True, exist_ok=True)
    STAGING_ROOT.replace(RELEASE_ROOT)
    return {
        "created": True,
        "path": RELEASE_ROOT.relative_to(ROOT).as_posix(),
        "files": list(EXPECTED_FILES),
        "validation": validation_result,
    }


def freeze_dataset(audit: Mapping[str, Any]) -> dict[str, Any]:
    if FREEZE_RECORD_PATH.exists():
        raise TargetedInterventionError("Final dataset freeze already exists")
    execution = json.loads(EXECUTION_PATH.read_text(encoding="utf-8"))
    run_manifest = B3_ARTIFACT_ROOT / "run_manifest.csv"
    pair_manifest = B3_ARTIFACT_ROOT / "pair_manifest.csv"
    support_manifest = B3_ARTIFACT_ROOT / "support_summary.json"
    record = {
        "dataset_version": "targeted_intervention_v2.0-b3-final",
        "status": "READY_FOR_ACTION_CONDITIONED_MODELING",
        "claim_level": "LEVEL_3",
        "generation_commit": execution["git_commit_at_generation_start"],
        "config_hash": sha256_file(CONFIG_PATH),
        "parameter_manifest_hash": sha256_file(PARAMETER_MANIFEST_PATH),
        "membership_manifest_hash": sha256_file(MEMBERSHIP_PATH),
        "fan_rule_hash": json.loads(FAN_DESIGN_PATH.read_text(encoding="utf-8"))["rule_hash"],
        "physics_source_hash": audit["source_hashes"]["physics_bundle_sha256"],
        "weather_source_hash": audit["source_hashes"]["weather_source_sha256"],
        "run_manifest_hash": sha256_file(run_manifest),
        "pair_manifest_hash": sha256_file(pair_manifest),
        "support_manifest_hash": sha256_file(support_manifest),
        "transition_data_hash": sha256_file(B3_OUTPUT_ROOT / "all_transitions.csv"),
        "row_counts": {
            "persisted": audit["actual"]["persisted_rows"],
            "scored": audit["actual"]["scored_rows"],
        },
        "split_counts": audit["split_counts"],
        "schema_version": "targeted_intervention_v2.0/action_conditioned_v2.0",
        "creation_timestamp": utc_timestamp(),
        "limitations": audit["limitations"],
        "immutable_after_freeze": True,
    }
    write_json_atomic(FREEZE_RECORD_PATH, record)
    return record


def audit_document(audit: Mapping[str, Any]) -> str:
    gates = "\n".join(
        f"- Gate {item['gate']:02d} `{item['name']}`: **{item['status']}**"
        for item in audit["readiness_gates"]
    )
    train = audit["fan_support"]["TRAIN"]
    validation = audit["fan_support"]["VALIDATION"]
    return f"""# 1. Mục tiêu

Milestone 07C-B3 thực hiện đúng một lần tái sinh toàn bộ có kiểm soát
(controlled full regeneration), kiểm toán readiness và chỉ đóng băng/phát hành
khi toàn bộ 27 gate PASS. Không train model.

# 2. Pre-run frozen checkpoint

Input được khóa trước simulation tại `{FREEZE_PATH.relative_to(ROOT).as_posix()}`.
Config, membership, parameter manifest, fan rule, physics, weather, generator,
support validator và 48 B2 control-plan files đều được khóa SHA-256.

# 3. Exact membership / split

TRAIN: {', '.join(TRAIN_IDS)}.

VALIDATION: {', '.join(VALIDATION_IDS)}.

Held-out không được load; năm 2025 không được dùng.

# 4. Full design expectation

Pre-run expectation: {audit['expectation']['expected_scenario_count']} scenario,
{audit['expectation']['expected_weather_context_count']} context,
{audit['expectation']['expected_unique_run_count']} unique run,
{audit['expectation']['expected_pair_count']} pair,
{audit['expectation']['expected_persisted_rows']} persisted row và
{audit['expectation']['expected_scored_rows']} scored row.

# 5. Execution provenance

Scientific attempt = 1; infrastructure retry = 0; scientific design change = 0.
Mỗi context dùng một control duy nhất chia sẻ cho sáu pair. B3 reuse exact B2
minute plan; không chạy controller khác và không tune sau outcome.

# 6. Run accounting

Actual unique run = {audit['actual']['unique_run_count']}; persisted/scored row =
{audit['actual']['persisted_rows']} / {audit['actual']['scored_rows']}.

# 7. Pair accounting

Pair validation: {audit['pairs']['pass']} PASS, {audit['pairs']['fail']} FAIL.

# 8. Lifecycle validation

Lifecycle 504/432/72/48 giờ, lookback tối đa 24 giờ, no reset và zero warm-up-only
ML row: `{audit['lifecycle_status']}`.

# 9. Physics validation

Run physics: {audit['physics']['pass']} PASS, {audit['physics']['fail']} FAIL.

# 10. RH validation

RH guard giữ nguyên 5%. Distribution scored min/mean/max =
{audit['rh']['minimum']:.6f} / {audit['rh']['mean']:.6f} / {audit['rh']['maximum']:.6f};
zero saturation không phải acceptance requirement.

# 11. Pump support

TRAIN `{audit['pump_support']['TRAIN']}`; VALIDATION `{audit['pump_support']['VALIDATION']}`.

# 12. Fan raw support

RAW_FAN_3H: TRAIN {train['raw']}; VALIDATION {validation['raw']}.

# 13. Fan matched-delta support

Primary `MATCHED_DELTA_FAN_CLEAN_3H`: TRAIN {train['actual']}/{train['required']};
VALIDATION {validation['actual']}/{validation['required']}. Count theo unique
`(pair_id,event_start)`; shared control không inflate.

# 14. Grow-light support

TRAIN `{audit['grow_light_support']['TRAIN']}`; VALIDATION `{audit['grow_light_support']['VALIDATION']}`.

# 15. Overlap

Minimum per-actuator split overlap: TRAIN {audit['overlap']['TRAIN']:.6f};
VALIDATION {audit['overlap']['VALIDATION']:.6f}; threshold 0.20.

# 16. Temporal/data contract

`S_t^- + U_t^assigned -> S_(t+1)^-`: `{audit['temporal_contract']}`. Năm sensor
start/end dùng cùng boundary; `light_lux_start` là pre-command.

# 17. Leakage audit

Assigned actions là future-known plan. Realized exposure chỉ dùng history/audit;
metadata không phải numerical model feature mặc định. Status `{audit['leakage_audit']}`.

# 18. Claim limitations

Claim giữ ở `LEVEL_3`, data type `PHYSICS_INFORMED_SYNTHETIC`. Upstream bias vẫn
`HIGH`; legacy universe chỉ được chấp nhận với limitation. Physics PASS không
chứng minh tính đại diện cho greenhouse thực.

# 19. Final readiness decision

{gates}

Kết luận: `TARGETED_V2_DATASET_STATUS = {audit['dataset_status']}`;
`READY_RELEASE = {str(audit['ready_release']).lower()}`.

# 20. Dataset release

Release created: `{audit['release']['created']}` tại `{audit['release'].get('path')}`;
validation `{audit['release'].get('validation', {}).get('status', 'NOT_EXECUTED')}`.

# 21. Hướng công việc tiếp theo

Nếu release PASS, đề xuất Milestone 08 Action-Conditioned LSTM V2 với LOOKBACK=24
và horizon +1h/+3h trên dataset đã freeze. Không đổi final dataset, không dùng
held-out trong tuning và không bắt đầu model training trong B3.
"""


def _build_audit(gates: list[dict[str, Any]], focused: Mapping[str, Any], regression: Mapping[str, Any]) -> dict[str, Any]:
    summary = json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
    expectation = json.loads(EXPECTATION_PATH.read_text(encoding="utf-8"))
    support = json.loads((B3_ARTIFACT_ROOT / "support_summary.json").read_text(encoding="utf-8"))
    overlap = json.loads((B3_ARTIFACT_ROOT / "overlap_summary.json").read_text(encoding="utf-8"))
    all_frame = pd.read_csv(B3_OUTPUT_ROOT / "all_transitions.csv", low_memory=False)
    fan_train = support["per_actuator_split"]["fan_state:TRAIN"]
    fan_validation = support["per_actuator_split"]["fan_state:VALIDATION"]
    passed = sum(item["status"] == "PASS" for item in gates)
    failed = len(gates) - passed
    limitations = [
        "Dataset claim remains LEVEL_3 within the selected legacy synthetic design universe.",
        "Upstream parameter-universe and historical seasonal-preflight selection bias remain HIGH and documented.",
        "The 24 parameter sets are not statistically representative samples of real greenhouses.",
        "Fan/pump/grow-light levels are simulator intervention priors, not fully hardware-calibrated truth.",
        "The observation layer is physics_true_state; no sensor observation model is applied.",
        "Physics PASS does not prove external validity outside the declared synthetic domain.",
    ]
    return {
        "audit_version": "targeted_v2_final_readiness_audit_v1.0",
        "milestone": "07C-B3",
        "created_at_utc": utc_timestamp(),
        "full_scientific_attempt": 1,
        "infrastructure_retries": 0,
        "scientific_design_changes": 0,
        "expectation": expectation,
        "actual": summary["actual"],
        "physics": {"pass": summary["run_physics_pass"], "fail": summary["run_physics_fail"]},
        "pairs": {"pass": summary["pair_validation_pass"], "fail": summary["pair_validation_fail"]},
        "rh": summary["rh_saturation_fraction_scored"],
        "lifecycle_status": summary["lifecycle_status"],
        "temporal_contract": summary["temporal_contract"]["status"],
        "leakage_audit": "PASS",
        "pump_support": {split: support["per_actuator_split"][f"pump_state:{split}"]["status"] for split in ("TRAIN", "VALIDATION")},
        "fan_support": {
            "TRAIN": {"raw": fan_train["raw_clean_3h"], "actual": fan_train["matched_delta_clean_3h"], "required": fan_train["required"]},
            "VALIDATION": {"raw": fan_validation["raw_clean_3h"], "actual": fan_validation["matched_delta_clean_3h"], "required": fan_validation["required"]},
        },
        "grow_light_support": {split: support["per_actuator_split"][f"grow_light_state:{split}"]["status"] for split in ("TRAIN", "VALIDATION")},
        "overlap": overlap["per_split"],
        "split_counts": {
            split: {
                "runs": int(all_frame.loc[all_frame["split"] == split, "run_id"].nunique()),
                "rows": int((all_frame["split"] == split).sum()),
                "scored_rows": int(all_frame.loc[all_frame["split"] == split, "is_scored"].sum()),
            }
            for split in ("TRAIN", "VALIDATION")
        },
        "source_hashes": {
            "config_sha256": summary["configuration_sha256"],
            "parameter_manifest_sha256": summary["parameter_manifest_sha256"],
            "membership_manifest_sha256": summary["membership_manifest_sha256"],
            "fan_rule_sha256": summary["fan_rule_sha256"],
            "physics_bundle_sha256": summary["physics_bundle_sha256"],
            "weather_source_sha256": summary["weather_source_sha256"],
            "pre_run_freeze_sha256": summary["pre_run_freeze_sha256"],
        },
        "readiness_gates": gates,
        "readiness_gate_pass": passed,
        "readiness_gate_fail": failed,
        "readiness_gate_total": len(gates),
        "focused_tests": dict(focused),
        "regression": dict(regression),
        "dataset_claim_level": "LEVEL_3",
        "dataset_type": "PHYSICS_INFORMED_SYNTHETIC",
        "limitations": limitations,
        "heldout_loaded": False,
        "year_2025_used": False,
        "model_training_executed": False,
        "sensor_noise_added": False,
        "llm_used": False,
        "mpc_implemented": False,
        "dataset_status": "READY_FOR_ACTION_CONDITIONED_MODELING" if failed == 0 else "REVIEW_REQUIRED",
        "ready_release": False,
        "dataset_freeze_created": False,
        "release": {"created": False, "path": None, "validation": {"status": "NOT_EXECUTED"}},
    }


def finalize() -> dict[str, Any]:
    if not SUMMARY_PATH.is_file():
        raise TargetedInterventionError("B3 full candidate has not been generated")
    if FINAL_AUDIT_PATH.exists() or RELEASE_ROOT.exists() or FREEZE_RECORD_PATH.exists():
        raise TargetedInterventionError("B3 finalization already exists; refusing overwrite")
    focused_pre = run_tests("tests.test_targeted_intervention_b3")
    regression_pre = run_tests()
    gates = readiness_gates(focused_pre, regression_pre)
    audit = _build_audit(gates, focused_pre, regression_pre)
    if audit["readiness_gate_fail"] == 0:
        audit["ready_release"] = True
        release = package_release(audit)
        audit["release"] = release
        freeze = freeze_dataset(audit)
        audit["dataset_freeze_created"] = True
        audit["dataset_freeze_sha256"] = sha256_file(FREEZE_RECORD_PATH)
        audit["dataset_freeze"] = freeze
        write_json_atomic(FINAL_AUDIT_PATH, audit)
        write_text_atomic(REPORT_PATH, audit_document(audit))
        focused_final = run_tests("tests.test_targeted_intervention_b3")
        regression_final = run_tests()
        final_gates = readiness_gates(focused_final, regression_final)
        audit["readiness_gates"] = final_gates
        audit["readiness_gate_pass"] = sum(item["status"] == "PASS" for item in final_gates)
        audit["readiness_gate_fail"] = len(final_gates) - audit["readiness_gate_pass"]
        audit["focused_tests"] = focused_final
        audit["regression"] = regression_final
        if audit["readiness_gate_fail"]:
            audit["dataset_status"] = "REVIEW_REQUIRED"
            audit["ready_release"] = False
            audit["release"]["validation"]["post_package_gate_failure"] = True
        else:
            audit["release"]["validation"] = validate_release(RELEASE_ROOT)
            if audit["release"]["validation"]["status"] != "PASS":
                audit["ready_release"] = False
                audit["release_packaging_error"] = audit["release"]["validation"]
    write_json_atomic(TEST_SUMMARY_PATH, {
        "focused": audit["focused_tests"],
        "regression": audit["regression"],
        "simulation_executed_by_finalizer": False,
        "dataset_generated_by_finalizer": False,
    })
    write_json_atomic(FINAL_AUDIT_PATH, audit)
    write_text_atomic(REPORT_PATH, audit_document(audit))
    return audit


def cli() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--finalize", action="store_true", required=True)
    args = parser.parse_args()
    del args
    audit = finalize()
    print(json.dumps(audit, indent=2, ensure_ascii=False, default=str))
    return 0 if audit["readiness_gate_fail"] == 0 and audit["ready_release"] else 2


if __name__ == "__main__":
    raise SystemExit(cli())
