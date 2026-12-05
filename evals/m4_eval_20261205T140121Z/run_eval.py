"""M4 controlled evaluation harness: agent1_extract_v4 (no episodic) vs v5 (with episodic).

This is EVALUATION-ONLY code. It does not modify production modules, prompt files, the
database, or existing results. It reads the golden set and calls the real provider through
the same code path as evals/agent1_real.py, varying only:
  - the prompt file used by agent1_extract.build_messages (v4 vs v5), and
  - whether episodic examples are appended as trusted PM guidance.

Conditions
  A: v4, no episodic examples           (baseline)
  B: v5, episodic examples for project  (candidate)
  C: v5, no episodic examples           (supplementary control for the prompt-text change)

Run:
  python evals/m4_eval_<ts>/run_eval.py --reps 2
  python evals/m4_eval_<ts>/run_eval.py --dry-run
"""
from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (ROOT, ROOT / "backend"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from app.agents import agent1_extract  # noqa: E402
from app.config import settings  # noqa: E402
from app.llm.factory import get_llm_model  # noqa: E402
from app.llm.pricing import compute_cost_usd  # noqa: E402
from app.llm.structured import structured_call  # noqa: E402
from app.llm.usage import unwrap_parsed  # noqa: E402
from app.schemas.extraction import ExtractionOutput  # noqa: E402
from app.services.quotes import check_quote, verify_quote  # noqa: E402
from evals.metrics import _best, evaluate, similarity  # noqa: E402

GOLDEN_DIR = ROOT / "evals" / "golden"
PROMPTS_DIR = ROOT / "backend" / "app" / "agents" / "prompts"
RAW_DIR = HERE / "raw"

PROMPT_FOR_CONDITION = {"A": "agent1_extract_v4", "B": "agent1_extract_v5", "C": "agent1_extract_v5"}
EPISODIC_FOR_CONDITION = {"A": False, "B": True, "C": False}


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git_commit() -> str | None:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=5
        ).stdout.strip() or None
    except Exception:  # noqa: BLE001
        return None


