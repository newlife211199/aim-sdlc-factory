# Chuẩn kỹ thuật của bảng

Chuẩn áp dụng cho mọi thẻ trên bảng; đồng thời là nguồn RAG của Module 3.

## SPEC-01 — Yêu cầu đủ điều kiện viết spec

Một yêu cầu phải nêu rõ vấn đề, giá trị cho người dùng, ít nhất hai tiêu chí
nghiệm thu kiểm chứng được, ràng buộc phạm vi và khu vực bị ảnh hưởng.
Thiếu một trong các mục trên thì quay lại intake thay vì đoán.

## GATE-01 — Cổng người bắt buộc

Thay đổi liên quan xác thực, thanh toán, phân quyền, migration, xóa dữ liệu
hoặc production phải có người duyệt spec trước khi build và người duyệt
trước khi release. Model không được tự bỏ qua cổng này.

## TEST-01 — Cổng kiểm thử

Mọi thay đổi phải có kiểm thử tự động cho hành vi mới và trường hợp biên.
Kết quả kiểm thử ghi thật do người chạy; nhận xét của model chỉ là
thông tin hỗ trợ review, không thay kết quả thật.

## REL-01 — Rollback

Thay đổi rủi ro cao phải kèm kế hoạch rollback và điều kiện kích hoạt
rollback trước khi release.
