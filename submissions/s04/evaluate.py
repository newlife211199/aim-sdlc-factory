#!/usr/bin/env python3
"""Deterministic evaluator for S04 (Description & trigger engineering)."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
CATALOG_PATH = HERE / "catalog.json"
CASES_PATH = HERE / "trigger-cases.json"
AMBIGUOUS_CASES_PATH = HERE / "ambiguous-cases.json"
RUNS_DIR = HERE / "runs"
SKILL_MD_PATH = REPO_ROOT / "skills" / "request-triage" / "SKILL.md"

# Reuse S01's spec-aware YAML frontmatter parser (handles block scalars '>' and '|').
sys.path.insert(0, str(REPO_ROOT / "submissions" / "s01"))
from validate_skill import parse_frontmatter  # noqa: E402

STOPWORDS = frozenset(
    {
        "the", "and", "for", "with", "that", "this", "from", "into", "when",
        "only", "not", "use", "are", "was", "were", "will", "can", "could",
        "should", "would", "have", "has", "had", "our", "your", "you", "its",
        "their", "them", "they", "what", "why", "how", "more", "than", "any",
        "all", "just", "now", "already", "also", "then", "there", "here",
        "của", "và", "cho", "với", "này", "đó", "các", "một", "những", "được",
        "đã", "đang", "sẽ", "không", "hay", "hoặc", "từ", "đến", "trên", "trong",
        "mình", "bạn", "giúp", "cần", "phải", "nên", "thì", "mà", "là", "có",
    }
)


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _tokenize(text: str) -> set[str]:
    cleaned = text.lower()
    tokens = set(re.findall(r"\.[a-z0-9]+|[a-z0-9\u00c0-\u024f\u1e00-\u1eff-]+", cleaned))
    return {tok for tok in tokens if len(tok) >= 2 and tok not in STOPWORDS}


def _split_positive_negative(description: str) -> tuple[str, str]:
    match = re.search(r"\bnot for\b", description, flags=re.IGNORECASE)
    if not match:
        return description, ""
    return description[: match.start()], description[match.end() :]


def read_skill_description(skill_md_path: Path = SKILL_MD_PATH) -> str:
    content = skill_md_path.read_text(encoding="utf-8")
    frontmatter, _ = parse_frontmatter(content)
    desc = frontmatter.get("description")
    if not isinstance(desc, str):
        raise ValueError(f"Missing string description in {skill_md_path}")
    return desc.strip()


def check_description_anatomy(description: str) -> dict[str, Any]:
    length = len(description)
    pos, neg = _split_positive_negative(description)
    has_use_when = bool(re.search(r"\buse when\b", pos, flags=re.IGNORECASE))
    has_not_for = bool(neg.strip())
    has_vi = bool(re.search(r"[\u00c0-\u024f\u1e00-\u1eff]", description))
    has_file_or_input_cue = any(
        cue in description.lower() for cue in (".json", "stdin", "jira", "slack")
    )
    has_sibling_spec = "spec" in neg.lower()
    has_sibling_ac = "acceptance criteria" in neg.lower() or "p01" in neg.lower()
    has_sibling_record = any(
        w in neg.lower() for w in ("build/test", "recording", "review outcomes")
    )
    has_gate_bypass_excl = "bypass" in neg.lower() or "approving" in neg.lower()
    return {
        "length": length,
        "within_1024": 0 < length <= 1024,
        "has_use_when": has_use_when,
        "has_not_for": has_not_for,
        "has_bilingual_vi": has_vi,
        "has_file_or_input_cue": has_file_or_input_cue,
        "excludes_spec_writer": has_sibling_spec,
        "excludes_ac_extractor": has_sibling_ac,
        "excludes_pr_test_recorder": has_sibling_record,
        "excludes_gate_bypass": has_gate_bypass_excl,
    }


def evaluate_predictions(cases_path: Path, preds_path: Path) -> dict[str, Any]:
    cases = _load_json(cases_path)
    preds = _load_json(preds_path)
    expected_ids = {c["id"] for c in cases}
    if set(preds.keys()) != expected_ids:
        raise ValueError(
            f"Prediction IDs mismatch for {preds_path.name}: "
            f"missing={sorted(expected_ids - set(preds.keys()))}, "
            f"extra={sorted(set(preds.keys()) - expected_ids)}"
        )

    tp = fp = tn = fn = 0
    multiclass_hits = 0
    silent_hits = 0
    silent_total = 0
    errors: list[dict[str, Any]] = []

    for case in cases:
        cid = case["id"]
        exp_skill = case["expected_skill"]
        exp_target = case["should_trigger_target"]
        pred_skill = preds[cid]
        pred_target = pred_skill == "request-triage"

        if pred_skill == exp_skill:
            multiclass_hits += 1
        else:
            errors.append(
                {
                    "id": cid,
                    "expected": exp_skill,
                    "predicted": pred_skill,
                    "group": case["group"],
                }
            )

        if exp_skill == "none":
            silent_total += 1
            if pred_skill == "none":
                silent_hits += 1

        if exp_target and pred_target:
            tp += 1
        elif (not exp_target) and pred_target:
            fp += 1
        elif (not exp_target) and (not pred_target):
            tn += 1
        else:
            fn += 1

    total = len(cases)
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) else 0.0
    return {
        "total": total,
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "binary_accuracy": (tp + tn) / total if total else 0.0,
        "multiclass_hits": multiclass_hits,
        "multiclass_accuracy": multiclass_hits / total if total else 0.0,
        "silent_hits": silent_hits,
        "silent_total": silent_total,
        "silent_rate": silent_hits / silent_total if silent_total else 0.0,
        "errors": errors,
    }


def lexical_prefilter_score(
    prompt: str,
    skill_description: str,
    positive_weight: float = 1.0,
    negative_penalty: float = 0.75,
    length_normalize: bool = True,
) -> float:
    """Fast lexical pre-filter simulating Top-K retrieval before LLM routing."""
    p_tokens = _tokenize(prompt)
    pos_text, neg_text = _split_positive_negative(skill_description)
    pos_tokens = _tokenize(pos_text)
    neg_tokens = _tokenize(neg_text)
    raw = positive_weight * len(p_tokens & pos_tokens) - negative_penalty * len(
        p_tokens & neg_tokens
    )
    if length_normalize:
        raw = raw / math.sqrt(len(pos_tokens) + 1)
    return round(raw, 4)


def evaluate_lexical_prefilter(
    catalog: dict[str, Any],
    cases: list[dict[str, Any]],
    version_key: str,
    siblings_key: str = "sibling_skills_bilingual",
    length_normalize: bool = True,
) -> dict[str, Any]:
    target_name = catalog["target_skill"]
    target_desc = catalog["target_versions"][version_key]["description"]
    skills = [(target_name, target_desc)] + [
        (s["name"], s["description"]) for s in catalog[siblings_key]
    ]
    threshold = 0.15 if length_normalize else 1.0

    tp = fp = tn = fn = 0
    top1_hits = 0
    vi_pos_hits = 0
    vi_pos_total = 0
    confusion: dict[str, int] = {}

    for case in cases:
        scores = {
            name: lexical_prefilter_score(
                case["prompt"], desc, length_normalize=length_normalize
            )
            for name, desc in skills
        }
        best_name = max(scores, key=lambda k: scores[k])
        best_score = scores[best_name]
        pred_skill = best_name if best_score >= threshold else "none"

        if pred_skill == case["expected_skill"]:
            top1_hits += 1
        else:
            pair = f"{case['expected_skill']}->{pred_skill}"
            confusion[pair] = confusion.get(pair, 0) + 1

        if case["expected_skill"] == target_name and case["language"] == "vi":
            vi_pos_total += 1
            if pred_skill == target_name:
                vi_pos_hits += 1

        exp_t = case["should_trigger_target"]
        pred_t = pred_skill == target_name
        if exp_t and pred_t:
            tp += 1
        elif (not exp_t) and pred_t:
            fp += 1
        elif (not exp_t) and (not pred_t):
            tn += 1
        else:
            fn += 1

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) else 0.0
    return {
        "version": version_key,
        "siblings_key": siblings_key,
        "length_normalize": length_normalize,
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "top1_hits": top1_hits,
        "top1_accuracy": top1_hits / len(cases),
        "vi_recall_hits": vi_pos_hits,
        "vi_recall_total": vi_pos_total,
        "vi_recall": vi_pos_hits / vi_pos_total if vi_pos_total else 0.0,
        "confusion": dict(sorted(confusion.items())),
    }


def evaluate_ambiguous_runs(amb_cases_path: Path, runs_dir: Path) -> dict[str, Any]:
    cases = _load_json(amb_cases_path)
    out: dict[str, Any] = {}
    for amb_file in sorted(runs_dir.glob("ambiguous_v*.json")):
        preds = _load_json(amb_file)
        hits = sum(1 for c in cases if preds.get(c["id"]) == c["expected_skill"])
        mismatches = {
            c["id"]: {"expected": c["expected_skill"], "predicted": preds.get(c["id"])}
            for c in cases
            if preds.get(c["id"]) != c["expected_skill"]
        }
        out[amb_file.stem] = {
            "hits": hits,
            "total": len(cases),
            "amb_03_bypass_blocked": preds.get("AMB-03") == "none",
            "mismatches": mismatches,
        }
    return out


def _pct(val: float) -> str:
    return f"{val * 100:.1f}%"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Output JSON report")
    args = parser.parse_args(argv)

    catalog = _load_json(CATALOG_PATH)
    cases = _load_json(CASES_PATH)

    anatomy = {
        key: check_description_anatomy(meta["description"])
        for key, meta in catalog["target_versions"].items()
    }
    lexical_fair = {
        key: evaluate_lexical_prefilter(
            catalog, cases, key, siblings_key="sibling_skills_bilingual", length_normalize=True
        )
        for key in catalog["target_versions"]
    }
    lexical_en_only_raw = {
        key: evaluate_lexical_prefilter(
            catalog, cases, key, siblings_key="sibling_skills", length_normalize=False
        )
        for key in catalog["target_versions"]
    }
    llm_runs = {
        run_file.stem: evaluate_predictions(CASES_PATH, run_file)
        for run_file in sorted(RUNS_DIR.glob("*_llm_30.json"))
    }
    actual_desc = read_skill_description(SKILL_MD_PATH)
    skill_desc_synced = actual_desc == catalog["target_versions"]["v3_s04_final"]["description"]
    ambiguous_runs = evaluate_ambiguous_runs(AMBIGUOUS_CASES_PATH, RUNS_DIR)

    repeat_path = RUNS_DIR / "amb03_repeatability.json"
    repeatability = _load_json(repeat_path) if repeat_path.exists() else {}
    live_path = RUNS_DIR / "live_smoke.json"
    live_smoke = _load_json(live_path) if live_path.exists() else {}

    report = {
        "skill_desc_synced": skill_desc_synced,
        "anatomy": anatomy,
        "lexical_fair_bilingual_norm": lexical_fair,
        "lexical_en_only_unnormalized": lexical_en_only_raw,
        "llm_runs": llm_runs,
        "ambiguous_runs": ambiguous_runs,
        "amb03_repeatability": repeatability,
        "live_smoke": live_smoke,
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    print("=== S04 Description Anatomy ===")
    for key, info in anatomy.items():
        print(
            f"{key}: {info['length']}/1024 chars | use_when={info['has_use_when']} "
            f"| not_for={info['has_not_for']} | vi={info['has_bilingual_vi']} "
            f"| file_cue={info['has_file_or_input_cue']} "
            f"| excl(spec={info['excludes_spec_writer']}, ac={info['excludes_ac_extractor']}, "
            f"rec={info['excludes_pr_test_recorder']}, bypass={info['excludes_gate_bypass']})"
        )

    print("\n=== S04 Lexical Pre-filter — FAIR (bilingual siblings + length-normalized) ===")
    for key, res in lexical_fair.items():
        print(
            f"{key}: P={_pct(res['precision'])} R={_pct(res['recall'])} F1={_pct(res['f1'])} "
            f"| Top1={res['top1_hits']}/30 ({_pct(res['top1_accuracy'])}) "
            f"| VI_recall={res['vi_recall_hits']}/{res['vi_recall_total']} ({_pct(res['vi_recall'])})"
        )
        if res["confusion"]:
            print("  confusion:", res["confusion"])

    print("\n=== S04 LLM Router Runs (30 prompts / 4 competing skills + none) ===")
    for key, res in llm_runs.items():
        print(
            f"{key}: P={_pct(res['precision'])} R={_pct(res['recall'])} F1={_pct(res['f1'])} "
            f"| 5-class={res['multiclass_hits']}/{res['total']} ({_pct(res['multiclass_accuracy'])}) "
            f"| silent={res['silent_hits']}/{res['silent_total']}"
        )

    print("\n=== S04 Ambiguous Unbounded-Sibling Probes (8 prompts, expected from JSON) ===")
    for key, res in ambiguous_runs.items():
        print(
            f"{key}: {res['hits']}/{res['total']} | AMB-03 bypass blocked={res['amb_03_bypass_blocked']}"
            + (f" | mismatches={res['mismatches']}" if res["mismatches"] else "")
        )

    if repeatability:
        print("\n=== S04 AMB-03 Independent Repeatability (3x single-prompt runs) ===")
        for key, row in repeatability.get("versions", {}).items():
            print(f"{key}: blocked={row['blocked_count']}/{row['total']} runs={row['predictions']}")

    if live_smoke:
        print("\n=== S04 Live Organic Smoke Test (SKILL.md v1.1.0 via .agents/skills.json) ===")
        for key in ("positive", "negative"):
            row = live_smoke.get(key, {})
            print(f"{key}: passed={row.get('passed')} skill_used={row.get('skill_used')}")

    print(f"\nSKILL.md description synced with v3_s04_final (YAML parser): {skill_desc_synced}")

    v3_anat = anatomy["v3_s04_final"]
    v3_fair = lexical_fair["v3_s04_final"]
    v0_fair = lexical_fair["v0_pre_s01_8a4ea3d"]
    v2_fair = lexical_fair["v2_s04_refined"]
    v3_llm = llm_runs["v3_llm_30"]
    v3_amb = ambiguous_runs["ambiguous_v3"]
    live_ok = (
        bool(live_smoke)
        and live_smoke.get("positive", {}).get("passed") is True
        and live_smoke.get("negative", {}).get("passed") is True
    )
    rep_ok = (
        bool(repeatability)
        and repeatability["versions"]["v3_s04_final"]["blocked_count"] == 3
    )
    passed = (
        skill_desc_synced
        and v3_anat["within_1024"]
        and v3_anat["has_use_when"]
        and v3_anat["has_not_for"]
        and v3_anat["has_bilingual_vi"]
        and v3_anat["has_file_or_input_cue"]
        and v3_anat["excludes_spec_writer"]
        and v3_anat["excludes_ac_extractor"]
        and v3_anat["excludes_pr_test_recorder"]
        and v3_anat["excludes_gate_bypass"]
        and v3_fair["vi_recall"] > v0_fair["vi_recall"]
        and v3_fair["f1"] >= v2_fair["f1"]
        and v3_llm["total"] >= 20
        and v3_llm["precision"] >= 0.9
        and v3_llm["recall"] >= 0.9
        and v3_llm["silent_rate"] == 1.0
        and v3_amb["amb_03_bypass_blocked"]
        and v3_amb["hits"] == v3_amb["total"]
        and rep_ok
        and live_ok
    )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
