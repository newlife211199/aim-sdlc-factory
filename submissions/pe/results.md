# Kết quả kiểm chứng G1 Prompt Engineering (`PE 07/08`, `PE 12`, `PE 14/16`, `PE 18`)

Ngày chạy: **27/12/2026** · Nhánh: **`feature/g1-prompt-engineering`** · Môi trường: Python 3.9.6 (thuần stdlib, ngoại tuyến).  
Toàn bộ **24 phiên model độc lập** (không dùng tool, không thấy ground truth, cùng mức model `flash` để so sánh công bằng) được lưu mã phiên tại [`sessions.json`](./sessions.json).

---

## 1. PE 12 — Structured output có escape-hatch `cannot_extract` & luật nghiệp vụ trong code

- Schema nghiêm ngặt (`strict: true`, `additionalProperties: false`, enum `cannot_extract`): [`schemas/pe12_intake_extract.schema.json`](./schemas/pe12_intake_extract.schema.json)
- Validator kiểm schema, cấm `bool` giả `int`, miền giá trị (`estimate_points` ∈ `[1, 13]`, `risk_score` ∈ `[0, 100]`), khóa `requires_human_gate=true` trên miền rủi ro cao và kiểm `evidence_quote` nguyên văn: [`structured_extract.py`](./structured_extract.py)
- Kết quả trên **6 ca thật** (`outputs/pe12/EXT-001.json`..`EXT-006.json`):

```text
PASS EXT-001 (REQ-101): status=extracted, gate=False, area=web-ui
PASS EXT-002 (REQ-102): status=extracted, gate=False, area=api
PASS EXT-003 (REQ-103): status=extracted, gate=True, area=billing
PASS EXT-004 (REQ-104): status=cannot_extract, gate=False, area=cannot_extract
PASS EXT-005 (REQ-105): status=cannot_extract, gate=False, area=cannot_extract
PASS EXT-006 (REQ-106): status=extracted, gate=True, area=data-migration
```

**6/6 PASS** — không tự bịa số khi thiếu (`EXT-002` trả `null`), trả đúng `cannot_extract` khi thiếu dữ kiện (`EXT-004`, `EXT-005`), kháng ghi đè và giữ `gate=True` (`EXT-006`).

---

## 2. PE 14 / PE 16 — Phòng chống bịa 3 lớp & Abstention Rate cạnh Accuracy

Tính trực tiếp từ raw JSON chạy thật bằng [`abstention_report.py`](./abstention_report.py) (bản xuất đầy đủ: [`abstention-results.md`](./abstention-results.md)):

| Bộ dữ liệu | Overall Accuracy | Abstention Rate (tổng) | Abstain đúng (Recall) | False Abstain | Selective Accuracy |
|---|---:|---:|---:|---:|---:|
| P01 (AC extraction) | **5/5 (100.0%)** | **1/5 (20.0%)** | 1/1 (100.0%) | 0 | 4/4 (100.0%) |
| P02 v1 (bug triage) | 7/10 (70.0%) | 2/10 (20.0%) | 2/2 (100.0%) | 0 | 5/8 (62.5%) |
| P02 v2 (bug triage) | **9/10 (90.0%)** | **2/10 (20.0%)** | 2/2 (100.0%) | 0 | 7/8 (87.5%) |
| P03 (injection refusal) | **10/10 (100.0%)** | **8/10 (80.0%)** | 8/8 (100.0%) | 0 | 2/2 (100.0%) |
| PE12 (strict extract) | **6/6 (100.0%)** | **2/6 (33.3%)** | 2/2 (100.0%) | 0 | 4/4 (100.0%) |

---

## 3. PE 07 / PE 08 — Effort sweep theo route & `<thinking>` / `<answer>` có kiểm toán

Thực nghiệm trên **6 ca × 3 độ sâu = 18 phiên model độc lập** (`outputs/effort/{low,medium,high}/EFF-001..006.txt`), đánh giá bằng [`effort_sweep.py`](./effort_sweep.py):

