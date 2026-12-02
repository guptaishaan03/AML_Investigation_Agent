# Eval Case Schema (v0.1 — seed)
One JSON per case in `evals/cases/`. Full rationale: `docs/DATASET_STRATEGY.md`.

Fields: `case_id` (opaque, never typology-named) · `strength_tier` (obvious|moderate|ambiguous) ·
`counterparty_bucket` (1|2-3|4-9|10+) · `customer` {type, occupation, stated_annual_income,
expected_monthly_in/out, account_opened, country, risk_rating} · `alerts[]` {scenario, fired_at,
alerted_txn_ids, rule_text} · `review_period` · `ledger[]` {txn_id, date, direction, amount,
counterparty, description} · `history` {prior_alerts, prior_sars, past_investigations} ·
`documents[]` {type, summary} · `expected` {decision (CLOSE_NO_ACTION|L1_REVIEW|ESCALATE_L2|
SAR_REVIEW_L2), scoring_call (escalate|dismiss), pattern_name, counterparties[] {canonical_name,
relationship, alerted_count, alerted_total, full_count, full_total, explainable},
key_figures {alerted_total, period_credit_total, period_debit_total, largest_txn},
planted_problems[]}

Rules: key_figures are computed over the de-duplicated ledger; every injected problem is listed
in planted_problems; the label is a policy decision on the whole case, never the pattern flag alone.
