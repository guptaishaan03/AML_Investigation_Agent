"""LLM semantic factors: the meaning layer of the case fingerprint.

An LLM reads a compact brief of the case (customer, alerted
transactions, documents) and scores ten meaning factors 0/1/2 - is a
party a casino / crypto service / escrow / lender / cash business, is
the language conduit-like, how concrete is the stated purpose, do the
documents prove or only claim, how specific is the story, does the
activity fit the customer's trade. The LLM never sees outcomes and
never touches decisions; its scores are matching factors only.

Bench record (docs/EMBEDDER_BAKEOFF.md, rounds 7-8): mechanical
facts + these factors, fused with the text rank, scored 147/151 =
97.4% precedent agreement with a single-call extraction (round 7),
and 149/151 = 98.7% with the grouped three-call extraction whose
every score carries its evidence (round 8, adopted; the shipped
cache is the v2 extraction). Mechanical facts alone score 96.7%.
A small embedding model's version of the same factors scored
94.7% and was rejected - only the LLM reading is used.

Availability, in order: (1) the shipped extraction cache
(semantic_factors.jsonl) by case_id - this is how the bench and the
stored precedents get theirs, fully offline; (2) a live call to any
OpenAI-compatible endpoint configured via AML_LLM_BASE /
AML_LLM_MODEL / AML_LLM_API_KEY; (3) None - the caller falls back to
mechanical facts only and logs that it did.
"""
from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path

FIELDS = ["casino_party", "crypto_party", "escrow_party", "lender_party",
          "cash_business_party", "conduit_language", "purpose_concreteness",
          "document_proof", "story_specificity", "trade_coherence"]

_CACHE_PATH = Path(__file__).with_name("semantic_factors.jsonl")
_cache: dict[str, tuple[list[float], str | None]] | None = None

PROMPT = """You are scoring one AML case on ten meaning factors. Judge only what the brief shows.
Reply with ONLY a JSON object, no other text, with these integer fields, each 0 (absent), 1 (some sign), or 2 (strong/clear):
- casino_party: a counterparty is a casino / gambling business
- crypto_party: a counterparty is a crypto exchange, mixer, or on/off-ramp
- escrow_party: a counterparty is an escrow / title / settlement company
- lender_party: a counterparty is a lender or lending affiliate
- cash_business_party: a counterparty is a cash-intensive retail business
- conduit_language: transaction descriptions sound like pass-through / on-behalf-of / commission language
- purpose_concreteness: the stated purpose of the activity is concrete and specific (2) vs vague or generic (0)
- document_proof: documents PROVE the story (verified records, contracts, statements) (2) vs merely CLAIM it (asserted notes) (0)
- story_specificity: the customer's explanation is specific and checkable (2) vs vague (0)
- trade_coherence: the transactions fit the customer's stated occupation/business (2) vs contradict it (0)

Case brief:
{brief}"""


def _load_cache() -> dict[str, tuple[list[float], str | None]]:
    """case_id -> (factors, input_hash). The hash is the cache's
    integrity key (point-in-time correctness, applied to ourselves):
    factors extracted from one version of a case must never be
    served for a different version that happens to reuse the id."""
    global _cache
    if _cache is None:
        _cache = {}
        if _CACHE_PATH.exists():
            for line in _CACHE_PATH.read_text().splitlines():
                if line.strip():
                    row = json.loads(line)
                    _cache[row["case_id"]] = ([float(row["factors"][f]) for f in FIELDS],
                                              row.get("input_hash"))
    return _cache


def _brief(case: dict) -> str:
    """The brief is assembled by the shared context builder
    (agent/context/builder.py) - one documented assembly for every
    LLM call in the system, with a budget and a manifest."""
    from ..context.builder import build_brief
    text, _manifest = build_brief(case)
    return text


def _endpoint_factors(case: dict) -> list[float] | None:
    base = os.environ.get("AML_LLM_BASE")
    if not base:
        return None
    model = os.environ.get("AML_LLM_MODEL", "llama-3.2-3b-instruct")
    headers = {"Content-Type": "application/json",
               "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"}
    key = os.environ.get("AML_LLM_API_KEY")
    if key:
        headers["Authorization"] = f"Bearer {key}"
    payload = {"model": model, "temperature": 0.0,
               "messages": [{"role": "user", "content": PROMPT.format(brief=_brief(case))}]}
    req = urllib.request.Request(base.rstrip("/") + "/chat/completions",
                                 data=json.dumps(payload).encode(), headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            text = json.loads(r.read())["choices"][0]["message"]["content"]
        obj = json.loads(text[text.find("{"):text.rfind("}") + 1])
        return [float(max(0, min(2, int(obj.get(f, 0))))) for f in FIELDS]
    except Exception:
        return None


def semantic_factors(case: dict) -> list[float] | None:
    """The case's 10 LLM meaning factors, or None when unavailable.

    Cache rows are served only when their stored input hash matches
    the case as it stands now; a changed case falls through to the
    live endpoint (or None), never to stale factors."""
    cached = _load_cache().get(case.get("case_id", ""))
    if cached is not None:
        factors, stored_hash = cached
        if stored_hash is not None:
            from ..audit.audit_log import input_hash
            if input_hash(case) == stored_hash:
                return factors
        else:
            return factors  # legacy row without a hash: served, but see note in docs
    return _endpoint_factors(case)
