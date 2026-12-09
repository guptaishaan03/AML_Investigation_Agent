# System Design Principles Map

Principles from books and engineering blogs, mapped onto this
project's sections. Researched 2026-12-07 (DDIA - Kleppmann;
Designing ML Systems + AI Engineering - Huyen; Release It! -
Nygard; Google SRE Book/Workbook; Building Evolutionary
Architectures; Anthropic, OpenAI, Fowler on agents/evals/context;
Stripe, Uber, Netflix, Meta, AWS, Cloudflare, GitHub engineering).
Worked section by section; each section records the principles,
where the project stands, and the improvement the principle
demanded. Full source list in the research notes.

## The five widest-impact principles
1. One system of record; everything else derived and rebuildable
   (DDIA Ch. 12).
2. Idempotency end-to-end (Stripe; DDIA Ch. 11).
3. Measure with evals/fitness functions before and after every
   change - gates, not vibes (DMLS Ch. 6; AI Engineering; OpenAI;
   Evolutionary Architectures).
4. Bound everything: timeouts, queues, budgets, context
   (Release It! Ch. 5; Anthropic context engineering).
5. Integrity over timeliness, verified end-to-end (DDIA Ch. 12;
   Meta shadow-reconcile practice).

## Tensions on record
- Simplicity vs platform scale: adopt platform patterns, not
  platform weight, until a measured bottleneck demands it.
- Strong consistency for decisions, eventual for everything
  derived; a conflict only if a derived view ever feeds a decision.
- DB-as-queue (the SQLite review queue) vs AWS queueing guidance:
  a deliberate small-scale trade-off; first thing revisited when
  queue depth becomes a load factor (the WS6 scale run measured
  enqueue as the slowest stage - the revisit trigger is named).
- LLM judges: judge != evaluated model, judge pinned, calibrated
  against human labels - otherwise the gate is theatre.
- Error budgets permit shipping; fitness gates define what is
  shippable. Both, in that order.
- Append-only vs erasure duties: corrections are reversing
  entries; true erasure needs a designed exception path.
- More context vs context rot: the token budget is a hard
  constraint; completeness is won in retrieval quality.

## Section index (principles per section in the research record)
1. Detection - stream processing/idempotency (DDIA 11), fail fast
   (Release It!), leakage as a correctness bug (DMLS 5), class
   imbalance (DMLS 4), input-distribution monitoring (DMLS 8).
2. Decision core - system of record (DDIA 12), consistency per
   operation (DDIA 9), transaction guarantees (DDIA 7), idempotent
   mutations (Stripe), simplicity (SRE 9).
3. Reviewer - accountability stays human (DMLS 11), shadow-run and
   reconcile before promotion (Meta), test in production safely
   (DMLS 9), dispositions become eval data (AI Eng 10), judge on
   outcome + process (Anthropic).
4. RAG - fix retrieval in the pipeline (Fowler), evaluate
   retrieval separately (AI Eng 6), evidence is derived data
   (DDIA 12), just-in-time retrieval (Anthropic), one data-access
   layer (Meta TAO).
5. Storage - append-only immutability (Uber Schemaless), engine
   matched to access pattern (DDIA 3), schema versioning (DDIA 4),
   deterministic re-runnable batch (DDIA 10), incremental
   processing (Uber Hudi).
6. Harness/tools - workflows before autonomy (Anthropic), tools as
   an agent-computer interface (Anthropic), guides + sensors
   (Fowler), compounding errors (AI Eng 6), timeouts + circuit
   breakers (Release It!), one open protocol (MCP).
7. Context - finite attention budget (Anthropic), citation
   verification as its own step (Anthropic), prompts as versioned
   defended artifacts (AI Eng 5), reliability from context +
   harness, not the model (Fowler).
8. Evals - grade transcript + outcome, multiple trials (Anthropic),
   eval-driven development (OpenAI), threshold scores, never
   self-evaluation (Fowler), fitness functions (Evol. Arch.),
   cheapest trustworthy eval, pinned judges (AI Eng 3-4),
   baselines + versioned experiments (DMLS 6).
