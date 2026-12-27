# Mini Video Factory (`aim-sdlc-factory`) — hướng dẫn làm việc

## Mục đích

**Mini Video Factory** là ứng dụng open-source self-hosted nhận 1 yêu cầu tạo video, tách thành `1..5` dự án con (`data/projects/VID-xxx/`) và chạy qua pipeline 7 bước (`decompose → script → scenes → voice → render → qc → human review`), kèm giao diện web tối giản (`app/static/index.html`), HTTP server (`app/server.py`) và MCP server (`mcp_server/server.py`).

## Nguyên tắc không đổi

1. **Viết mới 100% — không sao chép code từ project khác**: ý tưởng luồng video và CLI provider chỉ mang tính tham khảo; toàn bộ mã nguồn, template, dữ liệu và cấu hình phải tự viết mới.
2. **Code xác định giữ quyết định & mọi cổng**: validate JSON schema, sanitize SVG, đo QC bằng `ffprobe`, khóa trạng thái và kiểm tra chuyển bước do code Python xác định xử lý; model AI chỉ soạn thảo kịch bản/SVG và không tự vượt cổng.
3. **Cổng người thật là thật**: trạng thái `approved` chỉ mở khi `qc.passed == true` và người duyệt ghi đầy đủ `reviewer` + `note`. Lỗi hay thiếu công cụ phải hiện rõ (`failed`, lỗi cụ thể), không im lặng bịa kết quả.
4. **Lọc bí mật trước khi lưu/trả ra**: mọi log, trace MCP, thông báo lỗi hoặc output của `doctor` đều phải đi qua lớp lọc bí mật (`app/secrets.py`, `scrub_secrets()` trong `mcp_server/permissions.py`), không bao giờ làm rò rỉ API key hay token.
5. **Python 3.9+ stdlib core, không khóa API trả phí**: lõi ứng dụng và bộ test chạy bằng thư viện chuẩn Python (test/eval chạy ngoại tuyến với provider `mock`); `cairosvg` và `edge-tts` là phụ thuộc tùy chọn trong `requirements-optional.txt`.
6. **Giữ nguyên snapshot lịch sử AIM**: không sửa `submissions/`, `skills/request-triage/`, `data/seed/`, `evals/` khi phát triển Mini Video Factory.

## Quy ước

- Test chạy bằng:
  - `python3 -m unittest discover -s app/tests -v`
  - `python3 -m unittest discover -s mcp_server/tests -v`
  - `python3 -m unittest discover -s skills/request-triage/tests -v`
- Tài liệu và giao diện bằng tiếng Việt; tên file, biến môi trường, enum trạng thái/bước/mode (`queued`, `scripting`, `scenes`, `voicing`, `rendering`, `qc`, `in_review`, `approved`, `rework`, `failed`, `card`, `svg`) giữ tiếng Anh.
- Thay đổi kiến trúc/phạm vi phải ghi vào `docs/decisions/` và cập nhật `CHANGELOG.md`, `docs/aim-progress.md`.
