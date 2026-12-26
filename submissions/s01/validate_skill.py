#!/usr/bin/env python3
"""Deterministic validator for Agent Skill anatomy (AIM Module 1 / S01).

Validates a skill folder against the portable Agent Skill specification using
only the Python 3.10+ standard library (no PyYAML required):
- Folder structure and SKILL.md UTF-8 encoding
- Strict YAML frontmatter parsing (scalars, quotes, block scalars, 1-level map)
- `name` rules (1-64 chars, lowercase a-z/0-9/hyphens, matches folder name)
- `description` rules (non-empty, <= 1,024 chars, includes trigger cue)
- Portable optional fields (`license`, `compatibility`, `allowed-tools`, `metadata`)
- Body sanity (non-empty, heading present, <= 500 lines recommended cap)
- Relative markdown links resolve inside the skill folder (no traversal)
- Tier-3 folders: `references/` strictly 1 level deep, `scripts/*.py` valid AST,
  `assets/` contains at least one non-empty file
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

NAME_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MAX_NAME_LENGTH = 64
MAX_DESCRIPTION_LENGTH = 1024
MAX_BODY_LINES = 500

PORTABLE_OPTIONAL_KEYS = {"license", "compatibility", "allowed-tools", "metadata"}
PORTABLE_KEYS = {"name", "description"} | PORTABLE_OPTIONAL_KEYS

TRIGGER_CUE_PATTERN = re.compile(
    r"\b(use when|use this skill when|use for|invoke when|trigger when|dùng khi|sử dụng khi|kích hoạt khi)\b",
    re.IGNORECASE,
)
FENCED_CODE_PATTERN = re.compile(r"```.*?```|~~~.*?~~~", re.DOTALL)
INLINE_CODE_PATTERN = re.compile(r"`[^`\n]+`")
MARKDOWN_LINK_PATTERN = re.compile(r"(?<!!)\[[^\]]+\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
HEADING_PATTERN = re.compile(r"^#{1,6}\s+\S", re.MULTILINE)
KEY_VALUE_PATTERN = re.compile(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$")


class FrontmatterError(ValueError):
    """Raised when SKILL.md YAML frontmatter cannot be parsed cleanly."""


@dataclass
class ValidationResult:
    skill_dir: str
    passed: bool
    name: str | None = None
    folder_name: str = ""
    description_length: int = 0
    skill_md_lines: int = 0
    body_lines: int = 0
    tier1_bytes: int = 0
    tier2_bytes: int = 0
    tier2_words: int = 0
    tier3_bytes: int = 0
    frontmatter_keys: list[str] = field(default_factory=list)
    links_checked: int = 0
    tier3_inventory: dict[str, list[str]] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _strip_inline_comment(raw: str) -> str:
    """Strip an unquoted trailing YAML comment (# ...) from a scalar value."""
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(raw):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or raw[idx - 1].isspace():
                return raw[:idx].rstrip()
    return raw.rstrip()


def _unquote_scalar(raw: str) -> str:
    value = _strip_inline_comment(raw.strip())
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        inner = value[1:-1]
        out: list[str] = []
        i = 0
        escapes = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"'}
        while i < len(inner):
            ch = inner[i]
            if ch == "\\" and i + 1 < len(inner):
                nxt = inner[i + 1]
                out.append(escapes.get(nxt, nxt))
                i += 2
            else:
                out.append(ch)
                i += 1
        return "".join(out)
    if len(value) >= 2 and value[0] == "'" and value[-1] == "'":
        return value[1:-1].replace("''", "'")
    return value


def _consume_block_scalar(
    lines: list[str], start_idx: int, style: str
) -> tuple[str, int]:
    """Consume a YAML block scalar (>, >-, >+, |, |-, |+) starting at start_idx."""
    collected: list[tuple[int, str]] = []
    idx = start_idx
    min_indent: int | None = None

    while idx < len(lines):
        line = lines[idx]
        if not line.strip():
            collected.append((-1, ""))
            idx += 1
            continue
        indent = len(line) - len(line.lstrip(" "))
        if indent == 0:
            break
        if min_indent is None:
            min_indent = indent
        elif indent < min_indent:
            break
        collected.append((indent, line[min_indent:]))
        idx += 1

    # Strip trailing blank lines before applying chomping indicator.
    trailing_blanks = 0
    while collected and collected[-1][0] == -1:
        collected.pop()
        trailing_blanks += 1

    text_lines = [entry[1] for entry in collected]
    if style.startswith("|"):
        result = "\n".join(text_lines)
    else:
        # Folded scalar: join adjacent non-empty lines with a single space,
        # preserve blank lines as paragraph breaks.
        paragraphs: list[str] = []
        current: list[str] = []
        for entry in text_lines:
            if entry == "":
                if current:
                    paragraphs.append(" ".join(current))
                    current = []
                paragraphs.append("")
            else:
                current.append(entry.strip())
        if current:
            paragraphs.append(" ".join(current))
        result = "\n".join(paragraphs)

    if style.endswith("+") and trailing_blanks:
        result += "\n" * trailing_blanks
    elif not style.endswith("-") and result:
        result += "\n"
    return result.strip() if style.endswith("-") else result, idx


def parse_frontmatter(content: str) -> tuple[dict[str, Any], str]:
    """Split SKILL.md into (frontmatter_dict, body_text)."""
    normalized = content.lstrip("\ufeff").replace("\r\n", "\n")
    lines = normalized.split("\n")
    if not lines or lines[0].strip() != "---":
        raise FrontmatterError("SKILL.md must begin with a YAML frontmatter '---' line.")

    closing_idx: int | None = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            closing_idx = idx
            break
    if closing_idx is None:
        raise FrontmatterError("YAML frontmatter is missing a closing '---' line.")

    fm_lines = lines[1:closing_idx]
    body = "\n".join(lines[closing_idx + 1 :])
    data: dict[str, Any] = {}

    idx = 0
    while idx < len(fm_lines):
        raw_line = fm_lines[idx]
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            idx += 1
            continue
        if raw_line[0].isspace():
            raise FrontmatterError(
                f"Unexpected indentation at frontmatter line {idx + 2}: {raw_line!r}"
            )
        match = KEY_VALUE_PATTERN.match(raw_line)
        if not match:
            raise FrontmatterError(
                f"Malformed frontmatter line {idx + 2}: {raw_line!r}"
            )
        key, raw_value = match.group(1), match.group(2).strip()
        if key in data:
            raise FrontmatterError(f"Duplicate frontmatter key: '{key}'.")

        if raw_value in {">", ">-", ">+", "|", "|-", "|+"}:
            scalar, next_idx = _consume_block_scalar(fm_lines, idx + 1, raw_value)
            data[key] = scalar
            idx = next_idx
            continue

        if raw_value == "":
            # Expect a 1-level nested mapping (e.g. metadata:).
            nested: dict[str, str] = {}
            idx += 1
            while idx < len(fm_lines):
                sub_line = fm_lines[idx]
                sub_stripped = sub_line.strip()
                if not sub_stripped or sub_stripped.startswith("#"):
                    idx += 1
                    continue
                if not sub_line[0].isspace():
                    break
                indent = len(sub_line) - len(sub_line.lstrip(" "))
                if indent < 2:
                    raise FrontmatterError(
                        f"Nested key under '{key}' must be indented by at least 2 spaces (line {idx + 2})."
                    )
                sub_match = KEY_VALUE_PATTERN.match(sub_stripped)
                if not sub_match:
                    raise FrontmatterError(
                        f"Malformed nested mapping under '{key}' at line {idx + 2}: {sub_line!r}"
                    )
                sub_key, sub_val = sub_match.group(1), sub_match.group(2).strip()
                if sub_key in nested:
                    raise FrontmatterError(
                        f"Duplicate nested key '{sub_key}' under '{key}'."
                    )
                if sub_val == "":
                    raise FrontmatterError(
                        f"Nested key '{key}.{sub_key}' must have a non-empty scalar value."
                    )
                nested[sub_key] = _unquote_scalar(sub_val)
                idx += 1
            if not nested:
                data[key] = ""
            else:
                data[key] = nested
            continue

        data[key] = _unquote_scalar(raw_value)
        idx += 1

    return data, body


def _validate_name(name: Any, folder_name: str, errors: list[str]) -> str | None:
    if name is None:
        errors.append("Missing required frontmatter field 'name'.")
        return None
    if not isinstance(name, str):
        errors.append("Frontmatter field 'name' must be a string.")
        return None
    if not name:
        errors.append("Frontmatter field 'name' must not be empty.")
        return name
    if len(name) > MAX_NAME_LENGTH:
        errors.append(
            f"Frontmatter 'name' exceeds {MAX_NAME_LENGTH} characters ({len(name)})."
        )
    if any(ch.isupper() for ch in name):
        errors.append("Frontmatter 'name' must be lowercase (a-z, 0-9, hyphens only).")
    if name.startswith("-") or name.endswith("-"):
        errors.append("Frontmatter 'name' must not start or end with a hyphen.")
    if "--" in name:
        errors.append("Frontmatter 'name' must not contain consecutive hyphens ('--').")
    if not NAME_PATTERN.fullmatch(name):
        errors.append(
            f"Frontmatter 'name' '{name}' violates rule: 1-64 chars, lowercase a-z, 0-9, and single hyphens."
        )
    if name != folder_name:
        errors.append(
            f"Frontmatter 'name' ('{name}') must match the skill folder name ('{folder_name}')."
        )
    return name


def _validate_description(description: Any, errors: list[str]) -> int:
    if description is None:
        errors.append("Missing required frontmatter field 'description'.")
        return 0
    if not isinstance(description, str):
        errors.append("Frontmatter field 'description' must be a string.")
        return 0
    text = description.strip()
    length = len(text)
    if not text:
        errors.append("Frontmatter field 'description' must not be empty.")
        return 0
    if length > MAX_DESCRIPTION_LENGTH:
        errors.append(
            f"Frontmatter 'description' exceeds {MAX_DESCRIPTION_LENGTH} characters ({length})."
        )
    if not TRIGGER_CUE_PATTERN.search(text):
        errors.append(
            "Frontmatter 'description' should state when to use the skill (e.g. 'Use when ...')."
        )
    return length


def _validate_optional_fields(
    fm: dict[str, Any],
    strict_keys: bool,
    errors: list[str],
    warnings: list[str],
) -> None:
    for key in ("license", "compatibility", "allowed-tools"):
        if key in fm:
            val = fm[key]
            if not isinstance(val, str) or not val.strip():
                errors.append(f"Optional field '{key}' must be a non-empty string.")

    if "metadata" in fm:
        meta = fm["metadata"]
        if not isinstance(meta, dict) or not meta:
            errors.append("Optional field 'metadata' must be a non-empty key/value map.")
        else:
            for m_key, m_val in meta.items():
                if not isinstance(m_key, str) or not m_key.strip():
                    errors.append("All 'metadata' keys must be non-empty strings.")
                if not isinstance(m_val, str) or not m_val.strip():
                    errors.append(
                        f"Metadata value for '{m_key}' must be a non-empty string."
                    )

    unknown = sorted(set(fm.keys()) - PORTABLE_KEYS)
    if unknown:
        message = (
            "Non-portable frontmatter key(s) detected: "
            + ", ".join(unknown)
            + ". Keep portable core spec-compliant."
        )
        if strict_keys:
            errors.append(message)
        else:
            warnings.append(message)


def _extract_relative_links(body: str) -> list[str]:
    without_fences = FENCED_CODE_PATTERN.sub("", body)
    without_inline = INLINE_CODE_PATTERN.sub("", without_fences)
    targets: list[str] = []
    for match in MARKDOWN_LINK_PATTERN.finditer(without_inline):
        target = match.group(1).strip()
        lower = target.lower()
        if (
            not target
            or target.startswith("#")
            or lower.startswith("http://")
            or lower.startswith("https://")
            or lower.startswith("mailto:")
        ):
            continue
        targets.append(target)
    return targets


def _validate_links(
    body: str, skill_root: Path, errors: list[str]
) -> tuple[int, set[Path]]:
    links = _extract_relative_links(body)
    resolved_root = skill_root.resolve()
    linked_paths: set[Path] = set()
    for target in links:
        file_part = target.split("#", 1)[0]
        if not file_part:
            continue
        candidate = (resolved_root / file_part).resolve()
        try:
            candidate.relative_to(resolved_root)
        except ValueError:
            errors.append(
                f"Relative link '{target}' escapes the skill folder (path traversal)."
            )
            continue
        if not candidate.exists():
            errors.append(f"Relative link target does not exist: '{target}'.")
        else:
            linked_paths.add(candidate)
    return len(links), linked_paths


def _validate_tier3(
    skill_root: Path, linked_paths: set[Path], errors: list[str]
) -> tuple[dict[str, list[str]], int]:
    inventory: dict[str, list[str]] = {}
    tier3_bytes = 0
    resolved_root = skill_root.resolve()

    def _check_linked(entry: Path) -> None:
        if entry.resolve() not in linked_paths:
            rel_path = entry.resolve().relative_to(resolved_root).as_posix()
            errors.append(
                f"Unlinked Tier-3 resource '{rel_path}' is not referenced from SKILL.md."
            )

    refs_dir = skill_root / "references"
    if refs_dir.exists():
        if not refs_dir.is_dir():
            errors.append("'references' must be a directory.")
        else:
            ref_files: list[str] = []
            for entry in sorted(refs_dir.iterdir()):
                if entry.is_dir():
                    errors.append(
                        f"Directory 'references/{entry.name}' violates the one-level-deep rule."
                    )
                elif entry.is_file():
                    size = entry.stat().st_size
                    if size == 0:
                        errors.append(
                            f"Reference file 'references/{entry.name}' must not be empty."
                        )
                    tier3_bytes += size
                    ref_files.append(entry.name)
                    _check_linked(entry)
            inventory["references"] = ref_files

    scripts_dir = skill_root / "scripts"
    if scripts_dir.exists():
        if not scripts_dir.is_dir():
            errors.append("'scripts' must be a directory.")
        else:
            script_files: list[str] = []
            for entry in sorted(scripts_dir.iterdir()):
                if entry.is_file():
                    tier3_bytes += entry.stat().st_size
                    script_files.append(entry.name)
                    _check_linked(entry)
                    if entry.suffix == ".py":
                        try:
                            source = entry.read_text(encoding="utf-8")
                            ast.parse(source, filename=str(entry))
                        except (OSError, UnicodeDecodeError, SyntaxError) as exc:
                            errors.append(
                                f"Python script 'scripts/{entry.name}' failed syntax check: {exc}"
                            )
            inventory["scripts"] = script_files

    assets_dir = skill_root / "assets"
    if assets_dir.exists():
        if not assets_dir.is_dir():
            errors.append("'assets' must be a directory.")
        else:
            asset_files: list[str] = []
            for entry in sorted(assets_dir.iterdir()):
                if entry.is_file():
                    size = entry.stat().st_size
                    if size > 0:
                        asset_files.append(entry.name)
                    tier3_bytes += size
                    _check_linked(entry)
            if not asset_files:
                errors.append("'assets/' must contain at least one non-empty file.")
            inventory["assets"] = asset_files

    examples_dir = skill_root / "examples"
    if examples_dir.exists() and examples_dir.is_dir():
        inventory["examples"] = [
            entry.name for entry in sorted(examples_dir.iterdir()) if entry.is_file()
        ]

    return inventory, tier3_bytes


def validate_skill(skill_dir: Path, strict_keys: bool = False) -> ValidationResult:
    skill_root = Path(skill_dir)
    result = ValidationResult(
        skill_dir=str(skill_root),
        passed=False,
        folder_name=skill_root.name,
    )

    if not skill_root.exists() or not skill_root.is_dir():
        result.errors.append(f"Skill folder does not exist: '{skill_root}'.")
        return result

    exact_names = {entry.name for entry in skill_root.iterdir()}
    skill_md = skill_root / "SKILL.md"
    if "SKILL.md" not in exact_names:
        if any(name.lower() == "skill.md" for name in exact_names):
            result.errors.append(
                "Required file must be named exactly 'SKILL.md' (case-sensitive)."
            )
        else:
            result.errors.append("Required file 'SKILL.md' is missing.")
        return result
    if not skill_md.is_file():
        result.errors.append("Required file 'SKILL.md' is missing.")
        return result

    try:
        raw_content = skill_md.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        result.errors.append(f"Failed to read 'SKILL.md' as UTF-8: {exc}")
        return result

    result.skill_md_lines = len(raw_content.splitlines())

    try:
        frontmatter, body = parse_frontmatter(raw_content)
    except FrontmatterError as exc:
        result.errors.append(str(exc))
        return result

    # Measure Tier 1 (frontmatter including delimiters) and Tier 2 (body) bytes.
    normalized = raw_content.lstrip("\ufeff").replace("\r\n", "\n")
    norm_lines = normalized.split("\n")
    closing_idx = next(
        idx for idx in range(1, len(norm_lines)) if norm_lines[idx].strip() == "---"
    )
    tier1_text = "\n".join(norm_lines[: closing_idx + 1])
    result.tier1_bytes = len(tier1_text.encode("utf-8"))
    result.tier2_bytes = len(body.encode("utf-8"))
    result.tier2_words = len(body.split())

    result.frontmatter_keys = list(frontmatter.keys())
    result.name = _validate_name(frontmatter.get("name"), result.folder_name, result.errors)
    result.description_length = _validate_description(
        frontmatter.get("description"), result.errors
    )
    _validate_optional_fields(frontmatter, strict_keys, result.errors, result.warnings)

    body_stripped = body.strip()
    result.body_lines = len(body.splitlines()) if body else 0
    if not body_stripped:
        result.errors.append("SKILL.md body must not be empty.")
    else:
        if result.body_lines > MAX_BODY_LINES:
            result.errors.append(
                f"SKILL.md body exceeds recommended {MAX_BODY_LINES}-line cap ({result.body_lines} lines)."
            )
        if not HEADING_PATTERN.search(body_stripped):
            result.errors.append("SKILL.md body must contain at least one markdown heading.")

    result.links_checked, linked_paths = _validate_links(body, skill_root, result.errors)
    result.tier3_inventory, result.tier3_bytes = _validate_tier3(
        skill_root, linked_paths, result.errors
    )
    result.passed = len(result.errors) == 0
    return result


def _render_report(res: ValidationResult) -> str:
    status = "PASS" if res.passed else "FAIL"
    lines = [
        f"[{status}] {res.skill_dir}",
        f"  name: {res.name} (folder: {res.folder_name})",
        f"  description_length: {res.description_length}/{MAX_DESCRIPTION_LENGTH}",
        f"  SKILL.md lines: {res.skill_md_lines} (body: {res.body_lines}/{MAX_BODY_LINES}, {res.tier2_words} words)",
        f"  context_budget: tier1={res.tier1_bytes}B, tier2={res.tier2_bytes}B, tier3={res.tier3_bytes}B",
        f"  frontmatter_keys: {', '.join(res.frontmatter_keys) or '(none)'}",
        f"  relative_links_checked: {res.links_checked}",
    ]
    if res.tier3_inventory:
        inv_parts = [
            f"{folder}/={len(files)}"
            for folder, files in res.tier3_inventory.items()
        ]
        lines.append(f"  tier3: {', '.join(inv_parts)}")
    if res.warnings:
        lines.append("  warnings:")
        for w in res.warnings:
            lines.append(f"    - {w}")
    if res.errors:
        lines.append("  errors:")
        for e in res.errors:
            lines.append(f"    - {e}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("skill_dir", help="Path to the skill directory to validate")
    parser.add_argument(
        "--json", action="store_true", dest="as_json", help="Print JSON output"
    )
    parser.add_argument(
        "--strict-keys",
        action="store_true",
        help="Treat non-portable frontmatter keys as errors instead of warnings",
    )
    args = parser.parse_args(argv)

    result = validate_skill(Path(args.skill_dir), strict_keys=args.strict_keys)
    if args.as_json:
        print(json.dumps(asdict(result), ensure_ascii=False, indent=2))
    else:
        print(_render_report(result))
    return 0 if result.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