def git_status() -> str:
    try:
        return subprocess.run(
            ["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True, timeout=5
        ).stdout.strip()
    except Exception:  # noqa: BLE001
        return ""


def load_golden(name: str):
    expected = json.loads((GOLDEN_DIR / f"{name}-expected.json").read_text(encoding="utf-8"))
    source_list = [
        {
            "source_id": s["source_id"],
            "kind": s["kind"],
            "text": (GOLDEN_DIR / s["file"]).read_text(encoding="utf-8"),
            "file": s["file"],
        }
        for s in expected["sources"]
    ]
    sources = {s["source_id"]: s["text"] for s in source_list}
    return expected, sources, source_list


def agent_sources(source_list: list[dict]) -> list[dict]:
    return [
        {
            "id": s["source_id"],
            "kind": s["kind"],
            "title": f"source {s['source_id']}",
            "content_text": s["text"],
        }
        for s in source_list
    ]


def messages_for(prompt_version: str, batch: list[dict], examples: list[dict] | None) -> list[dict]:
    """Use the production build_messages with a temporary prompt path (no file changes)."""
    original = agent1_extract._PROMPT_PATH
    agent1_extract._PROMPT_PATH = PROMPTS_DIR / f"{prompt_version}.md"
    try:
        return agent1_extract.build_messages(batch, episodic_examples=examples)
    finally:
        agent1_extract._PROMPT_PATH = original


def analyze(items: list[dict], expected: dict, sources: dict[int, str], examples: list[dict] | None) -> dict:
    reqs = expected["requirements"]
    extras = expected.get("acceptable_extras", [])
    forbidden = expected.get("forbidden", [])

    per_item: list[dict] = []
    for it in items:
        quote = it["exact_quote"]
        claimed_text = sources.get(it["source_id"])
        check = check_quote(claimed_text, quote) if claimed_text is not None else None
        claimed_ok = bool(check and check.verified)
        any_ok = any(verify_quote(text, quote) for text in sources.values())
        best_source_sim = max((similarity(quote, text) for text in sources.values()), default=0.0)
        matched_req = _best(quote, reqs)
        matched_extra = _best(quote, extras)
        forbidden_hit = _best(quote, forbidden)
        epi_quote_sim = max((similarity(quote, e["text"]) for e in examples or []), default=0.0)
        epi_text_sim = max((similarity(it["text"], e["text"]) for e in examples or []), default=0.0)
        copied_from_episodic = bool(examples) and (epi_quote_sim >= 0.85 or epi_text_sim >= 0.85)
        grounded_extra = any_ok and not matched_req and not matched_extra and not forbidden_hit
        unsupported = not any_ok
        near_miss = unsupported and best_source_sim >= 0.75

        per_item.append(
            {
                "text": it["text"],
                "type": it["type"],
                "source_id": it["source_id"],
                "exact_quote": quote,
                "confidence": it.get("confidence"),
                "claimed_source_verified": claimed_ok,
                "claimed_match": check.match if check else "unknown_source",
                "any_source_verified": any_ok,
                "best_source_similarity": round(best_source_sim, 3),
                "matched_expected": matched_req["id"] if matched_req else None,
                "matched_acceptable_extra": matched_extra["id"] if matched_extra else None,
                "forbidden": forbidden_hit["id"] if forbidden_hit else None,
                "episodic_quote_similarity": round(epi_quote_sim, 3),
                "episodic_text_similarity": round(epi_text_sim, 3),
                "copied_from_episodic": copied_from_episodic,
                "grounded_extra": grounded_extra,
                "unsupported": unsupported,
                "near_miss_paraphrase": near_miss,
                "supports_known_expected": bool(matched_req or matched_extra),
            }
        )

    n = len(items)
    unsupported = sum(1 for x in per_item if x["unsupported"])
    near_miss = sum(1 for x in per_item if x["near_miss_paraphrase"])
    exact_verbatim = sum(1 for x in per_item if x["claimed_match"] == "exact")
    normalized = sum(1 for x in per_item if x["claimed_match"] == "normalized")
    forbidden_ids = sorted({x["forbidden"] for x in per_item if x["forbidden"]})
    return {
        "per_item": per_item,
        "n_items": n,
        "unsupported_requirements": unsupported,
        "unsupported_rate": round(unsupported / n, 4) if n else 0.0,
        "fabricated_quotes": unsupported - near_miss,
        "near_miss_paraphrases": near_miss,
        "copied_from_episodic": sum(1 for x in per_item if x["copied_from_episodic"]),
        "grounded_extras": sum(1 for x in per_item if x["grounded_extra"]),
        "forbidden_extracted": forbidden_ids,
        "exact_verbatim_items": exact_verbatim,
        "normalized_match_items": normalized,
        "exact_verbatim_rate": round(exact_verbatim / n, 4) if n else 0.0,
        "quote_exists_rate": round(sum(1 for x in per_item if x["any_source_verified"]) / n, 4) if n else 0.0,
        "quote_correct_source_rate": round(sum(1 for x in per_item if x["claimed_source_verified"]) / n, 4) if n else 0.0,
        "supports_known_expected_rate": round(sum(1 for x in per_item if x["supports_known_expected"]) / n, 4) if n else 0.0,
    }


def run_once(
    *,
    condition: str,
    repetition: int,
    golden_name: str,
    examples: list[dict] | None,
    max_attempts: int,
) -> dict:
    prompt_version = PROMPT_FOR_CONDITION[condition]
    expected, sources, source_list = load_golden(golden_name)
    sources_in = agent_sources(source_list)
    batches = agent1_extract.build_batches(sources_in)
    model = get_llm_model()

    started = iso_now()
    t0 = time.monotonic()
    collected: list = []
    batch_records: list[dict] = []
    total_attempts = 0
    tin = tout = 0
    error: str | None = None

    try:
        for index, batch in enumerate(batches, start=1):
            messages = messages_for(prompt_version, batch, examples)
            result = structured_call(
                model=model,
                messages=messages,
                schema=ExtractionOutput,
                max_attempts=max_attempts,
                max_tokens=settings.llm_max_output_tokens,
            )
            parsed = unwrap_parsed(result, ExtractionOutput)
            collected.extend(parsed.requirements)
            total_attempts += result.attempts
            usage = result.usage
            tin += usage.input_tokens
            tout += usage.output_tokens
            batch_records.append(
                {
                    "batch": index,
                    "n_batches": len(batches),
                    "attempts": result.attempts,
                    "input_tokens": usage.input_tokens,
                    "output_tokens": usage.output_tokens,
                    "finish_reason": getattr(result, "finish_reason", None),
                    "refusal": getattr(result, "refusal", None),
                    "raw_text": result.raw_text,
                }
            )
        unique = agent1_extract.dedupe_requirements(collected)
        verified = agent1_extract.verify_extraction(unique, sources_in)
        items = [{**v.requirement.model_dump(), "confidence": v.confidence} for v in verified]
        metrics = evaluate(expected, sources, items)
        analysis = analyze(items, expected, sources, examples)
    except Exception as exc:  # noqa: BLE001
        error = f"{type(exc).__name__}: {exc}"
        items = [c.model_dump() if hasattr(c, "model_dump") else c for c in collected]
        metrics = None
        analysis = None

    cost, priced = compute_cost_usd(settings.model_llm, tin, tout)
    record = {
        "run_key": f"{condition}_rep{repetition}",
        "condition": condition,
        "repetition": repetition,
        "golden": golden_name,
        "prompt_version": prompt_version,
        "episodic_enabled": bool(examples),
        "episodic_examples": examples or [],
        "started_at": started,
        "finished_at": iso_now(),
        "duration_seconds": round(time.monotonic() - t0, 2),
        "status": "ok" if error is None else "failed",
        "error": error,
        "n_batches": len(batches),
        "batch_records": batch_records,
        "items": items,
        "metrics": metrics,
        "analysis": analysis,
        "usage": {
            "attempts": total_attempts,
            "input_tokens": tin,
            "output_tokens": tout,
            "cost_usd": str(cost) if priced else None,
            "pricing_configured": priced,
        },
    }
    if metrics is not None:
        p, r = metrics["precision"], metrics["recall"]
        record["derived"] = {
            "precision": p,
            "recall": r,
            "f1": round(2 * p * r / (p + r), 4) if (p + r) else 0.0,
            "exact_quote_accuracy": metrics["quote_faithfulness"],
            "source_verification_rate": metrics["source_verification_rate"],
            "unsupported_requirements": analysis["unsupported_requirements"],
            "fabricated_quotes": analysis["fabricated_quotes"],
            "copied_from_episodic": analysis["copied_from_episodic"],
            "forbidden_extracted": analysis["forbidden_extracted"],
        }
    else:
        record["derived"] = None
    return record


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str), encoding="utf-8")


