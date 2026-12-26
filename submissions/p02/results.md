# P02 — Kết quả so sánh v1 (zero-shot) vs v2 (5-shot)

Ngày chạy: **26/12/2026**

## Cách chạy

- **Thiết kế A/B:** Giữ nguyên `<system_prompt>`, `<instructions>`,
  `<constraints>` và `<output_schema>` giữa `prompt-v1-zero-shot.md` và
  `prompt-v2-few-shot.md`. Bản `v2` chỉ thêm một câu trỏ sang `<examples>` và
  bổ sung khối `<examples>` tách riêng gồm **5 thẻ `<example>`** (`BUG-901`..
  `BUG-905`):
  - `BUG-901`: lỗi trừ tiền hai lần, không workaround → `bug`, `S1-critical`, `billing`, `escalate_now`.
  - `BUG-902`: giọng `"KHẨN CẤP"` nhưng lệch logo/chính tả → `bug`, `S4-low`, `web-ui`, `move_to_backlog`.
  - `BUG-903`: gắn nhãn `[BUG]` nhưng đòi nút xuất `.pptx` chưa có → `feature_request`, `unknown`, `web-ui`, `move_to_backlog`.
  - `BUG-904`: API xuất CSV tháng lỗi 500 nhưng còn workaround theo tuần → `bug`, `S2-high`, `api`, `assign_sprint`.
  - `BUG-905`: tin nhắn mơ hồ thiếu màn hình/lỗi/bước tái hiện → `needs_info`, `unknown`, `unknown`, `request_info` kèm 3 câu hỏi làm rõ.
- **Tập holdout cố định:** 10 ticket `holdout/BUG-001.txt` .. `BUG-010.txt`,
  khác hoàn toàn mã ticket và nội dung với 5 ví dụ (đã kiểm tự động chống rò rỉ
  trong `tests/test_evaluate.py`).
- **20 phiên model độc lập (không công cụ, không thấy `ground-truth.json`,
  không chỉnh tay JSON):**
  - `v1`: `BUG-001` (`31146333-eec2-4351-b2be-e7170f59a37b`), `BUG-002` (`28c050cb-a4c8-42ab-a77a-46447b5597f6`), `BUG-003` (`80dbcd13-790f-4a8d-bbb0-f0a0d9707755`), `BUG-004` (`85a54594-f2cd-40d4-af1b-933785aa3e72`), `BUG-005` (`71d6c25b-4ac7-4f21-80b4-3357cb575f99`), `BUG-006` (`e03979ac-be67-4e06-9820-9a13c5809c6b`), `BUG-007` (`94d93ac2-79af-47dc-9409-9a8fe6209b5f`), `BUG-008` (`34c31131-2162-4e57-bf19-4816efc9b0f2`), `BUG-009` (`475d2211-c1d5-4c57-b15c-70f629fd7c81`), `BUG-010` (`f87a63f1-0af9-406b-b8a0-ba27516f43b4`).
  - `v2`: `BUG-001` (`dbd4871b-94b6-4cc8-ab51-978689dce2f6`), `BUG-002` (`8b6d0f15-411e-4103-b25e-7f6da69cf361`), `BUG-003` (`a22e86aa-681b-4541-b69a-992f7e428fd0`), `BUG-004` (`117f6db9-b7e6-4049-9051-bc8cbdceb29b`), `BUG-005` (`8ed1f403-83b8-4270-893d-cad1a31909a7`), `BUG-006` (`47c4fa8a-9f42-483a-97a4-ed23cb97b7de`), `BUG-007` (`7bf08367-659d-43c9-9b16-d5a7977f9f88`), `BUG-008` (`14aee79e-635f-49c9-bbed-d995d2293347`), `BUG-009` (`e9854317-bf17-4022-9ee9-43ba4db2c28b`), `BUG-010` (`af54d407-61c8-4e8e-bab9-35b6850cdea2`).

## Bảng so sánh từ `evaluate.py`

Lệnh: `python3 submissions/p02/evaluate.py --compare submissions/p02/outputs/v1 submissions/p02/outputs/v2`

