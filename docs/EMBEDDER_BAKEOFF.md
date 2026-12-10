# Embedder bake-off — measured, not assumed

Question (Phase-3 follow-up, run under the standing innovation-strategy
rule: research 10–15 ways, test them head-to-head, adopt what wins):
should a transformer embedding model replace the offline hashing
embedder in the RAG layer?

Protocol: frozen 151-case bench (DS_V4), leave-one-out, identical
retrieval protocol and queries for every arm
(`evals/bench_embedders.py`, `evals/bench_round2.py`). Index text is
`"Title. text"`, exactly as `agent/rag/build.py` embeds it — the first
harness draft omitted the title and understated every arm; the control
arm must reproduce the production scorecard (97.4% / 90.7%) before any
other number is trusted. It does.

## Results

| Arm | Typology hit@3 | Precedent agreement |
|---|---|---|
| **Hashing (production)** | 97.4% | **90.7%** |
| MiniLM-L6-v2 (SBERT) | **100%** | 69.5% |
| bge-small-en-v1.5 | **100%** | 65.6% |
| MiniLM, best-of-3 attempts | — | 70.2% |
| MiniLM, expanded query only | — | 78.1% |
| Hashing + cross-encoder rerank | — | 90.1% |
| MiniLM + cross-encoder rerank | — | 82.1% |

## Why the transformers lose the precedent metric

The bench's benign cases are *designed lookalikes* of the malicious
ones — same typology, same shape, opposite label. They differ in a few
exact, decisive facts: a verified document exists, the refund went back
to the payer, interest was actually paid. Pooled semantic vectors
smooth precisely those details away, so a case's nearest neighbours are
its lookalike twins of the wrong class. Lexical hashing keys on the
exact tokens and keeps them. The confidence gate's score scale was
checked as a confound (best-of-3 arm): it explains ~1 point, not 21.

Typology matching is the opposite shape of problem — pure vocabulary —
and there the dense models are perfect (151/151 vs 147/151).

## Decision

Production first stage stays on the hashing embedder: it wins the
metric that is hard to win and keeps CI offline and deterministic.

**Adoption decision (user, 2026-12-02): word-matching + AI judge.**
The cross-encoder reranker is wired into the precedent track as an
optional second stage (`agent/rag/reranker.py`, activated by
AML_RERANK_MODEL): hashing retrieves the top-20, the judge re-reads
them jointly with the query and orders the final 5. On today's bench
it is neutral (90.1% vs 90.7% - inside noise); the user's stated
reason is scale: a more diverse case library is where pair-level
reading should separate cases that pooled or lexical scores cannot.
Verified end-to-end through the production path with the judge on:
typology 97.4% (unchanged), agreement 90.1% (matches the bake-off arm
exactly). Default remains judge-off, so CI and the offline demo are
untouched.
The one untested approach with a plausible path past 90.7% is
domain fine-tuning on the bench's own labels — it must run under a
leakage-safe protocol (fine-tune inside each leave-one-out fold), and
is recorded here as future work rather than run casually.

## Round 3 — was the judge simply the wrong shape? (user challenge, 2026-12-02)

The wired judge (ms-marco-MiniLM) is trained for query→document
matching (web search). Our precedent task is case→case. Round 3
(`evals/bench_round3.py`) put a judge trained for symmetric
text-pair similarity — cross-encoder/stsb-roberta-base — in the
identical slot. Result: **90.1% (136/151), exactly the MS MARCO
judge's score**, still under the 90.7% first stage. (The
stsb-distilbert-base repo named in the first draft does not exist on
the Hub; roberta-base is the real STSB arm.)

Two differently-trained judges converging on the identical 136/151
says the ceiling is not the judge's training task: it is the
candidate set itself. Both judges can only re-order the hashing
top-20, and the residual disagreements are lookalike twins that no
pairwise re-reading separates on this bench. Conclusion: no
off-the-shelf judge — either shape — beats the word-matcher here;
the fine-tuning arm above remains the only plausible challenger.
The wired default stays ms-marco-MiniLM (smaller, faster, same
score); the stage stays optional and off by default.

## Round 4 — attack the pool, not the judge (`evals/bench_round4.py`)

