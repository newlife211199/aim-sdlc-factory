"""Strict JSON schemas and deterministic argument validation for MCP tools (T01)."""

from __future__ import annotations

from typing import Any

VALID_TYPES = ("feature", "bug", "chore")
VALID_STATIONS = (
    "intake",
    "spec",
    "spec_gate",
    "build",
    "test_gate",
    "review",
    "release_gate",
    "released",
)

TOOLS: list[dict[str, Any]] = [
    {
        "name": "triage_request",
        "description": (
            "Score a software feature, bug, or chore request deterministically using "
            "the request-triage script. Returns completeness_score, risk_score, "
            "estimate_points, decision (needs-info, spec-review, ready-for-spec), "
            "next_station, gate (auto/human), missing_information, and risk_reasons. "
            "Read-only; never modifies board state."
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["id", "title", "type"],
            "properties": {
                "id": {"type": "string", "minLength": 1, "description": "Request ID, e.g. REQ-001."},
                "title": {"type": "string", "minLength": 1, "description": "Concise request title."},
                "type": {"type": "string", "enum": list(VALID_TYPES), "description": "Work item type."},
                "description": {"type": "string", "description": "Problem statement and goal."},
                "user_value": {"type": "string", "description": "Who benefits and how."},
                "acceptance_criteria": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Verifiable acceptance criteria strings.",
                },
                "constraints": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Scope, deadline, compatibility, or rollback constraints.",
                },
                "affected_areas": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Affected code/system components.",
                },
            },
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "get_request",
        "description": (
            "Fetch one Kanban request card by ID (e.g. REQ-003), including its current "
            "station, priority, assignee, deterministic triage result, gate status, and "
            "recent history count. Read-only."
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["request_id"],
            "properties": {
                "request_id": {
                    "type": "string",
                    "pattern": r"^[A-Za-z0-9_-]{1,32}$",
                    "description": "Card identifier such as REQ-001.",
                }
            },
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "list_requests",
        "description": (
            "List Kanban request cards with pagination (limit 1-20, offset >= 0) and "
            "optional station or type filters. Returns readable IDs, titles, stations, "
            "triage decisions, and has_more flag. Read-only."
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "station": {"type": "string", "enum": list(VALID_STATIONS), "description": "Optional column filter."},
                "type": {"type": "string", "enum": list(VALID_TYPES), "description": "Optional request type filter."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 20, "description": "Max items per page (default 5)."},
                "offset": {"type": "integer", "minimum": 0, "description": "Zero-based pagination offset (default 0)."},
            },
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "search_standards",
        "description": (
            "Search the board's engineering standards (data/seed/standards.md, e.g. "
            "SPEC-01, GATE-01, TEST-01, REL-01) by keyword query. Returns matching "
            "section headings and concise excerpts. Read-only."
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["query"],
            "properties": {
                "query": {"type": "string", "minLength": 1, "maxLength": 120, "description": "Keyword or standard ID."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 10, "description": "Max matching sections (default 3)."},
            },
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "move_request",
        "description": (
            "Move an existing Kanban request card to an adjacent station through the "
            "backend gate checker. Requires an idempotency_key. Cannot skip columns or "
            "bypass human approval gates. Host approval required for reader role."
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["request_id", "station", "idempotency_key"],
            "properties": {
                "request_id": {"type": "string", "pattern": r"^[A-Za-z0-9_-]{1,32}$", "description": "Card ID."},
                "station": {"type": "string", "enum": list(VALID_STATIONS), "description": "Target adjacent station."},
                "idempotency_key": {
                    "type": "string",
                    "minLength": 4,
                    "maxLength": 80,
                    "description": "Caller-supplied unique key preventing duplicate writes on retry.",
                },
            },
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "delete_request",
        "description": (
            "Permanently delete a Kanban request card by ID. Destructive operation: "
            "denied by default least-privilege policies and requires an idempotency_key "
            "when explicitly permitted out-of-band."
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["request_id", "idempotency_key"],
            "properties": {
                "request_id": {"type": "string", "pattern": r"^[A-Za-z0-9_-]{1,32}$", "description": "Card ID."},
                "idempotency_key": {"type": "string", "minLength": 4, "maxLength": 80, "description": "Unique write key."},
            },
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True},
    },
]

TOOL_MAP: dict[str, dict[str, Any]] = {tool["name"]: tool for tool in TOOLS}


def _check_type(expected: str, value: Any) -> bool:
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "array":
        return isinstance(value, list)
    if expected == "object":
        return isinstance(value, dict)
    if expected == "boolean":
        return isinstance(value, bool)
    return False


def validate_tool_args(tool_name: str, args: Any) -> list[str]:
    """Validate tool name and arguments against strict JSON Schema rules."""
    import re

    tool = TOOL_MAP.get(tool_name)
    if tool is None:
        return [
            f"Unknown tool '{tool_name}'. Valid tools: {', '.join(sorted(TOOL_MAP))}."
        ]

    if not isinstance(args, dict):
        return [f"Arguments for '{tool_name}' must be a JSON object."]

    schema = tool["inputSchema"]
    props: dict[str, Any] = schema.get("properties", {})
    required: list[str] = schema.get("required", [])
    errors: list[str] = []

    if schema.get("additionalProperties") is False:
        extras = sorted(set(args.keys()) - set(props.keys()))
        if extras:
            errors.append(
                f"Unexpected argument(s) for '{tool_name}': {', '.join(extras)}. "
                f"Allowed: {', '.join(sorted(props))}."
            )

    for field in required:
        if field not in args or args[field] is None:
            errors.append(f"Missing required argument '{field}'.")

    for field, value in args.items():
        if field not in props or value is None:
            continue
        spec = props[field]
        expected_type = spec.get("type")
        if expected_type and not _check_type(expected_type, value):
            errors.append(f"Argument '{field}' must be of type {expected_type}.")
            continue

        if expected_type == "string":
            if "minLength" in spec and len(value.strip()) < spec["minLength"]:
                errors.append(
                    f"Argument '{field}' must be a non-empty string (minLength {spec['minLength']})."
                )
            if "maxLength" in spec and len(value) > spec["maxLength"]:
                errors.append(
                    f"Argument '{field}' exceeds maxLength {spec['maxLength']}."
                )
            if "pattern" in spec and not re.fullmatch(spec["pattern"], value):
                errors.append(
                    f"Argument '{field}' does not match required pattern {spec['pattern']}."
                )
            if "enum" in spec and value not in spec["enum"]:
                errors.append(
                    f"Argument '{field}' must be one of: {', '.join(spec['enum'])}."
                )
        elif expected_type == "integer":
            if "minimum" in spec and value < spec["minimum"]:
                errors.append(f"Argument '{field}' must be >= {spec['minimum']}.")
            if "maximum" in spec and value > spec["maximum"]:
                errors.append(f"Argument '{field}' must be <= {spec['maximum']}.")
        elif expected_type == "array":
            item_type = (spec.get("items") or {}).get("type")
            if item_type and any(not _check_type(item_type, item) for item in value):
                errors.append(f"All items in '{field}' must be of type {item_type}.")

    return errors
