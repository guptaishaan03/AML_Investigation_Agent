"""Storage verification for the two SQLite stores (audit log + review queue).

Run:  python -m agent.storage_check
Checks, per database: file presence, journal mode, PRAGMA integrity_check,
foreign-key check, and row counts. Exit code 0 only if every present store
reports integrity ok. A missing store is reported, not treated as corruption
(a fresh deployment creates them on first write).
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path
from typing import Any, Dict

BASE_DIR = Path(__file__).resolve().parents[1]

STORES = {
    "audit_log": BASE_DIR / "agent" / "eval_results" / "investigation_runs.db",
    "review_queue": BASE_DIR / "agent" / "eval_results" / "review_queue.db",
    "bench_review_queue": BASE_DIR / "evals" / "results" / "review_queue.db",
}


def check_store(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {"path": str(path), "present": False}
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        fk = conn.execute("PRAGMA foreign_key_check").fetchall()
        journal = conn.execute("PRAGMA journal_mode").fetchone()[0]
        tables = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        counts = {}
        for t in tables:
            if not t.startswith("sqlite_"):
                counts[t] = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        return {"path": str(path), "present": True, "integrity": integrity,
                "foreign_key_violations": len(fk), "journal_mode": journal,
                "tables": counts}
    finally:
        conn.close()


def main() -> int:
    ok = True
    for name, path in STORES.items():
        r = check_store(path)
        if not r["present"]:
            print(f"{name:20s} absent (created on first write)")
            continue
        status = "OK" if r["integrity"] == "ok" and r["foreign_key_violations"] == 0 else "PROBLEM"
        if status != "OK":
            ok = False
        print(f"{name:20s} {status}  journal={r['journal_mode']}  tables={r['tables']}  "
              f"integrity={r['integrity']}  fk_violations={r['foreign_key_violations']}")
    # The audit log additionally proves its history is untampered
    # (hash chain, Section 5) whenever the file exists.
    from agent.audit.audit_log import DEFAULT_DB, verify_chain
    if DEFAULT_DB.exists():
        chain = verify_chain()
        print(f"{'audit chain':20s} {'OK' if chain['ok'] else 'PROBLEM'}  "
              f"chained={chain['checked']}  legacy={chain['legacy_rows']}"
              + ("" if chain["ok"] else f"  first_bad={chain['first_bad_run_id']} {chain['reason']}"))
        ok = ok and chain["ok"]
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
