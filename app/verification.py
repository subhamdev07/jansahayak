"""Feature 1: Certificate & Scholarship Verification with deterministic JSON rule engine."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app import db


def _normalize_tokens(text: str) -> list[str]:
    return [tok for tok in re.sub(r"[^a-zA-Z\s]", " ", text).lower().split() if tok]


def compare_name(input_name: str, registry_name: str) -> tuple[str, float]:
    """Compare applicant name field-by-field and return (match_type, confidence)."""
    in_toks = _normalize_tokens(input_name)
    reg_toks = _normalize_tokens(registry_name)
    if not in_toks or not reg_toks:
        return "mismatch", 0.1
    if in_toks == reg_toks:
        return "exact", 0.99
    if in_toks[0] == reg_toks[0] and in_toks[-1] == reg_toks[-1]:
        return "partial_middle_initial", 0.72
    if len(set(in_toks) & set(reg_toks)) >= 1:
        return "mismatch", 0.42
    return "mismatch", 0.15


def evaluate_scholarships(student: dict[str, Any]) -> list[dict[str, Any]]:
    """Evaluate all scholarships in SQLite using deterministic JSON rules."""
    evaluations: list[dict[str, Any]] = []
    missing_certs = []
    if not student["academic_verified"]:
        missing_certs.append("Academic Bonafide")
    if not student["income_cert_valid"]:
        missing_certs.append("Income Certificate")
    if not student["domicile_cert_valid"]:
        missing_certs.append("Domicile Certificate")

    for sch in db.list_scholarships():
        rules = sch["rules"]
        max_income = rules.get("max_income", 0)
        allowed_cats = rules.get("allowed_categories", [])
        req_state = rules.get("state", "Odisha")

        income_ok = student["annual_income"] <= max_income
        cat_ok = student["category"] in allowed_cats
        state_ok = student["state"].lower() == req_state.lower()
        certs_ok = len(missing_certs) == 0

        if income_ok and cat_ok and state_ok and certs_ok:
            status = "eligible"
            reason = f"All rules passed (income ₹{student['annual_income']:,} ≤ ₹{max_income:,})."
        elif income_ok and cat_ok and state_ok and not certs_ok:
            status = "almost_eligible"
            reason = f"Missing {', '.join(missing_certs)}."
        else:
            status = "not_eligible"
            reasons = []
            if not income_ok:
                diff = student["annual_income"] - max_income
                reasons.append(f"income is ₹{diff:,} above the ₹{max_income:,} limit")
            if not cat_ok:
                reasons.append(f"category {student['category']} not in {', '.join(allowed_cats)}")
            if not state_ok:
                reasons.append(f"requires {req_state} state")
            if not certs_ok:
                reasons.append(f"missing {', '.join(missing_certs)}")
            reason = "; ".join(reasons).capitalize() + "."

        evaluations.append(
            {
                "scholarship_id": sch["scholarship_id"],
                "name": sch["name"],
                "deadline": sch["deadline"],
                "status": status,
                "reason": reason,
                "rules": {
                    "income": "pass" if income_ok else "fail",
                    "category": "pass" if cat_ok else "fail",
                    "state": "pass" if state_ok else "fail",
                    "certificates": "pass" if certs_ok else "unknown",
                },
            }
        )
    return evaluations


@dataclass
class VerificationResult:
    """Structured outcome from Feature 1 verification."""

    state: str
    reason_code: str
    confidence: float
    details: dict[str, Any]


def run_verification(
    *,
    student_id: str,
    applicant_name: str,
    simulate_outcome: str = "auto",
) -> VerificationResult:
    """Run mock registry lookup (match, mismatch, timeout) and scholarship rules."""
    if simulate_outcome == "timeout":
        return VerificationResult(
            state="VERIFICATION_PENDING",
            reason_code="VERIFICATION_PENDING",
            confidence=0.0,
            details={"retry_after_seconds": 15, "connector": "Odisha e-District & Academic API"},
        )

    if simulate_outcome == "low_confidence":
        return VerificationResult(
            state="HUMAN_REVIEW",
            reason_code="LOW_CONFIDENCE",
            confidence=0.40,
            details={"wrong_field": "identity", "note": "Low confidence input routed to officer."},
        )

    student = db.get_student(student_id)
    if student is None:
        return VerificationResult(
            state="HUMAN_REVIEW",
            reason_code="LOW_CONFIDENCE",
            confidence=0.35,
            details={"masked_id": f"****{student_id[-4:]}", "wrong_field": "student_id", "note": "ID not found in digital registry."},
        )

    match_type, confidence = compare_name(applicant_name, student["registry_name"])
    if simulate_outcome == "mismatch" or match_type != "exact":
        return VerificationResult(
            state="HUMAN_REVIEW",
            reason_code="VERIFICATION_MISMATCH",
            confidence=confidence,
            details={
                "masked_id": student["masked_id"],
                "wrong_field": "applicant_name",
                "input_name": applicant_name,
                "registry_name": student["registry_name"],
                "district": student["district"],
                "institution": student["institution"],
            },
        )

    evaluations = evaluate_scholarships(student)
    eligible = [e for e in evaluations if e["status"] == "eligible"]
    almost = [e for e in evaluations if e["status"] == "almost_eligible"]

    if eligible:
        return VerificationResult(
            state="APPROVED",
            reason_code="VERIFICATION_APPROVED",
            confidence=confidence,
            details={
                "masked_id": student["masked_id"],
                "district": student["district"],
                "institution": student["institution"],
                "eligible_count": len(eligible),
                "eligible_names": ", ".join(e["name"] for e in eligible),
                "deadline": eligible[0]["deadline"],
                "evaluations": evaluations,
            },
        )

    if almost:
        return VerificationResult(
            state="ACTION_NEEDED",
            reason_code="VERIFICATION_ACTION_NEEDED",
            confidence=confidence,
            details={
                "masked_id": student["masked_id"],
                "district": student["district"],
                "institution": student["institution"],
                "primary_reason": almost[0]["reason"],
                "deadline": almost[0]["deadline"],
                "evaluations": evaluations,
            },
        )

    return VerificationResult(
        state="HUMAN_REVIEW",
        reason_code="VERIFICATION_ACTION_NEEDED",
        confidence=confidence,
        details={
            "masked_id": student["masked_id"],
            "district": student["district"],
            "institution": student["institution"],
            "primary_reason": evaluations[0]["reason"] if evaluations else "No matching scholarship rules.",
            "deadline": evaluations[0]["deadline"] if evaluations else "2026-12-31",
            "evaluations": evaluations,
        },
    )
