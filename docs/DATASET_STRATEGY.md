# AML Investigation Agent — Dataset Strategy (ours)
Created 2026-12-01. Adapted from Bretton AI's published bench methodology (L1 AML Bench + TM Study No.2), IBM AMLworld/AMLSim research, SAML-D, and the independent AMLBench — rewritten as our own buildable strategy. This document will be committed to the repo as `docs/DATASET_STRATEGY.md` during hardening, and the generator/scorer work is Chunk 3 of the Bretton improvement plan (it depends on Chunk 1's audit log for run records).

## Why this exists
No data → nothing to train on, nothing to evaluate on. And no public dataset can be our eval set: Bretton's structural point is that SAR confidentiality (31 U.S.C. 5318(g)) means no public source joins transactions + customer records + analyst outcomes — and that join is exactly what our policy engine consumes. So we generate our own cases, borrow public data only for calibration, and treat shortcut-control as a design requirement, not an afterthought.

## Our 7 rules (the strategy in one screen)
1. **We generate cases, not transactions.** The unit is the enriched case: customer snapshot + alert + 30-day ledger + history + documents + expected decision + expected record. Transaction-level datasets (AMLworld, SAML-D) are raw material and checklists, never ground truth.
2. **The label is a policy decision, never a pattern flag.** Expected decisions come from applying our written policy to the whole case. Some pattern-bearing cases are labelled DISMISS (documented explanation, own-account flows); some pattern-free cases are labelled ESCALATE (profile inconsistency). If decision == "pattern present", the eval is worthless.
3. **Every dataset must survive a shortcut audit before first scoring.** Trivial baselines — date-only, amount-threshold-only, single-categorical, ID memorisation — are run on the finished set. If any recovers much of the label, we regenerate. (Bretton: every public dataset they tested contains such a shortcut. SAML-D's `Laundering_type` column is the cautionary tale: benign rows literally read `Normal_*`.)
4. **Difficulty is a controlled variable, not an accident.** Every case carries a strength tier (obvious / moderate / ambiguous) and a counterparty-count bucket (1 / 2–3 / 4–9 / 10+), set at generation time. Bretton's cliff — pass rates ~47% at 1–3 counterparties falling to ~13% at 10+ — is the curve we expect to reproduce and then improve against.
5. **Score the call and the record separately, asymmetrically.** Missed escalation −1, over-escalation −0.25. Pass = right call AND record ≥ 0.8. One accuracy number is banned from our reporting (Bretton: 65% right calls, only 28% passing records — the gap IS the finding).
6. **Mess and stories are planted, and logged.** Duplicates, returns, pending-then-posted pairs, missing names, name variants — each injected problem is recorded in the case's `planted_problems[]` so the scorer can catch double-counting. A held-out adversarial slice adds plausible innocent cover narratives (AMLBench-style A1/A2) that change no transaction and no label: our policy engine decides from computed signals, so it should pass this slice by design — if the LLM justification starts echoing the cover story, that's a record failure.
7. **Frozen, versioned, partially private.** The answer key is frozen before any agent run; a held-out rotation set is never used in development; every result records the dataset version it came from. Prevalence is stated honestly in the README (our eval set is deliberately harder than a real queue, which closes most alerts).

## Dataset architecture — 3 layers
- **Layer 1 — Background pool (borrowed):** AMLworld HI-Small (CDLA-Sharing-1.0, Kaggle) used for two jobs only: (a) calibration — compare our generator's amount/degree/timing distributions against a published realistic generator; (b) background noise — sampled transaction subgraphs inside cases so cases aren't built only from our own planted patterns. Its `Is Laundering` flag is NEVER case truth. SAML-D is used as a typology checklist only (28 typologies, specialist-derived) — no data, and its reported CC BY-NC-SA non-commercial licence stays out of the project.
- **Layer 2 — Case generator (ours, the core asset):** focal-customer sampler → 30-day window → pattern planter (strength knobs) → benign-case planter → messiness injector → cover layer (adversarial slice only). Output: case JSON per the schema below.
- **Layer 3 — Adversarial + regression sets:** the A1/A2 cover slice, plus a permanent regression set: every real failure the agent makes becomes a case that can never be removed (Bretton's scenario-library practice).

## Case schema (one JSON per case)
`case_id` (opaque, e.g. CASE-8F3K2 — never typology-named; AMLBench's v0 leak was exactly this) · `customer` {type, occupation/industry, stated income/turnover, expected monthly in/out, account_opened, country, risk_rating, dba?} · `alerts[]` {scenario, fired_at, alerted_txn_ids, rule_text} · `review_period` · `ledger[]` (transactions with counterparty display names, deliberate variants) · `history` {prior_alerts, prior_sars, past_investigations} · `documents[]` (0–2 asserted explanations — some genuine, some merely asserted) · `expected` {decision, pattern_name, counterparties[] {canonical_name, relationship, alerted_count, alerted_total, full_count, full_total, explainable}, key_figures {alerted_total, period_credit_total, period_debit_total, largest_txn}, planted_problems[]}

Decisions use our existing policy outcomes: CLOSE_NO_ACTION / L1_REVIEW / ESCALATE_L2 / SAR_REVIEW_L2, mapped to dismiss/escalate for scoring.

## Generation mix (v1: 60–80 cases)
- ~55% escalate / ~45% dismiss (Bretton L1: 34/45 — near-balanced by design, stated openly).
- 14 alert scenarios target (Bretton's count); v1 ships 6–8: structuring deposits, funnel, pass-through, profile-inconsistent burst, high-risk geography, round-tripping, dormant reactivation, senior exploitation (the hard judgment case).
- ~25% of suspicious cases hide a second pattern (Bretton TM: 119/500).
- Benign planters, ~1 per 2 suspicious: documented explanation, own-account/family pass-through lookalike, cash-intensive business (structuring lookalike), new account with no baseline, CTR-covered large wire.
- Counterparty buckets and strength tiers stratified across the whole set, not clustered.
- v1 at 60–80 cases gives roughly ±10pt confidence intervals (Bretton's own note); grow to ~200 cases as regression cases accumulate.

## Scoring (Bretton's 3-stage verifier, simplified to ours)
1. **Gate** — decision present, every alert scenario judged, submitted totals reconcile with the ledger (recomputed deterministically; amounts within 0.5%, counts exact).
2. **Call** — decision vs expected, −1 / −0.25 asymmetric; report sensitivity and specificity separately; specificity gate ≥90% on benign cases before any headline score counts (AMLBench).
3. **Record** — counterparty match on exact alerted count+total; relationship + explainable credit; $-weighted; record = 0.8·counterparty + 0.2·scenario. Pass = right call ∧ record ≥ 0.8.
4. **Justification check (ours, deterministic — no LLM judge needed):** every number and name in the LLM justification must equal a computed signal or policy reason. This is where our architecture beats a generic agent harness: groundedness is string/number matching, not a model opinion.

## Build order (each step is a PR-sized chunk)
1. Case schema + 5 hand-built seed cases (one per difficulty corner) — validates the schema before any generator code.
2. Focal-customer sampler + window builder (ledger includes non-alerted activity, so totals must be computed over the right subset — the TM study's commonest error).
3. Pattern planters ×3 first (structuring, funnel, pass-through) with strength knobs; then the rest.
4. Benign planters (do not skip — they are what stop "escalate everything" from passing).
5. Messiness injector with planted-problem logging.
6. Scorer (Gate → Call → Record + deterministic justification check).
7. Baselines: shortcut audits + escalate-everything / dismiss-everything agents — both must fail the gates before the real agent is scored.
8. Cover-story slice (A1/A2) as the held-out adversarial set; freeze v1, tag dataset version, publish methodology in the repo README (the part Bretton can't open-source is their data — ours, being synthetic, we CAN publish, and that is a deliberate portfolio advantage).

## What this strategy deliberately does NOT do
- No public dataset's labels are ever treated as investigation truth.
- No real customer data, ever — synthetic only, methodology published (the same posture Bretton takes with its bench).
- No training claims: v1 is an evaluation asset. If it later becomes fine-tuning data, that is a separate decision with its own leakage review (entity + time splits, never random).
