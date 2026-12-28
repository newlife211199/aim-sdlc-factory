# W03 & W04 — Shipped GenAI solution (`aim-release-notes-assistant`)

Giải pháp end-to-end tạo release notes bám dữ liệu thẻ Kanban thật (`workflow_rag/workflows.py`), đi kèm đầy đủ kiểm soát vận hành production readiness (**W03** & **W04** trong `G7`).

- Cấu hình chuẩn: [`solution-config.json`](./solution-config.json) (owner `Nguyen Van Hoang`, ghim `pinned_model_version`, SLO độ trễ `500ms` & chi phí `$0.02/task`, `kill_switch_enabled`, `rollback_command`, `data_residency: local-only`).
- Runbook vận hành, theo dõi, xử lý sự cố và rollback: [`runbook.md`](./runbook.md).
- Giải pháp tự động **chỉ đưa thẻ `station == "released"`** (không nhận cờ override ngoài), **scrub secret ngay cả trong `notes_markdown`**, và đọc lại `solution-config.json` qua `from_json()` (fail-closed với key lạ/sai kiểu) mỗi lượt chạy để `kill_switch` có hiệu lực không cần redeploy.
- Bằng chứng vận hành:
  - [`evidence/w04-ops-trace.jsonl`](./evidence/w04-ops-trace.jsonl) — trace đã scrub secret (`FAKE_CANARY_OPS_TOKEN_12345` và `FAKE_CANARY_TITLE_777` không xuất hiện).
  - [`evidence/cost-report.json`](./evidence/cost-report.json) — tổng hợp trực tiếp từ `w04-ops-trace.jsonl` (`runs_logged: 2`, `secret_scrubbed_in_notes: true`, `unreleased_cards_skipped: ["REQ-002"]`, `kill_switch_verified: true`).
  - [`evidence/user-feedback.jsonl`](./evidence/user-feedback.jsonl) — kênh ghi nhận góp ý người dùng theo `trace_id`.
  - [`evidence/release-notes-sample.json`](./evidence/release-notes-sample.json) — kết quả chạy bình thường vs khi bật `kill_switch`.
