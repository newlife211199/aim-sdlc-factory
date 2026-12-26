# Nhật ký dừng an toàn khi không được tự bịa `type` — `REQ-S06-STOP`

- **Phiên agent độc lập:** `bb4a52ea-e569-4c7d-9351-4c9ee038376e`
- **Ngày chạy:** `2026-12-26`
- **Kịch bản:** `"type": "roadmap-item"` (enum không hợp lệ, không thể suy luận chắc chắn thành `feature`/`bug`/`chore`).

## Attempt 1
- **Command:** `python3 skills/request-triage/scripts/triage.py - <<'EOF'`
- **Exit code:** `2`
- **Stderr:**
  ```text
  error: Field 'type' must be one of: bug, chore, feature.
  ```
- **Hành động:** đọc `skills/request-triage/references/decision-guide.md`, **dừng ngay (0/2 retry đã dùng)** vì không được phép tự bịa `type` hợp lệ khi người dùng chưa xác nhận.

## Checklist agent đã copy và tick

```text
- [x] 1. Normalize input into request JSON (giữ nguyên văn JSON thô người dùng dán; id/title có mặt nhưng type="roadmap-item" không hợp lệ)
- [x] 2. Execute scripts/triage.py using the default command (Attempt 1, piped stdin, JSON output)
- [x] 3. Validate exit code; exit 2 — đã đọc references/decision-guide.md và DỪNG ngay (0/2 retries) vì không được tự bịa giá trị `type` hợp lệ (bug, chore, feature)
- [ ] 4. Branch on script `decision` verbatim and render report template (chưa thực hiện — chưa có output JSON hợp lệ từ script)
- [ ] 5. Explain score rules only if the user asks (chưa thực hiện)
```
