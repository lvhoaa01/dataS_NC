# SmartGarden Readable Dataset V1

This package is a human-readable CSV projection of
`TARGETED_INTERVENTION_DATASET_V2` version
`1.0.0`. It does not regenerate simulation,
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
