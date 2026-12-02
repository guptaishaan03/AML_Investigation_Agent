"""Bridge smoke test: eval cases convert to enriched cases the engine accepts."""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))

from bridge import system_totals, to_enriched  # noqa: E402
from scorer import load_cases  # noqa: E402

DECISIONS = {"CLOSE_NO_ACTION", "L1_REVIEW", "ESCALATE_L2", "SAR_REVIEW_L2"}


def test_bridge_totals_match_expected():
    for case in load_cases(ROOT / "evals" / "cases"):
        t = system_totals(case)
        kf = case["expected"]["key_figures"]
        assert t["alerted_total"] == kf["alerted_total"], case["case_id"]
        assert t["period_credit_total"] == kf["period_credit_total"], case["case_id"]
        assert t["period_debit_total"] == kf["period_debit_total"], case["case_id"]


def test_engine_accepts_bridged_seed_cases(tmp_path=None):
    from agent.policy_engine.policy_engine import PolicyEngine

    tmp = Path(tempfile.mkdtemp())
    engine = PolicyEngine(policy_path=ROOT / "policies" / "policy_v1.json",
                          audit_log_path=tmp / "a.jsonl", decision_output_path=tmp / "d.jsonl",
                          append_outputs=False)
    seed_ids = {"CASE-STR01", "CASE-BEN02", "CASE-FUN03", "CASE-AMB04", "CASE-HRD05"}
    seeds = [c for c in load_cases(ROOT / "evals" / "cases") if c["case_id"] in seed_ids]
    assert len(seeds) == 5
    for case in seeds:
        decision = engine.evaluate_enriched_case(to_enriched(case))
        dec = decision.decision if not isinstance(decision, dict) else decision["decision"]
        assert dec in DECISIONS, case["case_id"]


def test_bridge_never_reads_expected():
    import bridge
    import inspect

    src = inspect.getsource(bridge.to_enriched)
    assert "expected" not in src, "bridge must not read the label (leakage)"
