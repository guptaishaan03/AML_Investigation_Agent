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


def main() -> int:
    if not healthy():
        print("LLM endpoint is not reachable at", BASE)
        print("Start LM Studio with", MODEL, "loaded, or set AML_LLM_BASE / AML_LLM_MODEL")
        return 2
    from agent.evaluator.justification_checks import check_justification
    from config.prompts import AML_SYSTEM_PROMPT
    from scorer import load_cases

    preds = [json.loads(l) for l in open(ROOT / "evals" / "results" / "predictions-v5.jsonl")]
    by_id = {p["case_id"]: p for p in preds}
    cases = load_cases(ROOT / "evals" / "cases")
    rows, graded = [], 0
    for case in cases:
        p = by_id[case["case_id"]]
        user = json.dumps({"decision": p["decision"], "key_figures": p["totals"],
                           "counterparty_record": p["counterparties"],
                           "instruction": "Write the justification JSON with keys case_summary, "
                                          "risk_assessment_summary, policy_alignment_explanation, "
                                          "recommended_action_rationale. Use ONLY the figures given."})
        import hashlib
        t0 = time.time()
        try:
            resp = _post("/chat/completions", {"model": MODEL, "temperature": 0.2,
                                               "messages": [{"role": "system", "content": AML_SYSTEM_PROMPT},
                                                            {"role": "user", "content": user}]})
            text = resp["choices"][0]["message"]["content"]
            narrative = json.loads(text[text.index("{"):text.rindex("}") + 1])
        except Exception as e:
            rows.append({"case_id": case["case_id"], "error": f"{type(e).__name__}: {e}",
                         "trace": {"model": MODEL, "latency_s": round(time.time() - t0, 2),
                                   "prompt_sha256": hashlib.sha256(user.encode()).hexdigest()[:12]}})
            continue
        trace = {"model": MODEL, "latency_s": round(time.time() - t0, 2),
                 "prompt_sha256": hashlib.sha256(user.encode()).hexdigest()[:12]}
        if PACE:
            time.sleep(PACE)
        result = check_justification(narrative, decision=p["decision"],
                                     key_figures=p["totals"], counterparties=p["counterparties"])
        rows.append({"case_id": case["case_id"], "passed": result["passed"],
                     "checks": result["checks"], "trace": trace})
        graded += 1
    passed = sum(1 for r in rows if r.get("passed"))
    out = ROOT / "evals" / "results"
    (out / "llm-predictions.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    (out / "llm-scorecard.md").write_text(
        f"# LLM justification scorecard\nModel: {MODEL} via {BASE} · cases graded: {graded}/{len(cases)}\n"
        f"Evaluator-lite pass: {passed}/{graded} ({(passed / graded * 100 if graded else 0):.1f}%)\n"
        "Per-case detail: llm-predictions.jsonl\n")
    print(f"graded {graded}/{len(cases)} narratives; Evaluator-lite pass {passed}/{graded}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
