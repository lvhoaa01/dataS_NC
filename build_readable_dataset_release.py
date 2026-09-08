"""Build a human-readable CSV release from Targeted Intervention Dataset V2.

This is a projection/normalization tool only.  It never imports the simulator,
changes scientific values, creates windows, fits scalers, or trains a model.
The original 51-column release remains the audit authority.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
from typing import Any, Iterable

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent
SOURCE_ROOT = ROOT / "TARGETED_INTERVENTION_DATASET_V2"
RELEASE_ROOT = ROOT / "SMARTGARDEN_DATASET_READABLE_V1"
STAGING_ROOT = ROOT / ".SMARTGARDEN_DATASET_READABLE_V1.staging"

SOURCE_CSV = "04_all.csv"
SOURCE_MANIFEST = "07_DATASET_MANIFEST.json"
SOURCE_CHECKSUMS = "08_SHA256SUMS.txt"
CSV_FLOAT_FORMAT = "%.17g"
RELEASE_NAME = "SMARTGARDEN_DATASET_READABLE_V1"
RELEASE_VERSION = "1.0.0"

MODEL_TRANSITION_COLUMNS = (
    "timestamp_start",
    "timestamp_end",
    "run_id",
    "split",
    "source_type",
    "air_temperature_start",
    "air_humidity_start",
    "soil_temperature_start",
    "soil_moisture_start",
    "light_lux_start",
    "assigned_pump_duty_fraction",
    "assigned_fan_duty_fraction",
    "assigned_grow_light_duty_fraction",
    "air_temperature_end",
    "air_humidity_end",
    "soil_temperature_end",
    "soil_moisture_end",
    "light_lux_end",
    "training_target_eligible",
)

SENSOR_ACTION_RENAMES = {
    "timestamp_start": "timestamp",
    "air_temperature_start": "air_temperature",
    "air_humidity_start": "air_humidity",
    "soil_temperature_start": "soil_temperature",
    "soil_moisture_start": "soil_moisture",
    "light_lux_start": "light_lux",
    "assigned_pump_duty_fraction": "pump_action",
    "assigned_fan_duty_fraction": "fan_action",
    "assigned_grow_light_duty_fraction": "grow_light_action",
}
SENSOR_ACTION_SOURCE_COLUMNS = (
    "timestamp_start",
    "run_id",
    "split",
    "source_type",
    "air_temperature_start",
    "air_humidity_start",
    "soil_temperature_start",
    "soil_moisture_start",
    "light_lux_start",
    "assigned_pump_duty_fraction",
    "assigned_fan_duty_fraction",
    "assigned_grow_light_duty_fraction",
)
SENSOR_ACTION_COLUMNS = tuple(
    SENSOR_ACTION_RENAMES.get(column, column)
    for column in SENSOR_ACTION_SOURCE_COLUMNS
)

RUN_COLUMNS = (
    "run_id",
    "scenario_id",
    "parameter_set_id",
    "window_id",
    "pair_id",
    "control_run_id",
    "intervention_run_id",
    "schedule_id",
    "declared_intervention",
    "pair_role",
    "split",
    "source_type",
    "simulator_sha256",
    "configuration_hash",
    "weather_hash",
    "temporal_contract_version",
    "observation_mode",
)

QUALITY_COLUMNS = (
    "run_id",
    "timestamp_start",
    "is_scored",
    "training_target_eligible",
    "training_ineligibility_reason",
    "rh_target_at_saturation_cap",
    "humidity_target_limited_fidelity",
    "near_saturation_domain_warning",
    "hard_scientific_validity_pass",
    "required_pair_integrity_pass",
)

INTERVAL_AUDIT_COLUMNS = (
    "run_id",
    "timestamp_start",
    "pump_on_seconds",
    "fan_on_seconds",
    "grow_light_on_seconds",
    "pump_duty_fraction",
    "fan_duty_fraction",
    "grow_light_duty_fraction",
    "light_lux_interval_mean",
)

STATE_START_COLUMNS = (
    "air_temperature_start",
    "air_humidity_start",
    "soil_temperature_start",
    "soil_moisture_start",
    "light_lux_start",
)
ACTION_COLUMNS = (
    "assigned_pump_duty_fraction",
    "assigned_fan_duty_fraction",
    "assigned_grow_light_duty_fraction",
)
TARGET_COLUMNS = (
    "air_temperature_end",
    "air_humidity_end",
    "soil_temperature_end",
    "soil_moisture_end",
    "light_lux_end",
)

OUTPUT_FILES = (
    "01_model_transitions.csv",
    "02_sensor_action_view.csv",
    "03_runs.csv",
    "04_row_quality.csv",
    "05_interval_audit.csv",
    "06_DATA_DICTIONARY.csv",
    "07_MANIFEST.json",
    "08_README.md",
    "09_SHA256SUMS.txt",
)


class ReadableReleaseError(RuntimeError):
    """Raised when a compact release invariant fails."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ReadableReleaseError(f"Missing required JSON: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def parse_checksums(path: Path) -> dict[str, str]:
    if not path.is_file():
        raise ReadableReleaseError(f"Missing checksum file: {path}")
    result: dict[str, str] = {}
    for line in path.read_text(encoding="ascii").splitlines():
        if not line.strip():
            continue
        digest, separator, name = line.partition("  ")
        if not separator or len(digest) != 64 or name in result:
            raise ReadableReleaseError(f"Invalid checksum line: {line!r}")
        result[name] = digest
    return result


