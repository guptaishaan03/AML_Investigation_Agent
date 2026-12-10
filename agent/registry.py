"""Layer registry (improvement Chunk 6): one manifest, drift-checked.

Doctrine, policy, calibration, explanation, scorer and dataset are layered,
independently versioned, and frozen once scored against (docs/VERSIONING.md).
`config/layers.json` is the single source of truth for what the pipeline IS;
verify_drift() fails loudly if code constants, the policy file, or the dataset
no longer match the manifest — a silent change to any layer invalidates every
scorecard that cites the pipeline version.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "config" / "layers.json"


def load_manifest() -> Dict[str, Any]:
    return json.loads(MANIFEST_PATH.read_text())


def pipeline_version() -> str:
    return load_manifest()["pipeline"]


def dataset_fingerprint(cases_dir: Path | None = None) -> str:
    cases_dir = cases_dir or (ROOT / "evals" / "cases")
    h = hashlib.sha256()
    for p in sorted(Path(cases_dir).glob("*.json")):
        h.update(p.name.encode())
        h.update(p.read_bytes())
    return h.hexdigest()


def verify_drift() -> List[str]:
    """Returns a list of drift problems; empty means the pipeline is exactly
    what the manifest says it is."""
    m = load_manifest()
    problems: List[str] = []
    layers = m["layers"]

    pol = layers["policy"]
    actual = hashlib.sha256((ROOT / pol["file"]).read_bytes()).hexdigest()
    if actual != pol["sha256"]:
        problems.append(f"policy file {pol['file']} changed (sha256 mismatch) — bump version, never edit a frozen policy")

    from agent.calibration import movement_floor
    cal = layers["calibration_floor"]["parameters"]
    for key, expected in cal.items():
        got = getattr(movement_floor, key, None)
        if got != expected:
            problems.append(f"calibration constant {key}: manifest {expected!r} != code {got!r}")
    if movement_floor.LAYER_VERSION != layers["calibration_floor"]["version"]:
        problems.append("calibration LAYER_VERSION does not match manifest")

    from agent.explanations import explanation_check
    exp = layers["explanation"]["parameters"]
    if sorted(explanation_check.VERIFIED_TYPES) != exp["VERIFIED_TYPES"]:
        problems.append("explanation VERIFIED_TYPES differ from manifest")
    if sorted(explanation_check.DOWNGRADABLE) != exp["DOWNGRADABLE"]:
        problems.append("explanation DOWNGRADABLE differs from manifest")
    if explanation_check.LAYER_VERSION != layers["explanation"]["version"]:
        problems.append("explanation LAYER_VERSION does not match manifest")

    if "auto_reviewer" in layers:
        from agent.reviewer import auto_reviewer
        rev = layers["auto_reviewer"]["parameters"]
        for key, expected in rev.items():
            got = getattr(auto_reviewer, key, None)
            if got != expected:
                problems.append(f"auto_reviewer constant {key}: manifest {expected!r} != code {got!r}")
        if auto_reviewer.LAYER_VERSION != layers["auto_reviewer"]["version"]:
            problems.append("auto_reviewer LAYER_VERSION does not match manifest")

    # Roadmap v3 layers (registered under the same discipline).
    if "context_builder" in layers:
        from agent.context import builder as _ctx
        ent = layers["context_builder"]
        for key, expected in ent["parameters"].items():
            got = getattr(_ctx, key, None)
            if got != expected:
                problems.append(f"context_builder constant {key}: manifest {expected!r} != code {got!r}")
        if _ctx.BUILDER_VERSION != ent["version"]:
            problems.append("context_builder BUILDER_VERSION does not match manifest")

    if "investigator_harness" in layers:
        from agent.harness import investigator as _harness
        ent = layers["investigator_harness"]
        for key, expected in ent["parameters"].items():
            got = getattr(_harness, key, None)
            if got != expected:
                problems.append(f"investigator_harness constant {key}: manifest {expected!r} != code {got!r}")
        if _harness.HARNESS_VERSION != ent["version"]:
            problems.append("investigator_harness HARNESS_VERSION does not match manifest")

    if "mcp_server" in layers:
        try:
            from mcp_server import server as _mcp
            if _mcp.MCP_SERVER_VERSION != layers["mcp_server"]["version"]:
                problems.append("mcp_server MCP_SERVER_VERSION does not match manifest")
        except ImportError:
            pass  # the MCP SDK is optional for the core pipeline; version check applies when installed

    if "detection" in layers:
        from agent.detection import detector as _det
        if _det.DETECTOR_VERSION != layers["detection"]["version"]:
            problems.append("detection DETECTOR_VERSION does not match manifest")

    if "rag_retrieval" in layers:
        from agent.rag import retriever as _ret
        rag = layers["rag_retrieval"]
        if _ret.RETRIEVER_VERSION != rag["version"]:
            problems.append("rag_retrieval RETRIEVER_VERSION does not match manifest")
        for key, expected in rag.get("parameters", {}).items():
            if getattr(_ret, key, None) != expected:
                problems.append(f"rag_retrieval parameter {key}: manifest {expected} != code {getattr(_ret, key, None)}")
        # Staleness: an index built from an older dataset is derived
        # data past its validity - detectable via its provenance stamp.
        from agent.rag.store import DEFAULT_DB as _RAG_DB
        if Path(_RAG_DB).exists():
            meta_path = Path(_RAG_DB).with_suffix(".meta.json")
            if not meta_path.exists():
                problems.append("RAG index has no provenance stamp - rebuild with python -m agent.rag.build")
            elif json.loads(meta_path.read_text()).get("dataset_fingerprint") != dataset_fingerprint():
                problems.append("RAG index is stale (built from a different dataset) - rebuild with python -m agent.rag.build")

    ds = layers["dataset"]
    if dataset_fingerprint() != ds["fingerprint_sha256"]:
        problems.append("dataset changed since DS_V1 freeze (fingerprint mismatch) — bump dataset version and re-baseline scorecards")
    count = len(list((ROOT / ds["cases_dir"]).glob("*.json")))
    if count != ds["case_count"]:
        problems.append(f"dataset case count: manifest {ds['case_count']} != actual {count}")
    return problems


def verify_rule_inventory() -> list:
    """Rule-inventory governance (Hodgson): every rule that can fire
    must be owned and in-date. Returns a list of problems ([] = clean):
    a detector scenario with no inventory entry, an entry naming no
    live rule, a missing owner/category, or a review date passed."""
    import re
    from datetime import date
    problems = []
    inv_path = ROOT / "config" / "rule_inventory.json"
    if not inv_path.exists():
        return ["rule inventory missing: config/rule_inventory.json"]
    inv = {r["id"]: r for r in json.loads(inv_path.read_text())["rules"]}
    live = set()
    det_src = (ROOT / "agent" / "detection" / "detector.py").read_text()
    live |= {f"detect.{s}" for s in set(re.findall(r'_alert\("([a-z_]+)"', det_src))}
    pol = json.loads((ROOT / "policies" / "policy_v1.json").read_text())
    live |= {f"policy.{g}" for g in
             ("hard_escalation_rules", "strong_escalation_rules", "l1_review_rules", "close_rules")
             if g in pol}
    live |= {"calibration.movement_floor.pattern", "calibration.movement_floor.refund",
             "calibration.movement_floor.crypto_outflow",
             "reviewer.sar_structuring", "reviewer.sar_cash_geo",
             "reviewer.sar_senior_exploitation", "reviewer.weak_exposure_downgrade",
             "reviewer.evidence_mismatch_hold", "explanation.verified_doc_downgrade"}
    for rid in sorted(live - set(inv)):
        problems.append(f"rule {rid} can fire but has no inventory entry")
    for rid in sorted(set(inv) - live):
        problems.append(f"inventory entry {rid} names no live rule")
    today = date.today().isoformat()
    for rid, r in inv.items():
        if not r.get("owner") or not r.get("category"):
            problems.append(f"rule {rid} lacks an owner or category")
        if r.get("review_date", "") < today:
            problems.append(f"rule {rid} review date {r.get('review_date')} has passed")
    return problems
