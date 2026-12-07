"""Synthetic Odisha scholarship & certificate registries and eligibility rules.

All data in this module is 100% synthetic for Round 1 hackathon compliance.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

SCHEMES: dict[str, dict[str, Any]] = {
    "ODISHA_POST_MATRIC": {
        "name": "Odisha Post-Matric Scholarship",
        "max_annual_income": 250000,
        "deadline": "2026-12-31",
        "required_certificates": ["income", "caste_domicile", "academic"],
    },
    "ODISHA_MERIT_MEANS": {
        "name": "Odisha Merit-cum-Means Scholarship",
        "max_annual_income": 450000,
        "deadline": "2026-12-20",
        "required_certificates": ["income", "caste_domicile", "academic"],
    },
}

SYNTHETIC_REGISTRY: dict[str, dict[str, Any]] = {
    "STU-1001": {
        "applicant_id": "STU-1001",
        "registry_name": "Ramesh Kumar Mohanty",
        "district": "Cuttack",
        "annual_income": 120000,
        "category": "OBC",
        "academic_verified": True,
        "income_cert_valid": True,
        "domicile_cert_valid": True,
        "institution": "Ravenshaw Junior College, Cuttack",
    },
    "STU-1002": {
        "applicant_id": "STU-1002",
        "registry_name": "Sita D. Panda",
        "district": "Khordha",
        "annual_income": 180000,
        "category": "SC",
        "academic_verified": True,
        "income_cert_valid": True,
        "domicile_cert_valid": True,
        "institution": "BJB Autonomous College, Bhubaneswar",
    },
    "STU-1003": {
        "applicant_id": "STU-1003",
        "registry_name": "Bikash Nayak",
        "district": "Puri",
        "annual_income": 340000,
        "category": "OBC",
        "academic_verified": True,
        "income_cert_valid": True,
        "domicile_cert_valid": True,
        "institution": "SCS College, Puri",
    },
    "STU-1004": {
        "applicant_id": "STU-1004",
        "registry_name": "Ananya Behera",
        "district": "Ganjam",
        "annual_income": 145000,
        "category": "GEN-EWS",
        "academic_verified": True,
        "income_cert_valid": True,
        "domicile_cert_valid": False,
        "institution": "Khallikote Higher Secondary School, Berhampur",
    },
    "STU-1005": {
        "applicant_id": "STU-1005",
        "registry_name": "Harihar Majhi",
        "district": "Kalahandi",
        "annual_income": 95000,
        "category": "ST",
        "academic_verified": True,
        "income_cert_valid": True,
        "domicile_cert_valid": True,
        "institution": "Government Autonomous College, Bhawanipatna",
    },
}


def normalize_name(name: str) -> list[str]:
    """Normalize a person name into lowercase alphabetic tokens."""
    cleaned = re.sub(r"[^a-zA-Z\s]", " ", name).lower()
    return [tok for tok in cleaned.split() if tok]


def compare_names(input_name: str, registry_name: str) -> tuple[str, float]:
    """Compare applicant input name against registry name.

    Returns (match_type, confidence) where match_type is one of:
    'exact', 'normalized_partial', or 'mismatch'.
    """
    in_tokens = normalize_name(input_name)
    reg_tokens = normalize_name(registry_name)
    if not in_tokens or not reg_tokens:
        return "mismatch", 0.1

    if in_tokens == reg_tokens:
        return "exact", 0.99

    if in_tokens[0] == reg_tokens[0] and in_tokens[-1] == reg_tokens[-1]:
        return "normalized_partial", 0.72

    overlap = len(set(in_tokens) & set(reg_tokens))
    if overlap >= 1:
        return "mismatch", 0.42

    return "mismatch", 0.15


@dataclass
class VerificationOutcome:
    """Structured result from the mock registry verification layer."""

    next_state: str
    reason_code: str
    confidence: float
    details: dict[str, Any]


def verify_applicant(
    *,
    applicant_id: str,
    applicant_name: str,
    scheme_id: str,
    simulate_failure: str | None = None,
) -> VerificationOutcome:
    """Run synthetic registry verification and eligibility checks without file uploads."""
    scheme = SCHEMES.get(scheme_id)
    if scheme is None:
        return VerificationOutcome(
            next_state="ACTION_NEEDED",
            reason_code="UNKNOWN_SCHEME",
            confidence=1.0,
            details={"scheme_id": scheme_id},
        )

    if simulate_failure == "timeout":
        return VerificationOutcome(
            next_state="VERIFICATION_PENDING",
            reason_code="API_TIMEOUT",
            confidence=0.0,
            details={
                "failed_connector": "Odisha e-District Income & Caste API",
                "retry_after_seconds": 15,
                "deadline": scheme["deadline"],
            },
        )

    if simulate_failure == "low_confidence":
        return VerificationOutcome(
            next_state="HUMAN_REVIEW",
            reason_code="LOW_CONFIDENCE_INPUT",
            confidence=0.42,
            details={
                "note": "Ambiguous voice/text intent or partial identity match; routed to human officer.",
                "deadline": scheme["deadline"],
            },
        )

    record = SYNTHETIC_REGISTRY.get(applicant_id.upper())
    if record is None:
        return VerificationOutcome(
            next_state="HUMAN_REVIEW",
            reason_code="RECORD_NOT_FOUND",
            confidence=0.5,
            details={
                "applicant_id": applicant_id,
                "deadline": scheme["deadline"],
                "note": "No auto-rejection; routed to officer to check offline/unlinked record.",
            },
        )

    match_type, confidence = compare_names(applicant_name, record["registry_name"])

    if simulate_failure == "mismatch" or match_type == "mismatch":
        return VerificationOutcome(
            next_state="HUMAN_REVIEW",
            reason_code="NAME_MISMATCH",
            confidence=confidence,
            details={
                "input_name": applicant_name,
                "registry_name": record["registry_name"],
                "flagged_field": "applicant_name",
                "deadline": scheme["deadline"],
            },
        )

    if match_type == "normalized_partial":
        return VerificationOutcome(
            next_state="HUMAN_REVIEW",
            reason_code="NAME_INITIAL_PARTIAL_MATCH",
            confidence=confidence,
            details={
                "input_name": applicant_name,
                "registry_name": record["registry_name"],
                "flagged_field": "middle_name",
                "district": record["district"],
                "deadline": scheme["deadline"],
            },
        )

    missing_certs = []
    if not record["income_cert_valid"]:
        missing_certs.append("Income Certificate")
    if not record["domicile_cert_valid"]:
        missing_certs.append("Domicile/Residence Certificate")
    if not record["academic_verified"]:
        missing_certs.append("Academic Bonafide Verification")

    if missing_certs:
        return VerificationOutcome(
            next_state="ACTION_NEEDED",
            reason_code="MISSING_CERTIFICATE",
            confidence=0.95,
            details={
                "missing_certificates": missing_certs,
                "district": record["district"],
                "deadline": scheme["deadline"],
            },
        )

    if record["annual_income"] > scheme["max_annual_income"]:
        alternate = next(
            (
                s_data["name"]
                for s_id, s_data in SCHEMES.items()
                if s_id != scheme_id and record["annual_income"] <= s_data["max_annual_income"]
            ),
            None,
        )
        return VerificationOutcome(
            next_state="HUMAN_REVIEW",
            reason_code="INCOME_ABOVE_LIMIT",
            confidence=0.94,
            details={
                "annual_income": record["annual_income"],
                "max_allowed": scheme["max_annual_income"],
                "district": record["district"],
                "deadline": scheme["deadline"],
                "recommended_scheme": alternate or "None",
                "note": "Final rejection requires human officer approval.",
            },
        )

    return VerificationOutcome(
        next_state="COMPLETED",
        reason_code="ELIGIBLE_VERIFIED",
        confidence=0.99,
        details={
            "scheme_name": scheme["name"],
            "district": record["district"],
            "institution": record["institution"],
            "annual_income": record["annual_income"],
            "deadline": scheme["deadline"],
            "verified_apis": ["Academic Registry", "e-District Income API", "Caste/Domicile API"],
        },
    )
