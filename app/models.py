"""Pydantic schemas for Jan Sahayak APIs."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


class VerificationRequest(BaseModel):
    student_id: str = Field(..., min_length=3, max_length=40)
    applicant_name: str = Field(..., min_length=2, max_length=120)
    language: Literal["en", "hi", "or", "bn"] = Field(default="en")
    channel: Literal["web", "sms", "assisted"] = Field(default="web")
    operator_id: str | None = Field(default=None, max_length=64)
    consent_granted: bool = Field(...)
    idempotency_key: str | None = Field(default=None, max_length=128)
    simulate_outcome: Literal["auto", "timeout", "mismatch", "low_confidence"] = Field(default="auto")


class ComplaintRequest(BaseModel):
    citizen_name: str = Field(..., min_length=2, max_length=120)
    citizen_phone_last4: str = Field(default="0000", max_length=8)
    state: str = Field(default="Odisha")
    district: str = Field(default="Khordha")
    pin_code: str | None = Field(default=None, max_length=10)
    area_type: Literal["auto", "urban", "rural"] = Field(default="auto")
    language: Literal["en", "hi", "or", "bn"] = Field(default="en")
    channel: Literal["web", "voice", "sms", "assisted"] = Field(default="web")
    operator_id: str | None = Field(default=None, max_length=64)
    complaint_text: str = Field(..., min_length=4, max_length=1000)
    consent_granted: bool = Field(...)
    idempotency_key: str | None = Field(default=None, max_length=128)


class RetryRequest(BaseModel):
    simulate_outcome: Literal["auto", "timeout", "mismatch", "low_confidence"] = Field(default="auto")
    actor: str = Field(default="retry_worker", max_length=64)


class ConsentWithdrawRequest(BaseModel):
    actor: str = Field(default="citizen", max_length=64)
    reason: str = Field(default="Citizen requested consent withdrawal", max_length=200)


class OfficerReviewRequest(BaseModel):
    officer_id: str = Field(..., min_length=2, max_length=64)
    decision: Literal["approve", "reject"]
    note: str = Field(..., min_length=3, max_length=300)


class WatchlistRequest(BaseModel):
    subscriber_id: str = Field(..., min_length=2, max_length=64)
    subscriber_type: Literal["student", "public"] = Field(default="student")
    target_type: Literal["scholarship", "case"] = Field(default="scholarship")
    target_id: str = Field(..., min_length=2, max_length=64)
    channel: Literal["sms", "voice"] = Field(default="sms")
    language: Literal["en", "hi", "or", "bn"] = Field(default="en")
    consent_granted: bool = Field(...)


class SmsRequest(BaseModel):
    phone_number: str = Field(default="+91-9000000001", max_length=24)
    message: str = Field(..., min_length=1, max_length=320)
    language: Literal["en", "hi", "or", "bn"] = Field(default="en")
    idempotency_key: str | None = Field(default=None, max_length=128)


class CaseResponse(BaseModel):
    tracking_id: str
    case_type: str
    subject_id: str
    applicant_name: str
    language: str
    channel: str
    operator_id: str | None
    state: str
    consent_status: str
    decision_reason: str
    plain_message: str
    details: dict[str, Any]
    idempotency_replay: bool = False
    audit_logs: list[dict[str, Any]]
