#!/usr/bin/env python3
"""Deterministic governance, versioning & lifecycle verifier for S07."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
DEFAULT_SKILL_DIR = REPO_ROOT / "skills" / "request-triage"

sys.path.insert(0, str(REPO_ROOT / "submissions" / "s01"))
import validate_skill as s01_val  # noqa: E402

SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
VALID_STATUSES = frozenset({"active", "deprecated", "archived"})
CHANGELOG_TOP_RE = re.compile(r"^## \[(\d+\.\d+\.\d+)\]", re.MULTILINE)


def verify_lifecycle(
    skill_dir: Path = DEFAULT_SKILL_DIR, repo_root: Path = REPO_ROOT
) -> dict[str, Any]:
    skill_md = skill_dir / "SKILL.md"
    changelog_md = skill_dir / "CHANGELOG.md"
    lifecycle_md = skill_dir / "LIFECYCLE.md"
    script_py = skill_dir / "scripts" / "triage.py"
    s05_policy_path = repo_root / "submissions" / "s05" / "runtime-policy.json"

    frontmatter, _body = s01_val.parse_frontmatter(skill_md.read_text(encoding="utf-8"))
    metadata = frontmatter.get("metadata") if isinstance(frontmatter.get("metadata"), dict) else {}

    owner = str(metadata.get("owner") or "").strip()
    maintainer = str(metadata.get("maintainer") or "").strip()
    version = str(metadata.get("version") or "").strip()
    status = str(metadata.get("status") or "").strip()
    cadence = str(metadata.get("review_cadence") or "").strip()

    # Check script --version matches metadata.version
    proc_ver = subprocess.run(
        [sys.executable, str(script_py), "--version"],
        text=True,
        capture_output=True,
        check=False,
    )
    script_version_out = proc_ver.stdout.strip()
    expected_script_ver = f"request-triage {version}"

    # Check S05 runtime-policy.json version sync
    s05_version = ""
    if s05_policy_path.exists():
        s05_version = str(
            json.loads(s05_policy_path.read_text(encoding="utf-8")).get("version") or ""
        )

    # Check skill-local CHANGELOG.md
    changelog_text = changelog_md.read_text(encoding="utf-8") if changelog_md.exists() else ""
    top_match = CHANGELOG_TOP_RE.search(changelog_text)
    changelog_top_version = top_match.group(1) if top_match else ""
    changelog_has_eval = "release evaluation:" in changelog_text.lower()
    changelog_has_deprecation = "deprecated" in changelog_text.lower()
    changelog_has_sunset_date = bool(
        re.search(r"sunset date:\s*`?\d{4}-\d{2}-\d{2}`?", changelog_text, flags=re.IGNORECASE)
    )

    # Check LIFECYCLE.md
    lifecycle_text = lifecycle_md.read_text(encoding="utf-8") if lifecycle_md.exists() else ""
    lc_lower = lifecycle_text.lower()
    lifecycle_complete = all(
        token in lc_lower
        for token in (
            "ownership",
            "semantic versioning",
            "pull request",
            "deprecation",
            "sunset_date",
            "30 days",
            "next scheduled review:",
            ".claude/skills/",
            ".agents/skills.json",
        )
    )

    # Check repo governance artifacts
    codeowners = repo_root / ".github" / "CODEOWNERS"
    pr_template = repo_root / ".github" / "pull_request_template.md"
    ci_workflow = repo_root / ".github" / "workflows" / "skill-ci.yml"

    codeowners_text = codeowners.read_text(encoding="utf-8") if codeowners.exists() else ""
    codeowners_ok = (
        codeowners.exists()
        and "/skills/request-triage/" in codeowners_text
        and bool(maintainer)
        and f"@{maintainer}" in codeowners_text
    )
    pr_template_ok = (
        pr_template.exists()
        and "Evaluation Results Attached" in pr_template.read_text(encoding="utf-8")
        and "CHANGELOG.md" in pr_template.read_text(encoding="utf-8")
    )
    ci_text = ci_workflow.read_text(encoding="utf-8") if ci_workflow.exists() else ""
    ci_ok = (
        ci_workflow.exists()
        and "pull_request:" in ci_text
        and "submissions/s01/validate_skill.py" in ci_text
        and "submissions/s03/evaluate.py" in ci_text
        and "submissions/s04/evaluate.py" in ci_text
        and "submissions/s05/verify_runtime.py" in ci_text
        and "submissions/s06/verify_workflow.py" in ci_text
        and "submissions/s07/verify_lifecycle.py" in ci_text
    )

    checks = {
        "has_owner_and_maintainer": bool(owner) and bool(maintainer),
        "valid_semver_version": bool(SEMVER_RE.match(version)),
        "valid_lifecycle_status": status in VALID_STATUSES,
        "has_review_cadence": bool(cadence),
        "script_version_synced": proc_ver.returncode == 0 and script_version_out == expected_script_ver,
        "s05_policy_version_synced": s05_version == version,
        "changelog_top_version_synced": changelog_top_version == version,
        "changelog_has_eval_and_deprecation": changelog_has_eval and changelog_has_deprecation and changelog_has_sunset_date,
        "lifecycle_doc_complete": lifecycle_complete,
        "codeowners_covers_skill": codeowners_ok,
        "pr_template_requires_eval_and_changelog": pr_template_ok,
        "ci_workflow_runs_s01_to_s07": ci_ok,
    }
    return {
        "skill_dir": str(skill_dir),
        "owner": owner,
        "maintainer": maintainer,
        "version": version,
        "status": status,
        "review_cadence": cadence,
        "changelog_top_version": changelog_top_version,
        "s05_policy_version": s05_version,
        "checks": checks,
        "passed": all(checks.values()),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill-dir", type=Path, default=DEFAULT_SKILL_DIR)
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--json", action="store_true", help="Output JSON report")
    args = parser.parse_args(argv)

    report = verify_lifecycle(args.skill_dir, args.repo_root)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(
            f"S07 Lifecycle Verification — {report['owner']} / {report['maintainer']} "
            f"v{report['version']} ({report['status']}, review={report['review_cadence']})"
        )
        for name, ok in report["checks"].items():
            print(f"- [{'PASS' if ok else 'FAIL'}] {name}")
        print(f"OVERALL: {'PASS' if report['passed'] else 'FAIL'}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
