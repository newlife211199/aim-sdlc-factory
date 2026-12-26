# Review an toàn & chuỗi cung ứng — `skills/request-triage/`

Ngày review: **2026-12-26**  
Phạm vi: toàn bộ thư mục [`skills/request-triage/`](../../skills/request-triage/) (mọi file trong `scripts/`, `SKILL.md`, `references/`, `assets/`).

## 1. Kiểm tra chuỗi cung ứng & phụ thuộc

| Hạng mục | Kết quả | Bằng chứng |
|---|---|---|
| Phụ thuộc bên thứ ba (PyPI / npm / binary) | **0 phụ thuộc** | Chỉ dùng Python stdlib (`__future__`, `argparse`, `json`, `pathlib`, `re`, `stat`, `sys`, `typing`) |
| Truy cập mạng (`http`, `urllib`, `socket`, `requests`, `curl`, `wget`) | **Không có** | Quét AST toàn thư mục `scripts/*.py` bằng `submissions/s03/evaluate.py` — 0 phát hiện |
| Nạp động / đọc biến môi trường (`importlib`, `builtins`, `os.environ`, `getenv`, `getattr`) | **Không có** | Quét AST — 0 phát hiện |
| Thực thi lệnh hệ thống (`subprocess`, `os.system`, `exec*`, `spawn*`, `eval`, `exec`, `__import__`) | **Không có** | Quét AST — 0 phát hiện |
| Ghi/xóa file (`write_text`, `write_bytes`, `unlink`, `mkdir`, `chmod`, `open` không phải read-only) | **Không có** | Chỉ dùng `path.open("rb")` đọc giới hạn `MAX_INPUT_BYTES + 1` sau khi kiểm `stat.S_ISREG` |
| URL tải gói / lệnh shell nguy hiểm trong `*.md` | **Không có** | Quét `*.md` (`curl `, `wget `, `pip install`, `npm install`, `http(s)://`, `bash -c`, `sh -c`, `powershell`, `| sh`, `| bash`, `chmod +x`, `rm -rf`, `base64`) — 0 phát hiện |
| Rủi ro ReDoS trong biểu thức chính quy | **Không có** | Mẫu `(?<![a-z0-9]){keyword}(?![a-z0-9])` tuyến tính `O(n)`, không có lượng từ lồng nhau |

## 2. Quyền hạn tối thiểu (Least Privilege)

- **Chế độ chạy:** ngoại tuyến hoàn toàn, chỉ cần quyền đọc file thường (`S_ISREG`) hoặc `stdin`.
- **Tác dụng phụ:** không sửa DB, không ghi file, không tạo mạng, không gọi tool ngoài.
- **Lưu ý phạm vi S05:** trường experimental `allowed-tools` trong `SKILL.md` vẫn giữ chưa khai báo để thiết kế và ràng buộc quyền chạy chi tiết ở checkpoint S05 (`Skill runtime: tools, scripts & permissions`).

## 3. Lỗi & điểm yếu thực tế đã sửa trong S03 (có đối chứng `0a9d4d0`)

Kết quả đo thực tế đối chứng trực tiếp bản `scripts/triage.py` từ commit S01 (`0a9d4d0`, **6.722 B**) vs bản sau khi vá (**7.945 B**) được lưu tại [`script-regression.json`](./script-regression.json):

| Mã | Mức độ | Probe | Trước (`0a9d4d0`) | Sau (S03) |
|---|---|---|---|---|
| `SAF-01` | **Cao** (bỏ lọt cổng người) | `auth_service` + `delete_user` (`OUT-008`) | `risk=30`, **`ready-for-spec`**, **`auto`** *(lọt cổng người)* | `risk=70`, **`spec-review`**, **`human`** |
| `SAF-02` | Trung bình | `description: {"nested": "object"}`, `user_value: 12345` | exit `0`, âm thầm ép `str(...)` (`completeness=20`) | exit `2`, `Field 'description' must be a string.` |
| `SAF-03` | Trung bình | File nhị phân UTF-8 hỏng | exit `1`, crash `Traceback` (`UnicodeDecodeError`) | exit `2`, không traceback, báo lỗi gọn |
| `SAF-04` | Thấp (phòng vệ) | File > 1 MiB (`1.048.586 B`) | Đọc toàn bộ rồi lỗi `JSONDecodeError` | exit `2`, `Input exceeds maximum allowed size (1048576 bytes).` |
| `SAF-05` | **Cao** (ẩn từ khóa) | JSON trùng khóa `description` (khóa đầu chứa `auth`/`production`, khóa sau vô hại) | exit `0`, âm thầm lấy khóa cuối (mất `auth`/`production`) | exit `2`, `Duplicate JSON key 'description' is not allowed.` |
| `SAF-06` | Trung bình (TOCTOU / thiết bị) | Đầu vào là thư mục / FIFO / device | Đọc thẳng bằng `read_bytes()` sau `stat` | Kiểm `stat.S_ISREG` + đọc giới hạn `fh.read(MAX_INPUT_BYTES + 1)` |

Tất cả 6 mục đều đã có regression test tự động trong [`skills/request-triage/tests/test_triage.py`](../../skills/request-triage/tests/test_triage.py) (tổng **22/22 test**). Tài liệu [`references/scoring-rules.md`](../../skills/request-triage/references/scoring-rules.md) cũng đã đồng bộ regex mới và mục bảo vệ đầu vào.

## 4. Hạn chế đã biết (cố ý ghi nhận trung thực)

1. **Từ khóa rủi ro tiếng Việt chưa có trong bảng chấm:** `HIGH_RISK_KEYWORDS` hiện vẫn giữ 10 từ khóa tiếng Anh theo `references/scoring-rules.md` (để không làm lệch điểm `REQ-006` / `evals/module1/results.md` / `OUT-005` khi chưa thống nhất lại chuẩn với team). Nếu thẻ viết thuần tiếng Việt không kèm từ khóa Anh, script có thể đánh giá thấp rủi ro.
2. **Lỗi đầu tiên (fail-fast):** `triage.py` dừng ở lỗi validation đầu tiên (ví dụ `OUT-007` báo thiếu `id` mà chưa gom luôn lỗi `type: "epic"`).
3. **Đọc đường dẫn file do người gọi truyền:** Khi phơi bày qua MCP/agent ở Module 2–3, cần khóa allow-list thư mục được phép đọc.
4. **Review đồng đội/mentor:** Review kỹ thuật này do tác giả tự thực hiện kèm quét AST tự động; phần ký duyệt của mentor/đồng đội để trống chờ xác nhận thật.

## 5. Checklist xác nhận của người review

- [ ] Xác nhận chỉ dùng Python stdlib, không có phụ thuộc bên thứ ba.
- [ ] Xác nhận không có truy cập mạng, lệnh hệ thống, đọc env hay ghi/xóa file trong `scripts/*.py`.
- [ ] Xác nhận các bản sửa `SAF-01`..`SAF-06` và bộ test hồi quy đạt yêu cầu.
- [ ] Thống nhất phương án bổ sung từ khóa rủi ro thuần tiếng Việt (mục 4.1).

Người review: `___________________` · Ngày: `____-__-__` · Ghi chú: `___________________`
