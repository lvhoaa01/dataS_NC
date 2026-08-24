"""Audit and activate the locked Targeted V2 scenario membership.

This utility is metadata-only.  It never imports or calls the simulator.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
from typing import Any, Iterable

import yaml


ROOT = Path(__file__).resolve().parent
ARTIFACT_ROOT = ROOT / "artifacts" / "targeted_intervention_v2"
CONFIG_PATH = ROOT / "targeted_intervention_v2.yaml"
MEMBERSHIP_PATH = ARTIFACT_ROOT / "approved_scenario_membership_v2.json"
RULE_PATH = ROOT / "SCENARIO_SELECTION_RULE_V2.md"
PARAMETER_MANIFEST_PATH = ROOT / "final_approved_parameter_sets_v2.csv"
PRECHANGE_PATH = ARTIFACT_ROOT / "membership_activation_prechange_snapshot.json"
ACTIVATION_PATH = ARTIFACT_ROOT / "membership_activation_v2.json"

EXPECTED_RULE_HASH = "fe678ac33adb68cddf92c34b928602f716f1c2bb488b4e7c2f60fea8ca2371ee"
EXPECTED_PARAMETER_MANIFEST_HASH = (
    "b619270408e95eeef350e3a1686d3c8691cf01d5b25428981e5116122f69131a"
)
EXPECTED_PRECHANGE_CONFIG_HASH = (
    "ecdbebbbb7ef1bd04679210415fbc789afd17b918a2a00ce8a7fb0ec55a9c803"
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical_hash(payload: Any) -> str:
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def write_json_atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, sort_keys=False, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _files(directory: Path) -> Iterable[Path]:
    if directory.is_dir():
        yield from sorted(path for path in directory.rglob("*") if path.is_file())


def compact_content_inventory(directory: Path) -> dict[str, Any]:
    records: list[dict[str, Any]] = []
    total_bytes = 0
    for path in _files(directory):
        size = path.stat().st_size
        total_bytes += size
        records.append(
            {
                "path": path.relative_to(directory).as_posix(),
                "size": size,
                "sha256": sha256_file(path),
            }
        )
    return {
        "path": directory.relative_to(ROOT).as_posix(),
        "exists": directory.is_dir(),
        "file_count": len(records),
        "total_bytes": total_bytes,
        "content_inventory_sha256": canonical_hash(records) if records else None,
    }


def expanded_content_inventory(directory: Path) -> dict[str, Any]:
    files = [
        {
            "path": path.relative_to(ROOT).as_posix(),
            "size": path.stat().st_size,
            "sha256": sha256_file(path),
        }
        for path in _files(directory)
    ]
    return {
        "path": directory.relative_to(ROOT).as_posix(),
        "exists": directory.is_dir(),
        "file_count": len(files),
        "files": files,
        "content_inventory_sha256": canonical_hash(files) if files else None,
    }


def load_membership() -> dict[str, Any]:
    payload = json.loads(MEMBERSHIP_PATH.read_text(encoding="utf-8"))
    if payload.get("rule_hash") != EXPECTED_RULE_HASH:
        raise ValueError("Locked scenario-selection rule hash mismatch")
    train = [str(value) for value in payload["train_ids"]]
    validation = [str(value) for value in payload["validation_ids"]]
    approved = [str(value) for value in payload["approved_scenario_ids"]]
    if len(train) != 4 or len(validation) != 4:
        raise ValueError("Locked split must contain exactly four IDs per split")
    if len(set(approved)) != 8 or set(approved) != set(train + validation):
        raise ValueError("Approved membership and locked split disagree")
    if set(train) & set(validation):
        raise ValueError("TRAIN and VALIDATION membership overlap")
    return payload


def legacy_full_membership() -> dict[str, list[str]]:
    path = ARTIFACT_ROOT / "full" / "run_manifest.csv"
    by_split: dict[str, set[str]] = {"TRAIN": set(), "VALIDATION": set()}
    with path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            by_split[str(row["split"])].add(str(row["scenario_id"]))
    return {split: sorted(values) for split, values in by_split.items()}


def _root_artifact_hashes() -> dict[str, str]:
    names = (
        "validation_summary.json",
        "rh_failure_root_cause.json",
        "handoff_state.json",
        "full_persistence_reframe.json",
        "m07b_remediation_outcome.json",
        "scenario_selection_independence_audit.json",
        "scenario_selection_candidate_v2.json",
        "parameter_universe_provenance_audit.json",
        "approved_scenario_membership_v2.json",
    )
    return {
        name: sha256_file(ARTIFACT_ROOT / name)
        for name in names
        if (ARTIFACT_ROOT / name).is_file()
    }


def create_prechange_snapshot() -> dict[str, Any]:
    membership = load_membership()
    current_hash = sha256_file(CONFIG_PATH)
    if current_hash != EXPECTED_PRECHANGE_CONFIG_HASH:
        raise ValueError(
            "Active YAML no longer matches the audited pre-activation checkpoint"
        )
    if sha256_file(RULE_PATH) != EXPECTED_RULE_HASH:
        raise ValueError("Scenario-selection rule file changed")
    if sha256_file(PARAMETER_MANIFEST_PATH) != EXPECTED_PARAMETER_MANIFEST_HASH:
        raise ValueError("Approved parameter manifest changed")
    payload = {
        "snapshot_version": "membership_activation_prechange_snapshot_v1.0",
        "milestone": "07C-B2",
        "status": "PRECHANGE_SNAPSHOT_LOCKED",
        "active_yaml": {
            "path": CONFIG_PATH.name,
            "sha256": current_hash,
        },
        "approved_membership_manifest": {
            "path": MEMBERSHIP_PATH.relative_to(ROOT).as_posix(),
            "sha256": sha256_file(MEMBERSHIP_PATH),
            "status": membership["status"],
            "rule_hash": membership["rule_hash"],
        },
        "scenario_selection_rule_sha256": sha256_file(RULE_PATH),
        "parameter_manifest_sha256": sha256_file(PARAMETER_MANIFEST_PATH),
        "legacy_old_membership": legacy_full_membership(),
        "legacy_evidence_status": "LEGACY_OLD_MEMBERSHIP_EVIDENCE",
        "legacy_full_artifacts": expanded_content_inventory(ARTIFACT_ROOT / "full"),
        "legacy_pilot_artifacts": expanded_content_inventory(ARTIFACT_ROOT / "pilot"),
        "legacy_root_artifact_sha256": _root_artifact_hashes(),
        "legacy_output_full": compact_content_inventory(
            ROOT / "outputs" / "targeted_intervention_v2" / "full"
        ),
        "legacy_output_pilot": compact_content_inventory(
            ROOT / "outputs" / "targeted_intervention_v2" / "pilot"
        ),
        "b2_namespace_preexisting": {
            "artifact": (ARTIFACT_ROOT / "b2_pilot").exists(),
            "output": (
                ROOT / "outputs" / "targeted_intervention_v2" / "b2_pilot"
            ).exists(),
        },
        "simulation_executed": False,
        "dataset_generated": False,
        "heldout_trajectory_loaded": False,
        "year_2025_used": False,
    }
    write_json_atomic(PRECHANGE_PATH, payload)
    return payload


def _validate_active_config(config: dict[str, Any], membership: dict[str, Any]) -> None:
    active = config.get("active_scenario_membership")
    if not isinstance(active, dict):
        raise ValueError("Active membership block is missing")
    if active.get("status") != "ACTIVE_LOCKED_07C_B2":
        raise ValueError("Active membership status is not locked")
    if active.get("rule_hash") != membership["rule_hash"]:
        raise ValueError("Active membership uses the wrong selector rule hash")
    expected = {
        "TRAIN": membership["train_ids"],
        "VALIDATION": membership["validation_ids"],
    }
    if active.get("scenario_ids_by_split") != expected:
        raise ValueError("Active membership does not match the approved split")
    for stage_name in ("pilot", "full"):
        stage = config[stage_name]
        if stage.get("scenario_ids_by_split") != expected:
            raise ValueError(f"{stage_name} does not use the locked split")
        if int(stage["scenarios_total"]) != 8 or int(stage["scenarios_per_split"]) != 4:
            raise ValueError(f"{stage_name} scenario counts do not match locked membership")


def record_activation() -> dict[str, Any]:
    snapshot = json.loads(PRECHANGE_PATH.read_text(encoding="utf-8"))
    if snapshot["active_yaml"]["sha256"] != EXPECTED_PRECHANGE_CONFIG_HASH:
        raise ValueError("Prechange snapshot does not match the audited checkpoint")
    membership = load_membership()
    config = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    _validate_active_config(config, membership)
    old_full_now = expanded_content_inventory(ARTIFACT_ROOT / "full")
    if old_full_now != snapshot["legacy_full_artifacts"]:
        raise ValueError("Legacy full artifacts changed during activation")
    new_hash = sha256_file(CONFIG_PATH)
    payload = {
        "activation_version": "membership_activation_v2.0",
        "milestone": "07C-B2",
        "status": "ACTIVE_LOCKED_07C_B2",
        "old_config_sha256": snapshot["active_yaml"]["sha256"],
        "new_config_sha256": new_hash,
        "approved_membership_manifest": MEMBERSHIP_PATH.relative_to(ROOT).as_posix(),
        "approved_membership_manifest_sha256": sha256_file(MEMBERSHIP_PATH),
        "scenario_selection_rule_version": membership["rule_version"],
        "scenario_selection_rule_sha256": membership["rule_hash"],
        "candidate_universe_version": membership["candidate_universe_version"],
        "approved_scenario_ids": membership["approved_scenario_ids"],
        "train_ids": membership["train_ids"],
        "validation_ids": membership["validation_ids"],
        "membership_source": membership["membership_source"],
        "split_source": membership["split_source"],
        "upstream_provenance_status": membership["upstream_provenance_status"],
        "limitations": membership["limitations"],
        "historical_seasonal_preflight_selection_bias_risk": "HIGH",
        "scenario_selection_blocker": "RESOLVED_FOR_DECLARED_SYNTHETIC_DOMAIN",
        "legacy_old_membership": snapshot["legacy_old_membership"],
        "legacy_evidence_status": "LEGACY_OLD_MEMBERSHIP_EVIDENCE",
        "legacy_full_artifacts_unchanged": True,
        "legacy_full_artifact_inventory_sha256": old_full_now[
            "content_inventory_sha256"
        ],
        "heldout_ids_provenance_only": membership["heldout_ids"],
        "heldout_trajectory_loaded": False,
        "year_2025_used": False,
        "simulation_executed": False,
        "dataset_generated": False,
        "ready_release": False,
    }
    write_json_atomic(ACTIVATION_PATH, payload)
    return payload


def cli() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("snapshot", "record", "verify"))
    args = parser.parse_args()
    if args.command == "snapshot":
        payload = create_prechange_snapshot()
    elif args.command == "record":
        payload = record_activation()
    else:
        membership = load_membership()
        config = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
        _validate_active_config(config, membership)
        payload = {"status": "PASS", "config_sha256": sha256_file(CONFIG_PATH)}
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())
