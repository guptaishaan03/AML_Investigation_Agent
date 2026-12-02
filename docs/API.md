# API reference

Base: `http://localhost:8000` · Interactive docs at `/docs` (FastAPI).

| Endpoint | Method | Purpose |
|---|---|---|
| `/health` | GET | Liveness + readiness: `{"status": "ok", "policy_file_present": bool, "cases_file_present": bool}` |
| `/api/scorecard` | GET | The committed bench summary the UI header renders (pipeline version, cases, right-call %, record-pass %, missed/over counts, specificity, caveats) |
| `/api/cases?limit=N` | GET | Up to N demo cases (full enriched-case objects) for the picker |
| `/api/run` | POST | Run one investigation; body `{"enriched_case": {...}}` |
| `/api/run-stream` | POST | Same run as Server-Sent Events: `progress` events per pipeline step, then one `done` event carrying the same payload as `/api/run` |
| `/api/review-queue` | GET | Pending human-review items: `{"pending": [{queue_id, case_id, decision, status, history}]}` |
| `/api/review-queue/{queue_id}/review` | POST | Record a human review; body below |

## Run response (the contract the UI consumes — pinned by `tests/test_api_contract.py`)

```json
{
  "case_id": "…", "customer_id": "…",
  "validation_ok": true, "validation_errors": [],
  "policy_decision": {"decision": "ESCALATE_L2", "confidence": "…", "reasons": ["…"], "required_next_actions": ["…"]},
  "llm_justification": null,
  "llm_justification_meta": {"ok": false, "error": "…"},
  "risk_signals": { }, "behavior_signals": { },
  "case_record": {"flagged_count": 15, "flagged_total": 178330.94, "largest_flagged": 42000.0,
                  "groups": [{"group": "India · crypto", "count": 9, "total": 121000.0}]}
}
```

Decisions: `CLOSE_NO_ACTION` · `L1_REVIEW` · `ESCALATE_L2` · `SAR_REVIEW_L2`.
Escalate-side finals are also enqueued for human review (idempotent per case).
`llm_justification` is `null` when no LLM is attached — the decision and record
are complete without it.

## Review request

```json
{"action": "UPGRADED_TO_SAR", "reason_code": "SAR_WARRANTED_PATTERN",
 "reviewer": "Demo Reviewer", "note": ""}
```

Actions: `CONFIRMED` · `UPGRADED_TO_SAR` · `DOWNGRADED_TO_L1` ·
`CLOSED_WITH_EXPLANATION`. Reason codes: `SAR_WARRANTED_PATTERN`,
`SAR_WARRANTED_AMOUNT`, `CONFIRMED_AS_ESCALATED`, `INSUFFICIENT_EVIDENCE`,
`DOCUMENTED_EXPLANATION`, `DUPLICATE_OR_SYSTEM_ALERT`, `OTHER` (requires a note).
Unknown actions/reason codes return HTTP 400 — the vocabulary is enforced by the
queue, not by the UI.
