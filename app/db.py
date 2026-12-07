"""SQLite persistence and append-only audit log for HaqSetu."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator


def get_db_path() -> str:
    """Return the configured SQLite database path."""
    return os.getenv("HAQSETU_DB_PATH", "haqsetu.db")


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection with row factory enabled."""
    conn = sqlite3.connect(get_db_path())
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    """Create database tables if they do not already exist."""
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS cases (
                tracking_id TEXT PRIMARY KEY,
                applicant_id TEXT NOT NULL,
                applicant_name TEXT NOT NULL,
                scheme_id TEXT NOT NULL,
                language TEXT NOT NULL DEFAULT 'en',
                channel TEXT NOT NULL DEFAULT 'web',
                operator_id TEXT,
                state TEXT NOT NULL,
                consent_status TEXT NOT NULL,
                consent_scope TEXT NOT NULL,
                summary_json TEXT NOT NULL DEFAULT '{}',
                decision_reason TEXT NOT NULL DEFAULT '',
                idempotency_key TEXT UNIQUE,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tracking_id TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                actor TEXT NOT NULL,
                from_state TEXT,
                to_state TEXT NOT NULL,
                reason TEXT NOT NULL,
                details_json TEXT NOT NULL DEFAULT '{}'
            )
            """
        )


def _row_to_case(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    data = dict(row)
    data["summary"] = json.loads(data.pop("summary_json", "{}") or "{}")
    return data


def get_case(tracking_id: str) -> dict[str, Any] | None:
    """Fetch a single case by tracking ID."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM cases WHERE tracking_id = ?",
            (tracking_id.upper(),),
        ).fetchone()
    return _row_to_case(row)


def get_case_by_idempotency_key(idempotency_key: str) -> dict[str, Any] | None:
    """Fetch an existing case matching an idempotency key."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM cases WHERE idempotency_key = ?",
            (idempotency_key,),
        ).fetchone()
    return _row_to_case(row)


def create_case(case_data: dict[str, Any]) -> dict[str, Any]:
    """Insert a new case row and return the stored record."""
    now = utc_now_iso()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO cases (
                tracking_id, applicant_id, applicant_name, scheme_id, language,
                channel, operator_id, state, consent_status, consent_scope,
                summary_json, decision_reason, idempotency_key, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                case_data["tracking_id"],
                case_data["applicant_id"],
                case_data["applicant_name"],
                case_data["scheme_id"],
                case_data.get("language", "en"),
                case_data.get("channel", "web"),
                case_data.get("operator_id"),
                case_data["state"],
                case_data["consent_status"],
                case_data["consent_scope"],
                json.dumps(case_data.get("summary", {})),
                case_data.get("decision_reason", ""),
                case_data.get("idempotency_key"),
                now,
                now,
            ),
        )
    stored = get_case(case_data["tracking_id"])
    assert stored is not None
    return stored


def update_case_state(
    tracking_id: str,
    *,
    state: str,
    decision_reason: str,
    summary: dict[str, Any] | None = None,
    consent_status: str | None = None,
) -> dict[str, Any]:
    """Update case state, reason, and optional summary/consent status."""
    existing = get_case(tracking_id)
    if existing is None:
        raise KeyError(f"Case {tracking_id} not found")

    new_summary = summary if summary is not None else existing["summary"]
    new_consent = consent_status if consent_status is not None else existing["consent_status"]

    with get_connection() as conn:
        conn.execute(
            """
            UPDATE cases
            SET state = ?, decision_reason = ?, summary_json = ?, consent_status = ?, updated_at = ?
            WHERE tracking_id = ?
            """,
            (
                state,
                decision_reason,
                json.dumps(new_summary),
                new_consent,
                utc_now_iso(),
                tracking_id.upper(),
            ),
        )
    updated = get_case(tracking_id)
    assert updated is not None
    return updated


def append_audit_log(
    *,
    tracking_id: str,
    actor: str,
    from_state: str | None,
    to_state: str,
    reason: str,
    details: dict[str, Any] | None = None,
) -> None:
    """Append an immutable audit event for a case transition."""
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO audit_logs (
                tracking_id, timestamp, actor, from_state, to_state, reason, details_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tracking_id.upper(),
                utc_now_iso(),
                actor,
                from_state,
                to_state,
                reason,
                json.dumps(details or {}),
            ),
        )


def get_audit_logs(tracking_id: str) -> list[dict[str, Any]]:
    """Return ordered audit events for a tracking ID."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM audit_logs WHERE tracking_id = ? ORDER BY id ASC",
            (tracking_id.upper(),),
        ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["details"] = json.loads(item.pop("details_json", "{}") or "{}")
        result.append(item)
    return result


def list_review_queue() -> list[dict[str, Any]]:
    """Return all cases awaiting human-in-the-loop review."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM cases WHERE state = 'HUMAN_REVIEW' ORDER BY updated_at DESC"
        ).fetchall()
    return [c for c in (_row_to_case(r) for r in rows) if c is not None]


def list_recent_cases(limit: int = 15) -> list[dict[str, Any]]:
    """Return most recent cases for operator/demo visibility."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM cases ORDER BY updated_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [c for c in (_row_to_case(r) for r in rows) if c is not None]
