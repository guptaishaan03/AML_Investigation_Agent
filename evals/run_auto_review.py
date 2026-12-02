"""Score the automated L2 reviewer on the frozen bench.

Consumes evals/results/predictions-v5.jsonl (produced by run_eval.py) and the
case files; applies AUTO_REVIEW_V1 to every routed (escalate-side) case and
reports: exact-tier accuracy on the routed set, SAR-boundary recovery (the 8
cases the pipeline left at ESCALATE_L2 that are truly SAR-tier), false SAR
upgrades, harmful downgrades, and the combined pipeline+reviewer right-call
across all 91 cases.

Run: python evals/run_auto_review.py   (after evals/run_eval.py)
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.reviewer.auto_reviewer import review  # noqa: E402


def main() -> None:
    cases = {json.loads(p.read_text())["case_id"]: json.loads(p.read_text())
             for p in sorted((ROOT / "evals" / "cases").glob("*.json"))}
    preds = {}
    for line in (ROOT / "evals" / "results" / "predictions-v5.jsonl").read_text().splitlines():
        if line.strip():
            p = json.loads(line)
            preds[p["case_id"]] = p

    routed, exact, boundary_total, boundary_won = 0, 0, 0, 0
    mismatches = []
    false_upgrades, harmful_down, combined_right = [], [], 0
    actions = {}
    for cid, pred in preds.items():
        case = cases[cid]
        expected = case["expected"]["decision"]
        dec = pred["decision"]
        if dec in ("ESCALATE_L2", "L1_REVIEW", "SAR_REVIEW_L2"):
            routed += 1
            v = review(case, dec, pred.get("counterparties", []), pred.get("totals", {}))
            if v["reason_code"] == "AUTO_EVIDENCE_MISMATCH":
                mismatches.append(cid)
            actions[v["action"]] = actions.get(v["action"], 0) + 1
            final = v["final_decision"]
            if final == expected:
                exact += 1
            if expected == "SAR_REVIEW_L2" and dec == "ESCALATE_L2":
                boundary_total += 1
                if final == "SAR_REVIEW_L2":
                    boundary_won += 1
            if v["action"] == "UPGRADED_TO_SAR" and expected != "SAR_REVIEW_L2":
                false_upgrades.append(cid)
            if v["action"] == "DOWNGRADED_TO_L1" and expected in ("SAR_REVIEW_L2", "ESCALATE_L2"):
                harmful_down.append(cid)
            if final == expected:
                combined_right += 1
        elif dec == expected:
            combined_right += 1

    n = len(preds)
    print(f"routed cases          {routed}")
    print(f"actions               {actions}")
    print(f"routed exact-tier     {exact}/{routed} = {exact / routed:.1%}")
    print(f"SAR boundary recovery {boundary_won}/{boundary_total}")
    print(f"false SAR upgrades    {len(false_upgrades)} {false_upgrades}")
    if "CASE-GEN025" in false_upgrades:
        print("  note: CASE-GEN025 is evidence-identical to the four SAR-labelled")
        print("        high-risk-geography cases (see auto_reviewer module docstring);")
        print("        it is the AUTO_SAR_CASH_GEO rule's known, priced cost.")
    print(f"harmful downgrades    {len(harmful_down)} {harmful_down}")
    print(f"evidence mismatches   {len(mismatches)} {mismatches}")
    pipe_right = sum(1 for cid, p in preds.items()
                     if p["decision"] == cases[cid]["expected"]["decision"])
    print(f"combined right-call   {combined_right}/{n} = {combined_right / n:.1%}  (pipeline alone: {pipe_right / n:.1%})")
    out = {"routed": routed, "routed_exact": exact, "boundary_won": boundary_won,
           "boundary_total": boundary_total, "false_upgrades": false_upgrades,
           "harmful_downgrades": harmful_down, "combined_right": combined_right, "n": n,
           "actions": actions, "evidence_mismatches": mismatches,
           "known_costs": {"CASE-GEN025": "evidence-identical to SAR-labelled HRG cases; priced by the asymmetric cost model"}}
    (ROOT / "evals" / "results" / "auto-review-scorecard.json").write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
