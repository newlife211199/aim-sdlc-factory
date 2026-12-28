# Kết quả review sâu Module 4 — Vòng 1 (`bf4fa98`) & Vòng 2 (`93680b9`)

## Vòng 1 (`bf4fa98` → `93680b9`)
Đã vá toàn bộ **7/7 HIGH**, **12/12 MED** (xem lịch sử commit `93680b9`).

## Vòng 2 (`93680b9` → patch hiện tại)
Reviewer độc lập vòng 2 phát hiện **4 HIGH, 8 MED, 6 LOW** còn sót hoặc do patch vòng 1 sinh ra. Toàn bộ đã được vá và bổ sung negative unit tests (`test_round2_audit_regressions` + patch test trong `test_workflow_rag.py`):

| Nhóm | Lỗi vòng 2 đã vá | Xác minh |
|---|---|---|
| **RAG Demo 3 (`HIGH`)** | `explicit_old` cướp câu hỏi so sánh hiện hành (`ADR-001` vs `ADR-002`) và trỏ stub `ADR-002#c01` | Chỉ bật historical mode khi hỏi riêng doc cũ; ưu tiên `substantive_hits`. Demo 3 trả **`ADR-002#c02`** (`conflict_resolved_by_recency: true`) + **`ADR-001#c02`** |
| **RAG Quote & Eval (`HIGH` + `MED`)** | `_extract_best_quote` trích sai `Q06`/`Q09`/`Q11`; bảng split theo ô; `tokenize` bỏ số `"4"`; eval không kiểm `expected_terms`/citations[1:]; thiếu negative test | Giữ token số, join bullet nhiều dòng, split bảng theo row, chấm IDF + bigram, giữ nguyên paragraph ngắn, kiểm đủ `citations` không header-only + `expected_terms` + negative unit test (`patch` fake quote → `0.0`). Kết quả trung thực: `answerable_faithfulness = 0.75` (9/12), `citation_accuracy = 1.0`, `abstention_rate = 1.0` |
| **RAG Agentic (`MED`)** | `stop_reason: "queries_exhausted"` sai khi chạm `search_budget=4`; query lặp | Track `seen_queries`, dừng ngay khi hết `missing_terms`, báo đúng `search_budget_exhausted` khi hết budget |
| **W01 Router & Stage 2 (`HIGH` + `MED`)** | Thiếu `xác thực`/`xoá dữ liệu`/`bảo mật`/số nhiều EN/`user_value`/`acceptance_criteria`; `affected_areas="auth"` (str) bị split từng ký tự; chấp nhận `test_cases` trùng / sai `card_id` / `route` / `rollback_note` non-str | Cập nhật `HIGH_RISK_ROUTE_RE` + `NFC` + `_as_text()` + quét đủ trường; Stage 2 kiểm dict, `route`, `card_id`, distinct `test_cases`, string `rollback_note` |
| **W02 Voting (`MED`)** | `voting_callables` không bắt exception, không đưa `majority_winner != "approve"` vào `reconciled_verdict`, duplicate branch name ghi đè dict | Chạy voter trong pool có timeout + exception isolation, hợp nhất kết quả voting vào `reconciled_verdict`/`passed_rubric`, từ chối duplicate branch names; `single_pass_measured` chạy thật |
| **W03 Config & Filter (`MED` + `LOW`)** | `from_json` bỏ qua key typo (`kill_swich_enabled`) và kiểu sai; `release_notes_eligible=True` lọt thẻ chưa release; `auth_header_check` không khớp `SECRET_KEY_RE` | Fail-closed trên non-dict/unknown keys/wrong types; chỉ nhận `station == "released"`; đổi sang `authorization_check: "[REDACTED]"` |
| **H02 Level 3 & Selector (`HIGH` + `MED`)** | `"read" in allowed_raw.lower()` lọt `ThreadTool`; `resolve(strict=True)` trước `is_relative_to` gây oracle `file_not_found`; thiếu `HookEngine` audit; `_match_skill` chọn nhầm prompt trong `"Not for ..."` | Parse token chính xác `_parse_allowed_tool_names`; kiểm `resolve(strict=False).is_relative_to` trước `strict=True`; gọi `hooks.pre_tool_use`/`post_tool_use`; thêm `_has_negative_intent()` |
| **Docs Consistency (`MED` + `LOW`)** | `h02/README.md` ghi `trace_bypass_not_selected`, `r02/README.md` ghi `min_cosine=0.16`, `w02/README.md` ghi `single_pass_baseline` | Đồng bộ lại toàn bộ `submissions/h02/README.md`, `r02/README.md`, `w02/README.md`, `w03/README.md` và `docs/aim-progress.md` |

## Hạn chế còn lại (minh bạch, không chặn)
- `answerable_faithfulness = 0.75` (9/12): bộ trích xuất đơn câu/đơn bullet hiện chưa gom nhiều bullet/dòng bảng cùng lúc cho `Q05` (danh sách 8 cột trong code fence), `Q07` (3 bullet `Prompt`/`Skill`/`Agent`) và `Q09` (bảng dòng `4. Workflow & RAG`).
- `cost_usd` của W02/W03 là ước tính từ độ dài chuỗi ngoại tuyến (không có hóa đơn API thật).
- `W01`: `timeout_seconds` là deadline tổng của cả chain, và thread bị treo vẫn không thể kill cưỡng bức trong Python stdlib.
