## Summary

<!-- Mô tả ngắn thay đổi skill/code và lý do -->

## Skill Governance Checklist (S07)

- [ ] `metadata.owner`, `metadata.maintainer`, `metadata.status` và `metadata.version` (SemVer) đã cập nhật đúng trong `skills/<name>/SKILL.md`
- [ ] Phiên bản đồng bộ giữa `SKILL.md`, `scripts/triage.py --version`, `submissions/s05/runtime-policy.json` và mục đầu của `skills/<name>/CHANGELOG.md`
- [ ] `skills/<name>/CHANGELOG.md` ghi rõ thay đổi, kết quả đánh giá đính kèm và ghi chú deprecation (nếu thay thế phiên bản cũ)
- [ ] `submissions/s07/verify_lifecycle.py` và toàn bộ kiểm tra CI xanh
- [ ] Nếu thay đổi script/quyền hạn/`HIGH_RISK_KEYWORDS`: đã review bảo mật & được đồng đội/mentor duyệt

## Evaluation Results Attached

- Structure (`s01/validate_skill.py`):
- Outcome & Safety (`s03/evaluate.py --all`):
- Trigger Precision/Recall (`s04/evaluate.py`):
- Runtime & Permissions (`s05/verify_runtime.py`):
- Workflow & Loops (`s06/verify_workflow.py`):
- Lifecycle (`s07/verify_lifecycle.py`):
- Unit tests (`app`, `skills`, `submissions/s01..s07`):

## Deprecation / Migration Notes

<!-- Ghi rõ phiên bản cũ bị thay thế, cửa sổ 30 ngày, và hướng dẫn nâng cấp (hoặc N/A) -->
