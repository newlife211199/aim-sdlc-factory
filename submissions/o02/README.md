# O02 — Retries, circuit breaker & budgets

- Phân biệt lỗi tạm thời (`429`, `529`, `5xx`, `timeout`, `transient_error`) và lỗi vĩnh viễn (`400`, `401`, `403`, `404`, `validation_error`, `permission_deny`, `permission_ask`).
- `call_with_retry()` chỉ retry lỗi tạm thời trên thao tác idempotent (ghi không có `idempotency_key` bị chặn ngay), exponential backoff + jitter + tôn trọng `retry-after`, **`RetryBudget` ≤ 20%** tổng cuộc gọi, không xếp chồng retry giữa các tầng.
- **`CircuitBreaker` thread-safe (`closed` → `open` → `half-open`)**: trả ngay `circuit_open` khi vừa mở mạch mà không đốt `RetryBudget` (`REV-010` đã vá).
- Bằng chứng fault injection thật tại [`evidence/fault-injection.json`](./evidence/fault-injection.json): `permanent_403_no_retry` (`attempts: 1`, `delays: []`), `transient` mở mạch sau 2 lỗi (`delays: [1.5]`), `graceful_degradation` (`status: "partial_degraded"`, nêu rõ `failed_subtasks`).
