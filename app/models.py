"""Pydantic schemas for Jan Sahayak APIs."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


class VerificationRequest(BaseModel):
    student_id: str = Field(..., min_length=3, max_length=40)
    applicant_name: str = Field(..., min_length=2, max_length=120)
    application_name: str | None = Field(default=None, max_length=120)
    state: str | None = Field(default=None, max_length=60)
    district: str | None = Field(default=None, max_length=60)
    category: str | None = Field(default=None, max_length=20)
    annual_income: int | None = Field(default=None, ge=0)
    exam_score: int | None = Field(default=None, ge=0, le=100)
    highest_education: Literal["10th", "12th"] | None = Field(default=None)
    birth_cert_code: str | None = Field(default=None, max_length=64)
    caste_cert_code: str | None = Field(default=None, max_length=64)
    income_cert_code: str | None = Field(default=None, max_length=64)
    edu_10_code: str | None = Field(default=None, max_length=64)
    edu_10_roll: str | None = Field(default=None, max_length=64)
    edu_10_year: int | None = Field(default=None, ge=1990, le=2030)
    edu_12_code: str | None = Field(default=None, max_length=64)
    edu_12_roll: str | None = Field(default=None, max_length=64)
    edu_12_year: int | None = Field(default=None, ge=1990, le=2030)
    exam_roll_no: str | None = Field(default=None, max_length=64)
    academic_verified: bool | None = Field(default=None)
    income_cert_valid: bool | None = Field(default=None)
    domicile_cert_valid: bool | None = Field(default=None)
    scholarship_id: str | None = Field(default=None, max_length=64)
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
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    consent_granted: bool = Field(...)
    idempotency_key: str | None = Field(default=None, max_length=128)


class RetryRequest(BaseModel):
    simulate_outcome: Literal["auto", "timeout", "mismatch", "low_confidence"] = Field(default="auto")
    actor: str = Field(default="retry_worker", max_length=64)


class ConsentWithdrawRequest(BaseModel):
    actor: str = Field(default="citizen", max_length=64)
    reason: str = Field(default="Citizen requested consent withdrawal", max_length=200)


class OfficerReviewRequest(BaseModel):
    officer_id: str | None = Field(default=None, max_length=64)
    decision: Literal["approve", "reject"]
    note: str = Field(..., min_length=3, max_length=300)


class OfficerLoginRequest(BaseModel):
    officer_id: str = Field(..., min_length=2, max_length=64)
    password: str = Field(..., min_length=8, max_length=128)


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


class StudentRegisterRequest(BaseModel):
    full_name: str = Field(default="Student Applicant", min_length=2, max_length=120)
    aadhaar_number: str = Field(..., pattern=r"^\d{12}$")
    password: str = Field(..., min_length=8, max_length=128)


class StudentLoginRequest(BaseModel):
    identifier: str = Field(..., min_length=12, max_length=20)
    password: str = Field(..., min_length=8, max_length=128)


class ForgotPasswordCheckRequest(BaseModel):
    identifier: str = Field(..., min_length=12, max_length=20)


class ForgotPasswordResetRequest(BaseModel):
    identifier: str = Field(..., min_length=12, max_length=20)
    new_password: str = Field(..., min_length=8, max_length=128)
    confirm_password: str = Field(..., min_length=8, max_length=128)


class DocumentVerifyRequest(BaseModel):
    doc_type: Literal["identity", "birth_cert", "caste_cert", "education_10th", "education_12th", "income_cert"]
    applicant_name: str | None = Field(default=None, max_length=120)
    parent_id: str | None = Field(default=None, max_length=40)
    parent_name: str | None = Field(default=None, max_length=120)
    cert_code: str | None = Field(default=None, max_length=64)
    roll_number: str | None = Field(default=None, max_length=64)
    passing_year: int | None = Field(default=None, ge=1990, le=2030)


class OcrFallbackRequest(BaseModel):
    doc_type: Literal["birth_cert", "caste_cert", "education_10th", "education_12th", "income_cert"]
    student_id: str = Field(..., min_length=3, max_length=40)
    applicant_name: str = Field(..., min_length=2, max_length=120)
    raw_text: str = Field(..., min_length=6, max_length=2000)
    language: Literal["en", "hi", "or", "bn"] = Field(default="en")
    consent_granted: bool = Field(...)


class LocationResolveRequest(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)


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
    boolean_status: dict[str, bool] = Field(default_factory=dict)
    roadmap_stages: list[dict[str, Any]] = Field(default_factory=list)
    created_at: str | None = None
    idempotency_replay: bool = False
    audit_logs: list[dict[str, Any]]
