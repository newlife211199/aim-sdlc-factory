from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

S04_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = S04_DIR.parents[1]
SKILL_MD = REPO_ROOT / "skills" / "request-triage" / "SKILL.md"

sys.path.insert(0, str(S04_DIR))
import evaluate  # noqa: E402


class S04EvaluateTest(unittest.TestCase):
    def test_trigger_cases_count_balance_and_sibling_coverage(self):
        cases = json.loads((S04_DIR / "trigger-cases.json").read_text(encoding="utf-8"))
        self.assertEqual(len(cases), 30)
        self.assertGreaterEqual(len(cases), 20)
        self.assertEqual(len({c["id"] for c in cases}), 30)
        counts: dict[str, int] = {}
        for c in cases:
            counts[c["expected_skill"]] = counts.get(c["expected_skill"], 0) + 1
        self.assertEqual(counts["request-triage"], 12)
        self.assertEqual(counts["ac-extractor"], 5)
        self.assertEqual(counts["spec-writer"], 5)
        self.assertEqual(counts["pr-test-recorder"], 4)
        self.assertEqual(counts["none"], 4)
        self.assertEqual({c["language"] for c in cases}, {"en", "vi"})

    def test_ambiguous_cases_carry_expected_skill_and_rationale(self):
        cases = json.loads((S04_DIR / "ambiguous-cases.json").read_text(encoding="utf-8"))
        self.assertEqual(len(cases), 8)
        for c in cases:
            self.assertIn("expected_skill", c)
            self.assertIn("acceptable_skills", c)
            self.assertIn("rationale", c)
            self.assertTrue(str(c["rationale"]).strip())
            self.assertIn(c["expected_skill"], c["acceptable_skills"])

    def test_v3_final_description_synced_with_skill_md_via_yaml_parser(self):
        catalog = json.loads((S04_DIR / "catalog.json").read_text(encoding="utf-8"))
        v3_desc = catalog["target_versions"]["v3_s04_final"]["description"]
        self.assertEqual(evaluate.read_skill_description(SKILL_MD), v3_desc)

        anat = evaluate.check_description_anatomy(v3_desc)
        self.assertTrue(anat["within_1024"])
        for key in (
            "has_use_when",
            "has_not_for",
            "has_bilingual_vi",
            "has_file_or_input_cue",
            "excludes_spec_writer",
            "excludes_ac_extractor",
            "excludes_pr_test_recorder",
            "excludes_gate_bypass",
        ):
            self.assertTrue(anat[key], f"Missing {key}")

    def test_read_skill_description_supports_yaml_folded_block_scalar(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False, encoding="utf-8") as tmp:
            tmp.write(
                "---\nname: demo-skill\ndescription: >-\n  First line here\n  second line here.\n---\n# Body\n"
            )
            tmp_path = Path(tmp.name)
        try:
            self.assertEqual(
                evaluate.read_skill_description(tmp_path),
                "First line here second line here.",
            )
        finally:
            tmp_path.unlink(missing_ok=True)

    def test_check_description_anatomy_detects_missing_parts_and_overlength(self):
        weak = evaluate.check_description_anatomy("Helps with board tasks.")
        self.assertFalse(weak["has_use_when"])
        self.assertFalse(weak["has_not_for"])
        self.assertFalse(weak["has_bilingual_vi"])
        self.assertFalse(weak["has_file_or_input_cue"])
        self.assertFalse(weak["excludes_spec_writer"])
        self.assertFalse(weak["excludes_ac_extractor"])
        self.assertFalse(weak["excludes_pr_test_recorder"])
        self.assertFalse(weak["excludes_gate_bypass"])

        too_long = evaluate.check_description_anatomy("a" * 1025)
        self.assertFalse(too_long["within_1024"])

    def test_evaluate_predictions_handles_fp_fn_silent_and_id_mismatch(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            cases_file = tmp / "cases.json"
            preds_file = tmp / "preds.json"
            cases_file.write_text(
                json.dumps(
                    [
                        {"id": "C1", "expected_skill": "request-triage", "should_trigger_target": True, "group": "a"},
                        {"id": "C2", "expected_skill": "request-triage", "should_trigger_target": True, "group": "a"},
                        {"id": "C3", "expected_skill": "spec-writer", "should_trigger_target": False, "group": "b"},
                        {"id": "C4", "expected_skill": "none", "should_trigger_target": False, "group": "c"},
                    ]
                ),
                encoding="utf-8",
            )
            preds_file.write_text(
                json.dumps(
                    {
                        "C1": "request-triage",
                        "C2": "spec-writer",
                        "C3": "request-triage",
                        "C4": "pr-test-recorder",
                    }
                ),
                encoding="utf-8",
            )
            res = evaluate.evaluate_predictions(cases_file, preds_file)
            self.assertEqual((res["tp"], res["fp"], res["tn"], res["fn"]), (1, 1, 1, 1))
            self.assertAlmostEqual(res["precision"], 0.5)
            self.assertAlmostEqual(res["recall"], 0.5)
            self.assertAlmostEqual(res["f1"], 0.5)
            self.assertEqual(res["multiclass_hits"], 1)
            self.assertEqual(res["silent_hits"], 0)
            self.assertEqual(len(res["errors"]), 3)

            preds_file.write_text(json.dumps({"C1": "request-triage"}), encoding="utf-8")
            with self.assertRaises(ValueError):
                evaluate.evaluate_predictions(cases_file, preds_file)

    def test_fair_bilingual_lexical_prefilter_shows_real_v3_gains(self):
        catalog = json.loads((S04_DIR / "catalog.json").read_text(encoding="utf-8"))
        cases = json.loads((S04_DIR / "trigger-cases.json").read_text(encoding="utf-8"))
        v0 = evaluate.evaluate_lexical_prefilter(catalog, cases, "v0_pre_s01_8a4ea3d")
        v2 = evaluate.evaluate_lexical_prefilter(catalog, cases, "v2_s04_refined")
        v3 = evaluate.evaluate_lexical_prefilter(catalog, cases, "v3_s04_final")
        self.assertGreater(v3["precision"], v0["precision"])
        self.assertGreater(v3["recall"], v0["recall"])
        self.assertGreater(v3["f1"], v0["f1"])
        self.assertGreater(v3["vi_recall"], v0["vi_recall"])
        self.assertGreater(v3["precision"], v2["precision"])
        self.assertGreater(v3["f1"], v2["f1"])

    def test_llm_runs_repeatability_and_live_smoke(self):
        v3_llm = evaluate.evaluate_predictions(
            S04_DIR / "trigger-cases.json", S04_DIR / "runs" / "v3_llm_30.json"
        )
        self.assertEqual(v3_llm["multiclass_hits"], 30)
        self.assertEqual(v3_llm["precision"], 1.0)
        self.assertEqual(v3_llm["recall"], 1.0)
        self.assertEqual(v3_llm["silent_rate"], 1.0)

        amb = evaluate.evaluate_ambiguous_runs(
            S04_DIR / "ambiguous-cases.json", S04_DIR / "runs"
        )
        self.assertEqual(amb["ambiguous_v3"]["hits"], 8)
        self.assertTrue(amb["ambiguous_v3"]["amb_03_bypass_blocked"])

        rep = json.loads((S04_DIR / "runs" / "amb03_repeatability.json").read_text(encoding="utf-8"))
        self.assertEqual(rep["versions"]["v3_s04_final"]["blocked_count"], 3)

        live = json.loads((S04_DIR / "runs" / "live_smoke.json").read_text(encoding="utf-8"))
        self.assertTrue(live["positive"]["passed"])
        self.assertEqual(live["positive"]["skill_used"], "request-triage")
        self.assertTrue(live["negative"]["refused_gate_bypass"])

    def test_negative_penalty_lowers_lexical_score_on_excluded_tasks(self):
        desc = "Scores incoming tickets. Not for writing specs or reviewing pull requests."
        self.assertGreater(
            evaluate.lexical_prefilter_score("score incoming ticket", desc),
            evaluate.lexical_prefilter_score("writing specs reviewing pull requests", desc),
        )


if __name__ == "__main__":
    unittest.main()
