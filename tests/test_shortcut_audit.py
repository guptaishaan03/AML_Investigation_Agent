"""Strategy rule 3, enforced in CI: no trivial baseline may recover the label."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))

from scorer import load_cases  # noqa: E402
from shortcut_audit import audit  # noqa: E402

CASES_DIR = Path(__file__).resolve().parents[1] / "evals" / "cases"


def test_no_shortcut_recovers_label():
    rows = audit(load_cases(CASES_DIR))
    for name, rate in rows.items():
        assert rate < 0.85, f"baseline {name} recovers the label at {rate:.2%} — regenerate the dataset"
