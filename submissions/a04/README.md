# A04 — Agent runtime & tool belt

Cấu hình runtime nằm tại [`agent/config.py`](../../agent/config.py) và xuất ra [`runtime-config.json`](./runtime-config.json).

- **Mức tự chủ (`AG 01`):** `L2` (supervised execution) — `mode="plan"` mặc định chỉ đọc (`READ_ONLY_TOOLS`); `mode="execute"` mới thêm `move_request` qua kiểm cổng + duyệt người. Các thao tác phá hủy (`delete_request`, `approve_human_gate`, `bypass_human_gate`, `merge_pull_request`) bị cấm cứng ở cả hai mode.
- **Lý do chọn vòng lặp tự viết thay vì framework ngoài:** repo yêu cầu 0 thư viện bên thứ ba (Python stdlib), ngoại tuyến 100%, kiểm soát minh bạch mọi `StopReason` và gắn trực tiếp `PreToolUse`/`Stop` hook vào `KanbanMCPServer`.
- **Vì sao dùng Agent thay vì workflow cố định:** workflow/prompt đơn đủ cho 1 thẻ (`P01`/`request-triage`), còn điều tra nhiều thẻ, tra chuẩn kỹ thuật, phục hồi khi lỗi tool và giao việc phụ cần vòng lặp có trạng thái + lập kế hoạch lại.
