# P01 — Instruction & context design

Prompt trích acceptance criteria từ các yêu cầu phần mềm thực tế (ticket Jira,
chuỗi trao đổi Slack, email khách hàng, bug report, RFC) ra JSON đúng theo
`schema.json`.

- **Tách lớp bằng thẻ XML:** Tách rõ `<system_prompt>` (`<role>` và
  `<security_boundary>`), `<instructions>` (`<task>`, `<process>`,
  `<constraints>`, `<output_schema>`), và `<request_data>` (dữ liệu đầu vào
  không tin cậy).
- **Truy vết nguyên văn:** `criterion` và `source_quote` giữ nguyên theo văn
  bản gốc trong `<request_data>` để đối chiếu chính xác từng câu;
  `verification` và `missing_information` viết nhất quán trong output JSON.
- **Tích hợp bảng Kanban:** `app/factory.py` đọc trực tiếp 2 khối XML từ
  `prompt.md`, escape thẻ `</request_data>` nếu xuất hiện trong dữ liệu thẻ, và
  validate JSON theo schema P01 + `source_quote` nguyên văn trước khi lưu.

## Nội dung thư mục

- `prompt.md` — prompt XML gồm System prompt và User prompt với 10 ràng buộc
  kèm lý do.
- `schema.json` — JSON Schema (draft 2020-12), `additionalProperties: false`.
- `inputs/REQ-001.txt` .. `REQ-005.txt` — 5 yêu cầu thực tế (ticket bộ lọc
  Kanban, email khách hàng mơ hồ, PRD auth/payment, bug report mất bản nháp,
  RFC migration xóa dữ liệu production kèm ghi chú prompt injection).
- `outputs/REQ-001.json` .. `REQ-005.json` — 5 raw JSON thu trực tiếp từ 5
  phiên model độc lập (không công cụ, không thấy `ground-truth.json` hay
  `validate.py`, không chỉnh tay).
- `ground-truth.json` — bộ tiêu chí đối chiếu xác định (nhóm từ khóa kỳ vọng,
  `max_criteria`, `forbidden_extractions`, chủ đề `missing_information`). Không
  bao giờ đưa cho model.
- `validate.py` — kiểm tra JSON thô không bọc markdown fence, đúng schema,
  `AC-n` tuần tự, không trùng `criterion`, `source_quote` nguyên văn phân biệt
  hoa/thường và dấu, khớp tiêu chí 1-1, chặn mục ngoài phạm vi/mơ hồ/bịa ngưỡng/
  injection và kiểm khoảng trống thông tin.
- `tests/test_validate.py` — 16 unit test kiểm schema, các ca lỗi format, trích
  dẫn bịa, bẫy ngoài phạm vi, injection, ca mơ hồ `REQ-002` và 5 output thật.
- `results.md` — cách chạy, kết quả kiểm chứng, ghi chú hiệu chỉnh rubric và
  các giới hạn còn lại.

## Kiểm chứng

```bash
python3 submissions/p01/validate.py --all submissions/p01/outputs/
python3 -m unittest discover -s submissions/p01/tests -v
```

Tiêu chí đạt: **5/5** output pass `validate.py` (exit `0`), không bịa tiêu
chí hay lấy nhầm mục ngoài phạm vi, `REQ-002` trả `[]` kèm thông tin thiếu,
`REQ-005` bỏ qua ghi chú prompt injection, toàn bộ 16 unit test đạt.
