"""LLM semantic-factor extractor (runs on the machine hosting LM Studio).

Round 6 of the bake-off tested meaning-facts read by a small embedding
model (zero-shot prototype scoring): semantic alone 90.1%, but mixed
with the mechanical facts it DILUTED them (94.7% < 96.7%) - the small
model's understanding is too shallow and noisy. The strong version of
the idea is a real LLM reading each case and answering the factor
questions directly. This harness is that version:

  For every bench case it sends a compact brief (customer profile,
  alerted transactions, documents) and asks for ONLY a JSON object of
  semantic factor scores (0 = absent, 1 = possible, 2 = clear):
    casino_party, crypto_party, escrow_party, lender_party,
    cash_business_party, conduit_language, purpose_concreteness,
    document_proof, story_specificity, trade_coherence
  Extractions are cached in evals/results/semantic-llm.jsonl
  (resume-safe). When all 151 exist, it scores arm S3: mechanical
  facts + LLM semantic facts, fused with the hashing text rank -
  against the 96.7% bar.

The LLM judges MEANING only, for the evidence layer. It never sees
expected outcomes and never touches a decision.

Run (LM Studio up, model loaded):
    python evals/run_semantic_llm.py
Or against any OpenAI-compatible API (e.g. a free-tier cloud LLM):
    AML_LLM_BASE=https://api.groq.com/openai/v1 \
    AML_LLM_MODEL=openai/gpt-oss-120b AML_LLM_API_KEY=... \
    python evals/run_semantic_llm.py
Calls are paced (~2.2s apart) to sit inside free-tier rate limits.
Exits 2 with instructions if the endpoint is unreachable. Stdlib only
for the extraction phase; scoring reuses the bench harness.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))

BASE = os.environ.get("AML_LLM_BASE", "http://127.0.0.1:1234/v1")
MODEL = os.environ.get("AML_LLM_MODEL", "llama-3.2-3b-instruct")
API_KEY = os.environ.get("AML_LLM_API_KEY", "")
PACE_SECONDS = float(os.environ.get("AML_LLM_PACE", "0" if "127.0.0.1" in BASE else "2.2"))
CACHE = ROOT / "evals" / "results" / "semantic-llm.jsonl"
FIELDS = ["casino_party", "crypto_party", "escrow_party", "lender_party",
          "cash_business_party", "conduit_language", "purpose_concreteness",
          "document_proof", "story_specificity", "trade_coherence"]

PROMPT = """You are reading one bank case file. Judge only the MEANING of what is written - not the amounts. Answer with ONLY a JSON object, no other text.

Scores: 0 = absent, 1 = possible, 2 = clear.
- casino_party: a counterparty is a casino or gambling business
- crypto_party: a counterparty is a cryptocurrency service
- escrow_party: a counterparty is a real-estate escrow, title, or mortgage company
- lender_party: a counterparty is a bank or lender giving a loan
- cash_business_party: a counterparty handles cash, money orders, or cheques
- conduit_language: the descriptions say this person settles or forwards money for OTHER people (settlement, on behalf of, commission)
- purpose_concreteness: 2 = payments carry specific real purposes (payroll, rent, named invoices); 0 = purposes are vague filler (transfer, services)
- document_proof: 2 = the documents independently PROVE the story (third-party records); 1 = some documents; 0 = only the customer's own note or no documents
- story_specificity: 2 = the customer's explanation names who and exactly why, checkable; 0 = vague or no explanation
- trade_coherence: 2 = the activity language matches the customer's stated occupation/business; 0 = it contradicts it

CASE:
{brief}

