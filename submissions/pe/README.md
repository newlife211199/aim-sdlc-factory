# G1 Prompt Engineering Pack (`PE 07/08`, `PE 12`, `PE 14/16`, `PE 18`)

Gói bằng chứng hoàn thiện 4 mục còn thiếu của **G1 — Prompting** trên nhánh `feature/g1-prompt-engineering`, thuần thư viện chuẩn Python (3.9+, ngoại tuyến, không cần khóa API trả phí):

- **PE 18 (`template_engine.py`, `templates/`, `logs/template-calls.jsonl`):** prompt dưới dạng file template có phiên bản (`SemVer`), SHA-256 hash, render nghiêm ngặt (thiếu/thừa biến báo lỗi ngay), escape XML & ký tự điều khiển cho biến người dùng, thay thế 1 lượt chống đệ quy, và ghi log metadata từng lần gọi (`call_id`, `template_id`, `template_version`, `template_hash`, không ghi payload thô).
- **PE 12 (`schemas/pe12_intake_extract.schema.json`, `structured_extract.py`, `pe12-cases.json`, `outputs/pe12/`):** JSON Schema `strict: true` có giá trị escape-hatch **`cannot_extract`**, kèm kiểm tra miền giá trị (`estimate_points` ∈ `[1, 13]`, `risk_score` ∈ `[0, 100]`), cấm `bool` giả làm `int`, khóa `requires_human_gate=true` cho miền rủi ro cao và đối chiếu `evidence_quote` nguyên văn trong code.
- **PE 14 / PE 16 (`abstention_report.py`, `abstention-results.md`):** báo cáo phòng chống bịa theo 3 lớp và tính **Abstention Rate** đặt cạnh **Accuracy** trực tiếp từ toàn bộ raw JSON thật (`P01`, `P02 v1/v2`, `P03`, `PE 12`).
- **PE 07 / PE 08 (`effort_sweep.py`, `effort-cases.json`, `outputs/effort/`):** thực nghiệm effort sweep trên 3 cấu hình (`low` / `medium` / `high`) × 3 route (18 phiên model độc lập + 6 phiên `PE 12`, ghi đủ 24 `conversationId` tại `sessions.json`), chọn độ sâu suy luận theo route và **chỉ** bật thẻ `<thinking>` / `<answer>` cho route cần vết kiểm toán (`high_risk_gate_audit`).

## Cách chạy kiểm chứng ngoại tuyến

```bash
python3 submissions/pe/structured_extract.py
python3 submissions/pe/abstention_report.py
python3 submissions/pe/effort_sweep.py
python3 -m unittest discover -s submissions/pe/tests -v
```
