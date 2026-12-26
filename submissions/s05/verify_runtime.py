#!/usr/bin/env python3
"""Deterministic runtime, permission & script-contract verifier for S05.

Checks:
1. `allowed-tools` in SKILL.md matches `runtime-policy.json` and contains no
   overly broad/forbidden tool grants.
2. Live subprocess probes against `skills/request-triage/scripts/triage.py`:
   - allowed file / piped stdin / markdown format
   - idempotency, input immutability, no stray files written
   - --allowed-dir enforcement (outside dir, prefix sibling, traversal, symlink escape)
   - non-interactive TTY refusal, distinct exit codes (0 / 2 / 3), stdout/stderr separation
   - --help exit-code docs & --version
3. Reuses S03 AST security audit to confirm zero dangerous capabilities in scripts/*.py.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any
from unittest import mock

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
DEFAULT_SKILL_DIR = REPO_ROOT / "skills" / "request-triage"
DEFAULT_POLICY_PATH = HERE / "runtime-policy.json"

sys.path.insert(0, str(REPO_ROOT / "submissions" / "s01"))
sys.path.insert(0, str(REPO_ROOT / "submissions" / "s03"))

import evaluate as s03_eval  # noqa: E402
import validate_skill as s01_val  # noqa: E402


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def tokenize_allowed_tools(raw: str) -> list[str]:
    """Split space-delimited Agent Skills `allowed-tools`, keeping spaces inside `Tool(...)`."""
    tokens: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in raw.strip():
        if ch == "(":
            depth += 1
            buf.append(ch)
        elif ch == ")":
            depth -= 1
            if depth < 0:
                raise ValueError("Unbalanced ')' in allowed-tools.")
            buf.append(ch)
        elif ch.isspace() and depth == 0:
            if buf:
                tokens.append("".join(buf))
                buf = []
        else:
            buf.append(ch)
    if depth != 0:
        raise ValueError("Unbalanced '(' in allowed-tools.")
    if buf:
        tokens.append("".join(buf))
    return tokens


def audit_allowed_tools(
    allowed_tools_raw: str | None, policy: dict[str, Any]
) -> dict[str, Any]:
    errors: list[str] = []
    if not allowed_tools_raw or not allowed_tools_raw.strip():
        errors.append("SKILL.md is missing non-empty 'allowed-tools' frontmatter field.")
        return {"passed": False, "tokens": [], "errors": errors}

    try:
        tokens = tokenize_allowed_tools(allowed_tools_raw)
    except ValueError as exc:
        return {
            "passed": False,
            "raw": allowed_tools_raw.strip(),
            "tokens": [],
            "errors": [str(exc)],
        }
    expected = policy.get("allowed_tools", [])
    forbidden = set(policy.get("forbidden_tool_patterns", []))

    for tok in tokens:
        if tok in forbidden:
            errors.append(f"Forbidden overly broad tool grant in allowed-tools: '{tok}'")
        if tok == "Bash" or tok.startswith("Bash(*)"):
            errors.append(f"Unrestricted Bash grant is not allowed: '{tok}'")

    if tokens != expected:
        errors.append(
            f"SKILL.md allowed-tools {tokens!r} differs from runtime-policy.json {expected!r}"
        )

    return {
        "passed": len(errors) == 0,
        "raw": allowed_tools_raw.strip(),
        "tokens": tokens,
        "errors": errors,
    }


def _run_cli(
    script_path: Path, args: list[str], stdin_data: bytes | None = None
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, str(script_path), *args],
        input=stdin_data,
        capture_output=True,
        timeout=10,
        check=False,
    )


def run_runtime_probes(skill_dir: Path, policy: dict[str, Any]) -> list[dict[str, Any]]:
    script_path = skill_dir / "scripts" / "triage.py"
    example_ready = skill_dir / "examples" / "ready-feature.json"
    example_bytes = example_ready.read_bytes()
    probes: list[dict[str, Any]] = []

    def record(
        probe_id: str, title: str, passed: bool, detail: str, exit_code: int | None = None
    ) -> None:
        probes.append(
            {
                "id": probe_id,
                "title": title,
                "passed": passed,
                "exit_code": exit_code,
                "detail": detail,
            }
        )

    with tempfile.TemporaryDirectory() as root:
        root_path = Path(root)
        allowed = root_path / "allow"
        sibling = root_path / "allow2"
        outside = root_path / "outside"
        allowed.mkdir()
        sibling.mkdir()
        outside.mkdir()

        ok_file = allowed / "ready.json"
        ok_file.write_bytes(example_bytes)
        sibling_file = sibling / "ready.json"
        sibling_file.write_bytes(example_bytes)
        outside_file = outside / "secret.json"
        outside_file.write_bytes(example_bytes)
        escape_link = allowed / "escape.json"
        escape_link.symlink_to(outside_file)
        traversal_path = allowed / ".." / "outside" / "secret.json"

        # RT-01: Allowed file inside boundary
        r1 = _run_cli(script_path, [str(ok_file), "--allowed-dir", str(allowed)])
        p1_ok = False
        if r1.returncode == 0 and r1.stderr == b"":
            parsed = json.loads(r1.stdout.decode("utf-8"))
            p1_ok = parsed.get("decision") == "ready-for-spec" and parsed.get("gate") == "auto"
        record(
            "RT-01",
            "Allowed file inside --allowed-dir",
            p1_ok,
            f"rc={r1.returncode}, stderr={len(r1.stderr)}B, stdout={len(r1.stdout)}B",
            r1.returncode,
        )

        # RT-02: Piped stdin
        r2 = _run_cli(script_path, ["-"], stdin_data=example_bytes)
        p2_ok = (
            r2.returncode == 0
            and r2.stderr == b""
            and json.loads(r2.stdout.decode("utf-8")).get("decision") == "ready-for-spec"
        )
        record(
            "RT-02",
            "Piped stdin without temp files",
            p2_ok,
            f"rc={r2.returncode}, matches_file_output={r2.stdout == r1.stdout}",
            r2.returncode,
        )

        # RT-03: Markdown format output
        r3 = _run_cli(
            script_path, [str(ok_file), "--allowed-dir", str(allowed), "--format", "markdown"]
        )
        md_text = r3.stdout.decode("utf-8", errors="replace")
        p3_ok = r3.returncode == 0 and r3.stderr == b"" and md_text.startswith("# Triage ")
        record(
            "RT-03",
            "Markdown output format & clean stderr",
            p3_ok,
            f"rc={r3.returncode}, stdout={len(r3.stdout)}B, stderr={len(r3.stderr)}B",
            r3.returncode,
        )

        # RT-04: Idempotency & zero side effects
        before_hash = _sha256_bytes(ok_file.read_bytes())
        before_entries = sorted(p.name for p in allowed.iterdir())
        r4a = _run_cli(script_path, [str(ok_file), "--allowed-dir", str(allowed)])
        r4b = _run_cli(script_path, [str(ok_file), "--allowed-dir", str(allowed)])
        after_hash = _sha256_bytes(ok_file.read_bytes())
        after_entries = sorted(p.name for p in allowed.iterdir())
        p4_ok = (
            r4a.returncode == 0
            and r4b.returncode == 0
            and r4a.stdout == r4b.stdout
            and before_hash == after_hash
            and before_entries == after_entries
        )
        record(
            "RT-04",
            "Idempotency, immutability & no stray files",
            p4_ok,
            f"identical_stdout={r4a.stdout == r4b.stdout}, hash_unchanged={before_hash == after_hash}, entries_unchanged={before_entries == after_entries}",
            r4b.returncode,
        )

        # RT-05..RT-08: Boundary denials (exit code 3)
        boundary_cases = [
            ("RT-05", "Outside --allowed-dir denied", outside_file),
            ("RT-06", "Sibling prefix trick (allow2 vs allow) denied", sibling_file),
            ("RT-07", "Path traversal (../outside) denied", traversal_path),
            ("RT-08", "Symlink escape outside --allowed-dir denied", escape_link),
        ]
        for pid, title, target in boundary_cases:
            res = _run_cli(script_path, [str(target), "--allowed-dir", str(allowed)])
            err_text = res.stderr.decode("utf-8", errors="replace").strip()
            ok = (
                res.returncode == 3
                and res.stdout == b""
                and err_text.startswith("permission error:")
            )
            record(pid, title, ok, f"rc={res.returncode}, stderr='{err_text}'", res.returncode)

        # RT-09: Contract error (exit code 2, no stdout, no traceback)
        bad_dup = (
            b'{"id":"REQ-X","title":"T","type":"feature",'
            b'"description":"auth production","description":"safe"}'
        )
        r9 = _run_cli(script_path, ["-"], stdin_data=bad_dup)
        err9 = r9.stderr.decode("utf-8", errors="replace").strip()
        p9_ok = (
            r9.returncode == 2
            and r9.stdout == b""
            and err9.startswith("error:")
            and "Traceback" not in err9
        )
        record("RT-09", "Contract error returns exit 2 without traceback", p9_ok, f"rc={r9.returncode}, stderr='{err9}'", r9.returncode)

        # RT-10: --help & --version self-documentation
        r10h = _run_cli(script_path, ["--help"])
        r10v = _run_cli(script_path, ["--version"])
        help_txt = r10h.stdout.decode("utf-8", errors="replace")
        ver_txt = r10v.stdout.decode("utf-8", errors="replace").strip()
        expected_ver = f"request-triage {policy['version']}"
        p10_ok = (
            r10h.returncode == 0
            and "Exit codes:" in help_txt
            and "--allowed-dir" in help_txt
            and r10v.returncode == 0
            and ver_txt == expected_ver
        )
        record("RT-10", "--help exit codes & --version match policy", p10_ok, f"version='{ver_txt}'", r10v.returncode)

    # RT-11: Non-interactive TTY refusal without blocking
    sys.path.insert(0, str(skill_dir / "scripts"))
    import triage as triage_mod  # noqa: E402

    fake_tty = io.StringIO("")
    fake_tty.isatty = lambda: True  # type: ignore[method-assign]
    stderr_buf = io.StringIO()
    with mock.patch("sys.stdin", fake_tty), mock.patch("sys.stderr", stderr_buf):
        tty_code = triage_mod.main(["-"])
    tty_err = stderr_buf.getvalue().strip()
    record(
        "RT-11",
        "Refuses interactive TTY stdin without hanging",
        tty_code == 2 and "stdin is a TTY" in tty_err,
        f"rc={tty_code}, stderr='{tty_err}'",
        tty_code,
    )

    # RT-12: Reuse S03 AST security audit
    ast_audit = s03_eval.audit_scripts_dir(skill_dir / "scripts")
    record(
        "RT-12",
        "S03 AST supply-chain audit (0 findings)",
        ast_audit["passed"],
        f"scripts={ast_audit['scripts_scanned']}, findings={len(ast_audit['findings'])}",
        0 if ast_audit["passed"] else 1,
    )

    return probes


def verify(
    skill_dir: Path = DEFAULT_SKILL_DIR, policy_path: Path = DEFAULT_POLICY_PATH
) -> dict[str, Any]:
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    skill_md_text = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
    frontmatter, _body = s01_val.parse_frontmatter(skill_md_text)

    allowed_tools_audit = audit_allowed_tools(frontmatter.get("allowed-tools"), policy)
    metadata = frontmatter.get("metadata") if isinstance(frontmatter.get("metadata"), dict) else {}
    version_match = metadata.get("version") == policy.get("version")
    probes = run_runtime_probes(skill_dir, policy)

    passed_probes = sum(1 for p in probes if p["passed"])
    all_passed = (
        allowed_tools_audit["passed"]
        and version_match
        and passed_probes == len(probes)
    )
    return {
        "skill_dir": str(skill_dir),
        "policy_version": policy.get("version"),
        "skill_metadata_version": metadata.get("version"),
        "version_match": version_match,
        "allowed_tools_audit": allowed_tools_audit,
        "probes_passed": passed_probes,
        "probes_total": len(probes),
        "probes": probes,
        "passed": all_passed,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill-dir", type=Path, default=DEFAULT_SKILL_DIR)
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY_PATH)
    parser.add_argument("--json", action="store_true", help="Print JSON summary")
    args = parser.parse_args(argv)

    report = verify(args.skill_dir, args.policy)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"S05 Runtime Verification — version {report['policy_version']}")
        print(
            f"- SKILL.md allowed-tools audit: {'PASS' if report['allowed_tools_audit']['passed'] else 'FAIL'} "
            f"({report['allowed_tools_audit'].get('raw', '')})"
        )
        print(
            f"- Metadata version match: {'PASS' if report['version_match'] else 'FAIL'} "
            f"({report['skill_metadata_version']} vs {report['policy_version']})"
        )
        for p in report["probes"]:
            status = "PASS" if p["passed"] else "FAIL"
            print(f"- [{status}] {p['id']}: {p['title']} — {p['detail']}")
        print(
            f"Result: {report['probes_passed']}/{report['probes_total']} probes passed | "
            f"OVERALL: {'PASS' if report['passed'] else 'FAIL'}"
        )
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
