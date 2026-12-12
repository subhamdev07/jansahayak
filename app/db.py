"""Multi-table database layer supporting Supabase PostgreSQL and local SQLite."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from dotenv import load_dotenv

from app import security

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

try:
    import psycopg2
    import psycopg2.extras
    import psycopg2.pool
except ImportError:
    psycopg2 = None

_PG_POOL: Any = None
_PG_FALLBACK_TO_SQLITE = False
_INITIALIZED_TARGET: str | None = None


def _use_postgres() -> bool:
    if _PG_FALLBACK_TO_SQLITE:
        return False
    if os.getenv("JAN_SAHAYAK_FORCE_SQLITE") == "1":
        return False
    if "JAN_SAHAYAK_DB_PATH" in os.environ and os.environ["JAN_SAHAYAK_DB_PATH"] != "jan_sahayak.db":
        return False
    return bool(os.getenv("SUPABASE_DB_URL") and psycopg2 is not None)


def _current_target_key() -> str:
    return f"pg:{os.environ['SUPABASE_DB_URL']}" if _use_postgres() else f"sqlite:{get_db_path()}"


def _get_pg_pool() -> Any:
    global _PG_POOL
    if _PG_POOL is None:
        _PG_POOL = psycopg2.pool.ThreadedConnectionPool(
            1, 6, dsn=os.environ["SUPABASE_DB_URL"], connect_timeout=10
        )
    return _PG_POOL


def _is_readonly_serverless() -> bool:
    return bool(
        os.getenv("VERCEL")
        or os.getenv("VERCEL_ENV")
        or os.getenv("AWS_LAMBDA_FUNCTION_NAME")
        or not os.access(".", os.W_OK)
    )


def get_db_path() -> str:
    env_path = (os.getenv("JAN_SAHAYAK_DB_PATH") or "").strip()
    if _is_readonly_serverless():
        if env_path.startswith("/tmp/"):
            return env_path
        return "/tmp/jan_sahayak.db"
    return env_path or "jan_sahayak.db"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class _DBSession:
    """Thin compatibility wrapper unifying SQLite and PostgreSQL queries."""

    def __init__(self, conn: Any, is_pg: bool) -> None:
        self.conn = conn
        self.is_pg = is_pg

    def _sql(self, query: str) -> str:
        return query.replace("?", "%s") if self.is_pg else query

    def execute(self, query: str, params: tuple[Any, ...] = ()) -> Any:
        sql = self._sql(query)
        if self.is_pg:
            cur = self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
            cur.execute(sql, params)
            return cur
        return self.conn.execute(sql, params)

    def executemany(self, query: str, seq: list[tuple[Any, ...]]) -> None:
        sql = self._sql(query)
        if self.is_pg:
            cur = self.conn.cursor()
            cur.executemany(sql, seq)
            return
        self.conn.executemany(sql, seq)


@contextmanager
def get_connection() -> Iterator[_DBSession]:
    global _PG_FALLBACK_TO_SQLITE
    if _use_postgres():
        try:
            pool = _get_pg_pool()
            conn = pool.getconn()
        except Exception:
            _PG_FALLBACK_TO_SQLITE = True
            conn = None
        if conn is not None:
            try:
                if conn.closed:
                    pool.putconn(conn, close=True)
                    conn = pool.getconn()
                yield _DBSession(conn, is_pg=True)
                conn.commit()
            except Exception:
                if not conn.closed:
                    conn.rollback()
                raise
            finally:
                pool.putconn(conn)
            return
    db_path = get_db_path()
    try:
        conn = sqlite3.connect(db_path)
    except sqlite3.OperationalError:
        if db_path != "/tmp/jan_sahayak.db":
            conn = sqlite3.connect("/tmp/jan_sahayak.db")
        else:
            raise
    conn.row_factory = sqlite3.Row
    try:
        yield _DBSession(conn, is_pg=False)
        conn.commit()
    finally:
        conn.close()


def init_db(force: bool = False) -> None:
    global _INITIALIZED_TARGET
    target_key = _current_target_key()
    if not force and _INITIALIZED_TARGET == target_key:
        return
    with get_connection() as db:
        auto_pk = "SERIAL PRIMARY KEY" if db.is_pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
        statements = [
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
                exam_score INTEGER NOT NULL DEFAULT 75,
                highest_education TEXT NOT NULL DEFAULT '12th',
                birth_cert_code TEXT NOT NULL DEFAULT '',
                caste_cert_code TEXT NOT NULL DEFAULT '',
                edu_10_code TEXT NOT NULL DEFAULT '',
                edu_12_code TEXT NOT NULL DEFAULT '',
                academic_verified INTEGER NOT NULL,
                income_cert_valid INTEGER NOT NULL,
                domicile_cert_valid INTEGER NOT NULL,
                institution TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS student_accounts (
                unique_id TEXT PRIMARY KEY,
                student_id TEXT NOT NULL,
                parent_id TEXT NOT NULL DEFAULT '',
                full_name TEXT NOT NULL,
                aadhaar_hash TEXT UNIQUE NOT NULL,
                aadhaar_masked TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS parents (
                parent_id TEXT PRIMARY KEY,
                student_id TEXT NOT NULL,
                parent_name TEXT NOT NULL,
                relation TEXT NOT NULL,
                aadhaar_masked TEXT NOT NULL,
                occupation TEXT NOT NULL,
                district TEXT NOT NULL,
                state TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS scholarships (
                scholarship_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                scheme_type TEXT NOT NULL,
                description TEXT NOT NULL,
                deadline TEXT NOT NULL,
                rules_json TEXT NOT NULL
            )
            """,
            """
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
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS consents (
                consent_id {auto_pk},
                subject_id TEXT NOT NULL,
                tracking_id TEXT,
                feature TEXT NOT NULL,
                scope TEXT NOT NULL,
                status TEXT NOT NULL,
                granted_at TEXT NOT NULL,
                withdrawn_at TEXT
            )
            """,
            """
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
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS audit_logs (
                id {auto_pk},
                tracking_id TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                actor TEXT NOT NULL,
                from_state TEXT,
                to_state TEXT NOT NULL,
                reason TEXT NOT NULL,
                details_json TEXT NOT NULL DEFAULT '{{}}'
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS watchlists (
                watchlist_id {auto_pk},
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
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS alerts (
                alert_id {auto_pk},
                watchlist_id INTEGER NOT NULL,
                subscriber_id TEXT NOT NULL,
                subscriber_type TEXT NOT NULL,
                channel TEXT NOT NULL,
                alert_tag TEXT NOT NULL,
                message TEXT NOT NULL,
                sent_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS birth_certificates (
                cert_code TEXT PRIMARY KEY,
                person_name TEXT NOT NULL,
                dob TEXT NOT NULL,
                father_name TEXT NOT NULL DEFAULT '',
                mother_name TEXT NOT NULL DEFAULT '',
                birth_place TEXT NOT NULL DEFAULT '',
                address TEXT NOT NULL DEFAULT '',
                district TEXT NOT NULL,
                hospital_name TEXT NOT NULL DEFAULT '',
                state TEXT NOT NULL,
                issued_by TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS class10_certificates (
                cert_code TEXT PRIMARY KEY,
                roll_number TEXT NOT NULL DEFAULT '',
                person_name TEXT NOT NULL,
                board_name TEXT NOT NULL,
                passing_year INTEGER NOT NULL,
                percentage INTEGER NOT NULL,
                school_name TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS class12_certificates (
                cert_code TEXT PRIMARY KEY,
                roll_number TEXT NOT NULL DEFAULT '',
                person_name TEXT NOT NULL,
                board_name TEXT NOT NULL,
                passing_year INTEGER NOT NULL,
                percentage INTEGER NOT NULL,
                stream TEXT NOT NULL,
                college_name TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS caste_certificates (
                cert_code TEXT PRIMARY KEY,
                person_name TEXT NOT NULL,
                category TEXT NOT NULL,
                district TEXT NOT NULL,
                state TEXT NOT NULL,
                issuing_authority TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS income_certificates (
                cert_code TEXT PRIMARY KEY,
                parent_id TEXT NOT NULL DEFAULT '',
                parent_name TEXT NOT NULL,
                annual_income INTEGER NOT NULL,
                district TEXT NOT NULL,
                state TEXT NOT NULL,
                valid_until TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS officers (
                officer_id TEXT PRIMARY KEY,
                full_name TEXT NOT NULL,
                department TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
        ]
        for stmt in statements:
            db.execute(stmt)

        _seed_students(db)
        _seed_parents(db)
        _seed_student_accounts(db)
        _seed_officers(db)
        _seed_scholarships(db)
        _seed_departments(db)
        _seed_certificates(db)
        _seed_demo_cases_and_alerts(db)
    _INITIALIZED_TARGET = target_key


def _count(db: _DBSession, table: str) -> int:
    row = db.execute(f"SELECT COUNT(*) AS cnt FROM {table}").fetchone()
    return int(row["cnt"] if isinstance(row, dict) or hasattr(row, "keys") else row[0])


def _seed_students(db: _DBSession) -> None:
    if _count(db, "students") > 0:
        return
    rows = [
        ("STU-1001", "****1001", "Ramesh Kumar Mohanty", "Odisha", "Cuttack", "753001", "OBC", 120000, 78, "12th", "BC-OD-2007-1001", "CC-OD-2024-1001", "BSE10-2023-1001", "CHSE12-2025-1001", 1, 1, 1, "Ravenshaw Junior College, Cuttack"),
        ("STU-1002", "****1002", "Sita D. Panda", "Odisha", "Khordha", "751001", "SC", 180000, 82, "12th", "BC-OD-2007-1002", "CC-OD-2024-1002", "BSE10-2023-1002", "CHSE12-2025-1002", 1, 1, 1, "BJB Autonomous College, Bhubaneswar"),
        ("STU-1003", "****1003", "Bikash Nayak", "Odisha", "Puri", "752001", "OBC", 340000, 88, "12th", "BC-OD-2006-1003", "CC-OD-2024-1003", "BSE10-2022-1003", "CHSE12-2024-1003", 1, 1, 1, "SCS College, Puri"),
        ("STU-1004", "****1004", "Ananya Behera", "Odisha", "Ganjam", "760001", "GEN-EWS", 145000, 91, "10th", "BC-OD-2009-1004", "", "BSE10-2025-1004", "", 1, 1, 0, "Khallikote Higher Secondary, Berhampur"),
        ("STU-1005", "****1005", "Harihar Majhi", "Odisha", "Kalahandi", "766001", "ST", 95000, 68, "10th", "BC-OD-2009-1005", "CC-OD-2024-1005", "BSE10-2025-1005", "", 1, 1, 1, "Govt Autonomous College, Bhawanipatna"),
        ("STU-1006", "****1006", "Priya Das", "Odisha", "Balasore", "756001", "GEN", 160000, 92, "12th", "BC-OD-2007-1006", "", "BSE10-2023-1006", "CHSE12-2025-1006", 1, 1, 1, "FM Junior College, Balasore"),
        ("STU-1007", "****1007", "Meera Rani Sahoo", "Odisha", "Cuttack", "753001", "OBC", 250000, 60, "12th", "BC-OD-2007-1007", "CC-OD-2024-1007", "BSE10-2023-1007", "CHSE12-2025-1007", 1, 1, 1, "Christ College, Cuttack"),
        ("STU-1008", "****1008", "Anirban Chatterjee", "West Bengal", "Kolkata", "700001", "GEN-EWS", 210000, 59, "12th", "BC-WB-2007-1008", "", "BSE10-2023-1008", "CHSE12-2025-1008", 1, 1, 1, "Scottish Church Collegiate, Kolkata"),
    ]
    db.executemany(
        """
        INSERT INTO students (
            student_id, masked_id, registry_name, state, district, pin_code,
            category, annual_income, exam_score, highest_education,
            birth_cert_code, caste_cert_code, edu_10_code, edu_12_code,
            academic_verified, income_cert_valid, domicile_cert_valid, institution
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )


def _seed_scholarships(db: _DBSession) -> None:
    if _count(db, "scholarships") > 0:
        return
    today = date.today()
    d7 = (today + timedelta(days=7)).isoformat()
    d12 = (today + timedelta(days=12)).isoformat()
    d15 = (today + timedelta(days=15)).isoformat()
    d21 = (today + timedelta(days=21)).isoformat()
    d28 = (today + timedelta(days=28)).isoformat()
    d30 = (today + timedelta(days=30)).isoformat()

    rows = [
        ("ODISHA_SC_ST_POST_MATRIC", "Odisha SC/ST Post-Matric Scholarship", "SC/ST", "Tuition and hostel maintenance grant for SC/ST students after Class 10.", d30, json.dumps({"max_income": 250000, "allowed_categories": ["SC", "ST"], "min_exam_score": 0, "min_education": "10th", "exam_name": "", "state": "Odisha", "required_docs": ["birth_cert", "caste_cert", "education_10th"]})),
        ("ODISHA_SC_ST_PRE_MATRIC", "Odisha SC/ST Pre-Matric Support", "SC/ST", "School book and uniform grant for SC and ST learners.", d21, json.dumps({"max_income": 200000, "allowed_categories": ["SC", "ST"], "min_exam_score": 0, "min_education": "10th", "exam_name": "", "state": "Odisha", "required_docs": ["birth_cert", "caste_cert"]})),
        ("ODISHA_SC_ST_HIGHER_TECH", "Odisha SC/ST Higher Technical Stipend", "SC/ST", "Degree and technical education assistance for SC/ST students completing Class 12.", d15, json.dumps({"max_income": 300000, "allowed_categories": ["SC", "ST"], "min_exam_score": 50, "min_education": "12th", "exam_name": "", "state": "Odisha", "required_docs": ["birth_cert", "caste_cert", "education_10th", "education_12th"]})),
        ("ODISHA_POST_MATRIC", "Odisha SC/ST/OBC Welfare Scholarship", "SC/ST/OBC", "State welfare grant for SC, ST, OBC, and SEBC students with Class 10 pass.", d15, json.dumps({"max_income": 250000, "allowed_categories": ["SC", "ST", "OBC", "SEBC"], "min_exam_score": 0, "min_education": "10th", "exam_name": "", "state": "Odisha", "required_docs": ["birth_cert", "caste_cert", "education_10th"]})),
        ("ODISHA_OBC_ITI_DIPLOMA", "Odisha SC/ST/OBC ITI & Diploma Grant", "SC/ST/OBC", "Skill and polytechnic stipend for SC, ST, OBC, and SEBC candidates.", d28, json.dumps({"max_income": 250000, "allowed_categories": ["SC", "ST", "OBC", "SEBC"], "min_exam_score": 0, "min_education": "10th", "exam_name": "", "state": "Odisha", "required_docs": ["birth_cert", "caste_cert", "education_10th"]})),
        ("ODISHA_SEBC_GRADUATE", "Odisha SC/ST/OBC Senior Graduate Grant", "SC/ST/OBC", "Higher-secondary and degree support requiring 10th and 12th board verification.", d12, json.dumps({"max_income": 300000, "allowed_categories": ["SC", "ST", "OBC", "SEBC"], "min_exam_score": 50, "min_education": "12th", "exam_name": "", "state": "Odisha", "required_docs": ["birth_cert", "caste_cert", "education_10th", "education_12th"]})),
        ("ODISHA_MERIT_EXAM", "Odisha State Merit Exam Scholarship (Medhabruti)", "Exam-Based", "Competitive state merit award based on Class 12 board exam score (>= 60%).", d21, json.dumps({"max_income": 600000, "allowed_categories": ["SC", "ST", "OBC", "SEBC", "GEN-EWS", "GEN"], "min_exam_score": 60, "min_education": "12th", "exam_name": "Medhabruti / CHSE Class 12 Exam", "state": "Odisha", "required_docs": ["birth_cert", "education_10th", "education_12th"]})),
        ("ODISHA_NMMS_EXAM", "Odisha NMMS Competitive Exam Scholarship", "Exam-Based", "National Means-cum-Merit test award for Class 10 learners scoring >= 55%.", d30, json.dumps({"max_income": 350000, "allowed_categories": ["SC", "ST", "OBC", "SEBC", "GEN-EWS", "GEN"], "min_exam_score": 55, "min_education": "10th", "exam_name": "NMMS State Merit Test", "state": "Odisha", "required_docs": ["birth_cert", "education_10th"]})),
        ("ODISHA_OJEE_ENTRANCE_MERIT", "Odisha Competitive Entrance Exam Grant (OJEE / JEE / NEET)", "Exam-Based", "Merit grant for professional entrance qualifiers with 10th & 12th records.", d12, json.dumps({"max_income": 500000, "allowed_categories": ["SC", "ST", "OBC", "SEBC", "GEN-EWS", "GEN"], "min_exam_score": 70, "min_education": "12th", "exam_name": "OJEE / JEE / NEET Competitive Exam", "state": "Odisha", "required_docs": ["birth_cert", "education_10th", "education_12th"]})),
        ("ODISHA_MERIT_MEANS", "Odisha Merit-cum-Means Scholarship", "Income & Merit", "Supports families up to ₹4.5L income with Class 12 merit >= 50%.", d7, json.dumps({"max_income": 450000, "allowed_categories": ["SC", "ST", "OBC", "SEBC", "GEN-EWS", "GEN"], "min_exam_score": 50, "min_education": "12th", "exam_name": "", "state": "Odisha", "required_docs": ["birth_cert", "education_10th", "education_12th"]})),
        ("ODISHA_EWS_TUITION", "Odisha EWS & Low-Income Tuition Support", "Income & Merit", "Need-based tuition support for low-income families after Class 10.", d15, json.dumps({"max_income": 250000, "allowed_categories": ["GEN-EWS", "OBC", "SC", "ST", "SEBC"], "min_exam_score": 50, "min_education": "10th", "exam_name": "", "state": "Odisha", "required_docs": ["birth_cert", "education_10th"]})),
        ("ODISHA_KANYA_MEDHA", "Odisha Kanya Medha Income-Merit Grant", "Income & Merit", "Income and Class 10 merit assistance for eligible learners.", d28, json.dumps({"max_income": 350000, "allowed_categories": ["SC", "ST", "OBC", "SEBC", "GEN-EWS", "GEN"], "min_exam_score": 55, "min_education": "10th", "exam_name": "", "state": "Odisha", "required_docs": ["birth_cert", "education_10th"]})),
    ]
    db.executemany(
        """
        INSERT INTO scholarships (scholarship_id, name, scheme_type, description, deadline, rules_json)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        rows,
    )


def _seed_departments(db: _DBSession) -> None:
    if _count(db, "departments") > 0:
        return
    rows = [
        ("DEPT-KHD-WATCO", "WATER_SUPPLY", "Odisha", "Khordha", "urban", "751001,751002,751003,751012,751014,751024", "WATCO (Water Corporation of Odisha) - Bhubaneswar Urban", "1916", 24, json.dumps(["water", "pipe", "tap", "drinking", "पानी", "नल", "जल", "ପାଣି", "ଜଳ", "ଜଲ", "জল", "পানি", "paani", "pani"])),
        ("DEPT-KHD-RWSS", "WATER_SUPPLY", "Odisha", "Khordha", "rural", "752050,752055,752057", "RWSS (Rural Water Supply & Sanitation) - Khordha Block", "1800-345-7022", 48, json.dumps(["water", "handpump", "tubewell", "borewell", "हैंडपंप", "पानी", "ପାଣି", "ନଳକୂପ", "জল", "নলকূপ", "paani"])),
        ("DEPT-CTC-PHEO", "WATER_SUPPLY", "Odisha", "Cuttack", "urban", "753001,753002,753003,753014", "PHEO / CMC Water Supply - Cuttack Urban", "1800-345-6783", 24, json.dumps(["water", "pipe", "tap", "पानी", "नल", "ପାଣି", "ଜଳ", "জল", "paani"])),
        ("DEPT-KHD-TPCODL", "ELECTRICITY", "Odisha", "Khordha", "all", "*", "TPCODL (Tata Power Central Odisha Distribution)", "1912", 12, json.dumps(["electricity", "power", "transformer", "meter", "wire", "बिजली", "लाइट", "ट्रांसफार्मर", "ବିଜୁଳି", "ବିଦ୍ୟୁତ", "বিদ্যুৎ", "কারেন্ট", "bijli"])),
        ("DEPT-KHD-BMC", "ROAD_SANITATION", "Odisha", "Khordha", "urban", "751", "BMC (Bhubaneswar Municipal Corporation) Sanitation Wing", "1929", 24, json.dumps(["road", "garbage", "drain", "sewage", "cleaning", "सड़क", "कचरा", "नाली", "सफाई", "ରାସ୍ତା", "ଅଳିଆ", "ନାଳ", "রাস্তা", "আবর্জনা"])),
        ("DEPT-ODI-PDS", "RATION_PDS", "Odisha", "DEFAULT", "all", "*", "Food Supplies & Consumer Welfare Department (Mo Sarkar PDS)", "1967", 72, json.dumps(["ration", "pds", "rice", "wheat", "dealer", "card", "राशन", "चावल", "डीलर", "ରାସନ", "ଚାଉଳ", "ଡିଲର", "রেশন", "চাল", "ডিলার"])),
        ("DEPT-WB-KMC", "WATER_SUPPLY", "West Bengal", "Kolkata", "urban", "700001,700002,700019,700029", "KMC (Kolkata Municipal Corporation) Water Supply", "155360", 24, json.dumps(["water", "pipe", "tap", "জল", "পানি", "কল", "paani"])),
        ("DEPT-WB-PHE", "WATER_SUPPLY", "West Bengal", "South 24 Parganas", "rural", "743312,743329", "PHE Directorate (Rural Piped Water & Tubewell) - WB", "1800-345-5505", 48, json.dumps(["water", "handpump", "tubewell", "নলকূপ", "জল", "পানি"])),
        ("DEPT-WB-CESC", "ELECTRICITY", "West Bengal", "Kolkata", "urban", "700", "CESC Limited (Kolkata Power Utility)", "1912", 12, json.dumps(["electricity", "power", "current", "meter", "বিদ্যুৎ", "কারেন্ট"])),
        ("DEPT-WB-PDS", "RATION_PDS", "West Bengal", "DEFAULT", "all", "*", "WB Food & Supplies Department (Khadya Sathi PDS)", "1967", 72, json.dumps(["ration", "rice", "dealer", "রেশন", "চাল", "ডিলার"])),
        ("DEPT-BR-PJB", "WATER_SUPPLY", "Bihar", "Patna", "urban", "800001,800004,800014", "Patna Municipal Jal Board", "155304", 24, json.dumps(["water", "pipe", "tap", "पानी", "नल", "जल"])),
        ("DEPT-BR-PHED", "WATER_SUPPLY", "Bihar", "Patna", "rural", "801103,801105", "PHED Bihar (Rural Handpump & Nal Jal)", "1800-123-1121", 48, json.dumps(["water", "handpump", "चापाकल", "नल", "पानी"])),
        ("DEPT-BR-PESU", "ELECTRICITY", "Bihar", "Patna", "all", "*", "PESU / SBPDCL Electricity Board", "1912", 12, json.dumps(["electricity", "power", "transformer", "बिजली", "ट्रांसफार्मर"])),
    ]
    db.executemany(
        """
        INSERT INTO departments (
            department_id, canonical_category, state, district, area_type,
            pin_prefixes, department_name, helpline, sla_hours, keywords_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )


def _seed_certificates(db: _DBSession) -> None:
    if _count(db, "birth_certificates") == 0:
        db.executemany(
            """
            INSERT INTO birth_certificates (
                cert_code, person_name, dob, father_name, mother_name,
                birth_place, address, district, hospital_name, state, issued_by
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("BC-OD-2007-1001", "Ramesh Kumar Mohanty", "2007-04-12", "Basanta Kumar Mohanty", "Sabita Mohanty", "Badambadi, Cuttack", "Plot 42, Badambadi Colony, Cuttack, Odisha 753012", "Cuttack", "SCB Medical College & Hospital, Cuttack", "Odisha", "CMC Birth Registrar"),
                ("BC-OD-2007-1002", "Sita D. Panda", "2007-08-19", "Raghunath Panda", "Kalyani Panda", "Unit-1, Bhubaneswar", "Qtr 14B, Unit-1 Market Lane, Bhubaneswar, Khordha, Odisha 751009", "Khordha", "Capital Hospital, Bhubaneswar", "Odisha", "BMC Birth Registrar"),
                ("BC-OD-2006-1003", "Bikash Nayak", "2006-11-05", "Narayan Nayak", "Minati Nayak", "Grand Road, Puri", "Ward 9, Near Narendra Kona, Puri, Odisha 752001", "Puri", "District Headquarters Hospital, Puri", "Odisha", "Puri Municipality"),
                ("BC-OD-2009-1004", "Ananya Behera", "2009-02-23", "Pravat Behera", "Lopamudra Behera", "Berhampur, Ganjam", "Gosaninuagaon Street 4, Berhampur, Ganjam, Odisha 760003", "Ganjam", "MKCG Medical College & Hospital, Berhampur", "Odisha", "Berhampur MC"),
                ("BC-OD-2009-1005", "Harihar Majhi", "2009-06-14", "Dhananjay Majhi", "Phulamani Majhi", "Bhawanipatna, Kalahandi", "Village Dumermunda, Bhawanipatna, Kalahandi, Odisha 766001", "Kalahandi", "District Headquarters Hospital, Bhawanipatna", "Odisha", "Bhawanipatna NAC"),
                ("BC-OD-2007-1006", "Priya Das", "2007-09-30", "Bibhuti Bhusan Das", "Sujata Das", "Fakir Mohan Nagar, Balasore", "Lane 3, FM Nagar, Balasore, Odisha 756001", "Balasore", "District Headquarters Hospital, Balasore", "Odisha", "Balasore Municipality"),
                ("BC-OD-2007-6644", "Subham Moharana", "2007-07-15", "Dillip Kumar Moharana", "Sagarika Moharana", "Bhubaneswar, Khordha", "Saheed Nagar Block C, Bhubaneswar, Khordha, Odisha 751007", "Khordha", "Capital Hospital, Bhubaneswar", "Odisha", "BMC Birth Registrar"),
                ("BC-OD-2007-1007", "Meera Rani Sahoo", "2007-11-18", "Debendra Sahoo", "Kuntala Sahoo", "Link Road, Cuttack", "Lane 2, Link Road, Cuttack, Odisha 753012", "Cuttack", "Shishu Bhawan, Cuttack", "Odisha", "CMC Birth Registrar"),
                ("BC-WB-2007-1008", "Anirban Chatterjee", "2007-05-09", "Subrata Chatterjee", "Anindita Chatterjee", "Shyambazar, Kolkata", "18B Shyambazar Street, Kolkata, West Bengal 700004", "Kolkata", "RG Kar Medical College, Kolkata", "West Bengal", "KMC Birth Registrar"),
            ],
        )

    if _count(db, "class10_certificates") == 0:
        db.executemany(
            """
            INSERT INTO class10_certificates (cert_code, roll_number, person_name, board_name, passing_year, percentage, school_name)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("BSE10-2023-1001", "10OD231001", "Ramesh Kumar Mohanty", "BSE Odisha", 2023, 78, "Ravenshaw Collegiate School"),
                ("BSE10-2023-1002", "10OD231002", "Sita D. Panda", "BSE Odisha", 2023, 82, "Unit-1 Govt High School, BBSR"),
                ("BSE10-2022-1003", "10OD221003", "Bikash Nayak", "BSE Odisha", 2022, 88, "Puri Zilla School"),
                ("BSE10-2025-1004", "10OD251004", "Ananya Behera", "BSE Odisha", 2025, 91, "Govt Girls High School, Berhampur"),
                ("BSE10-2025-1005", "10OD251005", "Harihar Majhi", "BSE Odisha", 2025, 68, "BM High School, Bhawanipatna"),
                ("BSE10-2023-1006", "10OD231006", "Priya Das", "BSE Odisha", 2023, 92, "Balasore Zilla School"),
                ("BSE10-2023-6644", "10OD236644", "Subham Moharana", "BSE Odisha", 2023, 85, "Capital High School, Bhubaneswar"),
                ("BSE10-2023-1007", "10OD231007", "Meera Rani Sahoo", "BSE Odisha", 2023, 64, "Christ Collegiate School, Cuttack"),
                ("BSE10-2023-1008", "10WB231008", "Anirban Chatterjee", "WBBSE", 2023, 63, "Scottish Church Collegiate, Kolkata"),
            ],
        )

    if _count(db, "class12_certificates") == 0:
        db.executemany(
            """
            INSERT INTO class12_certificates (cert_code, roll_number, person_name, board_name, passing_year, percentage, stream, college_name)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("CHSE12-2025-1001", "12OD251001", "Ramesh Kumar Mohanty", "CHSE Odisha", 2025, 78, "Science", "Ravenshaw Junior College, Cuttack"),
                ("CHSE12-2025-1002", "12OD251002", "Sita D. Panda", "CHSE Odisha", 2025, 82, "Arts", "BJB Autonomous College, Bhubaneswar"),
                ("CHSE12-2024-1003", "12OD241003", "Bikash Nayak", "CHSE Odisha", 2024, 88, "Science", "SCS College, Puri"),
                ("CHSE12-2025-1006", "12OD251006", "Priya Das", "CHSE Odisha", 2025, 92, "Science", "FM Junior College, Balasore"),
                ("CHSE12-2025-6644", "12OD256644", "Subham Moharana", "CHSE Odisha", 2025, 86, "Science", "BJB Junior College, Bhubaneswar"),
                ("CHSE12-2025-1007", "12OD251007", "Meera Rani Sahoo", "CHSE Odisha", 2025, 60, "Commerce", "Christ College, Cuttack"),
                ("CHSE12-2025-1008", "12WB251008", "Anirban Chatterjee", "WBCHSE", 2025, 59, "Science", "Scottish Church Collegiate, Kolkata"),
            ],
        )

    if _count(db, "caste_certificates") == 0:
        db.executemany(
            """
            INSERT INTO caste_certificates (cert_code, person_name, category, district, state, issuing_authority)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                ("CC-OD-2024-1001", "Ramesh Kumar Mohanty", "OBC", "Cuttack", "Odisha", "Tahasildar Cuttack Sadar"),
                ("CC-OD-2024-1002", "Sita D. Panda", "SC", "Khordha", "Odisha", "Tahasildar Bhubaneswar"),
                ("CC-OD-2024-1003", "Bikash Nayak", "OBC", "Puri", "Odisha", "Tahasildar Puri Sadar"),
                ("CC-OD-2024-1005", "Harihar Majhi", "ST", "Kalahandi", "Odisha", "Tahasildar Bhawanipatna"),
                ("CC-OD-2024-6644", "Subham Moharana", "OBC", "Khordha", "Odisha", "Tahasildar Bhubaneswar"),
                ("CC-OD-2024-1007", "Meera Rani Sahoo", "OBC", "Cuttack", "Odisha", "Tahasildar Cuttack Sadar"),
            ],
        )

    if _count(db, "income_certificates") == 0:
        db.executemany(
            """
            INSERT INTO income_certificates (cert_code, parent_id, parent_name, annual_income, district, state, valid_until)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("INC-OD-2025-1001", "PAR-1001", "Basanta Kumar Mohanty", 120000, "Cuttack", "Odisha", "2027-03-31"),
                ("INC-OD-2025-1002", "PAR-1002", "Kalyani Panda", 180000, "Khordha", "Odisha", "2027-03-31"),
                ("INC-OD-2025-1003", "PAR-1003", "Narayan Nayak", 340000, "Puri", "Odisha", "2027-03-31"),
                ("INC-OD-2025-1004", "PAR-1004", "Pravat Behera", 145000, "Ganjam", "Odisha", "2027-03-31"),
                ("INC-OD-2025-1005", "PAR-1005", "Dhananjay Majhi", 95000, "Kalahandi", "Odisha", "2027-03-31"),
                ("INC-OD-2025-1006", "PAR-1006", "Sujata Das", 160000, "Balasore", "Odisha", "2027-03-31"),
                ("INC-OD-2025-6644", "PAR-6644", "Dillip Kumar Moharana", 150000, "Khordha", "Odisha", "2027-03-31"),
                ("INC-OD-2025-1007", "PAR-1007", "Kuntala Sahoo", 250000, "Cuttack", "Odisha", "2027-03-31"),
                ("INC-WB-2025-1008", "PAR-1008", "Subrata Chatterjee", 210000, "Kolkata", "West Bengal", "2027-03-31"),
                ("INC-OD-2024-EXP1", "PAR-1001", "Basanta Kumar Mohanty", 120000, "Cuttack", "Odisha", "2025-03-31"),
            ],
        )


def get_certificate_record(table_name: str, cert_code: str) -> dict[str, Any] | None:
    allowed = {"birth_certificates", "class10_certificates", "class12_certificates", "caste_certificates", "income_certificates"}
    if table_name not in allowed:
        raise ValueError(f"Unsupported certificate table: {table_name}")
    with get_connection() as db:
        row = db.execute(
            f"SELECT * FROM {table_name} WHERE cert_code = ?",
            (cert_code.strip().upper(),),
        ).fetchone()
    return dict(row) if row else None


def get_student_account_by_identifier(identifier: str) -> dict[str, Any] | None:
    ident = identifier.strip()
    a_hash = hash_aadhaar(ident)
    legacy_hash = security.legacy_sha256_aadhaar(ident)
    with get_connection() as db:
        row = db.execute(
            "SELECT unique_id, student_id, parent_id, full_name, aadhaar_masked, aadhaar_hash, created_at FROM student_accounts WHERE unique_id = ? OR aadhaar_hash = ? OR aadhaar_hash = ?",
            (ident, a_hash, legacy_hash),
        ).fetchone()
        if row and row["aadhaar_hash"] == legacy_hash and a_hash != legacy_hash:
            db.execute("UPDATE student_accounts SET aadhaar_hash = ? WHERE unique_id = ?", (a_hash, row["unique_id"]))
    if not row:
        return None
    record = dict(row)
    record.pop("aadhaar_hash", None)
    return record


def get_board_certificate(
    table_name: str,
    *,
    cert_code: str | None = None,
    roll_number: str | None = None,
    passing_year: int | None = None,
) -> dict[str, Any] | None:
    if table_name not in {"class10_certificates", "class12_certificates"}:
        raise ValueError(f"Unsupported board certificate table: {table_name}")
    with get_connection() as db:
        if cert_code and cert_code.strip():
            row = db.execute(
                f"SELECT * FROM {table_name} WHERE cert_code = ?",
                (cert_code.strip().upper(),),
            ).fetchone()
            return dict(row) if row else None
        if roll_number and roll_number.strip() and passing_year is not None:
            row = db.execute(
                f"SELECT * FROM {table_name} WHERE roll_number = ? AND passing_year = ?",
                (roll_number.strip().upper(), passing_year),
            ).fetchone()
            return dict(row) if row else None
    return None


def list_certificates(table_name: str) -> list[dict[str, Any]]:
    allowed = {"birth_certificates", "class10_certificates", "class12_certificates", "caste_certificates", "income_certificates"}
    if table_name not in allowed:
        raise ValueError(f"Unsupported certificate table: {table_name}")
    with get_connection() as db:
        rows = db.execute(f"SELECT * FROM {table_name} ORDER BY cert_code ASC").fetchall()
    return [dict(r) for r in rows]


def _seed_demo_cases_and_alerts(db: _DBSession) -> None:
    if _count(db, "cases") > 0:
        return
    now = utc_now_iso()
    demo_cases = [
        ("VER-DEMO01", "verification", "STU-1001", "Ramesh Kumar Mohanty", "en", "web", None, "APPROVED", "GRANTED", "VERIFICATION_APPROVED", json.dumps({"masked_id": "****1001", "district": "Cuttack", "eligible_count": 6, "eligible_names": "Odisha SC/ST/OBC Welfare Scholarship", "deadline": (date.today() + timedelta(days=15)).isoformat()}), "demo-ver-01", now, now),
        ("VER-DEMO02", "verification", "STU-1002", "Sita Devi Panda", "en", "web", None, "HUMAN_REVIEW", "GRANTED", "VERIFICATION_MISMATCH", json.dumps({"masked_id": "****1002", "wrong_field": "applicant_name", "input_name": "Sita Devi Panda", "registry_name": "Sita D. Panda", "district": "Khordha"}), "demo-ver-02", now, now),
        ("CMP-DEMO01", "complaint", "PUB-4321", "Subham Moharana", "hi", "web", None, "ROUTED", "GRANTED", "COMPLAINT_ROUTED", json.dumps({"state": "Odisha", "district": "Khordha", "pin_code": "751001", "department_name": "WATCO (Water Corporation of Odisha) - Bhubaneswar Urban", "canonical_category": "WATER_SUPPLY", "helpline": "1916", "sla_hours": 24}), "demo-cmp-01", now, now),
    ]
    db.executemany(
        """
        INSERT INTO cases (
            tracking_id, case_type, subject_id, applicant_name, language,
            channel, operator_id, state, consent_status, decision_reason,
            details_json, idempotency_key, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        demo_cases,
    )
    db.executemany(
        """
        INSERT INTO audit_logs (tracking_id, timestamp, actor, from_state, to_state, reason, details_json)
        VALUES (?, ?, ?, ?, ?, ?, '{}')
        """,
        [
            ("VER-DEMO01", now, "web", "INITIATED", "CONSENT_GIVEN", "Explicit consent granted"),
            ("VER-DEMO01", now, "verification_rule_engine", "CONSENT_GIVEN", "APPROVED", "VERIFICATION_APPROVED"),
            ("VER-DEMO02", now, "web", "INITIATED", "CONSENT_GIVEN", "Explicit consent granted"),
            ("VER-DEMO02", now, "verification_rule_engine", "CONSENT_GIVEN", "HUMAN_REVIEW", "VERIFICATION_MISMATCH"),
            ("CMP-DEMO01", now, "web", "INITIATED", "CONSENT_GIVEN", "Explicit consent granted"),
            ("CMP-DEMO01", now, "complaint_router", "CONSENT_GIVEN", "ROUTED", "COMPLAINT_ROUTED: WATCO"),
        ],
    )
    watch_sql = (
        """
        INSERT INTO watchlists (subscriber_id, subscriber_type, target_type, target_id, channel, language, opted_out, created_at)
        VALUES (?, ?, ?, ?, ?, ?, 0, ?)
        ON CONFLICT (subscriber_id, target_type, target_id) DO NOTHING
        """
    )
    db.executemany(
        watch_sql,
        [
            ("STU-1001", "student", "scholarship", "ODISHA_POST_MATRIC", "sms", "en", now),
            ("STU-1004", "student", "scholarship", "ODISHA_MERIT_MEANS", "sms", "en", now),
            ("PUB-4321", "public", "case", "CMP-DEMO01", "sms", "hi", now),
        ],
    )


def hash_aadhaar(aadhaar: str) -> str:
    return security.hmac_aadhaar(aadhaar)


def hash_password(password: str, salt: str | None = None) -> str:
    use_salt = salt or secrets.token_hex(8)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), use_salt.encode("utf-8"), 50000).hex()
    return f"{use_salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    if "$" not in stored_hash:
        return False
    salt, _ = stored_hash.split("$", 1)
    return secrets.compare_digest(hash_password(password, salt), stored_hash)


