# Threat Model & Permission Boundary — `aim-sdlc-factory-mcp` (T03)

Tài sản cần bảo vệ: dữ liệu thẻ Kanban (`data/factory.db`), chuẩn kỹ thuật,
tính toàn vẹn của cổng duyệt người (`GATE-01`), và mọi thông tin nhạy cảm
không được phép xuất hiện trong trace.

## 1. Luật quyền `allow` / `ask` / `deny` (chính sách tại `mcp_server/policies/permissions.json`)

| Vai trò | `allow` (tự động) | `ask` (cần người duyệt) | `deny` (cấm cứng) |
|---|---|---|---|
| **`reader` (mặc định)** | `triage_request`, `get_request`, `list_requests`, `search_standards` | `move_request` | `delete_request` |
| **`operator`** | 4 tool đọc + `move_request` *(vẫn qua kiểm cổng backend)* | — | `delete_request` |
| **Mọi vai trò (hard-deny)** | — | — | `approve_human_gate`, `bypass_human_gate`, `merge_pull_request`, `execute_migration`, `drop_database` |

Quy tắc fail-closed: vai trò lạ hoặc tool không liệt kê trong policy đều bị từ chối (`permission_deny`).

## 2. Phân tích mối đe dọa & biện pháp giảm thiểu

| Mối đe dọa | Rủi ro | Biện pháp cưỡng chế bằng code |
|---|---|---|
| **Xóa dữ liệu trái phép (destructive call)** | Model bị prompt injection hoặc hiểu nhầm gọi `delete_request` | `reader` và `operator` đều `deny` ở server (`isError: true`, `code: "permission_deny"`, `retryable: false`) |
| **Bỏ qua cổng người (`GATE-01`)** | Gọi `move_request` nhảy thẳng sang `build`/`released` | Server chỉ bọc `Factory.move()` — backend vẫn kiểm đủ cổng; không phơi bày tool duyệt cổng người |
| **Confused deputy / token passthrough** *(khi lên HTTP)* | Server chuyển tiếp token của client sang dịch vụ khác | `oauth_remote_guidance`: bắt buộc **OAuth 2.1**, **audience binding** khớp đúng URI server, **`token_passthrough_allowed: false`** |
| **Lộ credential trong log/trace/resource/prompt** | Token (`Bearer`, `gho_*`, `sk-*`, `AIza*`) hoặc trường `password`/`api_key` lọt vào JSONL trace, `resources/read`, `prompts/get` | `scrub_secrets()` lọc đệ quy cả **output tool**, **`resources/read`**, **`prompts/get`** lẫn **audit trace** thành `[REDACTED]` |
| **Vòng lặp vô hạn (denial of wallet / DoS)** | Model lặp liên tiếp hoặc xen kẽ (`A → B → A → B`) | `LoopGuard(max_identical=3, window_size=10)` chặn lời gọi trùng thứ 4 trong cửa sổ trượt (`code: "loop_guard"`, `retryable: false`) |
| **Trùng lặp ghi khi retry / restart** | Retry `move_request` hoặc khởi động lại server chạy 2 lần | `IdempotencyStore(db_path)` lưu bền vững trong bảng SQLite `mcp_idempotency` (key + SHA-256 hash args): replay kết quả cũ hoặc trả `isError: true` khi conflict |
| **Tool poisoning / response không tin cậy** | Nội dung mô tả thẻ/tài liệu chứa prompt injection | Xem mọi kết quả tool là dữ liệu không tin cậy; server chỉ thực thi tool theo allow-list, model không tự sinh quyền |

## 3. Chính sách thử lại theo loại lỗi (`m3-tool-mcp.html`)

- **Lỗi tạm thời** (`429`, `529`, `5xx`, timeout — khi dùng HTTP): exponential backoff + jitter, tôn trọng `retry-after`, tối đa `3` lần.
- **Lỗi validation schema** (`code: "validation_error"`): trả `isError: true` kèm lý do cụ thể (`retryable: true`), model sửa tối đa `2` lần.
- **Lỗi quyền/xác thực** (`permission_deny`, `permission_ask`): **0 lần thử lại (`retryable: false`)**, dừng và báo người dùng.
