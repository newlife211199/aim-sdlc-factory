# Tiến độ AIM theo artifact trong repo

Trạng thái ghi theo bằng chứng trong repo, không thay cho việc đánh dấu
checkpoint trên trang AIM. Roadmap thật có 39 checkpoint; Module 1
Prompt & Skill có 12, trong đó 3 mục Chuẩn bị đã xong trên trang.

## Module 1 — Prompt & Skill

| Checkpoint | Artifact | Trạng thái |
|---|---|---|
| Chuẩn bị (3 mục) | AI license, môi trường local, gặp mentor 1:1 | Đã xong trên trang |
| P01 Instruction & context design | `submissions/p01/` — prompt tách `<system_prompt>`, `<instructions>`, `<output_schema>`, `<request_data>` bằng thẻ XML (10 ràng buộc kèm lý do), `schema.json`, 5 REQ thực tế (`REQ-001`..`REQ-005`, gồm bẫy ngoài phạm vi, ca mơ hồ và prompt injection), 5 raw JSON từ 5 phiên model độc lập không thấy ground truth, `validate.py`, `tests/test_validate.py` (16 unit test), `results.md`; đã đồng bộ vào bảng Kanban (`app/factory.py`, escape `</request_data>`) | Đã nộp — Chờ chấm trên AIM |
| P02 Few-shot examples | `submissions/p02/` — so sánh A/B `prompt-v1-zero-shot.md` vs `prompt-v2-few-shot.md` (5 thẻ `<example>` tách riêng, `BUG-901`..`BUG-905`), `schema.json`, 10 ca holdout cố định (`BUG-001`..`BUG-010`), 20 raw JSON chạy thật từ 20 phiên độc lập, `evaluate.py`, `tests/test_evaluate.py` (12 unit test), `results.md` (`v2` đúng schema 100%, `severity` 70%→100%, exact match 7/10→9/10) | Xong trong repo 26/12, chờ duyệt để nộp |
| P03 Prompt robustness | — | Chưa làm |
| S01 Agent Skill anatomy | `skills/request-triage/SKILL.md` (nền sẵn) | Chưa làm theo step |
| S03 Skill testing & safety | `skills/request-triage/tests/` (nền sẵn) | Chưa làm theo step |
| S04 Description & trigger engineering | — | Chưa làm |
| S05 Skill runtime: tools, scripts & permissions | `skills/request-triage/scripts/triage.py` (nền sẵn) | Chưa làm theo step |
| S06 Skill instructions: workflows & feedback loops | — | Chưa làm |
| S07 Skill distribution & lifecycle | `CHANGELOG.md` (nền sẵn) | Chưa làm theo step |

Trang không có S02. Mỗi step chỉ điền/nộp lên web AIM sau khi Hoang
duyệt step đó.

## Module 2–6

Chưa mở trên trang. Module 2 Tool & MCP (T01–T03), Module 3 Agent
(A01–A08, M01–M03, O01–O03), Module 4 Workflow & RAG (W01–W03,
H01–H02, R01–R02), Module 5 Mock Project (chốt đề bài, chạy local,
demo & interview 1:1), Module 6 L3+ không còn checkpoint. Kế hoạch
từng lớp nằm ở `docs/aim-roadmap.md`.

## Sản phẩm lõi

Từ 26/12/2026 repo là **bảng Kanban SDLC thật**: kéo thả thẻ qua cột có
kiểm tra cổng, cổng duyệt ghi tên người duyệt + ghi chú, build/kiểm
thử/review ghi kết quả thật do người nhập, dữ liệu mẫu gắn nhãn và xóa
được. P01 giữ nguyên bằng chứng; chỉ cách giới thiệu project đổi sang
bảng thật.
