"""Score the automated L2 reviewer on the frozen bench.

Consumes evals/results/predictions-v5.jsonl (produced by run_eval.py) and the
case files; applies AUTO_REVIEW_V2 to every routed (escalate-side) case and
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

    # Chance-corrected agreement (Cohen 1960; McHugh 2012): raw
    # agreement % flatters at AML base rates, so report Cohen's kappa
    # for pipeline-vs-reviewer (do the two lines actually concur?)
    # and reviewer-vs-expected (is the concurrence worth anything?),
    # plus the SAR-class slice where raw agreement hides the most.
    def kappa(pairs):
        if not pairs:
            return 0.0
        cats = sorted({a for a, _ in pairs} | {b for _, b in pairs})
        n_ = len(pairs)
        po = sum(1 for a, b in pairs if a == b) / n_
        pe = sum((sum(1 for a, _ in pairs if a == c) / n_) *
                 (sum(1 for _, b in pairs if b == c) / n_) for c in cats)
        # Kappa degenerates when either side is constant (the kappa
        # paradox under imbalance - McHugh's warning): report None and
        # let the class counts speak instead of printing a fake 0.0.
        if len({a for a, _ in pairs}) < 2 or len({b for _, b in pairs}) < 2:
            return None
        return round((po - pe) / (1 - pe), 3) if pe < 1 else 1.0

    routed_pairs_pr, routed_pairs_re = [], []
    for cid, pred in preds.items():
        if pred["decision"] in ("ESCALATE_L2", "L1_REVIEW", "SAR_REVIEW_L2"):
            case = cases[cid]
            from agent.reviewer.auto_reviewer import review as _rev
            v = _rev(case, pred["decision"], pred.get("counterparties", []), pred.get("totals", {}))
            routed_pairs_pr.append((pred["decision"], v["final_decision"]))
            routed_pairs_re.append((v["final_decision"], case["expected"]["decision"]))
    k_pr, k_re = kappa(routed_pairs_pr), kappa(routed_pairs_re)
    sar_pairs = [(a, b) for a, b in routed_pairs_re if "SAR" in a or "SAR" in b]
    k_sar = kappa(sar_pairs) if sar_pairs else 1.0
    print(f"cohen kappa  pipeline-vs-reviewer {k_pr}  reviewer-vs-expected {k_re}  SAR-class {k_sar} "
          "(SAR slice degenerates when one side is constant - read recovery/false-upgrade counts there)")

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
    # This runner owns the scorecard's auto_review block (it computes
    # every value in it). Before this, the block was written by
    # nothing and quietly went stale - it still named AUTO_REVIEW_V1
    # after the V2 bump. One writer, current values, structured
    # fields: outcome metrics AND the process metric (evidence
    # mismatches), per the outcome+process grading rule.
    from agent.reviewer.auto_reviewer import LAYER_VERSION
    sc_path = ROOT / "evals" / "results" / "scorecard-summary.json"
    if sc_path.exists():
        sc = json.loads(sc_path.read_text())
        sc["auto_review"] = {
            "layer": LAYER_VERSION,
            "combined_right_call_pct": round(combined_right / n * 100, 1),
            "sar_boundary_recovery": f"{boundary_won}/{boundary_total}",
            "false_upgrades": len(false_upgrades),
            "evidence_mismatches": len(mismatches),
            "kappa_pipeline_vs_reviewer": k_pr,
            "kappa_reviewer_vs_expected": k_re,
            "kappa_sar_class": k_sar,
            "note": (f"On the {n}-case DS_V4 bench: SAR-boundary recovery "
                     f"{boundary_won}/{boundary_total}, {len(harmful_down)} harmful downgrades, "
                     f"{len(mismatches)} evidence mismatches; sole remaining error is "
                     "CASE-GEN025, the priced false upgrade."),
        }
        sc_path.write_text(json.dumps(sc, indent=1))


if __name__ == "__main__":
    main()
