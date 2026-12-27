# O01 — Routing & worker orchestration

- Triển khai `SimpleRouter` (baseline đơn giản) và `OrchestratorWorkers` (fan-out giới hạn cứng `max_workers <= 4`, timeout/step cap từng worker, ngân sách chung `tokens`/`cost`/`wall_seconds`, kiểm tra trước khi submit worker mới — `REV-003` đã vá) tại [`agent/orchestrator.py`](../../agent/orchestrator.py).
- Chiến lược chọn mẫu: **dùng `SimpleRouter` trước** cho câu hỏi đơn miền (150 token), chỉ nâng lên `OrchestratorWorkers` cho truy vấn đa hệ thống cần hợp nhất bằng chứng từ nhiều worker (`board-analyst`, `risk-reviewer`, `standards-checker`).
- Kết quả đối chiếu thật (10 truy vấn có nhãn: `SimpleRouter` **8/10** ở `1500` tok vs hybrid `Router + OrchestratorWorkers` **10/10** ở `2280` tok): [`evidence/router-vs-orchestrator.json`](./evidence/router-vs-orchestrator.json).
