# Thiết kế RAG có trích nguồn (`PE 15`), Long context vs Retrieval (`PE 14`) & Agentic RAG (`AG 17`)

## 1. Định nghĩa RAG (tránh hiểu nhầm)
**RAG** là quy trình **`retrieve → augment → generate`** trên nguồn tri thức đáng tin cậy — bản thân kho lưu trữ file không phải RAG. Luật bắt buộc (bảo mật, cổng `GATE-01`, output schema) **luôn nằm trong code / system prompt / `SKILL.md`**, không chỉ để trong RAG vì truy xuất có thể sót chunk.

## 2. Prompt RAG bám nguồn (`PE 15` — cài tại `build_pe15_rag_prompt`)
- Mỗi chunk có `id`, `title`, `date`, `source`.
- Đặt `<documents>` **trong tin nhắn `user`** (coi là dữ liệu không tin cậy), **không bao giờ** đặt trong `system`.
- Quy tắc `quote-then-answer` trước khi trả lời; khi mâu thuẫn ngày, **ưu tiên tài liệu mới nhất (`prefer the most recent`)** và nêu rõ cả hai (`ADR-002` 2026-12-20 thay thế `ADR-001` 2026-10-15).
- Câu từ chối chuẩn cố định để đo được: **`"KHÔNG TÌM THẤY TRONG TÀI LIỆU"`**.

## 3. Khi nào chọn Long Context vs Retrieval (`PE 14`)
| Tiêu chí | Long context | Retrieval / RAG (chọn ở R01) |
|---|---|---|
| Kích thước corpus | Nhỏ, vừa trọn context window, cần suy luận toàn văn | Lớn hoặc tăng liên tục theo thời gian |
| Độ trễ (TTFT) | Chậm hơn khi input dài | Nhanh hơn vì chỉ nạp `top_k=3` đoạn liên quan |
| Bề mặt tấn công injection | Lớn (toàn bộ tài liệu nằm trong context) | Nhỏ hơn (chỉ chunk liên quan đi vào user turn) |
| Tần suất thay đổi | Đổi rất thường xuyên, không cần re-index | Ổn định / dễ re-index theo metadata ngày |

## 4. Classic RAG vs Agentic RAG (`AG 17`)
- **Classic RAG:** truy xuất 1 lần → nạp vào prompt → sinh đáp án (`answer_with_citations`). Phù hợp câu hỏi tra cứu rõ ràng.
- **Agentic RAG:** truy xuất là tool, agent lặp tinh chỉnh truy vấn (`run_agentic_rag`). **Quy tắc dừng cứng:** mỗi câu hỏi phụ đạt **`>= 2` nguồn tài liệu khác nhau**, hoặc **hết `search_budget`** — không bao giờ lặp tìm vô hạn.
