# Data Pipeline Open Questions

Mỗi câu hỏi dưới đây là UNKNOWN hoặc chưa được repository hiện tại chứng minh đủ. Đây là checklist cho nhóm nghiên cứu; không nên tự điền câu trả lời vào báo cáo nếu chưa có evidence mới.

## 1. Physical and Scientific Basis

1. Các prior `effective_thermal_capacity_j_k`, air solar absorption, root-zone heat capacity/base loss và crop effective area được hiệu chuẩn từ đo PA1 nào, hay chỉ chọn heuristic?
2. Năm trục parameter universe và range LHS được chọn từ nghiên cứu/hardware tolerance cụ thể nào?
3. Tại sao tám scenario hiện hành là đủ để đại diện cho declared PA1 simulator domain, ngoài coverage rule nội bộ?
4. Hệ số ET radiation/VPD và `ET_scale` đã được đối chiếu với mass-loss/lysimeter data chưa?
5. Pump effective delivery theo duty có tuyến tính trong hardware thật không? Dead-time, priming, back-pressure và emitter variation là bao nhiêu?
6. Fan effective flow factor trong enclosure thật là bao nhiêu, và fan duty 0.5 được thực thi bằng PWM/cycle như thế nào?
7. Grow-light radiant fraction, heat fraction và canopy lux gain có sensor calibration nào?
8. Constant direct/diffuse luminous efficacy có phù hợp với spectrum/cover của PA1 không?
9. Root-zone `theta` m³/m³ sẽ được map sang phần trăm của ES-SM-TH-01 như thế nào?
10. Condensation được đo/định nghĩa như thế nào; closure sau RK4 có đủ cho heat/moisture coupling không?
11. Base temperature 27°C và soil solar coupling có physical interpretation/measurement nào?
12. Tại sao chọn RH saturation guard 5%; threshold có được predeclare độc lập với outcome không?

## 2. Real Data and External Validation

1. Khi nào có Raspberry Pi/sensor deployment và calibration protocol?
2. Có raw sensor log nào ở ngoài repository chưa được index không?
3. Sensor sampling interval, timestamp synchronization, timezone/DST policy và clock drift sẽ là gì?
4. Sensor accuracy, bias, drift, missingness, quantization và failure modes sẽ được mô hình hóa/đo thế nào?
5. Có kế hoạch paired actuator experiments trên greenhouse thật để validate sign/magnitude không?
6. Tiêu chí domain shift nào quyết định synthetic pretraining còn dùng được?
7. Final claim sẽ là forecasting trong synthetic domain, transfer learning, hay control trên hardware thật?

## 3. Final Dataset and Versioning

1. `TARGETED_INTERVENTION_DATASET_V2` có chính thức được nhóm coi là dataset duy nhất cho kết quả báo cáo cuối không?
2. Legacy `nha_trang_weather_full_2018_2025.csv` 17 cột được sinh bởi script nào? Script không được tìm thấy trong current tree.
3. Hai raw weather versions 17 cột và 13 cột nên có deprecation/version policy nào?
4. Các canonical 24 full-horizon trajectories còn là corpus chính cho passive forecasting hay chỉ historical artifact?
5. Khi V2 model hoàn tất, release dataset có giữ nguyên 1.0.0 và model có version riêng không?
6. Stored B7 report `RELEASED` và validator không truyền test counts `VALIDATED_PENDING_TEST_EVIDENCE` nên được trình bày theo policy nào trong CI?
7. Untracked `CURRENT_DATASET_READINESS_AUDIT.md` phản ánh pre-V2 state; có nên được version/deprecate rõ để tránh mâu thuẫn với B7 release?

## 4. V2 Supervised Window Contract

1. Exact V2 tensor layout là gì: `X_hist`, `U_future` tách riêng hay concatenated?
2. Historical action history sẽ dùng assigned action hay realized exposure của completed intervals?
3. Exact stride là 1 giờ hay khác?
4. Một common anchor set cho +1/+3 hay mỗi horizon có số sample riêng?
5. Với 48 scored transitions/run, anchors cuối run cho +3h được drop thế nào?
6. `training_target_eligible` áp dụng cho origin, +1 target, +3 target hay tất cả?
7. Lead-in rows có được làm target hay chỉ history? Manifest nói history, nhưng window code chưa tồn tại.
8. Exact window/sample count theo TRAIN và VALIDATION là bao nhiêu?
9. Scaler nào được dùng; fit trên raw unique rows hay repeated windows?
10. Actions có passthrough `[0,1]` hay transform?
11. RH warning rows được giữ, weighted, stratified hay chỉ reported? Release giữ chúng nhưng model policy chưa có.
12. Có cần mask/weight target theo physical units hoặc variance không?
13. Window builder sẽ assert không cross `run_id`, pair, split và persisted end như thế nào?

## 5. Model and Evaluation Contract

1. Milestone 08 sẽ dùng LSTM V2, GRU, Transformer hay baseline nào là primary?
2. Architecture/hyperparameters có được predeclare trước xem validation result không?
3. Loss là equal-weight scaled MSE hay target/horizon-weighted loss?
4. Checkpoint selection metric cụ thể là gì?
5. Inference pipeline/scaler serialization/version contract là gì?
6. Final held-out scenarios/năm 2025 sẽ mở khi nào và có combined test không?
7. Shared-control structure cần cluster-aware confidence interval/effective sample size thế nào?
8. Paired-delta metric nào là primary evidence cho action-conditioning?
9. V1 blocking light issue sẽ có regression test nào trong V2 window builder/model?
10. Persistence/seasonal persistence baseline nào sẽ là comparator chính?
11. Direct +1/+3 prediction hay recursive rollout sẽ là production strategy?
12. Model output có clipping không? Nếu có, clipping xảy ra trước/sau inverse scaling và được đánh giá thế nào?

## 6. Reproducibility and Environment

1. Python/package versions đầy đủ của B2/B3/B6 là gì?
2. Có thể thêm lockfile/container và machine-readable execution DAG mà không thay artifacts không?
3. Exact command transcript từ raw weather đến parameter universe, B2, B3, B6, B7 nằm ở đâu?
4. Open-Meteo historical revision có được snapshot/cache hoặc license/provenance record đầy đủ không?
5. Nếu redownload hash khác, policy là dùng frozen raw, update dataset version hay fail?
6. B3 one-shot/refuse-overwrite sẽ được tái hiện trong isolated output root bằng cách nào?
7. CPU/OS floating-point differences có được chấp nhận bằng tolerance hay yêu cầu byte-identical hashes?
8. `physics.zip` untracked/current file có vai trò provenance chính thức nào không?

## 7. Methodological Decision Checklist

- [ ] Chốt current/final dataset identity cho từng experiment.
- [ ] Chốt V2 window/tensor/scaler contract bằng code + tests.
- [ ] Predeclare model/hyperparameter/metric protocol.
- [ ] Chốt RH limited-fidelity treatment.
- [ ] Chốt held-out opening rule.
- [ ] Thiết kế cluster/pair-aware statistical reporting.
- [ ] Lập hardware calibration plan cho pump/fan/light/soil probe.
- [ ] Thu real greenhouse validation data.
- [ ] Khóa environment/dependency versions.
- [ ] Version/deprecate tài liệu/dataset legacy rõ ràng.