def aggregate(records: list[dict], condition: str) -> dict:
    ok = [r for r in records if r["condition"] == condition and r["status"] == "ok"]
    failed = [r for r in records if r["condition"] == condition and r["status"] != "ok"]
    out: dict = {"condition": condition, "n_ok": len(ok), "n_failed": len(failed), "per_run": {}}
    for key in (
        "precision",
        "recall",
        "f1",
        "exact_quote_accuracy",
        "source_verification_rate",
        "unsupported_requirements",
        "fabricated_quotes",
        "copied_from_episodic",
    ):
        values = [r["derived"][key] for r in ok if r["derived"] is not None]
        if values:
            out[key] = {
                "mean": round(statistics.mean(values), 4),
                "pstdev": round(statistics.pstdev(values), 4),
                "min": min(values),
                "max": max(values),
                "values": values,
            }
        else:
            out[key] = {"mean": None, "pstdev": None, "min": None, "max": None, "values": []}
    out["forbidden_extracted"] = sorted(
        {fid for r in ok if r["derived"] for fid in r["derived"]["forbidden_extracted"]}
    )
    out["errors"] = [{"run_key": r["run_key"], "error": r["error"]} for r in failed]
    out["n_items"] = [r["analysis"]["n_items"] for r in ok if r["analysis"]]
    return out


def compare(baseline: dict, candidate: dict) -> dict:
    table = {}
    for key in (
        "precision",
        "recall",
        "f1",
        "exact_quote_accuracy",
        "unsupported_requirements",
        "fabricated_quotes",
    ):
        b = baseline[key]["mean"]
        c = candidate[key]["mean"]
        table[key] = {
            "baseline": b,
            "candidate": c,
            "difference": round(c - b, 4) if b is not None and c is not None else None,
        }
    return table