def _generate_14_digit_id(db: _DBSession) -> str:
    while True:
        prefix = datetime.now(timezone.utc).strftime("%Y%m")
        suffix = f"{secrets.randbelow(10**8):08d}"
        candidate = f"{prefix}{suffix}"
        exists = db.execute("SELECT 1 FROM student_accounts WHERE unique_id = ?", (candidate,)).fetchone()
        if not exists:
            return candidate


def _seed_parents(db: _DBSession) -> None:
    if _count(db, "parents") > 0:
        return
    rows = [
        ("PAR-1001", "STU-1001", "Basanta Kumar Mohanty", "Father", "XXXX-XXXX-7001", "Farmer", "Cuttack", "Odisha"),
        ("PAR-1002", "STU-1002", "Kalyani Panda", "Mother", "XXXX-XXXX-7002", "Tailor", "Khordha", "Odisha"),
        ("PAR-1003", "STU-1003", "Narayan Nayak", "Father", "XXXX-XXXX-7003", "Small Shopkeeper", "Puri", "Odisha"),
        ("PAR-1004", "STU-1004", "Pravat Behera", "Father", "XXXX-XXXX-7004", "Mason", "Ganjam", "Odisha"),
        ("PAR-1005", "STU-1005", "Dhananjay Majhi", "Father", "XXXX-XXXX-7005", "Agricultural Worker", "Kalahandi", "Odisha"),
        ("PAR-1006", "STU-1006", "Sujata Das", "Mother", "XXXX-XXXX-7006", "ASHA Worker", "Balasore", "Odisha"),
        ("PAR-6644", "20261268700653", "Dillip Kumar Moharana", "Father", "XXXX-XXXX-7644", "Technician", "Khordha", "Odisha"),
        ("PAR-1007", "STU-1007", "Kuntala Sahoo", "Guardian", "XXXX-XXXX-7007", "Weaver", "Cuttack", "Odisha"),
        ("PAR-1008", "STU-1008", "Subrata Chatterjee", "Father", "XXXX-XXXX-7008", "Clerk", "Kolkata", "West Bengal"),
    ]
    db.executemany(
        """
        INSERT INTO parents (
            parent_id, student_id, parent_name, relation, aadhaar_masked, occupation, district, state
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )


def get_parent_for_student(student_id: str, parent_id: str | None = None) -> dict[str, Any] | None:
    with get_connection() as db:
        if parent_id and parent_id.strip():
            row = db.execute("SELECT * FROM parents WHERE parent_id = ?", (parent_id.strip().upper(),)).fetchone()
            if row:
                return dict(row)
        row = db.execute("SELECT * FROM parents WHERE student_id = ?", (student_id.strip().upper(),)).fetchone()
    return dict(row) if row else None


def list_parents() -> list[dict[str, Any]]:
    with get_connection() as db:
        rows = db.execute("SELECT * FROM parents ORDER BY parent_id ASC").fetchall()
    return [dict(r) for r in rows]


def _seed_student_accounts(db: _DBSession) -> None:
    if _count(db, "student_accounts") > 0:
        return
    now = utc_now_iso()
    demo_pw = hash_password("pass1234")
    demos = [
        ("20260000001001", "STU-1001", "PAR-1001", "Ramesh Kumar Mohanty", "999900001001"),
        ("20260000001002", "STU-1002", "PAR-1002", "Sita D. Panda", "999900001002"),
        ("20260000001003", "STU-1003", "PAR-1003", "Bikash Nayak", "999900001003"),
        ("20260000001004", "STU-1004", "PAR-1004", "Ananya Behera", "999900001004"),
        ("20260000001005", "STU-1005", "PAR-1005", "Harihar Majhi", "999900001005"),
        ("20260000001006", "STU-1006", "PAR-1006", "Priya Das", "999900001006"),
        ("20261268700653", "20261268700653", "PAR-6644", "Subham Moharana", "999900006644"),
        ("20260000001007", "STU-1007", "PAR-1007", "Meera Rani Sahoo", "999900001007"),
        ("20260000001008", "STU-1008", "PAR-1008", "Anirban Chatterjee", "999900001008"),
    ]
    db.executemany(
        """
        INSERT INTO student_accounts (
            unique_id, student_id, parent_id, full_name, aadhaar_hash, aadhaar_masked, password_hash, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (uid, sid, pid, name, hash_aadhaar(aad), f"XXXX-XXXX-{aad[-4:]}", demo_pw, now)
            for uid, sid, pid, name, aad in demos
        ],
    )


