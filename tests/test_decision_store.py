import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.harness.tools import investigate  # noqa: E402

CASE = json.loads((Path(__file__).resolve().parents[1] / "evals" / "cases" / "CASE-GEN001.json").read_text())


def test_retry_replays_the_recorded_decision(tmp_path):
    store = tmp_path / "decisions.db"
    first = investigate(CASE, store_path=store)
    second = investigate(CASE, store_path=store)
    assert first["replayed"] is False
    assert second["replayed"] is True
    assert second["decision"] == first["decision"]
    assert second["engine_decision"] == first["engine_decision"]


def test_changed_input_is_a_new_decision(tmp_path):
    import copy
    store = tmp_path / "decisions.db"
    first = investigate(CASE, store_path=store)
    changed = copy.deepcopy(CASE)
    changed["ledger"][0]["amount"] += 5000.0
    again = investigate(changed, store_path=store)
    assert again["replayed"] is False  # different input hash: computed fresh
    assert first["replayed"] is False


def test_pipeline_versions_are_separate_decisions(tmp_path):
    from agent.audit import decision_store
    store = tmp_path / "decisions.db"
    decision_store.put_decision("C1", "hash-a", "PIPE_V1", {"decision": "ESCALATE_L2"}, db_path=store)
    decision_store.put_decision("C1", "hash-a", "PIPE_V2", {"decision": "CLOSE_NO_ACTION"}, db_path=store)
    assert decision_store.get_decision("C1", "hash-a", "PIPE_V1", db_path=store)["decision"] == "ESCALATE_L2"
    assert decision_store.get_decision("C1", "hash-a", "PIPE_V2", db_path=store)["decision"] == "CLOSE_NO_ACTION"
    assert decision_store.get_decision("C1", "hash-b", "PIPE_V1", db_path=store) is None


def test_concurrent_retries_store_one_row_and_agree(tmp_path):
    import threading
    store = tmp_path / "decisions.db"
    results = []
    threads = [threading.Thread(target=lambda: results.append(investigate(CASE, store_path=store)))
               for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len({r["decision"] for r in results}) == 1
    from agent.audit import decision_store
    chain = decision_store.list_decisions(CASE["case_id"], db_path=store)
    assert len(chain) == 1  # one row per key, however many racers


def test_supersession_chain_keeps_both_decisions(tmp_path):
    import copy
    store = tmp_path / "decisions.db"
    investigate(CASE, store_path=store)
    changed = copy.deepcopy(CASE)
    changed["ledger"].append({"txn_id": "LATE-1", "date": "2026-10-20", "direction": "debit",
                              "amount": 9900.0, "counterparty": "CRYPTO EXCHANGE ONRAMP",
                              "description": "late-arriving transaction"})
    investigate(changed, store_path=store)
    from agent.audit import decision_store
    chain = decision_store.list_decisions(CASE["case_id"], db_path=store)
    assert len(chain) == 2 and chain[0]["input_hash"] != chain[1]["input_hash"]
