# The case-file data contract

The case file is a source system this project does not control: in
production it is an export from someone else's core banking system,
and source schemas change. This contract is the declared half of
that relationship; `agent/data_quality.py` is the enforcement half
(it scans every case for the standard corruption classes and flags
them before anything decides).

## Compatibility mode

**BACKWARD, additive-only** (Confluent discipline): a new reader
must read old case files; new fields may be added as optional;
no field is ever renamed, retyped, or removed in place. A breaking
change requires a new schema version and a migration window, and
is a registry event, not a quiet edit. The same mode governs the
audit-log row shape and the MCP tool schemas.

## Required shape (schema CASE_V1)

- `case_id` (string, required, unique per case)
- `customer` (object, required): `type`, `occupation`,
  `risk_rating`, `monthly_inflow` — the profile the policy reads
- `ledger` (list, required): rows of `txn_id`, `date`
  (ISO, valid calendar date), `direction` ("credit" | "debit"),
  `amount` (positive number), `counterparty`, `description`
- `alerts` (list, may be empty for detection-fed runs): each with
  `scenario` and `alerted_txn_ids` referencing ledger rows
- `documents` (list, may be empty): `type`, `summary`,
  `verification_status` — only verified documents may support a
  downgrade; asserted text never counts (EXPL_V2)
- `review_period` (object): the valid-time window of the case —
  `start`, `end`
- `history` (object): prior alert counts; carries NO prior-period
  activity baseline (the documented dormant-reactivation gap lives
  here, and it is a data gap, not a detector gap)

## The two time axes (bitemporal discipline)

Every decision can be re-asked as-of-as-was because both axes are
stamped and neither is ever rewritten:

- **Valid time** — when the facts were true in the world: the
  case's `review_period` and the ledger's transaction dates.
- **Transaction time** — when the system knew it: `recorded_at` on
  every decision-store row and audit-log row.

A correction or a late transaction never edits history: it
produces a new input hash and a new decision row that supersedes
the old one (the decision store is Type 2 in Kimball's terms; the
review queue is an accumulating snapshot whose milestone timestamps
fill in as the case advances).

## Untrusted content

`description`, `counterparty`, and document `summary` are
attacker-influenceable text. They are data, never instructions:
the deciding layers are deterministic code that cannot read them
as commands, detection may not read documents at all (the leakage
rule), and the context builder datamarks this text before any
model sees it (see `docs/SYSTEM_DESIGN_MAP.md`, Section 6).
