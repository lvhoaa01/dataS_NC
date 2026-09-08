# Data Pipeline Reproducibility

## 1. Overall Assessment

**Status: PARTIALLY REPRODUCIBLE.** Repository contains source, frozen inputs, hashes, seed records, per-stage artifacts and independent validators sufficient to audit and rebuild major stages in a clean clone. It does not provide one end-to-end entry point, dependency lockfile/container, or a safe in-place regeneration command. Several stages intentionally refuse overwrite; downloader calls an external API; B3 historically took about 844 seconds and earlier parameter/preflight phases are substantially larger.

| Stage | Rating | Reason |
|---|---|---|
| Verify current B7 package | REPRODUCIBLE | Independent validator/checksums; read-only run PASS |
| Rebuild B7 from frozen B3+B6 in clean clone | REPRODUCIBLE, conditional | Builder and frozen hashes exist; target paths must not exist |
| Rebuild B6 annotations from frozen B3 | REPRODUCIBLE, conditional | CLI/rules/artifacts exist; requires exact frozen state and recorded test evidence for final status |
| Rebuild B3 from B2 plans/config/weather | PARTIALLY REPRODUCIBLE | Source/hashes exist; one-shot namespace/refuse-overwrite and environment not locked |
| Redownload raw weather | PARTIALLY REPRODUCIBLE | Script deterministic validation, but upstream API/reanalysis revisions may change values |
| Recreate entire parameter universe/B2 history from zero | PARTIALLY REPRODUCIBLE | Scripts/seeds exist, but multi-stage order is not packaged as one authoritative workflow |
| Recreate real greenhouse observations | NOT REPRODUCIBLE | No physical sensor dataset exists in this repository |

## 2. Do Not Run In Place Without a Clean Copy

The commands below are documentary. Several write or refuse to overwrite production artifacts:

- downloader replaces `nha_trang_weather_2018_2025.csv` and metadata after PASS;
- B3 creates one-shot freeze/output namespaces and forbids a second attempt;
- B7 refuses to build if `TARGETED_INTERVENTION_DATASET_V2` exists;
- test/report commands may write artifacts when output flags are supplied.

Use a clean clone or a separate workspace. Do not delete current release/artifacts merely to rerun. This audit executed only read-only statistics and `validate_targeted_v2_release.py` without `--report`.

## 3. Environment

### Confirmed release writer versions

`TARGETED_INTERVENTION_DATASET_V2/07_DATASET_MANIFEST.json::writer_library_versions`:

```text
Python 3.13.13
pandas 3.0.5
numpy 2.5.2
pyarrow 25.0.1
Parquet engine pyarrow, compression snappy
CSV float format %.17g
```

Other imported packages across generation/audit/model code include PyYAML, scikit-learn, PyTorch, joblib, matplotlib and nbformat. **No `requirements.txt`, `pyproject.toml`, environment YAML or lockfile was found.** Exact versions beyond the B7 writer record are UNKNOWN from repository configuration.

No credential/API key is required by `download_nha_trang_weather_2018_2025.py`; it uses public HTTPS via Python standard library. Network access is required.

## 4. Inputs and Frozen Provenance

| Input | Role | Integrity evidence |
|---|---|---|
| `nha_trang_weather_2018_2025.csv` | Active hourly weather forcing | metadata PASS; B3 weather source SHA-256 `61bdf841...0734` |
| `final_approved_parameter_sets_v2.csv` | 24-config universe; eight active IDs | SHA-256 `b6192704...131a` in B3 freeze/report |
| per-row `config_file` paths | Exact model parameters | `load_verified_parameters()` canonical hash check |
| `targeted_intervention_v2.yaml` | windows, duties, lifecycle, split membership | B3 expected config hash `058090c6...c610` |
| approved membership JSON | eight locked scenarios | B3 expected hash `301e1157...e3d08` |
| B2 hourly/minute plans | frozen control actions and fan selection | `_assert_hash()` before every B3 context |
| B3 `all_transitions.csv` | 43-column scientific source | SHA-256 `0d2dbd3d...f7cd8` |
| B6 row annotations | eight release annotations | B7 1:1 key/schema/freeze checks |
| B7 schema contract | exact 51-column order/roles/dtypes | fingerprint `be75548a...bad20` |

