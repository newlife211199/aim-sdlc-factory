# R02 — Groundedness evaluation

Đánh giá tách riêng phần **truy xuất (retrieval)** và **sinh câu trả lời / từ chối (generation)** trên bộ **18 câu hỏi** ([`eval-questions.json`](./eval-questions.json), gồm **12 câu có đáp án** và **6 câu không có đáp án = 33,3%**, trong đó có **4 câu ngoài miền** + **2 câu bẫy gần miền `Q17`–`Q18`**).

## Kết quả (`evidence/rag-eval-results.json`, `top_k=3`, `min_cosine=0.16`, `min_coverage=0.30`)

| Nhóm | Chỉ số | Trước tối ưu | Sau tối ưu + review hardening |
|---|---|---:|---:|
| Retrieval | `recall@3` | `1.0000` | **`1.0000`** |
| Retrieval | `chunk_precision@3` | `0.5278` | **`0.6806`** |
| Retrieval | `doc_precision@3` | — | **`0.6389`** |
| Retrieval | `MRR` | `0.9583` | **`1.0000`** |
| Generation | `answerable_faithfulness` *(kiểm nguyên văn `<quote>` nằm trong chunk chính đã truy xuất)* | — | **`1.0000`** |
| Generation | `citation_accuracy` *(chunk chính `citations[0]` phải đúng doc kỳ vọng)* | `0.9167` | **`1.0000`** |
| Generation | `abstention_rate` (`Q13`–`Q18`, gồm 2 câu gần miền) | `0.2500` | **`1.0000`** |
