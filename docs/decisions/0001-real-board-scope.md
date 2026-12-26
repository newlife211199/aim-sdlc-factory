# 0001 — Phạm vi bảng Kanban SDLC thật

Ngày: 2026-12-25, cập nhật đổi hướng 2026-12-26

## Quyết định

Dựng mới một repo duy nhất, **AIM SDLC Factory**: bảng Kanban quản lý yêu
cầu phần mềm dùng thật, đi xuyên suốt các module AIM. Không tái sử dụng
code, dữ liệu hay cấu hình của project local đã làm; không phụ thuộc API
trả phí.

Ngày 26/12/2026 Hoang chốt đổi hướng: làm bảng Kanban thật, bỏ mọi phần
tự sinh kết quả. Build/kiểm thử/review chỉ ghi kết quả thật do người
nhập; cổng duyệt ghi tên người duyệt và ghi chú; dữ liệu mẫu gắn nhãn rõ
và xóa được để bắt đầu bảng trống dùng thật.

## Lý do

- Một sản phẩm lõi (bảng có cột và cổng duyệt) đủ giàu cho prompt, Skill,
  MCP, Agent, RAG, workflow và portfolio mà không đổi domain.
- Quyết định quan trọng đo được bằng code xác định và eval, không chỉ bằng
  cảm nhận về chất lượng văn bản model sinh ra.
- Bảng thật dùng được ngay cho công việc, đồng thời là bằng chứng học tập
  xuyên suốt khóa.

## Hệ quả

Mỗi module chỉ thêm một lớp và một mốc version. Tính năng ngoài bảng
(many-project, tự động merge, tự chạy migration) bị loại khỏi phạm vi
cho đến khi có quyết định mới ghi tại đây.
