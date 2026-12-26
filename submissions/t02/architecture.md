# Kiến trúc MCP — AIM SDLC Factory (T02)

## 1. Vai trò Host / Client / Server

```text
+-------------------------------------------------------------------+
| Host (Agent App / IDE / Runtime)                                  |
|  - Quản lý LLM, vòng lặp tool_use -> tool_result, UX duyệt quyền  |
|  +---------------------------+                                    |
|  | MCP Client (client.py)    |  JSON-RPC 2.0 (stdio pipe)         |
|  +-------------+-------------+                                    |
+----------------|--------------------------------------------------+
                 | stdin / stdout (logs -> stderr / trace.jsonl)
                 v
+-------------------------------------------------------------------+
| MCP Server: aim-sdlc-factory-mcp (mcp_server/server.py)           |
|  - Khởi tạo & thương lượng capability (initialize, 2024-11-05)    |
|  - Server-side auth (allow / ask / deny) + loop guard + scrubbing |
|  - Strict JSON Schema validation + IdempotencyStore               |
|  - Server primitives: tools (6) | resources (3+) | prompts (2)    |
|  - Gọi app/factory.py (SQLite), triage.py, data/seed/standards.md |
+-------------------------------------------------------------------+
```

## 2. Phân biệt 3 primitive của MCP Server

| Primitive | Ai kiểm soát | Mục đích trong repo này | Ví dụ đã cài |
|---|---|---|---|
| **`tools`** | Model đề xuất gọi (qua host duyệt) | Thao tác tính toán hoặc ghi có side-effect | `triage_request`, `get_request`, `list_requests`, `search_standards`, `move_request`, `delete_request` |
| **`resources`** | Ứng dụng / Host đọc theo URI | Ngữ cảnh chỉ đọc, có `mimeType` | `aim://board/state`, `aim://standards/all`, `aim://requests/{id}` |
| **`prompts`** | Người dùng chọn mẫu | Chỉ dẫn tái sử dụng được điền sẵn tham số | `triage-card`, `p01-extract-ac` |

### Client primitives (hiểu để mở rộng ở Module 3+)
- **`sampling`:** server nhờ host/client gọi LLM (chưa bật — tuân thủ nguyên tắc *không gọi API trả phí, không để tool tự lặp gọi model*).
- **`roots`:** client khai báo danh sách thư mục mà server được phép truy cập (tương đương cờ `--allowed-dir` ở S05).
- **`elicitation`:** server hỏi thêm dữ liệu/xác nhận trực tiếp từ người dùng qua host (ứng viên cho luồng duyệt cổng người ở Module 3).

## 3. Khi nào dùng `stdio`, khi nào dùng Streamable HTTP?

| Tiêu chí | **`stdio` (đang dùng ở T02)** | **Streamable HTTP** |
|---|---|---|
| Mô hình triển khai | Chạy cục bộ cùng máy với host (1 tiến trình con) | Dịch vụ từ xa dùng chung cho nhiều user/team |
| Kết nối & framing | `stdin`/`stdout` JSON-RPC 2.0 theo từng dòng | HTTP POST/GET (hỗ trợ SSE streaming) |
| Xác thực | Cô lập tiến trình + quyền user local + policy file | Bắt buộc **OAuth 2.1**, audience binding, TLS |
| Độ trễ & vận hành | Rất thấp, không mở cổng mạng, ngoại tuyến 100% | Cần giám sát, rate limit, TLS, rotate token |
| Khi nào chọn | Công cụ nội bộ repo, CLI/IDE, phát triển ngoại tuyến | Connector enterprise chia sẻ qua mạng |

## 4. Giao thức & vòng đời `tool_use → tool_result`

1. Client gửi `initialize` → Server trả `protocolVersion: "2024-11-05"` và `capabilities` (`tools`, `resources`, `prompts`).
2. Client gửi notification `notifications/initialized` (không có `id`, server không trả response).
3. Client gọi `tools/list`, `resources/list`, `prompts/list` để khám phá năng lực.
4. Khi model trả về nhiều block `tool_use` song song, client (`execute_tool_uses`) thực thi và **trả toàn bộ `tool_result` cùng nhau** với `tool_use_id` khớp đúng từng lời gọi, lỗi trả `is_error: true` kèm lý do sửa được.
