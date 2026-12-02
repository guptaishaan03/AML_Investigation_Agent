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

Frozen bench, 91 synthetic investigation cases (dataset v2), pipeline
`GT_V1+CAL_V1.1+EXPL_V2+DS_V2`, scored with asymmetric costs (a missed escalation
costs 4× an over-escalation) and a separate record-quality gate:

| Metric | Result |
|---|---|
| Right-call accuracy | **91.2%** |
| Record-pass (complete, reconciled case record) | **91.2%** |
| Missed escalations | **0** |
| Over-escalations | **0** |
| Specificity on benign cases | **100%** |
| Checklist gate | **91/91** runs complete |
| Shortcut audit | No trivial baseline (date / amount / single feature) recovers the labels |

Honest caveats: the only wrong calls are 8 SAR-tier boundary cases, left to the human
queue by design rather than tuned away — thresholds were deliberately not fitted to
chase 100%. Narrative quality is not yet scored; the LLM phase
(`evals/run_llm_eval.py`) runs against a local model. Reproduce the bench with
`python evals/run_eval.py`. Dataset design: [docs/DATASET_STRATEGY.md](docs/DATASET_STRATEGY.md).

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
