"""Post-hoc analysis over the raw M4 evaluation outputs.

Reads raw/*.json produced by run_eval.py and writes analysis.json + analysis.md.
It NEVER re-runs the model and never changes the primary metric definition used by
run_eval.py. It only adds diagnostics:

  * which "unsupported" quotes are elided ("..."), paraphrased, or truly fabricated
  * a quote-independent, text-similarity view of requirement coverage (clearly
    labelled diagnostic, NOT the official quote-matching metric)
  * mean / stdev / min / max and a bootstrap 95% CI per condition
  * a bootstrap CI for the A->B difference

Run:  python /repo/evals/<dir>/analyze_results.py
"""
from __future__ import annotations

import glob
import json
import random
import statistics
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
import sys

for _p in (ROOT, ROOT / "backend"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from evals.metrics import similarity  # noqa: E402

RAW = HERE / "raw"
GOLDEN = ROOT / "evals" / "golden" / "project-a-expected.json"
TEXT_MATCH_THRESHOLD = 0.6
BOOTSTRAP_N = 10000

CONDITION_LABEL = {
    "A": "v4, no episodic",
    "B": "v5, episodic",
    "C": "v5, no episodic (control)",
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
    for path in sorted(glob.glob(str(RAW / "*.json"))):
        with open(path, encoding="utf-8") as fh:
            runs.append(json.load(fh))
    return runs


def classify_unsupported(item: dict) -> str:
    quote = item["exact_quote"]
    if "..." in quote or "\u2026" in quote:
        return "elided"
    if item["best_source_similarity"] >= 0.5:
        return "paraphrase"
    return "fabricated"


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
    lo = means[int(0.025 * BOOTSTRAP_N)]
    hi = means[int(0.975 * BOOTSTRAP_N) - 1]
    return (round(lo, 4), round(hi, 4))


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
    lo = diffs[int(0.025 * BOOTSTRAP_N)]
    hi = diffs[int(0.975 * BOOTSTRAP_N) - 1]
    return (round(lo, 4), round(hi, 4))


def enrich(run: dict, expected_reqs: list[dict]) -> dict:
    analysis = run.get("analysis") or {}
    per_item = analysis.get("per_item", [])
    kinds = {"elided": 0, "paraphrase": 0, "fabricated": 0}
    text_matched_ids: set[str] = set()
    for item in per_item:
        if item["unsupported"]:
            kinds[classify_unsupported(item)] += 1
        eid, best = text_matches(item, expected_reqs)
        item["text_best_expected"] = eid
        item["text_best_similarity"] = best
        if eid:
            text_matched_ids.add(eid)
    run["diagnostics"] = {
        "unsupported_kinds": kinds,
        "text_matched_expected_ids": sorted(text_matched_ids),
        "text_recall": round(len(text_matched_ids) / len(expected_reqs), 4),
        "text_precision": round(
            sum(1 for i in per_item if i.get("text_best_expected")) / len(per_item), 4
        )
        if per_item
        else 0.0,
    }
    return run


def aggregate(runs: list[dict], condition: str) -> dict:
    group = [r for r in runs if r["condition"] == condition and r["status"] == "ok"]
    out: dict = {
        "condition": condition,
        "label": CONDITION_LABEL[condition],
        "n": len(group),
        "per_run": {},
        "metrics": {},
    }
    for r in group:
        out["per_run"][r["run_key"]] = {
            "n_items": r["analysis"]["n_items"],
            **{k: r["derived"][k] for k in METRICS},
            "unsupported_kinds": r["diagnostics"]["unsupported_kinds"],
            "text_recall": r["diagnostics"]["text_recall"],
            "text_precision": r["diagnostics"]["text_precision"],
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
            "ci95": bootstrap_ci(values, seed=stable_seed(condition, metric)),
        }
    for key in ("text_recall", "text_precision"):
        values = [r["diagnostics"][key] for r in group]
        out["metrics"][key] = {
            "mean": round(statistics.mean(values), 4),
            "stdev": round(statistics.pstdev(values), 4),
            "min": min(values),
            "max": max(values),
            "values": values,
            "ci95": bootstrap_ci(values, seed=stable_seed(condition, key)),
        } if values else None
    kinds = {"elided": 0, "paraphrase": 0, "fabricated": 0}
    for r in group:
        for k, v in r["diagnostics"]["unsupported_kinds"].items():
            kinds[k] += v
    out["unsupported_kinds_total"] = kinds
    out["n_items_values"] = [r["analysis"]["n_items"] for r in group]
    return out


def main() -> int:
    runs = load_runs()
    if not runs:
        raise SystemExit(f"no raw runs in {RAW}")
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
                    a, b, seed=stable_seed(left, right, metric)
                ),
            }
        comparisons[f"{left}_vs_{right}"] = row

    result = {
        "runs": len(runs),
        "conditions": conditions,
        "aggregates": aggregates,
        "comparisons": comparisons,
        "diagnostic_note": (
            "text_recall/text_precision compare the extracted requirement TEXT to the golden "
            "requirement TEXT (similarity >= 0.6). This is a diagnostic, not the official metric; "
            "the official metric is quote-matching in evals/metrics.py."
        ),
    }
    (HERE / "analysis.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    lines = ["# M4 post-hoc diagnostics", ""]
    lines.append(f"- runs analysed: {len(runs)}")
    lines.append(
        "- unsupported quote kinds: `elided` = contains an ellipsis; `paraphrase` = "
        "similarity >= 0.5 to a source; `fabricated` = no close source match."
    )
    lines.append("")
    lines.append("## Per-condition summary")
    lines.append("")
    lines.append(
        "| Condition | n | Items (min-max) | Precision | Recall | F1 | Quote Acc | Unsupported | Elided | Paraphrase | Fabricated |"
    )
    lines.append("|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for c in conditions:
        a = aggregates[c]
        k = a["unsupported_kinds_total"]
        m = a["metrics"]
        items = a["n_items_values"]
        lines.append(
            f"| {c} ({a['label']}) | {a['n']} | {min(items)}-{max(items)} | "
            f"{m['precision']['mean']} | {m['recall']['mean']} | {m['f1']['mean']} | "
            f"{m['exact_quote_accuracy']['mean']} | {m['unsupported_requirements']['mean']} | "
            f"{k['elided']} | {k['paraphrase']} | {k['fabricated']} |"
        )
    lines.append("")
    lines.append("## Precision with 95% bootstrap CI (mean of repetitions)")
    lines.append("")
    lines.append("| Condition | Precision mean | stdev | 95% CI | min-max |")
    lines.append("|---|---:|---:|---|---|")
    for c in conditions:
        p = aggregates[c]["metrics"]["precision"]
        lines.append(
            f"| {c} | {p['mean']} | {p['stdev']} | [{p['ci95'][0]}, {p['ci95'][1]}] | "
            f"{p['min']}-{p['max']} |"
        )
    lines.append("")
    lines.append("## A vs B difference with 95% bootstrap CI (B - A)")
    lines.append("")
    lines.append("| Metric | A mean | B mean | Difference | 95% CI |")
    lines.append("|---|---:|---:|---:|---|")
    for metric, row in comparisons.get("A_vs_B", {}).items():
        lines.append(
            f"| {metric} | {row['left_mean']} | {row['right_mean']} | {row['difference']} | "
            f"[{row['difference_ci95'][0]}, {row['difference_ci95'][1]}] |"
        )
    lines.append("")
    lines.append("## Quote-independent text diagnostic")
    lines.append("")
    lines.append("| Condition | Text recall | Text precision |")
    lines.append("|---|---:|---:|")
    for c in conditions:
        tr = aggregates[c]["metrics"]["text_recall"]
        tp = aggregates[c]["metrics"]["text_precision"]
        lines.append(f"| {c} | {tr['mean']} | {tp['mean']} |")
    lines.append("")
    lines.append("## Per-run precision (shows the spread)")
    lines.append("")
    for c in conditions:
        vals = ", ".join(
            f"{k}={v['precision']:.4f}" for k, v in aggregates[c]["per_run"].items()
        )
        lines.append(f"- **{c}**: {vals}")
    (HERE / "analysis.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {HERE / 'analysis.json'}")
    print(f"wrote {HERE / 'analysis.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
