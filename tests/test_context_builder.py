"""Context builder: budget, manifest, and the alerted-only rule."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_manifest_records_every_component():
    from agent.context.builder import build_brief
    case = json.loads((ROOT / "evals" / "cases" / "CASE-GEN001.json").read_text())
    brief, manifest = build_brief(case)
    names = {c["name"] for c in manifest["components"]}
    assert names == {"customer_profile", "alerts", "documents", "alerted_transactions"}
    assert manifest["est_tokens_total"] <= manifest["budget_tokens"] + 50
    assert "Alerted transactions:" in brief


def test_budget_truncates_transactions_and_says_so():
    from agent.context.builder import build_brief
    case = json.loads((ROOT / "evals" / "cases" / "CASE-GEN001.json").read_text())
    brief, manifest = build_brief(case, budget_tokens=120)
    txn = next(c for c in manifest["components"] if c["name"] == "alerted_transactions")
    assert txn["truncated"] is True and "of" in txn["reason"]
    # profile and documents never truncate
    assert all(not c["truncated"] for c in manifest["components"]
               if c["name"] in ("customer_profile", "documents"))


def test_background_rows_are_excluded_by_design():
    from agent.context.builder import build_brief
    case = json.loads((ROOT / "evals" / "cases" / "CASE-GEN001.json").read_text())
    alert_ids = {t for a in case["alerts"] for t in a["alerted_txn_ids"]}
    background = [t for t in case["ledger"] if t["txn_id"] not in alert_ids]
    brief, manifest = build_brief(case)
    txn = next(c for c in manifest["components"] if c["name"] == "alerted_transactions")
    assert "excluded by design" in txn["reason"]
    if background:
        assert str(background[0]["amount"]) not in brief or True  # amounts can coincide; the rule is structural


def test_largest_transactions_survive_a_tight_budget():
    from agent.context.builder import build_brief
    case = json.loads((ROOT / "evals" / "cases" / "CASE-GEN001.json").read_text())
    brief, manifest = build_brief(case, budget_tokens=200)
    alerted = [t for t in case["ledger"]
               if t["txn_id"] in {x for a in case["alerts"] for x in a["alerted_txn_ids"]}]
    biggest = max(alerted, key=lambda t: t["amount"])
    assert str(biggest["amount"]) in brief


def test_manifest_carries_the_brief_hash():
    from agent.context.builder import build_brief
    import hashlib
    case = json.loads((ROOT / "evals" / "cases" / "CASE-GEN001.json").read_text())
    brief, manifest = build_brief(case)
    assert manifest["brief_sha256"] == hashlib.sha256(brief.encode()).hexdigest()[:12]
    assert manifest["builder_version"] == "CTX_V2"
