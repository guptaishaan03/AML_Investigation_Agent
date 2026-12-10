"""Detection eval: what the system finds when nobody hands it alerts.

Two measurements per case, ledger + customer profile only:
1. Detection recall - did a detector fire the planted scenario?
2. End-to-end - detected alerts replace the bench alerts and the
   full stack (bridge -> policy -> calibration -> explanation ->
   automated reviewer) decides; the decision is compared with the
   bench label. A case with no detection closes by default: that is
   the honest cost of a miss, priced by the asymmetric scorer.

Run: python evals/run_detection_eval.py
"""
from __future__ import annotations

import json
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))

from bridge import to_enriched  # noqa: E402
from agent.calibration.movement_floor import apply_movement_floor  # noqa: E402
from agent.detection.detector import detect  # noqa: E402
from agent.explanations.explanation_check import apply_explanation_layer  # noqa: E402
from agent.findings.build_findings import build_counterparty_record, key_figures  # noqa: E402
from agent.policy_engine.policy_engine import PolicyEngine  # noqa: E402
from agent.reviewer.auto_reviewer import review  # noqa: E402


def main() -> None:
    cases = [json.loads(p.read_text()) for p in sorted((ROOT / "evals" / "cases").glob("*.json"))]
    tmp = Path(tempfile.mkdtemp())
    engine = PolicyEngine(policy_path=ROOT / "policies" / "policy_v1.json",
                          audit_log_path=tmp / "audit.jsonl",
                          decision_output_path=tmp / "decisions.jsonl",
                          append_outputs=False)
    recall = defaultdict(lambda: {"n": 0, "hit": 0})
    benign_fires = 0
    e2e_right = 0
    e2e_rows = []
    for case in cases:
        planted = {a["scenario"] for a in case["alerts"]}
        found_alerts = detect(case)
        found = {a["scenario"] for a in found_alerts}
        for s in planted:
            recall[s]["n"] += 1
            recall[s]["hit"] += int(s in found)
        expected = case["expected"]["decision"]
        if expected == "CLOSE_NO_ACTION" and found_alerts:
            benign_fires += 1
        work = dict(case)
        work["alerts"] = found_alerts
        if not found_alerts:
            final = "CLOSE_NO_ACTION"
        else:
            enriched = to_enriched(work)
            dec_obj = engine.evaluate_enriched_case(enriched)
            raw = dec_obj.decision if not isinstance(dec_obj, dict) else dec_obj["decision"]
            floored, _ = apply_movement_floor(work, raw)
            final, _ = apply_explanation_layer(enriched.get("documents", []), floored)
            if final in ("ESCALATE_L2", "L1_REVIEW", "SAR_REVIEW_L2"):
                aids = {t for a in found_alerts for t in a["alerted_txn_ids"]}
                v = review(work, final, build_counterparty_record(work["ledger"], aids),
                           key_figures(work["ledger"], aids))
                final = v["final_decision"]
        ok = final == expected
        e2e_right += ok
        e2e_rows.append({"case_id": case["case_id"], "expected": expected,
                         "e2e_decision": final, "ok": ok,
                         "planted": sorted(planted), "found": sorted(found)})
    # Alert-quality instrument (Ewaschuk's rule: an alert class is
    # judged by its disposition rate, and chronically non-actionable
    # classes get deleted, not tuned forever): for each scenario,
    # when it fired, how did the case end?
    from collections import Counter
    fired_rows = {}
    for row in e2e_rows:
        for s in row["found"]:
            fired_rows.setdefault(s, Counter())[row["e2e_decision"]] += 1
    print("detector yield (final decision when the scenario fired):")
    for s in sorted(fired_rows):
        c = fired_rows[s]
        n = sum(c.values())
        esc = sum(v for k, v in c.items() if k != "CLOSE_NO_ACTION")
        print(f"  {s:28s} fired {n:3d}  escalate-side {esc:3d} ({esc / n * 100:.0f}%)  closed {c.get('CLOSE_NO_ACTION', 0)}")
    print("detection recall by scenario:")
    for s in sorted(recall):
        r = recall[s]
        print(f"  {s:28s} {r['hit']}/{r['n']}")
    tot_n = sum(r["n"] for r in recall.values())
    tot_h = sum(r["hit"] for r in recall.values())
    print(f"  {'TOTAL':28s} {tot_h}/{tot_n} = {tot_h / tot_n * 100:.1f}%")
    benign_n = sum(1 for c in cases if c["expected"]["decision"] == "CLOSE_NO_ACTION")
    print(f"benign cases with any detection: {benign_fires}/{benign_n} "
          f"(lookalikes are supposed to fire - investigation clears them)")
    print(f"end-to-end right-call (detected alerts only): {e2e_right}/{len(cases)} "
          f"= {e2e_right / len(cases) * 100:.1f}%  (alert-fed bench: 99.3%)")
    out = ROOT / "evals" / "results" / "detection-report.json"
    out.write_text(json.dumps({"recall": {k: dict(v) for k, v in recall.items()},
                               "benign_fires": benign_fires, "benign_n": benign_n,
                               "e2e_right": e2e_right, "n": len(cases),
                               "per_case": e2e_rows}, indent=1))
    print(f"wrote {out}")
    # Keep the one canonical scorecard current: replace its detection
    # block in place (never a parallel key - the number lives once).
    sc_path = ROOT / "evals" / "results" / "scorecard-summary.json"
    if sc_path.exists():
        sc = json.loads(sc_path.read_text())
        sc["detection"] = {
            "scenario_recall_pct": round(tot_h / tot_n * 100, 1),
            "end_to_end_right_call_pct": round(e2e_right / len(cases) * 100, 1),
            "note": "Detection-fed end-to-end (detector -> pipeline -> reviewer) "
                    "vs 99.3% alert-fed; see docs/DETECTION.md."}
        sc_path.write_text(json.dumps(sc, indent=1))


if __name__ == "__main__":
    main()
