import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.audit import decision_store  # noqa: E402
from agent.review import review_queue  # noqa: E402
from agent.review.reconcile import reconcile  # noqa: E402

ESC = {"decision": "ESCALATE_L2", "engine_decision": "ESCALATE_L2", "reasons": []}
CLOSE = {"decision": "CLOSE_NO_ACTION", "engine_decision": "CLOSE_NO_ACTION", "reasons": []}


def test_missing_trigger_is_found_and_healed(tmp_path):
    store, queue = tmp_path / "d.db", tmp_path / "q.db"
    decision_store.put_decision("C1", "h1", "V1", ESC, db_path=store)  # decided, relay never ran
    report = reconcile(store_path=store, queue_path=queue)
    assert report["missing"] == ["C1"] and not report["ok"]
    healed = reconcile(store_path=store, queue_path=queue, fix=True)
    assert healed["fixed"] == ["C1"]
    assert reconcile(store_path=store, queue_path=queue)["ok"] is True


def test_phantom_and_stale_are_reported_never_auto_touched(tmp_path):
    store, queue = tmp_path / "d.db", tmp_path / "q.db"
    review_queue.enqueue("GHOST", "ESCALATE_L2", {}, db_path=queue)  # no decision record
    decision_store.put_decision("C2", "h1", "V1", ESC, db_path=store)
    review_queue.enqueue("C2", "ESCALATE_L2", ESC, db_path=queue)
    decision_store.put_decision("C2", "h2", "V1", CLOSE, db_path=store)  # superseded to CLOSE
    report = reconcile(store_path=store, queue_path=queue, fix=True)
    assert report["phantom"] == ["GHOST"] and report["stale"] == ["C2"]
    assert report["fixed"] == []  # neither is auto-touched
