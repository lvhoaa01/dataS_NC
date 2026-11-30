# Quy tắc Làm việc cho Workspace SmartGarden & GreenLight-Gym2 (`dataS_NC`)

## 1. Quy tắc Soạn thảo Báo cáo Học thuật

1. **Tuyệt đối không bịa nội dung, số liệu và trích dẫn:**
   - Mọi kiến thức lý thuyết, công thức toán học, số liệu đối chứng và trích dẫn khoa học bắt buộc phải lấy từ **nguồn chuẩn trên Internet hoặc tài liệu/bài báo khoa học có bình duyệt** (ví dụ: Katzin et al. 2020/2021 cho mô hình *GreenLight*; Vanthoor et al. 2011; hướng dẫn FAO-56 cho quan hệ tâm ẩm và bốc thoát hơi nước; tài liệu kỹ thuật Open-Meteo / ERA5-Seamless; chuẩn W3C cho OWL/SWRL/SPARQL; Hochreiter & Schmidhuber 1997 cho LSTM; Cho et al. 2014 cho GRU; Gu & Dao 2023 cho Mamba).
   - Mọi số liệu thống kê, chỉ số hiệu năng, sai số hoặc thông số mô phỏng trình bày trong báo cáo bắt buộc phải trích trực tiếp từ tệp kết quả (`artifacts/.../*.csv`, `*.json`) hoặc đầu ra thực nghiệm đã kiểm chứng trong workspace.
   - Tài liệu tham khảo phải được xác minh tồn tại thật (tác giả, năm, tiêu đề, tạp chí/hội nghị) và khai báo đầy đủ khi biên soạn báo cáo chính.

2. **Tính rõ ràng, đáng tin cậy và đầy đủ ý:**
   - Phong cách văn bản phải mạch lạc, chuẩn mực học thuật, dễ đọc, có lập luận logic chặt chẽ và **không lan man**.
   - **Trình bày đầy đủ ý, giải thích sâu và trọn vẹn** — tuyệt đối **không viết ngắn gọn, sơ sài hay liệt kê gạch đầu dòng cụt ngủn**. Mỗi khái niệm, phương trình vật lý, đặc trưng miền và bước quy trình đều cần diễn giải bản chất, vai trò và liên hệ trực tiếp với bài toán giám sát, dự báo và quyết định điều khiển thiết bị ngoại vi trong nhà kính.

3. **Ngôn ngữ thuần tiếng Việt — Không lạm dụng song ngữ:**
   - Viết hoàn toàn bằng tiếng Việt chuẩn học thuật, **tuyệt đối không lạm dụng kiểu viết song ngữ** (chèn tiếng Anh trong ngoặc đơn tràn lan).
   - Chỉ giữ nguyên tiếng Anh đối với thuật ngữ chuyên ngành bắt buộc hoặc tên riêng/ký hiệu chuẩn quốc tế chưa có từ tương đương tự nhiên (ví dụ: *GreenLight, Ontology, OWL, SWRL, SPARQL, LSTM, GRU, Mamba, VPD, PAR, Forward-Fill, StandardScaler, API, Dashboard, Parquet*).

---

## 2. Quy tắc Báo cáo Sau Mỗi Task (Bắt buộc)

- Sau mỗi lần hoàn thành một task hoặc một giai đoạn triển khai quan trọng, bắt buộc viết **báo cáo kết quả định dạng Markdown** lưu vào thư mục `docs/reports/` theo quy tắc đặt tên:
  `<YYYYMMDD-HHMM>_<slug-task>.md` (ví dụ: `20261130-1800_chuyen-doi-greenlight-va-xay-dung-dataset-moi.md`).
