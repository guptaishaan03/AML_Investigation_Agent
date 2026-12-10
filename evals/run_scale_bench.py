"""Counterparty-noise scaling bench (the published Bretton weakness).

Bretton's L1 Bench reported pass rates collapsing as counterparty
count grows (~47% at 1-3 counterparties to ~13% at 10+). This bench
measures the same axis here: every frozen case is re-run with +6,
+14, and +28 noise counterparties added to its ledger - everyday
parties with everyday transactions, never alerted, generated with a
fresh seed (20261207) that no tuning has ever seen. Labels do not
change: the pattern is the pattern; the question is whether noise
moves the system.

Scored with the project's own protocol (Gate -> Call -> Record,
asymmetric costs) plus the automated reviewer, reported per noise
level and per counterparty bucket. Run: python evals/run_scale_bench.py
"""
from __future__ import annotations

import copy
import json
import random
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))

from bridge import to_enriched  # noqa: E402
from scorer import score_all  # noqa: E402
from agent.calibration.movement_floor import apply_movement_floor  # noqa: E402
from agent.explanations.explanation_check import apply_explanation_layer  # noqa: E402
from agent.findings.build_findings import build_counterparty_record, key_figures  # noqa: E402
from agent.policy_engine.policy_engine import PolicyEngine  # noqa: E402
from agent.reviewer.auto_reviewer import review  # noqa: E402

NOISE_PARTIES = ["CITY POWER & LIGHT", "FRESH MART GROCERY", "METRO TRANSIT", "STREAMFLIX",
                 "CLOUDHOST INC", "CITY WATER DEPT", "QUICKBYTE ISP", "URBAN GYM",
                 "SKYLINE AIR", "HOTEL MERIDIAN", "CAMPUS BOOKSTORE", "PET CARE PLUS",
                 "AUTO INSURE CO", "HOME DEPOT STORE", "PHARMACY DIRECT", "COFFEE HOUSE 12",
                 "MOBILE TELECOM", "ONLINE MARKETPLACE", "TAXI COLLECTIVE", "CINEMA CITY",
                 "BAKERY FRESH", "BIKE REPAIR CO", "MUSIC STREAM", "NEWS DAILY",
                 "FURNITURE OUTLET", "GARDEN CENTER", "DENTAL CARE", "VISION OPTICS",
                 "LAUNDRY SERVICE", "FLORIST LOCAL", "HARDWARE HUB", "TOY WORLD"]
NOISE_LEVELS = [0, 6, 14, 28]


def add_noise(case: dict, n: int, rng: random.Random) -> dict:
    if n == 0:
        return case
    c = copy.deepcopy(case)
    parties = rng.sample(NOISE_PARTIES, min(n, len(NOISE_PARTIES)))
    for i, party in enumerate(parties):
        for j in range(rng.randint(1, 3)):
            direction = rng.choice(["CREDIT", "DEBIT"])
            c["ledger"].append({
                "txn_id": f"NOISE-{case['case_id']}-{i}-{j}",
                "date": f"2026-10-{rng.randint(1, 28):02d}",
                "direction": direction,
                "amount": round(rng.uniform(18, 940), 2),
                "counterparty": party,
                "description": "everyday background activity"})
    return c


def counterparties(case: dict) -> int:
    return len({t["counterparty"] for t in case["ledger"]})


def bucket(n: int) -> str:
    return "1-3" if n <= 3 else "4-9" if n <= 9 else "10-19" if n <= 19 else "20+"


def main() -> None:
    cases = [json.loads(p.read_text()) for p in sorted((ROOT / "evals" / "cases").glob("*.json"))]
    rng = random.Random(20261207)
    tmp = Path(tempfile.mkdtemp())
    engine = PolicyEngine(policy_path=ROOT / "policies" / "policy_v1.json",
                          audit_log_path=tmp / "audit.jsonl",
                          decision_output_path=tmp / "decisions.jsonl",
                          append_outputs=False)
    report = {}
    bucket_rows = {}
    for level in NOISE_LEVELS:
        scaled = [add_noise(c, level, rng) for c in cases]
        preds = []
        combined_right = 0
        for case in scaled:
            enriched = to_enriched(case)
            dec_obj = engine.evaluate_enriched_case(enriched)
            raw = dec_obj.decision if not isinstance(dec_obj, dict) else dec_obj["decision"]
            floored, _ = apply_movement_floor(case, raw)
            final, _ = apply_explanation_layer(enriched.get("documents", []), floored)
            aids = {t for a in case["alerts"] for t in a["alerted_txn_ids"]}
            records = build_counterparty_record(case["ledger"], aids)
            figures = key_figures(case["ledger"], aids)
            preds.append({"case_id": case["case_id"], "decision": final,
                          "counterparties": records, "totals": figures, "checklist": []})
            combined = final
            if final in ("ESCALATE_L2", "L1_REVIEW", "SAR_REVIEW_L2"):
                v = review(case, final, records, figures)
                combined = v["final_decision"]
            ok = combined == case["expected"]["decision"]
            combined_right += ok
            b = bucket(counterparties(case))
            row = bucket_rows.setdefault(b, {"n": 0, "combined_right": 0})
            row["n"] += 1
            row["combined_right"] += ok
        scored = score_all(scaled, preds)
        report[f"+{level}"] = {
            "right_call_pct": round(scored["right_call_rate"] * 100, 2),
            "combined_right_call_pct": round(combined_right / len(scaled) * 100, 2),
            "missed": scored["missed_escalations"], "over": scored["over_escalations"]}
        print(f"noise +{level:2d}: pipeline right-call {round(scored['right_call_rate'] * 100, 2)}%  "
              f"combined {report[f'+{level}']['combined_right_call_pct']}%  "
              f"missed {scored['missed_escalations']}  over {scored['over_escalations']}")
    print("\nby counterparty bucket (combined, all levels pooled):")
    for b in ("1-3", "4-9", "10-19", "20+"):
        r = bucket_rows.get(b, {"n": 0, "combined_right": 0})
        if r["n"]:
            print(f"  {b:6s}: {r['combined_right']}/{r['n']} = {r['combined_right']/r['n']*100:.1f}%")
    out = ROOT / "evals" / "results" / "scale-bench-report.json"
    out.write_text(json.dumps({"levels": report, "buckets": bucket_rows,
                               "seed": 20261207,
                               "note": "Noise counterparties are background parties, never alerted; "
                                       "labels unchanged. Fresh seed, never used in tuning."}, indent=1))
    print(f"\nwrote {out}")


if __name__ == "__main__":
    main()
