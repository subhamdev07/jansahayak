"""Pydantic request and response schemas for HaqSetu."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


class CaseCreateRequest(BaseModel):
    """Payload to initiate a consent-gated eligibility verification."""

    applicant_id: str = Field(..., min_length=3, max_length=40, examples=["STU-1001"])
    applicant_name: str = Field(..., min_length=2, max_length=120, examples=["Ramesh Kumar Mohanty"])
    scheme_id: str = Field(default="ODISHA_POST_MATRIC")
    language: Literal["en", "hi", "or"] = Field(default="en")
    channel: Literal["web", "sms", "assisted"] = Field(default="web")
    operator_id: str | None = Field(default=None, max_length=64)
    consent_granted: bool = Field(...)
    consent_scope: str = Field(
        default="Verify Academic, Income & Caste/Domicile eligibility via Odisha registries"
    )
    idempotency_key: str | None = Field(default=None, max_length=128)
    simulate_failure: Literal["normal", "timeout", "low_confidence", "mismatch"] | None = Field(
        default=None
    )


class ConsentWithdrawRequest(BaseModel):
    """Payload to withdraw citizen consent."""

    actor: str = Field(default="citizen", max_length=64)
    reason: str = Field(default="Citizen requested consent withdrawal", max_length=200)


class RetryVerificationRequest(BaseModel):
    """Payload to retry a pending/timed-out verification."""

    simulate_failure: Literal["normal", "timeout", "low_confidence", "mismatch"] | None = Field(
        default="normal"
    )
    actor: str = Field(default="system_retry_worker", max_length=64)


class OfficerReviewRequest(BaseModel):
    """Human-in-the-loop decision payload for cases in HUMAN_REVIEW."""

    officer_id: str = Field(..., min_length=2, max_length=64)
    decision: Literal["approve", "reject"]
    note: str = Field(..., min_length=3, max_length=300)


class SmsCommandRequest(BaseModel):
    """Simulated SMS / USSD command input for basic phones."""

    phone_number: str = Field(default="+91-9000000001", max_length=24)
    message: str = Field(..., min_length=1, max_length=320)
    language: Literal["en", "hi", "or"] = Field(default="en")
    idempotency_key: str | None = Field(default=None, max_length=128)
    simulate_failure: Literal["normal", "timeout", "low_confidence", "mismatch"] | None = Field(
        default=None
    )


class CaseResponse(BaseModel):
    """Unified case response with plain-language message and audit trail."""

    tracking_id: str
    applicant_id: str
    applicant_name: str
    scheme_id: str
    language: str
    channel: str
    operator_id: str | None
    state: str
    consent_status: str
    consent_scope: str
    decision_reason: str
    plain_message: str
    summary: dict[str, Any]
    idempotency_replay: bool = False
    audit_logs: list[dict[str, Any]]


class GrievanceRequest(BaseModel):
    """Payload for voice/text civic grievance routing across regional departments."""

    citizen_name: str = Field(..., min_length=2, max_length=120)
    state: str = Field(default="Odisha", min_length=2, max_length=60)
    district: str = Field(default="Khordha", min_length=2, max_length=60)
    pin_code: str | None = Field(default=None, max_length=10)
    area_type: Literal["auto", "urban", "rural"] = Field(default="auto")
    language: Literal["en", "hi", "or", "bn"] = Field(default="en")
    complaint_text: str = Field(..., min_length=4, max_length=1000)
    channel: Literal["web", "voice", "sms", "assisted"] = Field(default="web")
    operator_id: str | None = Field(default=None, max_length=64)
    consent_granted: bool = Field(...)
    idempotency_key: str | None = Field(default=None, max_length=128)
