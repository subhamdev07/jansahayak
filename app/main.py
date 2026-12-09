"""FastAPI backend and state machine for HaqSetu."""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import db, grievance_router, registries, translator
from app.models import (
    CaseCreateRequest,
    CaseResponse,
    ConsentWithdrawRequest,
    GrievanceRequest,
    OfficerReviewRequest,
    RetryVerificationRequest,
    SmsCommandRequest,
)

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize SQLite tables on startup."""
    db.init_db()
    yield


app = FastAPI(
    title="HaqSetu — AI for Bharat (Code Relay 5.0)",
    description="Voice/SMS & Assisted Scholarship and Certificate Eligibility Desk",
    version="1.0.0",
    lifespan=lifespan,
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _generate_tracking_id() -> str:
    return f"HQ-{uuid.uuid4().hex[:6].upper()}"


def _build_case_response(case: dict[str, Any], *, idempotency_replay: bool = False) -> CaseResponse:
    logs = db.get_audit_logs(case["tracking_id"])
    details = case.get("summary", {})
    plain_message = translator.format_plain_message(
        case["decision_reason"],
        language=case["language"],
        details=details,
    )
    return CaseResponse(
        tracking_id=case["tracking_id"],
        applicant_id=case["applicant_id"],
        applicant_name=case["applicant_name"],
        scheme_id=case["scheme_id"],
        language=case["language"],
        channel=case["channel"],
        operator_id=case.get("operator_id"),
        state=case["state"],
        consent_status=case["consent_status"],
        consent_scope=case["consent_scope"],
        decision_reason=case["decision_reason"],
        plain_message=plain_message,
        summary=details,
        idempotency_replay=idempotency_replay,
        audit_logs=logs,
    )


@app.get("/")
def serve_home():
    """Serve the ultra-lightweight web UI."""
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        return {"service": "HaqSetu API", "status": "ok"}
    return FileResponse(index_path)


@app.get("/api/health")
def health_check() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok", "service": "haqsetu"}


@app.get("/api/meta")
def get_metadata() -> dict[str, Any]:
    """Return available schemes and synthetic demo applicants."""
    return {
        "schemes": registries.SCHEMES,
        "demo_applicants": [
            {
                "applicant_id": v["applicant_id"],
                "name": v["registry_name"],
                "district": v["district"],
                "note": (
                    "Happy path (eligible)"
                    if k == "STU-1001"
                    else "Partial middle initial (Sita Devi Panda -> human review)"
                    if k == "STU-1002"
                    else "Income above limit (human review)"
                    if k == "STU-1003"
                    else "Missing domicile cert (action needed)"
                ),
            }
            for k, v in registries.SYNTHETIC_REGISTRY.items()
        ],
    }


@app.post("/api/cases", response_model=CaseResponse)
def create_and_verify_case(payload: CaseCreateRequest) -> CaseResponse:
    """Create a consent-gated case and run automated registry verification."""
    db.init_db()

    if not payload.consent_granted:
        raise HTTPException(
            status_code=400,
            detail="Explicit citizen consent is compulsory before querying any registry.",
        )

    if payload.channel == "assisted" and not payload.operator_id:
        raise HTTPException(
            status_code=400,
            detail="Assisted CSC mode requires an operator_id for auditability.",
        )

    if payload.idempotency_key:
        existing = db.get_case_by_idempotency_key(payload.idempotency_key)
        if existing is not None:
            return _build_case_response(existing, idempotency_replay=True)

    tracking_id = _generate_tracking_id()
    actor = payload.operator_id if payload.channel == "assisted" and payload.operator_id else payload.channel

    db.create_case(
        {
            "tracking_id": tracking_id,
            "applicant_id": payload.applicant_id.upper(),
            "applicant_name": payload.applicant_name.strip(),
            "scheme_id": payload.scheme_id,
            "language": payload.language,
            "channel": payload.channel,
            "operator_id": payload.operator_id,
            "state": "CONSENT_GIVEN",
            "consent_status": "GRANTED",
            "consent_scope": payload.consent_scope,
            "idempotency_key": payload.idempotency_key,
            "summary": {},
            "decision_reason": "CONSENT_RECORDED",
        }
    )

    db.append_audit_log(
        tracking_id=tracking_id,
        actor=actor,
        from_state="INITIATED",
        to_state="CONSENT_GIVEN",
        reason="Explicit citizen consent granted",
        details={"scope": payload.consent_scope, "channel": payload.channel},
    )

    sim = None if payload.simulate_failure in (None, "normal") else payload.simulate_failure
    outcome = registries.verify_applicant(
        applicant_id=payload.applicant_id,
        applicant_name=payload.applicant_name,
        scheme_id=payload.scheme_id,
        simulate_failure=sim,
    )

    updated = db.update_case_state(
        tracking_id,
        state=outcome.next_state,
        decision_reason=outcome.reason_code,
        summary={**outcome.details, "confidence": outcome.confidence},
    )

    db.append_audit_log(
        tracking_id=tracking_id,
        actor="verification_connector",
        from_state="CONSENT_GIVEN",
        to_state=outcome.next_state,
        reason=outcome.reason_code,
        details={"confidence": outcome.confidence, **outcome.details},
    )

    return _build_case_response(updated)


@app.get("/api/cases/{tracking_id}", response_model=CaseResponse)
def get_case_status(tracking_id: str) -> CaseResponse:
    """Fetch live case status, plain-language explanation, and audit log."""
    db.init_db()
    case = db.get_case(tracking_id)
    if case is None:
        raise HTTPException(status_code=404, detail=f"Case {tracking_id} not found")
    return _build_case_response(case)


@app.post("/api/cases/{tracking_id}/retry", response_model=CaseResponse)
def retry_verification(tracking_id: str, payload: RetryVerificationRequest) -> CaseResponse:
    """Retry verification for a pending/timed-out case without creating a duplicate."""
    db.init_db()
    case = db.get_case(tracking_id)
    if case is None:
        raise HTTPException(status_code=404, detail=f"Case {tracking_id} not found")
    if case["consent_status"] != "GRANTED":
        raise HTTPException(status_code=400, detail="Cannot verify: citizen consent was withdrawn.")

    sim = None if payload.simulate_failure in (None, "normal") else payload.simulate_failure
    outcome = registries.verify_applicant(
        applicant_id=case["applicant_id"],
        applicant_name=case["applicant_name"],
        scheme_id=case["scheme_id"],
        simulate_failure=sim,
    )

    updated = db.update_case_state(
        tracking_id,
        state=outcome.next_state,
        decision_reason=outcome.reason_code,
        summary={**outcome.details, "confidence": outcome.confidence},
    )

    db.append_audit_log(
        tracking_id=tracking_id,
        actor=payload.actor,
        from_state=case["state"],
        to_state=outcome.next_state,
        reason=f"RETRY -> {outcome.reason_code}",
        details={"confidence": outcome.confidence, **outcome.details},
    )

    return _build_case_response(updated)


@app.post("/api/cases/{tracking_id}/consent/withdraw", response_model=CaseResponse)
def withdraw_consent(tracking_id: str, payload: ConsentWithdrawRequest) -> CaseResponse:
    """Withdraw citizen consent and halt all further automated checks."""
    db.init_db()
    case = db.get_case(tracking_id)
    if case is None:
        raise HTTPException(status_code=404, detail=f"Case {tracking_id} not found")

    updated = db.update_case_state(
        tracking_id,
        state="CONSENT_WITHDRAWN",
        decision_reason="CONSENT_WITHDRAWN",
        consent_status="WITHDRAWN",
        summary={"withdrawn_by": payload.actor, "withdrawal_reason": payload.reason},
    )

    db.append_audit_log(
        tracking_id=tracking_id,
        actor=payload.actor,
        from_state=case["state"],
        to_state="CONSENT_WITHDRAWN",
        reason=payload.reason,
    )

    return _build_case_response(updated)


@app.get("/api/review-queue")
def get_review_queue() -> dict[str, Any]:
    """List cases awaiting human officer approval and recent activity."""
    db.init_db()
    queue = [_build_case_response(c).model_dump() for c in db.list_review_queue()]
    recent = [_build_case_response(c).model_dump() for c in db.list_recent_cases()]
    return {"review_queue": queue, "recent_cases": recent}


@app.post("/api/cases/{tracking_id}/review", response_model=CaseResponse)
def submit_officer_review(tracking_id: str, payload: OfficerReviewRequest) -> CaseResponse:
    """Human-in-the-loop officer decision before any irreversible approval or rejection."""
    db.init_db()
    case = db.get_case(tracking_id)
    if case is None:
        raise HTTPException(status_code=404, detail=f"Case {tracking_id} not found")
    if case["consent_status"] != "GRANTED":
        raise HTTPException(status_code=400, detail="Cannot review: citizen consent was withdrawn.")

    target_state = "COMPLETED" if payload.decision == "approve" else "REJECTED"
    reason_code = "HUMAN_APPROVED" if payload.decision == "approve" else "HUMAN_REJECTED"

    new_summary = {
        **case.get("summary", {}),
        "officer_id": payload.officer_id,
        "officer_note": payload.note,
    }
    updated = db.update_case_state(
        tracking_id,
        state=target_state,
        decision_reason=reason_code,
        summary=new_summary,
    )

    db.append_audit_log(
        tracking_id=tracking_id,
        actor=f"officer:{payload.officer_id}",
        from_state=case["state"],
        to_state=target_state,
        reason=payload.note,
        details={"decision": payload.decision},
    )

    return _build_case_response(updated)


@app.post("/api/sms")
def handle_sms_command(payload: SmsCommandRequest) -> dict[str, Any]:
    """Low-bandwidth SMS/USSD command gateway for basic/feature phones.

    Supported commands:
      - CHECK <APPLICANT_ID> <FULL_NAME> [CONSENT]
      - STATUS <TRACKING_ID>
      - RETRY <TRACKING_ID>
      - WITHDRAW <TRACKING_ID>
      - HELP
    """
    db.init_db()
    text = payload.message.strip()
    parts = text.split()
    cmd = parts[0].upper() if parts else "HELP"

    if cmd == "HELP":
        return {
            "reply": (
                "HaqSetu SMS Commands:\n"
                "1) CHECK STU-1001 Ramesh Kumar Mohanty CONSENT\n"
                "2) STATUS HQ-XXXXXX\n"
                "3) RETRY HQ-XXXXXX\n"
                "4) WITHDRAW HQ-XXXXXX"
            ),
            "case": None,
        }

    if cmd == "STATUS" and len(parts) >= 2:
        case = get_case_status(parts[1].upper())
        return {
            "reply": f"[{case.tracking_id}] {case.state}: {case.plain_message}",
            "case": case.model_dump(),
        }

    if cmd == "RETRY" and len(parts) >= 2:
        case = retry_verification(
            parts[1].upper(),
            RetryVerificationRequest(simulate_failure=payload.simulate_failure or "normal", actor="sms_retry"),
        )
        return {
            "reply": f"[{case.tracking_id}] {case.state}: {case.plain_message}",
            "case": case.model_dump(),
        }

    if cmd == "WITHDRAW" and len(parts) >= 2:
        case = withdraw_consent(
            parts[1].upper(),
            ConsentWithdrawRequest(actor=f"sms:{payload.phone_number}", reason="SMS WITHDRAW command"),
        )
        return {
            "reply": f"[{case.tracking_id}] {case.state}: {case.plain_message}",
            "case": case.model_dump(),
        }

    if cmd == "CHECK" and len(parts) >= 3:
        applicant_id = parts[1].upper()
        has_consent = parts[-1].upper() == "CONSENT"
        if not has_consent:
            return {
                "reply": (
                    "Consent required: reply with 'CHECK "
                    f"{applicant_id} <Full Name> CONSENT' to allow registry verification."
                ),
                "case": None,
            }
        name_tokens = parts[2:-1]
        if not name_tokens:
            return {"reply": "Please include your full name before CONSENT.", "case": None}
        applicant_name = " ".join(name_tokens)
        case = create_and_verify_case(
            CaseCreateRequest(
                applicant_id=applicant_id,
                applicant_name=applicant_name,
                scheme_id="ODISHA_POST_MATRIC",
                language=payload.language,
                channel="sms",
                consent_granted=True,
                idempotency_key=payload.idempotency_key,
                simulate_failure=payload.simulate_failure,
            )
        )
        replay_tag = " (Idempotent Replay)" if case.idempotency_replay else ""
        return {
            "reply": f"[{case.tracking_id}]{replay_tag} {case.state}: {case.plain_message}",
            "case": case.model_dump(),
        }

    return {
        "reply": "Unrecognized SMS command. Send HELP for valid commands.",
        "case": None,
    }


@app.post("/api/grievances", response_model=CaseResponse)
def submit_grievance(payload: GrievanceRequest) -> CaseResponse:
    """Classify a multilingual voice/text grievance and route it to the regional department."""
    db.init_db()

    if not payload.consent_granted:
        raise HTTPException(
            status_code=400,
            detail="Explicit citizen consent is compulsory before logging or routing a grievance.",
        )

    if payload.idempotency_key:
        existing = db.get_case_by_idempotency_key(payload.idempotency_key)
        if existing is not None:
            return _build_case_response(existing, idempotency_replay=True)

    tracking_id = _generate_tracking_id()
    actor = payload.operator_id if payload.channel == "assisted" and payload.operator_id else payload.channel

    db.create_case(
        {
            "tracking_id": tracking_id,
            "applicant_id": f"GRV-{payload.district.upper()[:4]}",
            "applicant_name": payload.citizen_name.strip(),
            "scheme_id": "GRIEVANCE_ROUTING",
            "language": payload.language,
            "channel": payload.channel,
            "operator_id": payload.operator_id,
            "state": "CONSENT_GIVEN",
            "consent_status": "GRANTED",
            "consent_scope": "Route civic grievance to local department and share status updates",
            "idempotency_key": payload.idempotency_key,
            "summary": {},
            "decision_reason": "CONSENT_RECORDED",
        }
    )

    db.append_audit_log(
        tracking_id=tracking_id,
        actor=actor,
        from_state="INITIATED",
        to_state="CONSENT_GIVEN",
        reason="Explicit citizen consent granted for grievance routing",
        details={"state": payload.state, "district": payload.district},
    )

    routing = grievance_router.route_grievance(
        complaint_text=payload.complaint_text,
        state=payload.state,
        district=payload.district,
        pin_code=payload.pin_code or "",
        area_type=payload.area_type,
    )

    target_state = "HUMAN_REVIEW" if routing.needs_human_review else "COMPLETED"
    if routing.clarification_question:
        reason_code = "GRIEVANCE_CLARIFY_AREA"
    elif routing.needs_human_review:
        reason_code = "GRIEVANCE_HUMAN_TRIAGE"
    else:
        reason_code = "GRIEVANCE_ROUTED"

    summary = {
        "tracking_id": tracking_id,
        "state": payload.state,
        "district": payload.district,
        "pin_code": payload.pin_code or "",
        "area_type": payload.area_type,
        "canonical_category": routing.canonical_category,
        "department_name": routing.department_name,
        "helpline": routing.helpline,
        "sla_hours": routing.sla_hours,
        "resolution_scope": routing.resolution_scope,
        "confidence": routing.confidence,
        "matched_keywords": routing.matched_keywords,
        "clarification_question": routing.clarification_question,
    }

    updated = db.update_case_state(
        tracking_id,
        state=target_state,
        decision_reason=reason_code,
        summary=summary,
    )

    db.append_audit_log(
        tracking_id=tracking_id,
        actor="grievance_router",
        from_state="CONSENT_GIVEN",
        to_state=target_state,
        reason=f"{reason_code}: {routing.department_name}",
        details=summary,
    )

    return _build_case_response(updated)
