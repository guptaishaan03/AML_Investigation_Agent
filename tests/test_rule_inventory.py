import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.registry import verify_rule_inventory  # noqa: E402


def test_every_live_rule_is_owned_and_in_date():
    assert verify_rule_inventory() == []
