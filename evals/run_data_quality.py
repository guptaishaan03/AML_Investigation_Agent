"""Bench-wide data-quality audit: every standard error class, counted.

Run: python evals/run_data_quality.py
Writes evals/results/data-quality-report.json. Classes with zero hits are
reported too - a checked absence is a result, not a gap in the audit.
"""
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.data_quality import scan_case  # noqa: E402

ALL_CODES = ["DUPLICATE_TXN_ID", "CONFLICTING_TXN_ID", "MISSING_FIELD",
             "NONPOSITIVE_AMOUNT", "AMOUNT_PRECISION", "INVALID_DIRECTION",
             "BAD_DATE", "COUNTERPARTY_NAME_VARIANT",
             "DANGLING_ALERT_REFERENCE", "EMPTY_ALERT"]


def main() -> None:
    counts: Counter = Counter()
    examples: dict = {}
    n = 0
    for p in sorted((ROOT / "evals" / "cases").glob("*.json")):
        case = json.loads(p.read_text())
        n += 1
        for f in scan_case(case):
            counts[f["code"]] += 1
            examples.setdefault(f["code"], f"{case['case_id']}: {f['detail']}")
    print(f"cases scanned {n}")
    for code in ALL_CODES:
        state = examples.get(code, "-")
        print(f"{code:28s} {counts.get(code, 0):3d}  {state}")
    out = {"cases": n, "counts": {c: counts.get(c, 0) for c in ALL_CODES},
           "examples": examples}
    (ROOT / "evals" / "results" / "data-quality-report.json").write_text(
        json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
