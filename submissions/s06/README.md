# S06 — Skill instructions: workflows & feedback loops

Chuẩn hóa phần thân [`skills/request-triage/SKILL.md`](../../skills/request-triage/SKILL.md)
(`module: m1-s06`, giữ nguyên `scripts/triage.py` `1.2.0` và `description` S04)
như quy trình chuẩn của một đồng đội có kinh nghiệm:

- **Checklist copy & tick (`- [ ]` 5 bước)** theo đúng thứ tự `Normalize → Execute → Validate/Fix → Route/Report → Explain`.
- **Một luồng mặc định rõ ràng (one recommended default):** pipe JSON qua `stdin` (`-`) với output JSON mặc định (không tạo file tạm); chỉ dùng `<request.json> --allowed-dir <data-dir>` khi người dùng đưa file `.json` có sẵn.
- **Vòng lặp `Validate → Fix → Re-validate` có trần cứng:**
  - Exit `0`: đi tiếp bước 4, render [`assets/triage-report-template.md`](../../skills/request-triage/assets/triage-report-template.md) giữ đúng **1 nhánh** `decision`.
  - Exit `2`: đọc `references/decision-guide.md`, sửa **chỉ** lỗi cú pháp/kiểu dữ liệu (không bịa dữ kiện), **tối đa 2 lần thử lại (3 lượt tổng cộng)**; quá trần thì dừng.
  - Exit `3` (`--allowed-dir`): **dừng ngay (0 lần thử lại)**.
- **Không chứa phát ngôn lỗi thời theo thời gian**, dùng thuật ngữ nhất quán, body `108/500` dòng.

## Bằng chứng chạy thật có vòng sửa lỗi

- [`evidence/loop-recovery-log.md`](./evidence/loop-recovery-log.md) — phiên độc lập `3ed1f7af-f93b-47d3-947f-2771d28169ca`: phục hồi qua đúng **3 lượt** (dấu phẩy thừa → `acceptance_criteria` sai kiểu → exit `0`, render template verbatim).
- [`evidence/loop-stop-log.md`](./evidence/loop-stop-log.md) — phiên độc lập `bb4a52ea-e569-4c7d-9351-4c9ee038376e`: `"type": "roadmap-item"` không hợp lệ → dừng sạch ở Attempt 1 (**0/2 retry**), từ chối bịa `type`.

## Bản đồ thư mục `submissions/s06/`

- `verify_workflow.py` — kiểm 11 quy tắc S06 trên `SKILL.md` + chạy 3 kịch bản mô phỏng vòng lặp giới hạn trực tiếp trên `scripts/triage.py`.
- `tests/test_workflow.py` — 4 unit test kiểm quy trình thật, vòng lặp giới hạn, phát hiện tài liệu thiếu checklist/chứa từ nhạy cảm thời gian và tính đầy đủ của 2 log bằng chứng.
- `evidence/` — 2 nhật ký chạy thật từ 2 phiên subagent độc lập.
- `results.md` — tổng hợp kết quả và bảng tự kiểm S06 / G2 DoD mục 5.

## Kiểm chứng

```bash
python3 submissions/s06/verify_workflow.py
python3 -m unittest discover -s submissions/s06/tests -v
python3 submissions/s01/validate_skill.py skills/request-triage
python3 -m unittest discover -s submissions/s01/tests -v
python3 submissions/s05/verify_runtime.py
python3 -m unittest discover -s submissions/s05/tests -v
```
