from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

S07_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = S07_DIR.parents[1]
SKILL_DIR = REPO_ROOT / "skills" / "request-triage"

sys.path.insert(0, str(S07_DIR))
import verify_lifecycle  # noqa: E402


class S07LifecycleTest(unittest.TestCase):
    def test_real_skill_passes_all_s07_lifecycle_checks(self):
        report = verify_lifecycle.verify_lifecycle(SKILL_DIR, REPO_ROOT)
        self.assertTrue(report["passed"], json.dumps(report, ensure_ascii=False, indent=2))
        self.assertEqual(report["version"], "1.3.0")
        self.assertEqual(report["status"], "active")
        self.assertEqual(report["changelog_top_version"], "1.3.0")
        self.assertEqual(report["s05_policy_version"], "1.3.0")

    def test_verifier_detects_version_drift_and_missing_governance(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            skill = root / "skills" / "request-triage"
            shutil.copytree(SKILL_DIR, skill)
            (root / "submissions" / "s05").mkdir(parents=True)
            (root / "submissions" / "s05" / "runtime-policy.json").write_text(
                json.dumps({"version": "1.2.0"}), encoding="utf-8"
            )
            # Break version sync and remove CODEOWNERS / CI / PR template
            report = verify_lifecycle.verify_lifecycle(skill, root)
            self.assertFalse(report["passed"])
            self.assertFalse(report["checks"]["s05_policy_version_synced"])
            self.assertFalse(report["checks"]["codeowners_covers_skill"])
            self.assertFalse(report["checks"]["pr_template_requires_eval_and_changelog"])
            self.assertFalse(report["checks"]["ci_workflow_runs_s01_to_s07"])

    def test_verifier_rejects_bad_semver_and_missing_owner(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            skill = root / "skills" / "request-triage"
            shutil.copytree(SKILL_DIR, skill)
            skill_md = skill / "SKILL.md"
            text = skill_md.read_text(encoding="utf-8")
            text = text.replace('version: "1.3.0"', 'version: "v1-beta"')
            text = text.replace("  owner: aim-sdlc-factory\n", "")
            text = text.replace("  status: active\n", "  status: unknown\n")
            skill_md.write_text(text, encoding="utf-8")

            report = verify_lifecycle.verify_lifecycle(skill, root)
            self.assertFalse(report["passed"])
            self.assertFalse(report["checks"]["has_owner_and_maintainer"])
            self.assertFalse(report["checks"]["valid_semver_version"])
            self.assertFalse(report["checks"]["valid_lifecycle_status"])

    def test_verifier_detects_missing_sunset_date_and_codeowners_mismatch(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            skill = root / "skills" / "request-triage"
            shutil.copytree(SKILL_DIR, skill)
            gh_dir = root / ".github"
            gh_dir.mkdir()
            (gh_dir / "CODEOWNERS").write_text(
                "/skills/request-triage/ @someone-else\n", encoding="utf-8"
            )
            cl = skill / "CHANGELOG.md"
            cl.write_text(
                cl.read_text(encoding="utf-8").replace("sunset date:", "retired:"),
                encoding="utf-8",
            )
            report = verify_lifecycle.verify_lifecycle(skill, root)
            self.assertFalse(report["passed"])
            self.assertFalse(report["checks"]["codeowners_covers_skill"])
            self.assertFalse(report["checks"]["changelog_has_eval_and_deprecation"])


if __name__ == "__main__":
    unittest.main()