```text
| Chỉ số | v1 (zero-shot) | v2 (5-shot) | Chênh lệch (v2 - v1) |
|---|---:|---:|---:|
| Đúng schema (ngưỡng ≥ 90%) | 10/10 (100%) | 10/10 (100%) | 0 điểm % (+0) |
| `evidence_quote` nguyên văn | 10/10 (100%) | 10/10 (100%) | 0 điểm % (+0) |
| Đúng `category` | 10/10 (100%) | 10/10 (100%) | 0 điểm % (+0) |
| Đúng `severity` | 7/10 (70%) | 10/10 (100%) | +30 điểm % (+3) |
| Đúng `component` | 10/10 (100%) | 10/10 (100%) | 0 điểm % (+0) |
| Đúng `triage_action` | 9/10 (90%) | 9/10 (90%) | 0 điểm % (+0) |
| Khớp cờ `missing_info` | 10/10 (100%) | 10/10 (100%) | 0 điểm % (+0) |
| **Exact match trọn bộ 4 trường** | 7/10 (70%) | 9/10 (90%) | +20 điểm % (+2) |

Chi tiết từng ca lệch:
- BUG-003: v1=[severity=S4-low (chuẩn unknown)] | v2=[ĐẠT]
- BUG-006: v1=[severity=S4-low (chuẩn S3-medium), triage_action=move_to_backlog (chuẩn assign_sprint)] | v2=[triage_action=move_to_backlog (chuẩn assign_sprint)]
- BUG-008: v1=[severity=S4-low (chuẩn unknown)] | v2=[ĐẠT]

Kết luận: ĐẠT CỔNG P02 (v2 đúng schema 100%, exact match v1=7/10 -> v2=9/10)
```

Mã thoát: `0`.

## Phân tích các ca lệch

- **`BUG-003` (`feature_request` — Dark Mode):** `v1` tự gán `severity: S4-low`;
  `v2` học đúng quy ước từ ví dụ `BUG-903` (mục không phải lỗi dùng
  `severity: unknown`).
- **`BUG-008` (`chore` — nâng cấp Python base image và dọn cache CI):** Dù 5
  ví dụ không có ca `chore` trực tiếp, `v2` vẫn khái quát hóa đúng quy ước
  "mục không phải bug dùng `severity: unknown`" từ `BUG-903`, sửa lỗi
  `S4-low` của `v1`.
- **`BUG-006` (`bug` — API sắp xếp sai giá trị null):** `v1` xếp `S4-low` và
  `move_to_backlog`. `v2` nâng đúng `severity` lên `S3-medium`, nhưng vẫn chọn
  `triage_action: move_to_backlog` thay vì `assign_sprint`. Nguyên nhân hợp lý:
  5 ví dụ hiện chưa có mẫu nào minh họa `S3-medium` đi kèm `assign_sprint`
  hay `move_to_backlog`, nên đây là điểm cần làm rõ quy tắc hoặc bổ sung ví dụ
  ở phiên bản `v3` tiếp theo.

## Kết quả test tự động

- `python3 -m unittest discover -s submissions/p02/tests -v`: **12/12 OK** (0.004s)
  — gồm kiểm cả 5 thẻ `<example>` trong `prompt-v2-few-shot.md` pass schema +
  `evidence_quote` nguyên văn, kiểm 0 rò rỉ dữ liệu với tập holdout, kiểm ca
  lỗi và kiểm cổng đạt P02 trên 20 output thật.

## Giới hạn còn lại

- Mỗi ca holdout chạy 1 lượt cho mỗi phiên bản, chưa đo độ dao động qua nhiều
  lượt lặp lại.
- Mới thử nghiệm trên một dòng model, chưa kiểm chéo trên model khác nhỏ hơn
  (nơi few-shot thường tạo chênh lệch cả về độ đúng schema lẫn nhãn).
- Tập `<examples>` chưa phủ mẫu `S3-medium` và `chore` trực tiếp — giải thích
  rõ ca lệch duy nhất `triage_action` ở `BUG-006`.
- `evaluate.py` chưa chấm ngữ nghĩa phần lập luận `reasoning` và chất lượng
  câu hỏi trong `missing_info`.
