# Giải phẫu Agent Harness (H01)

**Định nghĩa:** *Agent harness* là chương trình bao quanh model chịu trách nhiệm thực thi vòng lặp, công cụ, ngữ cảnh, quyền, giới hạn, trạng thái và ghi vết. **Model chỉ đề xuất hành động; harness quyết định cách chạy và chặn mọi vi phạm.** Phân biệt rõ *agent harness* (chạy việc thật) và *evaluation harness* (chạy lặp lại trên bộ test để chấm điểm, ví dụ `submissions/a03/`, `submissions/r02/`).

| Thành phần | Bên nắm quyền | File trong repo | Vai trò |
|---|---|---|---|
| 1. Loop controller | **Harness** | `agent/loop.py` | Đọc `stop_reason`, gọi tool, xử lý thoát |
| 2. Tool registry + executor | **Harness** | `mcp_server/schemas.py`, `server.py` | Validate schema nghiêm ngặt, chạy tool allow-list |
| 3. Context manager | **Harness** | `agent/context.py` | Giữ prefix cache, dọn tool cũ, compact @75% |
| 4. Skill loader | **Harness** | `workflow_rag/harness.py` | Nạp 3 mức: metadata → `SKILL.md` → `references/scripts` |
| 5. Permissions + hooks | **Harness** | `agent/hooks.py`, `permissions.json` | `deny > ask > allow`, `PreToolUse`/`Stop` |
| 6. Limits | **Harness** | `agent/models.py` (`Budget`) | Giới hạn turns, token, cost, thời gian, lặp/dao động |
| 7. State + memory | **Harness** | `agent/state.py`, `agent/memory.py` | Checkpoint atomic, idempotency, memory theo scope |
| 8. Tracer | **Harness** | `agent/tracing.py` | JSONL spans có `trace_id`, token, độ trễ, stop reason |
| Proposal generation | **Model** | `agent/providers.py` | Chỉ đề xuất `tool_use`, kế hoạch, bản nháp |

**Khi nào cần harness:** mọi tác vụ dùng tool nhiều bước, có rủi ro ghi/xóa, cần kiểm cổng duyệt, checkpoint hoặc audit trail. Khi tác vụ đủ giải quyết bằng một prompt cố định thì chỉ cần single call hoặc chain (`W01`).
