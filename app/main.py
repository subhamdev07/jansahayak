"""FastAPI application for Jan Sahayak (Features 1, 2, 3 + Shared Layer)."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import os
import secrets
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import alerts, complaints, db, jobs, ocr, security, translator, verification
from app.models import (
    CaseResponse,
    ComplaintRequest,
    ConsentWithdrawRequest,
    DocumentVerifyRequest,
    ForgotPasswordCheckRequest,
    ForgotPasswordResetRequest,
    LocationResolveRequest,
    OcrFallbackRequest,
    OfficerLoginRequest,
    OfficerReviewRequest,
    RetryRequest,
    SmsRequest,
    StudentLoginRequest,
    StudentRegisterRequest,
    VerificationRequest,
    WatchlistRequest,
)

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    task = None if os.getenv("VERCEL") else asyncio.create_task(jobs.background_job_loop(interval_seconds=30))
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task


app = FastAPI(
    title="Jan Sahayak — Code Relay 5.0",
    description="Certificate & Scholarship Verification, Public Complaint Routing, and Timely Alerts",
    version="2.0.0",
    lifespan=lifespan,
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


CAPACITOR_ORIGINS = {
    "http://localhost",
    "https://localhost",
    "capacitor://localhost",
    "http://127.0.0.1",
}


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    origin = request.headers.get("origin")
    origin_clean = origin.strip().rstrip("/").lower() if origin else ""
    is_capacitor_origin = origin_clean in CAPACITOR_ORIGINS

    if request.method == "OPTIONS" and is_capacitor_origin:
        preflight = Response(status_code=204)
        preflight.headers["Access-Control-Allow-Origin"] = origin.strip()
        preflight.headers["Access-Control-Allow-Credentials"] = "true"
        preflight.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
        preflight.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
        preflight.headers["Vary"] = "Origin"
        return preflight

    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and not is_capacitor_origin:
        sec_fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()
        if sec_fetch_site == "cross-site":
            return JSONResponse({"detail": "Cross-site state-changing request blocked."}, status_code=403)
        referer = request.headers.get("referer")
        host = (request.headers.get("host") or "").lower()
        if origin is not None:
            parsed = urlparse(origin)
            if origin.strip().lower() == "null" or not parsed.netloc or (host and parsed.netloc.lower() != host):
                return JSONResponse({"detail": "Cross-origin state-changing request blocked."}, status_code=403)
        elif referer and host:
            ref_parsed = urlparse(referer)
            if ref_parsed.netloc and ref_parsed.netloc.lower() != host:
                return JSONResponse({"detail": "Cross-origin referer blocked."}, status_code=403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(self), geolocation=(self)"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["Cross-Origin-Resource-Policy"] = "cross-origin" if is_capacitor_origin else "same-origin"
    response.headers["X-Permitted-Cross-Domain-Policies"] = "none"
    if is_capacitor_origin and origin:
        response.headers["Access-Control-Allow-Origin"] = origin.strip()
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Vary"] = "Origin"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
        response.headers["Pragma"] = "no-cache"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "connect-src 'self'; "
        "frame-ancestors 'none';"
    )
    return response


def _tracking_id(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(6).upper()}"


def _authorize_case_access(
    request: Request,
    case: dict[str, Any],
    *,
    verify_last4: str | None = None,
) -> dict[str, Any] | None:
    sess = security.get_session(request)
    if sess:
        if sess.get("role") == "officer":
            return sess
        if sess.get("role") == "student" and str(sess.get("sub", "")).upper() == case["subject_id"].upper():
            return sess
    owned = security.get_owned_ids(request, security.OWNED_CASES_COOKIE)
    if case["tracking_id"] in owned:
        return sess
    if verify_last4 and len(verify_last4.strip()) == 4 and verify_last4.strip().upper() == case["subject_id"][-4:].upper():
        return sess
    raise HTTPException(
        status_code=403,
        detail="Access denied for this tracking ID. Sign in or provide matching last 4 digits.",
    )


def _server_actor(request: Request, fallback: str) -> str:
    sess = security.get_session(request)
    if sess and sess.get("sub"):
        return f"{sess.get('role', 'user')}:{sess['sub']}"
    return fallback


def _boolean_status(case: dict[str, Any]) -> dict[str, bool]:
    state = case["state"]
    consent_ok = case["consent_status"] == "GRANTED"
    completed = state in {"APPROVED", "ROUTED", "DEPARTMENT_ACKNOWLEDGED"}
    needs_review = state == "HUMAN_REVIEW"
    action_needed = state in {"ACTION_NEEDED", "VERIFICATION_PENDING"}
    rejected_or_withdrawn = state in {"REJECTED", "CONSENT_WITHDRAWN"}
    return {
        "consent_active": consent_ok,
        "verified_or_routed": completed,
        "pending_officer_review": needs_review,
        "action_or_retry_needed": action_needed,
        "closed_rejected_or_withdrawn": rejected_or_withdrawn,
    }


def _build_roadmap(case: dict[str, Any]) -> list[dict[str, Any]]:
    state = case["state"]
    details = case.get("details", {})
    consent_ok = case["consent_status"] == "GRANTED"

    if not consent_ok or state == "CONSENT_WITHDRAWN":
        return [
            {"step": 1, "title": "Submitted & Consent", "subtitle": "Consent granted initially", "status": "done"},
            {"step": 2, "title": "Consent Withdrawn", "subtitle": "All checks halted by user", "status": "warn"},
            {"step": 3, "title": "Verification", "subtitle": "Stopped", "status": "pending"},
            {"step": 4, "title": "Officer Review", "subtitle": "Stopped", "status": "pending"},
            {"step": 5, "title": "Final Decision", "subtitle": "Closed", "status": "warn"},
        ]

    if case["case_type"] == "complaint":
        dept = details.get("department_name") or "Local Department"
        triage = state == "HUMAN_REVIEW"
        acked = state == "DEPARTMENT_ACKNOWLEDGED"
        resolved = state == "APPROVED"
        rejected = state == "REJECTED"
        return [
            {"step": 1, "title": "Complaint Logged", "subtitle": "Consent & ID generated", "status": "done"},
            {"step": 2, "title": "Area & Issue Classified", "subtitle": details.get("canonical_category", "Analyzed"), "status": "done"},
            {"step": 3, "title": "Department Assigned", "subtitle": dept, "status": "active" if triage else "done"},
            {"step": 4, "title": "Department Verification", "subtitle": "Awaiting triage" if triage else ("Verified & working" if acked else ("Verified & closed" if resolved else f"Queued for {dept}")), "status": "done" if (resolved or rejected) else ("warn" if triage else "active")},
            {"step": 5, "title": "Final Resolution", "subtitle": "Resolved" if resolved else ("Rejected" if rejected else "In progress"), "status": "done" if resolved else ("warn" if rejected else "pending")},
        ]

    pending_api = state == "VERIFICATION_PENDING"
    action_needed = state == "ACTION_NEEDED"
    in_review = state == "HUMAN_REVIEW"
    approved = state == "APPROVED"
    rejected = state == "REJECTED"

    s2 = "active" if pending_api else "done"
    s3 = "done" if (approved or rejected or in_review) else ("warn" if action_needed else ("active" if pending_api else "pending"))
    if in_review:
        s4 = "active"
        s4_sub = f"With Officer ({details.get('wrong_field', 'verification check')})"
    elif approved or rejected:
        s4 = "done"
        s4_sub = f"Cleared ({details.get('officer_id', 'Auto-Verified')})"
    else:
        s4 = "pending"
        s4_sub = "Only if manual check needed"

    if approved:
        s5, s5_sub = "done", "Eligible & Verified"
    elif rejected:
        s5, s5_sub = "warn", "Rejected by Officer"
    else:
        s5, s5_sub = "pending", "Awaiting completion"

    return [
        {"step": 1, "title": "Application & Consent", "subtitle": "Request logged safely", "status": "done"},
        {"step": 2, "title": "Eligibility Check", "subtitle": "Retrying registry API" if pending_api else "Rules evaluated", "status": s2},
        {"step": 3, "title": "Document Verification", "subtitle": "Missing document" if action_needed else ("Pending API" if pending_api else "Records checked"), "status": s3},
        {"step": 4, "title": "Officer Verification", "subtitle": s4_sub, "status": s4},
        {"step": 5, "title": "Final Decision", "subtitle": s5_sub, "status": s5},
    ]


def _to_response(
    case: dict[str, Any],
    *,
    idempotency_replay: bool = False,
    audit_logs: list[dict[str, Any]] | None = None,
    language_override: str | None = None,
) -> CaseResponse:
    logs = audit_logs if audit_logs is not None else db.get_audit_logs(case["tracking_id"])
    effective_lang = language_override if language_override in translator.SUPPORTED_LANGUAGES else case["language"]
    plain_message = translator.format_message(
        case["decision_reason"],
        language=effective_lang,
        details=case.get("details", {}),
    )
    return CaseResponse(
        tracking_id=case["tracking_id"],
        case_type=case["case_type"],
        subject_id=case["subject_id"],
        applicant_name=case["applicant_name"],
        language=case["language"],
        channel=case["channel"],
        operator_id=case.get("operator_id"),
        state=case["state"],
        consent_status=case["consent_status"],
        decision_reason=case["decision_reason"],
        plain_message=plain_message,
        details=case.get("details", {}),
        boolean_status=_boolean_status(case),
        roadmap_stages=_build_roadmap(case),
        created_at=case.get("created_at"),
        idempotency_replay=idempotency_replay,
        audit_logs=logs,
    )


def _serve_page(filename: str):
    page = STATIC_DIR / filename
    if not page.exists():
        return {"service": "Jan Sahayak", "status": "ok"}
    return FileResponse(page)


@app.get("/")
def serve_home():
    return _serve_page("index.html")


@app.get("/scholarships")
@app.get("/schemes")
def serve_scholarships():
    return _serve_page("schemes.html")


@app.get("/student-login")
@app.get("/login")
def serve_student_login():
    return _serve_page("login.html")


@app.get("/apply")
def serve_apply():
    return _serve_page("apply.html")


@app.get("/complaints")
def serve_complaints():
    return _serve_page("complaints.html")


@app.get("/track")
def serve_track():
    return _serve_page("track.html")


@app.get("/alerts")
def serve_alerts():
    return _serve_page("alerts.html")


@app.get("/service-desk")
@app.get("/desk")
def serve_service_desk():
    return _serve_page("desk.html")


@app.get("/officer")
def serve_officer():
    return _serve_page("officer.html")


@app.get("/api/scholarships")
def get_scholarships() -> dict[str, Any]:
    db.init_db()
    return {"scholarships": db.list_scholarships()}


@app.get("/api/scholarships/{scholarship_id}")
def get_scholarship_detail(scholarship_id: str) -> dict[str, Any]:
    db.init_db()
    sch = db.get_scholarship(scholarship_id)
    if not sch:
        raise HTTPException(status_code=404, detail="Scholarship not found")
    return {"scholarship": sch}


@app.get("/api/meta")
def get_meta(request: Request) -> dict[str, Any]:
    db.init_db()
    security.require_officer(request)
    return {
        "students": db.list_students(),
        "scholarships": db.list_scholarships(),
        "departments": db.list_departments(),
    }


@app.get("/api/certificates")
def get_certificates(request: Request) -> dict[str, Any]:
    db.init_db()
    security.require_officer(request)
    return {
        "parents": db.list_parents(),
        "birth_certificates": db.list_certificates("birth_certificates"),
        "class10_certificates": db.list_certificates("class10_certificates"),
        "class12_certificates": db.list_certificates("class12_certificates"),
        "caste_certificates": db.list_certificates("caste_certificates"),
        "income_certificates": db.list_certificates("income_certificates"),
    }


@app.post("/api/verify-document")
def verify_single_document(payload: DocumentVerifyRequest, request: Request, response: Response) -> dict[str, Any]:
    db.init_db()
    sess = security.require_student_or_officer(request)
    security.refresh_student_session(request, response)
    security.check_rate_limit("verify_doc", security.client_ip(request), max_requests=40, window_seconds=60)
    expected_name = (payload.applicant_name or "").strip()

    if payload.doc_type == "identity":
        ident = (payload.cert_code or "").strip()
        if not ident:
            return {"verified": False, "error": "Enter your 14-digit Unique ID or 12-digit Aadhaar.", "data": None}
        acct = db.get_student_account_by_identifier(ident)
        if not acct:
            return {"verified": False, "error": "No student account found for this ID / Aadhaar.", "data": None}
        if sess.get("role") == "student" and acct["student_id"].upper() != str(sess["sub"]).upper():
            return {"verified": False, "error": "Identity does not match your signed-in student account.", "data": None}
        parent = db.get_parent_for_student(acct["student_id"], acct.get("parent_id"))
        return {
            "verified": True,
            "error": None,
            "data": {
                "unique_id": acct["unique_id"],
                "student_id": acct["student_id"],
                "full_name": acct["full_name"],
                "aadhaar_masked": acct["aadhaar_masked"],
                "parent_id": parent["parent_id"] if parent else acct.get("parent_id", ""),
                "parent_name": parent["parent_name"] if parent else "",
                "parent_relation": parent["relation"] if parent else "",
            },
        }

    if payload.doc_type in {"education_10th", "education_12th"}:
        if not expected_name:
            return {"verified": False, "error": "Please verify Student Identity (Step 1) before checking board certificates.", "data": None}
        if not (payload.roll_number and payload.roll_number.strip() and payload.passing_year is not None):
            return {"verified": False, "error": "Both Roll Number and Passing Year are compulsory.", "data": None}
        table = "class10_certificates" if payload.doc_type == "education_10th" else "class12_certificates"
        record = db.get_board_certificate(
            table,
            roll_number=payload.roll_number,
            passing_year=payload.passing_year,
        )
        if not record:
            return {"verified": False, "error": "Board record not found. Check Roll Number and Passing Year.", "data": None}
        match_type, _ = verification.compare_name(expected_name, record["person_name"])
        score = verification.name_match_score(expected_name, record["person_name"])
        if match_type != "exact":
            return {
                "verified": False,
                "name_match_score": score,
                "error": f"Board record mismatch: certificate does not match the verified student identity (Name Match Score: {score}%).",
                "data": None,
            }
        return {"verified": True, "name_match_score": score, "error": None, "data": record}

    if payload.doc_type == "income_cert":
        code = (payload.cert_code or "").strip()
        if not code:
            return {"verified": False, "error": "Please enter the Parent Income Certificate Code.", "data": None}
        exp_parent_id = (payload.parent_id or "").strip().upper()
        exp_parent_name = (payload.parent_name or "").strip()
        if not exp_parent_id and not exp_parent_name:
            return {"verified": False, "error": "Please verify Student Identity (Step 1) first to link your Parent before checking income certificate.", "data": None}
        record = db.get_certificate_record("income_certificates", code)
        if not record:
            return {"verified": False, "error": "Income Certificate was not found or could not be verified.", "data": None}
        score = verification.name_match_score(exp_parent_name, record["parent_name"]) if exp_parent_name else (100 if record.get("parent_id", "").upper() == exp_parent_id else 0)
        if exp_parent_id and record.get("parent_id", "").upper() != exp_parent_id:
            return {
                "verified": False,
                "name_match_score": score,
                "error": f"Parent mismatch: this income certificate does not match the verified parent record (Name Match Score: {score}%).",
                "data": None,
            }
        if exp_parent_name:
            match_type, _ = verification.compare_name(exp_parent_name, record["parent_name"])
            if match_type != "exact":
                return {
                    "verified": False,
                    "name_match_score": score,
                    "error": f"Parent name mismatch: this income certificate does not match the verified parent record (Name Match Score: {score}%).",
                    "data": None,
                }
        if str(record.get("valid_until") or "") < date.today().isoformat():
            return {
                "verified": False,
                "name_match_score": score,
                "error": f"Income Certificate expired on {record['valid_until']}. Renew certificate or submit Forgiving OCR fallback for officer review.",
                "data": None,
            }
        return {"verified": True, "name_match_score": score, "error": None, "data": record}

    table_map = {
        "birth_cert": "birth_certificates",
        "caste_cert": "caste_certificates",
    }
    code = (payload.cert_code or "").strip()
    if not expected_name:
        return {"verified": False, "error": "Please verify Student Identity (Step 1) before verifying document certificates.", "data": None}
    if not code:
        return {"verified": False, "error": "Please enter the certificate code.", "data": None}
    record = db.get_certificate_record(table_map[payload.doc_type], code)
    if not record:
        return {"verified": False, "error": "Certificate record was not found or could not be verified.", "data": None}
    match_type, _ = verification.compare_name(expected_name, record["person_name"])
    score = verification.name_match_score(expected_name, record["person_name"])
    if match_type != "exact":
        return {
            "verified": False,
            "name_match_score": score,
            "error": f"Name mismatch: certificate does not match the verified student identity (Name Match Score: {score}%).",
            "data": None,
        }
    if payload.doc_type == "birth_cert":
        return {
            "verified": True,
            "name_match_score": score,
            "error": None,
            "data": {
                "cert_code": record["cert_code"],
                "person_name": record["person_name"],
                "dob": record["dob"],
                "father_name": record.get("father_name", ""),
                "mother_name": record.get("mother_name", ""),
            },
        }
    return {"verified": True, "name_match_score": score, "error": None, "data": record}


@app.get("/api/auth/me")
def auth_me(request: Request) -> dict[str, Any]:
    sess = security.get_session(request)
    if not sess:
        return {"authenticated": False, "user": None}
    return {"authenticated": True, "user": sess}


@app.post("/api/logout")
def logout(response: Response) -> dict[str, bool]:
    security.clear_session_cookie(response)
    response.delete_cookie(key="js_pw_reset", path="/")
    return {"ok": True}


@app.post("/api/officer/login")
def login_officer(payload: OfficerLoginRequest, request: Request, response: Response) -> dict[str, Any]:
    db.init_db()
    security.check_rate_limit("officer_login", security.client_ip(request), max_requests=10, window_seconds=60)
    security.check_rate_limit("officer_acct", payload.officer_id.strip().upper(), max_requests=8, window_seconds=60)
    officer = db.authenticate_officer(officer_id=payload.officer_id, password=payload.password)
    if not officer:
        raise HTTPException(status_code=401, detail="Invalid Officer ID or password.")
    token = security.create_session_token(
        sub=officer["officer_id"],
        role="officer",
        name=officer["full_name"],
    )
    security.set_session_cookie(response, token)
    return {"officer": officer, "token": token}


@app.post("/api/student/register")
def register_student(payload: StudentRegisterRequest, request: Request, response: Response) -> dict[str, Any]:
    db.init_db()
    security.check_rate_limit("student_reg", security.client_ip(request), max_requests=10, window_seconds=60)
    try:
        account = db.create_student_account(
            full_name=payload.full_name,
            aadhaar=payload.aadhaar_number,
            password=payload.password,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    token = security.create_session_token(
        sub=account["student_id"],
        role="student",
        name=account["full_name"],
        parent_id=account.get("parent_id", ""),
        ttl_seconds=security.STUDENT_IDLE_TIMEOUT_SECONDS,
    )
    security.set_session_cookie(response, token, max_age=security.STUDENT_IDLE_TIMEOUT_SECONDS)
    return {"account": account, "profile": None, "token": token}


@app.post("/api/student/login")
def login_student(payload: StudentLoginRequest, request: Request, response: Response) -> dict[str, Any]:
    db.init_db()
    security.check_rate_limit("student_login", security.client_ip(request), max_requests=12, window_seconds=60)
    security.check_rate_limit("student_acct", payload.identifier.strip().upper(), max_requests=10, window_seconds=60)
    account = db.authenticate_student(identifier=payload.identifier, password=payload.password)
    if not account:
        raise HTTPException(status_code=401, detail="Invalid 14-digit Unique ID / Aadhaar or password.")
    profile = db.get_student(account["student_id"])
    token = security.create_session_token(
        sub=account["student_id"],
        role="student",
        name=account["full_name"],
        parent_id=account.get("parent_id", ""),
        ttl_seconds=security.STUDENT_IDLE_TIMEOUT_SECONDS,
    )
    security.set_session_cookie(response, token, max_age=security.STUDENT_IDLE_TIMEOUT_SECONDS)
    return {"account": account, "profile": profile, "token": token}


@app.post("/api/student/heartbeat")
def student_heartbeat(request: Request, response: Response) -> dict[str, bool]:
    security.require_student_or_officer(request)
    security.refresh_student_session(request, response)
    return {"active": True}


@app.post("/api/student/forgot-password/verify")
def forgot_password_verify(payload: ForgotPasswordCheckRequest, request: Request, response: Response) -> dict[str, Any]:
    db.init_db()
    security.check_rate_limit("forgot_verify", security.client_ip(request), max_requests=10, window_seconds=60)
    acct = db.get_student_account_by_identifier(payload.identifier)
    if not acct:
        raise HTTPException(status_code=404, detail="No student account found for this 14-digit Unique ID or 12-digit Aadhaar.")
    reset_tok = security.create_session_token(
        sub=acct["unique_id"],
        role="pw_reset",
        name="",
        ttl_seconds=300,
    )
    response.set_cookie(
        key="js_pw_reset",
        value=reset_tok,
        httponly=True,
        samesite="lax",
        path="/",
        max_age=300,
    )
    return {"verified": True, "message": "Unique ID / Aadhaar confirmed. Enter your new password."}


@app.post("/api/student/forgot-password/reset")
def forgot_password_reset(payload: ForgotPasswordResetRequest, request: Request, response: Response) -> dict[str, Any]:
    db.init_db()
    security.check_rate_limit("forgot_reset", security.client_ip(request), max_requests=10, window_seconds=60)
    if payload.new_password != payload.confirm_password:
        raise HTTPException(status_code=400, detail="New password and confirm password do not match.")
    tok_data = security._verify_payload(request.cookies.get("js_pw_reset"))
    if not tok_data or tok_data.get("role") != "pw_reset":
        raise HTTPException(status_code=401, detail="Please confirm your Unique ID or Aadhaar first.")
    acct = db.get_student_account_by_identifier(payload.identifier)
    if not acct or acct["unique_id"] != tok_data.get("sub"):
        raise HTTPException(status_code=403, detail="Reset session does not match this Unique ID or Aadhaar.")
    updated = db.reset_student_password(identifier=payload.identifier, new_password=payload.new_password)
    if not updated:
        raise HTTPException(status_code=404, detail="Student account not found.")
    response.delete_cookie(key="js_pw_reset", path="/")
    return {"reset": True, "message": "Password updated successfully. Please sign in with your new password."}


@app.post("/api/verifications", response_model=CaseResponse)
def create_verification(payload: VerificationRequest, request: Request, response: Response, background_tasks: BackgroundTasks) -> CaseResponse:
    db.init_db()
    security.check_rate_limit("create_ver", security.client_ip(request), max_requests=30, window_seconds=60)
    sess = security.get_session(request)
    if payload.channel == "web":
        sess = security.require_student_or_officer(request)
        security.refresh_student_session(request, response)
    if not payload.consent_granted:
        raise HTTPException(status_code=400, detail="Explicit citizen consent is compulsory before registry lookup.")
    if payload.channel == "assisted" and not payload.operator_id:
        raise HTTPException(status_code=400, detail="Assisted CSC mode requires an operator_id.")

    if payload.idempotency_key:
        existing = db.get_case_by_idempotency_key(payload.idempotency_key)
        if existing:
            security.add_owned_id(request, response, security.OWNED_CASES_COOKIE, existing["tracking_id"])
            return _to_response(existing, idempotency_replay=True)

    sess = security.get_session(request)
    effective_student_id = payload.student_id.strip().upper()
    effective_name = payload.applicant_name.strip()
    if sess and sess.get("role") == "student" and payload.channel != "assisted":
        effective_student_id = str(sess["sub"]).strip().upper()

    db_student = db.get_student(effective_student_id)
    effective_income = payload.annual_income
    effective_score = payload.exam_score
    effective_category = payload.category
    effective_income_valid = payload.income_cert_valid

    if payload.income_cert_code:
        inc_rec = db.get_certificate_record("income_certificates", payload.income_cert_code)
        parent = db.get_parent_for_student(effective_student_id)
        if not inc_rec or (parent and inc_rec.get("parent_id") != parent.get("parent_id")):
            raise HTTPException(status_code=400, detail="Income certificate does not match linked parent record.")
        if str(inc_rec.get("valid_until") or "") < date.today().isoformat():
            raise HTTPException(status_code=400, detail=f"Income certificate expired on {inc_rec['valid_until']}.")
        effective_income = inc_rec["annual_income"]
        effective_income_valid = True
    elif db_student and effective_income is not None:
        effective_income = max(int(db_student["annual_income"]), int(effective_income))

    if payload.caste_cert_code:
        caste_rec = db.get_certificate_record("caste_certificates", payload.caste_cert_code)
        if caste_rec and verification.compare_name(effective_name, caste_rec["person_name"])[0] == "exact":
            effective_category = caste_rec["category"]

    board_pcts: list[int] = []
    if payload.edu_12_roll or payload.edu_12_code:
        b12 = db.get_board_certificate(
            "class12_certificates",
            cert_code=payload.edu_12_code,
            roll_number=payload.edu_12_roll,
            passing_year=payload.edu_12_year,
        )
        if b12 and verification.compare_name(effective_name, b12["person_name"])[0] == "exact":
            board_pcts.append(int(b12["percentage"]))
    if payload.edu_10_roll or payload.edu_10_code:
        b10 = db.get_board_certificate(
            "class10_certificates",
            cert_code=payload.edu_10_code,
            roll_number=payload.edu_10_roll,
            passing_year=payload.edu_10_year,
        )
        if b10 and verification.compare_name(effective_name, b10["person_name"])[0] == "exact":
            board_pcts.append(int(b10["percentage"]))
    if board_pcts:
        db_score = board_pcts[0]
        effective_score = min(db_score, int(effective_score)) if effective_score is not None else db_score
    elif db_student and effective_score is not None:
        effective_score = min(int(db_student["exam_score"]), int(effective_score))

    tid = _tracking_id("VER")
    actor = payload.operator_id if payload.channel == "assisted" and payload.operator_id else _server_actor(request, payload.channel)
    masked = f"****{effective_student_id[-4:]}"

    db.record_consent(
        subject_id=masked,
        tracking_id=tid,
        feature="verification",
        scope="Verify student registry & evaluate scholarship rules",
    )
    db.create_case(
        {
            "tracking_id": tid,
            "case_type": "verification",
            "subject_id": effective_student_id,
            "applicant_name": effective_name,
            "language": payload.language,
            "channel": payload.channel,
            "operator_id": payload.operator_id,
            "state": "CONSENT_GIVEN",
            "consent_status": "GRANTED",
            "decision_reason": "CONSENT_RECORDED",
            "idempotency_key": payload.idempotency_key,
            "details": {"masked_id": masked},
        }
    )
    db.append_audit_log(
        tracking_id=tid,
        actor=actor,
        from_state="INITIATED",
        to_state="CONSENT_GIVEN",
        reason="Explicit consent granted for registry verification",
    )

    outcome = verification.run_verification(
        student_id=effective_student_id,
        applicant_name=effective_name,
        application_name=payload.application_name,
        simulate_outcome=payload.simulate_outcome,
        state=payload.state,
        district=payload.district,
        category=effective_category,
        annual_income=effective_income,
        exam_score=effective_score,
        highest_education=payload.highest_education,
        birth_cert_code=payload.birth_cert_code,
        caste_cert_code=payload.caste_cert_code,
        edu_10_code=payload.edu_10_code,
        edu_10_roll=payload.edu_10_roll,
        edu_10_year=payload.edu_10_year,
        edu_12_code=payload.edu_12_code,
        edu_12_roll=payload.edu_12_roll,
        edu_12_year=payload.edu_12_year,
        exam_roll_no=payload.exam_roll_no,
        academic_verified=payload.academic_verified,
        income_cert_valid=effective_income_valid,
        domicile_cert_valid=payload.domicile_cert_valid,
        scholarship_id=payload.scholarship_id,
    )
    updated = db.update_case(
        tid,
        state=outcome.state,
        decision_reason=outcome.reason_code,
        details={"confidence": outcome.confidence, **outcome.details},
    )
    db.append_audit_log(
        tracking_id=tid,
        actor="verification_rule_engine",
        from_state="CONSENT_GIVEN",
        to_state=outcome.state,
        reason=outcome.reason_code,
        details={"confidence": outcome.confidence},
    )
    db.upsert_watchlist(
        subscriber_id=effective_student_id,
        subscriber_type="student",
        target_type="case",
        target_id=tid,
        channel="sms" if payload.channel != "assisted" else "voice",
        language=payload.language,
    )
    for ev in outcome.details.get("evaluations", []):
        if ev.get("status") in {"eligible", "almost_eligible"}:
            db.upsert_watchlist(
                subscriber_id=effective_student_id,
                subscriber_type="student",
                target_type="scholarship",
                target_id=ev["scholarship_id"],
                channel="sms",
                language=payload.language,
            )
    background_tasks.add_task(alerts.run_daily_alert_job)
    security.add_owned_id(request, response, security.OWNED_CASES_COOKIE, tid)
    security.add_owned_id(request, response, security.OWNED_WATCHLISTS_COOKIE, effective_student_id)
    return _to_response(updated)


@app.post("/api/location/resolve")
def resolve_location(payload: LocationResolveRequest, request: Request) -> dict[str, Any]:
    security.check_rate_limit("loc_resolve", security.client_ip(request), max_requests=40, window_seconds=60)
    return complaints.resolve_location_from_coords(payload.lat, payload.lng)


@app.post("/api/complaints", response_model=CaseResponse)
def create_complaint(payload: ComplaintRequest, request: Request, response: Response, background_tasks: BackgroundTasks) -> CaseResponse:
    db.init_db()
    security.check_rate_limit("create_cmp", security.client_ip(request), max_requests=30, window_seconds=60)
    if not payload.consent_granted:
        raise HTTPException(status_code=400, detail="Explicit citizen consent is compulsory before routing a complaint.")
    if payload.channel == "assisted" and not payload.operator_id:
        raise HTTPException(status_code=400, detail="Assisted CSC mode requires an operator_id.")

    if payload.idempotency_key:
        existing = db.get_case_by_idempotency_key(payload.idempotency_key)
        if existing:
            security.add_owned_id(request, response, security.OWNED_CASES_COOKIE, existing["tracking_id"])
            return _to_response(existing, idempotency_replay=True)

    tid = _tracking_id("CMP")
    actor = payload.operator_id if payload.channel == "assisted" and payload.operator_id else _server_actor(request, payload.channel)
    subject = f"PUB-{payload.citizen_phone_last4}"

    db.record_consent(
        subject_id=subject,
        tracking_id=tid,
        feature="complaint_routing",
        scope="Route public grievance to local department & share live status",
    )
    db.create_case(
        {
            "tracking_id": tid,
            "case_type": "complaint",
            "subject_id": subject,
            "applicant_name": payload.citizen_name.strip(),
            "language": payload.language,
            "channel": payload.channel,
            "operator_id": payload.operator_id,
            "state": "CONSENT_GIVEN",
            "consent_status": "GRANTED",
            "decision_reason": "CONSENT_RECORDED",
            "idempotency_key": payload.idempotency_key,
            "details": {"state": payload.state, "district": payload.district},
        }
    )
    db.append_audit_log(
        tracking_id=tid,
        actor=actor,
        from_state="INITIATED",
        to_state="CONSENT_GIVEN",
        reason="Explicit consent granted for public complaint routing",
    )

    effective_state = payload.state
    effective_district = payload.district
    effective_pin = (payload.pin_code or "").strip()
    effective_area = payload.area_type
    if not effective_pin and payload.lat is not None and payload.lng is not None:
        loc = complaints.resolve_location_from_coords(payload.lat, payload.lng)
        if loc.get("matched"):
            effective_state = loc["state"] or effective_state
            effective_district = loc["district"] or effective_district
            effective_pin = loc["pin_code"] or effective_pin
            if effective_area == "auto":
                effective_area = loc["area_type"] or effective_area

    routed = complaints.route_public_complaint(
        complaint_text=payload.complaint_text,
        state=effective_state,
        district=effective_district,
        pin_code=effective_pin,
        area_type=effective_area,
    )
    details = {
        "state": effective_state,
        "district": effective_district,
        "pin_code": effective_pin,
        "area_type": effective_area,
        "department_name": routed.department_name,
        "canonical_category": routed.canonical_category,
        "helpline": routed.helpline,
        "sla_hours": routed.sla_hours,
        "confidence": routed.confidence,
        "urgent": routed.urgent,
        "severity": routed.severity,
        "decision_source": routed.decision_source,
        "clarification_question": routed.clarification_question,
        "candidates": routed.candidates or [],
    }
    updated = db.update_case(
        tid,
        state=routed.state,
        decision_reason=routed.reason_code,
        details=details,
    )
    router_actor = "sarvam_clef_decision" if routed.decision_source == "sarvam_clef" else "complaint_router"
    db.append_audit_log(
        tracking_id=tid,
        actor=router_actor,
        from_state="CONSENT_GIVEN",
        to_state=routed.state,
        reason=f"{routed.reason_code}: {routed.department_name}",
        details={"urgent": routed.urgent, "severity": routed.severity, "confidence": routed.confidence},
    )
    db.upsert_watchlist(
        subscriber_id=subject,
        subscriber_type="public",
        target_type="case",
        target_id=tid,
        channel="sms",
        language=payload.language,
    )
    background_tasks.add_task(alerts.run_daily_alert_job)
    security.add_owned_id(request, response, security.OWNED_CASES_COOKIE, tid)
    security.add_owned_id(request, response, security.OWNED_WATCHLISTS_COOKIE, subject)
    return _to_response(updated)


def _officer_can_access_case(
    officer_id: str,
    case: dict[str, Any],
    *,
    officer: dict[str, Any] | None = None,
) -> bool:
    off = officer if officer is not None else db.get_officer(officer_id)
    if not off or off.get("department", "ALL") == "ALL":
        return True
    dept_key = off["department"].lower()
    case_dept = str(case.get("details", {}).get("department_name", "")).lower()
    return dept_key in case_dept


def _serialize_cases(raw_cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    logs_by_tid = db.get_audit_logs_by_tracking_ids([c["tracking_id"] for c in raw_cases])
    return [
        _to_response(c, audit_logs=logs_by_tid.get(c["tracking_id"], [])).model_dump()
        for c in raw_cases
    ]


@app.post("/api/ocr-fallback", response_model=CaseResponse)
def ocr_fallback_submit(payload: OcrFallbackRequest, request: Request, response: Response) -> CaseResponse:
    db.init_db()
    sess = security.require_student_or_officer(request)
    security.refresh_student_session(request, response)
    security.check_rate_limit("ocr_fallback", security.client_ip(request), max_requests=20, window_seconds=60)
    if not payload.consent_granted:
        raise HTTPException(status_code=400, detail="Explicit citizen consent is compulsory before OCR fallback processing.")
    tid = _tracking_id("VER")
    sid = str(sess["sub"]).strip().upper() if sess.get("role") == "student" else payload.student_id.strip().upper()
    masked = f"****{sid[-4:]}"
    parsed = ocr.parse_forgiving_ocr(
        raw_text=payload.raw_text,
        doc_type=payload.doc_type,
        expected_name=payload.applicant_name.strip(),
    )
    db.record_consent(
        subject_id=masked,
        tracking_id=tid,
        feature="ocr_fallback",
        scope="Parse uploaded certificate scan text for officer review",
    )
    db.create_case(
        {
            "tracking_id": tid,
            "case_type": "verification",
            "subject_id": sid,
            "applicant_name": payload.applicant_name.strip(),
            "language": payload.language,
            "channel": "web",
            "operator_id": None,
            "state": "HUMAN_REVIEW",
            "consent_status": "GRANTED",
            "decision_reason": "OCR_FALLBACK_REVIEW",
            "idempotency_key": None,
            "details": {
                "masked_id": masked,
                "wrong_field": payload.doc_type,
                "name_match_score": parsed["name_match_score"],
                "ocr_extracted": parsed,
            },
        }
    )
    db.append_audit_log(
        tracking_id=tid,
        actor="ocr_fallback_parser",
        from_state="INITIATED",
        to_state="HUMAN_REVIEW",
        reason=f"OCR fallback submitted for {payload.doc_type} (confidence {parsed['confidence']})",
    )
    security.add_owned_id(request, response, security.OWNED_CASES_COOKIE, tid)
    security.add_owned_id(request, response, security.OWNED_WATCHLISTS_COOKIE, sid)
    stored = db.get_case(tid)
    assert stored is not None
    return _to_response(stored)


@app.get("/api/cases")
def list_all_cases(request: Request) -> dict[str, Any]:
    db.init_db()
    sess = security.get_session(request)
    if sess and sess.get("role") == "officer":
        off_id = str(sess["sub"])
        off = db.get_officer(off_id)
        raw_cases = [c for c in db.list_recent_cases() if _officer_can_access_case(off_id, c, officer=off)]
    elif sess and sess.get("role") == "student":
        raw_cases = db.list_cases_for_subject(str(sess["sub"]))
    else:
        owned = security.get_owned_ids(request, security.OWNED_CASES_COOKIE)
        raw_cases = db.list_cases_by_ids(owned)
    return {"cases": _serialize_cases(raw_cases)}


@app.get("/api/cases/{tracking_id}/receipt")
def get_case_receipt(tracking_id: str, request: Request, verify_last4: str | None = None) -> dict[str, Any]:
    db.init_db()
    case = db.get_case(tracking_id)
    if not case:
        raise HTTPException(status_code=404, detail=f"Tracking ID {tracking_id} not found")
    _authorize_case_access(request, case, verify_last4=verify_last4)
    logs = db.get_audit_logs(case["tracking_id"])
    details = case.get("details", {})
    payload_str = f"{case['tracking_id']}|{case['state']}|{case['consent_status']}|{case['updated_at']}"
    sig = hmac.new(security._session_secret(), payload_str.encode("utf-8"), hashlib.sha256).hexdigest()[:24]
    return {
        "receipt_id": f"RCPT-{case['tracking_id']}",
        "tracking_id": case["tracking_id"],
        "case_type": case["case_type"],
        "masked_subject": f"****{case['subject_id'][-4:]}",
        "applicant_name": case["applicant_name"],
        "state": case["state"],
        "consent_status": case["consent_status"],
        "decision_reason": case["decision_reason"],
        "name_match_score": details.get("name_match_score"),
        "department_name": details.get("department_name"),
        "issued_at": case["updated_at"],
        "audit_entries": len(logs),
        "signature_sha256": sig,
    }


@app.get("/api/cases/{tracking_id}", response_model=CaseResponse)
def get_case(tracking_id: str, request: Request, verify_last4: str | None = None, lang: str | None = None) -> CaseResponse:
    db.init_db()
    security.check_rate_limit("case_lookup", security.client_ip(request), max_requests=40, window_seconds=60)
    case = db.get_case(tracking_id)
    if not case:
        raise HTTPException(status_code=404, detail=f"Tracking ID {tracking_id} not found")
    _authorize_case_access(request, case, verify_last4=verify_last4)
    return _to_response(case, language_override=lang)


@app.post("/api/cases/{tracking_id}/retry", response_model=CaseResponse)
def retry_case(tracking_id: str, payload: RetryRequest, request: Request, verify_last4: str | None = None) -> CaseResponse:
    db.init_db()
    case = db.get_case(tracking_id)
    if not case:
        raise HTTPException(status_code=404, detail=f"Tracking ID {tracking_id} not found")
    _authorize_case_access(request, case, verify_last4=verify_last4)
    if case["consent_status"] != "GRANTED":
        raise HTTPException(status_code=400, detail="Cannot retry: citizen consent was withdrawn.")
    if case["case_type"] != "verification":
        raise HTTPException(status_code=400, detail="Retry is supported for pending verification cases.")

    outcome = verification.run_verification(
        student_id=case["subject_id"],
        applicant_name=case["applicant_name"],
        simulate_outcome=payload.simulate_outcome,
    )
    updated = db.update_case(
        tracking_id,
        state=outcome.state,
        decision_reason=outcome.reason_code,
        details={"confidence": outcome.confidence, **outcome.details},
    )
    db.append_audit_log(
        tracking_id=tracking_id,
        actor=_server_actor(request, "retry_owner"),
        from_state=case["state"],
        to_state=outcome.state,
        reason=f"RETRY -> {outcome.reason_code}",
    )
    return _to_response(updated)


@app.post("/api/cases/{tracking_id}/consent/withdraw", response_model=CaseResponse)
def withdraw_consent(
    tracking_id: str,
    payload: ConsentWithdrawRequest,
    request: Request,
    verify_last4: str | None = None,
) -> CaseResponse:
    db.init_db()
    case = db.get_case(tracking_id)
    if not case:
        raise HTTPException(status_code=404, detail=f"Tracking ID {tracking_id} not found")
    _authorize_case_access(request, case, verify_last4=verify_last4)

    actor = _server_actor(request, "citizen_owner")
    db.withdraw_consent_record(tracking_id)
    updated = db.update_case(
        tracking_id,
        state="CONSENT_WITHDRAWN",
        decision_reason="CONSENT_WITHDRAWN",
        consent_status="WITHDRAWN",
        details={"withdrawn_by": actor, "reason": payload.reason},
    )
    db.append_audit_log(
        tracking_id=tracking_id,
        actor=actor,
        from_state=case["state"],
        to_state="CONSENT_WITHDRAWN",
        reason=payload.reason,
    )
    return _to_response(updated)


@app.get("/api/review-queue")
def get_review_queue(request: Request) -> dict[str, Any]:
    db.init_db()
    sess = security.require_officer(request)
    off_id = str(sess["sub"])
    off = db.get_officer(off_id)
    raw_cases = [c for c in db.list_review_queue() if _officer_can_access_case(off_id, c, officer=off)]
    return {"review_queue": _serialize_cases(raw_cases)}


@app.post("/api/cases/{tracking_id}/review", response_model=CaseResponse)
def review_case(tracking_id: str, payload: OfficerReviewRequest, request: Request) -> CaseResponse:
    db.init_db()
    sess = security.require_officer(request)
    officer_id = str(sess["sub"])
    case = db.get_case(tracking_id)
    if not case:
        raise HTTPException(status_code=404, detail=f"Tracking ID {tracking_id} not found")
    if not _officer_can_access_case(officer_id, case):
        raise HTTPException(status_code=403, detail="This case is assigned to another department.")
    if case["consent_status"] != "GRANTED":
        raise HTTPException(status_code=400, detail="Cannot review: citizen consent was withdrawn.")

    target_state = "APPROVED" if payload.decision == "approve" else "REJECTED"
    reason_code = "HUMAN_APPROVED" if payload.decision == "approve" else "HUMAN_REJECTED"
    new_details = {**case.get("details", {}), "officer_id": officer_id, "officer_note": payload.note}

    updated = db.update_case(
        tracking_id,
        state=target_state,
        decision_reason=reason_code,
        details=new_details,
    )
    db.append_audit_log(
        tracking_id=tracking_id,
        actor=f"officer:{officer_id}",
        from_state=case["state"],
        to_state=target_state,
        reason=payload.note,
    )
    return _to_response(updated)


@app.post("/api/watchlists")
def subscribe_watchlist(payload: WatchlistRequest, request: Request, response: Response) -> dict[str, Any]:
    db.init_db()
    if not payload.consent_granted:
        raise HTTPException(status_code=400, detail="Explicit consent is required to enable Timely Alerts.")
    sub_id = payload.subscriber_id.strip().upper()
    db.record_consent(
        subject_id=sub_id,
        tracking_id=payload.target_id.upper() if payload.target_type == "case" else None,
        feature="timely_alert",
        scope=f"Send {payload.channel} alerts for {payload.target_type}:{payload.target_id}",
    )
    item = db.upsert_watchlist(
        subscriber_id=sub_id,
        subscriber_type=payload.subscriber_type,
        target_type=payload.target_type,
        target_id=payload.target_id,
        channel=payload.channel,
        language=payload.language,
    )
    security.add_owned_id(request, response, security.OWNED_WATCHLISTS_COOKIE, sub_id)
    return {"watchlist": item}


@app.post("/api/watchlists/{watchlist_id}/opt-out")
def opt_out_watchlist(watchlist_id: int, request: Request) -> dict[str, Any]:
    db.init_db()
    wl = db.get_watchlist(watchlist_id)
    if not wl:
        raise HTTPException(status_code=404, detail="Watchlist entry not found")
    sess = security.get_session(request)
    owned_subs = security.get_owned_ids(request, security.OWNED_WATCHLISTS_COOKIE)
    is_officer = bool(sess and sess.get("role") == "officer")
    is_student_owner = bool(sess and sess.get("role") == "student" and str(sess.get("sub", "")).upper() == wl["subscriber_id"].upper())
    is_cookie_owner = wl["subscriber_id"].upper() in [s.upper() for s in owned_subs]
    if not (is_officer or is_student_owner or is_cookie_owner):
        raise HTTPException(status_code=403, detail="Access denied to opt out this subscription.")
    updated = db.opt_out_watchlist(watchlist_id)
    assert updated is not None
    return {"watchlist": updated}


@app.get("/api/alerts")
def get_alerts(request: Request, subscriber_id: str | None = None) -> dict[str, Any]:
    db.init_db()
    sess = security.get_session(request)
    if sess and sess.get("role") == "officer":
        return {"watchlists": db.list_watchlists(), "alerts": db.list_alerts(subscriber_id)}
    subs: list[str] = []
    if sess and sess.get("role") == "student":
        subs.append(str(sess["sub"]).upper())
    subs.extend(security.get_owned_ids(request, security.OWNED_WATCHLISTS_COOKIE))
    subs = list(dict.fromkeys(subs))
    if subscriber_id:
        req_sub = subscriber_id.strip().upper()
        subs = [req_sub] if req_sub in subs else []
    return {
        "watchlists": db.list_watchlists_for_subscribers(subs),
        "alerts": db.list_alerts_for_subscribers(subs),
    }


@app.post("/api/alerts/run")
def trigger_daily_alerts(request: Request) -> dict[str, Any]:
    db.init_db()
    security.require_officer(request)
    return alerts.run_daily_alert_job()


@app.post("/api/jobs/run")
def trigger_background_jobs(request: Request) -> dict[str, Any]:
    db.init_db()
    security.require_officer(request)
    return jobs.run_complaint_verification_job()


@app.post("/api/sms")
def handle_sms(payload: SmsRequest, request: Request, response: Response, background_tasks: BackgroundTasks) -> dict[str, Any]:
    db.init_db()
    security.check_rate_limit("sms", security.client_ip(request), max_requests=25, window_seconds=60)
    parts = payload.message.strip().split()
    cmd = parts[0].upper() if parts else "HELP"
    phone_last4 = payload.phone_number.strip()[-4:]

    if cmd == "HELP":
        return {
            "reply": (
                "Jan Sahayak SMS Commands:\n"
                "1) CHECK STU-1001 Ramesh Kumar Mohanty CONSENT\n"
                "2) STATUS VER-XXXXXX (or CMP-XXXXXX)\n"
                "3) RETRY VER-XXXXXX\n"
                "4) WITHDRAW VER-XXXXXX"
            ),
            "case": None,
        }

    if cmd == "STATUS" and len(parts) >= 2:
        case = get_case(parts[1], request, verify_last4=phone_last4)
        return {"reply": f"[{case.tracking_id}] {case.state}: {case.plain_message}", "case": case.model_dump()}

    if cmd == "RETRY" and len(parts) >= 2:
        case = retry_case(parts[1], RetryRequest(simulate_outcome="auto", actor="sms_retry"), request, verify_last4=phone_last4)
        return {"reply": f"[{case.tracking_id}] {case.state}: {case.plain_message}", "case": case.model_dump()}

    if cmd == "WITHDRAW" and len(parts) >= 2:
        case = withdraw_consent(
            parts[1],
            ConsentWithdrawRequest(actor="sms_owner", reason="SMS WITHDRAW"),
            request,
            verify_last4=phone_last4,
        )
        return {"reply": f"[{case.tracking_id}] {case.state}: {case.plain_message}", "case": case.model_dump()}

    if cmd == "CHECK" and len(parts) >= 4:
        student_id = parts[1].upper()
        if parts[-1].upper() != "CONSENT":
            return {"reply": f"Consent required: reply 'CHECK {student_id} <Full Name> CONSENT'.", "case": None}
        name = " ".join(parts[2:-1])
        case = create_verification(
            VerificationRequest(
                student_id=student_id,
                applicant_name=name,
                language=payload.language,
                channel="sms",
                consent_granted=True,
                idempotency_key=payload.idempotency_key,
            ),
            request,
            response,
            background_tasks,
        )
        return {"reply": f"[{case.tracking_id}] {case.state}: {case.plain_message}", "case": case.model_dump()}

    return {"reply": "Unknown SMS command. Send HELP for valid commands.", "case": None}
