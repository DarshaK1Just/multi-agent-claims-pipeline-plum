"""Tiny SQLite persistence for claims + their full DecisionTrace.

The trace is stored verbatim as JSON — it is the audit record. Claims history is
also retained so fraud detection can look across previously-submitted claims.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from claims.config import get_settings
from claims.models import DecisionTrace

_LOCK = threading.Lock()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS claims (
    claim_id        TEXT PRIMARY KEY,
    member_id       TEXT,
    category        TEXT,
    treatment_date  TEXT,
    decision        TEXT,
    approved_amount REAL,
    confidence      REAL,
    stopped_early   INTEGER,
    created_at      TEXT,
    submission_json TEXT,
    trace_json      TEXT
);
"""


def _db_path() -> Path:
    return Path(get_settings().app_db_path)


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(_db_path(), check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def init_db() -> None:
    with _LOCK, _conn() as c:
        c.executescript(_SCHEMA)


# Ensure the table exists as soon as the module is imported, so the store works
# regardless of entry point (FastAPI startup, Streamlit, direct import, tests).
init_db()


def save_claim(submission_json: dict, trace: DecisionTrace) -> None:
    d = trace.decision
    with _LOCK, _conn() as c:
        c.execute(
            """INSERT OR REPLACE INTO claims
               (claim_id, member_id, category, treatment_date, decision, approved_amount,
                confidence, stopped_early, created_at, submission_json, trace_json)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                trace.claim_id, trace.member_id, trace.claim_category,
                submission_json.get("treatment_date"),
                (d.decision.value if d and d.decision else None),
                (d.approved_amount if d else None),
                (d.confidence_score if d else None),
                1 if trace.stopped_early else 0,
                datetime.now(timezone.utc).isoformat(),
                json.dumps(submission_json), trace.model_dump_json(),
            ),
        )


def list_claims(limit: int = 100) -> list[dict]:
    with _LOCK, _conn() as c:
        rows = c.execute(
            "SELECT claim_id, member_id, category, decision, approved_amount, confidence, "
            "stopped_early, created_at FROM claims ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_trace(claim_id: str) -> dict | None:
    with _LOCK, _conn() as c:
        row = c.execute("SELECT trace_json FROM claims WHERE claim_id = ?", (claim_id,)).fetchone()
    return json.loads(row["trace_json"]) if row else None
