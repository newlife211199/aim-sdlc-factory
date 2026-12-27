# T01 — Tool schemas & tool-selection evaluation

Định nghĩa **6 tool MCP** với JSON Schema nghiêm ngặt (`additionalProperties: false`,
mỗi tool đúng 1 ý định người dùng, phân trang `limit`/`offset` cho danh sách,
`idempotency_key` bắt buộc cho thao tác ghi, và dùng **`tool_choice: "auto"`** kèm
chế độ strict schema tương thích với các model không hỗ trợ forced tool choice) tại
[`mcp_server/schemas.py`](../../mcp_server/schemas.py).

## Danh sách tool

| Tool | Ý định | Ghi / Phá hủy | Phân trang / Idempotency | Quyền mặc định (`reader`) |
|---|---|---|---|---|
| `triage_request` | Chấm điểm & định tuyến yêu cầu bằng script xác định | Chỉ đọc | — | `allow` |
| `get_request` | Tra 1 thẻ yêu cầu trên bảng Kanban | Chỉ đọc | — | `allow` |
| `list_requests` | Duyệt danh sách thẻ có lọc | Chỉ đọc | `limit` 1–20, `offset` ≥ 0 | `allow` |
| `search_standards` | Tìm chuẩn kỹ thuật (`SPEC-01`..`REL-01`) | Chỉ đọc | `limit` 1–10 | `allow` |
| `move_request` | Chuyển thẻ sang cột kề qua kiểm cổng backend | Ghi | `idempotency_key` bắt buộc | `ask` |
| `delete_request` | Xóa vĩnh viễn thẻ | Phá hủy | `idempotency_key` bắt buộc | **`deny`** |

## Nội dung thư mục `submissions/t01/`

- `evidence/valid-and-error-calls.json` — log thật qua MCP stdio: 1 lần gọi đúng (`get_request`), 1 lỗi validation (`isError: true`, `retryable: true`, nêu rõ lỗi `enum` + trường thừa), 1 lỗi `unknown_tool`.
- `tool-selection-cases.json` — 20 prompt song ngữ EN/VI có nhãn phủ cả 6 tool và nhánh `none`.
- `evidence/tool-selection-predictions.json` — dự đoán thật từ 2 phiên model độc lập ẩn nhãn.
- `evaluate_selection.py` — chấm độ chính xác chọn tool và tỉ lệ tham số hợp lệ theo schema.
- `tests/test_selection.py` — unit test kiểm evaluator và kết quả thật.
- `results.md` — báo cáo kết quả T01.

## Kiểm chứng

```bash
python3 submissions/t01/evaluate_selection.py
python3 -m unittest discover -s submissions/t01/tests -v
python3 -m unittest discover -s mcp_server/tests -v
```
