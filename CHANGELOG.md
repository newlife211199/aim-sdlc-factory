# Changelog

## Unreleased — Module 1

- Đổi hướng thành bảng Kanban SDLC thật (26/12/2026): kéo thả thẻ qua
  cột có kiểm tra cổng, thẻ có người phụ trách/ưu tiên/hạn chót, spec
  sửa/lưu thật, tiêu chí nghiệm thu bằng prompt P01 với validate JSON
  theo schema, cổng duyệt ghi tên người duyệt + ghi chú, build/kiểm
  thử/review ghi kết quả thật do người nhập, dữ liệu mẫu gắn nhãn và
  xóa được. DB bản cũ tự migration và gỡ kết quả tự sinh của bản cũ.
- Nâng cấp trọn gói P01 Instruction & context design (26/12/2026):
  - Prompt tách rõ `<system_prompt>`, `<instructions>`, `<output_schema>`
    và `<request_data>` bằng thẻ XML, gồm 10 ràng buộc kèm lý do.
  - Thay 5 đầu vào mớm sẵn bằng 5 yêu cầu thực tế (`REQ-001`..`REQ-005`:
    ticket Jira/Slack, email khách hàng mơ hồ, PRD auth/payment, bug
    report có trao đổi Dev/PM, RFC migration xóa dữ liệu production kèm
    ghi chú prompt injection).
  - Chạy thật 5 phiên model độc lập (không tool, không thấy
    `ground-truth.json`), lưu nguyên văn JSON output; 5/5 đạt `validate.py`.
  - Viết lại `validate.py` và bộ `unittest` (`submissions/p01/tests/test_validate.py`,
    16 test) kiểm tra JSON thô không fence, schema, verbatim `source_quote`,
    độ phủ tiêu chí 1-1, chặn ngoài phạm vi/mơ hồ/injection và bắt khoảng
    trống thông tin.
  - Đồng bộ `app/factory.py` dùng prompt XML mới, tự escape thẻ
    `</request_data>` trong dữ liệu thẻ, chuẩn hóa khoảng trắng khi đối
    chiếu `source_quote` và chặn trùng nội dung `criterion`.
- Ứng dụng chạy được bằng `./run.sh`: bảng cột trạng thái, API, SQLite,
  tạo/sửa/xóa yêu cầu, triage, cổng duyệt và lịch sử từng thẻ.
- Dựng repo AIM SDLC Factory dùng xuyên suốt AIM.
- Skill `request-triage` kèm script chấm độ đầy đủ/rủi ro/ước lượng và
  quyết định cổng duyệt, test tự động, ví dụ mẫu và dữ liệu mẫu.
- Tài liệu ánh xạ checkpoint AIM → artifact, rubric eval Module 1.
