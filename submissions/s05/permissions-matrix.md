# Ma trận quyền hạn & phòng vệ đa tầng — `request-triage` (S05)

## 1. Nguyên tắc phân tách (Portable Artifact vs Host Runtime)

Theo chuẩn Agent Skills, **`SKILL.md` không tự cấp quyền cho chính nó**. Quyền
thực thi thực sự luôn đi qua **3 lớp phòng vệ độc lập**:

| Lớp | Cơ chế | Có phải biên bảo mật cứng? | Tác dụng thực tế |
|---|---|---|---|
| **Lớp 1 — Khai báo ý định (Artifact)** | `allowed-tools` trong `SKILL.md` | **Không** *(experimental, advisory)* | Thu hẹp ý định tối thiểu: chỉ `Read` và chạy `scripts/triage.py` |
| **Lớp 2 — Host Runtime** | Sandbox, allow-list, hộp thoại duyệt của client | **Có** | Chặn mạng, ghi file ngoài workspace, lệnh ngoài danh sách |
| **Lớp 3 — Phòng vệ trong script** | `--allowed-dir`, `S_ISREG`, `1 MiB`, no-TTY, stdlib-only, exit code rõ | **Có** *(tự bảo vệ khi được gọi)* | Chặn traversal, symlink escape, prefix trick (`allow2`), JSON trùng khóa, treo TTY |

## 2. So sánh trước (`<= S04`) vs sau (`S05`)

| Hạng mục | Trước (`<= S04`) | Sau (`S05`) |
|---|---|---|
| `allowed-tools` trong `SKILL.md` | Chưa khai báo | `Read Bash(python3 */scripts/triage.py:*) Bash(python3 scripts/triage.py:*)` |
| Khóa thư mục đầu vào (`--allowed-dir`) | Chưa có (mở mọi đường dẫn file thường) | Có (lặp lại được, `resolve(strict=True)` + `is_relative_to`, chặn symlink escape & `allow2`) |
| Mã thoát phân nhánh cho agent | Chỉ `0` và `2` | `0` (OK), `2` (lỗi hợp đồng/CLI/TTY — thử lại tối đa **2 lần** với input sửa, tổng 3 lượt), `3` (vi phạm biên thư mục — **dừng ngay**) |
| Bảo vệ `stdin` là TTY | Treo chờ người gõ EOF | Phát hiện `isatty()` → thoát ngay mã `2` |
| Tự mô tả runtime (`--help` / `--version`) | Chỉ mô tả đối số cơ bản | Ghi rõ bảng exit code trong `--help` và có `--version` (`1.2.0`) |

## 3. Quyền được cấp vs quyền bị cấm

| Quyền / Năng lực | Trạng thái | Lý do |
|---|---|---|
| Đọc file đầu vào (`Read`, `open("rb")`) | Cho phép *(ưu tiên trong `--allowed-dir`)* | Chỉ cần đọc JSON yêu cầu |
| Chạy `scripts/triage.py` | Cho phép | Nguồn duy nhất tính điểm và quyết định cổng |
| Ghi/sửa/xóa file (`Write`, `Edit`, `unlink`) | **Cấm** | Skill chỉ triage, không sửa repo/DB |
| Shell tùy ý (`Bash(*)`, `python3 -c`, `sh -c`) | **Cấm** | Tránh thực thi mã ngoài script đã kiểm toán |
| Mạng (`WebFetch`, `WebSearch`, `urllib`, `socket`) | **Cấm** | Nguyên tắc ngoại tuyến & không rò rỉ dữ liệu |
| Đọc biến môi trường (`os.environ`, `getenv`) | **Cấm** | Không cần khóa API hay secret |
| Nhắc tương tác trên TTY (`input()`, chờ EOF) | **Cấm** | Agent chạy non-interactive, tránh treo vô hạn |

## 4. Tương thích `allowed-tools` theo từng host

| Host | Hành vi với `allowed-tools` | Nơi cưỡng chế thật |
|---|---|---|
| **Claude Code** | Pre-approve mẫu tool khớp (tính năng experimental) | Permission mode, sandbox và hỏi duyệt người dùng |
| **Antigravity** | Siêu dữ liệu định hướng (không coi là biên duy nhất) | Terminal sandbox, phạm vi workspace và hỏi duyệt |
| **Codex / client chuẩn Agent Skills** | Có thể bỏ qua trường experimental | Chính sách sandbox của host + cờ `--allowed-dir` |

## 5. Mức tự do (Degree of Freedom — theo G2 DoD mục 4 / S05)

| Thành phần trong `skills/request-triage/` | Mức tự do | Vì sao chọn mức này |
|---|---|---|
| `scripts/triage.py` | **`low`** *(script cố định, không tự ứng biến)* | Chấm điểm, ngưỡng rủi ro `70`, và cổng `human`/`auto` dễ sai và ảnh hưởng an toàn; agent bắt buộc chạy đúng script, không tự nhẩm điểm hay sửa quy tắc |
| `assets/request-template.json` | **`medium`** *(mẫu có tham số)* | Khung JSON cố định 8 trường nhưng cho phép để trống trường thiếu (không bịa dữ kiện) |
| `assets/triage-report-template.md` | **`medium`** *(mẫu có tham số)* | Giữ nguyên số liệu từ script và đúng 1 nhánh `decision`, linh hoạt cách trình bày ngắn gọn |
| `references/scoring-rules.md` | **`high`** *(hướng dẫn văn bản)* | Chỉ đọc khi người dùng hỏi lý do tính điểm; giải thích linh hoạt theo đúng quy tắc đã khớp |
| `references/decision-guide.md` | **`high`** *(hướng dẫn văn bản)* | Xử lý tình huống biên, lỗi `TriageError` và giải thích từ chối injection/bypass |
