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
