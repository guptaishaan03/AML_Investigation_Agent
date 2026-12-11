"""Gated narration eval: the justification gate, measured (2026-12-10).

The companion to run_llm_eval.py. That eval measures the RAW model:
one call, no verification - and the raw model passes ~0% because its
numbers stray and its next actions drift. This eval measures the
PRODUCTION path: the same model behind verify-and-repair
(agent/graph/justification_gate.py). Per case it records the gate's
verdict - verified (and after how many attempts) or failed closed -
written incrementally and resumable exactly like the raw eval.
A failed-closed case is a completed measurement, not an error:
the gate's promise is that every case ends verified or explicitly
failed, never silently unverified, and this scorecard is the proof.

Transport seams (_post, healthy) are module-level so a driver can
point the eval at another endpoint, same pattern as the raw eval.

Run: python evals/run_llm_eval_gated.py
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))

BASE = os.environ.get("AML_LLM_BASE", "http://127.0.0.1:1234/v1")
MODEL = os.environ.get("AML_LLM_MODEL", "llama-3.2-3b-instruct")
PACE = float(os.environ.get("AML_LLM_PACE", "0"))


def _post(path, payload):
    req = urllib.request.Request(
        BASE + path, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer lm-studio"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())


def healthy() -> bool:
    try:
        req = urllib.request.Request(BASE + "/models")
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status == 200
    except Exception:
        return False


def main() -> int:
    if not healthy():
        print("LLM endpoint is not reachable at", BASE)
        return 2
    import tempfile

    from agent.graph.justification_gate import verify_and_repair
    from agent.graph.node_llm_justification import build_messages, validate_justification
    from agent.policy_engine.policy_engine import PolicyEngine
    from bridge import to_enriched
    from config.prompts import AML_SYSTEM_PROMPT
    from scorer import load_cases

    tmp = Path(tempfile.mkdtemp())
    engine = PolicyEngine(policy_path=ROOT / "policies" / "policy_v1.json",
                          audit_log_path=tmp / "audit.jsonl",
                          decision_output_path=tmp / "decisions.jsonl",
                          append_outputs=False)
    preds = [json.loads(l) for l in open(ROOT / "evals" / "results" / "predictions-v5.jsonl")]
    by_id = {p["case_id"]: p for p in preds}
    cases = load_cases(ROOT / "evals" / "cases")

    out_path = ROOT / "evals" / "results" / "llm-gated-predictions.jsonl"
    rows = []
    if out_path.exists():
        rows = [json.loads(l) for l in out_path.read_text().splitlines() if l.strip()]
    done_ids = {r["case_id"] for r in rows}
    if done_ids:
        print(f"resuming: {len(done_ids)} cases already gated, {len(cases) - len(done_ids)} to go")
    fh = out_path.open("a")

    for case in cases:
        if case["case_id"] in done_ids:
            continue
        p = by_id[case["case_id"]]
        pd = engine.evaluate_enriched_case(to_enriched(case))
        policy = {"decision": p["decision"], "confidence": pd.confidence,
                  "reasons": pd.reasons,
                  "required_next_actions": pd.required_next_actions,
                  "debug_signals": pd.debug_signals}
        findings = {"counterparties": p["counterparties"]}

        def generate(repair_notes, _policy=policy):
            messages = build_messages(_policy, AML_SYSTEM_PROMPT)
            if repair_notes:
                messages = messages + [{"role": "user", "content": repair_notes}]
            resp = _post("/chat/completions", {"model": MODEL, "temperature": 0.2,
                                               "messages": messages})
            text = resp["choices"][0]["message"]["content"]
            try:
                parsed = json.loads(text[text.index("{"):text.rindex("}") + 1])
                return validate_justification(parsed)
            except Exception:
                return {}  # unparseable: the gate's format check drives the repair

        try:
            gate = verify_and_repair(generate, policy, findings, p["totals"])
        except Exception as e:
            print(f"{case['case_id']}: call failed ({type(e).__name__}) - left for the next run")
            continue
        if PACE:
            time.sleep(PACE)
        row = {"case_id": case["case_id"], "status": gate["status"],
               "attempts": gate["attempts"], "checks": gate["checks"],
               "failures": gate["failures"], "stray_numbers": gate["stray_numbers"]}
        rows.append(row)
        fh.write(json.dumps(row) + "\n")
        fh.flush()
        print(f"gated {case['case_id']} ({len(rows)}/{len(cases)}) "
              f"status={gate['status']} attempts={gate['attempts']}")
    fh.close()

    verified = sum(1 for r in rows if r["status"] == "verified")
    failed = sum(1 for r in rows if r["status"] == "failed")
    mean_attempts = (sum(r["attempts"] for r in rows) / len(rows)) if rows else 0.0
    complete = len(rows) >= len(cases)
    (ROOT / "evals" / "results" / "llm-gated-scorecard.md").write_text(
        "# Gated narration scorecard (verify-and-repair)\n"
        f"Model: {MODEL} via {BASE} · cases gated: {len(rows)}/{len(cases)}\n"
        f"Verified: {verified}/{len(rows)} ({(verified / len(rows) * 100 if rows else 0):.1f}%) · "
        f"Failed closed: {failed}/{len(rows)} · Mean attempts: {mean_attempts:.2f}\n"
        "Accounting: verified + failed closed = every case; nothing ships unverified.\n"
        + ("" if complete else "PARTIAL RUN - rerun to resume.\n")
        + "Per-case detail: llm-gated-predictions.jsonl · Raw-model comparison: llm-scorecard.md\n")
    print(f"gated {len(rows)}/{len(cases)}; verified {verified}, failed closed {failed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
