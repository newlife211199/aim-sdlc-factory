# R02 — Groundedness evaluation

Đánh giá tách riêng phần **truy xuất (retrieval)** và **sinh câu trả lời / từ chối (generation)** trên bộ **18 câu hỏi** ([`eval-questions.json`](./eval-questions.json), gồm **12 câu có đáp án có `expected_terms`** và **6 câu không có đáp án = 33,3%**: 4 câu ngoài miền + 2 câu bẫy gần miền `Q17`–`Q18`).

## Kết quả (`evidence/rag-eval-results.json`, `top_k=3`, `min_score=0.16`, `min_coverage=0.30`)

| Nhóm | Chỉ số | Trước tối ưu | Sau review vòng 2 (nghiêm ngặt) |
|---|---|---:|---:|
| Retrieval | `recall@3` | `1.0000` | **`1.0000`** |
| Retrieval | `chunk_precision@3` | `0.5278` | **`0.6806`** |
| Retrieval | `doc_precision@3` | — | **`0.6389`** |
| Retrieval | `MRR` | `0.9583` | **`1.0000`** |
| Generation | `answerable_faithfulness` *(kiểm nguyên văn `<quote>` nằm trong chunk chính đã truy xuất **và** đủ `expected_terms`)* | — | **`0.7500`** *(9/12; `Q05`/`Q07`/`Q09` trích 1 câu/bullet nên chưa gom đủ nhiều bullet/sơ đồ/dòng bảng)* |
| Generation | `citation_accuracy` *(chunk chính `citations[0]` đúng doc kỳ vọng, mọi citation đã truy xuất & không header-only)* | `0.9167` | **`1.0000`** |
| Generation | `abstention_rate` (`Q13`–`Q18`, gồm 2 câu gần miền) | `0.2500` | **`1.0000`** |
