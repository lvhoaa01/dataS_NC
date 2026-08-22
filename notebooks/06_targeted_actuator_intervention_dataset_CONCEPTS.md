# Notebook 06 Concepts: Targeted Actuator Intervention Dataset V1

Tài liệu này ánh xạ 21 logical section của Notebook 06. Milestone tạo dữ liệu
can thiệp tổng hợp có đối chứng và thiết kế biểu diễn actuator; không train model
và không tuyên bố quan hệ nhân quả ngoài simulator.

## Cell 00 - Milestone Scope

Khóa phạm vi ở bounded intervention pilot. Các cờ model training, final test,
LLM và MPC đều `False`.

## Cell 01 - Notebook 05 FULL Evidence Gate

Đối chiếu executed Notebook 05 với full persisted artifacts trước khi tiếp tục.
Notebook 05 phải là FULL, artifacts phải nhất quán, và historical readiness vẫn
là `TARGETED_DATA_REQUIRED` do grow light thiếu intervention support.

## Cell 02 - Configuration And Reproducibility

Đọc một config tập trung chứa seed, timestep, windows, warm-up, episode và
readiness heuristics. Không có randomness ẩn.

## Cell 03 - Canonical V2 Immutability Snapshot

Hash `full_dataset_index.csv` và hai V2 parameter manifests trước pilot để chứng
minh milestone mới không sửa artifact canonical.

## Cell 04 - Grow-Light Physics Trace

Controlled test `G_grow_light` xác nhận ON làm tăng E10 illuminance, E7 thermal
gain và air-temperature tendency. Grow-light còn đóng góp vào E4 crop radiation.

## Cell 05 - Actuator Temporal Semantics

Legacy state là command tại đầu giờ. Simulator đánh giá command mỗi internal
substep; exposure mới là số giây ON thực sự trong `[t,t+1h)`. Row `t` mang
forward interval exposure, không phải exposure của giờ trước.

## Cell 06 - Targeted Data Schema

Model-variable candidates gồm 5 sensor, 3 legacy boundary states, 3 ON-seconds
và 3 duty fractions. IDs, split, schedule và interval bounds là provenance,
không tự động trở thành model feature.

## Cell 07 - Candidate Future Action Representation

Với horizon `+1h/+3h`, candidate plan có shape `[B,3,3]`: ba hourly duty vectors
cho pump, fan và grow light. Đây là đề xuất cho milestone kế tiếp, không sửa hồi
tố contract 8-feature của Notebook 01-05.

## Cell 08 - Development Scenario Selection

Chọn deterministic một config gần tâm và một config tương phản xa nhất từ đúng
20 development scenarios. Không resolve hay load bốn held-out CSV.

## Cell 09 - TRAIN And VALIDATION Windows

TRAIN dùng các đoạn dry-VPD 2019 và humid-stress 2022; VALIDATION dùng hot-solar
và June-reference 2024. Mỗi đoạn có một ngày lead-in và ba ngày scored. Không
dùng 2025.

## Cell 10 - Paired Intervention Schedules

Mỗi parameter/window có control grow-light OFF và schedule deterministic gồm
episode early morning, daytime shoulder, evening/night và night. Daytime episode
là probe system-identification ngắn, không phải khuyến nghị vận hành khi solar cao.

## Cell 11 - Bounded Pilot Execution

Chạy 2 scenario x 4 windows x 2 schedules. Hai member của pair dùng cùng config,
weather và canonical initial state; pump/fan giữ baseline controller. Grow-light
assignment là policy axis duy nhất được chủ động đổi.

## Cell 12 - Pilot Manifest

Manifest lưu 16 run, 8 pair, 1.152 scored rows, hashes, restrictions và candidate
future-action semantics.

## Cell 13 - Per-Run Validation

Mỗi run phải có timestamp liên tục, finite state, binary legacy actions, bounded
exposure/duty, conservation PASS, controlled physics PASS và không state explosion.
Control còn phải tái lập đoạn canonical V2 trong tolerance.

## Cell 14 - Paired Validation

Initial state, weather hash và parameter hash phải giống nhau. Pump schedule phải
giống; fan realized exposure có thể khác nội sinh vì grow-light làm đổi state.
Điều này được report thay vì ngụy trang thành policy intervention thứ hai.

## Cell 15 - Grow-Light Usage And Transitions

Audit đo ON fraction cùng `00/01/10/11` counts riêng cho TRAIN và VALIDATION.
Support mới không thay thế historical result của Notebook 05.

## Cell 16 - Clean +1h/+3h Response Support

Transition event không vượt run/split boundary. Clean events yêu cầu các actuator
còn lại ổn định theo Notebook 05 semantics và tồn tại ở cả horizon 1, 3 giờ.

## Cell 17 - State-Conditioned Overlap

Overlap chỉ mô tả empirical support trên light/hour strata. Nó không chứng minh
causal positivity hay real-world identifiability.

## Cell 18 - Physical Response Sanity

Paired diagnostics kiểm tra grow-light ON tăng illuminance và report air, soil,
humidity response đúng theo simulator hiện có. Không sửa physics để ép mọi target
phải dịch chuyển.

## Cell 19 - Targeted Readiness

Readiness mới thuộc riêng targeted V1 và có thể là `READY_FOR_ACTION_CONDITIONED_MODELING`,
`PARTIAL`, `MORE_TARGETED_DATA_REQUIRED` hoặc `REVIEW_REQUIRED`. Historical
Notebook 05 readiness vẫn giữ nguyên.

## Cell 20 - Final Protocol Summary

Khóa lại canonical hashes và cờ embargo. Chỉ khi targeted readiness đạt READY thì
milestone sau mới được cân nhắc action-conditioned LSTM; Notebook 06 không train.
