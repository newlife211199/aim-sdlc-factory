# A05 — Context engineering & memory

- [`agent/context.py`](../../agent/context.py): giữ cố định prefix `system_prompt + tools` (`prefix_cache_key`) cho prompt caching, xóa kết quả tool cũ (`[cleared stale tool_result]`) và nén ngữ cảnh khi chạm **75%** giới hạn kèm nhắc lại mục tiêu + quyết định đã lưu ra file.
- [`agent/memory.py`](../../agent/memory.py): SQLite memory tách phạm vi theo `(tenant_id, user_id)`, cập nhật theo key (`ON CONFLICT DO UPDATE`) thay vì nối đuôi, bắt buộc có `source` + `updated_at`, và **chặn cứng mọi key/value chứa credential** (`MemorySecurityError`).
- Kết quả đo thật tại [`evidence/context-compaction.json`](./evidence/context-compaction.json): giảm **63.3%** token sau compaction, `credential_write_blocked: true`, `other_tenant_isolated: true`.
