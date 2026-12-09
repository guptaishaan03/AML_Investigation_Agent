"""The regression gate (Roadmap v3, workstream 4).

The recorded scorecard is a promise. This gate re-reads it and fails
- loudly, by name - if any floored number has dropped. CI runs the
full eval suite and then this gate, so a change that quietly costs
accuracy cannot merge. Floors sit slightly below the recorded values
where a point of bench noise is tolerable, and exactly at the value
where the property is absolute (a missed escalation is never noise).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUMMARY = ROOT / "evals" / "results" / "scorecard-summary.json"

# (label, getter, floor, absolute?) - absolute floors must equal.
CHECKS = [
    ("gate pass %", lambda s: s["gate_pass_pct"], 100.0, True),
    ("missed escalations", lambda s: s["missed_escalations"], 0, True),
    ("over escalations", lambda s: s["over_escalations"], 0, True),
    ("specificity %", lambda s: s["specificity_pct"], 100.0, True),
    ("pipeline right-call %", lambda s: s["right_call_pct"], 94.0, False),
    ("combined (with reviewer) right-call %",
     lambda s: s["auto_review"]["combined_right_call_pct"], 99.0, False),
    ("SAR boundary recovery", lambda s: s["auto_review"]["sar_boundary_recovery"], "8/8", True),
    ("typology hit@3 %", lambda s: s["rag"]["typology_hit_at_3_pct"], 97.0, False),
    ("precedent agreement %", lambda s: s["rag"]["precedent_class_agreement_pct"], 97.0, False),
]


def refresh_pipeline_string(summary: dict) -> bool:
    """The gate owns the summary's top-level `pipeline` field: it is
    re-stamped from the layer registry (the source of truth) on
    every gate run. Before this, the field was written by nothing
    and quietly went stale at CAL_V1.2 after the CAL_V1.3 bump -
    the same orphan disease the auto_review block had, one level up.
    Returns True when the stored string had drifted."""
    sys.path.insert(0, str(ROOT))
    from agent.registry import pipeline_version
    current = pipeline_version()
    drifted = summary.get("pipeline") != current
    summary["pipeline"] = current
    return drifted


def check(summary: dict) -> list:
    failures = []
    for label, get, floor, absolute in CHECKS:
        try:
            value = get(summary)
        except Exception:
            failures.append(f"{label}: missing from scorecard")
            continue
        ok = value == floor if absolute else value >= floor
        if not ok:
            failures.append(f"{label}: {value} breaches floor {floor}")
    return failures


def main() -> int:
    summary = json.loads(SUMMARY.read_text())
    if refresh_pipeline_string(summary):
        SUMMARY.write_text(json.dumps(summary, indent=1))
        print(f"  pipeline string re-stamped from the registry: {summary['pipeline']}")
    failures = check(summary)
    for label, get, floor, _ in CHECKS:
        try:
            print(f"  {label}: {get(summary)} (floor {floor})")
        except Exception:
            print(f"  {label}: MISSING")
    if failures:
        print("REGRESSION GATE FAILED:")
        for f in failures:
            print(" -", f)
        return 1
    print("regression gate: all floors hold")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
