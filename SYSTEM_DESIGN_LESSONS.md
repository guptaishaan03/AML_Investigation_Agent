# System Design Lessons — AML Investigation Agent
Format per entry: component → principle → what was built → what broke / the lesson.
These are the interview-grade lessons; the evidence lives in the scorecards and git history.

## 1. The eval dataset — the join is the asset
- **Principle:** You cannot evaluate investigation quality with transaction-level data.
- **Built:** A generator that produces enriched cases (customer + alert + ledger + history + documents + expected decision + expected record), because no public dataset joins transactions to analyst outcomes — SAR confidentiality means that join cannot be published (Bretton's structural moat).
- **Lesson:** Label = policy decision, never pattern flag. The moment the label is mechanically derived from the pattern, the benchmark measures pattern detection and calls it investigation.

## 2. Shortcut audits — every dataset lies until audited
- **Principle:** If a trivial rule recovers your label, your benchmark is measuring the rule.
- **Built:** CI-enforced baselines (amount band, big amount, any cash, volume) that must stay under 85% right-call; opaque case IDs (a public bench leaked its label through typology-named IDs).
- **Lesson:** SAML-D's benign rows literally carry a `Normal_*` type string. Leakage is the default, not the exception — audit before first scoring, and keep auditing in CI forever.

## 3. Deterministic findings — computed, never narrated
- **Principle:** Numbers the model writes are claims; numbers code computes are facts.
- **Built:** A findings substrate that aggregates the de-duplicated ledger into per-counterparty records and canonical figures; the LLM narrative is bound to them.
- **What broke:** The first test run caught my own seed case double-counting a planted duplicate row — the dataset itself had learned the bug I was testing against. Tests that reconcile figures against raw ledgers catch errors in *both* directions.
- **Lesson:** Bretton's models lost 56–68% of record score on counterparty matching. A deterministic substrate loses zero. Record-pass went 0% → 58.2% without touching a single decision.

## 4. Missing inputs look like bad models
- **Principle:** Before tuning a decision system, check whether it can even see the deciding evidence.
- **Built:** An explanation layer (verified document types only; asserted explanations never count; SAR never auto-downgraded).
- **What broke:** All 12 over-escalations in scorecard v1/v2 carried verified documents the policy engine had *no input field for*. No threshold change fixes an input that doesn't exist.
- **Lesson:** Specificity went 58.6% → 100% by adding an input, not by tuning. "The model is wrong" is often "the schema is incomplete."

## 5. Calibration floors — some shapes may not close
- **Principle:** Thresholds calibrated on one regime silently fail in another; floors encode invariants that thresholds can't.
- **Built:** A raise-only movement floor: pattern alert + ≥$10k alerted credits + ≥80% out within the movement window ⇒ minimum ESCALATE_L2.
- **What broke:** Version 1 anchored the outflow window on the *last* credit and caught 1 of 8 misses — staggered pass-throughs move each credit out the next day, individually. Spanning the window across the whole arrival period caught all 8.
- **Lesson:** When a rule under-fires, look at the *shape* of the misses before touching the threshold. All 8 misses shared one shape; the fix was structural.

## 6. Level boundaries are policy decisions, not bugs
- **Principle:** Not every score gap should be closed — some are governance choices wearing a metric's clothes.
- **Found:** GT_V1's SAR rules need aggregated scores of 300–450; a single-alert case maxes at 85, so the SAR tier structurally cannot fire in that regime. The last 8 "errors" were all expected-SAR vs got-ESCALATE_L2.
- **Decision:** Did not lower thresholds to chase 100% (that's fitting the policy to the bench). SAR assignment moved to the human review queue with reason codes — which is also how the real workflow (and Bretton) divides labour.
- **Lesson:** Knowing which errors *not* to fix is a senior-engineer signal. Document the boundary; let the metric keep reporting it.

## 7. Append-only everything — the record is the product
- **Principle:** In regulated work, the audit trail isn't paperwork after the work; it is the work.
- **Built:** Append-only SQLite audit log (input hash, layer versions, every layer's decision + basis) and an event-sourced review queue (no updates, no deletes, state derived from events).
- **Lesson:** Event sourcing sounds heavy until the first "who changed this decision and why" question — then it's the only design that answers it. For a solo project it cost ~150 lines.

## 8. Drift checks — frozen means frozen
- **Principle:** A score is only comparable if the thing scored is exactly what the manifest says.
- **Built:** A layer registry (policy sha256, layer constants, dataset fingerprint) verified in CI; run_eval prints the pipeline string `GT_V1+CAL_V1.1+EXPL_V1+DS_V1` and warns on drift.
- **Lesson:** The most dangerous change in an eval-driven project is the silent one — a constant nudged, a case edited. Make it loud or it will happen.

## 9. Evaluator design — global checks pass swapped facts
- **Principle:** Groundedness is relational, not just numerical.
- **Built:** Deterministic justification checks: format, invented-number detection, completeness, trajectory.
- **What broke:** My first groundedness check passed a justification that credited the wrong counterparty with 88,600 — a *real* number from the case, attached to the wrong party. Added a single-party sentence-level check, which is what actually catches swaps.
- **Lesson:** "Every number exists somewhere in the record" is necessary and nowhere near sufficient. Bretton's counterparty-matching losses are exactly this failure, in production.

## 10. Migration hygiene — don't let the new identity touch the old one
- **Principle:** Portfolio infrastructure should never create a visible link to an employer-linked account.
- **Done:** Mirror-clone (full history) instead of GitHub's transfer feature, which leaves a redirect from the old account; fine-grained token scoped per-repo; the Write permission only exists under "Only select repositories" — two failed pushes taught that.
- **Lesson:** The safe path and the easy path differed by one settings page. Verify the token's actual scope with a push, not with the settings summary.
