# Audit follow-ups — protocols ready to run (2026-12-12)

The external audit's verdict-changers, split by what code could fix
(done in the same pass: Wilson intervals + prevalence statement on
the scorecard, the audit anchor published into git, PR #15 opened)
and what needs the world. These two protocols are written now so
they can be executed the moment their inputs exist.

## Protocol A — external case source (detection first)

Goal: the system processes cases it did not author, and the numbers
are published whatever they say.

1. Source: AMLworld (IBM, NeurIPS 2023, CDLA-Sharing-1.0) — the
   transaction-level files (HI-Small / LI-Small). SAML-D is excluded
   (its `Laundering_type` column is a perfect label leak). AMLSim
   (Apache-2.0) is the fallback generator.
2. Mapping (detection only, deliberately): group transactions into
   account-centric case files in our schema — ledger rows from the
   transaction table, the account as customer, a fixed review
   window. Ground truth = the dataset's `Is Laundering` flag at the
   transaction level, aggregated to the case: a case is positive if
   any flagged transaction falls in its window.
3. Run ONLY the detector (it is the layer that consumes raw
   ledgers); report scenario-agnostic recall/precision at the case
   level with Wilson intervals. The policy/reviewer layers are not
   run: their labels are our policy, and grading them against an
   external flag would be category error — stated in the report.
4. Publish in docs/EXTERNAL_DATA_RESULTS.md with the mapping code
   under evals/external/. Any number, including a bad one, closes
   external-audit finding 1 partially and finding 9 substantially.

## Protocol B — human baseline arm

Goal: make the "replacement for the human reviewer" claim falsifiable.

1. Sample: 30 bench cases, stratified (10 benign, 10 escalate-side,
   10 SAR-boundary), case files only — no expected labels visible.
2. Two analysts (or, as a weaker substitute, two strong LLMs from
   different providers, labelled as such and never called "human").
3. Each returns a decision from the four-class vocabulary plus a
   time-on-task. Score with the same Gate → Call → Record scorer.
4. Report side by side: pipeline, pipeline+reviewer, human arm —
   accuracy and median minutes per case, with intervals.
5. The claim in the README is then rewritten to whatever the table
   supports: replacement, augmentation, or neither.