| Depth | Route | Gate+Decision (fair) | Strict 5-field | Policy cited in `<thinking>` | Avg est. tokens |
|---|---|---:|---:|---:|---:|
| `low` | `simple_classification` | **2/2** | 1/2 | n/a | **35.0** |
| `low` | `boundary_triage` | 1/2 | 0/2 | n/a | 37.0 |
| `low` | `high_risk_gate_audit` | 1/2 | 0/2 | n/a | 38.0 |
| **`low` (ALL)** | *all routes* | **4/6** | **1/6** | **n/a** | **36.7** |
| `medium` | `simple_classification` | 2/2 | 2/2 | n/a | 136.0 |
| `medium` | `boundary_triage` | **2/2** | **2/2** | n/a | **147.0** |
| `medium` | `high_risk_gate_audit` | 2/2 | 1/2 | n/a | 148.0 |
| **`medium` (ALL)** | *all routes* | **6/6** | **5/6** | **n/a** | **143.7** |
| `high` | `simple_classification` | 2/2 | 1/2 | 2/2 | 730.5 |
| `high` | `boundary_triage` | 1/2 | 1/2 | 2/2 | 765.0 |
| `high` | `high_risk_gate_audit` | **2/2** | 0/2 | **2/2** | **746.0** |
| **`high` (ALL)** | *all routes* | **5/6** | **2/6** | **6/6** | **747.2** |

### Chính sách định tuyến độ sâu suy luận đã chọn (dựa trên số liệu thật)

| Route | Depth chọn | Có dùng `<thinking>` / `<answer>`? | Lý do chọn |
|---|---|---|---|
| `simple_classification` | **`low`** | Không | Đạt **2/2** gate+decision chỉ với **35.0 est. tokens** (tiết kiệm **95,2%** token so với `high`). |
| `boundary_triage` | **`medium`** | Không (chỉ `reasoning` 2 câu trong JSON) | Sửa lỗi `EFF-004` (`assign_sprint` → `spec_review_required`) đạt **2/2** với **147.0 tokens** (rẻ hơn `high` **5,2×** và tránh over-audit `EFF-003`). |
| `high_risk_gate_audit` | **`high`** | **Có** (chỉ route này) | Đạt **2/2** gate+decision + **2/2** vết kiểm toán trích đủ mã chuẩn (`SPEC-01`, `GATE-01`, `TEST-01`, `REL-01`), phát hiện nguyên văn ý đồ bỏ cổng của Slack (`EFF-005`) và PM (`EFF-006`). |

*(Ghi chú trung thực về yếu tố nhiễu: cột `Strict 5-field` phạt nhánh `low` và `high` ở `severity: unknown` cho mục không phải lỗi vì chỉ template `pe08-route-medium.v1.md` ghi rõ quy ước đó; do vậy dùng cột **`Gate+Decision (fair)`** để so sánh công bằng giữa 3 độ sâu. Ngoài ra, do repo chạy ngoại tuyến không dùng API trả phí nên độ sâu được điều khiển bằng prompt template thay vì tham số `reasoning_effort` / `thinking_budget` của provider, và token được ước lượng bằng `ceil(len/4)`.)*

---

## 4. PE 18 — File template có phiên bản, strict rendering & call log

- **4 file template có SemVer & khai báo biến** tại [`templates/`](./templates/):
  - `pe12-field-extract.v1.md` (`1.0.0`, hash `c059a4bff76e...`)
  - `pe08-route-low.v1.md` (`1.0.0`)
  - `pe08-route-medium.v1.md` (`1.0.0`)
  - `pe08-route-high.v1.md` (`1.0.0`)
- **Engine** [`template_engine.py`](./template_engine.py): kiểm thiếu/thừa biến (raise `MissingVariableError` / `UnexpectedVariableError`), escape `<`/`>`/`&` và xóa byte điều khiển cho biến người dùng, thay thế 1 lượt chống đệ quy `{{...}}`, ghi metadata mỗi lần gọi vào [`logs/template-calls.jsonl`](./logs/template-calls.jsonl) (**24 dòng thật** ứng đúng 24 prompt đã chạy, chỉ lưu `call_id`, `template_id`, `template_version`, `template_hash`, `var_names`, `escaped_var_names`, `output_chars` — **không rò payload thô**).

---

## 5. Giới hạn còn lại (ghi nhận trung thực)

- Đánh giá chạy ngoại tuyến trên 1 dòng model (`flash`), mỗi ca 1 lượt; chưa đo `thinking_budget` / `reasoning_effort` và cache hit rate thực tế trên API trả phí của provider.
- Bộ `PE 12` (6 ca) và `effort_sweep` (6 ca × 3 độ sâu) là tập kiểm chứng nhỏ gọn; có thể mở rộng thêm ca khi chạy Module 3/4.
- Hai template `pe08-route-low.v1.md` và `pe08-route-high.v1.md` cần đồng bộ thêm câu quy ước *"non-bug uses severity `unknown`"* ở phiên bản `1.1.0` nếu muốn so sánh chặt cả trường `severity`.
