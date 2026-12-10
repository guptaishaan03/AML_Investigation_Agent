import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.audit import decision_store  # noqa: E402
from agent.review import review_queue  # noqa: E402
from agent.review.outbox_relay import drain  # noqa: E402

ESC = {"decision": "ESCALATE_L2", "engine_decision": "ESCALATE_L2", "reasons": []}
CLOSE = {"decision": "CLOSE_NO_ACTION", "engine_decision": "CLOSE_NO_ACTION", "reasons": []}


def test_decision_and_intent_are_atomic(tmp_path):
    store = tmp_path / "d.db"
    decision_store.put_decision("C1", "h1", "V1", ESC, db_path=store)
    pending = decision_store.pending_outbox(db_path=store)
    assert len(pending) == 1 and pending[0]["case_id"] == "C1"  # intent exists with the decision


def test_crash_between_decide_and_drain_loses_nothing(tmp_path):
    store, queue = tmp_path / "d.db", tmp_path / "q.db"
    decision_store.put_decision("C1", "h1", "V1", ESC, db_path=store)
    # "crash": no drain ran; the queue knows nothing
    assert review_queue.list_pending(db_path=queue) == []
    out = drain(store_path=store, queue_path=queue)
    assert out == {"intents_delivered": 1, "cases_queued": 1}
    assert [i["case_id"] for i in review_queue.list_pending(db_path=queue)] == ["C1"]


def test_drain_is_idempotent_and_close_decisions_queue_nothing(tmp_path):
    store, queue = tmp_path / "d.db", tmp_path / "q.db"
    decision_store.put_decision("C1", "h1", "V1", ESC, db_path=store)
    decision_store.put_decision("C2", "h2", "V1", CLOSE, db_path=store)
    drain(store_path=store, queue_path=queue)
    again = drain(store_path=store, queue_path=queue)
    assert again == {"intents_delivered": 0, "cases_queued": 0}
    assert [i["case_id"] for i in review_queue.list_pending(db_path=queue)] == ["C1"]
