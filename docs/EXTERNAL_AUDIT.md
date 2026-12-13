# External Audit — AML Investigation Agent (2026-12-12)

Written from outside the project, first principles, no stake in the
outcome: what would a hard external reviewer — the kind who reads
the code before the README — conclude the builders have *wrong*?
Internal documents (JOURNEY_AUDIT.md, VALIDATION.md) are the
project grading itself; this is the same facts read cold.

## The verdict in one paragraph

This is a beautifully instrumented system for agreeing with itself.
The engineering discipline is real and rare. But nearly every
headline number measures consistency with the builders' own cases,
labels, policy, and planted attacks — and the two comparisons that
would make the claims mean something in the world (a case the
builders didn't author, and a human doing the same job) have never
been run. The project proves its machinery works. It does not yet
prove the machinery is *right*.

## Findings

**1. The bench is self-authored — the central circularity.**
The generator writes the cases; the labels are the builders' policy
decisions; the policy, calibration floors, reviewer rules, and RAG
knowledge were all tuned against those same cases. 99.3% is
agreement with the house's own answer key. The reseeded holdout
(36/36) rules out memorizing specific numbers; it cannot rule out
memorizing the *distribution* and the *labeling philosophy*, because
the holdout is the same generator with a different seed. A system
can be perfectly self-consistent and wrong about the world in a
way no internal instrument will ever detect.

**2. No base rate anywhere.**
Real AML alert streams run at low single-digit true-positive
prevalence. The bench is constructed roughly balanced by tier.
Every headline metric is therefore prevalence-conditioned, and the
conditioning is never printed next to the number. At production
prevalence, precision — the metric that decides whether analysts
drown — is unmeasured and could be far worse. The builders' own
research notes flagged the base-rate problem (PwC) in week one;
it was never operationalized. That is the audit's sharpest point:
they knew, and the scorecard still doesn't say it.

**3. Detection is the product, and it is the weakest layer.**
Scenario recall is 67.3%, with two families structurally
undetectable from the case schema. The project's framing leads
with investigation quality on alerts it was handed. In production
the causality runs the other way: the alerts you never raise are
the losses; the investigation of raised alerts is the easier half.
An external reader concludes the builders optimized the half they
could measure beautifully and documented the other half honestly —
points for honesty, but the headline order is backwards.

**4. No human baseline, despite a replacement claim.**
The stated ambition is engineering the replacement for the human
reviewer. No human has ever attempted the 151 cases, so there is
no accuracy or time comparison against the thing being replaced.
Likewise no analyst has used the UI. "Replacement" is currently a
claim about architecture, not about performance against the
incumbent — and the incumbent is the only benchmark that matters
for that claim.

**5. κ = 0.167 is explained, not examined.**
Pipeline-vs-reviewer agreement is near-chance on routed classes,
while reviewer-vs-expected is 0.942. Read cold, that says: on
escalate-side cases, the *reviewer* is effectively the decision
system and the pipeline is a triage heuristic feeding it. The
stated architecture ("pipeline decides, reviewer refines") is
inverted in practice. Not necessarily wrong — but the docs assert
the slogan ("low by design") instead of confronting the inversion.

**6. Statistical discipline is preached, then bent in presentation.**
The bake-off correctly warns that under ~2 points at n=151 is
noise. The scoreboard then quotes 99.3% vs 99.34% to two decimals,
with no confidence interval anywhere in the project. An external
reviewer trusts the decimals *less* than the round numbers,
because the builders demonstrably know better.

**7. The tamper-evidence anchor shares a trust domain with the data.**
The audit chain's head anchor is a file beside the database, on
the same host, writable by the same operator. It detects accidents
and casual edits. Against the threat model that justifies hash
chains — a determined actor with host access — it proves nothing,
because the anchor can be rewritten with the log. The research
cited RFC 6962; what shipped is the local approximation, and the
docs should say which threat it actually covers.

**8. Every LLM-layer number is a property of one model in one week.**
Narration: gpt-oss-120b on a free tier. Semantic factors: a
disclosed two-model mixture. Production default: a local 3B model.
None of the LLM conclusions are properties of *the system*; they
are properties of a model-endpoint pairing that will not recur.
The mixture is disclosed (good); conclusions drawn downstream of
it do not always carry the caveat (not good).

**9. All adversarial testing is self-planted.**
Injection-invariance is proven against the builders' own payloads
in their own fields; twin pairs are their constructions; the noise
bench adds their generator's counterparties. Necessary work — but
a system that has only faced attacks its builders imagined has an
unknown, not a known, robustness. Relatedly: public datasets
(AMLworld, AMLSim) were evaluated as sources and set aside, so
the system has never processed a single case it did not author,
even where a mapping was feasible (detection, at minimum).

**10. Release discipline is the weakest operational habit.**
Weeks of audited work sit unmerged on a branch while the public
main — the artifact an external reviewer actually reads — lags
behind it. The project's internal rigor makes the external
sloppiness more conspicuous, not less. (Process note at audit
time: the narration supervisor had also died silently and nothing
noticed for two days — the monitoring story covers the product,
not the programme.)

## What the external reviewer concedes

The measurement culture is genuinely unusual: asymmetric scoring,
refusals documented instead of hidden (GEN025, the undetectable
families, the validator-independence gap), a bake-off that let the
fashionable approach *lose*, and now a provenance instrument that
grades the graders. Most projects never build the instruments that
could embarrass them. This one did — which is precisely why its
remaining gaps are worth naming: they are the gaps the instruments
cannot see from inside.

## What would change the verdict

1. One external case source, processed end to end, numbers published
   whatever they say (AMLworld detection mapping is the cheapest).
2. A human arm: two analysts, a sample of the bench, accuracy and
   time — the replacement claim becomes falsifiable.
3. Prevalence-adjusted metrics printed beside every headline number.
4. Confidence intervals on the scorecard; two-decimal claims banned
   below the noise floor the project itself established.
5. The anchor published somewhere the operator cannot rewrite
   (even a periodic hash in a git commit would do).
6. Merge the branch. The public artifact is the project, to anyone
   outside it.
