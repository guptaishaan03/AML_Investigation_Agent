"""Run the real policy engine over every eval case and score it (Gate/Call/Record).

The policy engine decides; it does not produce a counterparty record, so the
submission's counterparties are empty by design — the Record score therefore
measures the findings-substrate gap (improvement Chunk 4), not a scorer bug.

Run from repo root:  PYTHONPATH=. python evals/run_eval.py
Writes evals/results/predictions-v1.jsonl and prints the scorecard.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))

from bridge import system_totals, to_enriched  # noqa: E402
from scorer import load_cases, score_all  # noqa: E402

from agent.policy_engine.policy_engine import PolicyEngine  # noqa: E402


def main() -> None:
    cases = load_cases(ROOT / "evals" / "cases")
    tmp = Path(tempfile.mkdtemp())
    engine = PolicyEngine(policy_path=ROOT / "policies" / "policy_v1.json",
                          audit_log_path=tmp / "audit.jsonl",
                          decision_output_path=tmp / "decisions.jsonl",
                          append_outputs=False)
    preds, errors = [], {}
    for case in cases:
        enriched = to_enriched(case)
        try:
            decision = engine.evaluate_enriched_case(enriched)
            dec = decision.decision if not isinstance(decision, dict) else decision["decision"]
        except Exception as e:  # engine failure is a result too — record it, score as no-decision
            errors[case["case_id"]] = f"{type(e).__name__}: {e}"
            dec = None
        preds.append({"case_id": case["case_id"], "decision": dec,
                      "counterparties": [], "totals": system_totals(case)})
    out_dir = ROOT / "evals" / "results"
    out_dir.mkdir(exist_ok=True)
    (out_dir / "predictions-v1.jsonl").write_text("\n".join(json.dumps(p) for p in preds) + "\n")
    s = score_all(cases, preds)
    print(f"cases            {s['n_cases']}")
    print(f"engine errors    {len(errors)}")
    for k, v in errors.items():
        print(f"  {k}: {v}")
    print(f"gate pass rate   {s['gate_pass_rate']:.2%}")
    print(f"right-call rate  {s['right_call_rate']:.2%}")
    print(f"record-pass rate {s['record_pass_rate']:.2%}  (counterparty record not produced by policy engine — Chunk 4 gap)")
    print(f"mean call score  {s['mean_call_score']:+.3f}  (asymmetric: missed -1, over -0.25)")
    print(f"missed esc.      {s['missed_escalations']}   over esc. {s['over_escalations']}")
    print(f"specificity      {s['specificity_on_benign']:.2%} on benign cases (gate >= 90%: {s['specificity_gate_ok']})")
    by_tier = {}
    for case, r in zip(cases, s["per_case"]):
        by_tier.setdefault(case["strength_tier"], []).append(r)
    for tier, rs in sorted(by_tier.items()):
        print(f"  tier {tier:10s} n={len(rs):2d}  right-call {sum(x['call'] == 'correct' for x in rs) / len(rs):.2%}  missed {sum(x['call'] == 'missed_escalation' for x in rs)}  over {sum(x['call'] == 'over_escalation' for x in rs)}")


if __name__ == "__main__":
    main()
