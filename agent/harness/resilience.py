"""Stability patterns for the model call (Section 6, after Nygard's
Release It! and ACM Queue's fault-tolerant agents mapping).

The harness's model driver is an integration point, and the worst
failure at an integration point is not the error but the hang: an
unbounded wait converts a sick dependency into a stuck run. This
wrapper gives any chat callable three things:

- DEADLINE: each call runs under a hard time budget; exceeding it
  is a failure, not a wait.
- CIRCUIT BREAKER: after N consecutive failures the breaker opens
  and calls fail fast for a cooldown, instead of burning quota in
  a retry loop against a dead or rate-limited endpoint (the exact
  failure the semantic-extraction runner lived through: retries
  with no breaker, hammering a 429 for hours).
- RESET ON SUCCESS: one good call closes the breaker again.

Bulkhead note: narration (this harness) and semantic extraction run
as separate processes with separate callers, so neither can starve
the other's budget - the bulkhead is the process boundary, stated
here so nobody "simplifies" them into one caller later.
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from typing import Callable, List, Dict, Any


class DeadlineExceeded(Exception):
    """The model call exceeded its time budget."""


class CircuitOpen(Exception):
    """The breaker is open: fail fast until the cooldown passes."""


class ResilientCaller:
    def __init__(self, chat: Callable[[List[Dict[str, Any]]], Dict[str, Any]], *,
                 deadline_s: float = 120.0, breaker_threshold: int = 3,
                 cooldown_s: float = 60.0, clock=time.monotonic):
        self._chat = chat
        self.deadline_s = deadline_s
        self.breaker_threshold = breaker_threshold
        self.cooldown_s = cooldown_s
        self._clock = clock
        self._failures = 0
        self._open_until: float | None = None
        self.stats = {"calls": 0, "failures": 0, "deadline_exceeded": 0,
                      "breaker_rejections": 0}

    @property
    def breaker_open(self) -> bool:
        return self._open_until is not None and self._clock() < self._open_until

    def __call__(self, messages: List[Dict[str, Any]]) -> Dict[str, Any]:
        if self.breaker_open:
            self.stats["breaker_rejections"] += 1
            raise CircuitOpen(
                f"circuit open after {self._failures} consecutive failures; "
                f"cooldown {self.cooldown_s:.0f}s")
        self.stats["calls"] += 1
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                result = pool.submit(self._chat, messages).result(timeout=self.deadline_s)
        except FutureTimeout as e:
            self.stats["deadline_exceeded"] += 1
            self._record_failure()
            raise DeadlineExceeded(f"model call exceeded {self.deadline_s:.0f}s deadline") from e
        except Exception:
            self._record_failure()
            raise
        self._failures = 0
        self._open_until = None
        return result

    def _record_failure(self) -> None:
        self.stats["failures"] += 1
        self._failures += 1
        if self._failures >= self.breaker_threshold:
            self._open_until = self._clock() + self.cooldown_s
