# Dataset Improvement Roadmap

## 1. Decision

Không thay thế hoặc xóa `TARGETED_INTERVENTION_DATASET_V2`. Bảng 51 cột tiếp tục là audit authority. Cải tiến được chia thành hai loại:

1. **Packaging/usability:** được phép project dữ liệu bất biến sang schema CSV gọn.
2. **Scientific/modeling:** cần contract, implementation và validation mới; không được lén đưa vào readable projection.

## 2. Implemented on 2026-09-08

`SMARTGARDEN_DATASET_READABLE_V1` đã hoàn thành packaging layer:

- `01_model_transitions.csv`: 20.160 × 19.
- `02_sensor_action_view.csv`: 20.160 × 12.
- `03_runs.csv`: 168 × 17.
- `04_row_quality.csv`: 20.160 × 10.
- `05_interval_audit.csv`: 20.160 × 9.
- `06_DATA_DICTIONARY.csv`, manifest, README và checksums.

Các guarantee được code kiểm tra:

- source CSV/manifest checksum khớp frozen B7;
- 13 scientific contract columns giữ exact values;
- primary-key order và row count giữ nguyên;
- run metadata constant và một row/run;
- UTF-8 CSV float round-trip exact;
- output checksum coverage đầy đủ;
- refuse overwrite;
- không import/call simulator, không windowing/scaling/training.

Source: `build_readable_dataset_release.py`; tests: `tests/test_readable_dataset_release.py`.

## 3. Why Outdoor Weather Was Not Added Automatically

Simulator dùng outdoor temperature, humidity, radiation, wind và pressure, nhưng B7 model whitelist không chứa chúng. Thêm các field này có thể cải thiện forecasting, nhưng đó là thay đổi scientific/model contract, không phải projection.

Trước khi thêm phải chốt:

- weather nào có sẵn tại forecast origin;
- future weather là forecast operational hay historical oracle;
- exact alignment cho horizons +1/+3;
- train/validation transformation và leakage tests;
- treatment cho direct/diffuse radiation nếu vẫn dự báo light.

Không được ghép future historical weather rồi gọi là future-known input nếu deployment không có forecast tương ứng.

## 4. Recommended V2.1 Scientific Schema

Một proposal cần được predeclare và review trước implementation:

| Tensor group | Candidate fields | Availability rule |
|---|---|---|
| State history | five indoor/root-zone/light states | observed/synthetic boundary history only |
| Action history | completed assigned or realized actions | historical intervals only |
| Future action | pump/fan/grow assigned plan | only intervals known at origin |
| Weather history | outdoor T/RH/radiation/wind | timestamps not later than origin |
| Future weather | operational weather forecast | only forecast vintage available at origin |
| Targets | climate/root-zone states at +1/+3 | never enter input/scaler fit |

`light_lux_end` cần decision riêng: hoặc giữ target với strict weather/action alignment, hoặc tính deterministic từ radiation/action và loại khỏi learned target.

## 5. Priority Backlog

### P0 — Implement supervised window builder

- Lookback 24 giờ; horizons +1/+3.
- Window không cross `run_id` hoặc split.
- +1 head chỉ thấy `U_t`; +3 head chỉ thấy `U_t..U_(t+2)`.
- Realized future exposure, interval audit và target-quality flags bị cấm làm input.
- Scaler fit TRAIN only.
- Persist exact sample counts, tensor shapes và feature order.

### P1 — Add exogenous weather under a new contract

- Bắt đầu với outdoor temperature, outdoor RH, shortwave radiation và wind.
- Tách historical observation khỏi future forecast.
- Version schema và model independently from readable V1.

### P2 — Improve environmental/action coverage

- Tăng số weather windows và seasonal/extreme regimes.
- Grow-light action hiện rất thưa; đo/thiết kế thêm coverage có kiểm soát.
- Báo cáo effective sample size theo context/pair thay vì dùng raw row count.
- Chỉ thêm multi-actuator interactions sau khi individual responses được validate.

### P3 — Improve physics fidelity

- Audit/couple condensation mass và latent heat.
- Calibrate pump flow, fan effective airflow và grow-light heat/lux.
- Review RH saturation cap và soil-moisture measurement adapter.
- Thực hiện parameter sensitivity/calibration study thay vì xem design points là population thực.

### P4 — Add an explicit sensor-observation layer

Nếu chưa có hardware, simulated observation phải được lưu song song với true state và gắn nhãn rõ:

```text
physics_true_state -> synthetic sensor bias/noise/quantization/missingness
                   -> simulated_sensor_observation
```

Không được gọi lớp này là measured sensor data.

### P5 — Real-greenhouse benchmark

- Immutable raw sensor log.
- Device ID, calibration, units và timestamp synchronization.
- Commanded và realized actuator log.
- Missing-packet/clock-drift record.
- External test tách khỏi synthetic TRAIN/VALIDATION.

## 6. Release Policy

- `TARGETED_INTERVENTION_DATASET_V2`: immutable scientific/audit source.
- `SMARTGARDEN_DATASET_READABLE_V1`: immutable human-readable projection.
- Weather-enriched/windowed/model artifacts phải dùng version/name mới.
- Mọi release cần manifest, data dictionary, checksums, source hashes và explicit `data_origin`.
- Không dùng tên chung `all.csv` mà thiếu release/version context trong báo cáo.
