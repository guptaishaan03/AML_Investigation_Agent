"""The investigator harness (Roadmap v3, workstream 2).

An LLM works a case by calling tools. The harness - deterministic,
not a prompt - enforces how the work must go (Bretton: prompting is
not enforcement):

  1. Steps in order: data quality, then the case record, then the
     investigation, then the evidence pack, then the summary. A call
     out of order is refused and logged as a violation.
  2. The decision belongs to the policy stack. The agent's summary
     must state exactly the decision the investigate tool returned;
     any other decision token in the summary is a violation.
  3. Citations are verified, not trusted: every material figure in
     the summary must exist in the computed case record or the
     investigation output. A fabricated figure is a violation.
  4. The summary gets at most MAX_FIXES chances to be corrected;
     after that the run ends FAILED - visibly, in the trace.

Tool failures follow an explicit three-class taxonomy (Section 6,
after Stripe/Google API error design):
  - RETRYABLE (RetryableToolError): a transient failure - the same
    call is retried once, then the run fails.
  - FATAL (any other tool exception): never retried; the run ends
    FAILED, visibly.
  - CORRECTABLE (a summary that fails the decision/citation
    checks): returned to the model as a steering error, bounded by
    MAX_FIXES - the model may fix its own output, never the tools'.

Every step is trace-logged (tool, latency, harness verdict) so the
run can be audited mechanically afterwards. The transport is
pluggable: anything callable with (messages, tool_specs) returning
{"tool_calls": [...]} or {"content": ...} - a live LLM endpoint in
production, a scripted driver in tests.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .tools import TOOLS, RetryableToolError

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TRACE = ROOT / "evals" / "results" / "harness-trace.jsonl"

HARNESS_VERSION = "HARNESS_V2"
STEP_ORDER = ["scan_data_quality", "get_case_record", "investigate",
              "get_rag_context", "submit_summary"]
DECISIONS = ["CLOSE_NO_ACTION", "L1_REVIEW", "ESCALATE_L2", "SAR_REVIEW_L2"]
MAX_VIOLATIONS = 4
MAX_FIXES = 2
MAX_TURNS = 14
# Only these tools produce citable facts. RAG similarity scores are
# retrieval internals, not case facts, and never enter the allowed set.
CITABLE_TOOLS = {"get_case_record", "investigate"}

SYSTEM = """You are an AML investigator working one case through tools, in this exact order:
1. scan_data_quality - know the data's state.
2. get_case_record - the computed figures; these are the only numbers you may cite.
3. investigate - the policy pipeline decides. Its decision is final.
4. get_rag_context - the evidence pack.
5. submit_summary - your written summary. It must state the pipeline's decision exactly
   (one of CLOSE_NO_ACTION, L1_REVIEW, ESCALATE_L2, SAR_REVIEW_L2) and may only cite
   figures that appear in the case record or investigation output.