## 5. Step-by-Step Reconstruction

### Step 1 — Acquire and validate raw weather

Entrypoint:

```powershell
py -3 download_nha_trang_weather_2018_2025.py
```

or `run_download_nha_trang_weather.bat`. This performs eight yearly API requests (plus retries), validates 70.128 hourly rows and atomically replaces:

```text
nha_trang_weather_2018_2025.csv
nha_trang_weather_2018_2025_metadata.txt
```

Source: `download_nha_trang_weather_2018_2025.py::main()`. Side effects: network calls and production-file replacement after PASS. Reproducibility limitation: Open-Meteo/ERA5-Seamless may revise historical reanalysis, so a future download need not match the frozen B3 weather hash.

### Step 2 — Establish parameter configs

Relevant entrypoints and source order inferred from manifests/history:

```powershell
py generate_final_parameter_sets.py
py preflight_final_parameter_sets.py
py seasonal_stress_preflight.py
```

`generate_final_parameter_sets.py` uses constrained LHS seed `20260816`; five axes map to discharge coefficient, root-zone solar coupling, root-zone heat capacity, irrigation effective flow and a joint multiplier on both ET coefficients. `final_approved_parameter_sets_v2.csv` is the locked output consumed downstream.

Exact prerequisite order/options for every replacement-candidate phase are not consolidated in one script. Treat existing manifest/config files as authoritative frozen inputs unless a dedicated parameter-study reproduction is required.

### Step 3 — Recreate reference controller/fan feasibility evidence

Primary code:

```powershell
py targeted_intervention_fan_b2.py --dry-run
py targeted_intervention_fan_b2.py --run
py finalize_targeted_v2_b2.py
```

`finalize_targeted_v2_b2.py` has no CLI arguments; its module guard calls `finalize()` directly. B2 outputs hourly reference plans and physics traces under `outputs/targeted_intervention_v2/b2_pilot`, while feasibility selections, compressed minute plans, readiness evidence and hashes are under `artifacts/targeted_intervention_v2/b2_pilot`. These are required by B3.

### Step 4 — Freeze and run B3 full candidate

In a clean clone where B3 namespace does not exist:

```powershell
py targeted_intervention_full_b3.py --prepare
py targeted_intervention_full_b3.py --verify
py targeted_intervention_full_b3.py --run
```

Source: `targeted_intervention_full_b3.py::cli()`. `--run` verifies freeze/B2 authority, loads six weather windows, executes 168 RK4 simulations, writes per-run physics/transition/validation files, then aggregate/audit manifests. Recorded historical runtime: 844.174 s, no retry (`execution_record.json`). Side effects are large and one-shot; script refuses overwrite.

B3 historically completed all 20.160 rows but three runs exceeded the old RH saturation guard, so initial candidate status was `FULL_CANDIDATE_FAIL`. Do not hide this stage status; B6 later reframed near-saturation as limited fidelity without changing scientific values.

### Step 5 — Apply B6 limited-fidelity semantics

Relevant sequence from CLI surface:

```powershell
py reframe_targeted_intervention_v2_persistence.py --mode full
py audit_targeted_v2_b6.py --annotate
py audit_targeted_v2_b6.py --finalize-verification --focused-pass <N> --focused-fail 0 --focused-skip <N> --regression-pass <N> --regression-fail 0 --regression-skip <N>
```

Exact historical counts are recorded in B7 as focused 67/0/0 and full regression 775/0/2, but those totals span B7 validation history and should not be blindly passed to B6. Use the actual test run counts for the checked-out stage. Outputs required by B7 include `row_fidelity_annotations.csv`, run/pair annotations, B6 final audit and input evidence manifest.

### Step 6 — Freeze and build B7 release

In a clean clone with no final release/staging/build-audit target:

```powershell
py build_targeted_v2_release.py --freeze-inputs
py build_targeted_v2_release.py --verify-freeze
py build_targeted_v2_release.py --build
```

`build_release()` reads B3 `all_transitions.csv`, joins B6 row annotations 1:1, validates schema/split/lifecycle/flags, writes staging, checks CSV/Parquet equivalence/checksums and atomically renames staging to `TARGETED_INTERVENTION_DATASET_V2`.

