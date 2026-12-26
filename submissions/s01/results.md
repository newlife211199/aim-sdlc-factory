# Kết quả kiểm chứng S01 — Agent Skill anatomy

Ngày kiểm chứng: **2026-12-26**

## 1. Kết quả `validate_skill.py` trên `skills/request-triage`

Lệnh chạy:

```bash
python3 submissions/s01/validate_skill.py skills/request-triage
```

Kết quả: **`PASS`** (exit code `0`, **0 lỗi**, **0 cảnh báo**)

| Chỉ số | Giá trị đo thực tế | Ngưỡng / Quy tắc | Đạt |
|---|---:|---|:---:|
| `name` | `request-triage` (14 ký tự) | 1–64 ký tự, `[a-z0-9-]`, không gạch nối đầu/cuối/liên tiếp | Có |
| Khớp tên thư mục | `request-triage` == `request-triage` | Bắt buộc trùng khớp, `SKILL.md` đúng chữ hoa/thường | Có |
| `description` | **582 / 1.024** ký tự | Không rỗng, ≤ 1.024 ký tự, song ngữ EN + VI, trigger rõ + `"Not for ..."` | Có |
| Tổng dòng `SKILL.md` | **101** dòng | Gọn, dễ đọc | Có |
| Phần thân (`body`) | **91 / 500** dòng (658 từ) | ≤ 500 dòng khuyến nghị cho Tier 2 | Có |
| Ngân sách ngữ cảnh | `tier1=813B`, `tier2=5.454B`, `tier3=14.866B` | Nạp dần 3 tầng | Có |
| Khóa frontmatter | `name`, `description`, `license`, `compatibility`, `metadata` | Thuần các khóa portable spec | Có |
| Link tương đối đã kiểm | **13** link | Tồn tại thật, không path traversal, không file Tier 3 mồ côi | Có |
| Tài nguyên Tier 3 | `references/`=2, `scripts/`=1, `assets/`=2, `examples/`=3 | `references/` sâu đúng 1 cấp và không rỗng, `scripts/*.py` qua `ast.parse`, `assets/` không rỗng | Có |

## 2. Vết nạp 3 tầng & bằng chứng gọi skill thực tế (chuẩn bị G2 DoD S02)

Bằng chứng chạy thật một phiên agent độc lập (không nhắc tên `request-triage` hay `SKILL.md` trong prompt):

- **Phiên:** `3caf94ab-9848-43cf-a898-463a267a882c` — tiêu đề **`S01 Demo — Triage REQ-099`** (`2026-12-26 11:50:57 → 11:51:13 +07:00`)
- **Cơ chế phát hiện:** `.agents/skills.json` (tự động nạp Tier 1 vào catalog)
- **Nguồn ảnh:** Ảnh chụp màn hình trực tiếp từ giao diện Antigravity thật
- **File trace gốc (đã làm sạch):** [`evidence/agent-invoke-trace.json`](./evidence/agent-invoke-trace.json)

![Bằng chứng phiên agent thực tế kích hoạt request-triage](./evidence/agent-invoke-request-triage.png)

Đo thực tế trên `skills/request-triage/` (ước lượng token tham khảo ~4 byte/token):

| Tầng | File / Thành phần | Kích thước trên đĩa | Trạng thái trong phiên `REQ-099` |
|---|---|---:|---|
| Tier 1 (Metadata) | Frontmatter `SKILL.md` (`name`, `description`, `license`, `compatibility`, `metadata`) | **813 B** (~203 token) | **Nạp sẵn** trong catalog để định tuyến |
| Tier 2 (Body) | Phần thân `SKILL.md` (91 dòng, 658 từ) | **5.454 B** (~1.364 token) | **Đã nạp** ở Step 1 (`11:50:57`) khi khớp trigger |
| Tier 3 (Asset) | `assets/request-template.json` | **173 B** | **Đã nạp** ở Step 3 (`11:51:00`) để chuẩn hóa input |
| Tier 3 (Asset) | `assets/triage-report-template.md` | **935 B** | **Đã nạp** ở Step 3 (`11:51:00`) để xuất báo cáo đúng 1 nhánh |
| Tier 3 (Script) | `scripts/triage.py` | 6.722 B (trên đĩa) | **Thực thi** ở Step 3 (`11:51:00`, exit `0`); chỉ stdout JSON (**615 B**) vào ngữ cảnh |
| Tier 3 (Reference) | `references/scoring-rules.md` | 4.015 B | **Không nạp** (người dùng không hỏi công thức tính điểm) |
| Tier 3 (Reference) | `references/decision-guide.md` | 3.021 B | **Không nạp** (không lỗi `TriageError`, không ca gấp mơ hồ, không injection) |

