# M01 — Agent multiplexing (3 nhánh song song không xung đột)

Ba phiên agent thực tế chạy song song trên 3 worktree & nhánh Git tách biệt hoàn toàn (fork từ commit `e7ef9e4`), mỗi phiên chỉ sửa đúng phạm vi file được giao theo hợp đồng `M02`:

| Nhánh | Commit | Phạm vi file duy nhất | Kết quả |
|---|---|---|---|
| `m3-m01-tests` | `b524101` | `submissions/m01/tests/test_multi_agent_contracts.py` | **25/25 tests PASS** (`-W error`, 0 warnings) |
| `m3-m01-docs` | `a5ec5e6` | `submissions/m02/delegation-contracts.md`, `submissions/m02/topology-and-mcp-vs-a2a.md` | 2 tài liệu `M02` / `AG 13` / `AG 14` |
| `m3-m01-review` | `6a633be` | `submissions/m03/reconciliation-report.md`, `submissions/m03/review-findings.json` | 15 finding thực tế + 3 `XREF`, đối chiếu M03 |

- Kiểm tra giao cắt file (`check_file_collisions`): **`[]` (0 xung đột)**.
- Đã merge `--no-ff` cả 3 nhánh vào `feature/module3-agent`, sau đó vá toàn bộ finding HIGH + trọng yếu và chạy lại toàn bộ suite chung (**89/89 tests PASS**).
- So sánh chi phí đo thực tế vs baseline 1 phiên (`1085` tok vs `1217` tok, `+132` tok / `1.12x` trên fixture ngoại tuyến gọn; ghi rõ kỳ vọng thực tế `3x–5x` với LLM nhiều lượt theo `AG 13`): xem [`baseline-vs-multi.json`](./baseline-vs-multi.json).
