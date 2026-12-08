"""Movement floor invariants: raises pattern+consolidation cases, never lowers,
stays silent on documented-shape benign flows, and yields to verified explanations."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))

from agent.calibration.movement_floor import apply_movement_floor, movement_features  # noqa: E402
from agent.explanations.explanation_check import apply_explanation_layer  # noqa: E402
from scorer import load_cases  # noqa: E402


def _case(ledger, scenario="pass_through", alerted=("T1",)):
    return {"ledger": ledger, "alerts": [{"scenario": scenario, "alerted_txn_ids": list(alerted)}]}


def T(tid, d, direction, amt, cp="X"):
    return {"txn_id": tid, "date": d, "direction": direction, "amount": amt, "counterparty": cp}


def test_fires_on_staggered_passthrough():
    # Each credit leaves the next day — the window must span the arrival period.
    led = [T("T1", "2026-10-05", "credit", 18500), T("T1B", "2026-10-06", "debit", 18200),
           T("T2", "2026-10-11", "credit", 22000), T("T2B", "2026-10-12", "debit", 21700),
           T("T3", "2026-10-17", "credit", 16400), T("T3B", "2026-10-18", "debit", 16100)]
    final, rec = apply_movement_floor(_case(led, alerted=("T1", "T2", "T3")), "CLOSE_NO_ACTION")
    assert rec["fires"] and final == "ESCALATE_L2"


def test_silent_when_money_stays():
    led = [T("T1", "2026-10-05", "credit", 20000), T("T2", "2026-10-20", "debit", 900)]
    final, rec = apply_movement_floor(_case(led), "CLOSE_NO_ACTION")
    assert not rec["fires"] and final == "CLOSE_NO_ACTION"


def test_never_lowers_and_never_touches_sar():
    led = [T("T1", "2026-10-05", "credit", 20000), T("T1B", "2026-10-06", "debit", 19800)]
    final, _ = apply_movement_floor(_case(led), "SAR_REVIEW_L2")
    assert final == "SAR_REVIEW_L2"


def test_verified_explanation_outranks_floor():
    # Own-account shape: floor raises, verified linkage documentation closes.
    cases = {c["case_id"]: c for c in load_cases(ROOT / "evals" / "cases")}
    amb = cases["CASE-AMB04"]
    floored, rec = apply_movement_floor(amb, "CLOSE_NO_ACTION")
    assert floored == "ESCALATE_L2" and rec["raised"]
    final, _ = apply_explanation_layer(amb["documents"], floored)
    assert final == "CLOSE_NO_ACTION"


def test_all_eight_v3_misses_now_escalate():
    cases = {c["case_id"]: c for c in load_cases(ROOT / "evals" / "cases")}
    for cid in ("CASE-GEN009", "CASE-GEN011", "CASE-GEN012", "CASE-GEN013", "CASE-GEN014",
                "CASE-GEN015", "CASE-GEN016", "CASE-GEN017"):
        final, rec = apply_movement_floor(cases[cid], "CLOSE_NO_ACTION")
        assert final == "ESCALATE_L2", cid


def test_features_ignore_duplicate_rows():
    led = [T("T1", "2026-10-05", "credit", 20000), T("T1", "2026-10-05", "credit", 20000)]
    feats = movement_features(led, {"T1"})
    assert feats["alerted_credits_total"] == 20000


def test_refund_floor_fires_on_third_party_refund():
    # Overpayment: credits in from buyers, excess out to a party who never paid.
    led = [T("T1", "2026-10-05", "credit", 12000, "BUYER A"),
           T("T2", "2026-10-07", "debit", 8000, "SETTLE LLC"),
           T("T3", "2026-10-12", "credit", 11000, "BUYER B"),
           T("T4", "2026-10-14", "debit", 7500, "SETTLE LLC")]
    final, rec = apply_movement_floor(_case(led, scenario="overpayment_refund", alerted=("T1", "T2", "T3", "T4")), "CLOSE_NO_ACTION")
    assert rec["refund_fires"] and final == "ESCALATE_L2"


def test_refund_floor_silent_when_refund_returns_to_payer():
    led = [T("T1", "2026-10-05", "credit", 12000, "BUYER A"),
           T("T2", "2026-10-07", "debit", 4500, "BUYER A")]
    final, rec = apply_movement_floor(_case(led, scenario="overpayment_refund", alerted=("T1", "T2")), "CLOSE_NO_ACTION")
    assert not rec["fires"] and final == "CLOSE_NO_ACTION"


def _crypto_case(debits, scenario="money_mule"):
    return {"case_id": "T-CRYPTO", "ledger": [
        {"txn_id": "a", "date": "2026-10-01", "direction": "credit", "amount": 3000.0,
         "counterparty": "STRANGER", "description": ""},
        {"txn_id": "b", "date": "2026-10-02", "direction": "debit", "amount": debits,
         "counterparty": "CRYPTO EXCHANGE ONRAMP", "description": ""}],
        "alerts": [{"scenario": scenario, "alerted_txn_ids": ["a"]}]}


def test_crypto_floor_raises_a_diluted_mule():
    from agent.calibration.movement_floor import apply_movement_floor
    final, rec = apply_movement_floor(_crypto_case(3000.0), "CLOSE_NO_ACTION")
    assert final == "ESCALATE_L2" and rec["crypto_fires"] is True and rec["raised"] is True


def test_crypto_floor_needs_the_absolute_bar_and_a_pattern():
    from agent.calibration.movement_floor import apply_movement_floor
    final, rec = apply_movement_floor(_crypto_case(2000.0), "CLOSE_NO_ACTION")
    assert final == "CLOSE_NO_ACTION" and rec["crypto_fires"] is False
    final, rec = apply_movement_floor(_crypto_case(9000.0, scenario="large_wire"), "CLOSE_NO_ACTION")
    assert final == "CLOSE_NO_ACTION" and rec["crypto_fires"] is False
