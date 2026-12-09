"""Multi-table SQLite store and seed data for Jan Sahayak."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterator


def get_db_path() -> str:
    """Return the configured SQLite database path."""
    return os.getenv("JAN_SAHAYAK_DB_PATH", "jan_sahayak.db")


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
    """Create all SQLite tables and seed synthetic reference data."""
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS students (
                student_id TEXT PRIMARY KEY,
                masked_id TEXT NOT NULL,
                registry_name TEXT NOT NULL,
                state TEXT NOT NULL,
                district TEXT NOT NULL,
                pin_code TEXT NOT NULL,
                category TEXT NOT NULL,
                annual_income INTEGER NOT NULL,
                academic_verified INTEGER NOT NULL,
                income_cert_valid INTEGER NOT NULL,
                domicile_cert_valid INTEGER NOT NULL,
                institution TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS scholarships (
                scholarship_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                deadline TEXT NOT NULL,
                rules_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS departments (
                department_id TEXT PRIMARY KEY,
                canonical_category TEXT NOT NULL,
                state TEXT NOT NULL,
                district TEXT NOT NULL,
                area_type TEXT NOT NULL,
                pin_prefixes TEXT NOT NULL,
                department_name TEXT NOT NULL,
                helpline TEXT NOT NULL,
                sla_hours INTEGER NOT NULL,
                keywords_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS consents (
                consent_id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_id TEXT NOT NULL,
                tracking_id TEXT,
                feature TEXT NOT NULL,
                scope TEXT NOT NULL,
                status TEXT NOT NULL,
                granted_at TEXT NOT NULL,
                withdrawn_at TEXT
            );

            CREATE TABLE IF NOT EXISTS cases (
                tracking_id TEXT PRIMARY KEY,
                case_type TEXT NOT NULL,
                subject_id TEXT NOT NULL,
                applicant_name TEXT NOT NULL,
                language TEXT NOT NULL DEFAULT 'en',
                channel TEXT NOT NULL DEFAULT 'web',
                operator_id TEXT,
                state TEXT NOT NULL,
                consent_status TEXT NOT NULL,
                decision_reason TEXT NOT NULL,
                details_json TEXT NOT NULL DEFAULT '{}',
                idempotency_key TEXT UNIQUE,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tracking_id TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                actor TEXT NOT NULL,
                from_state TEXT,
                to_state TEXT NOT NULL,
                reason TEXT NOT NULL,
                details_json TEXT NOT NULL DEFAULT '{}'
            );

            CREATE TABLE IF NOT EXISTS watchlists (
                watchlist_id INTEGER PRIMARY KEY AUTOINCREMENT,
                subscriber_id TEXT NOT NULL,
                subscriber_type TEXT NOT NULL,
                target_type TEXT NOT NULL,
                target_id TEXT NOT NULL,
                channel TEXT NOT NULL,
                language TEXT NOT NULL DEFAULT 'en',
                opted_out INTEGER NOT NULL DEFAULT 0,
                last_alert_at TEXT,
                last_alert_tag TEXT,
                created_at TEXT NOT NULL,
                UNIQUE(subscriber_id, target_type, target_id)
            );

            CREATE TABLE IF NOT EXISTS alerts (
                alert_id INTEGER PRIMARY KEY AUTOINCREMENT,
                watchlist_id INTEGER NOT NULL,
                subscriber_id TEXT NOT NULL,
                subscriber_type TEXT NOT NULL,
                channel TEXT NOT NULL,
                alert_tag TEXT NOT NULL,
                message TEXT NOT NULL,
                sent_at TEXT NOT NULL
            );
            """
        )
        _seed_students(conn)
        _seed_scholarships(conn)
        _seed_departments(conn)


