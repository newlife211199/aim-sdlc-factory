# R01 — Retrieval pipeline (`PE 14`, `PE 15`, `AG 17`)

Pipeline RAG thuần Python stdlib tại [`workflow_rag/rag.py`](../../workflow_rag/rag.py) chạy trên corpus thật của repo (`data/seed/standards.md`, `docs/architecture.md`, `docs/aim-roadmap.md` + 2 mẫu ADR có ngày `data/seed/adr/ADR-001` & `ADR-002` để kiểm xung đột thời gian).

- **Chunking theo cấu trúc heading** giữ nguyên `chunk_id`, `doc_id`, `title`, `source`, `date`, `heading` và `enriched_text`.
- **Hybrid retriever:** kết hợp **BM25 + TF-IDF cosine** + lọc stopword EN/VI + rerank theo heading + cổng `min_score=0.16`, `min_coverage=0.30`.
- Thiết kế `PE 14` (long context vs retrieval), `PE 15` (chunk ở user turn, trích quote, ưu tiên mới nhất, từ khóa not-found cố định) và `AG 17` (quy tắc dừng `>= 2` nguồn/câu hỏi phụ hoặc hết ngân sách): [`pe14-pe15-ag17-design.md`](./pe14-pe15-ag17-design.md).
- Bằng chứng thật (4 câu trả lời gồm cả ADR-001 vs ADR-002 và 1 câu không có đáp án + trace agentic RAG): [`evidence/grounded-answers.json`](./evidence/grounded-answers.json).
