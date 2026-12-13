"""LLM phase harness (prepared; runs on the machine hosting LM Studio).

For every eval case: take the deterministic pipeline's decision + findings,
ask the local LLM (LM Studio, OpenAI-compatible endpoint) to write the
justification, then grade every narrative with Evaluator-lite. The LLM never
decides — it narrates the decision it is given, and the grader checks that
every number it writes exists in the computed record.

Run (with LM Studio up and the model loaded):
    python evals/run_llm_eval.py
Exits 2 with instructions if LM Studio is unreachable. Stdlib only.
"""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))

import os
import time

# Endpoint-flexible (Roadmap v3, workstream 4): LM Studio by default,
# any OpenAI-compatible endpoint via the AML_LLM_* env convention the
# semantic harness uses. Every call is trace-logged into the output
# rows (latency, prompt hash, attempts) - no black-box LLM phases.
BASE = os.environ.get("AML_LLM_BASE", "http://127.0.0.1:1234/v1")
MODEL = os.environ.get("AML_LLM_MODEL", "llama-3.2-3b-instruct")
API_KEY = os.environ.get("AML_LLM_API_KEY")
PACE = float(os.environ.get("AML_LLM_PACE", "0"))


def _post(path: str, payload: dict, timeout: int = 120) -> dict:
    headers = {"Content-Type": "application/json",
               "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"}
    if API_KEY:
        headers["Authorization"] = f"Bearer {API_KEY}"
    req = urllib.request.Request(BASE + path, data=json.dumps(payload).encode(),
                                 headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def healthy() -> bool:
    try:
        req = urllib.request.Request(BASE + "/models")
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status == 200
    except Exception:
        return False


from agent.evaluator.number_provenance import classify_strays  # noqa: E402 - production home since 2026-12-10


def main() -> int:
    if not healthy():
        print("LLM endpoint is not reachable at", BASE)
        print("Start LM Studio with", MODEL, "loaded, or set AML_LLM_BASE / AML_LLM_MODEL")
        return 2
    # Repaired 2026-12-09: the eval had rotted against two renames -
    # the evaluator is evaluate_justification(justification, findings,
    # key_figures, policy), and the prompt is the production one
    # (build_messages over the policy slice), not a hand-rolled
    # substitute. The policy record is recomputed per case from the
    # engine, with the decision overridden to the final pipeline
    # decision the narrative must state.
    import tempfile

    from agent.evaluator.justification_checks import evaluate_justification
    from agent.graph.node_llm_justification import build_messages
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
    # Resumable (2026-12-09): rows are appended and flushed as each
    # case is graded, and a restart keeps every graded row - the
    # first live run died silently mid-bench and lost everything
    # because results were written only at the end. Error rows are
    # NOT kept: a case that failed on quota is retried next run.
    pred_path = ROOT / "evals" / "results" / "llm-predictions.jsonl"
    rows, graded = [], 0
    if pred_path.exists():
        for line in pred_path.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                if "passed" in r:
                    rows.append(r)
                    graded += 1
    done_ids = {r["case_id"] for r in rows}
    if done_ids:
        print(f"resuming: {graded} narratives already graded, {len(cases) - graded} to go")
    pred_fh = pred_path.open("a")
    for case in cases:
        if case["case_id"] in done_ids:
            continue
        p = by_id[case["case_id"]]
        pd = engine.evaluate_enriched_case(to_enriched(case))
        policy = {"decision": p["decision"], "confidence": pd.confidence,
                  "reasons": pd.reasons,
                  "required_next_actions": pd.required_next_actions,
                  "debug_signals": pd.debug_signals}
        messages = build_messages(policy, AML_SYSTEM_PROMPT)
        user = messages[-1]["content"]
        import hashlib
        t0 = time.time()
        try:
            resp = _post("/chat/completions", {"model": MODEL, "temperature": 0.2,
                                               "messages": messages})
            text = resp["choices"][0]["message"]["content"]
            narrative = json.loads(text[text.index("{"):text.rindex("}") + 1])
        except Exception as e:
            print(f"{case['case_id']}: call failed ({type(e).__name__}) - left for the next run")
            continue
        trace = {"model": MODEL, "latency_s": round(time.time() - t0, 2),
                 "prompt_sha256": hashlib.sha256(user.encode()).hexdigest()[:12]}
        if PACE:
            time.sleep(PACE)
        result = evaluate_justification(narrative, {"counterparties": p["counterparties"]},
                                        p["totals"], policy)
        strays = [] if result["checks"]["groundedness_numbers"] else classify_strays(
            narrative, {"counterparties": p["counterparties"]}, p["totals"], policy)
        row = {"case_id": case["case_id"], "passed": result["passed"],
               "checks": result["checks"], "failures": result["failures"],
               "stray_numbers": strays,
               "narrative": narrative, "trace": trace}
        rows.append(row)
        pred_fh.write(json.dumps(row) + "\n")
        pred_fh.flush()
        graded += 1
        print(f"graded {case['case_id']} ({graded}/{len(cases)}) passed={result['passed']}")
    pred_fh.close()
    passed = sum(1 for r in rows if r.get("passed"))
    out = ROOT / "evals" / "results"
    complete = graded >= len(cases)
    (out / "llm-scorecard.md").write_text(
        f"# LLM justification scorecard\nModel: {MODEL} via {BASE} · cases graded: {graded}/{len(cases)}\n"
        f"Evaluator-lite pass: {passed}/{graded} ({(passed / graded * 100 if graded else 0):.1f}%)\n"
        + ("" if complete else f"PARTIAL RUN - {len(cases) - graded} cases ungraded (call failures, usually quota); rerun to resume.\n")
        + "Per-case detail: llm-predictions.jsonl\n")
    print(f"graded {graded}/{len(cases)} narratives; Evaluator-lite pass {passed}/{graded}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
