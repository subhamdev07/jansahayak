"""FastAPI application for Jan Sahayak (Features 1, 2, 3 + Shared Layer)."""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import alerts, complaints, db, translator, verification
from app.models import (
    CaseResponse,
    ComplaintRequest,
    ConsentWithdrawRequest,
    OfficerReviewRequest,
    RetryRequest,
    SmsRequest,
    VerificationRequest,
    WatchlistRequest,
)

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    yield


app = FastAPI(
    title="Jan Sahayak — Code Relay 5.0",
    description="Certificate & Scholarship Verification, Public Complaint Routing, and Timely Alerts",
    version="2.0.0",
    lifespan=lifespan,
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _tracking_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:6].upper()}"


def _to_response(case: dict[str, Any], *, idempotency_replay: bool = False) -> CaseResponse:
    logs = db.get_audit_logs(case["tracking_id"])
    plain_message = translator.format_message(
        case["decision_reason"],
        language=case["language"],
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
        idempotency_replay=idempotency_replay,
        audit_logs=logs,
    )


@app.get("/")
def serve_home():
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        return {"service": "Jan Sahayak", "status": "ok"}
    return FileResponse(index_path)


@app.get("/api/meta")
def get_meta() -> dict[str, Any]:
    db.init_db()
    return {
        "students": db.list_students(),
        "scholarships": db.list_scholarships(),
        "departments": db.list_departments(),
    }


@app.post("/api/verifications", response_model=CaseResponse)
def create_verification(payload: VerificationRequest) -> CaseResponse:
    db.init_db()
    if not payload.consent_granted:
        raise HTTPException(status_code=400, detail="Explicit citizen consent is compulsory before registry lookup.")
    if payload.channel == "assisted" and not payload.operator_id:
        raise HTTPException(status_code=400, detail="Assisted CSC mode requires an operator_id.")

    if payload.idempotency_key:
        existing = db.get_case_by_idempotency_key(payload.idempotency_key)
        if existing:
            return _to_response(existing, idempotency_replay=True)

    tid = _tracking_id("VER")
    actor = payload.operator_id if payload.channel == "assisted" and payload.operator_id else payload.channel
    masked = f"****{payload.student_id.strip()[-4:]}"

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
            "subject_id": payload.student_id.strip().upper(),
            "applicant_name": payload.applicant_name.strip(),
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
        student_id=payload.student_id,
        applicant_name=payload.applicant_name,
        simulate_outcome=payload.simulate_outcome,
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
    return _to_response(updated)


@app.post("/api/complaints", response_model=CaseResponse)
def create_complaint(payload: ComplaintRequest) -> CaseResponse:
    db.init_db()
    if not payload.consent_granted:
        raise HTTPException(status_code=400, detail="Explicit citizen consent is compulsory before routing a complaint.")
    if payload.channel == "assisted" and not payload.operator_id:
        raise HTTPException(status_code=400, detail="Assisted CSC mode requires an operator_id.")

    if payload.idempotency_key:
        existing = db.get_case_by_idempotency_key(payload.idempotency_key)
        if existing:
            return _to_response(existing, idempotency_replay=True)

    tid = _tracking_id("CMP")
    actor = payload.operator_id if payload.channel == "assisted" and payload.operator_id else payload.channel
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

    routed = complaints.route_public_complaint(
        complaint_text=payload.complaint_text,
        state=payload.state,
        district=payload.district,
        pin_code=payload.pin_code or "",
        area_type=payload.area_type,
    )
    details = {
        "state": payload.state,
        "district": payload.district,
        "pin_code": payload.pin_code or "",
        "area_type": payload.area_type,
        "department_name": routed.department_name,
        "canonical_category": routed.canonical_category,
        "helpline": routed.helpline,
        "sla_hours": routed.sla_hours,
        "confidence": routed.confidence,
        "clarification_question": routed.clarification_question,
        "candidates": routed.candidates or [],
    }
    updated = db.update_case(
        tid,
        state=routed.state,
        decision_reason=routed.reason_code,
        details=details,
    )
    db.append_audit_log(
        tracking_id=tid,
        actor="complaint_router",
        from_state="CONSENT_GIVEN",
        to_state=routed.state,
        reason=f"{routed.reason_code}: {routed.department_name}",
    )
    return _to_response(updated)


@app.get("/api/cases/{tracking_id}", response_model=CaseResponse)
def get_case(tracking_id: str) -> CaseResponse:
    db.init_db()
    case = db.get_case(tracking_id)
    if not case:
        raise HTTPException(status_code=404, detail=f"Tracking ID {tracking_id} not found")
    return _to_response(case)


@app.post("/api/cases/{tracking_id}/retry", response_model=CaseResponse)
def retry_case(tracking_id: str, payload: RetryRequest) -> CaseResponse:
    db.init_db()
    case = db.get_case(tracking_id)
    if not case:
        raise HTTPException(status_code=404, detail=f"Tracking ID {tracking_id} not found")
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
        actor=payload.actor,
        from_state=case["state"],
        to_state=outcome.state,
        reason=f"RETRY -> {outcome.reason_code}",
    )
    return _to_response(updated)