def _seed_students(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT COUNT(*) FROM students").fetchone()[0] > 0:
        return
    rows = [
        ("STU-1001", "****1001", "Ramesh Kumar Mohanty", "Odisha", "Cuttack", "753001", "OBC", 120000, 1, 1, 1, "Ravenshaw Junior College, Cuttack"),
        ("STU-1002", "****1002", "Sita D. Panda", "Odisha", "Khordha", "751001", "SC", 180000, 1, 1, 1, "BJB Autonomous College, Bhubaneswar"),
        ("STU-1003", "****1003", "Bikash Nayak", "Odisha", "Puri", "752001", "OBC", 340000, 1, 1, 1, "SCS College, Puri"),
        ("STU-1004", "****1004", "Ananya Behera", "Odisha", "Ganjam", "760001", "GEN-EWS", 145000, 1, 1, 0, "Khallikote Higher Secondary, Berhampur"),
        ("STU-1005", "****1005", "Harihar Majhi", "Odisha", "Kalahandi", "766001", "ST", 95000, 1, 1, 1, "Govt Autonomous College, Bhawanipatna"),
    ]
    conn.executemany(
        """
        INSERT INTO students (
            student_id, masked_id, registry_name, state, district, pin_code,
            category, annual_income, academic_verified, income_cert_valid,
            domicile_cert_valid, institution
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )


def _seed_scholarships(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT COUNT(*) FROM scholarships").fetchone()[0] > 0:
        return
    today = date.today()
    d7 = (today + timedelta(days=7)).isoformat()
    d15 = (today + timedelta(days=15)).isoformat()
    d30 = (today + timedelta(days=30)).isoformat()

    rows = [
        (
            "ODISHA_POST_MATRIC",
            "Odisha Post-Matric Scholarship",
            d15,
            json.dumps({
                "max_income": 250000,
                "allowed_categories": ["OBC", "SC", "ST", "SEBC"],
                "state": "Odisha",
                "required_certs": ["academic", "income", "domicile"],
            }),
        ),
        (
            "ODISHA_MERIT_MEANS",
            "Odisha Merit-cum-Means Scholarship",
            d7,
            json.dumps({
                "max_income": 450000,
                "allowed_categories": ["OBC", "SC", "ST", "GEN-EWS", "GEN"],
                "state": "Odisha",
                "required_certs": ["academic", "income", "domicile"],
            }),
        ),
        (
            "ODISHA_SC_ST_SPECIAL",
            "Odisha SC/ST Special Stipend",
            d30,
            json.dumps({
                "max_income": 200000,
                "allowed_categories": ["SC", "ST"],
                "state": "Odisha",
                "required_certs": ["academic", "income", "domicile"],
            }),
        ),
    ]
    conn.executemany(
        "INSERT INTO scholarships (scholarship_id, name, deadline, rules_json) VALUES (?, ?, ?, ?)",
        rows,
    )


def _seed_departments(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT COUNT(*) FROM departments").fetchone()[0] > 0:
        return
    rows = [
        ("DEPT-KHD-WATCO", "WATER_SUPPLY", "Odisha", "Khordha", "urban", "751001,751002,751003,751012,751014,751024", "WATCO (Water Corporation of Odisha) - Bhubaneswar Urban", "1916", 24, json.dumps(["water", "pipe", "tap", "drinking", "पानी", "नल", "जल", "ପାଣି", "ଜଳ", "ଜଲ", "জল", "পানি", "paani", "pani"])),
        ("DEPT-KHD-RWSS", "WATER_SUPPLY", "Odisha", "Khordha", "rural", "752050,752055,752057", "RWSS (Rural Water Supply & Sanitation) - Khordha Block", "1800-345-7022", 48, json.dumps(["water", "handpump", "tubewell", "borewell", "हैंडपंप", "पानी", "ପାଣି", "ନଳକୂପ", "জল", "নলকূপ", "paani"])),
        ("DEPT-CTC-PHEO", "WATER_SUPPLY", "Odisha", "Cuttack", "urban", "753001,753002,753003,753014", "PHEO / CMC Water Supply - Cuttack Urban", "1800-345-6783", 24, json.dumps(["water", "pipe", "tap", "पानी", "नल", "ପାଣି", "ଜଳ", "জল", "paani"])),
        ("DEPT-KHD-TPCODL", "ELECTRICITY", "Odisha", "Khordha", "all", "*", "TPCODL (Tata Power Central Odisha Distribution)", "1912", 12, json.dumps(["electricity", "power", "transformer", "meter", "wire", "बिजली", "लाइट", "ट्रांसफार्मर", "ବିଜୁଳି", "ବିଦ୍ୟୁତ", "বিদ্যুৎ", "কারেন্ট", "bijli"])),
        ("DEPT-KHD-BMC", "ROAD_SANITATION", "Odisha", "Khordha", "urban", "751", "BMC (Bhubaneswar Municipal Corporation) Sanitation Wing", "1929", 24, json.dumps(["road", "garbage", "drain", "sewage", "cleaning", "सड़क", "कचरा", "नाली", "सफाई", "ରାସ୍ତା", "ଅଳିଆ", "ନାଳ", "রাস্তা", "আবর্জনা"])),
        ("DEPT-ODI-PDS", "RATION_PDS", "Odisha", "DEFAULT", "all", "*", "Food Supplies & Consumer Welfare Department (Mo Sarkar PDS)", "1967", 72, json.dumps(["ration", "pds", "rice", "wheat", "dealer", "card", "राशन", "चावल", "डीलर", "ରାସନ", "ଚାଉଳ", "ଡିଲର", "রেশন", "চাল", "ডিলার"])),
    ]
    conn.executemany(
        """
        INSERT INTO departments (
            department_id, canonical_category, state, district, area_type,
            pin_prefixes, department_name, helpline, sla_hours, keywords_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )


def get_student(student_id: str) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM students WHERE student_id = ?",
            (student_id.strip().upper(),),
        ).fetchone()
    return dict(row) if row else None


def list_students() -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM students ORDER BY student_id ASC").fetchall()
    return [dict(r) for r in rows]


def list_scholarships() -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM scholarships ORDER BY deadline ASC").fetchall()
    result = []
    for r in rows:
        item = dict(r)
        item["rules"] = json.loads(item.pop("rules_json"))
        result.append(item)
    return result


def get_scholarship(scholarship_id: str) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM scholarships WHERE scholarship_id = ?",
            (scholarship_id.strip().upper(),),
        ).fetchone()
    if not row:
        return None
    item = dict(row)
    item["rules"] = json.loads(item.pop("rules_json"))
    return item


