from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

S05_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = S05_DIR.parents[1]
sys.path.insert(0, str(S05_DIR))

import verify_runtime  # noqa: E402


class S05RuntimeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = json.loads(
            (S05_DIR / "runtime-policy.json").read_text(encoding="utf-8")
        )

    def test_real_skill_passes_full_s05_verification(self):
        report = verify_runtime.verify()
        self.assertTrue(report["passed"], json.dumps(report, ensure_ascii=False, indent=2))
        self.assertEqual(report["probes_passed"], 12)
        self.assertEqual(report["probes_total"], 12)
        self.assertTrue(report["version_match"])
        self.assertTrue(report["allowed_tools_audit"]["passed"])

    def test_allowed_tools_audit_rejects_overly_broad_grants(self):
        for bad in (
            None,
            "",
            "Read Write Bash(python3 */scripts/triage.py:*)",
            "Read Bash(*)",
            "Read Bash(python3:*)",
            "Read Bash(curl:*) WebFetch",
            "Read Bash(python3 scripts/triage.py:*",
            "Read Bash(python3))",
        ):
            res = verify_runtime.audit_allowed_tools(bad, self.policy)
            self.assertFalse(res["passed"], f"Should have rejected: {bad!r}")
            self.assertTrue(res["errors"])

    def test_allowed_tools_audit_accepts_exact_least_privilege_policy(self):
        raw = self.policy["allowed_tools_raw"]
        res = verify_runtime.audit_allowed_tools(raw, self.policy)
        self.assertTrue(res["passed"], res["errors"])
        self.assertEqual(
            res["tokens"],
            [
                "Read",
                "Bash(python3 */scripts/triage.py:*)",
                "Bash(python3 scripts/triage.py:*)",
            ],
        )

    def test_policy_documents_exit_codes_degree_of_freedom_and_host_matrix(self):
        exit_codes = self.policy["script_contract"]["exit_codes"]
        self.assertEqual(set(exit_codes.keys()), {"0", "2", "3"})
        self.assertEqual(self.policy["script_contract"]["max_retries"], 2)
        self.assertFalse(self.policy["script_contract"]["destructive"])
        self.assertFalse(self.policy["script_contract"]["interactive"])
        self.assertTrue(self.policy["script_contract"]["idempotent"])
        self.assertEqual(self.policy["allowed_tools_status"], "experimental-advisory-only")
        self.assertGreaterEqual(len(self.policy["host_enforcement_matrix"]), 3)

        dof = self.policy["degree_of_freedom"]
        scripts = sorted(
            f"scripts/{p.name}"
            for p in (REPO_ROOT / "skills" / "request-triage" / "scripts").glob("*.py")
        )
        for rel in scripts:
            self.assertIn(rel, dof)
            self.assertIn(dof[rel]["level"], {"low", "medium", "high"})
            self.assertTrue(dof[rel]["reason"].strip())
        self.assertEqual(dof["scripts/triage.py"]["level"], "low")


if __name__ == "__main__":
    unittest.main()
