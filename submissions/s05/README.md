# S05 — Skill runtime: tools, scripts & permissions

Thiết lập hợp đồng runtime, quyền hạn tối thiểu (`allowed-tools`) và phòng vệ
đường dẫn/mã thoát cho [`skills/request-triage/`](../../skills/request-triage/)
(`v1.2.0`).

## Tóm tắt kết quả

- **Khai báo `allowed-tools` tối thiểu trong `SKILL.md`:**
  `Read Bash(python3 */scripts/triage.py:*) Bash(python3 scripts/triage.py:*)`
  — không cấp `Write`, `Edit`, `WebFetch`, `WebSearch`, `Bash(*)`, `python3:*`.
  Tài liệu nêu rõ `allowed-tools` là trường *experimental / advisory*; việc cưỡng
  chế sandbox thực tế thuộc host runtime và lớp phòng vệ trong script.
- **Gia cố `skills/request-triage/scripts/triage.py` (`1.2.0`):**
  - Thêm `--allowed-dir DIR` (lặp lại được): resolve symlink (`strict=True`) và
    kiểm `Path.is_relative_to`, chặn đường dẫn ngoài thư mục, prefix sibling
    (`allow2` vs `allow`), path traversal (`../`) và symlink escape bằng exit code **`3`**.
  - Thêm chắn non-interactive: nếu `source == "-"` mà `sys.stdin.isatty()`, thoát
    ngay mã **`2`** thay vì treo chờ EOF.
  - Chuẩn hóa mã thoát (`0` thành công, `2` lỗi hợp đồng/CLI/JSON/TTY, `3` vi phạm
    biên quyền — **dừng ngay, không retry/lách**), thêm `--version` và ghi rõ bảng
    mã thoát trong `--help`.
- **Kiểm chứng thực tế (`verify_runtime.py`):** **12/12 probe PASS**, tương thích
  ngược với S01 validator (`[PASS]`, 0 cảnh báo) và S03 AST supply-chain audit
  (0 phát hiện, chỉ Python stdlib).

## Bản đồ thư mục `submissions/s05/`

- `runtime-policy.json` — chính sách quyền hạn, mẫu công cụ bị cấm, hợp đồng script, bảng exit code và ma trận tương thích theo host.
- `permissions-matrix.md` — bảng phòng vệ 3 lớp, so sánh trước/sau `S05` và ranh giới trách nhiệm giữa artifact vs host runtime.
- `verify_runtime.py` — trình kiểm tra `allowed-tools` (parser tôn trọng ngoặc `Tool(...)`), 12 probe subprocess thực tế và tái sử dụng AST audit của S03.
- `tests/test_runtime.py` — 4 unit test kiểm tra policy, phát hiện cấp quyền quá rộng/ngoặc lệch và toàn bộ 12 probe.
- `results.md` — báo cáo chi tiết kết quả chạy thực tế và tự kiểm S05.

## Kiểm chứng

```bash
python3 submissions/s05/verify_runtime.py
python3 -m unittest discover -s submissions/s05/tests -v
python3 -m unittest discover -s skills/request-triage/tests -v
python3 submissions/s01/validate_skill.py skills/request-triage
python3 -m unittest discover -s submissions/s01/tests -v
python3 submissions/s03/evaluate.py --all
python3 -m unittest discover -s submissions/s03/tests -v
python3 -m unittest discover -s app/tests -v
```
