# Scale — three operating points, measured

Load corpora replicate the frozen bench with seeded jitter (fresh
ids, amounts ±3%). They measure speed only; accuracy is claimed on
the frozen 151-case bench alone. Full data:
`evals/results/scale-report.json` (`python evals/run_scale.py`).

## The decision core is flat

| Cases | Wall time | Per case (median) | Throughput | Reviewer / case |
|---|---|---|---|---|
| 151 | 0.26 s | 1.54 ms | 571 /s | 0.15 ms |
| 1,500 | 2.59 s | 1.51 ms | 579 /s | 0.15 ms |
| 15,000 | 26.1 s | 1.49 ms | 576 /s | 0.15 ms |

Per-case cost does not move across two orders of magnitude: the
pipeline is O(ledger) per case with no cross-case state, so a single
process decides ~575 cases a second and clears 15,000 cases —
10,332 of them routed and reviewed — in about 37 seconds including
queue writes.

Section 10 update (2026-12-08): the queue-enqueue bottleneck named
above is fixed. `enqueue_many` writes a whole batch in one
transaction with identical semantics (escalate-side only,
idempotent per case); at 15,000 cases the routed batch now lands
in 0.12 s total instead of ~1.1 ms per write, and end-to-end
throughput rose to ~690 cases/s on the same runner.

## Retrieval is the bottleneck — and it is the safe one to be slow

| Index size | Retrieval latency (median) |
|---|---|
| 193 documents | 55 ms |
| 1,650 documents | 418 ms |
| 15,150 documents | 4,230 ms |

The retriever scans every stored vector in Python and multiplies
that by its multi-attempt reformulation, so latency grows linearly
with the precedent corpus. The architecture contains the damage by
design: retrieval is evidence only, never a decision input — a
slow evidence layer degrades latency, never correctness. The layer
that decides is the layer that is flat.

Section 10 update (2026-12-08): two exact optimizations (identical
rankings, proven by the RAG eval holding at 97.4%/97.4% and a
sparse-vs-dense equivalence test) cut the 15k-document search
from a same-day dense baseline of 1,044 ms to 647 ms: sparse
dot products over the non-zero dims only, and a two-pass search
that scores from vectors alone and fetches full text/metadata
only for the winners. (The 4,230 ms above was the original WS6
measurement on a slower run; the honest comparison is same-day,
same machine.) What remains is the per-row scan itself: at
real-bank precedent volumes the next step is a candidate
pre-filter or an ANN index behind the same store interface.

## What this does and does not claim

Single process, one machine, synthetic load shaped like the bench.
No concurrency claims (the stores are WAL-mode and the concurrency
test lives in tests/test_storage.py), no network or multi-tenant
numbers. Those are the next scale questions, in that order.

## The noise bench found a real defect — and it is fixed

The first run of the counterparty-noise bench was not flat: at +6
noise parties the combined score slipped to 98.7% with one **missed
escalation** — CASE-V315, a money mule. Diagnosis: the policy's
crypto rule thresholds a whole-window *ratio* (crypto share ≥ 30%),
and background volume dilutes a ratio; the mule's share washed from
36% to 25% under everyday transactions and the case closed. That is
not a bench artifact — it is how real mules behave.

The fix went in at the calibration layer, raise-only, as **CAL_V1.3**:
an *absolute* crypto-outflow floor (pattern alert + ≥ $2,500 of
debits to crypto counterparties may not close). A sum cannot be
diluted. Bench recon before adopting it: every case meeting the bar
is escalate-labelled (smallest: V315 at $5,334); no benign case
reaches it. After the fix: frozen bench **unchanged** (94.7%,
missed 0, combined 99.3%) and the noise bench **flat at every
level** — 99.34% combined, missed 0, from +0 to +28 noise parties;
per counterparty bucket 100% / 99.2% / 99.1% / 99.6%. For contrast,
Bretton's published L1 Bench curve falls from ~47% (1–3
counterparties) to ~13% (10+). Different benches, different cases —
but the axis they reported collapsing on is the axis this system
was stress-tested and hardened against, in public.
