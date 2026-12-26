# T02 — MCP architecture

MCP server **JSON-RPC 2.0 `stdio`** thuần thư viện chuẩn Python kết nối trực tiếp
với bảng Kanban thật (`app/factory.py`), Skill triage (`skills/request-triage/scripts/triage.py`)
và chuẩn kỹ thuật (`data/seed/standards.md`).

## Nội dung thư mục `submissions/t02/`

- [`architecture.md`](./architecture.md) — vai trò Host/Client/Server, JSON-RPC 2.0, phân biệt `tools`/`resources`/`prompts`, client primitives (`sampling`/`roots`/`elicitation`), bảng chọn `stdio` vs Streamable HTTP.
- [`evidence/stdio-client-trace.json`](./evidence/stdio-client-trace.json) — log thật `mcp_server/client.py` gọi `mcp_server/server.py` qua `stdio`: `initialize`, `tools/list` (6 tools), `resources/list` + `resources/read`, `prompts/list` + `prompts/get`, và batch song song `tool_use → tool_result` khớp đúng `tool_use_id`.

## Chạy thử trực tiếp

```bash
python3 mcp_server/server.py --role reader
python3 -m unittest discover -s mcp_server/tests -v
```
