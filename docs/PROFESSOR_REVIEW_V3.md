# Review of Roadmap v3, workstreams 1–3

Written as the review a demanding AI-engineering professor (Harvard /
CMU) who wants this project to succeed would give. Every point is
acted on in the refinement commit that follows this document.

Overall: the instincts are right - enforcement over prompting, traces
everywhere, measurements over claims. The weaknesses are the classic
ones: safety properties stated more strongly than the code guarantees,
and new layers that bypass the project's own registry discipline.

## Workstream 1 — MCP server

1. **No discovery.** A host cannot learn which cases exist; there is
   no `list_cases`. A tool surface an agent cannot explore is half a
   surface. MCP also has resources and prompts; using none is a
   choice that should at least be conscious.
2. **A state-mutating tool with no guard.** `run_auto_review` records
   verdicts into a shared queue. Any host can call it, repeatedly,
   with no confirmation step and no dry-run. Tool design is safety
   design: mutating tools need a preview/confirm pattern.
3. **Unstructured outputs.** Tool results are free-form dicts. The
   protocol supports output schemas; the deciding tool
   (`investigate_case`) should return a typed model so hosts can rely
   on its shape.
4. **The doctrine is in the docstring, not the server.** MCP servers
   can declare `instructions` to the host. Put the rules where the
   consuming agent actually reads them.

## Workstream 2 — Investigator harness

1. **A tool exception crashes the run.** `call_tool` lets tool errors
   propagate; the run dies with a traceback instead of ending FAILED
   in the trace. A harness that cannot survive its own tools is not
   a harness. (Serious.)
2. **The citation check can be fooled by precision.** The figure
   regex matched a *prefix* of a number: a cited "0.98" was extracted
   from the text "0.9835" and matched the record's 0.98 rounding.
   Full numbers must be extracted and compared at the precision
   cited. (Serious - this is the project's signature guarantee.)
3. **Similarity scores are citable.** Figures from the RAG pack
   (0.43-style similarity scores) entered the allowed set, so a
   summary could cite a similarity score as if it were a case fact.
   Only the case record and the investigation output are citable.
4. **No run accounting.** The trace has steps but the run's end does
   not total turns, latency, or violations by kind, and no harness
   version is stamped. You cannot operate what you do not total.

## Workstream 3 — Context builder

1. **The token ratio is folklore.** chars/4 is a folk constant. If
   the budget is a guarantee, calibrate the estimator against a real
   tokenizer on your own corpus and publish the error.
2. **Truncation drops the tail, not the least important.** Alerted
   transactions truncate in file order; the largest transaction can
   be the one dropped. Selection under a budget is a ranking problem.
3. **"Documents never truncate" breaks the budget.** An unbounded
   component means the total budget is not a bound. Every component
   gets a cap; the manifest reports it.
4. **The manifest cannot be tied to the prompt.** It lacks the
   brief's hash, so a trace's prompt fingerprint cannot be matched
   to the manifest that claims to describe it. Add `brief_sha256`.

## Cross-cutting

1. **The new layers are not in the registry.** This project's own
   discipline - every layer versioned in `config/layers.json`,
   drift-checked - was not applied to the MCP server, the harness,
   or the context builder. Register them and extend the drift check.
2. **Versions.** Each new component needs a version constant, stamped
   into its traces, mirrored in the registry.
