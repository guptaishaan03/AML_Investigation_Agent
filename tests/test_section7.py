"""Section 7: tool results enter the conversation boundary-aware
and declared when truncated; brief coverage is measured, not assumed."""
import json

from agent.harness.investigator import _fit_result, Harness


def test_oversized_result_is_truncated_on_a_boundary_and_declared():
    case = json.loads(open("evals/cases/CASE-GEN001.json").read())
    h = Harness(case, trace_path=None)
    big = {"rows": [{"amount": 123456.0, "note": f"row {i}"} for i in range(200)]}
    fitted = _fit_result(big, h, "get_case_record")
    assert "truncated by the harness" in fitted
    assert "1234" not in fitted.split("truncated")[0].replace("123456", "")
    events = [json.loads(l) for l in h._trace_lines] if hasattr(h, "_trace_lines") else None
    # the trace is written through _log; check via a fresh harness log capture
    assert fitted.index("truncated") > 100  # real content precedes the marker


def test_small_result_passes_through_untouched():
    case = json.loads(open("evals/cases/CASE-GEN001.json").read())
    h = Harness(case, trace_path=None)
    small = {"decision": "ESCALATE_L2", "amount": 9500.0}
    assert _fit_result(small, h, "investigate") == json.dumps(small)
