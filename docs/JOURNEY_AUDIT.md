# Journey Audit — AML Investigation Agent (2026-12-10)

A big-picture audit of where this project started, what stands now,
what the audit finds weak, and what happens next. Every number below
is read from the project's own instruments (scorecard, evals, git),
not remembered.

## The journey, in one pass

1. **The inherited repo** (3 commits): signals → a deterministic
   policy engine decides → a local LLM writes the justification.
   The shape was right from day one; almost nothing was measured.
2. **Migration + hardening**: mirror-cloned to the personal account;
   seeded case generator, shortcut audit, append-only audit log,
   Gate → Call → Record scoring with asymmetric costs. 91 cases,
   47 tests, right-call 91.2%.
3. **Productisation (v1)**: one-command Docker stack, API + UI,
   contract tests, README as an artifact page.
4. **Product v2**: the automated L2 reviewer (the human reviewer's
   replacement), storage/SQL discipline, the RAG evidence layer.
5. **Phase audits 1–5 + the data-quality programme**: the reviewer
   learned to recompute the alerted total itself and refuse
   mismatches; ten standard database error classes are scanned on
   every case.
6. **DS_V3 + DS_V4**: 60 more cases built from 15 famous real-world
   laundering typologies (mirror trading, hawala, cuckoo smurfing,
   crypto mixers…) researched from regulator and court records.
7. **The embedder bake-off, 8 rounds**: dense embeddings *lost* to
   word-matching on precedents; fact-based matching won (96.7%);
   LLM semantic factors won again (97.4%), then the grouped,
   evidence-carrying extraction won the final round (98.7%).
8. **Roadmap v3**: MCP server (8 tools, live-verified), the agent
   harness with citation verification, context engineering,
   evals-as-CI-gates, monitoring/SRE, scale, one-command preflight.
9. **Beyond Bretton**: the counterparty-noise bench (flat where the
   published benchmark collapses ~47% → ~13%), and a detection layer
   Bretton explicitly does not build.
10. **The System Design Map**: 10 sections, each researched against
    named sources, each closed with a measured improvement —
    decision idempotency, a transactional outbox, a level-triggered
    reconciler, a tamper-evident audit chain, drift monitoring,
    twin-pair adversarial tests, a fresh unseen holdout (36/36).
11. **The narration programme** (current): the last unmeasured layer
    was measured — and failed. The justification gate is the answer.

## Where it stands (frozen 151-case bench)

| Layer | Number |
|---|---|
| Pipeline right-call | 94.7% (missed 0, over 0, specificity 100%) |
| Pipeline + automated reviewer | **99.3%** (sole error GEN025) |
| Reviewer vs expected agreement | κ 0.942; SAR-boundary recovery 8/8 |
| RAG precedent agreement / typology hit@3 | 98.7% / 97.4% |
| Detection-fed end-to-end | 96.0% (scenario recall 67.3%) |
| Noise bench (+6/+14/+28 counterparties) | flat, 99.34% combined |
| Unseen holdout | 36/36 |
| Context briefs | 100% alerted coverage (762/762) |
| Scale | ~690 cases/s; retrieval 647 ms @ 15,440 docs |
| Tests | 164, all green; regression gate holds; drift [] |
| Raw LLM narration | **0/114 passed** (see findings) |

## Audit findings, ranked by how much they matter

1. **Narration was the weakest layer and the last to be measured.**
   The raw model has never once, in 114 graded narratives, produced
   a justification that fully verifies: ~60% of its stray numbers
   are invented outright, ~40% are its own arithmetic on real
   figures, and required next actions get paraphrased away. The
   justification gate (verify-and-repair, fail closed) is built,
   tested, and wired into production; its own eval is queued behind
   the raw baseline. Until that lands, the project's narration
   claim is "gated", not "measured".
2. **Detection recall (67.3%) has a structural ceiling.** Two
   scenario families cannot be detected from the case file as
   designed — there is no prior-period activity baseline in the
   schema. The fix is a data change, not a detector change, and it
   is documented in docs/DETECTION.md rather than papered over.
3. **GEN025 is a priced, deliberate error.** The reviewer's one
   false upgrade has no deterministic separator; it is carried
   openly as the cost of the SAR-recovery posture.
4. **The pipeline alone cannot reach the SAR tier** — by design
   (Option A, 2026-12-02): SAR is reviewer-only. Anyone reading the
   94.7% without the 99.3% combined figure misunderstands the
   architecture; the README carries both.
5. **Validation is not independent.** Builder and validator are the
   same hand; docs/VALIDATION.md says so plainly against SR 11-7.
   The instruments are honest, but a second pair of eyes is the one
   thing this project cannot give itself.
6. **The free-LLM quota is the operational bottleneck.** Semantic
   extraction is a disclosed two-model mixture (a clean single-model
   re-run is owed), the narration evals advance in daily windows,
   and the context outcome A/B is still unmeasured behind the same
   quota. Every long run is now resumable and supervised because
   the environment kills them regularly.
7. **MCP interop is proven only against our own client.** The
   server passes live verification over stdio; no third-party host
   (Claude Desktop, Cursor) has driven it yet.
8. **The public face lags the work.** main sits behind product-v2
   (the justification gate and its eval are unmerged at audit time).

## The big picture

The project's thesis survived every audit: **judgment may be
probabilistic; correctness may not.** The deterministic core decides,
the reviewer checks the decider, retrieval only ever informs, and
the LLM — the one probabilistic component — is now the most
heavily fenced: it narrates from a policy slice, its citations are
verified character by character, and its justifications ship only
when a deterministic gate verifies them or they do not ship at all.

What the journey actually built is not a model or a pipeline but a
discipline: every claim in the README has an instrument behind it,
every instrument has a floor in CI, and every known weakness above
is written down in the project's own docs. That is the artifact.

## Next, in order

1. Finish the raw narration baseline (114/151 banked) and the
   gated eval behind it; publish the before/after.
2. Merge product-v2 to main (owner's click) and refresh the README
   with the gated narration numbers.
3. The context outcome A/B (do builder briefs change LLM scores?)
   when quota allows.
4. A clean single-model re-run of the semantic extraction.
5. Drive the MCP server from a third-party host.
6. The case-schema change (prior-period baseline) that unlocks the
   two undetectable detection families — a dataset version bump,
   with re-baselining, when the owner wants it.