def list_departments() -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM departments ORDER BY department_id ASC").fetchall()
    result = []
    for r in rows:
        item = dict(r)
        item["keywords"] = json.loads(item.pop("keywords_json"))
        result.append(item)
    return result


def record_consent(*, subject_id: str, tracking_id: str | None, feature: str, scope: str) -> None:
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO consents (subject_id, tracking_id, feature, scope, status, granted_at)
            VALUES (?, ?, ?, ?, 'GRANTED', ?)
            """,
            (subject_id, tracking_id, feature, scope, utc_now_iso()),
        )


def withdraw_consent_record(tracking_id: str) -> None:
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE consents
            SET status = 'WITHDRAWN', withdrawn_at = ?
            WHERE tracking_id = ? AND status = 'GRANTED'
            """,
            (utc_now_iso(), tracking_id.upper()),
        )


def _row_to_case(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    item = dict(row)
    item["details"] = json.loads(item.pop("details_json", "{}") or "{}")
    return item


def get_case(tracking_id: str) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM cases WHERE tracking_id = ?",
            (tracking_id.strip().upper(),),
        ).fetchone()
    return _row_to_case(row)


def get_case_by_idempotency_key(idempotency_key: str) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM cases WHERE idempotency_key = ?",
            (idempotency_key,),
        ).fetchone()
    return _row_to_case(row)


def create_case(case_data: dict[str, Any]) -> dict[str, Any]:
    now = utc_now_iso()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO cases (
                tracking_id, case_type, subject_id, applicant_name, language,
                channel, operator_id, state, consent_status, decision_reason,
                details_json, idempotency_key, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                case_data["tracking_id"],
                case_data["case_type"],
                case_data["subject_id"],
                case_data["applicant_name"],
                case_data.get("language", "en"),
                case_data.get("channel", "web"),
                case_data.get("operator_id"),
                case_data["state"],
                case_data["consent_status"],
                case_data["decision_reason"],
                json.dumps(case_data.get("details", {})),
                case_data.get("idempotency_key"),
                now,
                now,
            ),
        )
    stored = get_case(case_data["tracking_id"])
    assert stored is not None
    return stored


