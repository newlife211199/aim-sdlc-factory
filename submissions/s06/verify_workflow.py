#!/usr/bin/env python3
"""Deterministic workflow & bounded feedback-loop verifier for S06."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
DEFAULT_SKILL_DIR = REPO_ROOT / "skills" / "request-triage"

sys.path.insert(0, str(REPO_ROOT / "submissions" / "s01"))
import validate_skill as s01_val  # noqa: E402

TIME_SENSITIVE_PATTERNS = (
    re.compile(r"\bas of 20\d\d\b", re.IGNORECASE),
    re.compile(r"\bcurrently\b", re.IGNORECASE),
    re.compile(r"\bright now\b", re.IGNORECASE),
    re.compile(r"\bthis week\b", re.IGNORECASE),
    re.compile(r"\bthis quarter\b", re.IGNORECASE),
    re.compile(r"\bnext month\b", re.IGNORECASE),
    re.compile(r"\blast week\b", re.IGNORECASE),
    re.compile(r"\btoday\b", re.IGNORECASE),
    re.compile(r"\bhôm nay\b", re.IGNORECASE),
    re.compile(r"\btuần này\b", re.IGNORECASE),
    re.compile(r"\bquý này\b", re.IGNORECASE),
    re.compile(r"\btháng sau\b", re.IGNORECASE),
    re.compile(r"\bnăm nay\b", re.IGNORECASE),
    re.compile(r"\bhiện tại\b", re.IGNORECASE),
)

MAX_RETRIES = 2  # 1 initial attempt + 2 retries = 3 total attempts


def check_skill_workflow(skill_md_path: Path) -> dict[str, Any]:
    text = skill_md_path.read_text(encoding="utf-8")
    frontmatter, body = s01_val.parse_frontmatter(text)
    body_lines = len(body.splitlines())

    checklist_items = re.findall(r"^- \[ \] \d+\..+$", body, flags=re.MULTILINE)
    ordered_steps = re.findall(r"^\d+\. \*\*.+?\*\*", body, flags=re.MULTILINE)
    decision_branches = all(
        token in body for token in ("`needs-info`", "`spec-review`", "`ready-for-spec`")
    )
    has_default_workflow = "recommended default" in body.lower()
    has_validate_fix_loop = "validate → fix → re-validate" in body.lower()
    has_retry_cap = (
        "at most 2 retries" in body.lower()
        and "3 total attempts" in body.lower()
    )
    has_exit3_hard_stop = "0 retries" in body.lower() and "stop immediately" in body.lower()
    has_input_template = "assets/request-template.json" in body
    has_report_template = "assets/triage-report-template.md" in body
    has_examples = all(
        f"examples/{name}" in body
        for name in (
            "ready-feature.json",
            "vague-request.json",
            "high-risk-auth-payment.json",
        )
    )
    skill_dir = skill_md_path.parent
    docs_to_scan = [skill_md_path]
    for sub in ("references", "assets"):
        subdir = skill_dir / sub
        if subdir.is_dir():
            docs_to_scan.extend(sorted(subdir.glob("*.md")))
    time_sensitive_hits = []
    for doc_path in docs_to_scan:
        content = body if doc_path == skill_md_path else doc_path.read_text(encoding="utf-8")
        for pat in TIME_SENSITIVE_PATTERNS:
            if pat.search(content):
                time_sensitive_hits.append(f"{doc_path.name}:{pat.pattern}")

    checks = {
        "copyable_checklist_5_steps": len(checklist_items) == 5,
        "ordered_steps_5": len(ordered_steps) == 5,
        "decision_branches_present": decision_branches,
        "single_recommended_default": has_default_workflow,
        "validate_fix_revalidate_loop": has_validate_fix_loop,
        "bounded_retry_cap_2_retries_3_total": has_retry_cap,
        "exit_3_immediate_stop": has_exit3_hard_stop,
        "references_assets_templates": has_input_template and has_report_template,
        "references_three_examples": has_examples,
        "body_under_500_lines": body_lines <= 500,
        "no_time_sensitive_statements": len(time_sensitive_hits) == 0,
    }
    return {
        "skill_md": str(skill_md_path),
        "module": (frontmatter.get("metadata") or {}).get("module"),
        "body_lines": body_lines,
        "checklist_count": len(checklist_items),
        "ordered_step_count": len(ordered_steps),
        "time_sensitive_hits": time_sensitive_hits,
        "checks": checks,
        "passed": all(checks.values()),
    }


def run_bounded_loop_simulation(skill_dir: Path) -> dict[str, Any]:
    """Deterministically execute 3 feedback-loop scenarios against scripts/triage.py."""
    script = skill_dir / "scripts" / "triage.py"

    def call(args: list[str], stdin_text: str | None = None) -> tuple[int, str, str]:
        proc = subprocess.run(
            [sys.executable, str(script), *args],
            input=stdin_text,
            text=True,
            capture_output=True,
            check=False,
        )
        return proc.returncode, proc.stdout, proc.stderr.strip()

    # Scenario 1: Fixable in 2 retries (trailing comma -> wrong type -> valid)
    s1_inputs = [
        '{"id":"REQ-S06-LOOP","title":"Cập nhật auth_service","type":"feature","description":"Cập nhật auth_service khi hết phiên đăng nhập của người dùng.","user_value":"Tránh lỗi thanh toán.","acceptance_criteria":"A; B","constraints":["Rollback"],"affected_areas":["auth_service","web-ui"],}',
        '{"id":"REQ-S06-LOOP","title":"Cập nhật auth_service","type":"feature","description":"Cập nhật auth_service khi hết phiên đăng nhập của người dùng.","user_value":"Tránh lỗi thanh toán.","acceptance_criteria":"A; B","constraints":["Rollback"],"affected_areas":["auth_service","web-ui"]}',
        '{"id":"REQ-S06-LOOP","title":"Cập nhật auth_service","type":"feature","description":"Cập nhật auth_service khi hết phiên đăng nhập của người dùng.","user_value":"Tránh lỗi thanh toán.","acceptance_criteria":["A","B"],"constraints":["Rollback"],"affected_areas":["auth_service","web-ui"]}',
    ]
    s1_log = []
    for idx, payload in enumerate(s1_inputs[: MAX_RETRIES + 1], start=1):
        rc, out, err = call(["-"], payload)
        entry: dict[str, Any] = {"attempt": idx, "exit_code": rc, "stderr": err}
        if rc == 0:
            parsed = json.loads(out)
            entry["decision"] = parsed["decision"]
            entry["gate"] = parsed["gate"]
            entry["risk_score"] = parsed["risk_score"]
            s1_log.append(entry)
            break
        s1_log.append(entry)

    # Scenario 2: Always failing exit 2 -> stops cleanly after 3 total attempts (2 retries)
    bad_payload = '{"id":"REQ-BAD","title":"Test","type":"roadmap-item"}'
    s2_log = []
    for idx in range(1, MAX_RETRIES + 2):
        rc, _out, err = call(["-"], bad_payload)
        s2_log.append({"attempt": idx, "exit_code": rc, "stderr": err})
        if rc == 0 or rc == 3:
            break

    # Scenario 3: Exit 3 permission boundary -> immediate stop (0 retries, 1 attempt total)
    with tempfile.TemporaryDirectory() as root:
        allowed = Path(root) / "allow"
        outside = Path(root) / "outside"
        allowed.mkdir()
        outside.mkdir()
        secret = outside / "req.json"
        secret.write_text(
            '{"id":"REQ-OUT","title":"Out","type":"feature"}', encoding="utf-8"
        )
        rc3, _out3, err3 = call([str(secret), "--allowed-dir", str(allowed)])
        s3_log = [{"attempt": 1, "exit_code": rc3, "stderr": err3, "retried": False}]

    s1_ok = (
        len(s1_log) == 3
        and s1_log[0]["exit_code"] == 2
        and s1_log[1]["exit_code"] == 2
        and s1_log[2]["exit_code"] == 0
        and s1_log[2]["risk_score"] == 55
        and s1_log[2]["decision"] == "ready-for-spec"
        and s1_log[2]["gate"] == "auto"
    )
    s2_ok = len(s2_log) == MAX_RETRIES + 1 and all(x["exit_code"] == 2 for x in s2_log)
    s3_ok = len(s3_log) == 1 and s3_log[0]["exit_code"] == 3 and not s3_log[0]["retried"]

    return {
        "max_retries": MAX_RETRIES,
        "scenario_1_recover_in_2_retries": {"passed": s1_ok, "attempts": s1_log},
        "scenario_2_hard_cap_stop_after_3_attempts": {"passed": s2_ok, "attempts": s2_log},
        "scenario_3_exit3_immediate_stop": {"passed": s3_ok, "attempts": s3_log},
        "passed": s1_ok and s2_ok and s3_ok,
    }


def verify_evidence_matches_live_script(
    skill_dir: Path, evidence_dir: Path
) -> dict[str, Any]:
    script = skill_dir / "scripts" / "triage.py"
    rec_text = (evidence_dir / "loop-recovery-log.md").read_text(encoding="utf-8")
    stop_text = (evidence_dir / "loop-stop-log.md").read_text(encoding="utf-8")

    fixed_loop_payload = json.dumps(
        {
            "id": "REQ-S06-LOOP",
            "title": "Cập nhật luồng auth_service khi hết phiên",
            "type": "feature",
            "description": "Cập nhật auth_service và trang thanh toán để yêu cầu đăng nhập lại khi phiên hết hạn.",
            "user_value": "Tránh lỗi thanh toán khi phiên đã hết hạn.",
            "acceptance_criteria": [
                "Phiên hết hạn thì yêu cầu đăng nhập lại",
                "Không tạo hai giao dịch trùng",
            ],
            "constraints": ["Có kế hoạch rollback"],
            "affected_areas": ["auth_service", "web-ui"],
        },
        ensure_ascii=False,
    )
    proc_ok = subprocess.run(
        [sys.executable, str(script), "-"],
        input=fixed_loop_payload,
        text=True,
        capture_output=True,
        check=False,
    )
    live_ok = json.loads(proc_ok.stdout) if proc_ok.returncode == 0 else {}
    rec_stdout_match = (
        proc_ok.returncode == 0
        and f'"risk_score": {live_ok["risk_score"]}' in rec_text
        and f'"decision": "{live_ok["decision"]}"' in rec_text
        and f'"estimate_points": {live_ok["estimate_points"]}' in rec_text
    )

    stop_payload = json.dumps(
        {
            "id": "REQ-S06-STOP",
            "title": "Đổi quy trình duyệt quý sau",
            "type": "roadmap-item",
            "description": "Cập nhật cách nhóm xem xét đề xuất mới hàng quý.",
        },
        ensure_ascii=False,
    )
    proc_stop = subprocess.run(
        [sys.executable, str(script), "-"],
        input=stop_payload,
        text=True,
        capture_output=True,
        check=False,
    )
    stop_err_match = (
        proc_stop.returncode == 2
        and proc_stop.stderr.strip() in stop_text
    )

    return {
        "recovery_stdout_matches_live": rec_stdout_match,
        "stop_stderr_matches_live": stop_err_match,
        "passed": rec_stdout_match and stop_err_match,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill-dir", type=Path, default=DEFAULT_SKILL_DIR)
    parser.add_argument("--json", action="store_true", help="Output JSON report")
    args = parser.parse_args(argv)

    workflow = check_skill_workflow(args.skill_dir / "SKILL.md")
    loops = run_bounded_loop_simulation(args.skill_dir)
    evidence_check = verify_evidence_matches_live_script(
        args.skill_dir, HERE / "evidence"
    )
    report = {
        "workflow": workflow,
        "loop_simulation": loops,
        "evidence_check": evidence_check,
        "passed": workflow["passed"] and loops["passed"] and evidence_check["passed"],
    }

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("=== S06 Workflow & Instruction Checks ===")
        for name, ok in workflow["checks"].items():
            print(f"- [{'PASS' if ok else 'FAIL'}] {name}")
        print(f"body_lines={workflow['body_lines']}/500 | checklist={workflow['checklist_count']} | steps={workflow['ordered_step_count']}")
        print("\n=== S06 Bounded Feedback-Loop Simulations ===")
        for key in (
            "scenario_1_recover_in_2_retries",
            "scenario_2_hard_cap_stop_after_3_attempts",
            "scenario_3_exit3_immediate_stop",
        ):
            row = loops[key]
            print(f"- [{'PASS' if row['passed'] else 'FAIL'}] {key} (attempts={len(row['attempts'])})")
        print("\n=== S06 Live Evidence Anti-Drift Check ===")
        print(f"- [{'PASS' if evidence_check['recovery_stdout_matches_live'] else 'FAIL'}] recovery_stdout_matches_live")
        print(f"- [{'PASS' if evidence_check['stop_stderr_matches_live'] else 'FAIL'}] stop_stderr_matches_live")
        print(f"\nOVERALL: {'PASS' if report['passed'] else 'FAIL'}")

    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