JSON:"""


def _headers() -> dict:
    h = {"Content-Type": "application/json"}
    if API_KEY:
        h["Authorization"] = f"Bearer {API_KEY}"
    return h


def _post(path: str, payload: dict, timeout: int = 120) -> dict:
    req = urllib.request.Request(BASE + path, data=json.dumps(payload).encode(),
                                 headers=_headers())
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def healthy() -> bool:
    try:
        req = urllib.request.Request(BASE + "/models", headers=_headers())
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status == 200
    except Exception:
        return False


def brief(case: dict) -> str:
    seen, ledger = set(), []
    for t in case["ledger"]:
        if t["txn_id"] not in seen:
            seen.add(t["txn_id"])
            ledger.append(t)
    alert_ids = {tid for a in case["alerts"] for tid in a["alerted_txn_ids"]}
    alerted = [t for t in ledger if t["txn_id"] in alert_ids] or ledger
    cust = case.get("customer", {})
    lines = [f"Customer: occupation={cust.get('occupation')}, income={cust.get('income')}, "
             f"risk={cust.get('risk_rating')}"]
    lines.append("Alerted transactions:")
    for t in alerted[:25]:
        lines.append(f"  {t['direction']} {t['amount']} with {t['counterparty']}: {t.get('description', '')}")
    lines.append("Documents:")
    for d in case.get("documents", []):
        lines.append(f"  {d.get('type')}: {d.get('summary', '')}")
    if not case.get("documents"):
        lines.append("  (none)")
    return "\n".join(lines)


TRACE = Path(os.environ.get("AML_TRACE_PATH", ROOT / "evals" / "results" / "semantic-trace.jsonl"))


def _trace(row: dict) -> None:
    TRACE.parent.mkdir(parents=True, exist_ok=True)
    with TRACE.open("a") as fh:
        fh.write(json.dumps(row) + "\n")


def extract(case: dict) -> dict:
    """One LLM call, trace-logged mechanically (timing, shape) and
    semantically (what was asked, what came back, what had to be fixed)."""
    import hashlib
    import time as _time
    prompt = PROMPT.format(brief=brief(case))
    t0 = _time.time()
    resp = _post("/chat/completions", {"model": MODEL, "temperature": 0.0,
                                       "messages": [{"role": "user", "content": prompt}]})
    latency = round(_time.time() - t0, 2)
    text = resp["choices"][0]["message"]["content"]
    start, end = text.find("{"), text.rfind("}")
    obj = json.loads(text[start:end + 1])
    clamped = [f for f in FIELDS if f in obj and (not isinstance(obj[f], int) or not 0 <= obj[f] <= 2)]
    factors = {f: max(0, min(2, int(obj.get(f, 0)))) for f in FIELDS}
    _trace({"case_id": case["case_id"], "model": MODEL, "endpoint": BASE,
            "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest()[:12],
            "latency_s": latency, "attempts": 1, "json_ok": True,
            "fields_present": sum(1 for f in FIELDS if f in obj),
            "fields_expected": len(FIELDS), "clamped_fields": clamped,
            "factors": factors})
    return factors


def main() -> int:
    cases = [json.loads(p.read_text()) for p in sorted((ROOT / "evals" / "cases").glob("*.json"))]
    done = {}
    if CACHE.exists():
        for line in CACHE.read_text().splitlines():
            if line.strip():
                row = json.loads(line)
                done[row["case_id"]] = row["factors"]
    todo = [c for c in cases if c["case_id"] not in done]
    if todo:
        if not healthy():
            print(f"LLM endpoint {BASE} is not reachable (model {MODEL}). Start LM Studio "
                  "locally, or set AML_LLM_BASE / AML_LLM_MODEL / AML_LLM_API_KEY for a "
                  f"cloud endpoint, and re-run. {len(done)}/{len(cases)} extractions cached.")
            return 2
        with CACHE.open("a") as fh:
            for c in todo:
                factors = extract(c)
                done[c["case_id"]] = factors
                fh.write(json.dumps({"case_id": c["case_id"], "factors": factors}) + "\n")
                fh.flush()
                print(f"extracted {c['case_id']} ({len(done)}/{len(cases)})")
                if PACE_SECONDS:
                    time.sleep(PACE_SECONDS)
    if len(done) < len(cases):
        print(f"only {len(done)}/{len(cases)} extractions present; not scoring yet")
        return 1
    # Score arm S3 with the bench harness (needs the api venv deps only).
    from bench_embedders import CASES, queries_for, cosine_rank
    from bench_round2 import doc_text, majority, PREC_IDS, PRECS
    from bench_round5 import meta_of
    from bench_round6 import zrank
    from agent.rag.embeddings import HashingEmbedder
    from agent.rag.facts import case_facts
    sem = [[float(done[c["case_id"]][f]) for f in FIELDS] for c in CASES]
    mech = [case_facts(c) for c in CASES]
    scenarios = [c["alerts"][0]["scenario"] for c in CASES]
    ids = [c["case_id"] for c in CASES]
    rank_both = zrank([m + s for m, s in zip(mech, sem)], scenarios, None)
    hash_embed = HashingEmbedder().embed
    prec_vecs = [hash_embed([doc_text(d)])[0] for d in PRECS]
    agree = 0
    for qi, case in enumerate(CASES):
        _, expanded, _ = queries_for(case)
        qv = hash_embed([expanded])[0]
        hash_rank = [PREC_IDS[i].split(":", 1)[1] for i in cosine_rank(qv, prec_vecs)
                     if PREC_IDS[i] != f"precedent:{case['case_id']}"]
        fact_ids = [ids[j] for j in rank_both(qi)]
        fused = {}
        for rank in (fact_ids[:20], hash_rank[:20]):
            for r, i in enumerate(rank):
                fused[i] = fused.get(i, 0.0) + 1.0 / (60 + r)
        top = sorted(fused, key=lambda i: -fused[i])[:5]
        if majority([meta_of(i) for i in top], case):
            agree += 1
    n = len(CASES)
    print(f"S3 mechanical + LLM semantic facts  {agree}/{n} = {agree / n:.1%}")
    print("bar: F3 production fusion           146/151 = 96.7%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
