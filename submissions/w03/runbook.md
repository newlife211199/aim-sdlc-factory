# Runbook — `aim-release-notes-assistant` (W03 / W04)

- **Chủ sở hữu:** `Nguyen Van Hoang`
- **Phiên bản model ghim:** `offline-deterministic-release-notes-v1.0.0`
- **Stack được duyệt:** `python-3.10+-stdlib + sqlite + local-mcp-stdio`

## 1. Theo dõi (Observability & SLO)
- Kiểm tra [`evidence/w04-ops-trace.jsonl`](./evidence/w04-ops-trace.jsonl) theo `trace_id`, `model_version`, `latency_ms`, `tokens_used`, `cost_usd`, `slo_latency_ok`, `slo_cost_ok`.
- SLO: `latency_ms <= 500ms`, `cost_usd <= 0.02/task`.
- Bảo vệ secret: mọi giá trị credential (`Bearer`, `gho_*`, `sk-*`, `AIza*`) được lọc thành `[REDACTED]` bởi `scrub_secrets()`.

## 2. Kill switch & Rollback
- **Kích hoạt nhanh (không cần redeploy):** đặt `"kill_switch_enabled": true` trong `solution-config.json` → service trả ngay `status: "halted_by_kill_switch"` với `0` token.
- **Rollback:** revert commit nhánh phát hành, xác nhận `python3 -W error -m unittest discover -s workflow_rag/tests -v` PASS.

## 3. Kênh góp ý & kiểm tra định kỳ
- Đọc [`evidence/user-feedback.jsonl`](./evidence/user-feedback.jsonl) gắn với `trace_id` để đưa mẫu lỗi thực tế vào bộ eval hồi quy.
