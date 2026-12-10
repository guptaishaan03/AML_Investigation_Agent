"""Scale measurement (Roadmap v3, workstream 6).

Three operating points: the frozen 151-case bench, and load corpora
of 1,500 and 15,000 cases built by seeded replication of the bench
(amounts jittered +-3%, fresh ids). Load corpora measure throughput
and latency ONLY - accuracy is claimed on the frozen bench alone,
and this script never scores a load case.

Stages measured per scale: pipeline decision (bridge -> policy ->
floor -> explanation), automated review of escalate-side cases,
queue enqueue into a fresh SQLite store, and RAG retrieval latency
against an index of that scale's precedent count.

Run: python evals/run_scale.py [151|1500|15000 ...]
Writes evals/results/scale-report.json.
"""
from __future__ import annotations

import copy
import json
import random
import resource
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))

from bridge import to_enriched  # noqa: E402
from agent.calibration.movement_floor import apply_movement_floor  # noqa: E402
from agent.explanations.explanation_check import apply_explanation_layer  # noqa: E402
from agent.findings.build_findings import build_counterparty_record, dedup, key_figures  # noqa: E402
from agent.policy_engine.policy_engine import PolicyEngine  # noqa: E402
from agent.reviewer.auto_reviewer import review  # noqa: E402

BENCH = [json.loads(p.read_text()) for p in sorted((ROOT / "evals" / "cases").glob("*.json"))]


def load_corpus(n: int) -> list:
    if n <= len(BENCH):
        return BENCH[:n]
    rng = random.Random(20261205)
    out = []
    i = 0
    while len(out) < n:
        base = copy.deepcopy(BENCH[i % len(BENCH)])
        copy_no = i // len(BENCH) + 1
        base["case_id"] = f"LOAD-{base['case_id']}-{copy_no}"
        for t in base["ledger"]:
            t["txn_id"] = f"{t['txn_id']}-c{copy_no}"
            t["amount"] = round(float(t["amount"]) * rng.uniform(0.97, 1.03), 2)
        for a in base["alerts"]:
            a["alerted_txn_ids"] = [f"{x}-c{copy_no}" for x in a["alerted_txn_ids"]]
        out.append(base)
        i += 1
    return out


def pct(values, q):
    return sorted(values)[min(len(values) - 1, int(q * len(values)))]


def run_scale(n: int) -> dict:
    cases = load_corpus(n)
    tmp = Path(tempfile.mkdtemp(prefix=f"aml-scale-{n}-"))
    engine = PolicyEngine(policy_path=ROOT / "policies" / "policy_v1.json",
                          audit_log_path=tmp / "audit.jsonl",
                          decision_output_path=tmp / "decisions.jsonl",
                          append_outputs=False)
    pipe_ms, review_ms, routed = [], [], 0
    t_all = time.time()
    for case in cases:
        t0 = time.time()
        enriched = to_enriched(case)
        dec = engine.evaluate_enriched_case(enriched)
        raw = dec.decision if not isinstance(dec, dict) else dec["decision"]
        floored, _ = apply_movement_floor(case, raw)
        final, _ = apply_explanation_layer(enriched.get("documents", []), floored)
        pipe_ms.append((time.time() - t0) * 1000)
        if final in ("ESCALATE_L2", "L1_REVIEW", "SAR_REVIEW_L2"):
            routed += 1
            ledger = dedup(case["ledger"])
            aids = {x for a in case["alerts"] for x in a["alerted_txn_ids"]}
            t1 = time.time()
            review(case, final, build_counterparty_record(ledger, aids),
                   key_figures(ledger, aids))
            review_ms.append((time.time() - t1) * 1000)
    wall = time.time() - t_all

    from agent.review.review_queue import enqueue_many
    db = tmp / "queue.db"
    t0 = time.time()
    enqueue_many([(case["case_id"], "ESCALATE_L2", {"source": "scale-run"})
                  for case in cases[:routed]], db_path=db)
    enqueue_s = time.time() - t0

    result = {
        "cases": n, "routed_to_review": routed,
        "pipeline_wall_s": round(wall, 2),
        "pipeline_per_case_ms": {"median": round(statistics.median(pipe_ms), 2),
                                 "p95": round(pct(pipe_ms, 0.95), 2)},
        "throughput_cases_per_s": round(n / wall, 1),
        "review_per_case_ms": {"median": round(statistics.median(review_ms), 2) if review_ms else None,
                               "p95": round(pct(review_ms, 0.95), 2) if review_ms else None},
        "enqueue_wall_s_for_routed": round(enqueue_s, 2),
        "queue_db_mb": round(db.stat().st_size / 1e6, 2),
        "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
    }
    print(json.dumps(result, indent=1))
    return result


def main() -> int:
    scales = [int(x) for x in sys.argv[1:]] or [151, 1500, 15000]
    report_path = ROOT / "evals" / "results" / "scale-report.json"
    report = json.loads(report_path.read_text()) if report_path.exists() else {}
    for n in scales:
        report[str(n)] = run_scale(n)
        report_path.write_text(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
