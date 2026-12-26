# T03 — MCP permissions

Cấu hình quyền hạn tối thiểu (`allow` / `ask` / `deny`), threat model, secret
scrubbing và bằng chứng thật từ chối lệnh xóa/ghi chưa được duyệt cho
`aim-sdlc-factory-mcp`.

## Nội dung thư mục `submissions/t03/`

- [`mcp_server/policies/permissions.json`](../../mcp_server/policies/permissions.json) — chính sách `reader`/`operator`, scopes, hard-deny operations và cấu hình OAuth 2.1 cho transport từ xa.
- [`threat-model.md`](./threat-model.md) — phân tích mối đe dọa (xóa trái phép, vượt cổng `GATE-01`, confused deputy, token passthrough, rò rỉ secret, loop guard, idempotency, untrusted tool output).
- [`evidence/denied-calls.json`](./evidence/denied-calls.json) — output thật từ `mcp_server/server.py` (`delete_request` → `permission_deny`, `move_request` → `permission_ask`, `gho_FAKE_CANARY_TOKEN_0001` → `[REDACTED]`).
- [`evidence/denied-and-scrubbed-trace.jsonl`](./evidence/denied-and-scrubbed-trace.jsonl) — audit trace JSONL sạch, **0 credential lọt vào trace**.
- [`results.md`](./results.md) — tổng hợp kiểm chứng T03.

## Kiểm chứng

```bash
python3 -m unittest discover -s mcp_server/tests -v
```
