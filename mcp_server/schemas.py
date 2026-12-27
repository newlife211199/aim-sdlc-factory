"""Strict JSON Schemas and validator for the Mini Video Factory MCP server."""

from __future__ import annotations

from typing import Any

TOOLS: list[dict[str, Any]] = [
    {
        "name": "list_video_projects",
        "description": "List video sub-projects in Mini Video Factory with optional status/batch filter and pagination.",
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "batch_id": {"type": "string", "minLength": 1},
                "status": {
                    "type": "string",
                    "enum": [
                        "queued",
                        "scripting",
                        "scenes",
                        "voicing",
                        "rendering",
                        "qc",
                        "in_review",
                        "approved",
                        "rework",
                        "failed",
                    ],
                },
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
                "offset": {"type": "integer", "minimum": 0, "maximum": 1000},
            },
        },
    },
    {
        "name": "get_video_project",
        "description": "Fetch full details of one video sub-project including brief, script, scenes, qc.json, and events.",
        "inputSchema": {
            "type": "object",
            "required": ["project_id"],
            "additionalProperties": False,
            "properties": {
                "project_id": {"type": "string", "minLength": 1},
            },
        },
    },
    {
        "name": "create_video_batch",
        "description": "Decompose one user prompt into 1..5 video sub-projects (requires approval + idempotency_key).",
        "inputSchema": {
            "type": "object",
            "required": ["prompt", "idempotency_key"],
            "additionalProperties": False,
            "properties": {
                "prompt": {"type": "string", "minLength": 1},
                "render_mode": {"type": "string", "enum": ["card", "svg"]},
                "palette": {"type": "string", "enum": ["cream", "chalkboard", "studio"]},
                "voice": {"type": "string", "minLength": 1},
                "ai_provider": {
                    "type": "string",
                    "enum": ["auto", "claude", "agy", "gemini", "openai-compat", "mock"],
                },
                "max_videos": {"type": "integer", "minimum": 1, "maximum": 5},
                "auto_run": {"type": "boolean"},
                "idempotency_key": {"type": "string", "minLength": 1},
            },
        },
    },
    {
        "name": "run_video_pipeline",
        "description": "Enqueue pipeline execution for a video sub-project from a chosen step (requires approval + idempotency_key).",
        "inputSchema": {
            "type": "object",
            "required": ["project_id", "idempotency_key"],
            "additionalProperties": False,
            "properties": {
                "project_id": {"type": "string", "minLength": 1},
                "from_step": {"type": "string", "enum": ["script", "scenes", "voice", "render", "qc"]},
                "idempotency_key": {"type": "string", "minLength": 1},
            },
        },
    },
    {
        "name": "review_video_project",
        "description": "Record a human review decision (approve/rework) with reviewer and note (operator + approval required).",
        "inputSchema": {
            "type": "object",
            "required": ["project_id", "decision", "reviewer", "note", "idempotency_key"],
            "additionalProperties": False,
            "properties": {
                "project_id": {"type": "string", "minLength": 1},
                "decision": {"type": "string", "enum": ["approve", "rework"]},
                "reviewer": {"type": "string", "minLength": 1},
                "note": {"type": "string", "minLength": 1},
                "idempotency_key": {"type": "string", "minLength": 1},
            },
        },
    },
    {
        "name": "delete_video_project",
        "description": "Delete a video sub-project and its artifacts (permanently denied by default server policy).",
        "inputSchema": {
            "type": "object",
            "required": ["project_id", "idempotency_key"],
            "additionalProperties": False,
            "properties": {
                "project_id": {"type": "string", "minLength": 1},
                "idempotency_key": {"type": "string", "minLength": 1},
            },
        },
    },
]

TOOL_MAP: dict[str, dict[str, Any]] = {tool["name"]: tool for tool in TOOLS}


def validate_tool_args(tool_name: str, args: Any) -> list[str]:
    tool = TOOL_MAP.get(tool_name)
    if tool is None:
        return [f"Unknown tool: {tool_name}"]
    if not isinstance(args, dict):
        return ["Arguments must be a JSON object."]
    schema = tool["inputSchema"]
    errors: list[str] = []
    props = schema.get("properties", {})
    for key in schema.get("required", []):
        if key not in args:
            errors.append(f"Missing required argument '{key}'.")
    if schema.get("additionalProperties") is False:
        extra = sorted(k for k in args.keys() if k not in props)
        if extra:
            errors.append(f"Unexpected argument(s): {', '.join(extra)}.")
    for key, val in args.items():
        if key not in props:
            continue
        spec = props[key]
        expected_type = spec.get("type")
        if expected_type == "string":
            if not isinstance(val, str):
                errors.append(f"Argument '{key}' must be a string.")
                continue
            if spec.get("minLength") and len(val.strip()) < int(spec["minLength"]):
                errors.append(f"Argument '{key}' must be non-empty.")
        elif expected_type == "integer":
            if isinstance(val, bool) or not isinstance(val, int):
                errors.append(f"Argument '{key}' must be an integer.")
                continue
            if "minimum" in spec and val < int(spec["minimum"]):
                errors.append(f"Argument '{key}' must be >= {spec['minimum']}.")
            if "maximum" in spec and val > int(spec["maximum"]):
                errors.append(f"Argument '{key}' must be <= {spec['maximum']}.")
        elif expected_type == "boolean":
            if not isinstance(val, bool):
                errors.append(f"Argument '{key}' must be a boolean.")
        if "enum" in spec and val not in spec["enum"]:
            errors.append(f"Argument '{key}' must be one of: {', '.join(str(x) for x in spec['enum'])}.")
    return errors