Tổng thực tế vào ngữ cảnh phiên `REQ-099`: **7.990 B** (`813 + 5.454 + 173 + 935 + 615`), giảm **62,2%** so với nạp cả skill (**21.133 B**).

## 3. Kết quả chạy `scripts/triage.py` trên 3 ví dụ

| Ví dụ | `completeness_score` | `risk_score` | `estimate_points` | `decision` | `next_station` | `gate` |
|---|---:|---:|---:|---|---|---|
| `examples/ready-feature.json` (`REQ-001`) | 100 | 20 | 2 | `ready-for-spec` | `spec` | `auto` |
| `examples/vague-request.json` (`REQ-002`) | 0 | 35 | 1 | `needs-info` | `intake` | `human` |
| `examples/high-risk-auth-payment.json` (`REQ-003`) | 100 | 100 | 7 | `spec-review` | `spec` | `human` |

## 4. Kết quả kiểm thử tự động

| Bộ test | Lệnh | Kết quả |
|---|---|---|
| S01 validator & examples | `python3 -m unittest discover -s submissions/s01/tests -v` | **20/20 OK** (0.055s) |
| Skill `request-triage` | `python3 -m unittest discover -s skills/request-triage/tests -v` | **6/6 OK** (0.001s) |
| Ứng dụng Kanban | `python3 -m unittest discover -s app/tests -v` | **22/22 OK** (0.375s) |
| P01 validator | `python3 -m unittest discover -s submissions/p01/tests -v` | **16/16 OK** (0.027s) |
| P02 evaluator | `python3 -m unittest discover -s submissions/p02/tests -v` | **12/12 OK** (0.025s) |

## 5. Tự kiểm theo AIM & G2 DoD (S01)

| Mục kiểm | Trạng thái | Bằng chứng |
|---|---|---|
| Tên skill đúng quy tắc và trùng tên thư mục | Đạt | `name: request-triage` == folder `request-triage`, tên file đúng `SKILL.md` |
| Mô tả nêu rõ skill làm gì và dùng khi nào | Đạt | 582/1.024 ký tự, song ngữ EN + VI, trigger rõ + `"Not for ..."` |
| `Produces a spec-valid skill folder (name rules, description ≤1,024 chars, folder name matches) (S01)` | Đạt | `validate_skill.py` exit `0`, 0 lỗi, 0 cảnh báo |
| Cấu trúc 3 tầng, `references/` sâu 1 cấp, không có file Tier 3 mồ côi | Đạt | `SKILL.md` 101 dòng, 13 link tương đối hợp lệ, `references/`=2, `assets/`=2, `scripts/`=1, `examples/`=3 |
| Ảnh chụp một lần agent gọi đúng skill | **Đạt** | [`evidence/agent-invoke-request-triage.png`](./evidence/agent-invoke-request-triage.png) & [`evidence/agent-invoke-trace.json`](./evidence/agent-invoke-trace.json) |

## 6. Quyết định thiết kế & ranh giới phạm vi

- **`allowed-tools` để dành cho S05:** chưa khai báo trong frontmatter vì là trường experimental phụ thuộc client, sẽ thiết kế và kiểm soát quyền chạy chi tiết ở checkpoint S05 (`Skill runtime: tools, scripts & permissions`).
- **Giữ `examples/` và `tests/` trong `skills/request-triage/`:** để tương thích ngược với `evals/module1/cases.json` và lệnh test quy định trong `CLAUDE.md`.
- **Phạm vi `.agents/skills.json`:** đã xác minh tự phát hiện `request-triage` trong Antigravity. Các client khác dùng cơ chế riêng (ví dụ Claude Code `.claude/skills/`, Codex `.agents/skills/`).
- **Tính di động của `SKILL.md`:** lệnh chạy script đã đổi sang dạng `<skill-dir>/scripts/triage.py` và ghi chú `skills/request-triage` chỉ là đường dẫn ví dụ khi đứng ở gốc repo.
- **Tương thích Python:** `python3` mặc định trên máy là Python 3.9, nên `submissions/s01/validate_skill.py` và `submissions/s01/tests/test_validate_skill.py` đều có `from __future__ import annotations`.
