# Notebook 06 Concepts: Targeted Actuator Intervention Dataset V1

Tài liệu này ánh xạ 21 logical section của Notebook 06. Milestone tạo dữ liệu
can thiệp tổng hợp có đối chứng và thiết kế biểu diễn actuator; không train model
và không tuyên bố quan hệ nhân quả ngoài simulator.

## Cell 00 - Milestone Scope

Khóa phạm vi ở pilot-first bounded targeted generation. Các cờ model training,
final test, LLM và MPC đều `False`; pilot readiness và final dataset readiness
là hai khái niệm riêng.

## Cell 01 - Notebook 05 FULL Evidence Gate

Đối chiếu executed Notebook 05 với full persisted artifacts trước khi tiếp tục.
Notebook 05 phải là FULL, artifacts phải nhất quán, và historical readiness vẫn
là `TARGETED_DATA_REQUIRED` do grow light thiếu intervention support.

## Cell 02 - Configuration And Reproducibility

Đọc hai config tập trung: pilot nhỏ để kiểm chứng pipeline và final targeted set
có gate định lượng khai báo trước. Cả hai khóa seed, timestep, windows, warm-up,
episode và readiness heuristics; không có randomness ẩn.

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

Chọn deterministic sáu config từ đúng 20 development scenarios: một config gần
tâm rồi maximin tuần tự để phủ không gian parameter. Pilot dùng hai config đầu.
Không resolve hay load bốn held-out CSV.

## Cell 09 - TRAIN And VALIDATION Windows

Final targeted set dùng ba TRAIN windows: dry-VPD 2019, transition-mixed 2019 và
humid-stress 2022; ba VALIDATION windows: hot-solar, June-reference và
humid-stress 2024. Mỗi đoạn có một ngày lead-in và ba ngày scored. Không dùng
2025. Pilot vẫn chỉ dùng hai window mỗi split.

## Cell 10 - Paired Intervention Schedules

Mỗi parameter/window có control grow-light OFF. Pilot có một schedule
multistrata; final targeted set thêm một schedule bổ sung không trùng giờ để tăng
support theo state/time-of-day. Daytime episode là probe system-identification
ngắn, không phải khuyến nghị vận hành khi solar cao.

## Cell 11 - Bounded Pilot Execution

Chạy 2 scenario x 4 windows x 2 schedules. Hai member của pair dùng cùng config,
weather và canonical initial state; pump/fan giữ baseline controller. Grow-light
assignment là policy axis duy nhất được chủ động đổi. Kết quả này chỉ thiết lập
`PILOT_READINESS = PILOT_PASS`, chưa phải final targeted readiness.

## Cell 12 - Pilot Manifest

Manifest lưu 16 run, 8 pair, 1.152 scored rows, hashes, restrictions và candidate
future-action semantics. Pilot có 80 grow-light ON rows nhưng final readiness là
`MORE_TARGETED_DATA_REQUIRED` vì support còn hẹp ở hai scenario/bốn window.

## Cell 13 - Final Targeted Dataset Execution

Sau khi pilot PASS, chạy bounded expansion nhỏ nhất có ý nghĩa: 6 development
scenarios x 6 windows x 3 schedules, tổng 108 runs, 72 paired comparisons và
7.776 scored rows. Đây không phải full 20-scenario audit hay 24x8-year generation.

## Cell 14 - Per-Run And Paired Validation

Mỗi run phải có timestamp liên tục, finite state, bounded exposure/duty,
conservation và physics PASS. Trong pair, initial state, weather hash và parameter
hash phải giống nhau. Fan realized exposure có thể khác nội sinh vì grow-light
làm đổi state; đây không phải policy intervention thứ hai.

## Cell 15 - Grow-Light Usage And Transitions

Audit final set đo ON fraction cùng `00/01/10/11` counts riêng cho TRAIN và
VALIDATION. Support mới không thay thế historical result của Notebook 05.

## Cell 16 - Clean +1h/+3h Response Support

Transition event không vượt run/split boundary. Clean events yêu cầu các actuator
còn lại ổn định theo Notebook 05 semantics và tồn tại ở cả horizon 1, 3 giờ.

## Cell 17 - Natural-Light-Conditioned Overlap

Overlap dùng natural-light context bằng cách loại phần 5.000-lux grow-light đương
thời trước khi binning. Cách này tránh conditioning trực tiếp lên một hậu quả của
action. Hour-of-day chỉ là audit stratum. Overlap không chứng minh causal
positivity hay real-world identifiability.

## Cell 18 - Physical Response Sanity

Paired diagnostics kiểm tra grow-light ON tăng illuminance và report air, soil,
humidity response đúng theo simulator hiện có. Không sửa physics để ép mọi target
phải dịch chuyển.

## Cell 19 - Pilot Versus Final Readiness

Pilot đạt `PILOT_PASS` vì physics, pairing, schema và structural support hoạt động,
nhưng tự nó vẫn là `MORE_TARGETED_DATA_REQUIRED`. Final targeted set chỉ đạt
`READY_FOR_ACTION_CONDITIONED_MODELING` sau khi vượt gate khai báo trước về số
scenario/window/pair, ON rows, transitions, clean events và natural-light overlap
ở cả TRAIN/VALIDATION. Đây là gate cho milestone modeling kế tiếp, không phải
deployment hay causal threshold. Historical Notebook 05 readiness vẫn giữ nguyên.

## Cell 20 - Final Protocol Summary

Khóa lại canonical hashes và cờ embargo, đồng thời xuất cả `PILOT_READINESS` và
`FINAL_TARGETED_DATASET_READINESS`. Chỉ final readiness mới cho phép cân nhắc
action-conditioned LSTM ở milestone sau; Notebook 06 không train.
