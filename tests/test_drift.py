"""Section 9: the drift instrument reads zero on identical input,
fires on a shifted feed, and names the features that moved."""
import copy
import glob
import json

from agent.drift import assess, psi


def _bench():
    return [json.loads(open(p).read()) for p in sorted(glob.glob("evals/cases/*.json"))]


def test_psi_of_identical_distribution_is_zero():
    values = [float(i) for i in range(100)]
    assert psi(values, values) < 1e-6


def test_self_assessment_is_stable():
    bench = _bench()
    result = assess(bench, bench)
    assert result["status"] == "stable" and result["drifted"] == []


def test_shifted_feed_fires_and_names_its_features():
    bench = _bench()
    shifted = copy.deepcopy(bench)
    for case in shifted:
        for t in case["ledger"]:
            t["amount"] = round(float(t["amount"]) * 3, 2)
    result = assess(bench, shifted)
    assert result["status"] == "drift"
    assert "mean_log_amount" in result["drifted"]