| Arm | Precedent agreement |
|---|---|
| A wider pool: hashing top-50 → judge | 86.8% |
| B diverse pool: RRF(hashing+MiniLM+bge), no judge | 86.1% |
| C diverse pool + judge | 83.4% |
| D score fusion: cosine + judge score | 90.1% |
| **Production: hashing top-5, no judge** | **90.7%** |

Every variant lost. The refined diagnosis: the hashing top-20 was
never a too-narrow pool — it is the *cleanest* pool. Widening or
diversifying it imports more lookalike twins (the dense retrievers'
known failure mode), and any judge then has more wrong-class
material to choose from. The residual ~9% is cases whose prose is
near-identical across classes; they separate on structured facts
(verified documents, refund direction, amounts), not on text
similarity of any flavour. Remaining challengers, in order:
(1) a judge fine-tuned on this bench's own labels under the
leakage-safe protocol; (2) fact-based precedent matching over the
cases' structured key figures instead of their prose summaries.

## Round 5 — fact-based matching (`evals/bench_round5.py`, `bench_round5b.py`)

Challenger (2), built and measured the same day:

| Arm | Precedent agreement |
|---|---|
| F1 facts only (16-fact distance, scenario penalty) | 95.4% |
| F2 facts, hard-filtered to same scenario | 95.4% |
| **F3 facts + hashing rank fusion (RRF)** | **96.7%** |
| Production before (hashing top-5) | 90.7% |

Robustness: vote size k=5 is best but k=3 and k=7 both give 96.0% -
not a knife-edge. The gain is broad: loan_back went 0/4 → 4/4 (its
benign twin is a genuine secured loan; only the facts - no interest,
own money as collateral - separate them), overpayment_refund 3/4 →
4/4; two single-case regressions (casino_redemption,
instrument_structuring, 4/4 → 3/4) sit inside noise against +9 net.

**Adopted into production** (`agent/rag/facts.py`): precedent docs
carry their 16-fact fingerprint in the index meta; the retriever
fuses the fact rank with the expanded-query text rank (RRF, top-20
each) as a logged `fact_fusion` stage, and the optional judge, when
configured, now reads the fused pool. Verified end-to-end through
`evals/run_rag_eval.py`: precedent agreement **96.7%**, typology
hit@3 unchanged at 97.4%. Challenger (1) - the fine-tuned judge -
remains future work; it would now have to beat 96.7%, not 90.7%.
(F4 postscript: the judge on the fact pool scores 95.4% - it dilutes
even the clean pool, so it stays optional and off.)

## Round 6 — meaning-facts: embedding reading vs LLM reading

The factor research (four parallel passes: semantic, mechanical,
context, real-world practice) catalogued ~45 similarity factors.
The semantic family - party kinds, conduit language, purpose vs
filler, proves-vs-claims - is understanding, not classification, so
it was tested as model-read scores, never as a word list:

| Arm | Precedent agreement |
|---|---|
| S2 semantic facts alone (MiniLM zero-shot prototypes) | 90.1% |
| S1 mechanical + embedding-read semantic facts | 94.7% |
| **Production (mechanical facts, F3)** | **96.7%** |

The small embedding model's zero-shot judgements are real (90.1%
alone, equal to the cross-encoder judges) but noisy; mixed into the
fact distance they dilute the clean mechanical signal. NOT adopted.
The strong version of the same idea - a real LLM answering the ten
factor questions per case - is built as `evals/run_semantic_llm.py`
(cache + S3 scoring arm included) and runs where LM Studio lives;
its bar is the same 96.7%. Until S3 is measured, the semantic family
stays represented in production only by its mechanical shadows
(cash share, verified-document facts, stranger-payee share).

## Round 7 — LLM semantic factors (ADOPTED)

The user's bet, tested properly: meaning judgments are understanding,
so a real LLM - not a dictionary, not a small embedder - should read
each case and score the meanings. Extraction: gpt-oss-120b on Groq's
free tier read a compact brief of all 151 cases (customer, alerted
transactions, documents; never the expected outcome) and scored ten
factors 0/1/2 (casino / crypto / escrow / lender / cash-business
party, conduit language, purpose concreteness, document proof, story
specificity, trade coherence). Harness: evals/run_semantic_llm.py;
batch extraction via the Groq connector; answers cached.

