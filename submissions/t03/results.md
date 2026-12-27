# Kết quả kiểm chứng T03 — MCP permissions

Ngày kiểm chứng: **2026-12-26** · Vai trò mặc định: **`reader`** · Transport: **`stdio`**.

| Kịch bản kiểm | Kết quả mong đợi | Thực tế (`evidence/denied-calls.json` & `trace.jsonl`) | Đạt |
|---|---|---|:---:|
| `reader` gọi `delete_request` | `isError: true`, `permission_deny`, `retryable: false` | Chặn ở server trước khi chạm SQLite (`permission_deny`) | **PASS** |
| `operator` gọi `delete_request` | `isError: true`, `permission_deny` | Test `test_permissions_allow_ask_deny_and_idempotency` xác nhận bị chặn | **PASS** |
| `reader` gọi `move_request` (chưa duyệt) | `isError: true`, `permission_ask`, `retryable: false` | Chặn ở server yêu cầu phê duyệt người (`permission_ask`) | **PASS** |
| Canary token `gho_FAKE_CANARY_TOKEN_0001` trong tham số | Không xuất hiện trong output lẫn JSONL trace | Đã thay thành `[REDACTED]`, assert không lọt chuỗi thật | **PASS** |
| Idempotency `move_request` (bền qua restart) | Trùng key + trùng args → replay dù restart server; khác args → conflict | Lưu bảng SQLite `mcp_idempotency`; test `test_idempotency_persists_across_mcp_server_restart` PASS | **PASS** |
| Infinite-loop guard (liên tiếp & xen kẽ A-B-A-B) | Lời gọi trùng thứ 4 trong cửa sổ 10 lượt bị chặn | `code: "loop_guard"`, `retryable: false` (test PASS cả lặp xen kẽ) | **PASS** |
| Scrub secret trên `resources/read` & `prompts/get` | Token giả không lọt vào nội dung lẫn trace | `test_resource_read_scrubs_secrets_and_logs_trace` PASS | **PASS** |
| Backoff lỗi tạm thời (`compute_backoff_delay`) | Exponential backoff + jitter, tôn trọng `retry-after` | Unit test PASS (`0.5 → 2.0 → 8.0`, `retry_after=3.5`) | **PASS** |
| Fail-closed cho vai trò lạ / thao tác cấm | `deny` | `authorize_tool` trả `deny` | **PASS** |
