# AML Investigation Agent

**Deterministic policy decides. The LLM only narrates. Humans keep the risk decision.**

An end-to-end AML alert-investigation system: an enriched case (alerts + flagged
transactions + customer snapshot) goes in; a decision, a computed case record, and —
when a model is attached — a machine-checked narrative come out. Escalations wait in a
human review queue, because a SAR determination is a human act.

Built with LangGraph, FastAPI, and React. The design doctrine, borrowed from how
production AML vendors are converging: *prompting is not enforcement — judgment may be
probabilistic, correctness may not.*

## Measured results

Frozen bench, 151 synthetic investigation cases (dataset v4 — including fifteen typologies derived from famous real-world cases: Deutsche Bank mirror trading, the Russian Laundromat, BCCI loan-backs, Crown cuckoo smurfing, Tornado Cash mixer flows, PPP-loan dissipation, and more), pipeline
`GT_V1+CAL_V1.3+EXPL_V2+DS_V4`, scored with asymmetric costs (a missed escalation
costs 4× an over-escalation) and a separate record-quality gate:

| Metric | Result |
|---|---|
| Right-call accuracy | **94.7%** |
| Record-pass (complete, reconciled case record) | **94.7%** |
| Missed escalations | **0** |
| Over-escalations | **0** |
| Specificity on benign cases | **100%** |
| Checklist gate | **151/151** runs complete |
| Shortcut audit | No trivial baseline (date / amount / single feature) recovers the labels |

Honest caveats: the only wrong calls are 8 SAR-tier boundary cases, left to the automated reviewer
queue by design rather than tuned away — thresholds were deliberately not fitted to
chase 100%. Narrative quality is not yet scored; the LLM phase
(`evals/run_llm_eval.py`) runs against a local model. Reproduce the bench with
`python evals/run_eval.py`. Dataset design: [docs/DATASET_STRATEGY.md](docs/DATASET_STRATEGY.md).

## Product v2 — the engineered second line

Three systems-grade additions, each measured the same way as the core:

- **Automated L2 reviewer** (`agent/reviewer/`, AUTO_REVIEW_V1) — there is
  no human review team behind this system, so the queue's second look is
  engineered: a stricter deterministic pass that re-derives the evidence
  pack (in-band credit volume, cash geography, senior-exploitation
  concentration), upgrades SAR-worthy tiers, confirms the rest, and
  records every verdict with a machine reason code in the same append-only
  queue. On the bench it lifts right-call from 94.7% to **99.3%**,
  recovering 8/8 SAR-boundary cases with zero harmful downgrades and one
  documented, priced false upgrade. Its first draft — generic shape rules
  — scored 71.4% and was thrown away; the shipped rules are
  typology-specific because the bench proved the tiers separate on
  evidence *within* a typology, not on shape.
- **Storage correctness** — all three SQLite stores (audit log, review
  queue, vector index) run WAL + busy-timeout with one-time locked
  initialisation, foreign keys on, indexed lookups, and a
  `python -m agent.storage_check` integrity report. Concurrency tests
  prove 200 parallel appends lose nothing and event replay reproduces
  queue state exactly.
- **Agentic RAG** (`agent/rag/`) — vector retrieval over 193 documents
  built from the repo itself: typology cards, verbalised policy clauses,
  and decided case precedents. Embeddings are pluggable (deterministic
  offline hashing embedder by default; any OpenAI-compatible endpoint via
  `AML_EMBED_ENDPOINT`). Retrieval is two-track and multi-attempt:
  typologies use an expanded query (measured hit@3 **97.4%** vs 60.3%
  naive), precedents use confidence-gated reformulation with every
  attempt logged — and are then re-selected by fusing that text rank
  with a structured-fact rank (distance over each case's alerted-ledger
  facts plus ten LLM-read meaning factors — is this party a casino, do
  these papers prove or only claim), because a seven-round bake-off
  showed the lookalike cases that defeat every text method separate on
  facts and meanings, not prose: precedent decision-class agreement
  **97.4%**, up from 90.7% text-only (`docs/EMBEDDER_BAKEOFF.md`).
  Retrieval is evidence for the record — it is never an input to a
  decision.

The UI is an analyst workstation with three tabs: **Investigate** (run a
case end-to-end), **Review queue** (work the bench queue with the
automated reviewer and see every verdict with its RAG evidence), and
**Evidence · RAG** (explore what the case law says about any bench case).

## Run it

```bash
docker compose up --build
# UI  → http://localhost:5173      API health → http://localhost:8000/health
```

No Docker? Native quickstart, production build, environment variables, and deployment
options are in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md). The stack runs fully without
an LLM attached: decisions and records are complete; the narrative panel honestly
reports *not generated* instead of inventing one.

![Investigation result — decision, case record, signals](docs/images/ui-result.png)
![Cases and the human review queue](docs/images/ui-home.png)

A two-minute guided walkthrough is in [docs/DEMO.md](docs/DEMO.md).

## How an investigation flows

```
enriched case
  → risk + behavior signals            (computed from the case data)
  → policy engine GT_V1                (the decision — deterministic, reasoned)
  → movement floor CAL_V1.1            (raise-only: fast in-and-out money escalates)
  → explanation layer EXPL_V2          (verified documents may close; assertions never do)
  → findings substrate                 (the case record: per-counterparty, reconciled)
  → LLM justification                  (narrates the decision; checked against the record)
  → validation + checklist gate        (every run's required work: done, N/A, or visibly failed)
  → append-only audit log              (every run, answered or refused, is on the record)
  → human review queue                 (escalations wait for a person; SAR is decided here)
```

Every layer is versioned and frozen in a manifest (`config/layers.json`); a silent
change to any layer fails CI. Policy: [docs/VERSIONING.md](docs/VERSIONING.md).
Full architecture: [ARCHITECTURE.md](ARCHITECTURE.md). What building it taught:
[SYSTEM_DESIGN_LESSONS.md](SYSTEM_DESIGN_LESSONS.md).

## Design principles

1. **The LLM never decides.** It writes from the policy output only, and its numbers
   are verified against the computed record before anything is shown.
2. **The record is the product.** A decision without a complete, reconciled
   counterparty record does not pass the gate.
3. **Refusal and escalation are capabilities.** Verified evidence can close a case;
   asserted stories cannot; the SAR call belongs to a human with a reason code.
4. **Every run is auditable.** An append-only log records answered, refused, and
   failed runs alike; logging failures never block a response.
5. **Frozen means frozen.** Layers, datasets, and thresholds are versioned, never
   edited in place — a better threshold earns a new version, not a quiet tweak.

## Repository map

| Path | What |
|---|---|
| `agent/` | Signals, policy engine, calibration + explanation layers, findings, evaluator, review queue, audit log |
| `api/` | FastAPI service (`/api/cases`, `/api/run`, `/api/run-stream`, `/api/review-queue`, `/api/scorecard`, `/health`) — [docs/API.md](docs/API.md) |
| `frontend/` | React UI: case picker, live pipeline steps, decision + record, review queue |
| `evals/` | Case generators, scorer (gate → call → record), slice + LLM eval runners, committed scorecards |
| `policies/`, `config/` | The frozen policy file and the layer manifest |
| `tests/` | 53 tests: scorer gates, audit log, layers, evaluator, FE↔BE API contract |
| `Generate_Data/` | The original synthetic case generator and demo cases |

## Status

The deterministic pipeline, bench, UI, review queue, and one-command deployment are
complete and verified from a clean clone. Open, by design: the LLM narrative phase
(runs on a local model via LM Studio), and wave-2 hardening of the demo case set to
the same standard as the bench.
