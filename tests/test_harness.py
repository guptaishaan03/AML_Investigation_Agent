"""The harness enforces: order, decision ownership, verified citations."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASE = json.loads((ROOT / "evals" / "cases" / "CASE-GEN001.json").read_text())


def scripted(script):
    queue = list(script)
    def transport(messages, specs):
        if queue:
            return {"tool_calls": [queue.pop(0)]}
        return {"content": "no more"}
    return transport


def call(name, **args):
    return {"name": name, "arguments": args}


GOOD = [call("scan_data_quality"), call("get_case_record"), call("investigate"),
        call("get_rag_context"),
        call("submit_summary", summary="Decision: ESCALATE_L2. The case record shows "
                                       "alerted credits of $88,457.91 across the pattern.")]


def run(script, tmp_path):
    from agent.harness.investigator import run_investigation
    return run_investigation(CASE, scripted(script), trace_path=tmp_path / "t.jsonl")


def test_happy_path_is_done(tmp_path):
    out = run(GOOD, tmp_path)
    assert out["status"] == "DONE" and out["decision"] == "ESCALATE_L2"
    assert out["violations"] == []


def test_out_of_order_is_a_violation(tmp_path):
    out = run([call("investigate")] + GOOD, tmp_path)
    assert any(v.startswith("out_of_order") for v in out["violations"])
    assert out["status"] == "DONE"  # recovered: the harness refused, the driver adapted


def test_fabricated_figure_is_rejected_then_fixed(tmp_path):
    bad = call("submit_summary", summary="Decision: ESCALATE_L2. Exposure was $999,999.99.")
    out = run(GOOD[:-1] + [bad, GOOD[-1]], tmp_path)
    assert out["status"] == "DONE" and out["fixes_used"] == 1
    assert any("not in the computed record" in v for v in out["violations"])


def test_contradicting_the_decision_is_rejected(tmp_path):
    bad = call("submit_summary", summary="Decision: CLOSE_NO_ACTION. Nothing to see here.")
    out = run(GOOD[:-1] + [bad, GOOD[-1]], tmp_path)
    assert any("contradicting the decision" in v for v in out["violations"])
    assert out["status"] == "DONE"


def test_tool_exception_fails_the_run_visibly(tmp_path, monkeypatch):
    from agent.harness import investigator as inv
    def boom(case):
        raise RuntimeError("store is on fire")
    monkeypatch.setitem(inv.TOOLS["scan_data_quality"], "fn", boom)
    out = run([call("scan_data_quality")], tmp_path)
    assert out["status"] == "FAILED"
    rows = (tmp_path / "t.jsonl").read_text()
    assert "tool_error" in rows and "store is on fire" in rows


def test_citation_precision_rules(tmp_path):
    from agent.harness.investigator import _figure_matches
    allowed = {0.9835, 88457.91, 8.0}
    assert _figure_matches(0.98, 2, allowed)        # legitimate rounding of 0.9835
    assert _figure_matches(0.9835, 4, allowed)      # exact precision
    assert not _figure_matches(0.99, 2, allowed)    # not a rounding of anything real
    assert _figure_matches(8, 0, allowed)           # exact count
    assert not _figure_matches(9, 0, allowed)


def test_rag_scores_are_not_citable(tmp_path):
    # cite only a RAG similarity-style figure that no record contains
    bad = call("submit_summary", summary="Decision: ESCALATE_L2. Similarity was 0.4306.")
    out = run(GOOD[:-1] + [bad, GOOD[-1]], tmp_path)
    assert any("not in the computed record" in v for v in out["violations"])
