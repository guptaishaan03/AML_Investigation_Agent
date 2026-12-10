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

from bridge import to_enriched  # noqa: E402
from scorer import load_cases, score_all  # noqa: E402

from agent.calibration.movement_floor import apply_movement_floor  # noqa: E402
from agent.explanations.explanation_check import apply_explanation_layer  # noqa: E402
from agent.findings.build_findings import build_counterparty_record, key_figures  # noqa: E402
from agent.policy_engine.policy_engine import PolicyEngine  # noqa: E402


def main() -> None:
    from agent.registry import pipeline_version, verify_drift

    drift = verify_drift()
    if drift:
        print("PIPELINE DRIFT — scores are not comparable to the manifest:")
        for d in drift:
            print(f"  ! {d}")
    print(f"pipeline         {pipeline_version()}")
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
            raw = decision.decision if not isinstance(decision, dict) else decision["decision"]
        except Exception as e:  # engine failure is a result too — record it, score as no-decision
            errors[case["case_id"]] = f"{type(e).__name__}: {e}"
            raw = None
        if raw is not None:
            floored, floor_rec = apply_movement_floor(case, raw)
            dec, expl = apply_explanation_layer(enriched.get("documents", []), floored)
        else:
            dec, expl, floor_rec = None, {}, {}
        alerted_ids = {t for a in case["alerts"] for t in a["alerted_txn_ids"]}
        records = build_counterparty_record(case["ledger"], alerted_ids)
        figures = key_figures(case["ledger"], alerted_ids)
        from agent.checklist.checklist_gate import run_checklist
        from agent.tools.behavior_signals import extract_behavior_signals
        from agent.tools.risk_signals import calculate_risk_signals
        try:
            risk_s = calculate_risk_signals(enriched)
        except Exception:
            risk_s = None
        try:
            beh_s = extract_behavior_signals(enriched)
        except Exception:
            beh_s = None
        reasons = None
        if raw is not None:
            reasons = (decision.get("reasons") if isinstance(decision, dict)
                       else getattr(decision, "reasons", None)) or ["policy decision recorded"]
        checklist = run_checklist(case, risk_signals=risk_s, behavior_signals=beh_s,
                                  decision=dec, decision_reasons=reasons,
                                  records=records, figures=figures)
        preds.append({"case_id": case["case_id"], "decision": dec,
                      "engine_decision": raw, "floor": floor_rec, "explanation": expl,
                      "counterparties": records, "totals": figures, "checklist": checklist})
    out_dir = ROOT / "evals" / "results"
    out_dir.mkdir(exist_ok=True)
    (out_dir / "predictions-v5.jsonl").write_text("\n".join(json.dumps(p) for p in preds) + "\n")
    # Chunk 5: every escalate-side final goes to the human review queue.
    from agent.review.review_queue import enqueue, list_pending

    qdb = out_dir / "review_queue.db"
    if qdb.exists():
        qdb.unlink()
    for p in preds:
        enqueue(p["case_id"], p["decision"], {"engine": p.get("engine_decision"),
                                              "floor": p.get("floor"), "explanation": p.get("explanation")},
                db_path=qdb)
    pending = list_pending(db_path=qdb)
    sar_q = sum(1 for s in pending if s["decision"] == "SAR_REVIEW_L2")
    print(f"review queue     {len(pending)} cases routed to the review queue ({sar_q} already SAR-tier, "
          f"{len(pending) - sar_q} ESCALATE_L2 awaiting the automated reviewer's SAR call)")
    cl_pass = sum(1 for p in preds if p["checklist"]["pass"])
    print(f"checklist gate   {cl_pass}/{len(preds)} runs pass (justification item N-A until the LLM phase)")
    s = score_all(cases, preds)
    print(f"cases            {s['n_cases']}")
    print(f"engine errors    {len(errors)}")
    for k, v in errors.items():
        print(f"  {k}: {v}")
    print(f"gate pass rate   {s['gate_pass_rate']:.2%}")
    print(f"right-call rate  {s['right_call_rate']:.2%}")
    print(f"record-pass rate {s['record_pass_rate']:.2%}  (record from agent/findings substrate, Chunk 4)")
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
