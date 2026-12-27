# T02 — MCP architecture

MCP server **JSON-RPC 2.0 `stdio`** thuần thư viện chuẩn Python kết nối trực tiếp
với bảng Kanban thật (`app/factory.py`), Skill triage (`skills/request-triage/scripts/triage.py`)
và chuẩn kỹ thuật (`data/seed/standards.md`).

## Nội dung thư mục `submissions/t02/`

- [`architecture.md`](./architecture.md) — vai trò Host/Client/Server, JSON-RPC 2.0, phân biệt `tools`/`resources`/`prompts`, client primitives (`sampling`/`roots`/`elicitation`), bảng chọn `stdio` vs Streamable HTTP.
- [`evidence/stdio-client-demo.png`](./evidence/stdio-client-demo.png) — ảnh minh họa được render nguyên văn từ output thật khi chạy `MCPStdioClient` gọi `mcp_server/server.py --role reader` qua `stdio` (gồm `initialize`, `tools/list`, `resources/list` + `resources/read`, `prompts/list` + `prompts/get`, và batch 3 `tool_result` song song: 1 thành công, 1 `validation_error`, 1 `permission_deny`).
- [`evidence/stdio-client-run.txt`](./evidence/stdio-client-run.txt) — bản text gốc của phiên chạy demo dùng để render ảnh trên.
- [`evidence/stdio-client-trace.json`](./evidence/stdio-client-trace.json) — log thật `mcp_server/client.py` gọi `mcp_server/server.py` qua `stdio`: `initialize`, `tools/list` (6 tools), `resources/list` + `resources/read`, `prompts/list` + `prompts/get`, và batch song song `tool_use → tool_result` khớp đúng `tool_use_id`.

![MCP stdio client demo](./evidence/stdio-client-demo.png)

## Chạy thử trực tiếp

```bash
python3 mcp_server/server.py --role reader
python3 -m unittest discover -s mcp_server/tests -v
```
