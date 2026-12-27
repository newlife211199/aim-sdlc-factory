# A01 — Agent loop (có giới hạn & stop reason rõ ràng)

Vòng lặp điều phối xác định nằm trong [`agent/loop.py`](../../agent/loop.py), dùng kiểu dữ liệu ở [`agent/models.py`](../../agent/models.py) và chạy trực tiếp trên `KanbanMCPServer` (`mcp_server/server.py`).

## Điểm chính
- Giới hạn cứng bằng code (`Budget`): `max_turns`, `max_tokens`, `max_cost_usd`, `max_wall_seconds`, `repeat_limit`, `max_tool_retries`, `max_completion_revisions`.
- Xử lý đầy đủ mọi `StopReason`: `end_turn` (qua `Stop` hook), `tool_use`, `max_tokens` (không coi JSON cắt cụt là thành công), `pause_turn` (chạy tiếp), `refusal` (dừng ngay, báo người, không tự retry), `stop_sequence`, `no_progress`, `oscillation` (`A→B→A→B`), `max_turns`, `budget_tokens`, `budget_cost`, `deadline_exceeded`, `escalate_human`, `completion_gate_failed`.
- Bằng chứng thật: [`evidence/stop-reasons-log.json`](./evidence/stop-reasons-log.json).

## Chạy kiểm chứng
```bash
python3 -m agent.run_module3_evidence
python3 -W error -m unittest discover -s agent/tests -v
```
