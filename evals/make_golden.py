"""Generate evals/golden_decisions.json: the pinned per-case decisions
of the current pipeline + reviewer composition (alert-fed).

This is the Beyonce Rule made concrete (Software Engineering at
Google): if a decision behavior matters, it gets a test. Any code
change that flips a historical decision fails the golden test with
the case named. Regenerate ONLY deliberately, alongside the version
bump that justifies the change:  python evals/make_golden.py
"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))

from bridge import to_enriched  # noqa: E402
from agent.calibration.movement_floor import apply_movement_floor  # noqa: E402
from agent.explanations.explanation_check import apply_explanation_layer  # noqa: E402
from agent.findings.build_findings import build_counterparty_record, dedup, key_figures  # noqa: E402
from agent.policy_engine.policy_engine import PolicyEngine  # noqa: E402
from agent.reviewer.auto_reviewer import review  # noqa: E402


def compose(case, engine):
    enriched = to_enriched(case)
    dec = engine.evaluate_enriched_case(enriched)
    raw = dec["decision"] if isinstance(dec, dict) else dec.decision
    floored, _ = apply_movement_floor(case, raw)
    final, _ = apply_explanation_layer(enriched.get("documents", []), floored)
    out = {"pipeline": final}
    if final in ("ESCALATE_L2", "L1_REVIEW", "SAR_REVIEW_L2"):
        led = dedup(case["ledger"])
        ids = {t for a in case["alerts"] for t in a["alerted_txn_ids"]}
        v = review(case, final, build_counterparty_record(led, ids), key_figures(led, ids))
        out["final"] = v["final_decision"]
    else:
        out["final"] = final
    return out


def main():
    tmp = Path(tempfile.mkdtemp())
    engine = PolicyEngine(policy_path=ROOT / "policies" / "policy_v1.json",
                          audit_log_path=tmp / "a.jsonl",
                          decision_output_path=tmp / "d.jsonl", append_outputs=False)
    golden = {}
    for p in sorted((ROOT / "evals" / "cases").glob("*.json")):
        case = json.loads(p.read_text())
        golden[case["case_id"]] = compose(case, engine)
    from agent.registry import pipeline_version
    doc = {"pipeline": pipeline_version(),
           "note": "Pinned per-case decisions. Regenerate only with a deliberate version bump.",
           "decisions": golden}
    (ROOT / "evals" / "golden_decisions.json").write_text(json.dumps(doc, indent=1, sort_keys=True))
    print(f"golden fixture written: {len(golden)} cases under {doc['pipeline']}")


if __name__ == "__main__":
    main()
