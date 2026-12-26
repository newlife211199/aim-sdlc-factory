# Changelog — `request-triage`

All notable changes to this skill follow Semantic Versioning (SemVer).
Every release attaches evaluation evidence and notes any deprecated behavior.

## [1.3.0] — 2026-12-26 (Active)

- **Governance & Lifecycle (S07):**
  - Added `maintainer`, `status: active`, and `review_cadence: quarterly` in `SKILL.md` frontmatter.
  - Added skill-local [CHANGELOG.md](./CHANGELOG.md) and [LIFECYCLE.md](./LIFECYCLE.md) (owner, SemVer, PR release gate, multi-client install map, and 30-day deprecation/sunset policy).
  - Added repo governance: `.github/CODEOWNERS`, `.github/pull_request_template.md`, and `.github/workflows/skill-ci.yml`.
  - Synced `scripts/triage.py --version` and `submissions/s05/runtime-policy.json` to `1.3.0`.
- **Release evaluation:** `submissions/s07/verify_lifecycle.py` PASS; all S01, S03, S04, S05, S06, skill, and app checks pass (see `submissions/s07/results.md`).

## [1.2.0] — 2026-12-26 (Superseded by `1.3.0`)

- **Runtime & Permissions (S05):**
  - Declared minimal experimental `allowed-tools` in `SKILL.md` (`Read Bash(python3 */scripts/triage.py:*) Bash(python3 scripts/triage.py:*)`).
  - Added `--allowed-dir` (exit code `3` on traversal/symlink/prefix escape), TTY `stdin` refusal (exit code `2`), `--version`, and exit-code docs in `--help`.
  - Documented `degree_of_freedom` (`scripts/triage.py` = `low`, `assets/` = `medium`, `references/` = `high`) and `max_retries: 2`.
- **Workflows & Feedback Loops (S06):**
  - Added copyable 5-step `- [ ]` checklist, single recommended default (`stdin` + JSON), bounded `Validate → Fix → Re-validate` loop (at most 2 retries = 3 total attempts; exit `3` stops immediately).
- **Release evaluation:** `s05/verify_runtime.py` **12/12 PASS**, `s06/verify_workflow.py` **PASS** (11/11 check + 3/3 simulation + 2/2 anti-drift), `request-triage/tests` **27/27 OK**.

## [1.1.0] — 2026-12-26 (Deprecated — sunset after `2027-01-25`)

- **Description & Trigger Engineering (S04):**
  - Refined `description` to **663/1.024** chars (`v3_s04_final`): EN+VI trigger phrases, `.json` cue, `intake/spec` routing, full sibling exclusions (`spec-writer`, `ac-extractor`, `pr-test-recorder`), and human gate bypass exclusion.
- **Release evaluation:** Fair bilingual length-normalized lexical pre-filter F1 **69.6% → 83.3%** (`VI_recall` 2/6 → 5/6), LLM 4-skill competing catalog **30/30**, `AMB-03` isolated 3/3 `none`.
- **Deprecation note:** Deprecated on `2026-12-26`; **sunset date: `2027-01-25`** (30-day notice window). Lacked `--allowed-dir`, `allowed-tools`, and the copyable S06 checklist; upgrade to `1.3.0`.

## [1.0.0] — 2026-12-26 (Deprecated — sunset after `2027-01-25`)

- **Skill Anatomy & Safety Baseline (S01 / S03):**
  - Upgraded to portable 3-tier Agent Skill (`SKILL.md`, `references/`, `assets/`, `scripts/triage.py`, `examples/`).
  - Hardened `scripts/triage.py` (`SAF-01`..`SAF-06`: snake_case risk boundary, strict optional strings, UTF-8 handling, 1 MiB cap, duplicate JSON key rejection, `S_ISREG` file read).
- **Release evaluation:** `s01/validate_skill.py` PASS (0 errors, 0 warnings), S03 outcome **7/8 → 8/8** (fair) / **1/8 → 8/8** (strict contract), S03 trigger **28/28**, AST supply-chain audit **0 findings**.
- **Deprecation note:** Deprecated on `2026-12-26`; **sunset date: `2027-01-25`** (30-day notice window). Narrower EN/VI description (`582` chars) missing `pr-test-recorder` and gate-bypass exclusions; upgrade to `1.3.0`.
