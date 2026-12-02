# Versioning & freeze discipline

The pipeline is layered, and every layer is versioned independently
(`config/layers.json` is the manifest; `agent/registry.py` drift-checks it):

`GT_V1 (policy) + CAL_V1.1 (movement floor) + EXPL_V1 (explanations) + DS_V1 (dataset)`

Rules:
1. **Frozen means frozen.** A policy file or dataset that a scorecard cites is
   never edited in place. Changes create a new version (GT_V2, DS_V2) and a new
   scorecard; old scorecards stay reproducible forever.
2. **Constants live in one place.** A layer's parameters are recorded in the
   manifest. Changing a constant in code without updating the manifest fails
   CI (`verify_drift`), because a silent change invalidates every score that
   cited the old pipeline string.
3. **The dataset fingerprint is the contract.** DS_V1 = 67 cases, sha256 over
   the sorted case files, recorded in the manifest. Any case added, edited, or
   removed changes the fingerprint → bump the dataset version, note it in the
   scorecard, and never compare scores across dataset versions without saying so.
4. **Every run states its pipeline.** Scorecards and audit records cite the
   full pipeline string, so a result can always be traced to the exact policy,
   floor, explanation layer, and dataset that produced it.
5. **Layer order is part of the version.** Engine → floor → explanation →
   findings → review queue. Reordering layers is a pipeline change, not a refactor.
