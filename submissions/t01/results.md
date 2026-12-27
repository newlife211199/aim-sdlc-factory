# Kết quả kiểm chứng T01 — Tool schemas

Ngày kiểm chứng: **2026-12-26** · Công cụ: `mcp_server/schemas.py` (6 tool, `strict_schema_mode: true`, `tool_choice: "auto"`).

## 1. Đánh giá chọn tool & hợp lệ tham số (20 prompt EN/VI, 2 phiên độc lập)

- Phiên Half A: `8270b543-23bd-46b2-900c-d4078b9c06a1`
- Phiên Half B: `f7e1224b-ea3f-4629-87e9-c342eac101cf`

| Chỉ số | Kết quả |
|---|---:|
| Số prompt có nhãn (EN + VI, phủ cả 6 tool + `none`) | **20** |
| Độ chính xác chọn tool | **20/20 (100,0%)** |
| Tỉ lệ tham số hợp lệ theo JSON Schema nghiêm ngặt | **17/17 (100,0%)** |
| Khớp đúng giá trị ngữ nghĩa tham số (`expected_args_subset` / `contains`) | **17/17 (100,0%)** |
| Lỗi chọn nhầm / lỗi schema / lệch ngữ nghĩa | **0** |

## 2. Log lần gọi đúng & trả lỗi (`evidence/valid-and-error-calls.json`)

- **Gọi đúng (`get_request` `REQ-003`):** `isError: false`, trả đủ trạng thái cột, điểm triage, cổng và số mục lịch sử.
- **Gọi lỗi (`triage_request` `type: "epic"`, trường thừa `extra_field`):** `isError: true`, `code: "validation_error"`, `retryable: true`, liệt kê chính xác trường thừa và enum hợp lệ để model tự sửa.
- **Tool lạ (`nonexistent_tool`):** `isError: true`, `code: "unknown_tool"`, liệt kê danh sách tool hợp lệ.

*(Ghi chú: Module 2 trên trang AIM hiện ở trạng thái **`Chưa mở`** nên các artifact `submissions/t01..t03/` sẵn sàng trong repo để nộp ngay khi Module 2 mở.)*
