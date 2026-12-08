"""Draw the human-audit sample of auto-reviewer verdicts.

A designed acceptance-sampling plan (NIST/SEMATECH e-Handbook;
ANSI/ASQ Z1.4), not a habit percentage - and Deming's discipline
around it: cheap checks run on everything (the machine already
does), the expensive human check is sized by escape cost, and the
sample concentrates where defects live.

Strata:
  A. Every verdict that disagreed with the bench disposition, and
     every evidence mismatch - known-risk items are audited at 100%.
  B. Every near-boundary verdict (Campbell's Law: the population
     adapts to fixed thresholds, so the band just BELOW each SAR bar
     is audited deliberately - structuring volume 6-7 against a bar
     of 8, cash-geo credits 3 against a bar of 4).
  C. A random base sample sized by the operating characteristic:
     n >= ln(beta) / ln(1 - LTPD), so that if the true defect rate
     in the remaining population were LTPD = 5%, the plan catches at
     least one defect with probability >= 95% (consumer's risk
     beta = 5%). With the bench's 104 routed cases that is 59 - most
     of the remainder; at production volumes the same math is a
     small fraction, which is the point of stating it as math.

Reads evals/results/dispositions.jsonl; prints the plan and the
sample. Seeded, so the draw is reproducible and auditable itself.
"""
import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

LTPD = 0.05
BETA = 0.05


def main() -> None:
    from agent.reviewer.auto_reviewer import evidence
    from agent.findings.build_findings import build_counterparty_record, dedup, key_figures
    dispo = [json.loads(l) for l in (ROOT / "evals" / "results" / "dispositions.jsonl").read_text().splitlines() if l.strip()]
    cases = {json.loads(p.read_text())["case_id"]: json.loads(p.read_text())
             for p in sorted((ROOT / "evals" / "cases").glob("*.json"))}
    preds = {}
    for line in (ROOT / "evals" / "results" / "predictions-v5.jsonl").read_text().splitlines():
        if line.strip():
            p = json.loads(line)
            preds[p["case_id"]] = p
    stratum_a, stratum_b, rest = [], [], []
    for d in dispo:
        cid = d["case_id"]
        if (d["expected"] and d["final_decision"] != d["expected"]) or d["reason_code"] == "AUTO_EVIDENCE_MISMATCH":
            stratum_a.append(cid)
            continue
        case = cases[cid]
        led = dedup(case["ledger"])
        ids = {t for a in case["alerts"] for t in a["alerted_txn_ids"]}
        ev = evidence(case, build_counterparty_record(led, ids), key_figures(led, ids))
        from agent.reviewer.auto_reviewer import _cash_credits
        near = (6 <= ev["in_band_credits"] <= 7) or (_cash_credits(case) == 3)
        (stratum_b if near else rest).append(cid)
    n_c = min(len(rest), math.ceil(math.log(BETA) / math.log(1 - LTPD)))
    stratum_c = sorted(random.Random(20261208).sample(rest, n_c)) if rest else []
    print(f"audit plan over {len(dispo)} recorded verdicts (LTPD {LTPD:.0%}, consumer risk {BETA:.0%}):")
    print(f"  A disagreements + mismatches (100%): {len(stratum_a)} {sorted(stratum_a)}")
    print(f"  B near-boundary, just below the SAR bars (100%): {len(stratum_b)} {sorted(stratum_b)}")
    print(f"  C random base sample: {len(stratum_c)} of {len(rest)} remaining")
    print(f"  total human audit load: {len(stratum_a) + len(stratum_b) + len(stratum_c)} of {len(dispo)}")


if __name__ == "__main__":
    main()