- Nội dung báo cáo bắt buộc gồm đầy đủ các phần:
  1. **Mục tiêu và phạm vi task:** Mô tả rõ bài toán giải quyết và nguồn dữ liệu/mô hình sử dụng.
  2. **Phương pháp và công cụ thực hiện:** Giải thích rõ cơ sở toán học/vật lý, luồng xử lý và các thành phần mã nguồn đã tạo hoặc chỉnh sửa.
  3. **Kết quả định lượng:** Bảng số liệu đối chiếu chính xác lấy trực tiếp từ các tệp thống kê trong `artifacts/`.
  4. **Minh họa trực quan bằng biểu đồ:** Ưu tiên chèn đầy đủ các biểu đồ PNG liên quan (lưu trong `artifacts/...`, nhúng bằng đường dẫn tương đối), kèm phân tích diễn giải khoa học cụ thể ngay dưới từng hình.
  5. **Kiểm chứng toàn vẹn và hạn chế:** Kết quả chạy bộ kiểm tra độc lập, các giới hạn trung thực của phương pháp và đề xuất bước tiếp theo để người dùng duyệt.

---

## 3. Quy tắc Hình vẽ và Biểu đồ Minh họa

1. **Quy chuẩn trình bày học thuật:**
   - Nền trắng tinh (`#FFFFFF`), ẩn đường viền trên và phải của khung đồ thị, lưới ngang mờ (`#E8E8E8`), phông chữ sans-serif rõ ràng (`Roboto` / `DejaVu Sans`), độ phân giải tối thiểu **200 DPI** (hoặc PDF vector khi nhúng LaTeX).
   - Đánh nhãn từng khung con bằng `(a)`, `(b)`, `(c)`... ở góc trên bên trái; **không lặp tiêu đề lớn bên trong ảnh** (chú thích chi tiết đặt trong phần chú thích hình của tài liệu Markdown/LaTeX).
2. **Bảng màu trang trọng và rõ nét khi in:**
   - Sơ đồ kiến trúc/lưu đồ (Draw.io, Mermaid): ưu tiên bảng màu tối giản đen–trắng (`#FFFFFF`, `#000000`, phân biệt cấp bậc bằng độ dày nét và nét liền/nét đứt).
   - Biểu đồ số liệu đa chuỗi (`matplotlib`): dùng bảng màu phân biệt rõ với người mù màu (Okabe–Ito) hoặc sắc độ xám–đen tương phản cao, bảo đảm vẫn phân biệt tốt khi in đen trắng.

---

## 4. Quy tắc Dữ liệu Nhân quả và Tái lập Thực nghiệm

1. **Chống rò rỉ dữ liệu thời gian (Temporal Leakage Prevention):**
   - Tách cứng các tập `train`, `val`, `test` theo năm liên tiếp, tuyệt đối không chồng lấn thời gian và không xáo trộn ngẫu nhiên qua biên tập.
   - Mọi đại lượng chuẩn hóa (`StandardScaler`), tham số ước lượng hoặc lựa chọn siêu tham số chỉ được tính trên `train` (và đánh giá trên `val`), tập `test` chỉ dùng chấm điểm độc lập cuối cùng.
2. **Tính nhân quả 100% của đặc trưng miền ($E_2$) và ngữ nghĩa ($E_3$):**
   - Mọi đặc trưng bổ sung tại mốc thời gian $t$ chỉ được phép sử dụng giá trị đo/mô phỏng tại mốc $\le t$ trong cùng một quỹ đạo (`episode_id`), hoàn toàn tương thích giữa huấn luyện ngoại tuyến và suy luận thời gian thực ở backend.
3. **Kiểm chứng toàn vẹn phát hành:**
   - Mỗi bộ dữ liệu chính thức phải đi kèm từ điển dữ liệu (`DATA_DICTIONARY.csv`), mã băm kiểm chứng (`manifest_sha256.json`) và kịch bản kiểm tra độc lập (`verify_dataset.py`) chỉ dùng thư viện chuẩn Python để kiểm tra lưới thời gian, biên vật lý, không `NaN`/`Inf` và tính toán lại công thức đặc trưng.

---

## 5. Quy tắc Quản lý Kế hoạch và Bản nháp Báo cáo Chính

- **Kế hoạch (Plans):** Lưu thành tệp Markdown trong `docs/plans/` theo định dạng `<YYYYMMDD-HHMM>_<slug-ke-hoach>.md`.
- **Bản nháp báo cáo chính:** Khi biên soạn nội dung cho báo cáo chính thức, xuất bản nháp Markdown vào `docs/candidates_content_report/<muc_tuong_ung>/<YYYYMMDD-HHMM>_<slug>.md` để người dùng duyệt trước khi cập nhật vào tài liệu chính.