@app.post("/api/cases/{tracking_id}/consent/withdraw", response_model=CaseResponse)
def withdraw_consent(tracking_id: str, payload: ConsentWithdrawRequest) -> CaseResponse:
    db.init_db()
    case = db.get_case(tracking_id)
    if not case:
        raise HTTPException(status_code=404, detail=f"Tracking ID {tracking_id} not found")

    db.withdraw_consent_record(tracking_id)
    updated = db.update_case(
        tracking_id,
        state="CONSENT_WITHDRAWN",
        decision_reason="CONSENT_WITHDRAWN",
        consent_status="WITHDRAWN",
        details={"withdrawn_by": payload.actor, "reason": payload.reason},
    )
    db.append_audit_log(
        tracking_id=tracking_id,
        actor=payload.actor,
        from_state=case["state"],
        to_state="CONSENT_WITHDRAWN",
        reason=payload.reason,
    )
    return _to_response(updated)


@app.get("/api/review-queue")
def get_review_queue() -> dict[str, Any]:
    db.init_db()
    items = [_to_response(c).model_dump() for c in db.list_review_queue()]
    return {"review_queue": items}


@app.post("/api/cases/{tracking_id}/review", response_model=CaseResponse)
def review_case(tracking_id: str, payload: OfficerReviewRequest) -> CaseResponse:
    db.init_db()
    case = db.get_case(tracking_id)
    if not case:
        raise HTTPException(status_code=404, detail=f"Tracking ID {tracking_id} not found")
    if case["consent_status"] != "GRANTED":
        raise HTTPException(status_code=400, detail="Cannot review: citizen consent was withdrawn.")

    target_state = "APPROVED" if payload.decision == "approve" else "REJECTED"
    reason_code = "HUMAN_APPROVED" if payload.decision == "approve" else "HUMAN_REJECTED"
    new_details = {**case.get("details", {}), "officer_id": payload.officer_id, "officer_note": payload.note}

    updated = db.update_case(
        tracking_id,
        state=target_state,
        decision_reason=reason_code,
        details=new_details,
    )
    db.append_audit_log(
        tracking_id=tracking_id,
        actor=f"officer:{payload.officer_id}",
        from_state=case["state"],
        to_state=target_state,
        reason=payload.note,
    )
    return _to_response(updated)


@app.post("/api/watchlists")
def subscribe_watchlist(payload: WatchlistRequest) -> dict[str, Any]:
    db.init_db()
    if not payload.consent_granted:
        raise HTTPException(status_code=400, detail="Explicit consent is required to enable Timely Alerts.")
    db.record_consent(
        subject_id=payload.subscriber_id.upper(),
        tracking_id=payload.target_id.upper() if payload.target_type == "case" else None,
        feature="timely_alert",
        scope=f"Send {payload.channel} alerts for {payload.target_type}:{payload.target_id}",
    )
    item = db.upsert_watchlist(
        subscriber_id=payload.subscriber_id,
        subscriber_type=payload.subscriber_type,
        target_type=payload.target_type,
        target_id=payload.target_id,
        channel=payload.channel,
        language=payload.language,
    )
    return {"watchlist": item}


@app.post("/api/watchlists/{watchlist_id}/opt-out")
def opt_out_watchlist(watchlist_id: int) -> dict[str, Any]:
    db.init_db()
    updated = db.opt_out_watchlist(watchlist_id)
    if not updated:
        raise HTTPException(status_code=404, detail="Watchlist entry not found")
    return {"watchlist": updated}


@app.get("/api/alerts")
def get_alerts(subscriber_id: str | None = None) -> dict[str, Any]:
    db.init_db()
    return {"watchlists": db.list_watchlists(), "alerts": db.list_alerts(subscriber_id)}


@app.post("/api/alerts/run")
def trigger_daily_alerts() -> dict[str, Any]:
    db.init_db()
    return alerts.run_daily_alert_job()


@app.post("/api/sms")
def handle_sms(payload: SmsRequest) -> dict[str, Any]:
    db.init_db()
    parts = payload.message.strip().split()
    cmd = parts[0].upper() if parts else "HELP"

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
        case = get_case(parts[1])
        return {"reply": f"[{case.tracking_id}] {case.state}: {case.plain_message}", "case": case.model_dump()}

    if cmd == "RETRY" and len(parts) >= 2:
        case = retry_case(parts[1], RetryRequest(simulate_outcome="auto", actor="sms_retry"))
        return {"reply": f"[{case.tracking_id}] {case.state}: {case.plain_message}", "case": case.model_dump()}

    if cmd == "WITHDRAW" and len(parts) >= 2:
        case = withdraw_consent(parts[1], ConsentWithdrawRequest(actor=f"sms:{payload.phone_number}", reason="SMS WITHDRAW"))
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
            )
        )
        return {"reply": f"[{case.tracking_id}] {case.state}: {case.plain_message}", "case": case.model_dump()}

    return {"reply": "Unknown SMS command. Send HELP for valid commands.", "case": None}
