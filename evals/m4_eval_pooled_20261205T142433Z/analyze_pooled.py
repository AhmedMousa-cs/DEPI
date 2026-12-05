"""Pooled post-hoc analysis for the M4 Agent-1 episodic evaluation.

Pools the two batches that used the IDENTICAL configuration (same harness, same model,
same golden set, same episodic_examples.json):

  batch 1: evals/m4_eval_20261205T140121Z/raw   (2 reps)
  batch 2: evals/m4_eval_20261205T141308Z/raw   (6 reps attempted; 8 runs blocked by TPD)

It never re-runs the model and never rewrites raw outputs. It writes analysis.json /
analysis.md next to this file.

Diagnostics only:
  * unsupported-quote breakdown: elided / paraphrase / fabricated
  * quote-independent text-similarity coverage
  * bootstrap 95% CIs
"""
from __future__ import annotations

import glob
import hashlib
import json
import random
import re
import statistics
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (ROOT, ROOT / "backend"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from evals.metrics import similarity  # noqa: E402

RAW_DIRS = {
    "batch1": ROOT / "evals" / "m4_eval_20261205T140121Z" / "raw",
    "batch2": ROOT / "evals" / "m4_eval_20261205T141308Z" / "raw",
}
GOLDEN = ROOT / "evals" / "golden" / "project-a-expected.json"
TEXT_MATCH_THRESHOLD = 0.6
BOOTSTRAP_N = 10000

CONDITION_LABEL = {
    "A": "v4, no episodic (baseline)",
    "B": "v5, episodic (verbatim examples)",
    "C": "v5, no episodic (prompt-text control)",
}
METRICS = [
    "precision",
    "recall",
    "f1",
    "exact_quote_accuracy",
    "unsupported_requirements",
    "fabricated_quotes",
    "copied_from_episodic",
]


def stable_seed(*parts: str) -> int:
    return zlib.crc32("|".join(parts).encode("utf-8"))


def load_runs() -> list[dict]:
    runs = []
    for batch, directory in RAW_DIRS.items():
        for path in sorted(glob.glob(str(directory / "*.json"))):
            with open(path, encoding="utf-8") as fh:
                run = json.load(fh)
            run["_batch"] = batch
            run["_file"] = Path(path).name
            runs.append(run)
    return runs


def output_hash(run: dict) -> str:
    payload = json.dumps(run.get("items", []), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


_PREFIX = re.compile(r"^[A-Za-z][A-Za-z ]{0,30}:\s")


def classify_unsupported(item: dict) -> dict:
    """Return independent flags for WHY a quote failed verbatim verification.

    A quote can be both elided and prefixed (e.g. 'Patient: ... book appointments').
    `fabricated` means none of the recognizable formatting causes apply AND the quote is
    not even close to any source (similarity < 0.5).
    """
    quote = item["exact_quote"]
    elided = "..." in quote or "\u2026" in quote
    prefixed = bool(_PREFIX.match(quote))
    paraphrase = item["best_source_similarity"] >= 0.5
    return {
        "elided": elided,
        "prefixed": prefixed,
        "paraphrase": paraphrase,
        "fabricated": not (elided or prefixed or paraphrase),
    }


def text_matches(item: dict, expected_reqs: list[dict]) -> tuple[str | None, float]:
    best_id, best = None, 0.0
    for e in expected_reqs:
        s = similarity(item["text"], e["text"])
        if s > best:
            best_id, best = e["id"], s
    return (best_id if best >= TEXT_MATCH_THRESHOLD else None), round(best, 3)


def bootstrap_ci(values: list[float], seed: int) -> tuple[float, float]:
    if len(values) < 2:
        return (float("nan"), float("nan"))
    rng = random.Random(seed)
    means = []
    n = len(values)
    for _ in range(BOOTSTRAP_N):
        means.append(sum(rng.choice(values) for _ in range(n)) / n)
    means.sort()
    return (
        round(means[int(0.025 * BOOTSTRAP_N)], 4),
        round(means[int(0.975 * BOOTSTRAP_N) - 1], 4),
    )


def bootstrap_diff_ci(a: list[float], b: list[float], seed: int) -> tuple[float, float]:
    if len(a) < 2 or len(b) < 2:
        return (float("nan"), float("nan"))
    rng = random.Random(seed)
    diffs = []
    for _ in range(BOOTSTRAP_N):
        ma = sum(rng.choice(a) for _ in range(len(a))) / len(a)
        mb = sum(rng.choice(b) for _ in range(len(b))) / len(b)
        diffs.append(mb - ma)
    diffs.sort()
    return (
        round(diffs[int(0.025 * BOOTSTRAP_N)], 4),
        round(diffs[int(0.975 * BOOTSTRAP_N) - 1], 4),
    )


def enrich(run: dict, expected_reqs: list[dict]) -> dict:
    analysis = run.get("analysis") or {}
    per_item = analysis.get("per_item", [])
    kinds = {"elided": 0, "prefixed": 0, "paraphrase": 0, "fabricated": 0}
    text_ids: set[str] = set()
    for item in per_item:
        if item["unsupported"]:
            for key, hit in classify_unsupported(item).items():
                kinds[key] += int(hit)
        eid, best = text_matches(item, expected_reqs)
        item["text_best_expected"] = eid
        item["text_best_similarity"] = best
        if eid:
            text_ids.add(eid)
    matched_ids = sorted({i["matched_expected"] for i in per_item if i["matched_expected"]})
    extra_ids = sorted(
        {i["matched_acceptable_extra"] for i in per_item if i["matched_acceptable_extra"]}
    )
    run["diagnostics"] = {
        "unsupported_kinds": kinds,
        "text_matched_expected_ids": sorted(text_ids),
        "text_recall": round(len(text_ids) / len(expected_reqs), 4),
        "text_precision": round(
            sum(1 for i in per_item if i.get("text_best_expected")) / len(per_item), 4
        )
        if per_item
        else 0.0,
        "distinct_expected": matched_ids,
        "distinct_extras": extra_ids,
        # Duplicate-penalised precision: a repeated extraction of the same expected item
        # does not earn a second "correct". The official precision does count it twice.
        "adjusted_precision": round(
            (len(matched_ids) + len(extra_ids)) / len(per_item), 4
        )
        if per_item
        else 0.0,
        "output_hash": output_hash(run),
    }
    return run


def aggregate(runs: list[dict], condition: str) -> dict:
    group = [r for r in runs if r["condition"] == condition and r["status"] == "ok"]
    failed = [r for r in runs if r["condition"] == condition and r["status"] != "ok"]
    out: dict = {
        "condition": condition,
        "label": CONDITION_LABEL[condition],
        "n_ok": len(group),
        "n_failed": len(failed),
        "distinct_outputs": len({r["diagnostics"]["output_hash"] for r in group}),
        "per_run": {},
        "metrics": {},
        "failures": [
            {"batch": r["_batch"], "file": r["_file"], "error": r["error"]} for r in failed
        ],
    }
    for r in group:
        out["per_run"][f"{r['_batch']}:{r['run_key']}"] = {
            "n_items": r["analysis"]["n_items"],
            "output_hash": r["diagnostics"]["output_hash"],
            **{k: r["derived"][k] for k in METRICS},
            "unsupported_kinds": r["diagnostics"]["unsupported_kinds"],
            "text_recall": r["diagnostics"]["text_recall"],
            "text_precision": r["diagnostics"]["text_precision"],
            "adjusted_precision": r["diagnostics"]["adjusted_precision"],
            "distinct_expected": len(r["diagnostics"]["distinct_expected"]),
            "duplicate_items": r["metrics"]["details"]["duplicate_items"],
            "forbidden_extracted": r["derived"]["forbidden_extracted"],
        }
    for metric in METRICS:
        values = [r["derived"][metric] for r in group]
        if not values:
            out["metrics"][metric] = None
            continue
        out["metrics"][metric] = {
            "mean": round(statistics.mean(values), 4),
            "stdev": round(statistics.pstdev(values), 4),
            "min": min(values),
            "max": max(values),
            "values": values,
            "ci95": bootstrap_ci(values, stable_seed(condition, metric)),
        }
    for key in ("text_recall", "text_precision", "adjusted_precision"):
        values = [r["diagnostics"][key] for r in group]
        out["metrics"][key] = (
            {
                "mean": round(statistics.mean(values), 4),
                "stdev": round(statistics.pstdev(values), 4),
                "min": min(values),
                "max": max(values),
                "values": values,
                "ci95": bootstrap_ci(values, stable_seed(condition, key)),
            }
            if values
            else None
        )
    kinds = {"elided": 0, "prefixed": 0, "paraphrase": 0, "fabricated": 0}
    for r in group:
        for k, v in r["diagnostics"]["unsupported_kinds"].items():
            kinds[k] += v
    out["unsupported_kinds_total"] = kinds
    out["n_items_values"] = [r["analysis"]["n_items"] for r in group]
    out["forbidden_union"] = sorted(
        {fid for r in group for fid in r["derived"]["forbidden_extracted"]}
    )
    out["copied_union"] = sum(r["derived"]["copied_from_episodic"] for r in group)
    return out


def main() -> int:
    runs = load_runs()
    ok_runs = [r for r in runs if r["status"] == "ok"]
    if not ok_runs:
        raise SystemExit("no successful runs to analyse")
    expected = json.loads(GOLDEN.read_text(encoding="utf-8"))
    expected_reqs = expected["requirements"]
    runs = [enrich(r, expected_reqs) for r in runs]

    conditions = sorted({r["condition"] for r in runs})
    aggregates = {c: aggregate(runs, c) for c in conditions}

    comparisons = {}
    for left, right in (("A", "B"), ("A", "C"), ("C", "B")):
        if left not in aggregates or right not in aggregates:
            continue
        row = {}
        for metric in METRICS:
            a = aggregates[left]["metrics"][metric]["values"]
            b = aggregates[right]["metrics"][metric]["values"]
            if not a or not b:
                continue
            row[metric] = {
                "left_mean": round(statistics.mean(a), 4),
                "right_mean": round(statistics.mean(b), 4),
                "difference": round(statistics.mean(b) - statistics.mean(a), 4),
                "difference_ci95": bootstrap_diff_ci(
                    a, b, stable_seed(left, right, metric)
                ),
            }
        a = aggregates[left]["metrics"]["adjusted_precision"]["values"]
        b = aggregates[right]["metrics"]["adjusted_precision"]["values"]
        if a and b:
            row["adjusted_precision"] = {
                "left_mean": round(statistics.mean(a), 4),
                "right_mean": round(statistics.mean(b), 4),
                "difference": round(statistics.mean(b) - statistics.mean(a), 4),
                "difference_ci95": bootstrap_diff_ci(
                    a, b, stable_seed(left, right, "adjusted_precision")
                ),
            }
        comparisons[f"{left}_vs_{right}"] = row

    result = {
        "source_batches": {k: str(v) for k, v in RAW_DIRS.items()},
        "total_run_files": len(runs),
        "successful_runs": len(ok_runs),
        "failed_runs": len(runs) - len(ok_runs),
        "conditions": conditions,
        "aggregates": aggregates,
        "comparisons": comparisons,
        "diagnostic_note": (
            "text_recall/text_precision compare extracted requirement TEXT to golden TEXT "
            "(similarity >= 0.6). Diagnostic only; the official metric is quote matching in "
            "evals/metrics.py."
        ),
    }
    (HERE / "analysis.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    lines = ["# M4 Agent-1 episodic evaluation — pooled diagnostics", ""]
    lines.append(f"- raw run files: {len(runs)} ({len(ok_runs)} ok, {len(runs)-len(ok_runs)} failed)")
    lines.append(f"- batches pooled: {', '.join(f'{k}={v}' for k, v in RAW_DIRS.items())}")
    lines.append(
        "- unsupported quote kinds (flags are not mutually exclusive): `elided` = contains an "
        "ellipsis; `prefixed` = starts with a speaker label like 'Patient:'; `paraphrase` = "
        "similarity >= 0.5 to a source; `fabricated` = none of the above and no close match."
    )
    lines.append("")
    lines.append("## Per-condition summary")
    lines.append("")
    lines.append(
        "| Condition | n ok | Distinct outputs | Items (min-max) | Precision | Recall | F1 | Quote Acc | Unsupported | Elided | Prefixed | Paraphrase | Fabricated |"
    )
    lines.append("|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for c in conditions:
        a = aggregates[c]
        k = a["unsupported_kinds_total"]
        m = a["metrics"]
        items = a["n_items_values"]
        lines.append(
            f"| {c} ({a['label']}) | {a['n_ok']} | {a['distinct_outputs']} | "
            f"{min(items)}-{max(items)} | {m['precision']['mean']} | {m['recall']['mean']} | "
            f"{m['f1']['mean']} | {m['exact_quote_accuracy']['mean']} | "
            f"{m['unsupported_requirements']['mean']} | {k['elided']} | {k['prefixed']} | "
            f"{k['paraphrase']} | {k['fabricated']} |"
        )
    lines.append("")
    lines.append("## 95% bootstrap CIs")
    lines.append("")
    lines.append("| Condition | Metric | Mean | stdev | 95% CI | min-max |")
    lines.append("|---|---|---:|---:|---|---|")
    for c in conditions:
        for metric in ("precision", "f1", "exact_quote_accuracy"):
            m = aggregates[c]["metrics"][metric]
            lines.append(
                f"| {c} | {metric} | {m['mean']} | {m['stdev']} | "
                f"[{m['ci95'][0]}, {m['ci95'][1]}] | {m['min']}-{m['max']} |"
            )
    lines.append("")
    lines.append("## Pairwise difference (right - left) with 95% CI")
    lines.append("")
    for name, rows in comparisons.items():
        lines.append(f"### {name}")
        lines.append("")
        lines.append("| Metric | Left | Right | Difference | 95% CI |")
        lines.append("|---|---:|---:|---:|---|")
        for metric, row in rows.items():
            lines.append(
                f"| {metric} | {row['left_mean']} | {row['right_mean']} | "
                f"{row['difference']} | [{row['difference_ci95'][0]}, {row['difference_ci95'][1]}] |"
            )
        lines.append("")
    lines.append("## Quote-independent text diagnostic")
    lines.append("")
    lines.append("| Condition | Text recall | Text precision |")
    lines.append("|---|---:|---:|")
    for c in conditions:
        lines.append(
            f"| {c} | {aggregates[c]['metrics']['text_recall']['mean']} | "
            f"{aggregates[c]['metrics']['text_precision']['mean']} |"
        )
    lines.append("")
    lines.append("## Duplicate-adjusted precision (diagnostic)")
    lines.append("")
    lines.append(
        "The official precision counts a duplicate extraction of the same expected item as "
        "another correct item. Adjusted precision counts each expected/extra item at most once."
    )
    lines.append("")
    lines.append("| Condition | Official precision | Adjusted precision | Delta | Runs with duplicates |")
    lines.append("|---|---:|---:|---:|---:|")
    for c in conditions:
        a = aggregates[c]
        dup_runs = sum(1 for v in a["per_run"].values() if v["duplicate_items"])
        off = a["metrics"]["precision"]["mean"]
        adj = a["metrics"]["adjusted_precision"]["mean"]
        lines.append(
            f"| {c} | {off} | {adj} | {round(off - adj, 4)} | {dup_runs}/{a['n_ok']} |"
        )
    lines.append("")
    lines.append("## Failure modes")
    lines.append("")
    for c in conditions:
        a = aggregates[c]
        lines.append(
            f"- **{c}**: forbidden union = {a['forbidden_union']}; "
            f"copied-from-episodic total = {a['copied_union']}; "
            f"failed runs = {a['n_failed']}"
        )
    lines.append("")
    lines.append("## Per-run detail")
    lines.append("")
    for c in conditions:
        lines.append(f"### {c}")
        lines.append("")
        lines.append(
            "| run | n | precision | adj. precision | dups | recall | f1 | unsupported | elided | prefixed | paraphrase | fabricated |"
        )
        lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
        for key, v in aggregates[c]["per_run"].items():
            k = v["unsupported_kinds"]
            lines.append(
                f"| {key} | {v['n_items']} | {v['precision']} | {v['adjusted_precision']} | "
                f"{v['duplicate_items']} | {v['recall']} | {v['f1']} | "
                f"{v['unsupported_requirements']} | {k['elided']} | {k['prefixed']} | "
                f"{k['paraphrase']} | {k['fabricated']} |"
            )
        lines.append("")
    (HERE / "analysis.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {HERE / 'analysis.json'}")
    print(f"wrote {HERE / 'analysis.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
