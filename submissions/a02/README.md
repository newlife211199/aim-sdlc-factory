# A02 — Planning & state (checkpoint & chạy tiếp an toàn)

- Lưu kế hoạch có kiểu (`AgentPlan` / `PlanStep` với điều kiện `done_when` kiểm chứng được) và tiến độ ra file sau mỗi bước qua [`agent/state.py`](../../agent/state.py) (ghi atomic `.tmp → replace`).
- Dùng khóa idempotency theo `run_id:step_id` kèm SHA-256 hash tham số (`REV-001` đã vá) để khi chạy tiếp không bao giờ lặp tác dụng phụ.
- Bảo toàn bộ đếm ngân sách cộng dồn (`tokens_in`, `tokens_out`, `elapsed_seconds`, `fp_counts`, `recent_fps`, `evidence`, `blocked_actions`, `failure_classes`, `completion_revisions`) khi resume (`REV-002` đã vá).
- Bằng chứng thật: [`plan-and-state.json`](./plan-and-state.json) (**`replan_count = 1`** sau khi `REQ-003 -> spec_gate` bị chặn do thiếu spec) và [`evidence/checkpoint-resume-log.json`](./evidence/checkpoint-resume-log.json) (dừng sau turn 1, resume context mới, hoàn tất `REQ-001 → spec` một lần duy nhất).
