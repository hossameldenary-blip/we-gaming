"""Idempotent desktop operation queue for the WE Gaming cloud application."""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from datetime import datetime
from pathlib import Path


def ensure_schema(db) -> None:
    db._conn.execute(
        """CREATE TABLE IF NOT EXISTS cloud_outbox (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            operation_id TEXT NOT NULL UNIQUE,
            operation_type TEXT NOT NULL,
            branch_id TEXT NOT NULL DEFAULT '',
            payload TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            attempt_count INTEGER NOT NULL DEFAULT 0,
            last_error TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            sent_at TEXT
        )"""
    )
    db._conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_cloud_outbox_status ON cloud_outbox(status, created_at)"
    )
    db._conn.commit()


def enqueue(db, operation_type: str, payload: dict, branch_id: str = "") -> str:
    ensure_schema(db)
    operation_id = str(uuid.uuid4())
    db._conn.execute(
        """INSERT INTO cloud_outbox(
            operation_id, operation_type, branch_id, payload, status,
            attempt_count, last_error, created_at, sent_at
        ) VALUES(?, ?, ?, ?, 'pending', 0, '', ?, NULL)""",
        (
            operation_id,
            str(operation_type),
            str(branch_id),
            json.dumps(payload, ensure_ascii=False, sort_keys=True),
            datetime.now().isoformat(timespec="seconds"),
        ),
    )
    db._conn.commit()
    return operation_id


def pending(db, limit: int = 50) -> list[dict]:
    ensure_schema(db)
    rows = db._conn.execute(
        "SELECT * FROM cloud_outbox WHERE status='pending' "
        "ORDER BY id LIMIT ?",
        (int(limit),),
    ).fetchall()
    return [dict(row) for row in rows]


def mark_failed(db, operation_id: str, error: str) -> None:
    db._conn.execute(
        "UPDATE cloud_outbox SET attempt_count=attempt_count+1, "
        "last_error=? WHERE operation_id=?",
        (str(error)[:500], str(operation_id)),
    )
    db._conn.commit()


def mark_sent(db, operation_id: str) -> None:
    db._conn.execute(
        "UPDATE cloud_outbox SET status='sent', sent_at=? WHERE operation_id=?",
        (datetime.now().isoformat(timespec="seconds"), str(operation_id)),
    )
    db._conn.commit()


def counts(db) -> dict[str, int]:
    ensure_schema(db)
    row = db._conn.execute(
        "SELECT "
        "sum(status='pending') pending, "
        "sum(status='sent') sent, "
        "sum(status='failed') failed "
        "FROM cloud_outbox"
    ).fetchone()
    return {
        "pending": int(row[0] or 0),
        "sent": int(row[1] or 0),
        "failed": int(row[2] or 0),
    }
