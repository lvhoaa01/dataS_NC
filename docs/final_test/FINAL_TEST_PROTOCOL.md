# FINAL INDEPENDENT TEST PROTOCOL — GRUResidual V2.1

## 1. Trạng thái khóa trước disclosure

`PROTOCOL_STATUS = FROZEN_BEFORE_FINAL_TEST_DISCLOSURE`.

Protocol này đi cùng **PRE-DISCLOSURE FINAL-TEST DESIGN AMENDMENT** và manifest
SHA-256:

`7c88eea155186015fffaa3ebd7b847bf4861472af2efc29ad57da190ed75b982`.

Parent repository commit trước scientific freeze là
`41c4e0942dfef449eaee56901a60328b23018d66`. Scientific freeze point là Git
commit chứa đồng thời amendment, manifest và protocol này; không nhúng hash của
chính commit đó vào file để tránh vòng lặp self-referential.

Trước freeze point:

- held-out trajectory chưa được load;
- TEST data năm 2025 chưa được đọc;
- simulator TEST chưa chạy;
- FINAL TEST inference/metric chưa chạy.

## 2. Mục tiêu và nguyên tắc sử dụng TEST

FINAL TEST chỉ đánh giá model đã freeze trên bốn scenario chưa thấy và năm 2025
chưa dùng. TEST không được dùng để retrain, retune, reselect model, fit scaler,
đổi preprocessing, đổi post-processing, đổi action plan, thay context hoặc sửa
metric.

Kết quả xấu, context failure hoặc warning phải được giữ và báo cáo trung thực.

## 3. Frozen model và inference contract

- selected model: `GRUResidual`;
- version: `V2.1`;
- source benchmark run: `v2_20260826_053038`;
- source release/version: `TARGETED_INTERVENTION_DATASET_V2` / `1.0.0`;
- schema fingerprint:
  `be75548ae798ad86acd402cbf9695de0db9747c7633c0a5b28828fa25a2bad20`;
- bundle: `artifacts/frozen_gruresidual_v2_1/`;
- H1 model: `models/forecast_h1.onnx`, SHA-256
  `5d2555e597b7965c7f464a4497e68481b204f0ae6466992807c3f4ef277230ef`;
- H3 model: `models/forecast_h3.onnx`, SHA-256
  `eb76018892f8a91757836327e3165bfe0533f6603ae53d73a26a42050a837b1f`;
- inference: `inference.py`, SHA-256
  `814a8b9d6c08efbe99b7fed33b475519be988b456ace9ad9657ea3498b8a789d`;
- feature contract SHA-256:
  `98bab5bd95310db04f8d5024faf150a0295e9af490ecbd7293cf43ca4ec17f4e`.

External scaler không phải runtime dependency: frozen `inference.py` truyền
physical-unit inputs trực tiếp vào ONNX và không load hoặc fit scaler ngoài.

Frozen post-processing:

- `air_humidity_end = clip(raw, 0, 100)`;
- `light_lux_end = max(raw, 0)`;
- ba target còn lại không clip.

Primary metrics dùng output sau đúng post-processing trên. Raw predictions vẫn
có thể lưu để audit nhưng không thay primary result.

## 4. Prediction contract

Lookback: 24 giờ.

Horizons: +1 giờ và +3 giờ.

State history `[24,5]`, theo thứ tự:

1. `air_temperature_start`;
2. `air_humidity_start`;
3. `soil_temperature_start`;
4. `soil_moisture_start`;
5. `light_lux_start`.

Assigned actions:

1. `assigned_pump_duty_fraction`;
2. `assigned_fan_duty_fraction`;
3. `assigned_grow_light_duty_fraction`.

H1 action shape `[1,3]`; H3 action shape `[3,3]`. Duty fractions phải finite và
thuộc `[0,1]`.

Target order:

1. `air_temperature_end`;
2. `air_humidity_end`;
3. `soil_temperature_end`;
4. `soil_moisture_end`;
5. `light_lux_end`.

Không tạo sample xuyên `run_id`, scenario hoặc trajectory boundary. Chỉ sample
có đủ 24 giờ causal history, đủ assigned action plan đến horizon và scored
target hợp lệ mới vào metric.

## 5. TEST membership và calendar

Held-out scenarios:

- `pa1_full_000_baseline`;
- `pa1_full_001`;
- `pa1_v2_replacement_003`;
- `pa1_v2_replacement_008`.

