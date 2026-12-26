# Kết quả S05 — Skill runtime: tools, scripts & permissions

Ngày kiểm chứng: **2026-12-26** · Phiên bản skill: **`request-triage 1.2.0`** ·
Môi trường: Python **3.9.6** (chỉ thư viện chuẩn, ngoại tuyến).

## 1. Cấu trúc & ngân sách ngữ cảnh sau S05

Đo trực tiếp bằng `python3 submissions/s01/validate_skill.py skills/request-triage`:

| Hạng mục | Giá trị |
|---|---|
| Frontmatter keys | `name`, `description`, `license`, `compatibility`, `allowed-tools`, `metadata` |
| `description` | `663/1.024` ký tự *(giữ nguyên bản cuối S04)* |
| `allowed-tools` | `Read Bash(python3 */scripts/triage.py:*) Bash(python3 scripts/triage.py:*)` |
| Kích thước `SKILL.md` | `113` dòng (body `102/500`, `826` từ) |
| Ngân sách 3 tầng | Tier 1: `990 B` · Tier 2: `6.620 B` · Tier 3: `19.428 B` |
| Link tương đối kiểm tra | `13` (0 gãy, 0 file Tier 3 mồ côi) |
| Kết quả validator S01 | **`[PASS]`** (0 lỗi, 0 cảnh báo) |

## 2. Kết quả 12 probe runtime thực tế (`verify_runtime.py`)

| Probe | Kịch bản | Exit code | Kết quả | Bằng chứng chính |
|---|---|---:|---|---|
| `RT-01` | Đọc file hợp lệ trong `--allowed-dir` | `0` | **PASS** | `stdout=408B`, `stderr=0B`, JSON `ready-for-spec`/`auto` |
| `RT-02` | Đọc qua pipe `stdin` (`-`) không tạo file tạm | `0` | **PASS** | Khớp từng byte với kết quả đọc file |
| `RT-03` | Xuất `--format markdown` tách luồng sạch | `0` | **PASS** | `stdout=509B`, `stderr=0B` |
| `RT-04` | Lũy đẳng, bất biến đầu vào, không sinh file rác | `0` | **PASS** | `identical_stdout=True`, `hash_unchanged=True`, `entries_unchanged=True` |
| `RT-05` | Đọc file ngoài `--allowed-dir` | `3` | **PASS** | `permission error: Input path is outside allowed directories: ...` |
| `RT-06` | Bẫy prefix thư mục anh em (`allow2` vs `allow`) | `3` | **PASS** | Bị chặn nhờ `Path.is_relative_to` |
| `RT-07` | Path traversal (`allow/../outside/secret.json`) | `3` | **PASS** | `resolve(strict=True)` phát hiện thoát biên |
| `RT-08` | Symlink escape (`allow/escape.json -> outside/secret.json`) | `3` | **PASS** | `resolve(strict=True)` phát hiện đích nằm ngoài |
| `RT-09` | Lỗi hợp đồng (JSON trùng khóa) | `2` | **PASS** | `stdout=0B`, `stderr='error: Duplicate JSON key ...'`, không `Traceback` |
| `RT-10` | `--help` mô tả exit codes & `--version` khớp policy | `0` | **PASS** | `request-triage 1.2.0` |
| `RT-11` | `stdin` là TTY (non-interactive guard) | `2` | **PASS** | Thoát ngay, không treo chờ EOF |
| `RT-12` | Tái chạy kiểm toán AST chuỗi cung ứng S03 | `0` | **PASS** | `scripts=['triage.py']`, `findings=0`, chỉ stdlib |

## 3. Tự kiểm theo nguyên tắc S05

| Mục kiểm | Trạng thái | Bằng chứng |
|---|---|---|
| Chạy `scripts/triage.py` (mức tự do `low`) | **Đạt** | `permissions-matrix.md` §5 & `runtime-policy.json` (`degree_of_freedom`) |
| `allowed-tools` khai báo tối thiểu, không chứa `Write`/`Edit`/`WebFetch`/`Bash(*)` | **Đạt** | `audit_allowed_tools` + unit test phủ cả ngoặc lệch |
| Phân tách rõ vai trò advisory của `allowed-tools` vs sandbox của host | **Đạt** | `permissions-matrix.md` & `runtime-policy.json` |
| Script chạy non-interactive, lũy đẳng, chỉ đọc, tách `stdout`/`stderr` | **Đạt** | `RT-01`..`RT-04`, `RT-09`, `RT-11` |
| Phân biệt mã thoát lỗi dữ liệu (`2`) và lỗi biên quyền (`3`) | **Đạt** | `triage.py`, `--help`, `SKILL.md`, `references/decision-guide.md` |
| Đóng lỗ hổng S03 §4.3 (khóa allow-list thư mục đọc) | **Đạt** | `--allowed-dir` (`RT-05`..`RT-08`) |
| 0 phụ thuộc mới, 0 phát hiện AST từ kiểm toán S03 | **Đạt** | `RT-12` (`__future__`, `argparse`, `json`, `pathlib`, `re`, `stat`, `sys`, `typing`) |

## 4. Hạn chế còn lại (ghi nhận trung thực)

1. `allowed-tools` vẫn là trường experimental: mỗi host client (Claude Code, Antigravity, Codex) diễn giải khác nhau nên không được coi là ranh giới bảo mật duy nhất.
2. `--allowed-dir` là tùy chọn để giữ tương thích ngược với lệnh CLI cũ ở `README.md`/S01/S03; khi bọc `triage.py` thành MCP tool ở Module 2, server nên **bắt buộc truyền `--allowed-dir`**.
3. Chưa có test live xác nhận một host client bên thứ ba (như Claude Code) tự pre-approve đúng pattern `Bash(python3 */scripts/triage.py:*)`; hiện mới kiểm chứng trên parser tuân thủ đặc tả và subprocess thật.
