# Distribution & Lifecycle Policy — `request-triage`

## 1. Ownership

- **Owner (team):** `aim-sdlc-factory`
- **Maintainer:** `@NguyenVanHoang19` (see `.github/CODEOWNERS`)
- **Review cadence:** `quarterly` (next scheduled review: `2027-03-26`, or immediately after any scoring-rule, security, or client-compatibility change)
- **Escalation:** Changes touching risk keywords, human gates, or script privileges require peer/mentor review before merging to `main`.

## 2. Semantic Versioning (`MAJOR.MINOR.PATCH`)

Version lives in `SKILL.md` (`metadata.version`) and stays synchronized with `scripts/triage.py` (`SCRIPT_VERSION`), `submissions/s05/runtime-policy.json`, and the top entry of `CHANGELOG.md`:

- **MAJOR (`X.0.0`):** breaking input/output contract, renamed skill folder, or changed exit-code semantics.
- **MINOR (`1.X.0`):** backwards-compatible capability, description/trigger tuning, permission tightening, or governance docs.
- **PATCH (`1.2.X`):** bug fixes or typo corrections that do not change the contract or routing behavior.

## 3. Release & Change Gate (PR Workflow)

Every change to `skills/request-triage/` follows this path:

1. Branch from `main` (never push breaking skill edits directly to `main`).
2. Update `metadata.version`, `SCRIPT_VERSION` (if script/release bumped), `submissions/s05/runtime-policy.json`, and `CHANGELOG.md`.
3. Open a Pull Request using `.github/pull_request_template.md` with **evaluation results attached** (structure, trigger precision/recall, outcome vs baseline, runtime probes, workflow checks).
4. Require green CI (`.github/workflows/skill-ci.yml`) and peer/mentor review before merging.
5. Tag completed module milestones as `module-<n>-v1` (per `CLAUDE.md`).

## 4. Distribution Locations (Multi-Client Map)

| Client / Scope | Discovery Location | Notes |
|---|---|---|
| **Antigravity (project)** | `.agents/skills.json` → `skills/` | Active in this repo |
| **Claude Code (project)** | `.claude/skills/request-triage/` | Copy or symlink directory from `skills/request-triage/` |
| **Claude Code (personal)** | `~/.claude/skills/request-triage/` | User-local install |
| **Codex / Agent Skills CLI** | `.agents/skills/request-triage/` | Repo-scoped discovery |
| **Plugin / marketplace bundle** | Packaged bundle containing `skills/request-triage/` | For cross-repo team distribution |

## 5. Deprecation & Sunset Policy

When a version or skill is superseded:

1. **Mark status & dates:** set `metadata.status: deprecated` in `SKILL.md` and record `deprecated_at` (`YYYY-MM-DD`), **`sunset_date`** (`deprecated_at + 30 days`), and `replacement` in `CHANGELOG.md`.
2. **Notice window:** keep the deprecated release readable for **at least 30 days** after announcing the replacement in `CHANGELOG.md` and the PR description.
3. **Migration guide:** state the exact replacement path and any breaking contract changes.
4. **Sunset / archive:** after the 30-day window (`sunset_date`) and confirmation that no active board/CI workflow references the old skill, move it to `archive/` (preserving git history and evaluation artifacts) instead of hard-deleting.
5. **Security emergency:** high-severity safety flaws bypass the 30-day window; ship a patched version immediately and note the retired version in `CHANGELOG.md`.
