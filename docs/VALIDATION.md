# Model risk & validation — the automated reviewer under SR 11-7

The automated L2 reviewer is, in the Federal Reserve / OCC model
risk framework (SR 11-7, 2011), a *model*: it takes inputs, applies
a defined methodology, and produces decisions people rely on. This
document maps the framework's demands to what this project actually
has — and states plainly the one demand it cannot meet.

## Inventory
Every rule that can fire is inventoried in
`config/rule_inventory.json` (owner, category, review date),
verified by `agent.registry.verify_rule_inventory()`. The reviewer
is layer AUTO_REVIEW_V2 in `config/layers.json`; every recorded
verdict is stamped with that version. Any rule or threshold change
is a model change: it requires a version bump, a shadow run, and a
golden-fixture review (below) — never an in-place tweak.

## Conceptual soundness
The design and its rationale live in `docs/DATASET_STRATEGY.md`,
`docs/DETECTION.md`, `docs/SYSTEM_DESIGN_MAP.md`, and the reviewer
module's own docstrings (including its declared BOUNDARY: it may
only refine escalate-side decisions and can never close a case —
enforced by `tests/test_reviewer_boundary.py` over the whole
bench). The four-eyes figure check recomputes from the raw ledger
through the reviewer's own code path (`_dedup_independent`): the
de-duplication *semantics* are a declared shared decision, the
*arithmetic* is independent, per segregation-of-duties doctrine.

## Ongoing monitoring
- Outcome metrics per run: combined right-call, SAR-boundary
  recovery, false upgrades, harmful downgrades — gated in CI
  (`evals/check_scorecard.py`).
- Process metrics: evidence-mismatch count (structured, in the
  scorecard's auto_review block) and Cohen's kappa
  (reviewer-vs-expected 0.942 on the frozen bench; kappa is
  reported with its degeneracy guard, never as a bare number where
  one side is constant).
- Queue health: `pending_stats()` reports depth, oldest age, and
  items past maximum wait (Little's Law made operational).
- Dispositions are exported as eval data
  (`evals/export_dispositions.py`) so today's verdicts become
  tomorrow's test set.

## Outcomes analysis
Back-testing against the frozen bench's labelled dispositions is
continuous (every CI run). Back-testing against *real-world*
outcomes (SARs actually filed, later law-enforcement interest) is
impossible on synthetic data and is named here as the gap it is:
the first production deployment owes a lagged-outcome join before
any accuracy claim is made to a regulator.

## Human audit of the machine
`evals/plan_audit_sample.py` draws a designed acceptance sample
(NIST/SEMATECH; ANSI/ASQ Z1.4): 100% of disagreements and
mismatches, 100% of near-boundary verdicts (the band just below
each SAR bar — Campbell's Law says the population bunches there,
and on this bench it does: CASE-V207..V212), plus a random base
sample sized by the operating characteristic (LTPD 5%, consumer
risk 5%). Deming's rule governs changes: thresholds move on
special-cause evidence from this audit, never on single misses.

## Appeals
A recorded verdict can be superseded by a human authority through
`record_override()` — a first-class OVERRIDE event that keeps the
original verdict visible; OVERRIDE_RULE_ERROR overrides feed rule
review. Appeal reversal rates are read as a *where-to-look*
signal, never as the reviewer's error rate (appeals are a
self-selected sample; the error rate comes from the audit sample).

## The independence limit, stated plainly
SR 11-7 requires validation independent of development, with
"effective challenge." In this project the builder and the
validator are the same hand. The mitigations are real but partial:
adversarial self-audit (three research passes, including sources
chosen to contradict the design), shadow-run reconciliation for
every change, pinned golden decisions, and this document. They do
not add up to independent validation, and no claim here pretends
otherwise. A deploying institution must assign validation to a
party that did not build the reviewer.
