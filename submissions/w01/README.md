# W01 — Prompt chaining & routing

Triển khai quy trình không chu trình 3 bước (`classify_route → generate_tests → handoff_gate`) tại [`workflow_rag/workflows.py`](../../workflow_rag/workflows.py).

- Router xác định kèm ngưỡng tin cậy (`confidence_threshold=0.70`) và nhánh dự phòng **`escalate_human`** cho thẻ mơ hồ (`REQ-002`).
- Gate kiểm tra bằng code giữa các bước (**fail-fast** dừng ngay ở bước giữa khi thiếu `rollback_note` hoặc `< 2` test cases).
- Prefix caching (`prefix_cache_key`), retry chỉ lỗi tạm thời tối đa `3` lần có backoff, timeout tổng và **`DeadLetterQueue`**.
- Bằng chứng thật: [`evidence/chain-and-routing-log.json`](./evidence/chain-and-routing-log.json) (`completed`, `escalated_low_confidence`, `failed_intermediate_gate`, `dead_lettered`).
