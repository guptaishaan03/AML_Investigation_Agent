import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))

ROOT = Path(__file__).resolve().parents[1]


def test_reviewer_never_acts_outside_its_declared_boundary():
    from agent.findings.build_findings import build_counterparty_record, dedup, key_figures
    from agent.reviewer.auto_reviewer import BOUNDARY, review
    preds = {}
    for line in (ROOT / "evals" / "results" / "predictions-v5.jsonl").read_text().splitlines():
        if line.strip():
            p = json.loads(line)
            preds[p["case_id"]] = p
    checked = 0
    for p in sorted((ROOT / "evals" / "cases").glob("*.json")):
        case = json.loads(p.read_text())
        dec = preds[case["case_id"]]["decision"]
        if dec not in BOUNDARY["may_act_on"]:
            continue
        led = dedup(case["ledger"])
        ids = {t for a in case["alerts"] for t in a["alerted_txn_ids"]}
        v = review(case, dec, build_counterparty_record(led, ids), key_figures(led, ids))
        assert v["action"] in BOUNDARY["actions"], (case["case_id"], v["action"])
        assert v["final_decision"] in BOUNDARY["finals_within"], (case["case_id"], v["final_decision"])
        assert v["final_decision"] not in BOUNDARY["never"]
        checked += 1
    assert checked > 100  # the whole routed bench, not a sample


def test_out_of_scope_input_is_returned_untouched():
    from agent.reviewer.auto_reviewer import review
    case = json.loads((ROOT / "evals" / "cases" / "CASE-GEN001.json").read_text())
    v = review(case, "CLOSE_NO_ACTION", [], {})
    assert v["action"] == "STILL_PENDING" and v["reason_code"] == "AUTO_OUT_OF_SCOPE"
    assert v["final_decision"] == "CLOSE_NO_ACTION"  # untouched, never confirmed or upgraded
