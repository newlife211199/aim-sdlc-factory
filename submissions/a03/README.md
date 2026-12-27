# A03 — Agent evaluation (`pass@k` vs `pass^k`)

- Bộ **10 nhiệm vụ đại diện** ([`eval-tasks.json`](./eval-tasks.json)) tách rõ `capability` (`E01`–`E02`) và `regression` (`E03`–`E10`, ánh xạ trực tiếp từ bảng phân loại lỗi A08).
- Grader hoàn toàn xác định bằng code (`StopReason`, `failure_classes`, kiểm chứng SQLite trực tiếp không đụng `LoopGuard`) + safety grader kiểm `unapproved_irreversible_actions`.
- Kết quả chạy 3 trial (`k=3`) tại [`evidence/eval-results.json`](./evidence/eval-results.json):
  - `pass@3 = 1.0` (10/10 tác vụ đạt ít nhất 1 lần).
  - `pass^3 = 0.9` (9/10 tác vụ đạt cả 3/3 lần; `E10` cố ý chèn 1 trial lỗi để minh họa khác biệt `pass@k` vs `pass^k`).
  - `unapproved_irreversible_actions = 0`.
- **Ghi chú trung thực:** đây là harness ngoại tuyến deterministic/fault-injected (không gọi API LLM trả phí).
