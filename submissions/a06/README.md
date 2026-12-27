# A06 — Guardrails: hooks, permissions & human-in-the-loop

- [`agent/hooks.py`](../../agent/hooks.py) cưỡng chế bằng code cả 7 lifecycle hook (`SessionStart`, `UserPromptSubmit`, `PreToolUse`, `PostToolUse`, `PreCompact`, `Stop`, `SubagentStop`) với thứ tự ưu tiên **`deny > ask > allow`**.
- `PreToolUse` chạy **trước cả cache idempotency** (`REV-001` đã vá), chặn `rm -rf`/`rm -fr`/argv JSON/SQL `DROP`/`git push -f`/`sudo`/`curl|bash` trên công cụ thực thi lệnh (không false-positive với `search_standards`), dùng allow-list chỉ đọc trong mode `plan` (`REV-007` đã vá), và tái sử dụng policy `allow/ask/deny` từ Module 2.
- `UserPromptSubmit` scrub secret **trước** khi cắt preview 120 ký tự (`REV-011` đã vá) và chặn prompt injection.
- `Stop` hook làm cổng hoàn tất (chặn `end_turn` nếu thiếu bằng chứng tool thật).
- Bằng chứng thật: [`evidence/blocked-hooks-log.json`](./evidence/blocked-hooks-log.json).