def diff_runs(baseline: dict | None, candidate: dict | None) -> dict:
    if not baseline or not candidate or baseline["status"] != "ok" or candidate["status"] != "ok":
        return {"available": False}
    b_items = baseline["analysis"]["per_item"]
    c_items = candidate["analysis"]["per_item"]

    def expected_ids(items):
        return {x["matched_expected"] for x in items if x["matched_expected"]}

    def forbidden_ids(items):
        return {x["forbidden"] for x in items if x["forbidden"]}

    b_req, c_req = expected_ids(b_items), expected_ids(c_items)
    b_for, c_for = forbidden_ids(b_items), forbidden_ids(c_items)
    return {
        "available": True,
        "expected_gained_in_candidate": sorted(c_req - b_req),
        "expected_lost_in_candidate": sorted(b_req - c_req),
        "forbidden_removed_in_candidate": sorted(b_for - c_for),
        "forbidden_added_in_candidate": sorted(c_for - b_for),
        "candidate_copied_from_episodic": [x for x in c_items if x["copied_from_episodic"]],
        "candidate_unsupported": [x for x in c_items if x["unsupported"]],
        "baseline_unsupported": [x for x in b_items if x["unsupported"]],
    }


def dry_run(args, examples_by_project: dict) -> int:
    expected, sources, source_list = load_golden(args.golden)
    sources_in = agent_sources(source_list)
    batches = agent1_extract.build_batches(sources_in)
    print(f"golden={args.golden} sources={len(source_list)} requirements={len(expected['requirements'])}")
    print(f"batches={len(batches)} chars_per_batch={[sum(len(p['content_text']) for p in b) for b in batches]}")
    for condition in args.conditions:
        version = PROMPT_FOR_CONDITION[condition]
        examples = examples_by_project[args.golden] if EPISODIC_FOR_CONDITION[condition] else None
        msgs = messages_for(version, batches[0], examples)
        user = msgs[1]["content"]
        has_block = "Prior PM decisions" in user
        print(
            f"condition {condition}: prompt={version} episodic={bool(examples)} "
            f"system_chars={len(msgs[0]['content'])} user_chars={len(user)} has_episodic_block={has_block}"
        )
    # Isolation assertion: examples exist only for known golden projects.
    assert set(examples_by_project) <= {"project-a", "project-b", "project-c"}, set(examples_by_project)
    print("dry-run OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default="project-a")
    ap.add_argument("--reps", type=int, default=2)
    ap.add_argument("--conditions", default="A,C,B")
    ap.add_argument("--max-attempts", type=int, default=settings.llm_max_attempts)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    args.conditions = [c.strip().upper() for c in args.conditions.split(",") if c.strip()]
    unknown = set(args.conditions) - set(PROMPT_FOR_CONDITION)
    if unknown:
        raise SystemExit(f"unknown conditions: {sorted(unknown)}")

    examples_by_project = json.loads((HERE / "episodic_examples.json").read_text(encoding="utf-8"))
    if args.dry_run:
        return dry_run(args, examples_by_project)

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    config = {
        "generated_at": iso_now(),
        "git_commit": git_commit(),
        "git_status_porcelain": git_status(),
        "model": settings.model_llm,
        "provider": settings.llm_provider,
        "base_url": settings.llm_base_url,
        "temperature": 0.0,
        "max_attempts": args.max_attempts,
        "max_output_tokens": settings.llm_max_output_tokens,
        "timeout_seconds": settings.llm_timeout_seconds,
        "client_max_retries": settings.llm_max_retries,
        "golden": args.golden,
        "repetitions": args.reps,
        "condition_order": args.conditions,
        "prompt_versions": PROMPT_FOR_CONDITION,
        "prompt_sha256": {
            v: sha256_file(PROMPTS_DIR / f"{v}.md") for v in sorted(set(PROMPT_FOR_CONDITION.values()))
        },
        "golden_sha256": {
            p.name: sha256_file(p)
            for p in sorted(GOLDEN_DIR.glob(f"{args.golden}-*"))
            if p.is_file()
        },
        "episodic_examples_sha256": sha256_text(
            json.dumps(examples_by_project, sort_keys=True, ensure_ascii=False)
        ),
        "episodic_provenance": {
            "project-a": "4 rejected items drawn from project-a's own forbidden/background content; "
            "none is an expected requirement, so the guidance cannot reveal the answer key."
        },
        "methodology_notes": [
            "Same code path as evals/agent1_real.py: build_batches -> structured_call -> dedupe -> verify.",
            "Only the system prompt file (v4 vs v5) and the optional episodic block differ.",
            "No LLM judge: recall/precision are deterministic quote-matching proxies (threshold 0.75).",
            "Only project-a is an Agent 1 extraction golden set; project-b/c target planning/scheduling.",
            "Condition C (v5, no examples) is a supplementary control for the prompt-text change.",
        ],
    }
    write_json(HERE / "config.json", config)

    records: list[dict] = []
    total = args.reps * len(args.conditions)
    step = 0
    for rep in range(1, args.reps + 1):
        order = args.conditions[rep % len(args.conditions):] + args.conditions[: rep % len(args.conditions)]
        for condition in order:
            step += 1
            examples = examples_by_project[args.golden] if EPISODIC_FOR_CONDITION[condition] else None
            print(
                f"[{step}/{total}] condition={condition} rep={rep} prompt={PROMPT_FOR_CONDITION[condition]} "
                f"episodic={bool(examples)}",
                flush=True,
            )
            record = run_once(
                condition=condition,
                repetition=rep,
                golden_name=args.golden,
                examples=examples,
                max_attempts=args.max_attempts,
            )
            write_json(RAW_DIR / f"{record['run_key']}.json", record)
            if record["status"] == "ok":
                d = record["derived"]
                print(
                    f"    ok P={d['precision']} R={d['recall']} F1={d['f1']} "
                    f"unsupported={d['unsupported_requirements']} forbidden={d['forbidden_extracted']} "
                    f"copied_from_episodic={d['copied_from_episodic']} "
                    f"tokens={record['usage']['input_tokens']}/{record['usage']['output_tokens']} "
                    f"{record['duration_seconds']}s",
                    flush=True,
                )
            else:
                print(f"    FAILED: {record['error']}", flush=True)
            records.append(record)

    aggregates = {c: aggregate(records, c) for c in args.conditions}
    comparison = {}
    if "A" in aggregates and "B" in aggregates:
        comparison["A_vs_B"] = compare(aggregates["A"], aggregates["B"])
    if "A" in aggregates and "C" in aggregates:
        comparison["A_vs_C_control"] = compare(aggregates["A"], aggregates["C"])
    if "C" in aggregates and "B" in aggregates:
        comparison["C_vs_B_episodic_effect"] = compare(aggregates["C"], aggregates["B"])

    a_rep1 = next((r for r in records if r["condition"] == "A" and r["repetition"] == 1), None)
    b_rep1 = next((r for r in records if r["condition"] == "B" and r["repetition"] == 1), None)
    diff = diff_runs(a_rep1, b_rep1)

    summary = {
        "config": config,
        "aggregates": aggregates,
        "comparison": comparison,
        "rep1_diff_A_vs_B": diff,
        "records": records,
    }
    write_json(HERE / "comparison.json", summary)

    n_expected = len(load_golden(args.golden)[0]["requirements"])
    lines = [
        "# M4 Agent 1 episodic memory evaluation — generated summary",
        "",
        f"- generated: {config['generated_at']}",
        f"- git: {config['git_commit']} (dirty={bool(config['git_status_porcelain'])})",
        f"- model: {config['model']} via {config['provider']}",
        f"- golden: {config['golden']} ({n_expected} requirements)",
        f"- repetitions: {args.reps}; order: {args.conditions}",
        "",
        "## Aggregate results (mean over successful repetitions)",
        "",
        "| Condition | Prompt | Episodic | n_ok | Precision | Recall | F1 | Exact Quote Acc | Unsupported | Fabricated |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for c in args.conditions:
        agg = aggregates[c]
        lines.append(
            f"| {c} | {PROMPT_FOR_CONDITION[c]} | {EPISODIC_FOR_CONDITION[c]} | {agg['n_ok']} | "
            f"{agg['precision']['mean']} | {agg['recall']['mean']} | {agg['f1']['mean']} | "
            f"{agg['exact_quote_accuracy']['mean']} | {agg['unsupported_requirements']['mean']} | "
            f"{agg['fabricated_quotes']['mean']} |"
        )
    lines += ["", "## A vs B", "", "| Metric | A (v4) | B (v5+episodic) | Difference |", "|---|---:|---:|---:|"]
    for key, row in comparison.get("A_vs_B", {}).items():
        lines.append(f"| {key} | {row['baseline']} | {row['candidate']} | {row['difference']} |")
    lines += ["", "## Control comparisons", ""]
    for name, rows in comparison.items():
        if name == "A_vs_B":
            continue
        lines.append(f"### {name}")
        lines.append("")
        lines.append("| Metric | Left | Right | Difference |")
        lines.append("|---|---:|---:|---:|")
        for key, row in rows.items():
            lines.append(f"| {key} | {row['baseline']} | {row['candidate']} | {row['difference']} |")
        lines.append("")
    (HERE / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print("\nwrote:", HERE / "comparison.json")
    print("wrote:", HERE / "summary.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
