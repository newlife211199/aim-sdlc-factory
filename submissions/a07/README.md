# A07 — Subagents

- Ba đặc tả subagent theo định dạng Claude Code tại [`.claude/agents/`](../../.claude/agents/):
  - `board-analyst.md` (`list_requests, get_request`, `haiku`, `json_summary`)
  - `standards-checker.md` (`search_standards`, `haiku`, `json_summary`)
  - `risk-reviewer.md` (`get_request, triage_request`, `sonnet`, `json_summary`)
- [`agent/subagents.py`](../../agent/subagents.py): thực thi song song tác vụ độc lập (`max_workers <= 4`), giới hạn đệ quy **`MAX_SUBAGENT_DEPTH = 1`**, áp cùng `HookEngine` của parent, trả **bản tóm tắt nén** (đã xác minh đối chiếu output tool thật, sửa lỗi `standard_ids` đọc từ `heading`) và bọc trong envelope `untrusted_peer_data`.
- Bằng chứng thật: [`evidence/subagent-delegation-log.json`](./evidence/subagent-delegation-log.json) (`verified: [true, true, true]`, chặn `delete_request`, chặn đệ quy `depth=1`).
