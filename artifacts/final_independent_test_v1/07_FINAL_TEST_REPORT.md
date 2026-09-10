# FINAL INDEPENDENT TEST — Frozen GRUResidual V2.1

## 1. Frozen test protocol

Model `GRUResidual V2.1`, lookback 24 giờ và direct horizons +1h/+3h đã
được khóa trước disclosure. Primary metrics là MAE, R² và nMAE theo từng target;
macro nMAE là trung bình không trọng số của năm target. nMAE dùng
`population_std(y_true, ddof=0)` của exact evaluation cohort.

## 2. Test disclosure provenance

- Design freeze commit: `558d8d7c246cf190d0640da8115af42cc0125703`.
- Generation commit: `5ca4520d62727a937d5a3b14b6488f464410db11`.
- Git HEAD khi bắt đầu inference: `5ca4520d62727a937d5a3b14b6488f464410db11`.
- TEST SHA256: `9875faf12750ea6c7ce0eada45900fad5662651c89e3dc8133c5e8421ff04561`.
- Disclosure timestamp: `2026-09-10T04:11:39+00:00`.
- Không retrain, retune, reselect hoặc fit scaler trên TEST.

## 3. Generation coverage

- Predeclared contexts: 48.
- Successful contexts: 21.
- Failed contexts: 27.
- Coverage: 43.75%.
- Failure rate: 56.25%.
- Substitutions: 0.
- Accepted runs / pairs: 147 / 126.
- H1 origins: 7056.
- H3 origins: 6762 = 147 runs × 46 origins/run.

Các metric dưới đây là **performance conditional on contexts accepted by the
frozen V2 scientific validity guard**; không phải performance trên toàn bộ điều
kiện held-out năm 2025.

## 4. Context failures

27/48 context bị reject bởi RH saturation guard 5% đã khóa; không context nào
được thay ngày:

- control rejection: 10 context;
- `pump_low` rejection: 8 context;
- `pump_high` rejection: 9 context.

## 5. Frozen model/inference

- H1 ONNX SHA256: `5d2555e597b7965c7f464a4497e68481b204f0ae6466992807c3f4ef277230ef`.
- H3 ONNX SHA256: `eb76018892f8a91757836327e3165bfe0533f6603ae53d73a26a42050a837b1f`.
- `inference.py` SHA256: `814a8b9d6c08efbe99b7fed33b475519be988b456ace9ad9657ea3498b8a789d`.
- Frozen vectors: 16/16 PASS.
- Runtime không yêu cầu external scaler.
- Post-processing dùng nguyên `GreenhouseForecaster.predict()`: RH clip `[0,100]`,
  light clip lower bound về 0; không có rule mới.
- Các nhãn `pump_state`, `fan_state`, `grow_light_state` trong diagnostic chỉ là
  metadata tên họ intervention được kế thừa từ V2; tensor action của model luôn
  lấy từ ba cột `assigned_*_duty_fraction`, không lấy binary actuator state.

## 6. H1 results

Macro nMAE H1: **0.10070099**.

| Target | N | MAE | std(y), ddof=0 | nMAE | R² |
|---|---:|---:|---:|---:|---:|
| `air_temperature_end` | 7056 | 0.36699818 | 3.4473207 | 0.10645896 | 0.97930862 |
| `air_humidity_end` | 7056 | 2.1402126 | 10.712352 | 0.19978923 | 0.93132455 |
| `soil_temperature_end` | 7056 | 0.035667022 | 2.6647581 | 0.013384713 | 0.99971047 |
| `soil_moisture_end` | 7056 | 0.00055988228 | 0.034472063 | 0.016241624 | 0.99929989 |
| `light_lux_end` | 7056 | 4593.5007 | 27402.551 | 0.1676304 | 0.94180832 |

## 7. H3 results

Macro nMAE H3: **0.1731377**.

