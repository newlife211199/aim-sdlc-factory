from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

T01_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = T01_DIR.parents[1]
sys.path.insert(0, str(T01_DIR))

import evaluate_selection  # noqa: E402


class T01SelectionTest(unittest.TestCase):
    def test_real_tool_selection_hits_20_of_20_and_valid_schemas(self):
        report = evaluate_selection.evaluate()
        self.assertTrue(report["passed"], report)
        self.assertEqual(report["total"], 20)
        self.assertEqual(report["tool_hits"], 20)
        self.assertEqual(report["arg_valid_hits"], 17)
        self.assertEqual(report["arg_semantic_hits"], 17)
        self.assertEqual(report["arg_semantic_rate"], 1.0)
        self.assertEqual(report["errors"], [])

    def test_captured_valid_and_error_calls_match_contract(self):
        ev = json.loads((T01_DIR / "evidence" / "valid-and-error-calls.json").read_text(encoding="utf-8"))
        self.assertFalse(ev["valid_call"]["result"]["isError"])
        self.assertTrue(ev["validation_error_call"]["result"]["isError"])
        err = json.loads(ev["validation_error_call"]["result"]["content"][0]["text"])
        self.assertEqual(err["code"], "validation_error")
        self.assertTrue(err["retryable"])
        self.assertTrue(ev["unknown_tool_call"]["result"]["isError"])


if __name__ == "__main__":
    unittest.main()
