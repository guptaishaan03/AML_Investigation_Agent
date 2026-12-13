# Project-building ideology — "Build like Lingxiao"

Standing instruction (Ishaan, 2026-12-13), adopted for this project
and every project in the portfolio. Source: Yuheng (Elvin) Qi's
LinkedIn post about his TikTok intern Lingxiao Han — who
independently built a multi-agent dev system that engineers adopted
to ship real features, then self-taught algorithmic trading and
made $10,493 in 11 days (https://lnkd.in/p/gXM_ketb). Canonical
copy: `~/workspace/custom-skills/project_building_ideology/SKILL.md`.

## The five rules

1. **Own it end to end.** Independently design and build the whole
   system. Do not wait to be assigned pieces, and do not stop at
   the part you already know how to do.
2. **Adoption is the bar.** A project counts when real people use
   it to ship real work. A demo nobody adopts is not done — build
   the version someone would actually run.
3. **Teach yourself the unfamiliar domain.** Curiosity plus
   independent thinking: enter territory you do not know, learn it
   fast, and ship inside it. Not knowing the domain is the starting
   condition, not an excuse.
4. **Prove real-world value with honest numbers.** Every project
   carries measured proof — measured the hard way (held-out data,
   production-shaped traffic, real runs), never inflated. The
   number is the argument; a claim without its measurement method
   attached is unfinished.
5. **Operate a level above your own.** Write the design doc,
   measure before claiming, handle the failure cases, leave the
   repo in a state a senior engineer would respect.

## What this means for this project, concretely

- **End to end** is already the shape here: detection → policy →
  narration → review → audit, one pipeline, one scorecard.
- **Adoption is the open debt, named plainly.** No analyst has run
  this system on real work yet. The two protocols that close that
  gap — an external case source end to end (AMLworld) and a human
  baseline arm — are written and ready in
  [AUDIT_FOLLOWUPS.md](AUDIT_FOLLOWUPS.md). Until they run, every
  claim in the README is a bench claim, and the docs say so.
- **Self-teaching** is the working method: the AML domain was
  learned from primary sources (FATF typologies, vendor research,
  SR 11-7) before and during the build, and the paper trail lives
  in the docs.
- **Honest numbers** is enforced mechanically: one canonical key
  per number on the scorecard, Wilson intervals beside the
  headlines, prevalence stated as unknown where it is unknown, and
  the raw narration baseline published at 0/151 rather than
  rounded away.
- **A level above** is why the audits exist: the journey audit and
  the external audit (`docs/EXTERNAL_AUDIT.md`) are part of the
  product, not an embarrassment to it.
