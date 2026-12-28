# ADR-002 — Chính sách phê duyệt release và kill switch (bản mới — dữ liệu mẫu RAG)

- **Ngày ban hành:** 2026-12-20
- **Trạng thái:** Accepted (supersedes ADR-001)

## Quyết định (hiện hành)

Mọi thay đổi trước khi release (kể cả rủi ro thấp và trung bình) đều phải có
kết quả kiểm thử đạt thật, quyết định review thật, người phụ trách rõ ràng
và ghi chú kế hoạch rollback (`REL-01`). Đối với thay đổi rủi ro cao, bắt
buộc qua cổng `GATE-01` và khai báo cờ `kill_switch` có thể tắt nhanh không
cần redeploy. Chu kỳ gom release chuyển sang theo từng thẻ hoặc hằng tuần
thay vì gom cuối tháng như ADR-001.
