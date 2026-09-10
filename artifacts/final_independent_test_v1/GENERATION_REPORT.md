# Báo cáo sinh FINAL INDEPENDENT TEST V1

## Điểm khóa và disclosure

- Commit khóa thiết kế trước disclosure: `558d8d7c246cf190d0640da8115af42cc0125703`.
- Lần truy cập TEST đầu tiên: `2026-09-10T04:11:39+00:00`.
- Git HEAD tại disclosure: `558d8d7c246cf190d0640da8115af42cc0125703`.
- Design manifest SHA256: `7c88eea155186015fffaa3ebd7b847bf4861472af2efc29ad57da190ed75b982`.
- Protocol SHA256: `fb4e0fac3bd32d26bce74f216ad43f3c88a34abf5b96a354f04d909eb25ea673`.

## Phạm vi predeclared

- Context đã khóa: 48 (4 held-out scenarios × 12 mốc tháng).
- Context sinh thành công: 21.
- Context thất bại: 27.
- Tỷ lệ thất bại: 0.562500.
- Thay thế ngày/context: **KHÔNG**.
- Lifecycle: 504 giờ warm-up liên tục, bỏ 432 giờ, giữ 72 giờ lead-in,
  chấm điểm 48 giờ.

## Failure evidence

- `pa1_full_000_baseline` × `2025-01-22 00:00:00`: `RUN_VALIDATION:pump_high` / `INTERVENTION_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.083333"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_full_000_baseline` × `2025-02-22 00:00:00`: `CONTROL_VALIDATION` / `CONTROL_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.104167"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_full_000_baseline` × `2025-05-22 00:00:00`: `RUN_VALIDATION:pump_high` / `INTERVENTION_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.083333"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_full_000_baseline` × `2025-09-22 00:00:00`: `RUN_VALIDATION:pump_high` / `INTERVENTION_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.062500"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_full_000_baseline` × `2025-11-22 00:00:00`: `CONTROL_VALIDATION` / `CONTROL_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.166667"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_full_001` × `2025-01-22 00:00:00`: `CONTROL_VALIDATION` / `CONTROL_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.125000"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_full_001` × `2025-02-22 00:00:00`: `CONTROL_VALIDATION` / `CONTROL_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.291667"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_full_001` × `2025-04-22 00:00:00`: `RUN_VALIDATION:pump_low` / `INTERVENTION_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.062500"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_full_001` × `2025-05-22 00:00:00`: `RUN_VALIDATION:pump_low` / `INTERVENTION_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.104167"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_full_001` × `2025-06-22 00:00:00`: `RUN_VALIDATION:pump_low` / `INTERVENTION_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.083333"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_full_001` × `2025-08-22 00:00:00`: `RUN_VALIDATION:pump_low` / `INTERVENTION_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.062500"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_full_001` × `2025-09-22 00:00:00`: `CONTROL_VALIDATION` / `CONTROL_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.083333"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_full_001` × `2025-10-22 00:00:00`: `RUN_VALIDATION:pump_low` / `INTERVENTION_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.166667"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_full_001` × `2025-11-22 00:00:00`: `CONTROL_VALIDATION` / `CONTROL_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.375000"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_full_001` × `2025-12-22 00:00:00`: `RUN_VALIDATION:pump_low` / `INTERVENTION_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.187500"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_v2_replacement_003` × `2025-01-22 00:00:00`: `RUN_VALIDATION:pump_low` / `INTERVENTION_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.083333"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_v2_replacement_003` × `2025-02-22 00:00:00`: `CONTROL_VALIDATION` / `CONTROL_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.104167"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_v2_replacement_003` × `2025-04-22 00:00:00`: `RUN_VALIDATION:pump_high` / `INTERVENTION_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.062500"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_v2_replacement_003` × `2025-05-22 00:00:00`: `RUN_VALIDATION:pump_high` / `INTERVENTION_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.104167"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_v2_replacement_003` × `2025-08-22 00:00:00`: `RUN_VALIDATION:pump_high` / `INTERVENTION_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.062500"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_v2_replacement_003` × `2025-09-22 00:00:00`: `RUN_VALIDATION:pump_high` / `INTERVENTION_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.083333"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_v2_replacement_003` × `2025-11-22 00:00:00`: `CONTROL_VALIDATION` / `CONTROL_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.250000"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_v2_replacement_008` × `2025-01-22 00:00:00`: `RUN_VALIDATION:pump_low` / `INTERVENTION_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.062500"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_v2_replacement_008` × `2025-02-22 00:00:00`: `CONTROL_VALIDATION` / `CONTROL_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.083333"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_v2_replacement_008` × `2025-05-22 00:00:00`: `RUN_VALIDATION:pump_high` / `INTERVENTION_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.083333"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_v2_replacement_008` × `2025-09-22 00:00:00`: `RUN_VALIDATION:pump_high` / `INTERVENTION_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.062500"],"lifecycle":"PASS","action_semantics":"PASS"}
- `pa1_v2_replacement_008` × `2025-11-22 00:00:00`: `CONTROL_VALIDATION` / `CONTROL_RUN_REJECTED` — {"contract_errors":[],"physics_failures":["RH saturation guard exceeded: 0.166667"],"lifecycle":"PASS","action_semantics":"PASS"}

## Dataset thực tế

- Runs: 147 / expected maximum 336.
- Matched pairs: 126 / expected maximum 288.
- Persisted rows: 17640 / expected maximum 40,320.
- Scored rows: 7056 / expected maximum 16,128.
- Parquet SHA256: `9875faf12750ea6c7ce0eada45900fad5662651c89e3dc8133c5e8421ff04561`.
- Schema fingerprint: `be75548ae798ad86acd402cbf9695de0db9747c7633c0a5b28828fa25a2bad20`.

Mọi chênh lệch so với expected maximum chỉ được phép bằng đúng số context
predeclared bị authoritative generator/validator từ chối; không có context thay
thế và không có dịch chuyển `score_start`.

## Validation

- Scenario isolation: `PASS`.
- Temporal isolation: `PASS`.
- Design conformance: `PASS`.
- No substitution: `PASS`.
- Run boundaries: `PASS`.
- Schema: `PASS`.
- Numeric validity: `PASS`.
- Assigned action bounds: `PASS`.
- Row lifecycle: `PASS`.
- Ground-truth availability without crossing run: `PASS`.

`load_and_validate_weather_window()` kiểm tra tính liên tục của toàn bộ source
weather CSV theo implementation authoritative, nhưng slice forcing đưa vào mọi
simulation TEST chỉ chứa năm 2025. Không dùng một timestamp năm 2024 làm warm-up
hay forcing của trajectory TEST.

## Ranh giới milestone

- Frozen GRUResidual/ONNX inference: **KHÔNG CHẠY**.
- Prediction files: **KHÔNG TẠO**.
- MAE/R²/nMAE hoặc prediction residual: **KHÔNG TÍNH / KHÔNG XEM**.
- Retraining, retuning, model reselection: **KHÔNG**.