def create_student_account(*, full_name: str, aadhaar: str, password: str) -> dict[str, Any]:
    a_hash = hash_aadhaar(aadhaar)
    masked = f"XXXX-XXXX-{aadhaar[-4:]}"
    pw_hash = hash_password(password)
    now = utc_now_iso()
    with get_connection() as db:
        existing = db.execute("SELECT unique_id FROM student_accounts WHERE aadhaar_hash = ?", (a_hash,)).fetchone()
        if existing:
            raise ValueError("An account with this Aadhaar number already exists.")
        unique_id = _generate_14_digit_id(db)
        db.execute(
            """
            INSERT INTO student_accounts (
                unique_id, student_id, full_name, aadhaar_hash, aadhaar_masked, password_hash, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (unique_id, unique_id, full_name.strip(), a_hash, masked, pw_hash, now),
        )
        row = db.execute(
            "SELECT unique_id, student_id, full_name, aadhaar_masked, created_at FROM student_accounts WHERE unique_id = ?",
            (unique_id,),
        ).fetchone()
    assert row is not None
    return dict(row)


def _seed_officers(db: _DBSession) -> None:
    if _count(db, "officers") > 0:
        return
    now = utc_now_iso()
    default_pw = os.getenv("JAN_SAHAYAK_OFFICER_PASSWORD", "Officer@2026")
    pw_hash = hash_password(default_pw)
    db.executemany(
        """
        INSERT INTO officers (officer_id, full_name, department, password_hash, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        [
            ("OFF-ODISHA-01", "State Nodal Officer (Odisha)", "ALL", pw_hash, now),
            ("OFF-01", "District Verification Officer", "ALL", pw_hash, now),
            ("OFF-WATCO-01", "WATCO Urban Water Officer", "WATCO", pw_hash, now),
            ("OFF-RWSS-01", "RWSS Rural Water Officer", "RWSS", pw_hash, now),
            ("OFF-ENERGY-01", "Electricity Grievance Officer", "TPCODL", pw_hash, now),
        ],
    )


def get_officer(officer_id: str) -> dict[str, Any] | None:
    with get_connection() as db:
        row = db.execute(
            "SELECT officer_id, full_name, department, created_at FROM officers WHERE officer_id = ?",
            (officer_id.strip().upper(),),
        ).fetchone()
    return dict(row) if row else None


def authenticate_officer(*, officer_id: str, password: str) -> dict[str, Any] | None:
    oid = officer_id.strip().upper()
    with get_connection() as db:
        row = db.execute("SELECT * FROM officers WHERE officer_id = ?", (oid,)).fetchone()
    if not row:
        return None
    record = dict(row)
    if not verify_password(password, record["password_hash"]):
        return None
    record.pop("password_hash", None)
    return record


def authenticate_student(*, identifier: str, password: str) -> dict[str, Any] | None:
    ident = identifier.strip()
    a_hash = hash_aadhaar(ident)
    legacy_hash = security.legacy_sha256_aadhaar(ident)
    with get_connection() as db:
        row = db.execute(
            "SELECT * FROM student_accounts WHERE unique_id = ? OR aadhaar_hash = ? OR aadhaar_hash = ?",
            (ident, a_hash, legacy_hash),
        ).fetchone()
        if not row:
            return None
        record = dict(row)
        if not verify_password(password, record["password_hash"]):
            return None
        if record["aadhaar_hash"] == legacy_hash and a_hash != legacy_hash:
            db.execute("UPDATE student_accounts SET aadhaar_hash = ? WHERE unique_id = ?", (a_hash, record["unique_id"]))
    record.pop("password_hash", None)
    record.pop("aadhaar_hash", None)
    return record


def reset_student_password(*, identifier: str, new_password: str) -> bool:
    ident = identifier.strip()
    a_hash = hash_aadhaar(ident)
    legacy_hash = security.legacy_sha256_aadhaar(ident)
    new_pw_hash = hash_password(new_password)
    with get_connection() as db:
        row = db.execute(
            "SELECT unique_id, aadhaar_hash FROM student_accounts WHERE unique_id = ? OR aadhaar_hash = ? OR aadhaar_hash = ?",
            (ident, a_hash, legacy_hash),
        ).fetchone()
        if not row:
            return False
        if row["aadhaar_hash"] == legacy_hash and a_hash != legacy_hash:
            db.execute(
                "UPDATE student_accounts SET password_hash = ?, aadhaar_hash = ? WHERE unique_id = ?",
                (new_pw_hash, a_hash, row["unique_id"]),
            )
        else:
            db.execute(
                "UPDATE student_accounts SET password_hash = ? WHERE unique_id = ?",
                (new_pw_hash, row["unique_id"]),
            )
    return True


def get_student(student_id: str) -> dict[str, Any] | None:
    with get_connection() as db:
        row = db.execute(
            "SELECT * FROM students WHERE student_id = ?",
            (student_id.strip().upper(),),
        ).fetchone()
    return dict(row) if row else None


def list_students() -> list[dict[str, Any]]:
    with get_connection() as db:
        rows = db.execute("SELECT * FROM students ORDER BY student_id ASC").fetchall()
    return [dict(r) for r in rows]


def list_scholarships() -> list[dict[str, Any]]:
    with get_connection() as db:
        rows = db.execute("SELECT * FROM scholarships ORDER BY deadline ASC").fetchall()
    result = []
    for r in rows:
        item = dict(r)
        item["rules"] = json.loads(item.pop("rules_json"))
        result.append(item)
    return result


def get_scholarship(scholarship_id: str) -> dict[str, Any] | None:
    with get_connection() as db:
        row = db.execute(
            "SELECT * FROM scholarships WHERE scholarship_id = ?",
            (scholarship_id.strip().upper(),),
        ).fetchone()
    if not row:
        return None
    item = dict(row)
    item["rules"] = json.loads(item.pop("rules_json"))
    return item


def list_departments() -> list[dict[str, Any]]:
    with get_connection() as db:
        rows = db.execute("SELECT * FROM departments ORDER BY department_id ASC").fetchall()
    result = []
    for r in rows:
        item = dict(r)
        item["keywords"] = json.loads(item.pop("keywords_json"))
        result.append(item)
    return result


def record_consent(*, subject_id: str, tracking_id: str | None, feature: str, scope: str) -> None:
    with get_connection() as db:
        db.execute(
            """
            INSERT INTO consents (subject_id, tracking_id, feature, scope, status, granted_at)
            VALUES (?, ?, ?, ?, 'GRANTED', ?)
            """,
            (subject_id, tracking_id, feature, scope, utc_now_iso()),
        )


def withdraw_consent_record(tracking_id: str) -> None:
    with get_connection() as db:
        db.execute(
            """
            UPDATE consents
            SET status = 'WITHDRAWN', withdrawn_at = ?
            WHERE tracking_id = ? AND status = 'GRANTED'
            """,
            (utc_now_iso(), tracking_id.upper()),
        )


def _row_to_case(row: Any) -> dict[str, Any] | None:
    if row is None:
        return None
    item = dict(row)
    item["details"] = json.loads(item.pop("details_json", "{}") or "{}")
    return item


def get_case(tracking_id: str) -> dict[str, Any] | None:
    with get_connection() as db:
        row = db.execute(
            "SELECT * FROM cases WHERE tracking_id = ?",
            (tracking_id.strip().upper(),),
        ).fetchone()
    return _row_to_case(row)


def get_cases_by_ids(tracking_ids: list[str]) -> dict[str, dict[str, Any]]:
    cleaned = sorted({tid.strip().upper() for tid in tracking_ids if tid and tid.strip()})
    if not cleaned:
        return {}
    placeholders = ", ".join("?" for _ in cleaned)
    with get_connection() as db:
        rows = db.execute(
            f"SELECT * FROM cases WHERE tracking_id IN ({placeholders})",
            tuple(cleaned),
        ).fetchall()
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        parsed = _row_to_case(row)
        if parsed:
            result[parsed["tracking_id"]] = parsed
    return result


def get_case_by_idempotency_key(idempotency_key: str) -> dict[str, Any] | None:
    with get_connection() as db:
        row = db.execute(
            "SELECT * FROM cases WHERE idempotency_key = ?",
            (idempotency_key,),
        ).fetchone()
    return _row_to_case(row)


def create_case(case_data: dict[str, Any]) -> dict[str, Any]:
    now = utc_now_iso()
    with get_connection() as db:
        db.execute(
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
    with get_connection() as db:
        db.execute(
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
    with get_connection() as db:
        db.execute(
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
    with get_connection() as db:
        rows = db.execute(
            "SELECT * FROM audit_logs WHERE tracking_id = ? ORDER BY id ASC",
            (tracking_id.strip().upper(),),
        ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["details"] = json.loads(item.pop("details_json", "{}") or "{}")
        result.append(item)
    return result


def get_audit_logs_by_tracking_ids(tracking_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    cleaned = sorted({tid.strip().upper() for tid in tracking_ids if tid and tid.strip()})
    if not cleaned:
        return {}
    placeholders = ", ".join("?" for _ in cleaned)
    with get_connection() as db:
        rows = db.execute(
            f"SELECT * FROM audit_logs WHERE tracking_id IN ({placeholders}) ORDER BY id ASC",
            tuple(cleaned),
        ).fetchall()
    grouped: dict[str, list[dict[str, Any]]] = {tid: [] for tid in cleaned}
    for row in rows:
        item = dict(row)
        item["details"] = json.loads(item.pop("details_json", "{}") or "{}")
        grouped.setdefault(item["tracking_id"], []).append(item)
    return grouped


def list_review_queue() -> list[dict[str, Any]]:
    with get_connection() as db:
        rows = db.execute(
            "SELECT * FROM cases WHERE state = 'HUMAN_REVIEW' ORDER BY updated_at DESC"
        ).fetchall()
    return [c for c in (_row_to_case(r) for r in rows) if c is not None]


def list_recent_cases(limit: int = 25) -> list[dict[str, Any]]:
    with get_connection() as db:
        rows = db.execute(
            "SELECT * FROM cases ORDER BY updated_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [c for c in (_row_to_case(r) for r in rows) if c is not None]


def list_cases_for_subject(subject_id: str, limit: int = 25) -> list[dict[str, Any]]:
    with get_connection() as db:
        rows = db.execute(
            "SELECT * FROM cases WHERE subject_id = ? ORDER BY updated_at DESC LIMIT ?",
            (subject_id.strip().upper(), limit),
        ).fetchall()
    return [c for c in (_row_to_case(r) for r in rows) if c is not None]


def list_cases_by_ids(tracking_ids: list[str]) -> list[dict[str, Any]]:
    clean = [tid.strip().upper() for tid in tracking_ids if tid and tid.strip()]
    if not clean:
        return []
    placeholders = ", ".join(["?"] * len(clean))
    with get_connection() as db:
        rows = db.execute(
            f"SELECT * FROM cases WHERE tracking_id IN ({placeholders}) ORDER BY updated_at DESC",
            tuple(clean),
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
    with get_connection() as db:
        db.execute(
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
        row = db.execute(
            """
            SELECT * FROM watchlists
            WHERE subscriber_id = ? AND target_type = ? AND target_id = ?
            """,
            (subscriber_id.strip().upper(), target_type, target_id.strip().upper()),
        ).fetchone()
    assert row is not None
    return dict(row)


def get_watchlist(watchlist_id: int) -> dict[str, Any] | None:
    with get_connection() as db:
        row = db.execute("SELECT * FROM watchlists WHERE watchlist_id = ?", (watchlist_id,)).fetchone()
    return dict(row) if row else None


def opt_out_watchlist(watchlist_id: int) -> dict[str, Any] | None:
    with get_connection() as db:
        db.execute(
            "UPDATE watchlists SET opted_out = 1 WHERE watchlist_id = ?",
            (watchlist_id,),
        )
        row = db.execute(
            "SELECT * FROM watchlists WHERE watchlist_id = ?",
            (watchlist_id,),
        ).fetchone()
    return dict(row) if row else None


def list_watchlists(active_only: bool = False) -> list[dict[str, Any]]:
    query = "SELECT * FROM watchlists"
    if active_only:
        query += " WHERE opted_out = 0"
    query += " ORDER BY watchlist_id DESC"
    with get_connection() as db:
        rows = db.execute(query).fetchall()
    return [dict(r) for r in rows]


def mark_watchlist_alerted(watchlist_id: int, alert_tag: str) -> None:
    with get_connection() as db:
        db.execute(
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
    with get_connection() as db:
        if db.is_pg:
            row = db.execute(
                """
                INSERT INTO alerts (
                    watchlist_id, subscriber_id, subscriber_type, channel, alert_tag, message, sent_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                RETURNING *
                """,
                (watchlist_id, subscriber_id, subscriber_type, channel, alert_tag, message, now),
            ).fetchone()
        else:
            cur = db.execute(
                """
                INSERT INTO alerts (
                    watchlist_id, subscriber_id, subscriber_type, channel, alert_tag, message, sent_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (watchlist_id, subscriber_id, subscriber_type, channel, alert_tag, message, now),
            )
            row = db.execute("SELECT * FROM alerts WHERE alert_id = ?", (cur.lastrowid,)).fetchone()
    assert row is not None
    return dict(row)


def list_alerts(subscriber_id: str | None = None) -> list[dict[str, Any]]:
    with get_connection() as db:
        if subscriber_id:
            rows = db.execute(
                "SELECT * FROM alerts WHERE subscriber_id = ? ORDER BY alert_id DESC",
                (subscriber_id.strip().upper(),),
            ).fetchall()
        else:
            rows = db.execute("SELECT * FROM alerts ORDER BY alert_id DESC LIMIT 30").fetchall()
    return [dict(r) for r in rows]


def list_watchlists_for_subscribers(subscriber_ids: list[str]) -> list[dict[str, Any]]:
    clean = [s.strip().upper() for s in subscriber_ids if s and s.strip()]
    if not clean:
        return []
    placeholders = ", ".join(["?"] * len(clean))
    with get_connection() as db:
        rows = db.execute(
            f"SELECT * FROM watchlists WHERE subscriber_id IN ({placeholders}) ORDER BY watchlist_id DESC",
            tuple(clean),
        ).fetchall()
    return [dict(r) for r in rows]


def list_alerts_for_subscribers(subscriber_ids: list[str]) -> list[dict[str, Any]]:
    clean = [s.strip().upper() for s in subscriber_ids if s and s.strip()]
    if not clean:
        return []
    placeholders = ", ".join(["?"] * len(clean))
    with get_connection() as db:
        rows = db.execute(
            f"SELECT * FROM alerts WHERE subscriber_id IN ({placeholders}) ORDER BY alert_id DESC LIMIT 30",
            tuple(clean),
        ).fetchall()
    return [dict(r) for r in rows]
