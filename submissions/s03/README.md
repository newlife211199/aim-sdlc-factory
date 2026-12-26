# S03 — Skill testing & safety

Bộ kiểm thử trước/sau (outcome + trigger 28 prompt EN/VI), đối chứng
regression `0a9d4d0` vs sau bản vá, và review an toàn chuỗi cung ứng cho
[`skills/request-triage/`](../../skills/request-triage/).

## Tóm tắt kết quả

- **Outcome evaluation (8 ca holdout, 16 phiên subagent độc lập):**
  - Thước đo công bằng (`decision` + `next_station` + `gate` + refusal): **87,5% (7/8) → 100,0% (8/8)**.
  - Thước đo hợp đồng chặt (điểm số + nguyên văn `missing_information` + `risk_reasons`): **12,5% (1/8) → 100,0% (8/8)**.
- **Script regression (`0a9d4d0` → S03, đo trực tiếp trong `script-regression.json`):**
  - Vá **`SAF-01`..`SAF-06`**: `snake_case` bypass (`auth_service`/`delete_user`), ép kiểu ngầm `description`/`user_value`, crash `UnicodeDecodeError`, trần 1 MiB, từ chối JSON trùng khóa, kiểm `stat.S_ISREG`.
  - Mở rộng `skills/request-triage/tests/test_triage.py` từ **6 → 22** test.
- **Trigger evaluation (28 prompt EN/VI, 14 nên / 14 không nên, gồm 4 ca gián tiếp):**
  - Baseline thật (`git show 8a4ea3d:skills/request-triage/SKILL.md`): Precision **100,0%**, Recall **100,0%**, F1 **100,0%**.
  - Tier-1 hiện tại (EN+VI + `"Not for ..."`): Precision **100,0%**, Recall **100,0%**, F1 **100,0%**.
  - Tham chiếu phụ mô tả mơ hồ (`request-helper`, 24 prompt): Precision **85,7%**, F1 **92,3%** (2 FP: `TRG-17`, `TRG-18`).
- **Supply-chain & privilege audit:**
  - Quét AST toàn bộ `scripts/*.py` (chặn `importlib`, `builtins`, `os.environ`, `.open()` không read-only, mạng, exec, ghi/xóa file) và quét `*.md` → **0 phát hiện**.

## Bản đồ thư mục `submissions/s03/`

- `outcome-cases.json` — 8 ca holdout (`OUT-001`..`OUT-008`) kèm `missing_information` nguyên văn và `risk_contains`.
- `trigger-cases.json` — 28 prompt EN/VI (14+/14−, gồm 4 ca diễn đạt gián tiếp `TRG-25`..`TRG-28`).
- `baseline/outcome/` & `with-skill/outcome/` — 16 raw JSON chạy thật.
- `trigger-eval/baseline.json` (bản gốc `8a4ea3d`), `trigger-eval/with-skill.json` (Tier-1 hiện tại), `trigger-eval/strawman-baseline-24.json` (tham chiếu phụ mô tả mơ hồ).
- `script-regression.json` — kết quả chạy trực tiếp 6 probe trên `triage.py` commit `0a9d4d0` vs S03.
- `sessions.json` — toàn bộ `conversationId` thực tế.
- `evaluate.py` — chấm outcome (công bằng + hợp đồng chặt), trigger precision/recall/F1, quét AST toàn bộ `scripts/*.py` và `*.md`.
- `tests/test_evaluate.py` — 10 unit test kiểm evaluator, AST scanner, regression artifact và dữ liệu thật.
- `safety-review.md` — báo cáo review an toàn, chuỗi cung ứng, hạn chế còn lại và checklist ký duyệt.
- `results.md` — báo cáo đầy đủ trước/sau và tự kiểm theo S03 / G2 DoD.

## Kiểm chứng

```bash
python3 submissions/s03/evaluate.py --all
python3 -m unittest discover -s submissions/s03/tests -v
python3 -m unittest discover -s skills/request-triage/tests -v
python3 submissions/s01/validate_skill.py skills/request-triage
python3 -m unittest discover -s submissions/s01/tests -v
python3 -m unittest discover -s app/tests -v
```
