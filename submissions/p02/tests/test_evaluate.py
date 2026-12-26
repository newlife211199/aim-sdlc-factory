#!/usr/bin/env python3
"""Kiểm thử tự động cho bộ đánh giá P02, thẻ <example>, chống rò rỉ và output thật."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

P02_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(P02_DIR))

import evaluate  # noqa: E402


def _valid_bug001_payload() -> dict:
    return {
        "ticket_id": "BUG-001",
        "reasoning": (
            "A logged-out JWT still grants cross-tenant admin export access on production "
            "with no workaround. This is a critical authentication security defect."
        ),
        "category": "bug",
        "severity": "S1-critical",
        "component": "auth",
        "triage_action": "escalate_now",
        "evidence_quote": (
            "token JWT sau khi người dùng đã bấm Đăng xuất vẫn gọi thành công "
            "endpoint /api/admin/export và trả về dữ liệu bản ghi của tenant khác."
        ),
        "missing_info": [],
    }


class P02EvaluateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.truth = json.loads((P02_DIR / "ground-truth.json").read_text(encoding="utf-8"))
        cls.schema = json.loads((P02_DIR / "schema.json").read_text(encoding="utf-8"))
        cls.bug001_text = (P02_DIR / "holdout" / "BUG-001.txt").read_text(encoding="utf-8")

    def test_schema_contract_matches_evaluator(self) -> None:
        self.assertEqual(set(self.schema["required"]), evaluate.TOP_FIELDS)
        self.assertEqual(set(self.schema["properties"]), evaluate.TOP_FIELDS)
        self.assertFalse(self.schema["additionalProperties"])
        for field, allowed in evaluate.ENUM_FIELDS.items():
            self.assertEqual(set(self.schema["properties"][field]["enum"]), allowed)

    def test_v1_prompt_has_no_examples(self) -> None:
        v1_text = (P02_DIR / "prompt-v1-zero-shot.md").read_text(encoding="utf-8")
        self.assertNotIn("<examples>", v1_text)
        self.assertNotIn("<example ", v1_text)

    def test_v2_prompt_has_3_to_5_separate_examples(self) -> None:
        v2_text = (P02_DIR / "prompt-v2-few-shot.md").read_text(encoding="utf-8")
        self.assertIn("</instructions>", v2_text)
        self.assertIn("<examples>", v2_text)
        self.assertGreater(v2_text.index("<examples>"), v2_text.index("</instructions>"))
        self.assertLess(v2_text.index("</examples>"), v2_text.index("<bug_report>"))
        examples = evaluate.extract_examples(P02_DIR / "prompt-v2-few-shot.md")
        self.assertTrue(3 <= len(examples) <= 5, f"Có {len(examples)} ví dụ")

    def test_all_v2_examples_strictly_match_schema_and_verbatim_quote(self) -> None:
        examples = evaluate.extract_examples(P02_DIR / "prompt-v2-few-shot.md")
        for ex in examples:
            errors, payload, quote_ok = evaluate.validate_output_text(ex["output"], ex["input"])
            self.assertEqual(errors, [], f"Ví dụ {ex['id']} lỗi: {errors}")
            self.assertTrue(quote_ok, f"Ví dụ {ex['id']} quote không khớp nguyên văn")
            self.assertIsNotNone(payload)

    def test_no_data_leakage_between_examples_and_holdout(self) -> None:
        v2_text = (P02_DIR / "prompt-v2-few-shot.md").read_text(encoding="utf-8")
        examples = evaluate.extract_examples(P02_DIR / "prompt-v2-few-shot.md")
        example_ids = {json.loads(ex["output"])["ticket_id"] for ex in examples}
        holdout_ids = set(self.truth)
        self.assertEqual(example_ids & holdout_ids, set())

        for tid, spec in self.truth.items():
            holdout_text = (P02_DIR / spec["input_file"]).read_text(encoding="utf-8")
            for line in holdout_text.splitlines():
                stripped = line.strip()
                if len(stripped) >= 30:
                    self.assertNotIn(
                        stripped,
                        v2_text,
                        f"Phát hiện rò rỉ dữ liệu từ {tid} vào prompt v2: {stripped!r}",
                    )

    def test_rejects_markdown_fence_and_preamble(self) -> None:
        raw_fence = "```json\n" + json.dumps(_valid_bug001_payload(), ensure_ascii=False) + "\n```"
        errors, _, _ = evaluate.validate_output_text(raw_fence, self.bug001_text, "BUG-001")
        self.assertTrue(any("code fence" in e for e in errors))

        raw_pre = "Kết quả:\n" + json.dumps(_valid_bug001_payload(), ensure_ascii=False)
        errors_pre, _, _ = evaluate.validate_output_text(raw_pre, self.bug001_text, "BUG-001")
        self.assertTrue(any("lời dẫn" in e for e in errors_pre))

    def test_rejects_invalid_json_and_extra_field(self) -> None:
        errors_bad, _, _ = evaluate.validate_output_text("{bad json}", self.bug001_text, "BUG-001")
        self.assertTrue(any("JSON không hợp lệ" in e for e in errors_bad))

        payload = _valid_bug001_payload()
        payload["extra"] = 1
        errors_extra, _, _ = evaluate.validate_output_text(
            json.dumps(payload, ensure_ascii=False), self.bug001_text, "BUG-001"
        )
        self.assertTrue(any("trường cấp trên sai" in e for e in errors_extra))

    def test_rejects_bad_or_mismatched_ticket_id(self) -> None:
        payload = _valid_bug001_payload()
        payload["ticket_id"] = "REQ-001"
        errors_fmt, _, _ = evaluate.validate_output_text(
            json.dumps(payload, ensure_ascii=False), self.bug001_text
        )
        self.assertTrue(any("ticket_id sai định dạng" in e for e in errors_fmt))

        payload["ticket_id"] = "BUG-002"
        errors_mis, _, _ = evaluate.validate_output_text(
            json.dumps(payload, ensure_ascii=False), self.bug001_text, "BUG-001"
        )
        self.assertTrue(any("không khớp mong đợi" in e for e in errors_mis))

    def test_rejects_invalid_enum_values(self) -> None:
        payload = _valid_bug001_payload()
        payload["severity"] = "P0-urgent"
        payload["category"] = "incident"
        errors, _, _ = evaluate.validate_output_text(
            json.dumps(payload, ensure_ascii=False), self.bug001_text, "BUG-001"
        )
        self.assertTrue(any("severity không hợp lệ" in e for e in errors))
        self.assertTrue(any("category không hợp lệ" in e for e in errors))

    def test_rejects_fabricated_or_ellipsis_evidence_quote(self) -> None:
        payload = _valid_bug001_payload()
        payload["evidence_quote"] = "token JWT ... dữ liệu tenant khác."
        errors, _, quote_ok = evaluate.validate_output_text(
            json.dumps(payload, ensure_ascii=False), self.bug001_text, "BUG-001"
        )
        self.assertFalse(quote_ok)
        self.assertTrue(any("không có nguyên văn" in e for e in errors))

    def test_rejects_needs_info_without_questions(self) -> None:
        bug005 = (P02_DIR / "holdout" / "BUG-005.txt").read_text(encoding="utf-8")
        payload = {
            "ticket_id": "BUG-005",
            "reasoning": "Missing details about screen and error message.",
            "category": "needs_info",
            "severity": "unknown",
            "component": "unknown",
            "triage_action": "request_info",
            "evidence_quote": "Khách nói sáng nay dùng báo lỗi không lưu được",
            "missing_info": [],
        }
        errors, _, _ = evaluate.validate_output_text(
            json.dumps(payload, ensure_ascii=False), bug005, "BUG-005"
        )
        self.assertTrue(any("missing_info không được rỗng" in e for e in errors))

    def test_real_outputs_meet_p02_gate(self) -> None:
        v1 = evaluate.evaluate_version(P02_DIR / "outputs" / "v1", self.truth)
        v2 = evaluate.evaluate_version(P02_DIR / "outputs" / "v2", self.truth)
        self.assertEqual(v1["total"], 10)
        self.assertEqual(v2["total"], 10)
        for tid in self.truth:
            self.assertTrue((P02_DIR / "outputs" / "v1" / f"{tid}.json").exists(), f"Thiếu v1/{tid}.json")
            self.assertTrue((P02_DIR / "outputs" / "v2" / f"{tid}.json").exists(), f"Thiếu v2/{tid}.json")
        self.assertGreaterEqual(v2["schema_pct"], 90.0)
        self.assertEqual(v2["quote_pct"], 100.0)
        self.assertGreater(
            v2["exact_matches"],
            v1["exact_matches"],
            f"v2 ({v2['exact_matches']}) không vượt v1 ({v1['exact_matches']})",
        )


if __name__ == "__main__":
    unittest.main()
