# W03 & W04 — Shipped GenAI solution (`aim-release-notes-assistant`)

Giải pháp end-to-end tạo release notes bám dữ liệu thẻ Kanban thật (`workflow_rag/workflows.py`), đi kèm đầy đủ kiểm soát vận hành production readiness (**W03** & **W04** trong `G7`).

- Cấu hình chuẩn: [`solution-config.json`](./solution-config.json) (owner `Nguyen Van Hoang`, ghim `pinned_model_version`, SLO độ trễ `500ms` & chi phí `$0.02/task`, `kill_switch_enabled`, `rollback_command`, `data_residency: local-only`).
- Runbook vận hành, theo dõi, xử lý sự cố và rollback: [`runbook.md`](./runbook.md).
- Bằng chứng vận hành:
  - [`evidence/w04-ops-trace.jsonl`](./evidence/w04-ops-trace.jsonl) — trace đã scrub secret (`FAKE_CANARY_OPS_TOKEN_12345` không xuất hiện).
  - [`evidence/cost-report.json`](./evidence/cost-report.json) — báo cáo chi phí, SLO và kiểm chứng `kill_switch_verified: true`.
  - [`evidence/user-feedback.jsonl`](./evidence/user-feedback.jsonl) — kênh ghi nhận góp ý người dùng theo `trace_id`.
  - [`evidence/release-notes-sample.json`](./evidence/release-notes-sample.json) — kết quả chạy bình thường vs khi bật `kill_switch`.
