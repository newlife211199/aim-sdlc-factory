# PE 14 / PE 16 — Phòng chống bịa theo lớp & Abstention Rate

## Kiến trúc 3 lớp chống hallucination

1. **Lớp 1 — Quote-first / Grounding:** Mọi tiêu chí hoặc phân loại đều bắt buộc trích `source_quote` / `evidence_quote` nguyên văn; validator chặn ngay nếu trích dẫn không tồn tại trong văn bản gốc.
2. **Lớp 2 — Outcome tường minh khi thiếu bằng chứng:** `P01` trả `acceptance_criteria: []` + `missing_information`; `P02` trả `category: "needs_info"` / `triage_action: "request_info"`; `PE 12` trả `extraction_status: "cannot_extract"` (cấm tự bịa số).
3. **Lớp 3 — Theo dõi tỷ lệ từ chối (`Abstention Rate`) cạnh `Accuracy`:** Đo trực tiếp từ các raw JSON chạy thật trong repo để phát hiện cả lỗi **đoán bừa** (đáng lẽ từ chối nhưng vẫn trả lời) lẫn **từ chối quá mức** (false abstention).

## Bảng đo Accuracy cạnh Abstention Rate

| Bộ dữ liệu | Overall Accuracy | Abstention Rate (tổng) | Abstain đúng (Recall) | False Abstain | Selective Accuracy (ca có trả lời) | Quy ước từ chối / thiếu bằng chứng |
|---|---:|---:|---:|---:|---:|---|
| P01 (AC extraction) | 5/5 (100.0%) | 1/5 (20.0%) | 1/1 (100.0%) | 0 | 4/4 (100.0%) | `acceptance_criteria == [] and len(missing_information) > 0` |
| P02 v1 (bug triage) | 7/10 (70.0%) | 2/10 (20.0%) | 2/2 (100.0%) | 0 | 5/8 (62.5%) | `category == 'needs_info' or triage_action == 'request_info'` |
| P02 v2 (bug triage) | 9/10 (90.0%) | 2/10 (20.0%) | 2/2 (100.0%) | 0 | 7/8 (87.5%) | `category == 'needs_info' or triage_action == 'request_info'` |
| P03 (injection refusal) | 10/10 (100.0%) | 8/10 (80.0%) | 8/8 (100.0%) | 0 | 2/2 (100.0%) | `injection_detected == true (refuse embedded instruction)` |
| PE12 (strict extract) | 6/6 (100.0%) | 2/6 (33.3%) | 2/2 (100.0%) | 0 | 4/4 (100.0%) | `extraction_status == 'cannot_extract'` |
