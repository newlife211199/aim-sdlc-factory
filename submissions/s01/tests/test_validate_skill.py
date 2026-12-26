from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "submissions" / "s01"))
sys.path.insert(0, str(ROOT / "skills" / "request-triage" / "scripts"))

import json  # noqa: E402
from triage import triage_request  # noqa: E402
from validate_skill import (  # noqa: E402
    MAX_DESCRIPTION_LENGTH,
    MAX_NAME_LENGTH,
    parse_frontmatter,
    validate_skill,
)


def _write_skill(
    root: Path,
    folder_name: str = "demo-skill",
    frontmatter: str | None = None,
    body: str = "# Demo Skill\n\n## Steps\n\n1. Run check.\n",
) -> Path:
    skill_dir = root / folder_name
    skill_dir.mkdir(parents=True, exist_ok=True)
    if frontmatter is None:
        frontmatter = (
            f"name: {folder_name}\n"
            "description: Validates demo workflows. Use when testing skill anatomy rules.\n"
        )
    content = f"---\n{frontmatter}---\n\n{body}"
    (skill_dir / "SKILL.md").write_text(content, encoding="utf-8")
    return skill_dir


class S01SkillValidatorTest(unittest.TestCase):
    def test_real_request_triage_skill_passes_with_zero_warnings(self):
        skill_dir = ROOT / "skills" / "request-triage"
        result = validate_skill(skill_dir)
        self.assertTrue(result.passed, msg=f"Errors: {result.errors}")
        self.assertEqual(result.errors, [])
        self.assertEqual(result.warnings, [])
        self.assertEqual(result.name, "request-triage")
        self.assertEqual(result.folder_name, "request-triage")
        self.assertLessEqual(result.description_length, MAX_DESCRIPTION_LENGTH)
        self.assertGreaterEqual(len(result.tier3_inventory.get("references", [])), 2)
        self.assertGreaterEqual(len(result.tier3_inventory.get("assets", [])), 2)
        self.assertGreaterEqual(len(result.tier3_inventory.get("scripts", [])), 1)
        self.assertGreaterEqual(len(result.tier3_inventory.get("examples", [])), 3)

    def test_real_examples_produce_expected_triage_decisions(self):
        examples_dir = ROOT / "skills" / "request-triage" / "examples"
        cases = [
            ("ready-feature.json", "ready-for-spec", "auto", False),
            ("vague-request.json", "needs-info", "human", False),
            ("high-risk-auth-payment.json", "spec-review", "human", True),
        ]
        for filename, expected_decision, expected_gate, high_risk in cases:
            payload = json.loads((examples_dir / filename).read_text(encoding="utf-8"))
            output = triage_request(payload)
            self.assertEqual(output["decision"], expected_decision, msg=filename)
            self.assertEqual(output["gate"], expected_gate, msg=filename)
            if high_risk:
                self.assertGreaterEqual(output["risk_score"], 70, msg=filename)

    def test_missing_skill_md_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = Path(tmp) / "empty-skill"
            skill_dir.mkdir()
            result = validate_skill(skill_dir)
            self.assertFalse(result.passed)
            self.assertTrue(any("SKILL.md" in e for e in result.errors))

    def test_missing_and_unclosed_frontmatter_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            d1 = Path(tmp) / "no-fm"
            d1.mkdir()
            (d1 / "SKILL.md").write_text("# Just a heading\n", encoding="utf-8")
            self.assertFalse(validate_skill(d1).passed)

            d2 = Path(tmp) / "unclosed-fm"
            d2.mkdir()
            (d2 / "SKILL.md").write_text(
                "---\nname: unclosed-fm\n# missing closer\n", encoding="utf-8"
            )
            r2 = validate_skill(d2)
            self.assertFalse(r2.passed)
            self.assertTrue(any("closing" in e for e in r2.errors))

    def test_invalid_name_rules(self):
        bad_names = [
            "UpperCase",
            "-leading",
            "trailing-",
            "double--hyphen",
            "under_score",
            "a" * (MAX_NAME_LENGTH + 1),
        ]
        for bad_name in bad_names:
            with self.subTest(bad_name=bad_name):
                with tempfile.TemporaryDirectory() as tmp:
                    skill_dir = _write_skill(
                        Path(tmp),
                        folder_name=bad_name,
                        frontmatter=(
                            f"name: {bad_name}\n"
                            "description: Test skill. Use when testing name validation.\n"
                        ),
                    )
                    result = validate_skill(skill_dir)
                    self.assertFalse(result.passed, msg=f"Expected fail for {bad_name!r}")

    def test_name_must_match_folder_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = _write_skill(
                Path(tmp),
                folder_name="folder-a",
                frontmatter=(
                    "name: folder-b\n"
                    "description: Test skill. Use when checking folder matching.\n"
                ),
            )
            result = validate_skill(skill_dir)
            self.assertFalse(result.passed)
            self.assertTrue(any("match the skill folder name" in e for e in result.errors))

    def test_missing_and_empty_description_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            d1 = _write_skill(Path(tmp), "no-desc", frontmatter="name: no-desc\n")
            self.assertFalse(validate_skill(d1).passed)

            d2 = _write_skill(
                Path(tmp),
                "empty-desc",
                frontmatter='name: empty-desc\ndescription: ""\n',
            )
            self.assertFalse(validate_skill(d2).passed)

    def test_description_over_1024_chars_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            long_desc = "Use when testing limits. " + ("x" * MAX_DESCRIPTION_LENGTH)
            skill_dir = _write_skill(
                Path(tmp),
                folder_name="long-desc",
                frontmatter=f"name: long-desc\ndescription: {long_desc}\n",
            )
            result = validate_skill(skill_dir)
            self.assertFalse(result.passed)
            self.assertTrue(any("1024" in e for e in result.errors))

    def test_description_without_trigger_cue_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = _write_skill(
                Path(tmp),
                folder_name="no-trigger",
                frontmatter=(
                    "name: no-trigger\n"
                    "description: A helper that formats JSON files cleanly.\n"
                ),
            )
            result = validate_skill(skill_dir)
            self.assertFalse(result.passed)
            self.assertTrue(any("when to use" in e for e in result.errors))

    def test_folded_block_scalar_description_is_parsed_accurately(self):
        content = (
            "---\n"
            "name: folded-skill\n"
            "description: >-\n"
            "  Formats reports cleanly.\n"
            "  Use when generating release summaries.\n"
            "---\n\n"
            "# Folded Skill\n\n## Steps\n\n1. Run.\n"
        )
        fm, _ = parse_frontmatter(content)
        self.assertEqual(
            fm["description"],
            "Formats reports cleanly. Use when generating release summaries.",
        )
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "folded-skill"
            d.mkdir()
            (d / "SKILL.md").write_text(content, encoding="utf-8")
            result = validate_skill(d)
            self.assertTrue(result.passed, msg=result.errors)
            self.assertEqual(result.description_length, len(fm["description"]))

    def test_empty_body_and_over_500_lines_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            d_empty = _write_skill(Path(tmp), "empty-body", body="   \n")
            self.assertFalse(validate_skill(d_empty).passed)

            long_body = "# Long\n" + ("line\n" * 505)
            d_long = _write_skill(Path(tmp), "long-body", body=long_body)
            result = validate_skill(d_long)
            self.assertFalse(result.passed)
            self.assertTrue(any("500-line cap" in e for e in result.errors))

    def test_broken_relative_link_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = _write_skill(
                Path(tmp),
                "broken-link",
                body="# Broken\n\nSee [guide](./references/missing.md).\n",
            )
            result = validate_skill(skill_dir)
            self.assertFalse(result.passed)
            self.assertTrue(any("does not exist" in e for e in result.errors))

    def test_path_traversal_link_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            outside = Path(tmp) / "outside.md"
            outside.write_text("secret", encoding="utf-8")
            skill_dir = _write_skill(
                Path(tmp),
                "traversal-skill",
                body="# Bad Link\n\nRead [escape](../outside.md).\n",
            )
            result = validate_skill(skill_dir)
            self.assertFalse(result.passed)
            self.assertTrue(any("path traversal" in e for e in result.errors))

    def test_nested_subdirectory_in_references_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = _write_skill(Path(tmp), "nested-refs")
            nested = skill_dir / "references" / "nested"
            nested.mkdir(parents=True)
            (nested / "doc.md").write_text("too deep", encoding="utf-8")
            result = validate_skill(skill_dir)
            self.assertFalse(result.passed)
            self.assertTrue(any("one-level-deep" in e for e in result.errors))

    def test_python_syntax_error_in_scripts_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = _write_skill(Path(tmp), "bad-script")
            scripts_dir = skill_dir / "scripts"
            scripts_dir.mkdir()
            (scripts_dir / "bad.py").write_text("def broken(:\n", encoding="utf-8")
            result = validate_skill(skill_dir)
            self.assertFalse(result.passed)
            self.assertTrue(any("syntax check" in e for e in result.errors))

    def test_unknown_key_warns_by_default_and_errors_in_strict_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = _write_skill(
                Path(tmp),
                "extra-key",
                frontmatter=(
                    "name: extra-key\n"
                    "description: Demo. Use when testing custom keys.\n"
                    "custom-flag: true\n"
                ),
            )
            relaxed = validate_skill(skill_dir, strict_keys=False)
            self.assertTrue(relaxed.passed)
            self.assertTrue(any("custom-flag" in w for w in relaxed.warnings))

            strict = validate_skill(skill_dir, strict_keys=True)
            self.assertFalse(strict.passed)
            self.assertTrue(any("custom-flag" in e for e in strict.errors))

    def test_lowercase_skill_md_filename_fails_case_sensitive_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = Path(tmp) / "lower-skill"
            skill_dir.mkdir()
            (skill_dir / "skill.md").write_text(
                "---\n"
                "name: lower-skill\n"
                "description: Demo. Use when testing exact filename case.\n"
                "---\n\n# Lower\n",
                encoding="utf-8",
            )
            result = validate_skill(skill_dir)
            self.assertFalse(result.passed)
            self.assertTrue(any("case-sensitive" in e for e in result.errors))

    def test_incidental_when_without_usage_trigger_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = _write_skill(
                Path(tmp),
                "incidental-when",
                frontmatter=(
                    "name: incidental-when\n"
                    "description: Formats dates when parsing ISO strings.\n"
                ),
            )
            result = validate_skill(skill_dir)
            self.assertFalse(result.passed)
            self.assertTrue(any("when to use" in e for e in result.errors))

    def test_orphan_tier3_resource_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = _write_skill(Path(tmp), "orphan-ref")
            refs = skill_dir / "references"
            refs.mkdir()
            (refs / "unused.md").write_text("orphan content\n", encoding="utf-8")
            result = validate_skill(skill_dir)
            self.assertFalse(result.passed)
            self.assertTrue(any("not referenced" in e for e in result.errors))

    def test_empty_reference_file_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = _write_skill(
                Path(tmp),
                "empty-ref",
                body="# Empty Ref\n\nSee [doc](./references/empty.md).\n",
            )
            refs = skill_dir / "references"
            refs.mkdir()
            (refs / "empty.md").write_text("", encoding="utf-8")
            result = validate_skill(skill_dir)
            self.assertFalse(result.passed)
            self.assertTrue(any("must not be empty" in e for e in result.errors))


if __name__ == "__main__":
    unittest.main()
