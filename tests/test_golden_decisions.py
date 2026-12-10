import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))

ROOT = Path(__file__).resolve().parents[1]


def test_every_historical_decision_replays_exactly(tmp_path):
    """Temporal's discipline + the Beyonce Rule: replaying the frozen
    bench through the current code must reproduce every pinned
    decision. A flip fails here, naming the case - it never slips
    through as a silent aggregate change."""
    from evals.make_golden import compose
    from agent.policy_engine.policy_engine import PolicyEngine
    golden = json.loads((ROOT / "evals" / "golden_decisions.json").read_text())["decisions"]
    engine = PolicyEngine(policy_path=ROOT / "policies" / "policy_v1.json",
                          audit_log_path=tmp_path / "a.jsonl",
                          decision_output_path=tmp_path / "d.jsonl", append_outputs=False)
    flips = []
    for p in sorted((ROOT / "evals" / "cases").glob("*.json")):
        case = json.loads(p.read_text())
        got = compose(case, engine)
        want = golden[case["case_id"]]
        if got != want:
            flips.append(f"{case['case_id']}: pinned {want} != replayed {got}")
    assert flips == [], "historical decisions flipped:\n" + "\n".join(flips)