def atomic_write_text(path: Path, text: str, *, encoding: str = "utf-8") -> None:
    temporary = path.with_name(f".{path.name}.readable.tmp")
    if temporary.exists():
        raise ReadableReleaseError(f"Stale temporary file: {temporary}")
    with temporary.open("x", encoding=encoding, newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


def atomic_write_json(path: Path, value: Any) -> None:
    atomic_write_text(path, json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def write_csv(path: Path, frame: pd.DataFrame) -> None:
    temporary = path.with_name(f".{path.name}.readable.tmp")
    if temporary.exists():
        raise ReadableReleaseError(f"Stale temporary file: {temporary}")
    frame.to_csv(
        temporary,
        index=False,
        encoding="utf-8",
        float_format=CSV_FLOAT_FORMAT,
        lineterminator="\n",
    )
    temporary.replace(path)


def source_dtype_map(manifest: dict[str, Any]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for column, dtype in manifest["column_dtypes"].items():
        mapping[column] = "boolean" if dtype == "bool" else dtype
    return mapping


def load_source(source_root: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    manifest = load_json(source_root / SOURCE_MANIFEST)
    checksums = parse_checksums(source_root / SOURCE_CHECKSUMS)
    for name in (SOURCE_CSV, SOURCE_MANIFEST):
        if name not in checksums:
            raise ReadableReleaseError(f"Source checksum missing {name}")
        if sha256_file(source_root / name) != checksums[name]:
            raise ReadableReleaseError(f"Source checksum mismatch: {name}")

    frame = pd.read_csv(
        source_root / SOURCE_CSV,
        dtype=source_dtype_map(manifest),
        keep_default_na=False,
        float_precision="round_trip",
    )
    expected_columns = list(manifest["column_order"])
    if list(frame.columns) != expected_columns:
        raise ReadableReleaseError("Source column order differs from manifest")
    if len(frame) != int(manifest["persisted_row_count"]):
        raise ReadableReleaseError("Source row count differs from manifest")
    primary_key = list(manifest["primary_key"])
    if frame.duplicated(primary_key).any():
        raise ReadableReleaseError("Source primary key is not unique")
    if frame.isna().any().any():
        raise ReadableReleaseError("Source contains missing values")
    return frame, manifest


def assert_run_metadata_constant(frame: pd.DataFrame) -> None:
    for column in RUN_COLUMNS[1:]:
        maximum = int(frame.groupby("run_id", sort=False)[column].nunique().max())
        if maximum != 1:
            raise ReadableReleaseError(
                f"Run metadata is not constant within run: {column}"
            )


def make_views(frame: pd.DataFrame) -> dict[str, pd.DataFrame]:
    assert_run_metadata_constant(frame)
    model = frame.loc[:, MODEL_TRANSITION_COLUMNS].copy()
    sensor = frame.loc[:, SENSOR_ACTION_SOURCE_COLUMNS].rename(
        columns=SENSOR_ACTION_RENAMES
    )
    runs = frame.loc[:, RUN_COLUMNS].drop_duplicates("run_id", keep="first")
    quality = frame.loc[:, QUALITY_COLUMNS].copy()
    interval = frame.loc[:, INTERVAL_AUDIT_COLUMNS].copy()
    return {
        "01_model_transitions.csv": model,
        "02_sensor_action_view.csv": sensor,
        "03_runs.csv": runs,
        "04_row_quality.csv": quality,
        "05_interval_audit.csv": interval,
    }


def dtype_name(series: pd.Series) -> str:
    if pd.api.types.is_bool_dtype(series.dtype):
        return "bool"
    return str(series.dtype)


def unit_for(column: str) -> str:
    if "temperature" in column:
        return "degC"
    if "humidity" in column and "limited_fidelity" not in column:
        return "percent_RH"
    if "moisture" in column:
        return "m3_m3"
    if "light_lux" in column:
        return "lux"
    if column.endswith("_on_seconds"):
        return "s"
    if column.endswith("_action") or "duty_fraction" in column:
        return "fraction_0_1"
    if column.startswith("timestamp"):
        return "Asia_Ho_Chi_Minh_local_wall_clock"
    if column in {
        "is_scored",
        "training_target_eligible",
        "rh_target_at_saturation_cap",
        "humidity_target_limited_fidelity",
        "near_saturation_domain_warning",
        "hard_scientific_validity_pass",
        "required_pair_integrity_pass",
    }:
        return "boolean_indicator"
    return "none"


def role_for(file_name: str, column: str) -> str:
    source_column = reverse_source_column(file_name, column)
    if source_column in STATE_START_COLUMNS:
        return "STATE_AT_TRANSITION_START"
    if source_column in ACTION_COLUMNS:
        return "ASSIGNED_ACTION_FOR_NEXT_INTERVAL"
    if source_column in TARGET_COLUMNS:
        return "STATE_AT_TRANSITION_END_TARGET"
    if source_column in {"run_id", "timestamp_start"}:
        return "PRIMARY_KEY"
    if source_column == "split":
        return "SPLIT_METADATA"
    if file_name == "04_row_quality.csv":
        return "QUALITY_OR_SCORING_METADATA"
    if file_name == "05_interval_audit.csv":
        return "POST_INTERVAL_AUDIT"
    return "PROVENANCE_METADATA"


def reverse_source_column(file_name: str, column: str) -> str:
    if file_name != "02_sensor_action_view.csv":
        return column
    reverse = {target: source for source, target in SENSOR_ACTION_RENAMES.items()}
    return reverse.get(column, column)


def description_for(file_name: str, column: str) -> str:
    source = reverse_source_column(file_name, column)
    descriptions = {
        "timestamp_start": "Local timestamp at the pre-command transition boundary.",
        "timestamp_end": "Local timestamp at the next pre-command boundary, one hour later.",
        "run_id": "Identifier required to prevent windows crossing simulation runs.",
        "split": "Predeclared TRAIN or VALIDATION membership.",
        "source_type": "Explicit data-origin label; current values are synthetic.",
        "air_temperature_start": "Synthetic indoor air temperature at transition start.",
        "air_humidity_start": "Derived indoor relative humidity at transition start.",
        "soil_temperature_start": "Synthetic root-zone temperature at transition start.",
        "soil_moisture_start": "Synthetic root-zone volumetric water content at transition start.",
        "light_lux_start": "Derived indoor illuminance at transition start.",
        "assigned_pump_duty_fraction": "Pump duty assigned and known for the next one-hour interval.",
        "assigned_fan_duty_fraction": "Fan duty assigned and known for the next one-hour interval.",
        "assigned_grow_light_duty_fraction": "Grow-light duty assigned and known for the next one-hour interval.",
        "air_temperature_end": "Next-boundary air-temperature target.",
        "air_humidity_end": "Next-boundary relative-humidity target.",
        "soil_temperature_end": "Next-boundary root-zone temperature target.",
        "soil_moisture_end": "Next-boundary root-zone moisture target.",
        "light_lux_end": "Next-boundary illuminance target.",
        "training_target_eligible": "Whether this row is eligible as a scored training target.",
        "is_scored": "One for scored rows; zero for valid lead-in history.",
        "training_ineligibility_reason": "Reason a row is not an eligible target.",
        "rh_target_at_saturation_cap": "Whether scored RH target equals the simulator saturation cap.",
        "humidity_target_limited_fidelity": "Boolean limited-fidelity flag for the humidity target.",
        "near_saturation_domain_warning": "Near-saturation simulator-domain warning.",
        "hard_scientific_validity_pass": "Run-level hard scientific validity result.",
        "required_pair_integrity_pass": "Required matched-pair integrity result.",
        "light_lux_interval_mean": "Post-interval mean illuminance; audit only.",
    }
    if source in descriptions:
        return descriptions[source]
    if source.endswith("_on_seconds"):
        return "Realized actuator-on seconds during the completed interval; audit only."
    if source.endswith("_duty_fraction"):
        return "Realized actuator duty during the completed interval; audit only."
    return "Run-level experimental-design or provenance metadata."


def build_dictionary(views: dict[str, pd.DataFrame]) -> pd.DataFrame:
    records: list[dict[str, Any]] = []
    for file_name, frame in views.items():
        for column in frame.columns:
            source = reverse_source_column(file_name, column)
            records.append(
                {
                    "file": file_name,
                    "column": column,
                    "dtype": dtype_name(frame[column]),
                    "unit": unit_for(column),
                    "role": role_for(file_name, column),
                    "source_column": source,
                    "use_as_model_feature": source in (*STATE_START_COLUMNS, *ACTION_COLUMNS),
                    "use_as_target": source in TARGET_COLUMNS,
                    "description": description_for(file_name, column),
                }
            )
    return pd.DataFrame.from_records(records)


def render_readme(manifest: dict[str, Any]) -> str:
    return f"""# SmartGarden Readable Dataset V1

This package is a human-readable CSV projection of
`TARGETED_INTERVENTION_DATASET_V2` version
`{manifest['source_release_version']}`. It does not regenerate simulation,
change scientific values, create sliding windows, scale data, or train a model.

## Critical data-origin statement

The greenhouse states are `PHYSICS_INFORMED_SYNTHETIC`, not measurements from
physical SmartGarden sensors. Outdoor forcing originated from historical
Open-Meteo/ERA5-Seamless data, but outdoor weather is not duplicated in these
tables.

## Which file should I open?

- `01_model_transitions.csv`: recommended modeling table, 19 columns. The only
  default inputs are five `*_start` states and three `assigned_*` actions; the
  five `*_end` fields are targets.
- `02_sensor_action_view.csv`: simplest 12-column view resembling a sensor and
  actuator log. Each row is the start boundary of a one-hour transition; it is
  not real sensor data and it omits the final boundary after the last action.
- `03_runs.csv`: one row per simulation run; IDs, pairing and hashes live here
  instead of being repeated in the main table.
- `04_row_quality.csv`: scoring eligibility and limited-fidelity flags.
- `05_interval_audit.csv`: realized post-interval actions and mean light. These
  fields are not future-known model inputs.
- `06_DATA_DICTIONARY.csv`: column definitions, units and model roles.
- `07_MANIFEST.json`: machine-readable counts, schemas and source provenance.

## Transition semantics

```text
five synthetic states at t + three assigned actions for [t,t+1h)
    -> five synthetic state targets at t+1h
```

Always group/window by `run_id`. Never build a time-series window by timestamp
alone, because many experimental runs share the same wall-clock timestamps.
The release contains no precomputed window, scaler, tensor or trained model.

## CSV choice

All tabular artifacts use UTF-8 CSV so they can be inspected immediately in a
text editor, spreadsheet or standard data tool. The original wide Parquet/CSV
release remains the audit authority and should be retained for reproducibility.
"""


def frame_record(frame: pd.DataFrame) -> dict[str, Any]:
    return {
        "row_count": len(frame),
        "column_count": len(frame.columns),
        "columns": list(frame.columns),
        "dtypes": {column: dtype_name(frame[column]) for column in frame.columns},
    }


def assert_projection_equal(
    source: pd.DataFrame,
    projected: pd.DataFrame,
    columns: Iterable[str],
) -> None:
    for column in columns:
        left = source[column]
        right = projected[column]
        if pd.api.types.is_numeric_dtype(left.dtype):
            if not np.array_equal(left.to_numpy(), right.to_numpy(), equal_nan=True):
                raise ReadableReleaseError(f"Projection changed numeric values: {column}")
        elif not left.reset_index(drop=True).equals(right.reset_index(drop=True)):
            raise ReadableReleaseError(f"Projection changed values: {column}")


def validate_views(source: pd.DataFrame, views: dict[str, pd.DataFrame]) -> None:
    expected_rows = len(source)
    for name in (
        "01_model_transitions.csv",
        "02_sensor_action_view.csv",
        "04_row_quality.csv",
        "05_interval_audit.csv",
    ):
        if len(views[name]) != expected_rows:
            raise ReadableReleaseError(f"Row count mismatch in {name}")
    if len(views["03_runs.csv"]) != source["run_id"].nunique():
        raise ReadableReleaseError("Run table does not have one row per run")

    for frame in views.values():
        if frame.isna().any().any():
            raise ReadableReleaseError("A readable view contains missing values")

    model = views["01_model_transitions.csv"]
    if list(model.columns) != list(MODEL_TRANSITION_COLUMNS):
        raise ReadableReleaseError("Model transition schema mismatch")
    assert_projection_equal(source, model, MODEL_TRANSITION_COLUMNS)

    sensor = views["02_sensor_action_view.csv"]
    if list(sensor.columns) != list(SENSOR_ACTION_COLUMNS):
        raise ReadableReleaseError("Sensor/action schema mismatch")
    for source_column, output_column in zip(
        SENSOR_ACTION_SOURCE_COLUMNS, SENSOR_ACTION_COLUMNS, strict=True
    ):
        assert_projection_equal(
            source.rename(columns={source_column: output_column}),
            sensor,
            (output_column,),
        )

    source_keys = source.loc[:, ["run_id", "timestamp_start"]].reset_index(drop=True)
    for name in ("01_model_transitions.csv", "04_row_quality.csv", "05_interval_audit.csv"):
        candidate = views[name].loc[:, ["run_id", "timestamp_start"]].reset_index(drop=True)
        if not source_keys.equals(candidate):
            raise ReadableReleaseError(f"Primary-key order differs in {name}")


def assert_csv_frame_equal(
    original: pd.DataFrame,
    loaded: pd.DataFrame,
    name: str,
) -> None:
    if list(loaded.columns) != list(original.columns) or len(loaded) != len(original):
        raise ReadableReleaseError(f"CSV round-trip schema/count mismatch: {name}")
    for column in original.columns:
        expected = original[column]
        observed = loaded[column]
        if pd.api.types.is_float_dtype(expected.dtype):
            equal = np.array_equal(
                expected.to_numpy(),
                pd.to_numeric(observed).to_numpy(dtype="float64"),
                equal_nan=True,
            )
        elif pd.api.types.is_integer_dtype(expected.dtype):
            equal = np.array_equal(
                expected.to_numpy(),
                pd.to_numeric(observed).to_numpy(dtype=expected.dtype),
            )
        elif pd.api.types.is_bool_dtype(expected.dtype):
            normalized = observed.astype("string").str.lower().map(
                {"true": True, "false": False}
            )
            equal = not normalized.isna().any() and np.array_equal(
                expected.astype(bool).to_numpy(), normalized.to_numpy(dtype=bool)
            )
        else:
            equal = expected.astype("string").reset_index(drop=True).equals(
                observed.astype("string").reset_index(drop=True)
            )
        if not equal:
            raise ReadableReleaseError(f"CSV value mismatch: {name}:{column}")


def roundtrip_validate(staging: Path, views: dict[str, pd.DataFrame]) -> None:
    for name, original in views.items():
        loaded = pd.read_csv(staging / name, keep_default_na=False, float_precision="round_trip")
        assert_csv_frame_equal(original, loaded, name)


def build_release(
    source_root: Path = SOURCE_ROOT,
    release_root: Path = RELEASE_ROOT,
    staging_root: Path = STAGING_ROOT,
) -> dict[str, Any]:
    if release_root.exists():
        raise ReadableReleaseError(f"Release already exists; refusing overwrite: {release_root}")
    if staging_root.exists():
        raise ReadableReleaseError(f"Staging already exists; refusing overwrite: {staging_root}")

    source, source_manifest = load_source(source_root)
    views = make_views(source)
    validate_views(source, views)
    dictionary = build_dictionary(views)

    staging_root.mkdir(parents=False)
    try:
        for name, frame in views.items():
            write_csv(staging_root / name, frame)
        write_csv(staging_root / "06_DATA_DICTIONARY.csv", dictionary)

        manifest: dict[str, Any] = {
            "release_name": RELEASE_NAME,
            "release_version": RELEASE_VERSION,
            "release_type": "HUMAN_READABLE_CSV_PROJECTION",
            "scientific_values_modified": False,
            "simulation_executed": False,
            "windows_created": False,
            "scaler_fitted": False,
            "model_trained": False,
            "source_release_name": source_manifest["release_name"],
            "source_release_version": source_manifest["release_version"],
            "source_dataset_type": source_manifest["dataset_type"],
            "source_csv": {
                "path": f"{source_root.name}/{SOURCE_CSV}",
                "sha256": sha256_file(source_root / SOURCE_CSV),
            },
            "source_manifest_sha256": sha256_file(source_root / SOURCE_MANIFEST),
            "source_schema_fingerprint": source_manifest["schema_fingerprint"],
            "source_row_count": len(source),
            "source_column_count": len(source.columns),
            "primary_key": ["run_id", "timestamp_start"],
            "transition_semantics": "S_t_minus + U_t_assigned -> S_t_plus_1_minus",
            "model_feature_columns": [*STATE_START_COLUMNS, *ACTION_COLUMNS],
            "target_columns": list(TARGET_COLUMNS),
            "tabular_format": "UTF-8 CSV",
            "csv_float_format": CSV_FLOAT_FORMAT,
            "files": {
                name: frame_record(frame)
                for name, frame in {**views, "06_DATA_DICTIONARY.csv": dictionary}.items()
            },
            "limitations": source_manifest["limitations"],
        }
        atomic_write_text(staging_root / "08_README.md", render_readme(manifest))
        atomic_write_json(staging_root / "07_MANIFEST.json", manifest)

        roundtrip_validate(staging_root, views)
        checksummed = OUTPUT_FILES[:-1]
        sums = "".join(
            f"{sha256_file(staging_root / name)}  {name}\n" for name in checksummed
        )
        atomic_write_text(staging_root / "09_SHA256SUMS.txt", sums, encoding="ascii")

        observed = tuple(sorted(path.name for path in staging_root.iterdir()))
        if observed != tuple(sorted(OUTPUT_FILES)):
            raise ReadableReleaseError(f"Unexpected package files: {observed}")
        for name in checksummed:
            expected = parse_checksums(staging_root / "09_SHA256SUMS.txt")[name]
            if sha256_file(staging_root / name) != expected:
                raise ReadableReleaseError(f"Output checksum mismatch: {name}")

        staging_root.replace(release_root)
        return manifest
    except Exception:
        if staging_root.is_dir() and staging_root.parent.resolve() == release_root.parent.resolve():
            shutil.rmtree(staging_root)
        raise


def validate_release(
    release_root: Path = RELEASE_ROOT,
    source_root: Path = SOURCE_ROOT,
) -> dict[str, Any]:
    observed = tuple(sorted(path.name for path in release_root.iterdir()))
    if observed != tuple(sorted(OUTPUT_FILES)):
        raise ReadableReleaseError(f"Release file set mismatch: {observed}")
    manifest = load_json(release_root / "07_MANIFEST.json")
    checksums = parse_checksums(release_root / "09_SHA256SUMS.txt")
    if set(checksums) != set(OUTPUT_FILES[:-1]):
        raise ReadableReleaseError("Release checksum coverage mismatch")
    for name, expected in checksums.items():
        if sha256_file(release_root / name) != expected:
            raise ReadableReleaseError(f"Release checksum mismatch: {name}")

    source, _ = load_source(source_root)
    expected_views = make_views(source)
    validate_views(source, expected_views)
    for name, expected in expected_views.items():
        actual = pd.read_csv(
            release_root / name,
            keep_default_na=False,
            float_precision="round_trip",
        )
        assert_csv_frame_equal(expected, actual, name)
    return {
        "status": "PASS",
        "release_name": manifest["release_name"],
        "release_version": manifest["release_version"],
        "source_row_count": len(source),
        "source_column_count": len(source.columns),
        "model_transition_columns": len(MODEL_TRANSITION_COLUMNS),
        "sensor_action_columns": len(SENSOR_ACTION_COLUMNS),
        "run_count": int(source["run_id"].nunique()),
        "scientific_values_modified": False,
        "checksum_validation": "PASS",
    }


def cli() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--build", action="store_true")
    actions.add_argument("--validate", action="store_true")
    parser.add_argument("--source-root", type=Path, default=SOURCE_ROOT)
    parser.add_argument("--release-root", type=Path, default=RELEASE_ROOT)
    args = parser.parse_args()

    if args.build:
        staging = args.release_root.with_name(f".{args.release_root.name}.staging")
        result = build_release(args.source_root, args.release_root, staging)
    else:
        result = validate_release(args.release_root, args.source_root)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())
