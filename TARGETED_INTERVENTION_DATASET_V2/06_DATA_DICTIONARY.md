# Từ điển dữ liệu Targeted Intervention Dataset V2

Mỗi cột có đúng một feature role. `Model feature = YES` chỉ xuất hiện
trong explicit whitelist của baseline Action-Conditioned LSTM V2.

| Exact name | Dtype | Unit | Role | Source | Temporal boundary | Model feature? | Target? | Future-known at forecast origin? | Scoring-only? | Limited-fidelity metadata? | Nullable? | Description |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `timestamp_start` | `string` | `Asia_Ho_Chi_Minh_local_wall_clock` | `PRIMARY_KEY` | `FROZEN_B3_TRANSITION` | `TRANSITION_START_t` | NO | NO | YES | NO | NO | NO | Thời điểm bắt đầu transition theo giờ địa phương. |
| `timestamp_end` | `string` | `Asia_Ho_Chi_Minh_local_wall_clock` | `PROVENANCE_METADATA` | `FROZEN_B3_TRANSITION` | `TRANSITION_END_t_plus_1h` | NO | NO | YES | NO | NO | NO | Thời điểm boundary kế tiếp, đúng một giờ sau timestamp_start. |
| `air_temperature_start` | `float64` | `degC` | `STATE_START` | `FROZEN_B3_TRANSITION` | `PRE_COMMAND_STATE_S_t_minus` | YES | NO | YES | NO | NO | NO | Nhiệt độ không khí ngay trước command tại t. |
| `air_humidity_start` | `float64` | `percent_RH` | `STATE_START` | `FROZEN_B3_TRANSITION` | `PRE_COMMAND_STATE_S_t_minus` | YES | NO | YES | NO | NO | NO | Độ ẩm tương đối không khí ngay trước command tại t. |
| `soil_temperature_start` | `float64` | `degC` | `STATE_START` | `FROZEN_B3_TRANSITION` | `PRE_COMMAND_STATE_S_t_minus` | YES | NO | YES | NO | NO | NO | Nhiệt độ vùng rễ ngay trước command tại t. |
| `soil_moisture_start` | `float64` | `m3_m3` | `STATE_START` | `FROZEN_B3_TRANSITION` | `PRE_COMMAND_STATE_S_t_minus` | YES | NO | YES | NO | NO | NO | Độ ẩm thể tích đất ngay trước command tại t. |
| `light_lux_start` | `float64` | `lux` | `STATE_START` | `FROZEN_B3_TRANSITION` | `PRE_COMMAND_STATE_S_t_minus` | YES | NO | YES | NO | NO | NO | Độ rọi ngay trước command tại t. |
| `assigned_pump_duty_fraction` | `float64` | `fraction_0_1` | `ASSIGNED_ACTION` | `FROZEN_B3_TRANSITION` | `ASSIGNED_AT_t_FOR_INTERVAL_t_to_t_plus_1h` | YES | NO | YES | NO | NO | NO | Duty plan exogenous được gán và biết tại đầu interval. |
| `assigned_fan_duty_fraction` | `float64` | `fraction_0_1` | `ASSIGNED_ACTION` | `FROZEN_B3_TRANSITION` | `ASSIGNED_AT_t_FOR_INTERVAL_t_to_t_plus_1h` | YES | NO | YES | NO | NO | NO | Duty plan exogenous được gán và biết tại đầu interval. |
| `assigned_grow_light_duty_fraction` | `float64` | `fraction_0_1` | `ASSIGNED_ACTION` | `FROZEN_B3_TRANSITION` | `ASSIGNED_AT_t_FOR_INTERVAL_t_to_t_plus_1h` | YES | NO | YES | NO | NO | NO | Duty plan exogenous được gán và biết tại đầu interval. |
| `pump_on_seconds` | `float64` | `s` | `HISTORICAL_EXPOSURE_AUDIT` | `FROZEN_B3_TRANSITION` | `REALIZED_OVER_INTERVAL_t_to_t_plus_1h` | NO | NO | NO | NO | NO | NO | Exposure thực hiện trong interval; chỉ history/audit. |
| `fan_on_seconds` | `float64` | `s` | `HISTORICAL_EXPOSURE_AUDIT` | `FROZEN_B3_TRANSITION` | `REALIZED_OVER_INTERVAL_t_to_t_plus_1h` | NO | NO | NO | NO | NO | NO | Exposure thực hiện trong interval; chỉ history/audit. |
| `grow_light_on_seconds` | `float64` | `s` | `HISTORICAL_EXPOSURE_AUDIT` | `FROZEN_B3_TRANSITION` | `REALIZED_OVER_INTERVAL_t_to_t_plus_1h` | NO | NO | NO | NO | NO | NO | Exposure thực hiện trong interval; chỉ history/audit. |
| `pump_duty_fraction` | `float64` | `fraction_0_1` | `HISTORICAL_EXPOSURE_AUDIT` | `FROZEN_B3_TRANSITION` | `REALIZED_OVER_INTERVAL_t_to_t_plus_1h` | NO | NO | NO | NO | NO | NO | Duty thực hiện trong interval; không phải future-known action. |
| `fan_duty_fraction` | `float64` | `fraction_0_1` | `HISTORICAL_EXPOSURE_AUDIT` | `FROZEN_B3_TRANSITION` | `REALIZED_OVER_INTERVAL_t_to_t_plus_1h` | NO | NO | NO | NO | NO | NO | Duty thực hiện trong interval; không phải future-known action. |
| `grow_light_duty_fraction` | `float64` | `fraction_0_1` | `HISTORICAL_EXPOSURE_AUDIT` | `FROZEN_B3_TRANSITION` | `REALIZED_OVER_INTERVAL_t_to_t_plus_1h` | NO | NO | NO | NO | NO | NO | Duty thực hiện trong interval; không phải future-known action. |
| `air_temperature_end` | `float64` | `degC` | `STATE_END_TARGET` | `FROZEN_B3_TRANSITION` | `NEXT_PRE_COMMAND_STATE_S_t_plus_1_minus` | NO | YES | NO | NO | NO | NO | Nhiệt độ không khí ở next pre-command boundary. |
| `air_humidity_end` | `float64` | `percent_RH` | `STATE_END_TARGET` | `FROZEN_B3_TRANSITION` | `NEXT_PRE_COMMAND_STATE_S_t_plus_1_minus` | NO | YES | NO | NO | NO | NO | Độ ẩm tương đối không khí ở next pre-command boundary. |
| `soil_temperature_end` | `float64` | `degC` | `STATE_END_TARGET` | `FROZEN_B3_TRANSITION` | `NEXT_PRE_COMMAND_STATE_S_t_plus_1_minus` | NO | YES | NO | NO | NO | NO | Nhiệt độ vùng rễ ở next pre-command boundary. |
| `soil_moisture_end` | `float64` | `m3_m3` | `STATE_END_TARGET` | `FROZEN_B3_TRANSITION` | `NEXT_PRE_COMMAND_STATE_S_t_plus_1_minus` | NO | YES | NO | NO | NO | NO | Độ ẩm thể tích đất ở next pre-command boundary. |
| `light_lux_end` | `float64` | `lux` | `STATE_END_TARGET` | `FROZEN_B3_TRANSITION` | `NEXT_PRE_COMMAND_STATE_S_t_plus_1_minus` | NO | YES | NO | NO | NO | NO | Độ rọi ở next pre-command boundary. |
| `light_lux_interval_mean` | `float64` | `lux` | `AUDIT_ONLY` | `FROZEN_B3_TRANSITION` | `REALIZED_OVER_INTERVAL_t_to_t_plus_1h` | NO | NO | NO | NO | NO | NO | Độ rọi trung bình interval, chỉ dùng audit. |
| `run_id` | `string` | `none` | `PRIMARY_KEY` | `FROZEN_B3_TRANSITION` | `ROW_LEVEL_PROVENANCE` | NO | NO | YES | NO | NO | NO | Metadata định danh, provenance hoặc thiết kế thí nghiệm. |
| `scenario_id` | `string` | `none` | `PROVENANCE_METADATA` | `FROZEN_B3_TRANSITION` | `ROW_LEVEL_PROVENANCE` | NO | NO | YES | NO | NO | NO | Metadata định danh, provenance hoặc thiết kế thí nghiệm. |
| `parameter_set_id` | `string` | `none` | `PROVENANCE_METADATA` | `FROZEN_B3_TRANSITION` | `ROW_LEVEL_PROVENANCE` | NO | NO | YES | NO | NO | NO | Metadata định danh, provenance hoặc thiết kế thí nghiệm. |
| `window_id` | `string` | `none` | `PROVENANCE_METADATA` | `FROZEN_B3_TRANSITION` | `ROW_LEVEL_PROVENANCE` | NO | NO | YES | NO | NO | NO | Metadata định danh, provenance hoặc thiết kế thí nghiệm. |
| `pair_id` | `string` | `none` | `PROVENANCE_METADATA` | `FROZEN_B3_TRANSITION` | `ROW_LEVEL_PROVENANCE` | NO | NO | YES | NO | NO | NO | Metadata định danh, provenance hoặc thiết kế thí nghiệm. |
| `control_run_id` | `string` | `none` | `PROVENANCE_METADATA` | `FROZEN_B3_TRANSITION` | `ROW_LEVEL_PROVENANCE` | NO | NO | YES | NO | NO | NO | Metadata định danh, provenance hoặc thiết kế thí nghiệm. |
| `intervention_run_id` | `string` | `none` | `PROVENANCE_METADATA` | `FROZEN_B3_TRANSITION` | `ROW_LEVEL_PROVENANCE` | NO | NO | YES | NO | NO | NO | Metadata định danh, provenance hoặc thiết kế thí nghiệm. |
| `schedule_id` | `string` | `none` | `PROVENANCE_METADATA` | `FROZEN_B3_TRANSITION` | `ROW_LEVEL_PROVENANCE` | NO | NO | YES | NO | NO | NO | Metadata định danh, provenance hoặc thiết kế thí nghiệm. |
| `declared_intervention` | `string` | `none` | `PROVENANCE_METADATA` | `FROZEN_B3_TRANSITION` | `ROW_LEVEL_PROVENANCE` | NO | NO | YES | NO | NO | NO | Metadata định danh, provenance hoặc thiết kế thí nghiệm. |
| `pair_role` | `string` | `none` | `PROVENANCE_METADATA` | `FROZEN_B3_TRANSITION` | `ROW_LEVEL_PROVENANCE` | NO | NO | YES | NO | NO | NO | Metadata định danh, provenance hoặc thiết kế thí nghiệm. |
| `split` | `string` | `none` | `SPLIT_METADATA` | `FROZEN_B3_TRANSITION` | `ROW_LEVEL_PROVENANCE` | NO | NO | YES | NO | NO | NO | Metadata định danh, provenance hoặc thiết kế thí nghiệm. |
| `time_stratum` | `string` | `none` | `PROVENANCE_METADATA` | `FROZEN_B3_TRANSITION` | `ROW_LEVEL_PROVENANCE` | NO | NO | YES | NO | NO | NO | Metadata định danh, provenance hoặc thiết kế thí nghiệm. |
| `is_scored` | `int8` | `boolean_indicator` | `SCORING_METADATA` | `FROZEN_B3_TRANSITION` | `ROW_LEVEL_SCORING_OR_AUDIT` | NO | NO | YES | YES | NO | NO | 1 cho scored target; 0 cho lead-in history hợp lệ. |
| `source_type` | `string` | `none` | `PROVENANCE_METADATA` | `FROZEN_B3_TRANSITION` | `ROW_LEVEL_PROVENANCE` | NO | NO | YES | NO | NO | NO | Metadata định danh, provenance hoặc thiết kế thí nghiệm. |
| `assigned_plan_known_at_start` | `int8` | `boolean_indicator` | `PROVENANCE_METADATA` | `FROZEN_B3_TRANSITION` | `ROW_LEVEL_PROVENANCE` | NO | NO | YES | NO | NO | NO | Xác nhận assigned plan đã biết trước interval. |
| `override_reason` | `string` | `none` | `PROVENANCE_METADATA` | `FROZEN_B3_TRANSITION` | `ROW_LEVEL_PROVENANCE` | NO | NO | YES | NO | NO | NO | Metadata định danh, provenance hoặc thiết kế thí nghiệm. |
| `simulator_sha256` | `string` | `none` | `PROVENANCE_METADATA` | `FROZEN_B3_TRANSITION` | `ROW_LEVEL_PROVENANCE` | NO | NO | YES | NO | NO | NO | Metadata định danh, provenance hoặc thiết kế thí nghiệm. |
| `configuration_hash` | `string` | `none` | `PROVENANCE_METADATA` | `FROZEN_B3_TRANSITION` | `ROW_LEVEL_PROVENANCE` | NO | NO | YES | NO | NO | NO | Metadata định danh, provenance hoặc thiết kế thí nghiệm. |
| `weather_hash` | `string` | `none` | `PROVENANCE_METADATA` | `FROZEN_B3_TRANSITION` | `ROW_LEVEL_PROVENANCE` | NO | NO | YES | NO | NO | NO | Metadata định danh, provenance hoặc thiết kế thí nghiệm. |
| `temporal_contract_version` | `string` | `none` | `PROVENANCE_METADATA` | `FROZEN_B3_TRANSITION` | `ROW_LEVEL_PROVENANCE` | NO | NO | YES | NO | NO | NO | Metadata định danh, provenance hoặc thiết kế thí nghiệm. |
| `observation_mode` | `string` | `none` | `PROVENANCE_METADATA` | `FROZEN_B3_TRANSITION` | `ROW_LEVEL_PROVENANCE` | NO | NO | YES | NO | NO | NO | Metadata định danh, provenance hoặc thiết kế thí nghiệm. |
| `rh_target_at_saturation_cap` | `bool` | `boolean_indicator` | `LIMITED_FIDELITY_METADATA` | `B6_ROW_FIDELITY_ANNOTATION` | `SCORING_ANNOTATION_OF_NEXT_STATE` | NO | NO | NO | NO | YES | NO | Scored RH target đạt canonical saturation cap. |
| `humidity_target_limited_fidelity` | `bool` | `percent_RH` | `LIMITED_FIDELITY_METADATA` | `B6_ROW_FIDELITY_ANNOTATION` | `SCORING_ANNOTATION_OF_NEXT_STATE` | NO | NO | NO | NO | YES | NO | Humidity target có fidelity hạn chế gần saturation. |
| `near_saturation_domain_warning` | `bool` | `boolean_indicator` | `LIMITED_FIDELITY_METADATA` | `B6_ROW_FIDELITY_ANNOTATION` | `SCORING_ANNOTATION_OF_NEXT_STATE` | NO | NO | NO | NO | YES | NO | Cảnh báo miền simulator gần saturation, không phải hard failure. |
| `hard_scientific_validity_pass` | `bool` | `boolean_indicator` | `AUDIT_ONLY` | `B6_ROW_FIDELITY_ANNOTATION` | `ROW_LEVEL_SCORING_OR_AUDIT` | NO | NO | NO | NO | NO | NO | Kết quả hard-validity B6 của parent run. |
| `required_pair_integrity_pass` | `bool` | `boolean_indicator` | `AUDIT_ONLY` | `B6_ROW_FIDELITY_ANNOTATION` | `ROW_LEVEL_SCORING_OR_AUDIT` | NO | NO | NO | NO | NO | NO | Mọi required matched pair của parent run đều PASS. |
| `training_target_eligible` | `bool` | `boolean_indicator` | `SCORING_METADATA` | `B6_ROW_FIDELITY_ANNOTATION` | `ROW_LEVEL_SCORING_OR_AUDIT` | NO | NO | NO | YES | NO | NO | Scored row đủ điều kiện target theo semantics B6. |
| `training_ineligibility_reason` | `string` | `none` | `SCORING_METADATA` | `B6_ROW_FIDELITY_ANNOTATION` | `ROW_LEVEL_SCORING_OR_AUDIT` | NO | NO | NO | YES | NO | NO | Lý do row không phải eligible target; lead-in là NOT_SCORED_HISTORY. |
| `default_model_feature` | `bool` | `boolean_indicator` | `AUDIT_ONLY` | `B6_ROW_FIDELITY_ANNOTATION` | `ROW_LEVEL_SCORING_OR_AUDIT` | NO | NO | NO | NO | NO | NO | Luôn false cho annotation B6. |

## Whitelist cho Milestone 08

- Historical state: `air_temperature_start`, `air_humidity_start`, `soil_temperature_start`, `soil_moisture_start`, `light_lux_start`.
- Assigned future action: `assigned_pump_duty_fraction`, `assigned_fan_duty_fraction`, `assigned_grow_light_duty_fraction`.
- Targets: `air_temperature_end`, `air_humidity_end`, `soil_temperature_end`, `soil_moisture_end`, `light_lux_end`.
- Warning/provenance/audit/realized exposure: không phải model feature mặc định.
