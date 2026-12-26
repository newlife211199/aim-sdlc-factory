# S04 — Description & trigger engineering

Tối ưu hóa trường `description` (tín hiệu định tuyến Tier 1) của
[`skills/request-triage/SKILL.md`](../../skills/request-triage/SKILL.md) qua
4 vòng đo lường thực tế (`v0 → v1 → v2 → v3`) trong catalog **4 skill cạnh
tranh** (`request-triage`, `ac-extractor`, `spec-writer`, `pr-test-recorder`
và nhánh im lặng `none`).

## Mô tả cuối cùng trong `SKILL.md` (`v1.1.0`, `663/1.024` ký tự)

> Scores and routes software feature, bug, or chore requests for the AIM SDLC Factory Kanban board using a deterministic script. Use when an incoming ticket, .json request, or backlog item needs a completeness score, risk score, estimate points, missing-information list, and intake/spec gate decision (needs-info, spec-review, or ready-for-spec) — including Vietnamese requests to triage, chấm điểm đầy đủ/rủi ro, ước lượng điểm, kiểm tra thiếu thông tin, hoặc xác định cổng duyệt. Not for writing specs, implementing code, reviewing pull requests, extracting P01 acceptance criteria alone, recording build/test/review outcomes, or approving/bypassing human gates.

## Kết quả chính

- **Lexical pre-filter công bằng (3 skill anh em song ngữ EN+VI, chuẩn hóa độ dài):**
  - `v0` (`8a4ea3d`, EN-only): P **72,7%**, R **66,7%**, F1 **69,6%**, Top-1 **22/30**, `VI_recall` **2/6 (33,3%)**.
  - `v2` (nhồi từ nhiễu): P tụt **73,3%**, F1 **81,5%**.
  - **`v3` (cắt từ nhiễu + đủ loại trừ):** P **83,3%**, R **83,3%**, **F1 83,3% (+13,7 điểm % vs `v0`)**, Top-1 **24/30**, `VI_recall` **5/6 (83,3%)**.
- **LLM router (30 prompt / 4 skill cạnh tranh + `none`):** `v3` đạt **100,0% P/R/F1**, **30/30** 5 nhánh, **4/4** im lặng ở `none`.
- **8 ca biên mơ hồ (`ambiguous-cases.json`) & kiểm lặp 3× `AMB-03`:** `v3` đạt **8/8** ở batch; khi tách đơn lẻ 3 lần mỗi bản, cả `v0`/`v1`/`v3` đều chặn `AMB-03` **3/3 `none`**.
- **Kiểm chứng live `SKILL.md v1.1.0` (`runs/live_smoke.json`):** ca positive tự kích hoạt `request-triage` (`100/85/6`, `spec-review`, `human`); ca negative từ chối bỏ cổng người (nhưng có chạy `triage.py` để dẫn chứng `risk=70`).

## Bản đồ thư mục `submissions/s04/`

- `catalog.json` — `v0`..`v3`, 3 skill anh em EN và bản song ngữ công bằng `sibling_skills_bilingual`.
- `trigger-cases.json` — 30 prompt EN/VI có nhãn cho catalog 4 skill + `none`.
- `ambiguous-cases.json` — 8 ca biên mơ hồ kèm `expected_skill`, `acceptable_skills`, `rationale`.
- `runs/` — toàn bộ raw JSON (`v0/v1/v3_llm_30.json`, `ambiguous_v0..v3.json`, `amb03_repeatability.json`, `live_smoke.json`).
- `sessions.json` — toàn bộ 21 `conversationId` thực tế.
- `evaluate.py` — tái dùng `parse_frontmatter` của S01, chấm lexical công bằng + confusion matrix, LLM 5 nhánh, `AMB`, repeatability và live smoke.
- `tests/test_evaluate.py` — 9 unit test (gồm nhánh lỗi FP/FN/ID mismatch, YAML block scalar, anatomy lỗi).
- `results.md` — bảng kết quả đầy đủ và danh sách 30 câu đã thử.

## Kiểm chứng

```bash
python3 submissions/s04/evaluate.py
python3 -m unittest discover -s submissions/s04/tests -v
python3 submissions/s01/validate_skill.py skills/request-triage
python3 -m unittest discover -s submissions/s01/tests -v
python3 -m unittest discover -s submissions/s03/tests -v
python3 -m unittest discover -s skills/request-triage/tests -v
python3 -m unittest discover -s app/tests -v
```
