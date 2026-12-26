# S07 — Skill distribution & lifecycle

Quản trị [`skills/request-triage/`](../../skills/request-triage/) như một tài
sản code chính thức của team (`v1.3.0`, phát hành qua **Pull Request** có
changelog, kết quả đánh giá và CI tự động).

## Thành phần quản trị S07

1. **Metadata sở hữu & vòng đời trong [`skills/request-triage/SKILL.md`](../../skills/request-triage/SKILL.md):**
   - `owner: aim-sdlc-factory`, `maintainer: NguyenVanHoang19`, `version: "1.3.0"` (SemVer), `status: active`, `review_cadence: quarterly`, `module: m1-s07`.
   - Đồng bộ phiên bản giữa `SKILL.md`, `scripts/triage.py --version`, `submissions/s05/runtime-policy.json` và mục đầu của `skills/request-triage/CHANGELOG.md`.
2. **Changelog theo từng release kèm kết quả eval:** [`skills/request-triage/CHANGELOG.md`](../../skills/request-triage/CHANGELOG.md) (`1.0.0` Deprecated → `1.1.0` Deprecated → `1.2.0` Superseded → `1.3.0` Active).
3. **Chính sách phân phối & ngừng dùng (deprecation/sunset):** [`skills/request-triage/LIFECYCLE.md`](../../skills/request-triage/LIFECYCLE.md) (bản đồ cài đa client Antigravity / Claude Code project & personal / Codex / plugin bundle, cửa sổ deprecation 30 ngày, chuyển `archive/` thay vì xóa cứng).
4. **Cơ chế quản trị GitHub:**
   - [`.github/CODEOWNERS`](../../.github/CODEOWNERS)
   - [`.github/pull_request_template.md`](../../.github/pull_request_template.md)
   - [`.github/workflows/skill-ci.yml`](../../.github/workflows/skill-ci.yml) (chạy offline toàn bộ S01–S07 và unit tests trên mọi PR vào `main`)
5. **Verifier & unit test:** [`verify_lifecycle.py`](./verify_lifecycle.py) (12 invariant) và [`tests/test_lifecycle.py`](./tests/test_lifecycle.py) (3 unit test).

## Kiểm chứng

```bash
python3 submissions/s07/verify_lifecycle.py
python3 -m unittest discover -s submissions/s07/tests -v
```