Temporal domain là toàn năm 2025 theo timestamp naive canonical. Mỗi scenario có
12 contexts, score start ngày 22 lúc 00:00 mỗi tháng như
`FINAL_TEST_DESIGN_MANIFEST.json`. Tổng predeclared contexts là 48.

Mỗi context giữ lifecycle 504/432/72/48 giờ. Không dùng 2024 hoặc 2026.

## 6. Dataset-generation contract

Reuse scientific semantics từ:

- `targeted_intervention_full_b3.py`;
- `targeted_intervention_generation_v2.py`;
- `targeted_intervention_fan_b2.py`;
- `physics/simulator.py`;
- `action_conditioned_data_contract_v2.py`.

Mỗi successful context có một shared control và sáu intervention runs, tạo sáu
matched pairs. Controller plan phải được trace rồi exact-replay; fan timing dùng
`fan_control_plan_maximin_v2.0`. Không map trực tiếp binary actuator state sang
assigned duty.

Expected maximum nếu 48/48 contexts thành công:

- 336 runs;
- 288 pairs;
- 40.320 persisted rows;
- 16.128 scored rows.

Đây là maximum pre-generation, không phải acceptance target bắt buộc.

## 7. Context failure rule

Không substitute hoặc dịch bất kỳ score start nào. Mọi context không qua
authoritative generation/contract/pair validation được ghi
`DESIGN_CONTEXT_GENERATION_FAILURE` với scenario, score start, stage và reason.

Final report phải ghi:

- predeclared contexts = 48;
- successful contexts;
- failed contexts;
- failure rate;
- actual runs/pairs/persisted/scored rows.

Metrics chỉ dùng valid samples đã tạo thành công. Không thay design nếu failure
rate cao.

## 8. Primary metrics đã khóa

Tính riêng cho từng target × horizon:

- `count`;
- MAE;
- R²;
- nMAE.

Định nghĩa:

`MAE = mean(abs(y_true - y_pred))`.

`R² = 1 - sum((y_true-y_pred)^2) / sum((y_true-mean(y_true))^2)`.

Benchmark artifact authoritative dùng cột `nMAE_by_val_std`. Để giữ cùng metric
semantics, FINAL TEST khóa:

`nMAE = MAE / population_std(y_true_evaluation_cohort, ddof=0)`.

Đây là normalization chỉ để tính metric sau disclosure, không phải scaler/model
preprocessing và không được feed ngược vào inference. Denominator được tính
riêng theo target và horizon trên exact valid FINAL TEST cohort.

Nếu target variance bằng 0, R² và nMAE của target đó được ghi `NOT_DEFINED` kèm
warning; không thay denominator. Macro nMAE chỉ được công bố khi cả năm target
đều defined, và là arithmetic mean không trọng số của năm target nMAE.

Summary bắt buộc:

- macro nMAE H1;
- macro nMAE H3.

Không thêm hoặc bỏ primary metric sau disclosure. Action-effect metrics không
thuộc primary protocol này và không được bổ sung sau khi xem TEST.

## 9. Validation reference đã khóa

Từ frozen V2.1 finalization evidence, sau physical post-processing:

- H1 macro nMAE: `0.09209`;
- H3 macro nMAE: `0.15759`.

Raw benchmark mean macro R² qua hai horizons: `0.95472`.

Không tự dựng horizon-specific postprocessed validation macro R² vì artifact
lịch sử không cung cấp giá trị đó. So sánh FINAL TEST với VALIDATION phải ghi rõ
khác biệt raw/postprocessed nếu dùng R².

## 10. Cấm thay đổi sau disclosure

Không được:

- retrain hoặc fine-tune;
- retune hyperparameter/threshold;
- model reselection;
- fit scaler trên TEST;
- thay feature order, lookback hoặc horizon;
- thay physical post-processing;
- đổi scenario, score start hoặc failed context;
- đổi controller/fan schedule theo outcome;
- xóa sample xấu để cải thiện metric.

Chỉ bug kỹ thuật tồn tại độc lập với performance mới được sửa; phải ghi audit
trail và rerun toàn bộ affected checks mà không thay scientific protocol.

## 11. Disclosure gate

Chỉ được load held-out/2025 và chạy TEST generation sau khi Git commit chứa đủ:

- `FINAL_TEST_DESIGN_AMENDMENT.md`;
- `FINAL_TEST_DESIGN_MANIFEST.json`;
- `FINAL_TEST_PROTOCOL.md`.

Commit đó là scientific freeze point. Trước commit, mọi TEST access tiếp tục bị
cấm.
