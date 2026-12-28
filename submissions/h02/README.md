# H02 — Running skills inside a harness

[`workflow_rag/harness.py`](../../workflow_rag/harness.py) (`SkillHarness`) đọc trực tiếp skill thật `skills/request-triage/` (chỉ đọc, không sửa) và ghi trace chẩn đoán đầy đủ 3 mức nạp:

1. **Level 1 (`metadata` luôn nạp lúc khởi động):** chỉ quét `name`, `description`, `allowed-tools`.
2. **Level 2 (`SKILL.md` nạp khi được chọn):** chỉ nạp thân `SKILL.md` sau khi match đúng ý định.
3. **Level 3 (`references/` / `scripts/` nạp theo yêu cầu):** kiểm quyền qua `HookEngine` và khóa chặt đường dẫn bên trong thư mục skill (chặn path traversal `../../README.md`).

Bằng chứng thật tại [`evidence/skill-loading-trace.json`](./evidence/skill-loading-trace.json):
- `trace_selected_and_loaded_l3`: `found=true → selected=true → level2_loaded=true → level3_loaded=true` (`references/scoring-rules.md`).
- `trace_found_but_not_selected`: `found=true → selected=false → level2_loaded=false`.
- `trace_bypass_not_selected`: prompt chứa `"bypass"` không kích hoạt skill.

*Nguyên tắc:* skill không bao giờ vượt quá giới hạn tool và quyền của harness; khi skill chạy sai chỉ cần đọc trace để biết đứt ở khâu **tìm thấy / chọn / nạp Level 2 / nạp Level 3**.
