"""Export recorded review dispositions as evaluation data.

AI Engineering Ch. 10's loop, made literal: every disposition the
reviewer records in the queue becomes a labelled row future benches
and rule changes are judged against - case, pipeline decision,
reviewer action, reason code, final decision, and the bench's
expected disposition where one exists. Yesterday's judgments are
tomorrow's test set; this is the pipe that carries them.

Run after the bench queue has recorded reviews (run_eval.py enqueues;
the API's auto-review or run_auto_reviews records verdicts):
  python evals/export_dispositions.py
Writes evals/results/dispositions.jsonl.
"""
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> None:
    # Bench dispositions are recorded in the bench queue DB (the one
    # run_eval.py enqueues into and the API's bench endpoints read).
    bench_db = ROOT / "evals" / "results" / "review_queue.db"
    cases = {}
    for p in sorted((ROOT / "evals" / "cases").glob("*.json")):
        c = json.loads(p.read_text())
        cases[c["case_id"]] = c
    conn = sqlite3.connect(str(bench_db))
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT * FROM review_events WHERE event_type != 'ENQUEUED' ORDER BY recorded_at").fetchall()
    out = []
    for r in rows:
        payload = json.loads(r["payload_json"] or "{}")
        case = cases.get(r["case_id"], {})
        out.append({
            "case_id": r["case_id"],
            "queue_id": r["queue_id"],
            "action": r["event_type"],
            "reason_code": payload.get("reason_code"),
            "reviewer": payload.get("reviewer"),
            "layer_version": payload.get("layer_version"),
            "final_decision": r["decision"],
            "expected": (case.get("expected") or {}).get("decision"),
            "recorded_at": r["recorded_at"],
        })
    dest = ROOT / "evals" / "results" / "dispositions.jsonl"
    dest.write_text("\n".join(json.dumps(o) for o in out) + ("\n" if out else ""))
    agree = sum(1 for o in out if o["expected"] and o["final_decision"] == o["expected"])
    print(f"exported {len(out)} dispositions to {dest} "
          f"({agree} match the bench's expected disposition)")


if __name__ == "__main__":
    main()
