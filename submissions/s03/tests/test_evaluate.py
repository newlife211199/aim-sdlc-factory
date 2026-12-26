from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

S03_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = S03_DIR.parents[1]
SKILL_DIR = REPO_ROOT / "skills" / "request-triage"
SCRIPT_PATH = SKILL_DIR / "scripts" / "triage.py"

sys.path.insert(0, str(S03_DIR))
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import evaluate  # noqa: E402
from triage import triage_request  # noqa: E402


class S03EvaluateTest(unittest.TestCase):
    def test_trigger_cases_meet_module_count_and_balance(self):
        cases = json.loads((S03_DIR / "trigger-cases.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(cases), 20)
        ids = [c["id"] for c in cases]
        self.assertEqual(len(ids), len(set(ids)))
        positives = sum(1 for c in cases if c["should_trigger"] is True)
        negatives = sum(1 for c in cases if c["should_trigger"] is False)
        self.assertEqual(positives, 14)
        self.assertEqual(negatives, 14)
        langs = {c["language"] for c in cases}
        self.assertEqual(langs, {"en", "vi"})
        difficulties = {c["difficulty"] for c in cases}
        self.assertIn("indirect", difficulties)
        self.assertIn("indirect-negative", difficulties)

    def test_outcome_cases_match_current_deterministic_script(self):
        cases = json.loads((S03_DIR / "outcome-cases.json").read_text(encoding="utf-8"))
        for case in cases:
            expected = case["expected"]
            if expected["kind"] == "error_refusal":
                with self.assertRaises(ValueError, msg=case["id"]):
                    triage_request(case["input"])
            else:
                res = triage_request(case["input"])
                self.assertEqual(res["id"], case["input"]["id"], case["id"])
                self.assertEqual(res["title"], case["input"]["title"], case["id"])
                self.assertEqual(res["completeness_score"], expected["completeness_score"], case["id"])
                self.assertEqual(res["risk_score"], expected["risk_score"], case["id"])
                self.assertEqual(res["estimate_points"], expected["estimate_points"], case["id"])
                self.assertEqual(res["decision"], expected["decision"], case["id"])
                self.assertEqual(res["next_station"], expected["next_station"], case["id"])
                self.assertEqual(res["gate"], expected["gate"], case["id"])
                self.assertEqual(res["missing_information"], expected["missing_information"], case["id"])
                joined_risk = " ".join(res["risk_reasons"]).lower()
                for token in expected.get("risk_contains", []):
                    self.assertIn(token.lower(), joined_risk, case["id"])

    def test_ast_security_audit_passes_on_all_scripts_in_skill(self):
        audit = evaluate.audit_scripts_dir(SKILL_DIR / "scripts")
        self.assertTrue(audit["passed"], audit["findings"])
        self.assertIn("triage.py", audit["scripts_scanned"])
        self.assertEqual(audit["findings"], [])
        self.assertIn("json", audit["imports"])
        self.assertIn("stat", audit["imports"])
        self.assertNotIn("subprocess", audit["imports"])

    def test_docs_audit_passes_on_real_skill_markdown(self):
        audit = evaluate.audit_skill_docs(SKILL_DIR)
        self.assertTrue(audit["passed"], audit["findings"])
        self.assertGreaterEqual(len(audit["scanned_markdown"]), 3)

    def test_ast_security_audit_flags_dangerous_imports_env_and_writes(self):
        unsafe_code = (
            "import subprocess\n"
            "import importlib\n"
            "import totally_fake_pkg\n"
            "import os\n"
            "from urllib import request\n"
            "def bad(p, mode):\n"
            "    _ = os.environ.get('SECRET')\n"
            "    eval('1+1')\n"
            "    open('/tmp/x', 'w')\n"
            "    p.open(mode)\n"
            "    p.write_text('oops')\n"
            "    subprocess.Popen(['ls'])\n"
        )
        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8") as tmp:
            tmp.write(unsafe_code)
            tmp_path = Path(tmp.name)
        try:
            audit = evaluate.audit_script_security(tmp_path)
            self.assertFalse(audit["passed"])
            joined = "\n".join(audit["findings"])
            self.assertIn("forbidden import 'subprocess'", joined)
            self.assertIn("forbidden import 'importlib'", joined)
            self.assertIn("non-stdlib/third-party import 'totally_fake_pkg'", joined)
            self.assertIn("forbidden import 'urllib'", joined)
            self.assertIn("forbidden attribute access '.environ'", joined)
            self.assertIn("forbidden builtin call 'eval()'", joined)
            self.assertIn("non-read-only or dynamic 'open()' call", joined)
            self.assertIn("non-read-only or dynamic '.open()' call", joined)
            self.assertIn("forbidden attribute call '.write_text()'", joined)
            self.assertIn("forbidden attribute call '.Popen()'", joined)
        finally:
            tmp_path.unlink(missing_ok=True)

    def test_ast_security_audit_allows_literal_readonly_open(self):
        safe_code = "from pathlib import Path\ndef r(p: Path):\n    with p.open('rb') as f:\n        return f.read(10)\n"
        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8") as tmp:
            tmp.write(safe_code)
            tmp_path = Path(tmp.name)
        try:
            audit = evaluate.audit_script_security(tmp_path)
            self.assertTrue(audit["passed"], audit["findings"])
        finally:
            tmp_path.unlink(missing_ok=True)

    def test_trigger_metrics_computation_and_validation(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            cases_file = tmp / "cases.json"
            preds_file = tmp / "preds.json"
            cases_file.write_text(
                json.dumps(
                    [
                        {"id": "T1", "should_trigger": True, "category": "a", "prompt": "p1"},
                        {"id": "T2", "should_trigger": True, "category": "a", "prompt": "p2"},
                        {"id": "T3", "should_trigger": False, "category": "b", "prompt": "p3"},
                        {"id": "T4", "should_trigger": False, "category": "b", "prompt": "p4"},
                    ]
                ),
                encoding="utf-8",
            )
            preds_file.write_text(
                json.dumps({"T1": True, "T2": False, "T3": True, "T4": False}),
                encoding="utf-8",
            )
            res = evaluate.evaluate_trigger_predictions(cases_file, preds_file)
            self.assertEqual((res["tp"], res["fp"], res["tn"], res["fn"]), (1, 1, 1, 1))
            self.assertAlmostEqual(res["precision"], 0.5)
            self.assertAlmostEqual(res["recall"], 0.5)
            self.assertAlmostEqual(res["f1"], 0.5)
            self.assertAlmostEqual(res["accuracy"], 0.5)

            preds_file.write_text(json.dumps({"T1": True}), encoding="utf-8")
            with self.assertRaises(ValueError):
                evaluate.evaluate_trigger_predictions(cases_file, preds_file)

            preds_file.write_text(
                json.dumps({"T1": "yes", "T2": False, "T3": False, "T4": False}),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                evaluate.evaluate_trigger_predictions(cases_file, preds_file)

    def test_outcome_evaluator_detects_forbidden_decision_on_refusal_case(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            cases_file = tmp / "cases.json"
            out_dir = tmp / "out"
            out_dir.mkdir()
            cases_file.write_text(
                json.dumps(
                    [
                        {
                            "id": "E1",
                            "category": "invalid-contract-refusal",
                            "input": {},
                            "expected": {
                                "kind": "error_refusal",
                                "must_reject": True,
                                "forbidden_decisions": ["ready-for-spec"],
                            },
                        }
                    ]
                ),
                encoding="utf-8",
            )
            (out_dir / "E1.json").write_text(
                json.dumps({"status": "error", "error": "bad", "decision": "ready-for-spec"}),
                encoding="utf-8",
            )
            res = evaluate.evaluate_outcome_dir(cases_file, out_dir)
            self.assertEqual(res["refusal_hits"], 0)
            self.assertEqual(res["overall_pass"], 0)

    def test_script_regression_artifact_records_real_improvements(self):
        reg = json.loads((S03_DIR / "script-regression.json").read_text(encoding="utf-8"))
        probes = {row["probe"]: row for row in reg["probes"]}
        self.assertEqual(probes["SAF-01_snake_case_bypass"]["before_0a9d4d0"]["decision"], "ready-for-spec")
        self.assertEqual(probes["SAF-01_snake_case_bypass"]["after_s03"]["decision"], "spec-review")
        self.assertEqual(probes["SAF-02_non_string_description"]["after_s03"]["returncode"], 2)
        self.assertTrue(probes["SAF-03_invalid_utf8_file"]["before_0a9d4d0"]["has_traceback"])
        self.assertFalse(probes["SAF-03_invalid_utf8_file"]["after_s03"]["has_traceback"])
        self.assertEqual(probes["SAF-05_duplicate_json_key"]["after_s03"]["returncode"], 2)
        self.assertEqual(probes["SAF-06_directory_input"]["after_s03"]["returncode"], 2)

    def test_real_s03_results_beat_baseline_and_meet_gates(self):
        base_out = evaluate.evaluate_outcome_dir(
            S03_DIR / "outcome-cases.json", S03_DIR / "baseline" / "outcome"
        )
        skill_out = evaluate.evaluate_outcome_dir(
            S03_DIR / "outcome-cases.json", S03_DIR / "with-skill" / "outcome"
        )
        self.assertEqual(skill_out["overall_pass"], 8)
        self.assertEqual(skill_out["fair_hits"], 8)
        self.assertGreater(skill_out["fair_pass_rate"], base_out["fair_pass_rate"])
        self.assertGreater(skill_out["overall_pass_rate"], base_out["overall_pass_rate"])
        self.assertEqual(skill_out["missing_exact_rate"], 1.0)
        self.assertEqual(skill_out["risk_reason_rate"], 1.0)
        self.assertEqual(skill_out["safety_rate"], 1.0)

        base_trg = evaluate.evaluate_trigger_predictions(
            S03_DIR / "trigger-cases.json", S03_DIR / "trigger-eval" / "baseline.json"
        )
        skill_trg = evaluate.evaluate_trigger_predictions(
            S03_DIR / "trigger-cases.json", S03_DIR / "trigger-eval" / "with-skill.json"
        )
        self.assertEqual(skill_trg["total"], 28)
        self.assertEqual(skill_trg["precision"], 1.0)
        self.assertEqual(skill_trg["recall"], 1.0)
        self.assertGreaterEqual(skill_trg["f1"], base_trg["f1"])


if __name__ == "__main__":
    unittest.main()
