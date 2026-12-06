# Roadmap v3 — from hardened pipeline to proof-grade agentic system

Goal: a ready-made AML investigation agent that an AI engineer can put
in front of a serious lab (Anthropic, OpenAI, a Bretton-class fintech)
as end-to-end proof: agentic workflows, tool calling, MCP, agent
harness design, context engineering, LLM evaluation, monitoring and
site reliability, deployment — at more than one scale.

## Governing principles

Bretton AI's published doctrine, which this project already follows
and now makes explicit everywhere:

1. Prompting is not enforcement. A deterministic harness enforces the
   checklist; the LLM's judgment is allowed to be probabilistic,
   correctness is not.
2. Canonical numbers are computed deterministically, never narrated
   into existence. Every figure the LLM mentions must exist in the
   computed record (harness-verified citations).
3. The LLM proposes and narrates; the policy decides. Model-agnostic:
   any frontier or local model can be swapped behind the same harness.

From the two reference books (consulted per decision, chapter logged
in the work notes):

- *Designing Data-Intensive Applications* (Kleppmann) for every data
  decision: event-sourced state, idempotent operations, append-only
  logs, derived views rebuilt from source events.
- *Designing Machine Learning Systems* (Huyen) for every system
  decision: evaluation as a first-class pipeline stage, monitoring
  for drift and degradation, feedback loops treated as a liability
  unless labelled and gated.

## Workstreams, in build order

1. **MCP server** — the system's capabilities exposed as Model
   Context Protocol tools any agent host can call: `investigate_case`,
   `get_case_record`, `get_rag_context`, `run_auto_review`,
   `scan_data_quality`, `get_scorecard`. Stdio transport, schema'd
   inputs/outputs, errors as protocol errors, every call audit-logged.
2. **Agent harness with tool calling** — an LLM investigator that
   works a case by calling the MCP tools, while the harness enforces
   the investigation checklist (steps in order, no decision before
   evidence, no citation the record doesn't support). Per-step trace:
   tool, arguments, result hash, latency, harness verdict.
3. **Context engineering** — every LLM call's context is assembled by
   a documented builder with a token budget and a manifest (what went
   in, what was left out and why), recorded in the trace. Brief
   versions are evaluated like models are.
4. **LLM evaluations** — narration eval and semantic eval runnable
   against any OpenAI-compatible endpoint; scorecards versioned;
   regression gates wired into CI (agreement or right-call dropping
   below the recorded bar fails the build).
5. **Monitoring & SRE** — Prometheus-format `/metrics`, structured
   logs, health vs readiness split, an SLO + runbook document, and
   failure drills (kill mid-batch, corrupt a figure, drop the LLM)
   with the observed behaviour recorded.
6. **Scale** — a batch runner with bounded concurrency and
   backpressure over the WAL stores; measured at 151, 1,500 and
   15,000 cases (throughput, p50/p95 latency, queue depth), because
   "works on the bench" is not a scale claim.
7. **Deployment** — hardened containers (non-root, resource limits),
   Kubernetes manifests beside the compose stack, one-command deploy,
   CI running the full gate suite on every push.

## Definition of done for the programme

A fresh clone deploys in one command; an MCP host can drive a full
investigation; the harness trace shows every step enforced; the eval
gates hold the recorded numbers; the metrics endpoint and runbook
answer "is it healthy and what do I do when it isn't"; the scale
report shows three operating points with real measurements.
