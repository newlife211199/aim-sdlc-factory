# So sánh vòng lặp tự viết vs Framework có sẵn (`AG 18`)

*(Ghi chú: trang tham chiếu `/roadmap/library/ai-agents-t18` trên AIM hiện trả về 404; đối chiếu dựa trên yêu cầu chính xác của mục G8 #5.)*

| Tiêu chí | Vòng lặp Python stdlib tự viết (**chọn ở repo này**) | Claude Agent SDK | LangGraph |
|---|---|---|---|
| **Persistence** | Checkpoint JSON atomic + SQLite `MemoryStore`/`IdempotencyStore` | Resume session & cô lập context subagent sẵn | Checkpointer Postgres/SQLite + time-travel |
| **Approvals** | `HookEngine` (`deny > ask > allow`, `approved_grants` dùng 1 lần) | Permission modes & `PreToolUse`/`Stop` hook sẵn | `interrupt()` dừng graph chờ người duyệt |
| **Tracing** | JSONL spans tự scrub secret (`SAFE_METRIC_KEYS` tại `mcp_server/permissions.py`) | Event stream message/tool tích hợp | LangSmith (phụ thuộc dịch vụ ngoài) |
| **Sandbox** | Cô lập tiến trình + `--allowed-dir` + allow-list `plan` mode | Tùy chọn sandbox container/OS của host | Giao cho host/tool layer |
| **Quyết định** | **Phù hợp nhất cho AIM SDLC Factory:** 0 phụ thuộc ngoài, ngoại tuyến 100%, kiểm toán minh bạch từng dòng code | Khuyến nghị bắt đầu đầu tiên cho ứng dụng production dùng Claude API | Mạnh cho workflow DAG doanh nghiệp phức tạp khi chấp nhận phụ thuộc ngoài |
