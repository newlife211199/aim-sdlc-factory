# R02 — Groundedness evaluation

Đánh giá tách riêng phần **truy xuất (retrieval)** và **sinh câu trả lời / từ chối (generation)** trên bộ **16 câu hỏi** ([`eval-questions.json`](./eval-questions.json), gồm **12 câu có đáp án** và **4 câu không có đáp án = 25%**, vượt ngưỡng tối thiểu 10%).

## Kết quả (`evidence/rag-eval-results.json`, `top_k=3`, sau khi lọc stopword + cổng `min_cosine=0.16`, `min_coverage=0.30`)

| Nhóm | Chỉ số | Trước tối ưu (không stopword filter) | Sau tối ưu |
|---|---|---:|---:|
| Retrieval | `recall@3` | `1.0000` | **`1.0000`** |
| Retrieval | `precision@3` | `0.5278` | **`0.6806`** |
| Retrieval | `MRR` | `0.9583` | **`1.0000`** |
| Generation | `faithfulness` | `0.8125` | **`1.0000`** |
| Generation | `citation_accuracy` | `0.9167` | **`1.0000`** |
| Generation | `abstention_rate` (`Q13`–`Q16`) | `0.2500` | **`1.0000`** |

*(Ghi chú: bug thứ hai được phát hiện và vá là `answer_with_citations()` chỉ áp dụng override xung đột ngày ADR khi `hits[0]` thuộc `ADR-*`, đưa `citation_accuracy` của `Q04` về đúng `STD-01` và nâng tổng lên `1.0`.)*
