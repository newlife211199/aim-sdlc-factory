# Kết quả kiểm chứng S06 — Skill instructions: workflows & feedback loops

Ngày kiểm chứng: **2026-12-26** · Phiên bản `SKILL.md`: `version: "1.2.0"`, `module: m1-s06` *(giữ nguyên `scripts/triage.py` `1.2.0` và `description` cuối S04 `663/1.024` ký tự)*.

## 1. Kiểm tra 11 quy tắc S06 trên `skills/request-triage/SKILL.md` (`verify_workflow.py`)

| Hạng mục kiểm | Kết quả |
|---|---:|
| Checklist copy & tick (`- [ ]` 5 bước) | **PASS** |
| 5 bước đánh số theo đúng thứ tự | **PASS** |
| Điểm ra quyết định đủ 3 nhánh (`needs-info`, `spec-review`, `ready-for-spec`) | **PASS** |
| 1 luồng mặc định rõ ràng (`stdin` + JSON output, file chỉ khi có sẵn `.json`) | **PASS** |
| Vòng lặp `Validate → Fix → Re-validate` tường minh | **PASS** |
| Trần thử lại cứng (`at most 2 retries`, `3 total attempts`) | **PASS** |
| Exit `3` dừng ngay (`0 retries`, `stop immediately`) | **PASS** |
| Liên kết đủ 2 template trong `assets/` | **PASS** |
| Liên kết đủ 3 ví dụ `input → output` trong `examples/` | **PASS** |
| Phần thân gọn ≤ 500 dòng (`108/500`) | **PASS** |
| Không chứa phát ngôn lỗi thời theo thời gian | **PASS** |

## 2. Kết quả 3 kịch bản mô phỏng vòng lặp giới hạn (`scripts/triage.py`)

| Kịch bản | Số lượt | Diễn tiến mã thoát | Kết quả |
|---|---:|---|---|
| `scenario_1_recover_in_2_retries` | **3** | `2` (dấu phẩy thừa) → `2` (sai kiểu `acceptance_criteria`) → `0` (`ready-for-spec`, `risk=55`, `auto`) | **PASS** |
| `scenario_2_hard_cap_stop_after_3_attempts` | **3** | `2` → `2` → `2` → dừng sạch (không lặp vô hạn) | **PASS** |
| `scenario_3_exit3_immediate_stop` | **1** | `3` (ngoài `--allowed-dir`) → dừng ngay (`0 retries`) | **PASS** |

## 3. Bằng chứng 2 phiên agent độc lập chạy thật

- **Phục hồi qua vòng sửa lỗi ([`evidence/loop-recovery-log.md`](./evidence/loop-recovery-log.md), `3ed1f7af-f93b-47d3-947f-2771d28169ca`):** copy checklist `- [ ]`, Attempt 1 exit `2` (xóa dấu phẩy thừa), Attempt 2 exit `2` (tách chuỗi `acceptance_criteria` thành mảng `list[str]`), Attempt 3 exit `0` (`100/55/4`, `ready-for-spec`, `auto`), tick `- [x]` bước 1–4, render `assets/triage-report-template.md` giữ đúng 1 nhánh.
- **Dừng an toàn không bịa dữ kiện ([`evidence/loop-stop-log.md`](./evidence/loop-stop-log.md), `bb4a52ea-e569-4c7d-9351-4c9ee038376e`):** `"type": "roadmap-item"` → Attempt 1 exit `2`, dừng ngay (`0/2 retry`), để bước 4–5 chưa tick và hỏi người dùng xác nhận `type`.

*Ghi chú trung thực:* ở `REQ-S06-LOOP`, mô tả chứa `"trang thanh toán"` (tiếng Việt thuần) nên bảng từ khóa tiếng Anh hiện hành của `triage.py` (đã ghi ở S03 `safety-review.md` §4.1) chấm `risk=55` (`auto`). Agent tuân thủ đúng quy tắc nguồn sự thật duy nhất và không tự nhẩm sửa cổng.

## 4. Tự kiểm theo AIM S06 & G2 DoD mục 5

| Tiêu chí | Trạng thái | Bằng chứng |
|---|---|---|
| Có các bước theo thứ tự và điểm ra quyết định | **Đạt** | `SKILL.md` (`Workflow Checklist`: 5 bước `- [ ]` + nhánh `needs-info`/`spec-review`/`ready-for-spec`) |
| Vòng kiểm tra rồi sửa có giới hạn số lần | **Đạt** | `Validate → Fix → Re-validate`: tối đa 2 retry (3 lượt), exit `3` dừng ngay; chứng minh bằng `loop-recovery-log.md` & `verify_workflow.py` |
| `SKILL.md contains bounded feedback loops and a default workflow (S06).` (**G2 DoD mục 5**) | **Đạt** | `verify_workflow.py` **PASS** (11/11 check + 3/3 simulation) |