- S2 (round 6, small-embedder prototypes): 90.1% alone, 94.7% mixed - rejected.
- **S3 (LLM factors + mechanical facts, fused with the text rank): 147/151 = 97.4%** vs the 96.7% bar.

Honest margin: +1 case, inside the noise band this document set at
n=151. The claim is therefore narrow and still meaningful: the LLM's
reading is the first semantic signal that does not dilute the
mechanical fingerprint, and it edges it up. Adopted under the
pre-agreed protocol (a round ships only if it beats the bar), wired
as agent/rag/semantic.py: factors ship as a cache for the bench and
stored precedents (offline, reproducible), a live case can be scored
through any configured OpenAI-compatible endpoint, and when neither
exists the fusion falls back to mechanical-only and logs it.
Production verification: evals/run_rag_eval.py reproduces 147/151 =
97.4% through the real retriever; typology hit@3 unchanged at 97.4%.

Remaining challenger: a judge fine-tuned on bench labels under the
leakage-safe per-fold protocol. Its bar is now 97.4%.

## Considered under the blog pass (2026-12-08) - not benchmarked, with reasons
- **HyDE (Gao et al., ACL 2023)** - embed a hypothetical answer
  instead of the query. Contraindicated here: it deliberately
  smooths exact details into answer-shaped text, and this bench is
  decided by exact details (verified document vs asserted note).
  Rounds 1-2 already showed semantic smoothing losing on exactly
  that axis. Revisit only if a future corpus is vocabulary-poor
  rather than lookalike-rich.
- **Contextual Retrieval (Anthropic, 2024)** - prepend situating
  context to each chunk before indexing. Inspected: precedent
  documents already open with scenario, customer profile, alerted
  totals and documents (verbalise_case), i.e. the pattern is
  satisfied in substance; typology cards are hand-written with
  their context inline. No change made.
- **Whole-corpus-in-context (Anthropic's <200K-token guidance)** -
  rejected for this design, on the record: retrieval here is
  selection, not fitting. The precedent mechanism's measured value
  is choosing the few fact-similar cases out of 151; placing all
  151 in every prompt would bury the decisive ones mid-context
  (Liu et al., Lost in the Middle, 2024). Evidence packs are
  returned best-first for the same reason.

## Round 8 — grouped extraction with evidence (ADOPTED, 2026-12-09)

Round 7's extraction was one call asking for all ten factors at
once, returning bare numbers - a score you cannot check is a score
you have to trust. Round 8 splits the call into three grouped
calls per case (parties / language / evidence), and every factor
comes back as {"score": 0-2, "why": "short evidence"}: each number
now carries the sentence it was read from, so a wrong factor can be
caught by reading, not by faith. Scored under the exact S3
protocol (`evals/score_semantic_v2.py`):

| Arm | Precedent agreement |
|---|---|
| F3 mechanical facts only | 146/151 = 96.7% |
| S3 single-call LLM factors (round 7) | 147/151 = 97.4% |
| **S4 grouped LLM factors with evidence** | **149/151 = 98.7%** |

Two cases over S3 is inside this bench's noise band (~2 points at
n=151), so the honest claim is matches-or-beats - and the adoption
case never rested on the delta: it rests on the evidence. The
shipped cache (`agent/rag/semantic_factors.jsonl`) is regenerated
from the v2 extraction, hash-stamped per case, and production
agreement moved to 98.7% with typology hit@3 unmoved at 97.4%.

Disclosures, because this round's run was not clean: extraction
ran on Groq's free tier and died repeatedly on 429s across
2026-12-07..09, resuming from its cache each time. The model was
switched mid-run from gpt-oss-120b to gpt-oss-20b after repeated
quota deaths; the per-call trace (`semantic-trace-v2.jsonl`)
records the model on every call - 67 calls on the 120b, 394 on the
20b - so the shipped factors are a disclosed mixture, not a
single-model artefact. The result stands as measured; a clean
single-model re-run is the obvious future check, and it is owed
by quota, not by doubt about the protocol.
