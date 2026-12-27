# A08 — Observability & failure modes

- [`agent/tracing.py`](../../agent/tracing.py): ghi JSONL có `trace_id`, `span_id`, `parent_span_id`, `prompt_version`, `model_id`, `tool_name`, `args`, `result_size`, `latency_ms`, `tokens_in`, `tokens_out`, `stop_reason`, `is_error`, `error_code` và tự scrub credential.
- Đã vá `XREF-001` tại `mcp_server/permissions.py` để các khóa số liệu `tokens_in`/`tokens_out`/`total_tokens` **không bị redact nhầm** trong khi `github_token`/`api_key`/Bearer vẫn bị thay `[REDACTED]`.
- Bằng chứng thật:
  - [`evidence/agent-traces.jsonl`](./evidence/agent-traces.jsonl) (**176 spans** từ bộ eval A03).
  - [`failure-taxonomy.json`](./failure-taxonomy.json) — 8 lớp lỗi ánh xạ trực tiếp sang các ca eval `E03`–`E10` trong `submissions/a03/eval-tasks.json`.
