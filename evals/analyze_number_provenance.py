"""Number-provenance report for the narration eval (2026-12-10).

For every graded narrative that carries its text, recompute the
policy record exactly as the eval did, find the numbers that match
no computed figure, and classify each one: derived (with the
derivation as its receipt) or invented (no derivation path). Writes
evals/results/number-provenance.md. Rows graded before narratives
were saved cannot be analysed and are counted as such - the report
never pretends otherwise.

Run: python evals/analyze_number_provenance.py
"""
from __future__ import annotations

import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))


def main() -> int:
    from agent.policy_engine.policy_engine import PolicyEngine
    from bridge import to_enriched
    from agent.evaluator.number_provenance import classify_strays
    from scorer import load_cases

    tmp = Path(tempfile.mkdtemp())
    engine = PolicyEngine(policy_path=ROOT / "policies" / "policy_v1.json",
                          audit_log_path=tmp / "audit.jsonl",
                          decision_output_path=tmp / "decisions.jsonl",
                          append_outputs=False)
    preds = {p["case_id"]: p for p in
             (json.loads(l) for l in open(ROOT / "evals" / "results" / "predictions-v5.jsonl"))}
    cases = {c["case_id"]: c for c in load_cases(ROOT / "evals" / "cases")}
    rows = [json.loads(l) for l in open(ROOT / "evals" / "results" / "llm-predictions.jsonl")]

    classes: Counter = Counter()
    detail = []
    analysable = 0
    for row in rows:
        narrative = row.get("narrative")
        if not narrative:
            continue
        analysable += 1
        case = cases[row["case_id"]]
        p = preds[row["case_id"]]
        pd = engine.evaluate_enriched_case(to_enriched(case))
        policy = {"decision": p["decision"], "confidence": pd.confidence,
                  "reasons": pd.reasons,
                  "required_next_actions": pd.required_next_actions,
                  "debug_signals": pd.debug_signals}
        strays = classify_strays(narrative, {"counterparties": p["counterparties"]},
                                 p["totals"], policy)
        for s in strays:
            classes[s["class"]] += s["count"]
            detail.append(f"- {row['case_id']}: **{s['value']:g}** x{s['count']} - "
                          f"{s['class']}: {s['derivation']}")
    total = sum(classes.values())
    lines = ["# Number provenance - narration eval",
             f"Graded rows: {len(rows)} · analysable (narrative saved): {analysable} · "
             f"stray numbers classified: {total}", ""]
    for klass, n in classes.most_common():
        lines.append(f"- {klass}: {n} ({(n / total * 100 if total else 0):.1f}% of strays)")
    lines += ["", "## Every stray, with its receipt", ""] + (detail or ["(none)"])
    out = ROOT / "evals" / "results" / "number-provenance.md"
    out.write_text("\n".join(lines) + "\n")
    print(f"analysable {analysable}/{len(rows)} rows; {total} stray numbers: "
          + ", ".join(f"{k}={v}" for k, v in classes.most_common()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