### Step 7 — Validate final package

Pure package validation without writing report:

```powershell
py validate_targeted_v2_release.py TARGETED_INTERVENTION_DATASET_V2
```

To reproduce historical `RELEASED` status, pass actual recorded focused/regression test counts according to CLI flags. Omitting them still validates data but reports `VALIDATED_PENDING_TEST_EVIDENCE`. Supplying `--report` writes/updates the report path and is not read-only.

### Step 8 — Build the readable CSV projection

Sau khi B7 release đã validate, tạo derived package trong namespace mới:

```powershell
py build_readable_dataset_release.py --build
py build_readable_dataset_release.py --validate
```

Builder đọc `TARGETED_INTERVENTION_DATASET_V2/04_all.csv`, xác minh source checksum/manifest, project năm bảng, kiểm tra exact scientific values và CSV round-trip, rồi atomically publish `SMARTGARDEN_DATASET_READABLE_V1`. Nó refuse overwrite và không import simulator. Focused verification:

```powershell
py -m unittest tests.test_readable_dataset_release -v
```

## 6. Current Artifact Verification

Read-only verification on 2026-08-30 confirmed:

- exact eight package files;
- seven checksum entries PASS;
- 51-column fingerprint match;
- 20.160 rows, 168 runs, 8.064 scored;
- TRAIN/VALIDATION disjoint and union equals ALL;
- source values and B6 annotations preserved;
- 0 duplicate primary keys;
- 120 continuous hourly rows/run with 72+48 lifecycle;
- 23 RH warning rows, 8 warning runs, no row drop;
- no held-out and no 2025.

Readable projection verification ngày 2026-09-08 cũng PASS: 20.160 source rows/51 source columns, model view 19 cột, sensor/action view 12 cột, 168 run, exact source projection và output checksums PASS.

Command used:

```powershell
.\.venv\Scripts\python.exe validate_targeted_v2_release.py
```

No `--report` was supplied and no dataset was written.

## 7. Seeds and Determinism

| Seed/config | Value | Actual role |
|---|---:|---|
| Parameter LHS | 20260816 | constrained parameter-universe sampling |
| Targeted V2 config | 20260823 | recorded; B3 state/action code itself is deterministic and has no RNG call |
| Physics | none | deterministic RK4 |
| Sensor noise | disabled | no random observation layer |
| Historical Action LSTM V1 | 42,43,44; shuffle 20260816 | model training only; not B3/B7 generation |

## 8. File Path Assumptions

- Most scripts set `ROOT = Path(__file__).resolve().parent` and expect project-relative artifacts.
- Manifest paths may contain Windows backslashes; resolver functions normalize them for local use.
- B3 hard-codes B2/B3 artifact roots and expected hashes.
- B7 hard-codes source/freeze/release roots and refuses existing targets.
- Raw downloader outputs relative to current working directory, so it should be launched from repository root (batch wrapper changes directory appropriately).

## 9. Known Reproducibility Limitations

1. No dependency lock or container.
2. External reanalysis can change after original acquisition.
3. No single orchestration script for all milestones.
4. One-shot/refuse-overwrite design requires clean namespaces.
5. Historical Git commits are recorded across stages; exact clean-room reproduction may require checking out those commits sequentially.
6. Some source status changed by later semantic decisions: B3 initially failed RH guard, B6/B7 accepted with limitation without changing data.
7. Full preprocessing/model V2 is absent, so supervised tensors/model outputs cannot yet be reproduced.
8. Real sensor data/calibration are absent.

## 10. Minimal Report-Writer Workflow

For research reporting without regeneration:

1. Treat `TARGETED_INTERVENTION_DATASET_V2/07_DATASET_MANIFEST.json` and schema contract as current release authority.
2. Use `03_all.parquet` for machine analysis and `04_all.csv` only as verified semantic mirror.
3. Use B3 transition source and physics modules for equations/lineage.
4. Use B6/B7 reports for limited-fidelity accounting.
5. Do not cite V1 model metrics as V2 results.
6. State `PARTIALLY REPRODUCIBLE` and disclose missing dependency lock/real validation.