| Target | N | MAE | std(y), ddof=0 | nMAE | R² |
|---|---:|---:|---:|---:|---:|
| `air_temperature_end` | 6762 | 0.69165755 | 3.464708 | 0.19962939 | 0.92281768 |
| `air_humidity_end` | 6762 | 4.1206536 | 10.830107 | 0.38048135 | 0.74615947 |
| `soil_temperature_end` | 6762 | 0.11191617 | 2.6709407 | 0.041901407 | 0.99594848 |
| `soil_moisture_end` | 6762 | 0.0015234271 | 0.034920201 | 0.043625953 | 0.99631088 |
| `light_lux_end` | 6762 | 5527.7391 | 27631.734 | 0.20005039 | 0.90047258 |

## 8. Comparison with validation

| Horizon | Validation macro nMAE | FINAL TEST macro nMAE | Absolute delta | Relative delta |
|---|---:|---:|---:|---:|
| H1 | 0.09209 | 0.10070099 | 0.0086109861 | 9.35% |
| H3 | 0.15759 | 0.1731377 | 0.015547697 | 9.87% |

H3−H1 TEST macro nMAE degradation: absolute
`0.072436711`, relative
`71.93%`. Không áp dụng post-hoc
pass/fail threshold.

Không công bố horizon-specific macro R²: historical evidence chỉ có raw mean
macro R² `0.95472` gộp hai horizon, không có reference postprocessed tương thích.
R² theo từng target được giữ nguyên trong hai bảng primary.

## 9. Per-scenario diagnostics

Đây là diagnostics mô tả, không thay pooled primary metric và không dùng để
reweight, chọn model hoặc loại sample.

| Scenario | Successful contexts | Horizon | Origins | Descriptive macro nMAE |
|---|---:|---:|---:|---:|
| `pa1_full_000_baseline` | 7 | H1 | 2352 | 0.10109319 |
| `pa1_full_000_baseline` | 7 | H3 | 2254 | 0.17523436 |
| `pa1_full_001` | 2 | H1 | 672 | 0.094482563 |
| `pa1_full_001` | 2 | H3 | 644 | 0.1698802 |
| `pa1_v2_replacement_003` | 5 | H1 | 1680 | 0.10644417 |
| `pa1_v2_replacement_003` | 5 | H3 | 1610 | 0.1821771 |
| `pa1_v2_replacement_008` | 7 | H1 | 2352 | 0.10089176 |
| `pa1_v2_replacement_008` | 7 | H3 | 2254 | 0.17175429 |

Full per-scenario và per-action-family diagnostics nằm trong
`metrics_by_scenario.csv` và `metrics_by_action_family.csv`.

## 10. Scientific interpretation

Kết quả đo khả năng khái quát của model đã freeze sang bốn cấu hình held-out và
forcing năm 2025 **trong 21 context vượt guard khoa học đã khóa**. Chênh lệch
VALIDATION–TEST được báo như quan sát, không kích hoạt tuning hoặc model
reselection. Mức phủ domain và chất lượng forecast là hai kết quả riêng biệt.

## 11. Limitations

- Coverage chỉ 21/48 context (43,75%); 56,25% context predeclared không thể đi
  vào metric vì RH guard, nên không được claim “toàn bộ held-out 2025”.
- Successful-context distribution mất cân bằng 7/2/5/7 giữa bốn scenario;
  pooled primary metric vì vậy phản ánh đúng số origin thực tế, không phải
  scenario-balanced estimand.
- Dataset là `PHYSICS_INFORMED_SYNTHETIC` trong selected simulator domain, không
  phải validation trên greenhouse thật.
- Parameter universe có upstream provenance limitation đã công bố.
- Sensor observation model, hardware calibration và real-greenhouse external
  validity chưa được thiết lập.

## 12. Technical audit trail

Sau lần inference chính thức, validator đọc-lại CSV ban đầu đã báo sai một
chênh lệch `3.64e-12` ở `std(light_lux_end)` do round-trip biểu diễn số thực thập
phân; prediction, cohort và metric gốc không đổi. Tolerance của phép kiểm tra
serialization được cố định ở `rtol=2e-15`, `atol=1e-12`, sau đó toàn bộ artifact
được tái kiểm tra từ CSV và PASS. ONNX không được chạy lại; không prediction,
metric, post-processing hay lựa chọn sample nào bị thay đổi bởi sửa lỗi này.
