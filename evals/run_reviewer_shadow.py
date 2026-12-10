"""Shadow-run a candidate reviewer against the production reviewer.

Meta's rollout discipline (shadow, then reconcile) and DMLS Ch. 9
(test in production) applied to reviewer changes: the candidate runs
over the same routed bench cases, records NOTHING, and this tool
reconciles the two verdict sets - where they agree, where they
diverge, and for each divergence whether the candidate's call is
closer to the expected disposition or further from it. A change is
promoted only after its divergence table has been read by a human.

Usage: python evals/run_reviewer_shadow.py <variant_module.py>
(The variant is a copy of auto_reviewer.py with the change applied.)
"""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: run_reviewer_shadow.py <variant_module.py>")
    prod = _load("reviewer_prod", ROOT / "agent" / "reviewer" / "auto_reviewer.py")
    cand = _load("reviewer_cand", Path(sys.argv[1]))
    from agent.findings.build_findings import build_counterparty_record, dedup, key_figures
    preds = {}
    for line in (ROOT / "evals" / "results" / "predictions-v5.jsonl").read_text().splitlines():
        if line.strip():
            p = json.loads(line)
            preds[p["case_id"]] = p
    agree = 0
    divergences = []
    for p in sorted((ROOT / "evals" / "cases").glob("*.json")):
        case = json.loads(p.read_text())
        dec = preds[case["case_id"]]["decision"]
        if dec not in ("ESCALATE_L2", "L1_REVIEW", "SAR_REVIEW_L2"):
            continue
        led = dedup(case["ledger"])
        ids = {t for a in case["alerts"] for t in a["alerted_txn_ids"]}
        recs, figs = build_counterparty_record(led, ids), key_figures(led, ids)
        a = prod.review(case, dec, recs, figs)
        b = cand.review(case, dec, recs, figs)
        if a["final_decision"] == b["final_decision"] and a["action"] == b["action"]:
            agree += 1
        else:
            exp = case["expected"]["decision"]
            divergences.append({
                "case_id": case["case_id"], "expected": exp,
                "prod": f"{a['action']}->{a['final_decision']}",
                "candidate": f"{b['action']}->{b['final_decision']}",
                "direction": ("toward expected" if b["final_decision"] == exp and a["final_decision"] != exp
                              else "away from expected" if a["final_decision"] == exp and b["final_decision"] != exp
                              else "lateral")})
    total = agree + len(divergences)
    print(f"shadow reconciliation over {total} routed cases: agree {agree}, diverge {len(divergences)}")
    for d in divergences:
        print(f"  {d['case_id']}: prod {d['prod']} | candidate {d['candidate']} "
              f"| expected {d['expected']} ({d['direction']})")


if __name__ == "__main__":
    main()
