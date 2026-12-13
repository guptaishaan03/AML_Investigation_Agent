# AML Investigation Agent

**Deterministic policy decides. The LLM only narrates. Humans keep the risk decision.**

An end-to-end AML alert-investigation system: an enriched case (alerts + flagged
transactions + customer snapshot) goes in; a decision, a computed case record, and —
when a model is attached — a machine-checked narrative come out. Escalations wait in a
human review queue, because a SAR determination is a human act.

Built with LangGraph, FastAPI, and React. The design doctrine, borrowed from how
production AML vendors are converging: *prompting is not enforcement — judgment may be
probabilistic, correctness may not.*

This project is built under a standing ideology — own it end to end, adoption is the
bar, honest measured numbers, operate a level above your own:
[docs/PROJECT_IDEOLOGY.md](docs/PROJECT_IDEOLOGY.md).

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

Two further benches, because one number is never the whole story: a
**counterparty-noise bench** (every frozen case re-run with +6/+14/+28
noise counterparties) stays flat at 99.3% combined with zero missed
escalations at every level — published vendor benches show accuracy
collapsing as counterparty counts grow; this one was built to be
attacked exactly there. And a **fresh unseen holdout** (36 cases from
the same generators under a new seed, never tuned against) scores
36/36 — stated with its limit: same scenario families, new values,
so it proves the system is not overfit to the frozen cases' numbers,
not that it knows new typologies.

## Product v2 — the engineered second line

Three systems-grade additions, each measured the same way as the core:

- **Automated L2 reviewer** (`agent/reviewer/`, AUTO_REVIEW_V2) — there is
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

## The wider system

- **Detection** (`agent/detection/`) — the system also writes its own
  alerts from raw ledgers (~23 detectors under a strict leakage rule:
  detection may never read the alerts, documents, or expected outcomes
  it is meant to reproduce). Detection-fed end-to-end accuracy is
  **96.0%**, and two detector iterations that raised recall while
  hurting decisions were reverted on measurement — the decision is
  the product, not the alert count ([docs/DETECTION.md](docs/DETECTION.md)).
- **MCP server + agent harness** — the investigation pipeline is
  exposed as 8 MCP tools with declared risk annotations, and an
  agent harness drives an LLM through them under enforcement: fixed
  step order, summaries must state the pipeline's own decision, and
  every cited figure is verified against the record (invented
  numbers are rejected and the model must correct them). Tool calls
  run behind deadlines and a circuit breaker; case text is
  datamarked so embedded instructions read as data, and injection
  tests pin that they move nothing.
- **Model-risk validation** — the reviewer programme is documented
  the way SR 11-7 expects: inventory, conceptual soundness, ongoing
  monitoring, outcomes analysis (reviewer-vs-expected Cohen's
  κ = 0.942), a designed human audit sample (69 of 104 routed
  verdicts), and an appeal/override path — with the one unmeetable
  demand stated plainly: builder and validator are the same hand
  here, so validation is not independent
  ([docs/VALIDATION.md](docs/VALIDATION.md)).
- **Tamper-evident audit** — the append-only log is hash-chained
  and its head is anchored outside the database, so even a full
  rewrite-and-rehash forgery fails verification. Input-distribution
  drift is monitored by PSI per input feature; on a drift alarm the
  runbook's first move is to check the data contract, not retune.
- **Scale** — ~690 cases/second single-process, flat across two
  orders of magnitude; retrieval over 15,000 documents at 647 ms
  after exact sparse/two-pass optimizations (rankings proven
  identical). Retrieval stays the safe bottleneck by design: it is
  evidence only, never a decision input ([docs/SCALE.md](docs/SCALE.md)).
- **The System Design Map** ([docs/SYSTEM_DESIGN_MAP.md](docs/SYSTEM_DESIGN_MAP.md))
  — the whole system re-derived section by section from *Designing
  Data-Intensive Applications*, *Designing Machine Learning
  Systems*, and practitioner sources: ten sections, each researched,
  applied, measured, and audited, several re-verified against second
  and third source passes. 159 tests; a CI regression gate floors
  every headline number on every push.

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
  → movement floors CAL_V1.3           (raise-only: fast in-and-out money escalates)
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
| `tests/` | 159 tests: scorer gates, audit chain, twin pairs, drift, harness, MCP contract, FE↔BE API contract |
| `mcp_server/` | The pipeline as 8 MCP tools with declared risk annotations, every call trace-logged |
| `Generate_Data/` | The original synthetic case generator and demo cases |

## Status

The deterministic pipeline, bench, detection layer, automated reviewer, UI, MCP
server, and one-command deployment are complete and verified from a clean clone
(`python scripts/preflight.py` runs the whole battery). Open, honestly: the scored
LLM narration eval (the harness itself is live-proven; the scored run waits on API
quota), and the fact-extraction bake-off's final round, in progress in
[docs/EMBEDDER_BAKEOFF.md](docs/EMBEDDER_BAKEOFF.md).