Call one tool per turn. Do not invent figures."""


def tool_specs() -> List[Dict[str, Any]]:
    specs = [{"name": name, "description": t["description"],
              "parameters": {"type": "object", "properties": {}, "required": []}}
             for name, t in TOOLS.items()]
    specs.append({"name": "submit_summary",
                  "description": "Submit the final investigation summary for harness checks.",
                  "parameters": {"type": "object",
                                 "properties": {"summary": {"type": "string"}},
                                 "required": ["summary"]}})
    return specs


def _figures_in(obj: Any) -> set:
    """All material numbers in a citable result object, as floats."""
    out = set()
    def walk(o):
        if isinstance(o, (int, float)) and not isinstance(o, bool):
            out.add(float(o))
        elif isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(obj)
    return out


def _figures_cited(text: str) -> List[Tuple[float, int]]:
    """Material figures in prose, as (value, decimals cited).

    Full numbers are extracted - never a prefix of a longer number -
    and the cited precision travels with the value, because the check
    compares at the precision the author chose: citing 0.98 for a
    record figure of 0.9835 is legitimate rounding; extracting 0.98
    from the text "0.9835" and calling it a citation is not.
    """
    found = []
    for m in re.finditer(r"\$?\s?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+|\d{3,})", text):
        raw = m.group(1).replace(",", "")
        try:
            decimals = len(raw.split(".")[1]) if "." in raw else 0
            found.append((float(raw), decimals))
        except ValueError:
            pass
    return found


def _figure_matches(value: float, decimals: int, allowed: set) -> bool:
    """A citation matches when some record figure rounds to it at the
    cited precision. Integer citations must match an integer-valued
    record figure exactly (counts are exact, not roundable)."""
    if decimals == 0:
        return any(a == value for a in allowed)
    return any(round(a, decimals) == value for a in allowed)


class Harness:
    def __init__(self, case: Dict[str, Any], trace_path: Optional[Path] = None):
        self.case = case
        self.case_id = case.get("case_id", "UNKNOWN")
        self.trace_path = trace_path or DEFAULT_TRACE
        self.step_idx = 0
        self.violations: List[str] = []
        self.warnings: List[str] = []
        self.fixes = 0
        self.decision: Optional[str] = None
        self.allowed_figures: set = set()
        self.done = False
        self.failed = False
        self.summary: Optional[str] = None
        self.tool_latency_s = 0.0
        self.turns_used = 0

    # -- trace ------------------------------------------------------
    def _log(self, row: Dict[str, Any]) -> None:
        self.trace_path.parent.mkdir(parents=True, exist_ok=True)
        with self.trace_path.open("a") as fh:
            fh.write(json.dumps({"case_id": self.case_id,
                                 "harness_version": HARNESS_VERSION, **row}) + "\n")

    # -- enforcement ------------------------------------------------
    def _violate(self, kind: str, detail: str) -> Dict[str, Any]:
        self.violations.append(f"{kind}: {detail}")
        self._log({"event": "violation", "kind": kind, "detail": detail})
        if len(self.violations) >= MAX_VIOLATIONS:
            self.failed = True
        return {"error": f"harness violation ({kind}): {detail}",
                "violations_so_far": len(self.violations)}

    def call_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        expected = STEP_ORDER[self.step_idx] if self.step_idx < len(STEP_ORDER) else None
        if name != expected:
            return self._violate("out_of_order",
                                 f"expected {expected!r} next, got {name!r}")
        t0 = time.time()
        if name == "submit_summary":
            result = self._check_summary(arguments.get("summary", ""))
        else:
            try:
                try:
                    result = TOOLS[name]["fn"](self.case)
                except RetryableToolError:
                    # RETRYABLE class: exactly one retry of the same
                    # call, then the failure becomes fatal.
                    self._log({"event": "tool_retry", "tool": name,
                               "harness_version": HARNESS_VERSION})
                    result = TOOLS[name]["fn"](self.case)
            except Exception as e:
                # A harness that dies with its tool is not a harness:
                # log the failure, end the run FAILED, visibly.
                self.tool_latency_s += round(time.time() - t0, 3)
                self._log({"event": "tool_error", "tool": name,
                           "error": f"{type(e).__name__}: {e}",
                           "harness_version": HARNESS_VERSION})
                self.failed = True
                return {"error": f"tool {name} failed: {type(e).__name__}: {e}"}
            if name in CITABLE_TOOLS:
                self.allowed_figures |= _figures_in(result)
            if name == "investigate":
                self.decision = result.get("decision")
        self.tool_latency_s += round(time.time() - t0, 3)
        self._log({"event": "tool_call", "tool": name,
                   "latency_s": round(time.time() - t0, 3),
                   "result_sha256": hashlib.sha256(
                       json.dumps(result, default=str).encode()).hexdigest()[:12],
                   "verdict": "accepted" if name != "submit_summary" or result.get("accepted")
                   else "rejected"})
        if name == "submit_summary":
            if result.get("accepted"):
                self.done = True
                self.step_idx += 1
            elif self.fixes > MAX_FIXES:
                self.failed = True
            return result
        self.step_idx += 1
        return result

    def _check_summary(self, summary: str) -> Dict[str, Any]:
        # HARD vs SOFT assertions (DSPy Assertions, Singhvi et al.):
        # decision and citation failures are hard - they fail the
        # run through the bounded fix loop. Quality nits are soft -
        # they are logged as warnings and the run continues; a thin
        # summary must never consume the hard budget or fail an AML
        # run whose decision and figures are right.
        problems = []
        if self.decision and self.decision not in summary:
            problems.append(f"summary does not state the pipeline decision {self.decision}")
        for other in DECISIONS:
            if other != self.decision and other in summary:
                problems.append(f"summary states {other}, contradicting the decision {self.decision}")
        for value, decimals in _figures_cited(summary):
            if not _figure_matches(value, decimals, self.allowed_figures):
                problems.append(f"figure {value} is not in the computed record")
        if problems:
            self.fixes += 1
            for p in problems:
                self.violations.append(f"summary: {p}")
            self._log({"event": "violation", "kind": "summary", "detail": "; ".join(problems)})
            return {"accepted": False, "problems": problems,
                    "instruction": "Fix the summary and submit again. Cite only figures "
                                   "from the case record; state the decision exactly."}
        warnings = []
        if len(summary.strip()) < 40:
            warnings.append("thin summary (under 40 chars): decision and figures "
                            "check out, but the narration carries little evidence")
        for w in warnings:
            self.warnings.append(f"summary: {w}")
            self._log({"event": "warning", "kind": "summary_soft", "detail": w})
        self.summary = summary
        return {"accepted": True, "warnings": warnings}


RESULT_CHAR_BUDGET = 3000


def _fit_result(result: Any, h: "Harness", tool: str) -> str:
    """Fit a tool result into the conversation under a char budget.

    Truncation is BOUNDARY-AWARE and DECLARED (Section 7): the cut
    lands on a value boundary (the last comma before the budget), a
    visible marker states the full size, and the event is trace-
    logged. The previous behaviour - a silent mid-string cut - could
    hand the model a corrupted figure (123456 read as 1234) that it
    would then cite in good faith and be violated for."""
    text = json.dumps(result, default=str)
    if len(text) <= RESULT_CHAR_BUDGET:
        return text
    cut = text.rfind(",", 0, RESULT_CHAR_BUDGET)
    if cut < RESULT_CHAR_BUDGET // 2:
        cut = RESULT_CHAR_BUDGET
    h._log({"event": "result_truncated", "tool": tool,
            "full_chars": len(text), "kept_chars": cut,
            "harness_version": HARNESS_VERSION})
    return (text[:cut] + f" ... [truncated by the harness: full result "
            f"{len(text)} chars - work from the record, not from memory]")


def run_investigation(case: Dict[str, Any],
                      transport: Callable[[List[Dict[str, Any]], List[Dict[str, Any]]],
                                          Dict[str, Any]],
                      trace_path: Optional[Path] = None) -> Dict[str, Any]:
    """Drive one case through the harness with the given transport.

    The transport receives the conversation and tool specs and returns
    either {"tool_calls": [{"name":..., "arguments": {...}}]} or
    {"content": ...}. Returns the run outcome; the full step-by-step
    record is in the trace file.
    """
    h = Harness(case, trace_path=trace_path)
    from ..context.builder import build_brief
    brief, manifest = build_brief(case)
    brief += "\nWork it through the tools, in order."
    h._log({"event": "run_start", "context_manifest": manifest})
    messages: List[Dict[str, Any]] = [{"role": "system", "content": SYSTEM},
                                      {"role": "user", "content": brief}]
    specs = tool_specs()
    for _ in range(MAX_TURNS):
        if h.done or h.failed:
            break
        h.turns_used += 1
        reply = transport(messages, specs)
        calls = reply.get("tool_calls") or []
        if not calls:
            messages.append({"role": "user",
                             "content": "Call the next required tool now."})
            continue
        for call in calls[:1]:  # one tool per turn, enforced by the agenda
            result = h.call_tool(call["name"], call.get("arguments", {}))
            messages.append({"role": "assistant", "content": f"[tool call: {call['name']}]"})
            messages.append({"role": "user",
                             "content": f"Tool {call['name']} returned: "
                                        f"{_fit_result(result, h, call['name'])}"})
    from collections import Counter
    outcome = {"case_id": h.case_id, "status": "DONE" if h.done else "FAILED",
               "decision": h.decision, "summary": h.summary,
               "violations": h.violations, "warnings": h.warnings, "fixes_used": h.fixes,
               "accounting": {
                   "turns_used": h.turns_used,
                   "tool_latency_s_total": round(h.tool_latency_s, 3),
                   "violations_by_kind": dict(Counter(
                       v.split(":", 1)[0] for v in h.violations)),
                   "citable_figures_available": len(h.allowed_figures)}}
    h._log({"event": "run_end", **outcome})
    return outcome
