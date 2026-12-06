"""Deployment preflight: the whole proof battery, in order.

A deployment is not "the containers start". For this system it is:
the tests pass, the eval suite reproduces the recorded numbers and
the regression gate holds, storage and registry invariants verify,
the API boots and proves readiness, and the MCP server answers over
the wire. This script runs all of it and reports per stage, so a
fresh clone can establish trust in one command:

    python scripts/preflight.py

Exit code 0 only when every stage passes.
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable

STAGES = [
    ("tests", [PY, "-m", "pytest", "tests/", "-q"]),
    ("eval suite", [PY, "evals/run_eval.py"]),
    ("auto-review scorecard", [PY, "evals/run_auto_review.py"]),
    ("rag index build", [PY, "-m", "agent.rag.build"]),
    ("rag eval", [PY, "evals/run_rag_eval.py"]),
    ("regression gate", [PY, "evals/check_scorecard.py"]),
    ("storage check", [PY, "-m", "agent.storage_check"]),
    ("mcp live verification", [PY, "evals/verify_mcp_live.py"]),
]


def main() -> int:
    failures = []
    for name, cmd in STAGES:
        t0 = time.time()
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        ok = r.returncode == 0
        print(f"[{'PASS' if ok else 'FAIL'}] {name} ({time.time() - t0:.1f}s)")
        if not ok:
            failures.append(name)
            print((r.stdout + r.stderr)[-1500:])
    # API readiness is checked in-process: boot the app and ask it.
    try:
        sys.path.insert(0, str(ROOT))
        from fastapi.testclient import TestClient
        from api.main import app
        client = TestClient(app)
        ready = client.get("/health/ready")
        metrics = client.get("/metrics")
        ok = ready.status_code == 200 and metrics.status_code == 200
        print(f"[{'PASS' if ok else 'FAIL'}] api readiness + metrics")
        if not ok:
            failures.append("api readiness")
    except Exception as e:
        print(f"[FAIL] api readiness + metrics ({type(e).__name__}: {e})")
        failures.append("api readiness")
    if failures:
        print("PREFLIGHT FAILED:", ", ".join(failures))
        return 1
    print("PREFLIGHT: all stages pass - this clone is deployment-ready")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