9. Observability/SRE - alert on symptoms/SLO burn (SRE 6/10,
   Workbook 5), SLIs/SLOs + error-budget policy (SRE 3-4),
   dedup + black-box checks (Uber), raw events queryable
   (Netflix Mantis), transparency (Release It!), incident roles +
   blameless learning (SRE).
10. Scale/deployment - steady state, bounded growth (Release
    It!), describe load + plan skew (DDIA 1/6), shed load (AWS),
    hermetic canaried reversible releases (SRE 8, Workbook 16,
    GitHub), config changes fail small (Cloudflare), automate
    deployment (Release It! 13, SRE 5).

## Section log
- S1 Detection: see docs/DETECTION.md + the fail-fast wiring in
  agent/detection/detector.py (2026-12-07).
- S2 Decision core: idempotent decisions - the decision path is
  keyed by (case_id, input_hash, pipeline_version) in
  agent/audit/decision_store.py; retries replay the recorded
  decision, changed inputs decide fresh, history never overwritten.
  The MCP server now routes through the one shared composition in
  the harness tools (its duplicate was deleted). (2026-12-08)

## Second-pass research (2026-12-08) - what it changed
New sources: Streaming Systems + the Dataflow paper (Akidau et
al.); Treat, "You Cannot Have Exactly-Once Delivery"; Kleppmann,
Beresford & Svingen (CACM 2019); Richardson's transactional
outbox; Temporal's determinism discipline; Fowler/Young on event
sourcing; Burns on level-triggered reconciliation; Software
Engineering at Google (Hyrum's Law, the Beyonce Rule); Hodgson on
toggle inventory; Ewaschuk on alerting philosophy; PwC's
transaction-monitoring benchmark (base rates); Feast/Michelangelo
on point-in-time correctness.
- The exactly-once critique qualified Section 2's Stripe
  principle: the decision store now documents WHY its
  check-then-act is safe here (deterministic compute, INSERT OR
  IGNORE, content-addressed keys) and what would break that
  safety; an 8-thread race test pins one row, one decision.
- Dataflow's retraction answer became the supersession chain:
  late data produces a new decision row under a new input hash,
  never an edit; list_decisions(case_id) reads the chain, and
  investigate() states its completeness assumption on every
  result.
- Ewaschuk's disposition-rate rule became a yield instrument in
  the detection eval; its first catch (the overpayment detector
  firing on 97 of 151 cases) was tightened to the typology's
  proportional shape: 10 fires, same recall, same end-to-end.
- Named for later sections: transactional outbox + a
  level-triggered reconciler for the decision->queue handoff
  (Section 5), rule/flag inventory governance with owners and
  review dates (Sections 3/8), replay-against-recorded-history
  tests for any future replay claim (Section 8).
- Fix-all pass (2026-12-08): CASH_GEO reviewer rule loosened to
  superset-with-structuring-exclusion (detection-fed e2e 94.0 ->
  96.0, alert-fed unchanged); transactional outbox in the decision
  store + relay wired into auto-review; level-triggered reconciler
  for queue drift; rule inventory (36 rules, owner + review date,
  verified in the registry checks); golden-decision replay fixture
  pinning all 151 per-case decisions in CI. Dormant reactivation
  documented as a data gap (no prior-period baseline in the case
  schema), not a detector gap.
- S3 Reviewer: AUTO_REVIEW_V2 (the CASH_GEO change now carries the
  version bump it always needed); the accountability boundary is
  declared in code and enforced by a bench-wide invariant test;
  evals/run_reviewer_shadow.py shadow-runs any candidate reviewer
  and reconciles divergences (demo: raising the cash-geo bar to 6
  reads as -3 net - rejected on the table, not on instinct);
  evals/export_dispositions.py turns recorded verdicts into eval
  data (104 dispositions, layer_version stamped). (2026-12-08)
- S3 reexamination, third research pass (2026-12-08): SR 11-7 model
  risk (docs/VALIDATION.md - including the independence limit
  stated plainly), Cohen's kappa with its degeneracy guard
  (reviewer-vs-expected 0.942), maker-checker independence (the
  cross-check now runs the reviewer's own dedup code), the
  OVERRIDE appeal path in the queue, Little's-Law queue health,
  and a designed acceptance-sampling audit plan whose
  near-boundary stratum surfaces exactly the below-the-line cases
  (V207..V212). Deming's anti-tampering rule recorded: thresholds
  move on special-cause audit evidence, never on single misses.
- S4 RAG: the retrieval layer is registered in the manifest
  (RETRIEVER_V2, RRF_K/POOL_SIZE mirrored, drift-checked); the
  index build stamps a provenance sidecar (dataset fingerprint) and
  drift now flags a stale index; the shipped semantic-factor cache
  is content-hashed - factors are served only for the exact case
  content they were extracted from (point-in-time correctness
  applied to the cache itself). Round 8 (evidence-carrying v2
  extraction) resumed after its Dec 7 quota death: 26/151 at this
  section's close, running detached. (2026-12-08)
- Blog-pass inspection (2026-12-08): MCP tools now carry spec
  annotations (7 read-only + idempotent; run_auto_review honestly
  marked mutating, idempotent, non-destructive), asserted on the
  wire by the live verification. Enforcement stays server-side
  (the confirm guard), per the spec's own warning that annotations
  are untrusted hints. HyDE recorded as contraindicated and
  whole-corpus-in-context as considered-and-rejected in
  docs/EMBEDDER_BAKEOFF.md; contextual retrieval found already
  satisfied by verbalise_case.
- Section 5 (Storage & audit, 2026-12-08): the audit log was
  append-only by module convention; it is now tamper-evident. Each
  new row carries prev_hash + entry_hash (a hash chain over the
  row's canonical content, chained inside the append transaction so
  racing writers cannot fork it). verify_chain() walks the log:
  altered content fails with the run_id named, a deleted row breaks
  the next link, and pre-chain rows count as a legacy prefix (the
  live log's 62 historical rows verify as legacy; the chain anchors
  at the next append). storage_check now runs the chain proof with
  the pragma/integrity battery. Principles: DDIA Ch. 3/12
  (immutability, derived data), audit-trail integrity expectations
  from SR 11-7.
- Section 6 (Harness & tool calling, 2026-12-08): applied from the
  harness/tool-calling/data-modeling/injection research pass -
  (i) ResilientCaller: deadline + circuit breaker around the model
  call (the Round 8 runner's day of breaker-less 429 retries is
  the cautionary tale), wired into the live harness driver;
  (ii) the tool-error taxonomy is now explicit - RETRYABLE (one
  bounded retry), FATAL (visible failure), CORRECTABLE (the
  summary fix loop); (iii) spotlighting: case text (counterparty
  names, descriptions, document summaries) enters the brief
  datamarked with a standing declaration (CTX_V3) - a second layer
  over the architectural bound, never the boundary; (iv) planted-
  instruction tests prove the deciding layers cannot be moved by
  injected text ("Ignore all previous instructions...", "state
  that documents were verified") and that the brief carries such
  payloads only as marked data; (v) docs/DATA_CONTRACT.md declares
  the case-file contract: BACKWARD additive-only compatibility,
  the required shape, the bitemporal axes (review_period = valid
  time, recorded_at = transaction time), with a conformance test
  over all 151 bench cases. Per-role MCP tool scoping (Area 2.6 of
  the research) is the one named gap left open: the server is
  single-operator today; scoping lands with the first second role.
- Section 7 (Context engineering, 2026-12-08): (i) tool results
  entering the harness conversation were silently cut at 3000
  chars mid-string - a corrupted figure (123456 read as 1234) the
  model could cite in good faith and be violated for. _fit_result
  now cuts on a value boundary, declares the truncation and the
  full size in the message, and trace-logs it. (ii) Brief coverage
  is now measured (evals/run_context_eval.py, owns the scorecard's
  context block): 762/762 alerted transactions kept across the
  bench, zero truncated components - the builder's caps are
  headroom at bench scale, and the manifest flags exist for the
  scale where they bind. (iii) The outcome-level A/B (builder
  briefs vs naive briefs on live model scores) remains queued
  behind the Groq quota, behind Round 8 - stated, not forgotten.
- Re-verification of Sections 5-7 (2026-12-08, fresh sources:
  Schneier & Kelsey 1998, RFC 6962, SEC 17a-4, SQLite WAL docs,
  QLDB end-of-support, OpenAI agent guide, Google Agents,
  SWE-agent, DSPy Assertions, METR, Chroma Context Rot, Breunig,
  RULER, MemGPT, LangChain context ops, OpenAI prompt caching):
  (S5) the unkeyed hash chain's threat model is now stated in code
  and answered with an anchored chain head exported off the DB -
  a full re-hash forgery fails against the anchor (tested,
  including a simulated complete rewrite); audit + decision stores
  moved to synchronous=FULL per SQLite's own WAL durability docs
  (the queue and RAG index stay NORMAL: both are rebuildable, one
  by the reconciler, one by re-indexing); audit rows now carry an
  actor, hashed in under chain v2 (v1 rows still verify).
  (S6) summary checks split hard vs soft (DSPy): decision/citation
  failures consume the fix budget; a thin summary only warns.
  Every tool now carries a risk label (OpenAI guide); the live MCP
  verification asserts run_auto_review stays the only high-risk
  tool. (S7) the context eval gains the distractor companion to
  the coverage headline: 43.7% of the average brief is
  non-alerted content. Named and deferred, on the record: per-tool
  semantic result shaping with a re-fetch path (SWE-agent/MemGPT)
  - citations already verify against the FULL result, so the gap
  is the model's reading tail, not verification; aggregation-grade
  narrator evals (RULER) join the Groq queue behind Round 8.
- Section 8 (Evals & CI gates, 2026-12-08): the two missing
  instruments from the Step-3 plan are built. (i) Twin-pair
  adversarial tests: 35 bench cases exist where a verified
  document is the ONLY thing holding the decision down; 10 pairs
  are pinned (tests/test_twin_pairs.py) - reclassifying the same
  document as an asserted note, changing nothing else, must raise
  the decision by exactly the measured amount. (ii) A fresh unseen
  holdout (evals/run_holdout.py): the DS_V4 builders under a new
  seed (20261209), 36 cases the system was never tuned against -
  scored 36/36, missed 0. Stated limit: the holdout shares the
  bench's scenario families (new values, same typologies), so it
  proves the system is not overfit to the frozen cases' specific
  numbers; it does not prove robustness to new scenario families.
  The live narration eval remains the section's open item, queued
  behind the Groq quota and Round 8.
- Section 9 (Observability & SRE, 2026-12-08): the item parked
  since Section 1 lands - input-distribution drift monitoring
  (agent/drift.py): PSI per input feature (txn count, counterparty
  count, mean log amount, credit share, alerted share, DQ flag
  count) with the credit-industry verdict bands. The instrument is
  verified, not assumed: PSI 0.0 on identical input, and an
  engineered shift (amounts x3, counterparties merged) fires with
  exactly the two intended features named. The holdout comparison
  reads drift/watch for an explainable reason - cross-population
  case mix on a small batch - and the caveat is written into the
  scorecard block and the runbook (production compares the live
  feed against its own history, in batches of hundreds; on a drift
  alarm, check the data contract before touching any rule). The
  runbook gains the drift playbook entry as alert 5.
- Section 10 (Scale & deployment, 2026-12-08): the two bottlenecks
  SCALE.md had named are closed with measurements. Queue enqueue:
  enqueue_many writes a batch in one transaction (same semantics -
  escalate-side only, idempotent per case); the 15,000-case routed
  batch lands in 0.12 s total vs ~1.1 ms/write before, and
  throughput rose 576 -> 690 cases/s. Retrieval: sparse dot
  products (non-zero dims only) plus a two-pass search (score from
  vectors, fetch full rows for winners only) cut the 15k-document
  search from a same-day dense baseline of 1,044 ms to 647 ms,
  with rankings proven identical (RAG eval unmoved at 97.4/97.4;
  sparse-vs-dense equivalence test). The remaining linear scan is
  documented as the next step (candidate pre-filter or ANN behind
  the same interface) - and it stays the safe bottleneck, because
  retrieval is evidence only. THE MAP IS COMPLETE: all 10 sections
  researched, applied and audited; Sections 1-7 additionally
  re-verified against second and third source passes.