def update_case(
    tracking_id: str,
    *,
    state: str,
    decision_reason: str,
    details: dict[str, Any] | None = None,
    consent_status: str | None = None,
) -> dict[str, Any]:
    existing = get_case(tracking_id)
    if existing is None:
        raise KeyError(f"Case {tracking_id} not found")
    new_details = details if details is not None else existing["details"]
    new_consent = consent_status if consent_status is not None else existing["consent_status"]
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE cases
            SET state = ?, decision_reason = ?, details_json = ?, consent_status = ?, updated_at = ?
            WHERE tracking_id = ?
            """,
            (
                state,
                decision_reason,
                json.dumps(new_details),
                new_consent,
                utc_now_iso(),
                tracking_id.strip().upper(),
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
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO audit_logs (
                tracking_id, timestamp, actor, from_state, to_state, reason, details_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tracking_id.strip().upper(),
                utc_now_iso(),
                actor,
                from_state,
                to_state,
                reason,
                json.dumps(details or {}),
            ),
        )


def get_audit_logs(tracking_id: str) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM audit_logs WHERE tracking_id = ? ORDER BY id ASC",
            (tracking_id.strip().upper(),),
        ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["details"] = json.loads(item.pop("details_json", "{}") or "{}")
        result.append(item)
    return result


def list_review_queue() -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM cases WHERE state = 'HUMAN_REVIEW' ORDER BY updated_at DESC"
        ).fetchall()
    return [c for c in (_row_to_case(r) for r in rows) if c is not None]


def upsert_watchlist(
    *,
    subscriber_id: str,
    subscriber_type: str,
    target_type: str,
    target_id: str,
    channel: str,
    language: str,
) -> dict[str, Any]:
    now = utc_now_iso()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO watchlists (
                subscriber_id, subscriber_type, target_type, target_id,
                channel, language, opted_out, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, 0, ?)
            ON CONFLICT(subscriber_id, target_type, target_id)
            DO UPDATE SET channel = excluded.channel, language = excluded.language, opted_out = 0
            """,
            (
                subscriber_id.strip().upper(),
                subscriber_type,
                target_type,
                target_id.strip().upper(),
                channel,
                language,
                now,
            ),
        )
        row = conn.execute(
            """
            SELECT * FROM watchlists
            WHERE subscriber_id = ? AND target_type = ? AND target_id = ?
            """,
            (subscriber_id.strip().upper(), target_type, target_id.strip().upper()),
        ).fetchone()
    assert row is not None
    return dict(row)


def opt_out_watchlist(watchlist_id: int) -> dict[str, Any] | None:
    with get_connection() as conn:
        conn.execute(
            "UPDATE watchlists SET opted_out = 1 WHERE watchlist_id = ?",
            (watchlist_id,),
        )
        row = conn.execute(
            "SELECT * FROM watchlists WHERE watchlist_id = ?",
            (watchlist_id,),
        ).fetchone()
    return dict(row) if row else None


def list_watchlists(active_only: bool = False) -> list[dict[str, Any]]:
    query = "SELECT * FROM watchlists"
    if active_only:
        query += " WHERE opted_out = 0"
    query += " ORDER BY watchlist_id DESC"
    with get_connection() as conn:
        rows = conn.execute(query).fetchall()
    return [dict(r) for r in rows]


def mark_watchlist_alerted(watchlist_id: int, alert_tag: str) -> None:
    with get_connection() as conn:
        conn.execute(
            "UPDATE watchlists SET last_alert_at = ?, last_alert_tag = ? WHERE watchlist_id = ?",
            (utc_now_iso(), alert_tag, watchlist_id),
        )


def create_alert_log(
    *,
    watchlist_id: int,
    subscriber_id: str,
    subscriber_type: str,
    channel: str,
    alert_tag: str,
    message: str,
) -> dict[str, Any]:
    now = utc_now_iso()
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO alerts (
                watchlist_id, subscriber_id, subscriber_type, channel, alert_tag, message, sent_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (watchlist_id, subscriber_id, subscriber_type, channel, alert_tag, message, now),
        )
        row = conn.execute("SELECT * FROM alerts WHERE alert_id = ?", (cur.lastrowid,)).fetchone()
    assert row is not None
    return dict(row)


def list_alerts(subscriber_id: str | None = None) -> list[dict[str, Any]]:
    with get_connection() as conn:
        if subscriber_id:
            rows = conn.execute(
                "SELECT * FROM alerts WHERE subscriber_id = ? ORDER BY alert_id DESC",
                (subscriber_id.strip().upper(),),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM alerts ORDER BY alert_id DESC LIMIT 30").fetchall()
    return [dict(r) for r in rows]
