"""Pluggable text embeddings for the RAG layer.

Two implementations behind one interface (embed(texts) -> list of unit
vectors as array('f')):

- HashingEmbedder: deterministic, offline, zero-dependency. Tokens and
  bigrams are hashed into a fixed-dimension space with signed counts and
  log-tf weighting, then L2-normalised. It captures lexical similarity
  well (shared terms and phrases dominate), which is the honest baseline
  for a small, specialised corpus - and it makes the whole RAG layer
  reproducible in CI with no model download and no network.
- EndpointEmbedder: any OpenAI-compatible /embeddings endpoint (LM Studio
  locally, or a hosted API), selected by setting AML_EMBED_ENDPOINT (and
  AML_EMBED_MODEL). Same store, same retriever - the embedding model is a
  deployment choice, not a code change.

Cosine similarity over unit vectors is a dot product; the store does it in
plain Python, which is the right size for a ~150-document corpus.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import urllib.request
from array import array
from typing import List, Sequence

_TOKEN = re.compile(r"[a-z0-9$%.]+")

STOP = {"the", "a", "an", "of", "to", "in", "on", "and", "or", "is", "are",
        "with", "for", "by", "at", "from", "this", "that", "it", "as"}


def tokenize(text: str) -> List[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in STOP and len(t) > 1]


class HashingEmbedder:
    name = "hashing-768"

    def __init__(self, dim: int = 768):
        self.dim = dim

    def _vec(self, text: str) -> array:
        v = [0.0] * self.dim
        toks = tokenize(text)
        feats = toks + [f"{a} {b}" for a, b in zip(toks, toks[1:])]
        for f in feats:
            h = hashlib.md5(f.encode()).digest()
            idx = int.from_bytes(h[:4], "little") % self.dim
            sign = 1.0 if h[4] % 2 == 0 else -1.0
            v[idx] += sign
        # log-tf style dampening, then normalise
        v = [math.copysign(math.log1p(abs(x)), x) if x else 0.0 for x in v]
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return array("f", [x / norm for x in v])

    def embed(self, texts: Sequence[str]) -> List[array]:
        return [self._vec(t) for t in texts]


class EndpointEmbedder:
    def __init__(self, endpoint: str, model: str):
        self.endpoint = endpoint.rstrip("/")
        self.model = model
        self.name = f"endpoint:{model}"

    def embed(self, texts: Sequence[str]) -> List[array]:
        out: List[array] = []
        for text in texts:
            req = urllib.request.Request(
                f"{self.endpoint}/embeddings",
                data=json.dumps({"model": self.model, "input": text}).encode(),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read())
            vec = data["data"][0]["embedding"]
            norm = math.sqrt(sum(x * x for x in vec)) or 1.0
            out.append(array("f", [x / norm for x in vec]))
        return out


def get_embedder():
    endpoint = os.environ.get("AML_EMBED_ENDPOINT")
    if endpoint:
        return EndpointEmbedder(endpoint, os.environ.get("AML_EMBED_MODEL", "text-embedding"))
    return HashingEmbedder()
