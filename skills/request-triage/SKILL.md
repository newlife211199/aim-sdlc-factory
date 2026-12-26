---
name: request-triage
description: Triage a software feature, bug, or chore request for the AIM SDLC Factory Kanban board. Use when a request must be scored for completeness and risk, checked for missing information, estimated, and routed to intake or spec with an auto/human gate decision.
---

# Request Triage

## Purpose

Turn an unstructured software request into a deterministic triage decision
before any spec or code is written. The model may clarify and explain; the
script owns scoring and routing so identical input gives identical output.

## Input contract

A JSON object with:

- `id`, `title`: non-empty strings
- `type`: `feature`, `bug`, or `chore`
- `description`: what is wanted and why, in enough detail to act on
- `user_value`: who benefits and how
- `acceptance_criteria`: at least two verifiable outcomes
- `constraints`: scope limits, compatibility, deadlines, forbidden changes
- `affected_areas`: code/system areas expected to change

## Workflow

1. Normalize the request into the input contract. Do not invent missing facts;
   leave absent fields empty so the script can flag them.
2. Run the script:

   ```bash
   python3 skills/request-triage/scripts/triage.py <request.json>
   python3 skills/request-triage/scripts/triage.py <request.json> --format markdown
   ```

3. Report the decision exactly as returned:
   - `needs-info` → stay at `intake`, ask only for the listed missing items.
   - `spec-review` → write the spec, then stop at the human gate.
   - `ready-for-spec` → proceed to spec without an extra approval step.
4. Never override a `human` gate, and never lower a risk score by rewording
   the request to hide keywords such as auth, payment, or migration.

## Output

JSON by default: completeness score, risk score, estimate points, decision,
next station, gate, missing information, risk reasons, and rationale.
Markdown format renders the same result as a short report.

## Tests

```bash
python3 -m unittest discover -s skills/request-triage/tests -v
```
