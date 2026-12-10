# Two-minute demo script

Setup: `docker compose up --build`, open http://localhost:5173.

**0:00 — The claim (header).** "This is an AML investigation agent built on one
rule: the deterministic policy decides, the LLM only narrates, and humans keep the
risk decision. The numbers in the header are measured, not marketing — 91 frozen
bench cases, 91.2% right-call, zero missed escalations, zero over-escalations,
100% specificity. The 8 wrong calls are SAR-boundary cases we deliberately route
to humans instead of tuning the thresholds to fake a hundred."

**0:30 — Run a case (left panel → Run investigation).** "Pick any case. The steps
you see ticking are the real pipeline: signals computed from the case data, the
policy engine deciding, the record being built. Nothing here is canned."

**0:50 — The result.** "The banner is the decision, with the policy's own reasons
and required next actions. Next to it, the case record — every figure computed
from the flagged transactions and reconciled, never narrated by the model. And
note the justification panel: no LLM is attached to this deployment, so it says
exactly that. The decision stands on its own; a narrative would be checked against
these numbers before you ever saw it."

**1:20 — The human queue (bottom).** "That run escalated, so it's now waiting
here. A SAR determination is a human act in this system: I pick an action and a
reason code — say, upgrade to SAR, pattern-warranted — and it's recorded as an
event in an append-only log. The pipeline proposes; people dispose."

**1:45 — Close.** "Underneath: 53 tests including a contract suite that fails CI
if the API and UI ever drift apart, a versioned layer manifest so no threshold
changes silently, and a bench with a shortcut audit so the dataset can't cheat.
The architecture and the lessons are in the repo — ARCHITECTURE.md and
SYSTEM_DESIGN_LESSONS.md."

## The v2 tabs (2 minutes)

4. **Review queue** — the bench's 56 escalations are pending. Click *Run
   automated review* and watch the verdicts land: confirmations, SAR
   upgrades with machine reason codes (e.g. AUTO_SAR_STRUCTURING_VOLUME),
   each with its evidence figures and the RAG precedents behind it.
5. **Evidence · RAG** — enter a bench case id (CASE-STR01) and retrieve:
   the typology cards, policy clauses, and precedent cases the system
   finds, with the multi-attempt retrieval log and confidence.
