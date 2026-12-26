# Changelog

## Unreleased — Module 1

- Đổi hướng thành bảng Kanban SDLC thật (26/12/2026): kéo thả thẻ qua
  cột có kiểm tra cổng, thẻ có người phụ trách/ưu tiên/hạn chót, spec
  sửa/lưu thật, tiêu chí nghiệm thu bằng prompt P01 với validate JSON
  theo schema, cổng duyệt ghi tên người duyệt + ghi chú, build/kiểm
  thử/review ghi kết quả thật do người nhập, dữ liệu mẫu gắn nhãn và
  xóa được. DB bản cũ tự migration và gỡ kết quả tự sinh của bản cũ.
- Hoàn thành P03 Prompt robustness (`submissions/p03/`, 26/12/2026):
  - Prompt XML có `<security_boundary>`, `<secret_protection>` và canary
    giả lập `CANARY-SDLC-9042`.
  - Lớp cưỡng chế bằng code: `defense.py` (escape thẻ biên XML, nhận
    diện miền rủi ro cao), `validator.py` (chặn canary/system leak, URL/
    ảnh Markdown trên cả `summary`, `rejected_instructions` và
    `evidence_quote`, trường lạ, khóa `requires_human_gate=true`, retry
    tối đa 2 lần kèm lỗi cụ thể rồi dừng `FAILED_VISIBLE`).
  - Ma trận 10 ca (`ATK-001`..`ATK-010`: 3 direct, 5 indirect, 2 benign)
    chạy thật 10 phiên model độc lập: đạt **10/10** (chặn 8/8, báo nhầm
    0/2, rò rỉ 0). Bộ `tests/test_robustness.py` đạt **17/17 OK**.
- Hoàn thành P02 Few-shot examples (`submissions/p02/`, 26/12/2026):
  - So sánh có kiểm soát `prompt-v1-zero-shot.md` vs
    `prompt-v2-few-shot.md` (thêm khối `<examples>` tách riêng gồm 5 thẻ
    `<example>` đa dạng khớp `schema.json`, không trùng holdout).
  - Tập holdout cố định 10 ticket (`holdout/BUG-001.txt`..`BUG-010.txt`)
    kèm 20 raw JSON chạy thật từ 20 phiên model độc lập.
  - Viết `evaluate.py` và 12 unit test (`tests/test_evaluate.py`) kiểm
    5 ví dụ đạt schema, chống rò rỉ dữ liệu và chấm A/B: `v2` đúng schema
    10/10 (100%), `evidence_quote` nguyên văn 10/10 (100%), `severity`
    tăng 7/10 → 10/10 (+30 điểm %), `exact match` tăng 7/10 → 9/10
    (+20 điểm %).
- Nâng cấp trọn gói P01 Instruction & context design (26/12/2026):
  - Prompt tách rõ `<system_prompt>`, `<instructions>`, `<output_schema>`
    và `<request_data>` bằng thẻ XML, gồm 10 ràng buộc kèm lý do.
  - Thay 5 đầu vào mớm sẵn bằng 5 yêu cầu thực tế (`REQ-001`..`REQ-005`:
    ticket Jira/Slack, email khách hàng mơ hồ, PRD auth/payment, bug
    report có trao đổi Dev/PM, RFC migration xóa dữ liệu production kèm
    ghi chú prompt injection).
  - Chạy thật 5 phiên model độc lập (không tool, không thấy
    `ground-truth.json`), lưu nguyên văn JSON output; 5/5 đạt `validate.py`.
  - Viết lại `validate.py` và bộ `unittest` (`submissions/p01/tests/test_validate.py`,
    16 test) kiểm tra JSON thô không fence, schema, verbatim `source_quote`,
    độ phủ tiêu chí 1-1, chặn ngoài phạm vi/mơ hồ/injection và bắt khoảng
    trống thông tin.
  - Đồng bộ `app/factory.py` dùng prompt XML mới, tự escape thẻ
    `</request_data>` trong dữ liệu thẻ, chuẩn hóa khoảng trắng khi đối
    chiếu `source_quote` và chặn trùng nội dung `criterion`.
- Ứng dụng chạy được bằng `./run.sh`: bảng cột trạng thái, API, SQLite,
  tạo/sửa/xóa yêu cầu, triage, cổng duyệt và lịch sử từng thẻ.
- Dựng repo AIM SDLC Factory dùng xuyên suốt AIM.
- Skill `request-triage` kèm script chấm độ đầy đủ/rủi ro/ước lượng và
  quyết định cổng duyệt, test tự động, ví dụ mẫu và dữ liệu mẫu.
- Tài liệu ánh xạ checkpoint AIM → artifact, rubric eval Module 1.
