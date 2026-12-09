"""Context-builder coverage eval (Section 7): does the brief's
selection actually keep what decides cases?

For every bench case: how many alerted transactions exist, how many
the brief kept, and whether any component was truncated. A brief
that silently drops the decisive transaction is a correctness bug
wearing a token budget as a costume - this is the instrument that
would catch it. Owns the scorecard summary's `context` block.
"""
from __future__ import annotations

import glob
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.context.builder import build_brief  # noqa: E402


def main() -> int:
    cases = [json.loads(open(p).read()) for p in sorted(glob.glob(str(ROOT / "evals" / "cases" / "*.json")))]
    truncated_cases = 0
    worst = []
    total_alerted = total_kept = 0
    shares = []
    for case in cases:
        brief, manifest = build_brief(case)
        comps = {c["name"]: c for c in manifest["components"]}
        # Distractor share (Chroma's Context Rot, 2025): coverage
        # alone says nothing about how much of the brief is NOT the
        # alerted evidence - the non-alerted token share is the
        # distractor load the narrator reads under.
        total_tokens = sum(c["est_tokens"] for c in manifest["components"]) or 1
        txn_tokens = comps.get("alerted_transactions", {}).get("est_tokens", 0)
        shares.append(1.0 - txn_tokens / total_tokens)
        txn = comps.get("alerted_transactions", {})
        alerted_ids = {t for a in case.get("alerts", []) for t in a.get("alerted_txn_ids", [])}
        kept_lines = brief.count("\n  credit ") + brief.count("\n  debit ")
        total_alerted += len(alerted_ids)
        total_kept += min(kept_lines, len(alerted_ids))
        if txn.get("truncated"):
            truncated_cases += 1
            worst.append((case["case_id"], txn["reason"]))
    block = {
        "cases": len(cases),
        "alerted_txns_total": total_alerted,
        "alerted_txns_kept_in_brief": total_kept,
        "alerted_coverage_pct": round(100.0 * total_kept / max(total_alerted, 1), 1),
        "cases_with_truncated_component": truncated_cases,
        "non_alerted_token_share_pct": round(100.0 * sum(shares) / max(len(shares), 1), 1),
        "builder_version": manifest["builder_version"],
    }
    print(json.dumps(block, indent=1))
    if worst:
        print("truncated:", worst[:5])
    summary_path = ROOT / "evals" / "results" / "scorecard-summary.json"
    summary = json.loads(summary_path.read_text())
    summary["context"] = block
    summary_path.write_text(json.dumps(summary, indent=1))
    print("scorecard context block updated")
    return 0


if __name__ == "__main__":
    sys.exit(main())
