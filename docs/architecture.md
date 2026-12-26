# Kiến trúc bảng Kanban SDLC

## Cột và cổng

```text
Mới / Thiếu thông tin → Viết spec → [Chờ duyệt spec] → Đang làm
  → Kiểm thử → Review → [Chờ release] → Đã release
```

- **Mới / Thiếu thông tin**: thẻ chưa đủ dữ liệu theo triage; bổ sung
  thông tin mới đi tiếp được.
- **Triage** (Module 1): script xác định chấm độ đầy đủ và rủi ro, quyết
  định `needs-info`, `spec-review` hoặc `ready-for-spec`.
- **Viết spec**: spec sửa/lưu thật trên thẻ; bản nháp ghép xác định từ
  dữ liệu thẻ. Rủi ro thấp đi thẳng sang Đang làm, rủi ro cao dừng ở cột
  Chờ duyệt spec.
- **Chờ duyệt spec**: người duyệt ghi tên + ghi chú để duyệt hoặc trả lại.
- **Đang làm**: ghi build thật (nhánh/link PR) mới sang Kiểm thử được.
- **Kiểm thử**: ghi kết quả đạt/không đạt thật; không đạt thẻ quay về
  Đang làm.
- **Review**: người review ghi quyết định thật; yêu cầu sửa thẻ quay về
  Đang làm và kết quả kiểm thử cũ hết hiệu lực.
- **Chờ release**: chỉ duyệt release được khi kiểm thử đạt, review duyệt
  và (nếu rủi ro cao) đã qua cổng duyệt spec; người duyệt ghi tên + ghi chú.
- Kéo thả thẻ luôn qua kiểm tra backend: không nhảy cóc qua cổng, kéo
  lùi qua cổng làm kết quả phía sau cổng hết hiệu lực.

## Prompt, Skill, Agent trong project này

- **Prompt**: chỉ dẫn dùng một lần, ví dụ prompt P01 trích acceptance
  criteria ra JSON — đã gắn thẳng vào chi tiết thẻ, output dán vào được
  backend validate theo schema trước khi lưu.
- **Skill**: quy trình đóng gói dùng lại được — `request-triage` gồm
  `SKILL.md`, script chấm điểm, ví dụ và test.
- **Agent** (Module 3): vòng lặp quan sát–suy luận–hành động thao tác trên
  cùng bảng này qua tool, vẫn bị giới hạn vòng lặp và cổng người.

## Ranh giới an toàn

Model không tự tính điểm, không tự duyệt cổng người, không tự merge và
không thực thi thao tác phá hủy. Mọi thao tác ghi phải có validation và
phê duyệt của người khi rủi ro cao.
