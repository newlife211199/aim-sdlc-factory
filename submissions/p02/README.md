# P02 — Few-shot examples

So sánh có kiểm soát giữa prompt zero-shot (`v1`) và prompt 5-shot (`v2`) trên
bài toán phân loại bug report và ticket đầu vào cho bảng Kanban SDLC.

- **Kiểm soát biến thí nghiệm:** `v1` và `v2` giữ nguyên `<system_prompt>`,
  `<constraints>`, `<output_schema>` và biên `<bug_report>`. `v2` chỉ bổ sung
  khối `<examples>` tách riêng gồm **5 thẻ `<example>` đa dạng** (`BUG-901`..
  `BUG-905`), khớp hoàn toàn `schema.json` và không trùng tập holdout.
- **Tập holdout cố định:** 10 ticket (`BUG-001`..`BUG-010`) phủ các ranh giới
  thực tế: lỗi bảo mật nghiêm trọng viết bình tĩnh, lỗi giao diện nhỏ giọng điệu
  gấp, yêu cầu tính năng gắn nhãn `[BUG]`, lỗi nặng có workaround, lỗi sắp xếp
  API, lỗi migration mất dữ liệu, ticket bảo trì `chore`, và 2 ca mơ hồ
  `needs_info`.
- **Nguyên tắc repo:** Đầu ra phân loại dùng để hỗ trợ tiếp nhận; chấm điểm và
  cổng duyệt vẫn do `triage.py` và người thật quyết định.

## Nội dung thư mục

- `schema.json` — JSON Schema (draft 2020-12), `additionalProperties: false`.
- `prompt-v1-zero-shot.md` — bản baseline không có `<examples>`.
- `prompt-v2-few-shot.md` — bản 5-shot với khối `<examples>` tách riêng gồm
  `BUG-901`..`BUG-905`.
- `holdout/BUG-001.txt` .. `BUG-010.txt` — 10 ticket kiểm thử cố định.
- `ground-truth.json` — nhãn chuẩn của 10 ca holdout (không đưa cho model).
- `outputs/v1/BUG-001.json` .. `BUG-010.json` — 10 raw JSON lượt đầu từ `v1`.
- `outputs/v2/BUG-001.json` .. `BUG-010.json` — 10 raw JSON lượt đầu từ `v2`.
- `evaluate.py` — chấm schema, `evidence_quote` nguyên văn, độ chính xác từng
  nhãn và in bảng so sánh `v1` vs `v2`.
- `tests/test_evaluate.py` — 12 unit test kiểm hợp đồng schema, kiểm cả 5
  `<example>` đạt schema + quote nguyên văn, kiểm không rò rỉ dữ liệu giữa ví
  dụ và holdout, các ca lỗi format/enum/quote và cổng đạt P02 trên output thật.
- `results.md` — bảng so sánh, phân tích từng ca lệch, mã phiên chạy và giới
  hạn còn lại.

## Kiểm chứng

```bash
python3 submissions/p02/evaluate.py --compare submissions/p02/outputs/v1 submissions/p02/outputs/v2
python3 -m unittest discover -s submissions/p02/tests -v
```

Tiêu chí đạt: `v2` đúng schema **≥ 90%**, `evidence_quote` nguyên văn **100%**,
`exact match` trên tập holdout của `v2` cao hơn rõ rệt `v1`, toàn bộ 12 unit
test đạt.
