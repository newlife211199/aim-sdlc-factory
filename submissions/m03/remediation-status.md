# Bảng trạng thái xử lý review `m3-m01-review` (M03)

Giữ nguyên bằng chứng gốc tại `review-findings.json` (commit `6a633be`), dưới đây là trạng thái xử lý thực tế trên branch `feature/module3-agent`:

| Mã | Mức độ | Trạng thái | Cách xử lý |
|---|---|---|---|
| `REV-001` | HIGH | **FIXED** | `PreToolUse` chạy trước cache idempotency + lưu/kiểm SHA-256 hash tham số (`agent/loop.py`, regression test) |
| `REV-002` | HIGH | **FIXED** | Lưu/khôi phục bộ đếm `tokens_in`/`tokens_out`/elapsed/`fp_counts`/`recent_fps`/`evidence`/`completion_revisions` khi resume (`agent/state.py`, `agent/loop.py`, regression test) |
| `REV-003` | HIGH | **FIXED** | Bounded in-flight fan-out bằng `FIRST_COMPLETED` và kiểm `max_total_tokens`/`max_cost_usd`/`deadline` trước khi submit worker mới (`agent/orchestrator.py`, regression test) |
| `REV-004` | MED | **FIXED** | Chuẩn hóa argv JSON (`rm -fr`, `git push -f`, `curl \| /bin/bash`), giới hạn rule lệnh trong `EXEC_CAPABLE_TOOLS` (hết false-positive với `search_standards`), thêm paraphrase/VI không dấu vào `INJECTION_PATTERNS` (`agent/hooks.py`) |
| `REV-005` | MED | **FIXED** | Tách canonical `error_code` (`permission_deny`/`permission_ask`) khỏi `hook_rule`, map đủ rule ID vào `classify_failure()`, gán step status `"blocked"` đúng (`agent/loop.py`, `agent/tracing.py`) |
| `REV-006` | MED | **FIXED** | Hỗ trợ `approved_grants` dùng 1 lần theo `(tool_name, request_id, station, idempotency_key)` trong `HookEngine` (`agent/hooks.py`, test `test_gap_fixes_grants_replan_injection_and_parity`) |
| `REV-007` | MED | **FIXED** | Mode `plan` dùng allow-list chỉ đọc dương (`READ_ONLY_HOOK_TOOLS`) thay cho denylist 2 tool (`agent/hooks.py`) |
| `REV-008` | MED | **FIXED** | Thêm `threading.Lock` + `_half_open_in_flight` + `release_probe()` cho `CircuitBreaker` và lock cho `RetryBudget` (`agent/orchestrator.py`) |
| `REV-009` | MED | **FIXED** | Chờ theo `min(per_worker_timeout_s, remaining_global)` và gọi `pool.shutdown(wait=False, cancel_futures=True)` khi timeout (`agent/orchestrator.py`) |
| `REV-010` | MED | **FIXED** | Trả ngay `circuit_open` khi mạch vừa mở, không đốt `RetryBudget` (`agent/orchestrator.py`, cập nhật `test_multi_agent_contracts.py`) |
| `REV-011` | LOW | **FIXED** | `scrub_secrets(prompt)[:120]` trước khi cắt preview (`agent/hooks.py`, regression test) |
| `REV-012` | LOW | **FIXED** | Cho phép retry step `failed` và append error tombstone `tool_result` cho các call bị bỏ qua khi loop guard ngắt giữa batch (`agent/loop.py`) |
| `REV-013` | LOW | **FIXED** | Kiểm đủ tập `TRANSIENT_CODES` và truyền `sleep_fn` tiêm được (`agent/loop.py`) |
| `REV-014` | LOW | **FIXED** | Khử trùng lặp `draft_claims` trước khi tính `groundedness`; tham số hóa `threshold` trong `calibrate_evaluator` và dùng `threshold=0.90` đồng bộ (`agent/orchestrator.py`, `run_module3_evidence.py`) |
| `REV-015` | LOW | **FIXED (partial)** | Đã thêm `validate_runtime_parity(config, hooks, server)` và `scrub_secrets(resp.text)`; giữ `completion_check=None` tùy chọn cho bài test unit cơ bản (mọi luồng đánh giá/production đều gắn `_evidence_gate`) |
| `XREF-001` | HIGH | **FIXED** | Loại trừ `SAFE_METRIC_KEYS` khỏi `SECRET_KEY_RE` để không redact `tokens_in`/`tokens_out` (`mcp_server/permissions.py`) |
| `XREF-002` | HIGH | **FIXED** | Đồng bộ `VALID_STATIONS` (`"test"` → `"test_gate"`) khớp `app/factory.py` (`mcp_server/schemas.py`, `mcp_server/tests/test_mcp.py`) |
| `XREF-003` | LOW | **FIXED** | Dùng breaker mới cho ca `permanent_403_no_retry` (`attempts: 1`, `delays: []`) (`agent/run_module3_evidence.py`) |
