# Architecture — AML Investigation Agent

## The one-sentence design
A deterministic pipeline decides; an LLM narrates; humans keep the risk
decision. Every number in the system is computed, never narrated — the
narrative is *bound* to the computed record and machine-checked against it.

## Pipeline (layer order is part of the version — see docs/VERSIONING.md)

```
enriched case
  │
  ├─ Tool 1: risk signals ──────┐
  ├─ Tool 2: behavior signals ──┤  (strict schemas, fail fast on bad input)
  │                             ▼
  ├─ Policy engine (GT_V1) ── deterministic decision + reasons + debug signals
  │
  ├─ Movement floor (CAL_V1.1) ─ raise-only: pattern + consolidation-and-out
  │                              signature may not close (min ESCALATE_L2)
  ├─ Explanation layer (EXPL_V1) ─ verified documents may downgrade
  │                              L1/ESCALATE_L2 to CLOSE; asserted explanations
  │                              never count; SAR is never auto-downgraded
  ├─ Findings substrate ─────── per-counterparty record + canonical figures,
  │                              computed from the de-duplicated ledger
  ├─ LLM justification ──────── narrative written ONLY from the policy output
  │                              and findings (the LLM never decides)
  ├─ Evaluator-lite ─────────── deterministic checks on the narrative:
  │                              format, groundedness (no invented numbers; no
  │                              real number attached to the wrong party),
  │                              completeness, trajectory
  ├─ Audit log ──────────────── append-only record of every run (input hash,
  │                              layer versions, decisions + bases, validation)
  └─ Review queue ───────────── every escalate-side final goes to a human;
                                 SAR-tier assignment happens here, with
                                 reason codes (event-sourced, append-only)
```

## Components

| Component | Path | Responsibility |
|---|---|---|
| Signal tools | `agent/tools/` | Strict, deterministic extraction of risk/behavior signals from the enriched case |
| Policy engine | `agent/policy_engine/` | Rule blocks → decision (CLOSE_NO_ACTION / L1_REVIEW / ESCALATE_L2 / SAR_REVIEW_L2), confidence, reasons |
| LangGraph | `agent/graph/` | Orchestrates tools → policy → LLM justification → validation |
| Movement floor | `agent/calibration/` | Calibration layer CAL_V1.1 (see scorecard v4) |
| Explanation layer | `agent/explanations/` | Explanation layer EXPL_V1 (see scorecard v3) |
| Findings | `agent/findings/` | The record: per-counterparty counts/totals + key figures |
| Evaluator | `agent/evaluator/` | Deterministic justification checks (Chunk 7) |
| Audit log | `agent/audit/` | Append-only `investigation_runs` (SQLite) |
| Review queue | `agent/review/` | Event-sourced L1→L2 human queue + reason codes |
| Registry | `agent/registry.py`, `config/layers.json` | Layer manifest + drift detection |
| API | `api/main.py` | FastAPI: cases, run (+streaming), review queue |
| Frontend | `frontend/` | React UI for running cases |

## Evaluation system (the part most agent projects don't have)
- **Dataset** (`evals/cases/`, DS_V1, 67 cases): enriched investigation cases —
  customer snapshot + alert + 30-day ledger + history + documents + expected
  decision + expected record. Generated, never borrowed: no public dataset
  contains the transactions + customer + outcome join (see
  `docs/DATASET_STRATEGY.md`). Labels are policy decisions, not pattern flags;
  a shortcut audit (trivial baselines) runs in CI and must not recover the label.
- **Scorer** (`evals/scorer.py`): Gate (totals reconcile) → Call (asymmetric:
  missed escalation −1, over-escalation −0.25) → Record (counterparty match;
  pass = right call AND record ≥ 0.8).
- **Bridge** (`evals/bridge.py`): converts eval cases to the engine's enriched
  format with the original generator's semantics; provably never reads the label.
- **Scorecards** (`evals/results/`): v1 58.2% right-call / 0% record-pass →
  v4 88.1% / 88.1%, missed 0, over 0, specificity 100%. Each version documents
  the diagnosed failure class that the next layer fixed.

## Design principles (enforced, not aspirational)
1. **Prompting is not enforcement.** Anything that must happen lives in
   structure — gates, floors, checklists, schemas — not in a prompt.
2. **Judgment may be probabilistic; correctness may not.** The LLM writes
   language; figures, decisions, and records are deterministic code.
3. **The record is the product.** Audit log and findings exist before any
   narrative does; the narrative is checked against them.
4. **Layers are frozen and versioned.** A scored policy/dataset is never
   edited in place; drift between code and manifest fails CI.
5. **Humans keep the risk decision.** The machine escalates enriched cases;
   SAR determination is a human act with a reason code.

## Roadmap
- **LLM phase (next):** run the LangGraph LLM justification node (LM Studio)
  across the full eval set and grade every narrative with Evaluator-lite at
  scale — groundedness/completeness/trajectory rates become scorecard v6.
  Until then, all scored results are decision-and-record only.
- **Dataset v2 (done, DS_V2):** 10+ counterparty cases, multi-alert clusters,
  and the adversarial cover-story slice — all at 100% right-call/record-pass in
  scorecard v6; the only remaining errors are the 8 known SAR-boundary cases.
- **Checklist gate (Chunk 2 of the original plan):** required-work checklist
  (done / N-A / visibly-failed + totals reconciliation) inside the graph.
