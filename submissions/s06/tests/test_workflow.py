from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

S06_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = S06_DIR.parents[1]
SKILL_DIR = REPO_ROOT / "skills" / "request-triage"

sys.path.insert(0, str(S06_DIR))
import verify_workflow  # noqa: E402


class S06WorkflowTest(unittest.TestCase):
    def test_real_skill_md_passes_all_s06_workflow_checks(self):
        res = verify_workflow.check_skill_workflow(SKILL_DIR / "SKILL.md")
        self.assertTrue(res["passed"], res)
        self.assertTrue(str(res["module"]).startswith("m1-"), res["module"])
        self.assertEqual(res["checklist_count"], 5)
        self.assertEqual(res["ordered_step_count"], 5)
        self.assertLessEqual(res["body_lines"], 500)
        self.assertEqual(res["time_sensitive_hits"], [])

    def test_bounded_loop_simulations_all_pass(self):
        loops = verify_workflow.run_bounded_loop_simulation(SKILL_DIR)
        self.assertTrue(loops["passed"], loops)
        self.assertEqual(len(loops["scenario_1_recover_in_2_retries"]["attempts"]), 3)
        self.assertEqual(loops["scenario_1_recover_in_2_retries"]["attempts"][-1]["exit_code"], 0)
        self.assertEqual(len(loops["scenario_2_hard_cap_stop_after_3_attempts"]["attempts"]), 3)
        self.assertEqual(len(loops["scenario_3_exit3_immediate_stop"]["attempts"]), 1)
        self.assertEqual(loops["scenario_3_exit3_immediate_stop"]["attempts"][0]["exit_code"], 3)

    def test_workflow_checker_flags_missing_checklist_and_time_sensitive_text(self):
        weak = (
            "---\nname: demo\ndescription: Demo.\n---\n\n"
            "# Demo\n\nAs of 2026 currently this works. Do whatever seems best.\n"
        )
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False, encoding="utf-8") as tmp:
            tmp.write(weak)
            tmp_path = Path(tmp.name)
        try:
            res = verify_workflow.check_skill_workflow(tmp_path)
            self.assertFalse(res["passed"])
            self.assertFalse(res["checks"]["copyable_checklist_5_steps"])
            self.assertFalse(res["checks"]["bounded_retry_cap_2_retries_3_total"])
            self.assertFalse(res["checks"]["single_recommended_default"])
            self.assertFalse(res["checks"]["no_time_sensitive_statements"])
        finally:
            tmp_path.unlink(missing_ok=True)

    def test_evidence_logs_exist_and_capture_real_session_ids(self):
        rec = (S06_DIR / "evidence" / "loop-recovery-log.md").read_text(encoding="utf-8")
        stop = (S06_DIR / "evidence" / "loop-stop-log.md").read_text(encoding="utf-8")
        self.assertIn("3ed1f7af-f93b-47d3-947f-2771d28169ca", rec)
        self.assertIn("Attempt 1", rec)
        self.assertIn("Attempt 2", rec)
        self.assertIn("Attempt 3", rec)
        self.assertIn("bb4a52ea-e569-4c7d-9351-4c9ee038376e", stop)
        self.assertIn("0/2 retry", stop)

    def test_evidence_matches_live_triage_script_output(self):
        check = verify_workflow.verify_evidence_matches_live_script(
            SKILL_DIR, S06_DIR / "evidence"
        )
        self.assertTrue(check["passed"], check)

    def test_workflow_checker_flags_missing_exit3_and_decision_branches(self):
        partial = (
            "---\nname: demo\ndescription: Demo.\n---\n\n"
            "# Demo\n\n"
            "- [ ] 1. One\n- [ ] 2. Two\n- [ ] 3. Three\n- [ ] 4. Four\n- [ ] 5. Five\n\n"
            "1. **One**\n2. **Two**\n3. **Three**\n4. **Four**\n5. **Five**\n"
            "Recommended default: run script. Validate → Fix → Re-validate.\n"
        )
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False, encoding="utf-8") as tmp:
            tmp.write(partial)
            tmp_path = Path(tmp.name)
        try:
            res = verify_workflow.check_skill_workflow(tmp_path)
            self.assertFalse(res["checks"]["decision_branches_present"])
            self.assertFalse(res["checks"]["exit_3_immediate_stop"])
            self.assertFalse(res["checks"]["bounded_retry_cap_2_retries_3_total"])
        finally:
            tmp_path.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
