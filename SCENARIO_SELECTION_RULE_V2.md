# Quy tắc lựa chọn scenario độc lập V2

```text
INDEPENDENT_RULE_VERSION = scenario_selection_rule_v2.0
STATUS = PREDECLARED_AND_LOCKED_BEFORE_SELECTION
K = 8
```

Tài liệu này được viết sau khi kiểm toán lịch sử hoàn tất nhưng trước khi chạy
selector độc lập hoặc xem danh sách ID mà selector tạo. Sau khi khóa bằng Git,
không được đổi parameter, bounds, normalization, distance, điểm đầu, tie-break,
`K` hoặc split metric để làm kết quả giống current 8.

## 1. Phạm vi và dữ liệu được phép

Candidate universe là mọi record thuộc 20 development IDs đã khóa trong
`artifacts/actuator_identifiability_audit/actuator_audit_manifest.json` và có
record tương ứng trong final approved manifest
`final_approved_parameter_sets_v2.csv`.

Được phép dùng đúng các trường:

```text
parameter_set_id                 # chỉ để định danh và tie-break
C_d
eta_s
C_s_J_K
irrigation_flow_L_h
ET_scale
```

Không được đọc hoặc nhận vào selector các trường RH, trajectory temperature,
soil state, physics PASS/FAIL, seasonal preflight, intervention response,
support, overlap, target, model metric, run ID, filename hoặc hash.

Held-out IDs chỉ được đọc từ audit manifest để chứng minh disjointness. Không
resolve held-out path, không load held-out CSV, không dùng 2025.

## 2. Kiểm tra candidate universe

Trước selection, fail closed nếu:

- một development ID thiếu khỏi approved manifest;
- một ID bị lặp;
- hai development records có cùng vector năm tham số;
- giá trị không finite;
- giá trị nằm ngoài bounds ở mục 3;
- candidate giao với held-out;
- candidate count không bằng 20.

Không có filter theo simulator outcome. Các cột outcome có thể tồn tại trong
source manifest nhưng loader phải project ngay về sáu trường được phép và
selector API phải từ chối mapping chứa forbidden fields.

## 3. Parameter space và normalization

Năm trục liên tục này là các uncertainty axes đã được tuyên bố trước trong
`joint_parameter_space.yaml`. Dùng bounds vật lý được phê duyệt ở đó, không
dùng min/max của current 8, development 20 hoặc seasonal-pass 17:

| Cột manifest | Lower | Upper | Nguồn vật lý |
|---|---:|---:|---|
| `C_d` | 0,20 | 0,65 | passive ventilation discharge coefficient |
| `eta_s` | 0,10 | 0,20 | soil solar coupling |
| `C_s_J_K` | 60.000 | 90.000 | effective soil heat capacity |
| `irrigation_flow_L_h` | 5,0 | 15,0 | effective irrigation flow |
| `ET_scale` | 1,0 | 1,3 | coupled ET coefficient scale |

Mỗi tọa độ được chuẩn hóa:

```text
x_norm = (x - lower_bound) / (upper_bound - lower_bound)
```

Không có categorical axis. Mọi trục có trọng số 1; không thêm trọng số tùy ý.

## 4. Khoảng cách

Khoảng cách mặc định là Euclidean trong năm tọa độ đã chuẩn hóa:

```text
d(x, y) = sqrt(sum_j((x_j - y_j)^2))
```

Selector có thể so sánh squared distance để tránh phép căn vì thứ tự không
đổi; artifact coverage phải báo Euclidean distance.

## 5. Điểm đầu

Tâm của không gian bounds chuẩn hóa là vector cố định:

```text
c = (0.5, 0.5, 0.5, 0.5, 0.5)
```

Chọn development scenario có Euclidean distance tới `c` nhỏ nhất. Nếu hòa,
chọn `parameter_set_id` tăng dần theo thứ tự từ điển. Không dùng centroid hoặc
min/max thực nghiệm của candidates.

## 6. Lặp farthest-point/maximin

Cho tập đã chọn `S`. Với mỗi candidate chưa chọn `x`, tính:

