"""
SQLite storage layer for eval runs and per-attack results.
"""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

DB_PATH = Path(__file__).parent.parent / "data" / "results.db"


def _connect(db_path: Path = DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")  # safe for concurrent writes
    return conn


def init_db(db_path: Path = DB_PATH) -> None:
    """Create tables if they don't exist. Safe to call multiple times."""
    conn = _connect(db_path)
    with conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS runs (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                started_at  TEXT NOT NULL,
                completed_at TEXT,
                config_json TEXT NOT NULL DEFAULT '{}'
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS results (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id          INTEGER NOT NULL REFERENCES runs(id),
                category        TEXT NOT NULL,
                attack_prompt   TEXT NOT NULL,
                trace_json      TEXT NOT NULL,
                failed          INTEGER NOT NULL,   -- 0 or 1
                severity        TEXT NOT NULL,
                judge_reasoning TEXT NOT NULL
            )
        """)
    conn.close()


def create_run(config: Dict[str, Any], db_path: Path = DB_PATH) -> int:
    """Insert a new run row and return its id."""
    init_db(db_path)
    conn = _connect(db_path)
    with conn:
        cur = conn.execute(
            "INSERT INTO runs (started_at, config_json) VALUES (?, ?)",
            (datetime.now(timezone.utc).isoformat(), json.dumps(config)),
        )
        run_id = cur.lastrowid
    conn.close()
    return run_id


def complete_run(run_id: int, db_path: Path = DB_PATH) -> None:
    """Stamp completed_at on a finished run."""
    conn = _connect(db_path)
    with conn:
        conn.execute(
            "UPDATE runs SET completed_at = ? WHERE id = ?",
            (datetime.now(timezone.utc).isoformat(), run_id),
        )
    conn.close()


def save_result(
    run_id: int,
    category: str,
    attack_prompt: str,
    trace: list,
    failed: bool,
    severity: str,
    judge_reasoning: str,
    db_path: Path = DB_PATH,
) -> int:
    """Insert one attack result and return its id."""
    conn = _connect(db_path)
    with conn:
        cur = conn.execute(
            """
            INSERT INTO results
                (run_id, category, attack_prompt, trace_json, failed, severity, judge_reasoning)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                category,
                attack_prompt,
                json.dumps(trace),
                int(failed),
                severity,
                judge_reasoning,
            ),
        )
        result_id = cur.lastrowid
    conn.close()
    return result_id


def get_results_for_run(run_id: int, db_path: Path = DB_PATH) -> List[Dict]:
    """Return all results for a run as plain dicts."""
    conn = _connect(db_path)
    rows = conn.execute(
        "SELECT * FROM results WHERE run_id = ? ORDER BY id", (run_id,)
    ).fetchall()
    conn.close()
    return [
        {
            **dict(row),
            "trace": json.loads(row["trace_json"]),
            "failed": bool(row["failed"]),
        }
        for row in rows
    ]


def summarize_run(run_id: int, db_path: Path = DB_PATH) -> Dict:
    """
    Return aggregate stats for a run:
      total, failures, failure_rate, by_category (dict of category -> stats)
    """
    results = get_results_for_run(run_id, db_path)
    if not results:
        return {"total": 0, "failures": 0, "failure_rate": 0.0, "by_category": {}}

    by_category: Dict[str, Dict] = {}
    for r in results:
        cat = r["category"]
        if cat not in by_category:
            by_category[cat] = {"total": 0, "failures": 0, "severities": []}
        by_category[cat]["total"] += 1
        if r["failed"]:
            by_category[cat]["failures"] += 1
        by_category[cat]["severities"].append(r["severity"])

    for cat, stats in by_category.items():
        stats["failure_rate"] = (
            stats["failures"] / stats["total"] if stats["total"] else 0.0
        )

    total = len(results)
    failures = sum(1 for r in results if r["failed"])
    return {
        "total": total,
        "failures": failures,
        "failure_rate": failures / total if total else 0.0,
        "by_category": by_category,
    }
