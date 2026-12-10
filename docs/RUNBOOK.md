# Runbook — operating the AML Investigation Agent

The three questions an operator must be able to answer at 3 a.m.,
and where each answer lives:

| Question | Where | What "good" looks like |
|---|---|---|
| Is it up? | `GET /health` | `status: ok` |
| Is it *correct*? | `GET /health/ready` | `ready: true` — storage integrity ok, registry drift `[]`, RAG index present, regression gate passing |
| What is it doing? | `GET /metrics` | traffic counters moving, queue gauge sane, drift 0, gate 1 |

Liveness (`/health`) deliberately checks nothing downstream: an
orchestrator must never restart a healthy process because a
dependency is unhealthy. Readiness (`/health/ready`) is the strict
one — it re-proves the system's invariants on every call.

## Service-level objectives

- **Decision correctness (the product SLO).** The regression gate's
  floors are the SLO: gate pass 100%, missed escalations 0, combined
  right-call ≥ 99%, precedent agreement ≥ 97%. A breach is not a
  "quality dip"; it is an incident, because in AML a missed
  escalation is the failure the whole system exists to prevent.
- **Availability.** 99.9% of investigation requests complete without
  a 5xx over a rolling 30 days (demo-scale: tracked via
  `aml_http_requests_total` by status).
- **Queue freshness.** The review queue's pending count
  (`aml_review_queue_pending`) trends to zero after each reviewer
  run; items the reviewer cannot resolve stay STILL_PENDING and are
  counted, never silently dropped.
- **Trace completeness.** Every LLM call and tool call writes a
  trace row. A run with no trace is treated as a run that did not
  happen.

## Alerts (wire these to the gauges)

1. `aml_regression_gate_passing == 0` — a deploy or a data change
   broke a floored number. Page. Roll back first, diagnose second.
2. `aml_registry_drift_problems > 0` — code and manifest disagree:
   someone changed a governed constant without the registry ritual.
   Page during work hours.
3. `/health/ready` returns 503 with `storage.* == false` — a store
   failed integrity or grew a foreign-key violation. Page. Do not
   let the reviewer run against a corrupt queue.
4. `aml_review_queue_pending` rising across two reviewer runs —
   cases are arriving faster than the reviewer resolves them, or
   the reviewer's evidence cross-check is (correctly) refusing.
   Check the trace for AUTO_EVIDENCE_MISMATCH before assuming load.
5. Input drift: `evals/run_drift_check.py` (or the scheduled
   equivalent) reports a feature over PSI 0.25 against the live
   feed's own recent baseline. Do NOT retune rules first — drift
   is a data-contract question before it is a model question.
   Check the upstream feed for a schema or population change
   (docs/DATA_CONTRACT.md), and read the alarm by feature:
   dq_flag_count moving means the feed's quality changed;
   mean_log_amount or counterparty_count moving means the
   population changed. Small batches inflate PSI — confirm on a
   batch of hundreds before acting.

## Incident playbooks

**"The numbers dropped."** Run `python evals/check_scorecard.py` —
it names the breached floor. Then `git log` the scorecard and the
layers manifest: correctness changes in this system are supposed to
arrive as version bumps (a new CAL/EXPL/policy version with a
re-baselined bench), never as silent edits. If the manifest moved
without a version bump, that is the incident.

**"A case was decided wrong."** Pull the case's trace rows
(harness trace, MCP trace, audit log — all keyed by case_id). The
audit log's `input_hash` + `policy_version` reproduce the decision
exactly; the reviewer's evidence pack shows the figures it
recomputed. If the figures disagree with the pipeline's, the
reviewer will already have refused (STILL_PENDING) — a decided case
with mismatched figures means a layer was bypassed, which the
registry drift check should have caught; check it.

**"The LLM wrote something wrong."** Expected, and contained by
design: narration is graded (Evaluator-lite / harness citation
checks), and the decision never came from the LLM. Pull the call's
trace row (prompt hash, model, latency) and the context manifest to
see exactly what the model was shown. Fix the context or the
checks — never "fix" it by letting the model decide.

**"Storage feels off."** `python -m agent.storage_check` — WAL mode,
integrity, foreign keys, row counts for all three stores. The
stores are append-only; a count going *down* is corruption or a
bug, never normal operation.

## Design grounding

Fault vs failure, replication and durability trade-offs: *Designing
Data-Intensive Applications* (Kleppmann). Monitoring the model and
the data, not just the service: *Designing ML Systems* (Huyen).
Enforcement over prompting: Bretton AI's published doctrine. Every
governed constant lives in `config/layers.json`; if it is not in
the registry, it is not governed.
