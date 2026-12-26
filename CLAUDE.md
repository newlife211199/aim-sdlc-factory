# AIM SDLC Factory — hướng dẫn làm việc

## Mục đích

Bảng Kanban SDLC thật dùng xuyên suốt lộ trình AIM. Mỗi module bổ sung
một lớp năng lực lên cùng bảng này; không đổi domain, không viết lại từ
đầu. Sản phẩm là bảng thật dùng được: không tự sinh kết quả
build/kiểm thử/review, không nút chết, mọi thao tác ghi dữ liệu thật.

## Nguyên tắc không đổi

1. **Mới hoàn toàn**: không sao chép code/dữ liệu/cấu hình từ project local
   đã làm. Dữ liệu mẫu chỉ nằm trong `data/seed/`, gắn nhãn rõ và xóa được.
2. **Code xác định giữ quyết định**: chấm điểm, định tuyến, validate và
   kiểm tra cổng do code xử lý. Model chỉ làm rõ, soạn thảo và giải thích.
3. **Cổng người là thật**: quyết định `human` không được tự động bỏ qua,
   không được hạ điểm rủi ro bằng cách diễn đạt lại yêu cầu. Duyệt/trả lại
   phải ghi tên người duyệt và ghi chú vào lịch sử thẻ.
4. **Kết quả thật do người ghi**: build/kiểm thử/review chỉ ghi nhận điều
   người dùng nhập (nhánh, link PR, đạt/không đạt, quyết định review).
   Hệ thống không tự sinh kết quả thành công.
5. **Không khóa vào API trả phí**: test và eval chạy ngoại tuyến, không
   cần khóa API; prompt đưa cho model bằng sao chép/dán hoặc provider
   interface ở module sau.
6. **Mỗi module một mốc**: hoàn thành module thì cập nhật
   `docs/aim-progress.md`, `CHANGELOG.md` và gắn tag `module-<n>-v1`.

## Quy ước

- Python 3.10+ thư viện chuẩn; thêm phụ thuộc phải ghi lý do vào
  `docs/decisions/`.
- Test chạy bằng `python3 -m unittest discover -s app/tests -v` và
  `python3 -m unittest discover -s skills/request-triage/tests -v`.
- Tài liệu và giao diện bằng tiếng Việt; mã cột/quyết định giữ tiếng Anh
  (`intake`, `spec`, `build`, `needs-info`, `spec-review`, `ready-for-spec`).