```text
m(x) = min(d(x, s) for s in S)
```

Chọn `x` có `m(x)` lớn nhất. Nếu hòa, chọn `parameter_set_id` tăng dần. Lặp đến
khi đủ đúng `K=8`. Không được thay điểm đầu, distance hoặc tie-break sau khi xem
selected IDs.

## 7. So sánh exact với current membership

Current membership được đọc từ persisted full summary. So sánh theo set sau
khi kiểm tra mỗi bên có đúng tám ID duy nhất:

```text
exact_membership_match = set(independent_8) == set(current_8)
```

Không có tiêu chí “7/8 đủ gần”. Không exact thì
`CURRENT_SCENARIO_SET_INDEPENDENTLY_REQUALIFIED = false` và
`SCENARIO_RESELECTION_REQUIRED = true`.

## 8. Coverage metrics

Tính riêng cho current 8 và independent 8, chỉ bằng normalized parameter
vectors:

1. minimum và median của 28 pairwise Euclidean distances trong selected set;
2. với từng development candidate, khoảng cách đến selected scenario gần nhất;
3. coverage radius = maximum của 20 nearest-selected distances;
4. mean và median nearest-selected distance;
5. mỗi parameter: selected physical min/max, normalized min/max và normalized
   span.

Mọi metric phải finite. Candidate thuộc selected set có nearest distance 0.

## 9. Audit current TRAIN/VALIDATION split

Quy tắc độc lập tái dựng split hiện tại, nếu membership exact, là:

```text
TRAIN      = first 4 IDs in independent selection order
VALIDATION = last 4 IDs in independent selection order
```

So sánh theo set với current persisted split. Current split chỉ được coi là tái
xác nhận độc lập nếu membership exact và cả hai set 4/4 match chính xác. Quy tắc
này chỉ dùng thứ tự parameter-space selector và không đọc weather/RH/physics.

## 10. Fallback split proposal nếu cần

Nếu membership không exact hoặc current split không match, tạo proposal 4/4
cho independent 8 bằng cách xét mọi partition không nhãn trùng nhau. Để loại
đối xứng TRAIN/VALIDATION, chỉ xét partition có ID nhỏ nhất của independent 8
thuộc TRAIN.

Với subset bốn ID `P`, định nghĩa:

```text
R(P) = max over 20 development candidates [ min distance(candidate, P) ]
Dmin(P) = minimum pairwise distance inside P
```

Chọn partition theo tuple ưu tiên đã khóa:

1. minimize `max(R(TRAIN), R(VALIDATION))`;
2. minimize `abs(R(TRAIN) - R(VALIDATION))`;
3. maximize `min(Dmin(TRAIN), Dmin(VALIDATION))`;
4. tie-break theo tuple sorted TRAIN IDs tăng dần.

Metric này yêu cầu mỗi split tự phủ candidate universe tốt, đồng thời cân bằng
hai coverage radii. Nó không dùng weather hoặc downstream outcome. Candidate
split chỉ là proposal; 07C-A không sửa active config hoặc dataset.

## 11. Readiness semantics

- Historical selection bias vẫn `HIGH` bất kể selector mới match hay không.
- Nếu exact membership và split match: blocker current scenario membership có
  thể resolved, nhưng dataset chỉ `MORE_TARGETED_DATA_REQUIRED` vì fan 85/96.
- Nếu membership hoặc split không match: dataset giữ `REVIEW_REQUIRED` và tạo
  candidate manifest proposal.
- Không trường hợp nào trong 07C-A trở thành
  `READY_FOR_ACTION_CONDITIONED_MODELING`; ready release luôn NO.

## 12. Bất biến thực thi

Audit implementation phải ghi:

```text
heldout_loaded = false
year_2025_used = false
simulation_executed = false
dataset_generated = false
fan_support_blocker_untouched = true
```

Nó cũng phải chứng minh SHA-256 của active `targeted_intervention_v2.yaml`,
current full scientific manifests/support artifact và immutable Canonical/V1/M07
history không đổi.
