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
