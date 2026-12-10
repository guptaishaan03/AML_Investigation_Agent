"""Observability: dependency-free metrics in Prometheus format
(Roadmap v3, workstream 5).

Two kinds of series, kept distinct because they answer different
questions:

  - Live counters/histograms, incremented by the running process
    (requests served, investigations run, their latencies). These
    say what the service has been doing since it started.
  - Derived gauges, computed at scrape time from the system's own
    records (review-queue depth, storage integrity, registry drift,
    regression-gate status). These say whether the system can still
    prove its invariants - the SRE question, not the traffic one.

No external dependency: the registry is ~100 lines, thread-safe, and
renders the standard text exposition format any Prometheus-compatible
scraper already speaks.
"""
from __future__ import annotations

import threading
import time
from typing import Callable, Dict, List, Tuple

_lock = threading.Lock()
_counters: Dict[Tuple[str, Tuple[Tuple[str, str], ...]], float] = {}
_histograms: Dict[str, List[float]] = {}
_gauge_fns: Dict[str, Callable[[], float]] = {}
_meta: Dict[str, Tuple[str, str]] = {}  # name -> (type, help)

BUCKETS = (0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


def _key(name: str, labels: Dict[str, str]) -> Tuple[str, Tuple[Tuple[str, str], ...]]:
    return name, tuple(sorted(labels.items()))


def counter(name: str, help_text: str, value: float = 1.0, **labels: str) -> None:
    with _lock:
        _meta.setdefault(name, ("counter", help_text))
        k = _key(name, labels)
        _counters[k] = _counters.get(k, 0.0) + value


def observe(name: str, help_text: str, seconds: float) -> None:
    with _lock:
        _meta.setdefault(name, ("histogram", help_text))
        _histograms.setdefault(name, []).append(seconds)


def gauge_fn(name: str, help_text: str, fn: Callable[[], float]) -> None:
    with _lock:
        _meta.setdefault(name, ("gauge", help_text))
        _gauge_fns[name] = fn


class Timer:
    """Context manager: observe the wrapped block's duration."""

    def __init__(self, name: str, help_text: str):
        self.name, self.help_text = name, help_text

    def __enter__(self):
        self.t0 = time.time()
        return self

    def __exit__(self, *exc):
        observe(self.name, self.help_text, time.time() - self.t0)
        return False


def _labels_str(labels: Tuple[Tuple[str, str], ...]) -> str:
    if not labels:
        return ""
    return "{" + ",".join(f'{k}="{v}"' for k, v in labels) + "}"


def render() -> str:
    """The full exposition: live series plus derived gauges."""
    lines: List[str] = []
    with _lock:
        counters = dict(_counters)
        histograms = {k: list(v) for k, v in _histograms.items()}
        gauges = dict(_gauge_fns)
        meta = dict(_meta)
    for name, (typ, help_text) in sorted(meta.items()):
        lines.append(f"# HELP {name} {help_text}")
        lines.append(f"# TYPE {name} {typ}")
        if typ == "counter":
            for (n, labels), v in sorted(counters.items()):
                if n == name:
                    lines.append(f"{name}{_labels_str(labels)} {v:g}")
        elif typ == "histogram":
            obs = histograms.get(name, [])
            for b in BUCKETS:
                n = sum(1 for x in obs if x <= b)
                lines.append(f'{name}_bucket{{le="{b:g}"}} {n}')
            lines.append(f'{name}_bucket{{le="+Inf"}} {len(obs)}')
            lines.append(f"{name}_count {len(obs)}")
            lines.append(f"{name}_sum {sum(obs):.4f}")
        elif typ == "gauge":
            fn = gauges.get(name)
            if fn is not None:
                try:
                    lines.append(f"{name} {fn():g}")
                except Exception:
                    lines.append(f"{name} -1")
    return "\n".join(lines) + "\n"
