# Deployment

## Option 1 — Docker Compose (the demo path)

```bash
docker compose up --build
```

- UI → http://localhost:5173
- API → http://localhost:8000 (health: `/health`, interactive docs: `/docs`)
- The frontend waits for the API healthcheck before starting.
- Runtime state (audit log, review queue, run outputs — all under
  `agent/eval_results/`) persists in the named volume `api_state` across restarts.
  `docker compose down -v` wipes it.

## Option 2 — Native (no Docker)

```bash
# API
python3 -m venv .venv && .venv/bin/pip install -r api/requirements.txt
.venv/bin/uvicorn api.main:app --port 8000

# UI (production build)
cd frontend && npm ci && npm run build
npx serve -s dist -l 5173        # or: npm run dev  for the dev server
```

Verified from a clean clone: fresh venv install → 53 tests pass → production
frontend build → API + UI serve → a full investigation run returns a decision,
a case record, and (on escalation) a review-queue entry.

## Environment variables

| Variable | Used by | Default | Purpose |
|---|---|---|---|
| `VITE_API_BASE_URL` | frontend (build time) | `http://localhost:8000` | Where the UI sends API calls. Rebuild the frontend to change it. |
| `CORS_ORIGINS` | API | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated origins allowed to call the API. |
| `AML_AUDIT_DB` | API/worker | `agent/eval_results/investigation_runs.db` | Append-only audit log location. |
| `AML_REVIEW_DB` | API/worker | `agent/eval_results/review_queue.db` | Review-queue event store location. |

## Attaching an LLM (optional)

The system is complete without one. To enable narratives, run a local
OpenAI-compatible server (LM Studio) with a model loaded and start the API on the
same machine; the justification node picks it up automatically. Without it, runs
return `llm_justification: null` and the UI shows an explicit *not generated*
state — no placeholder text is ever fabricated. Score the narrative layer with
`python evals/run_llm_eval.py`.

## Production notes

- Put the API behind a reverse proxy with TLS; set `CORS_ORIGINS` to the real UI
  origin and rebuild the frontend with the real `VITE_API_BASE_URL`.
- The demo case set is synthetic; a production deployment swaps
  `Generate_Data/enriched_cases/` for the institution's own case feed — the API
  contract (`docs/API.md`) is the integration surface.
- State is SQLite by design at this scale (audit log + review queue); both stores
  are append-only event logs, so migrating them is a copy, not a conversion.

## Verifying a deployment (Roadmap v3)

Starting is not deploying. After either option above, run the
preflight battery — it re-proves tests, the eval numbers and their
regression gate, storage and registry invariants, API readiness,
and the MCP server over the wire:

```bash
python scripts/preflight.py
```

Operational endpoints once running:

- `GET /health` — liveness only.
- `GET /health/ready` — readiness: storage integrity, registry
  drift, RAG index, regression gate (see docs/RUNBOOK.md).
- `GET /metrics` — Prometheus exposition (traffic + invariants).
- MCP server (stdio): `python -m mcp_server.server` — point any MCP
  host at it; start with its `list_cases` tool.

## Configuration (environment)

| Variable | Purpose |
|---|---|
| `CORS_ORIGINS` | Comma-separated UI origins allowed to call the API |
| `VITE_API_BASE_URL` | Frontend build-time API base (default `http://localhost:8000`) |
| `AML_LLM_BASE` / `AML_LLM_MODEL` / `AML_LLM_API_KEY` | Optional LLM endpoint for narration and semantic extraction (LM Studio by default; any OpenAI-compatible endpoint) |
| `AML_EMBED_ENDPOINT` | Optional OpenAI-compatible embedding endpoint for the RAG index |
| `AML_RERANK_MODEL` | Optional cross-encoder reranker for the evidence pack (off by default; measured worse than the fact fusion it would sit on) |
| `AML_REVIEW_DB` / `AML_AUDIT_DB` | Override store locations |

No configuration is required for the deterministic core: with zero
environment set, the system decides, reviews, retrieves (offline
embedder + shipped semantic cache), and serves — LLMs only narrate
and extract meaning-factors, and both degrade gracefully to absent.
