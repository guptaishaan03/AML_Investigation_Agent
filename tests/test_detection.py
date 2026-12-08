import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.detection.detector import detect  # noqa: E402


def _t(tid, direction, amount, cp, date="2026-10-05", desc=""):
    return {"txn_id": tid, "date": date, "direction": direction,
            "amount": amount, "counterparty": cp, "description": desc}


def test_structuring_detector_fires_on_band_volume():
    case = {"customer": {}, "ledger": [_t(f"t{i}", "credit", 9500.0, "A PERSON") for i in range(5)]}
    assert any(a["scenario"] == "structuring" for a in detect(case))


def test_quiet_ledger_fires_nothing():
    case = {"customer": {"expected_monthly_in": 3000},
            "ledger": [_t("a", "credit", 1200.0, "EMPLOYER"),
                       _t("b", "debit", 900.0, "LANDLORD")]}
    assert detect(case) == []


def test_mule_shape_fires():
    led = [_t(f"i{i}", "credit", 1800.0, f"PAYER {i}") for i in range(5)]
    led.append(_t("o", "debit", 8600.0, "CRYPTO EXCHANGE ONRAMP"))
    case = {"customer": {}, "ledger": led}
    assert any(a["scenario"] == "money_mule" for a in detect(case))


def test_detection_is_replay_safe_and_leak_free():
    import copy
    led = [_t(f"i{i}", "credit", 1800.0, f"PAYER {i}") for i in range(5)]
    led.append(_t("o", "debit", 8600.0, "CRYPTO EXCHANGE ONRAMP"))
    case = {"customer": {}, "ledger": led,
            "expected": {"decision": "CLOSE_NO_ACTION"}, "documents": [{"type": "contract"}]}
    base = detect(case)
    replayed = copy.deepcopy(case)
    replayed["ledger"] = led + copy.deepcopy(led)  # the same feed, delivered twice
    assert detect(replayed) == base
    mutated = copy.deepcopy(case)
    mutated["expected"] = {"decision": "SAR_REVIEW_L2"}
    mutated["documents"] = []
    assert detect(mutated) == base  # outcomes and documents are never read


def test_detection_fails_fast_on_corrupt_input():
    import pytest
    led = [_t("x", "credit", 100.0, "A"), _t("x", "credit", 999.0, "B")]
    with pytest.raises(ValueError):
        detect({"customer": {}, "ledger": led})


def test_out_of_order_feed_gives_identical_alerts():
    led = [_t(f"i{i}", "credit", 1800.0, f"PAYER {i}", date=f"2026-10-0{i+1}") for i in range(5)]
    led.append(_t("o", "debit", 8600.0, "CRYPTO EXCHANGE ONRAMP", date="2026-10-07"))
    case = {"customer": {}, "ledger": led}
    shuffled = {"customer": {}, "ledger": list(reversed(led))}
    assert detect(shuffled) == detect(case)


def test_bad_date_fails_fast():
    import pytest
    led = [_t("x", "credit", 100.0, "A", date="not-a-date")]
    with pytest.raises(ValueError):
        detect({"customer": {}, "ledger": led})
