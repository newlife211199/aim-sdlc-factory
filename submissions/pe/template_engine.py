#!/usr/bin/env python3
"""Versioned prompt template loader with strict rendering and call logging (PE 18).

Guarantees:
1. Templates live as versioned files with frontmatter metadata (id, version,
   required_vars, escape_vars).
2. Computes canonical SHA-256 hash of the raw template file content.
3. Strict rendering: raises on missing/None/non-string required variables,
   unexpected extra variables, or any unresolved {{placeholder}} left behind.
4. Single-pass non-recursive substitution (a value containing {{OTHER}} is
   never expanded) and XML/control-char escaping for user variables.
5. Appends metadata-only JSONL log entry on every render call:
   call_id, timestamp, template_id, template_version, template_hash,
   var_names, escaped_var_names, output_chars (no raw user payload leaked).
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
DEFAULT_TEMPLATES_DIR = HERE / "templates"
DEFAULT_LOG_PATH = HERE / "logs" / "template-calls.jsonl"

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")


class TemplateError(ValueError):
    """Base error for template loading or rendering failures."""


class MissingVariableError(TemplateError):
    """Raised when a required template variable is missing or invalid."""


class UnexpectedVariableError(TemplateError):
    """Raised when variables not declared in the template are passed."""


class UnresolvedPlaceholderError(TemplateError):
    """Raised when a {{...}} placeholder remains after strict rendering."""


@dataclass(frozen=True)
class PromptTemplate:
    template_id: str
    version: str
    required_vars: tuple[str, ...]
    escape_vars: tuple[str, ...]
    body: str
    template_hash: str
    path: Path


def _parse_list(raw: str, key: str) -> tuple[str, ...]:
    raw = raw.strip()
    if raw == "[]":
        return ()
    if not (raw.startswith("[") and raw.endswith("]")):
        raise TemplateError(f"Frontmatter '{key}' must be a bracketed list, got {raw!r}.")
    inner = raw[1:-1].strip()
    if not inner:
        return ()
    items = [item.strip().strip("'\"") for item in inner.split(",")]
    cleaned = tuple(item for item in items if item)
    if len(cleaned) != len(items):
        raise TemplateError(f"Frontmatter '{key}' contains an empty item.")
    return cleaned


def load_template(path: Path) -> PromptTemplate:
    """Load a single versioned template file and compute its SHA-256 hash."""
    if not path.is_file():
        raise TemplateError(f"Template file not found: {path}")
    raw_bytes = path.read_bytes()
    template_hash = hashlib.sha256(raw_bytes).hexdigest()
    text = raw_bytes.decode("utf-8")

    if not text.startswith("---\n"):
        raise TemplateError(f"Template {path.name} must start with '---' frontmatter.")
    parts = text.split("\n---\n", 1)
    if len(parts) != 2:
        raise TemplateError(f"Template {path.name} is missing closing '---' delimiter.")

    header_lines = parts[0].splitlines()[1:]
    body = parts[1].strip()
    meta: dict[str, str] = {}
    for line in header_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if ":" not in stripped:
            raise TemplateError(f"Invalid frontmatter line in {path.name}: {line!r}")
        key, value = stripped.split(":", 1)
        meta[key.strip()] = value.strip()

    template_id = meta.get("id", "").strip()
    version = meta.get("version", "").strip()
    if not template_id:
        raise TemplateError(f"Template {path.name} is missing frontmatter 'id'.")
    if not _SEMVER_RE.fullmatch(version):
        raise TemplateError(
            f"Template {path.name} has invalid semver 'version': {version!r}."
        )
    if "required_vars" not in meta or "escape_vars" not in meta:
        raise TemplateError(
            f"Template {path.name} must declare both 'required_vars' and 'escape_vars'."
        )

    required_vars = _parse_list(meta["required_vars"], "required_vars")
    escape_vars = _parse_list(meta["escape_vars"], "escape_vars")
    unknown_escapes = set(escape_vars) - set(required_vars)
    if unknown_escapes:
        raise TemplateError(
            f"Template {path.name} declares escape_vars not in required_vars: "
            f"{sorted(unknown_escapes)}"
        )

    declared_in_body = set(_PLACEHOLDER_RE.findall(body))
    if declared_in_body != set(required_vars):
        raise TemplateError(
            f"Template {path.name} required_vars {sorted(required_vars)} do not match "
            f"body placeholders {sorted(declared_in_body)}."
        )

    return PromptTemplate(
        template_id=template_id,
        version=version,
        required_vars=required_vars,
        escape_vars=escape_vars,
        body=body,
        template_hash=template_hash,
        path=path,
    )


def escape_user_var(value: str) -> str:
    """Strip control chars and escape XML-sensitive characters (<, >, &)."""
    cleaned = _CONTROL_RE.sub("", value)
    return html.escape(cleaned, quote=False)


def render_template(
    template: PromptTemplate,
    variables: dict[str, Any],
    *,
    log_path: Path | None = DEFAULT_LOG_PATH,
    call_id: str | None = None,
    route: str = "default",
) -> tuple[str, dict[str, Any]]:
    """Strictly render a template (single-pass, escaped) and log call metadata."""
    provided_keys = set(variables.keys())
    required_keys = set(template.required_vars)

    missing = sorted(required_keys - provided_keys)
    if missing:
        raise MissingVariableError(
            f"Template '{template.template_id}@{template.version}' missing required "
            f"variable(s): {', '.join(missing)}."
        )

    unexpected = sorted(provided_keys - required_keys)
    if unexpected:
        raise UnexpectedVariableError(
            f"Template '{template.template_id}@{template.version}' received unexpected "
            f"variable(s): {', '.join(unexpected)}."
        )

    prepared: dict[str, str] = {}
    escaped_names: list[str] = []
    for name in template.required_vars:
        val = variables[name]
        if not isinstance(val, str):
            raise MissingVariableError(
                f"Variable '{name}' for '{template.template_id}@{template.version}' "
                f"must be a string, got {type(val).__name__}."
            )
        if name in template.escape_vars:
            prepared[name] = escape_user_var(val)
            escaped_names.append(name)
        else:
            prepared[name] = _CONTROL_RE.sub("", val)

    # Single-pass regex substitution prevents recursive expansion of {{...}} inside user values.
    rendered = _PLACEHOLDER_RE.sub(lambda m: prepared[m.group(1)], template.body)

    # Check only template structural leftovers outside substituted user content.
    # Build a sentinel check by verifying every original placeholder was matched.
    # (If user data legitimately contains literal "{{foo}}", it was escaped/preserved verbatim.)
    def _verify_single_pass() -> None:
        token_positions: list[tuple[int, int]] = []
        offset = 0
        for match in _PLACEHOLDER_RE.finditer(template.body):
            start, end = match.span()
            rep_start = start + offset
            rep_val = prepared[match.group(1)]
            token_positions.append((rep_start, rep_start + len(rep_val)))
            offset += len(rep_val) - (end - start)

        for leftover in _PLACEHOLDER_RE.finditer(rendered):
            l_start, l_end = leftover.span()
            inside_user = any(s <= l_start and l_end <= e for s, e in token_positions)
            if not inside_user:
                raise UnresolvedPlaceholderError(
                    f"Unresolved placeholder {leftover.group(0)!r} in "
                    f"'{template.template_id}@{template.version}'."
                )

    _verify_single_pass()

    record: dict[str, Any] = {
        "call_id": call_id or str(uuid.uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "route": route,
        "template_id": template.template_id,
        "template_version": template.version,
        "template_hash": template.template_hash,
        "var_names": list(template.required_vars),
        "escaped_var_names": escaped_names,
        "output_chars": len(rendered),
    }

    if log_path is not None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    return rendered, record
