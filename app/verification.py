"""Feature 1: Strict rule-based Certificate & Scholarship Verification."""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any

from app import db

_EDU_RANK = {"8th": 1, "10th": 2, "12th": 3}


def _normalize_tokens(text: str) -> list[str]:
    return [tok for tok in re.sub(r"[^a-zA-Z\s]", " ", text).lower().split() if tok]


def name_match_score(input_name: str, registry_name: str) -> int:
    """Compute normalized name similarity score from 0 to 100."""
    in_toks = _normalize_tokens(input_name)
    reg_toks = _normalize_tokens(registry_name)
    if not in_toks or not reg_toks:
        return 0
    if in_toks == reg_toks:
        return 100
    in_str = " ".join(in_toks)
    reg_str = " ".join(reg_toks)
    seq_pct = SequenceMatcher(None, in_str, reg_str).ratio() * 100.0
    in_set, reg_set = set(in_toks), set(reg_toks)
    tok_pct = (len(in_set & reg_set) / len(in_set | reg_set)) * 100.0
    blended = round(0.65 * seq_pct + 0.35 * tok_pct)
    return max(0, min(99, blended))


def compare_name(input_name: str, registry_name: str) -> tuple[str, float]:
    """Compare applicant name field-by-field and return (match_type, confidence)."""
    in_toks = _normalize_tokens(input_name)
    reg_toks = _normalize_tokens(registry_name)
    score = name_match_score(input_name, registry_name)
    if not in_toks or not reg_toks:
        return "mismatch", 0.1
    if in_toks == reg_toks:
        return "exact", 1.0
    if in_toks[0] == reg_toks[0] and in_toks[-1] == reg_toks[-1]:
        return "partial_middle_initial", round(score / 100.0, 2)
    return "mismatch", round(score / 100.0, 2)


def _verify_doc_codes(
    *,
    required_docs: list[str],
    student: dict[str, Any],
    applicant_name: str,
    submitted_codes: dict[str, Any],
) -> tuple[list[str], str | None, bool]:
    """Check submitted certificate codes or board roll+year against registry tables."""
    code_map = {
        "birth_cert": ("birth_cert_code", "Birth Certificate", "birth_certificates"),
        "caste_cert": ("caste_cert_code", "Caste Certificate", "caste_certificates"),
        "education_10th": ("edu_10_code", "10th Board Certificate", "class10_certificates"),
        "education_12th": ("edu_12_code", "12th Board Certificate", "class12_certificates"),
    }
    missing: list[str] = []
    verified_via_tables = True
    for doc_key in required_docs:
        field_name, label, table_name = code_map.get(doc_key, (doc_key, doc_key, ""))
        reg_val = (student.get(field_name) or "").strip().upper()
        sub_val = str(submitted_codes.get(field_name) or "").strip().upper()

        if doc_key in {"education_10th", "education_12th"}:
            roll_key = "edu_10_roll" if doc_key == "education_10th" else "edu_12_roll"
            year_key = "edu_10_year" if doc_key == "education_10th" else "edu_12_year"
            sub_roll = str(submitted_codes.get(roll_key) or "").strip().upper()
            sub_year = submitted_codes.get(year_key)
            has_roll_lookup = bool(sub_roll and sub_year is not None)

            if sub_val or has_roll_lookup:
                cert_row = db.get_board_certificate(
                    table_name,
                    cert_code=sub_val or None,
                    roll_number=sub_roll or None,
                    passing_year=sub_year,
                )
                fail_field = field_name if sub_val else roll_key
                if not cert_row:
                    return [], fail_field, False
                name_match, _ = compare_name(applicant_name, cert_row["person_name"])
                if name_match != "exact":
                    return [], fail_field, False
                if reg_val and cert_row["cert_code"].upper() != reg_val:
                    return [], fail_field, False
            else:
                verified_via_tables = False
                if not reg_val:
                    missing.append(label)
            continue

        if sub_val and table_name:
            cert_row = db.get_certificate_record(table_name, sub_val)
            if not cert_row:
                return [], field_name, False
            name_match, _ = compare_name(applicant_name, cert_row["person_name"])
            if name_match != "exact":
                return [], field_name, False
            if reg_val and sub_val != reg_val:
                return [], field_name, False
        else:
            verified_via_tables = False
            if not reg_val and not sub_val:
                missing.append(label)
    return missing, None, verified_via_tables


def evaluate_scholarships(
    student: dict[str, Any],
    scholarship_id: str | None = None,
    submitted_codes: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Evaluate scholarships in SQLite using strict deterministic JSON rules."""
    evaluations: list[dict[str, Any]] = []
    missing_certs = []
    if not student["academic_verified"]:
        missing_certs.append("Academic Bonafide")
    if not student["income_cert_valid"]:
        missing_certs.append("Income Certificate")
    if not student["domicile_cert_valid"]:
        missing_certs.append("Domicile Certificate")

    schemes = db.list_scholarships()
    if scholarship_id:
        schemes = [s for s in schemes if s["scholarship_id"] == scholarship_id.strip().upper()]

    student_edu = student.get("highest_education", "12th")
    student_edu_rank = _EDU_RANK.get(student_edu, 2)

    for sch in schemes:
        rules = sch["rules"]
        max_income = rules.get("max_income", 0)
        allowed_cats = rules.get("allowed_categories", [])
        min_exam = rules.get("min_exam_score", 0)
        min_edu = rules.get("min_education", "10th")
        req_state = rules.get("state", "Odisha")
        req_docs = rules.get("required_docs", ["birth_cert", "education_10th"])
        student_exam = int(student.get("exam_score", 0))

        income_ok = student["annual_income"] <= max_income
        cat_ok = student["category"] in allowed_cats
        exam_ok = student_exam >= min_exam
        edu_ok = student_edu_rank >= _EDU_RANK.get(min_edu, 2)
        state_ok = student["state"].lower() == req_state.lower()

        missing_doc_labels, mismatched_field, table_verified = _verify_doc_codes(
            required_docs=req_docs,
            student=student,
            applicant_name=student.get("registry_name", student.get("applicant_name", "")),
            submitted_codes=submitted_codes or {},
        )
        all_missing = list(dict.fromkeys(missing_certs + missing_doc_labels))
        certs_ok = len(all_missing) == 0 and mismatched_field is None

        if income_ok and cat_ok and exam_ok and edu_ok and state_ok and certs_ok:
            status = "eligible"
            extra = f", exam {student_exam}% ≥ {min_exam}%" if min_exam > 0 else ""
            reason = f"All rules passed (income ₹{student['annual_income']:,} ≤ ₹{max_income:,}, {min_edu}+{extra})."
        elif income_ok and cat_ok and exam_ok and edu_ok and state_ok and not certs_ok:
            status = "almost_eligible"
            if mismatched_field:
                reason = f"Document code mismatch on {mismatched_field}."
            else:
                reason = f"Missing {', '.join(all_missing)}."
        else:
            status = "not_eligible"
            reasons = []
            if not income_ok:
                diff = student["annual_income"] - max_income
                reasons.append(f"income is ₹{diff:,} above the ₹{max_income:,} limit")
            if not cat_ok:
                reasons.append(f"category {student['category']} not in {', '.join(allowed_cats)}")
            if not edu_ok:
                reasons.append(f"education {student_edu} is below required {min_edu}")
            if not exam_ok:
                reasons.append(f"exam score {student_exam}% is below required {min_exam}%")
            if not state_ok:
                reasons.append(f"requires {req_state} state")
            if all_missing:
                reasons.append(f"missing {', '.join(all_missing)}")
            reason = "; ".join(reasons).capitalize() + "."

        rule_checks = [
            {"rule": "max_income", "expected": f"≤ ₹{max_income:,}", "actual": f"₹{student['annual_income']:,}", "verdict": "PASS" if income_ok else "FAIL"},
            {"rule": "allowed_categories", "expected": ", ".join(allowed_cats), "actual": student["category"], "verdict": "PASS" if cat_ok else "FAIL"},
            {"rule": "min_education", "expected": f"{min_edu}+", "actual": student_edu, "verdict": "PASS" if edu_ok else "FAIL"},
            {"rule": "min_exam_score", "expected": f"≥ {min_exam}%" if min_exam > 0 else "None", "actual": f"{student_exam}%", "verdict": "PASS" if exam_ok else "FAIL"},
            {"rule": "state", "expected": req_state, "actual": student["state"], "verdict": "PASS" if state_ok else "FAIL"},
            {"rule": "required_documents", "expected": ", ".join(req_docs), "actual": "Verified" if certs_ok else (f"Mismatch: {mismatched_field}" if mismatched_field else f"Missing: {', '.join(all_missing)}"), "verdict": "PASS" if certs_ok else "UNKNOWN"},
        ]

        evaluations.append(
            {
                "scholarship_id": sch["scholarship_id"],
                "name": sch["name"],
                "scheme_type": sch.get("scheme_type", "General"),
                "deadline": sch["deadline"],
                "status": status,
                "reason": reason,
                "rule_engine": "strict_deterministic_v1",
                "mismatched_field": mismatched_field,
                "table_verified": table_verified,
                "rule_checks": rule_checks,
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
    application_name: str | None = None,
    simulate_outcome: str = "auto",
    state: str | None = None,
    district: str | None = None,
    category: str | None = None,
    annual_income: int | None = None,
    exam_score: int | None = None,
    highest_education: str | None = None,
    birth_cert_code: str | None = None,
    caste_cert_code: str | None = None,
    edu_10_code: str | None = None,
    edu_10_roll: str | None = None,
    edu_10_year: int | None = None,
    edu_12_code: str | None = None,
    edu_12_roll: str | None = None,
    edu_12_year: int | None = None,
    exam_roll_no: str | None = None,
    academic_verified: bool | None = None,
    income_cert_valid: bool | None = None,
    domicile_cert_valid: bool | None = None,
    scholarship_id: str | None = None,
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

    submitted_codes = {
        "birth_cert_code": birth_cert_code,
        "caste_cert_code": caste_cert_code,
        "edu_10_code": edu_10_code,
        "edu_10_roll": edu_10_roll,
        "edu_10_year": edu_10_year,
        "edu_12_code": edu_12_code,
        "edu_12_roll": edu_12_roll,
        "edu_12_year": edu_12_year,
    }

    student = db.get_student(student_id)
    if student is None:
        if annual_income is not None and category:
            profile = {
                "masked_id": f"****{student_id[-4:]}",
                "registry_name": applicant_name,
                "state": state or "Odisha",
                "district": district or "Khordha",
                "category": category.upper(),
                "annual_income": annual_income,
                "exam_score": 75 if exam_score is None else exam_score,
                "highest_education": highest_education or "12th",
                "birth_cert_code": birth_cert_code or "",
                "caste_cert_code": caste_cert_code or "",
                "edu_10_code": edu_10_code or "",
                "edu_12_code": edu_12_code or "",
                "academic_verified": True if academic_verified is None else academic_verified,
                "income_cert_valid": True if income_cert_valid is None else income_cert_valid,
                "domicile_cert_valid": True if domicile_cert_valid is None else domicile_cert_valid,
                "institution": "Citizen Self-Declared Profile",
            }
            evaluations = evaluate_scholarships(profile, scholarship_id=scholarship_id, submitted_codes=submitted_codes)
            eligible = [e for e in evaluations if e["status"] == "eligible"]
            all_table_verified = bool(eligible) and all(e.get("table_verified") for e in eligible)
            if all_table_verified:
                return VerificationResult(
                    state="APPROVED",
                    reason_code="VERIFICATION_APPROVED",
                    confidence=0.98,
                    details={
                        "masked_id": profile["masked_id"],
                        "application_name": application_name or eligible[0]["name"],
                        "district": profile["district"],
                        "institution": "Verified via Certificate Registry Tables",
                        "eligible_count": len(eligible),
                        "eligible_names": ", ".join(e["name"] for e in eligible),
                        "deadline": eligible[0]["deadline"],
                        "exam_roll_no": exam_roll_no or "",
                        "evaluations": evaluations,
                    },
                )
            return VerificationResult(
                state="HUMAN_REVIEW",
                reason_code="LOW_CONFIDENCE",
                confidence=0.55,
                details={
                    "masked_id": profile["masked_id"],
                    "application_name": application_name or "Scholarship Verification",
                    "district": profile["district"],
                    "institution": profile["institution"],
                    "wrong_field": next((e["mismatched_field"] for e in evaluations if e.get("mismatched_field")), "student_id"),
                    "exam_roll_no": exam_roll_no or "",
                    "evaluations": evaluations,
                },
            )
        return VerificationResult(
            state="HUMAN_REVIEW",
            reason_code="LOW_CONFIDENCE",
            confidence=0.35,
            details={"masked_id": f"****{student_id[-4:]}", "wrong_field": "student_id", "note": "ID not found in digital registry."},
        )

    score_pct = name_match_score(applicant_name, student["registry_name"])
    match_type, confidence = compare_name(applicant_name, student["registry_name"])
    if simulate_outcome == "mismatch" or match_type != "exact":
        return VerificationResult(
            state="HUMAN_REVIEW",
            reason_code="VERIFICATION_MISMATCH",
            confidence=confidence,
            details={
                "masked_id": student["masked_id"],
                "application_name": application_name or "Scholarship Verification",
                "wrong_field": "applicant_name",
                "input_name": applicant_name,
                "name_match_score": score_pct,
                "district": student["district"],
                "institution": student["institution"],
            },
        )

    effective_profile = {
        **student,
        "state": state or student["state"],
        "district": district or student["district"],
        "category": category.upper() if category else student["category"],
        "annual_income": student["annual_income"] if annual_income is None else annual_income,
        "exam_score": student["exam_score"] if exam_score is None else exam_score,
        "highest_education": highest_education or student.get("highest_education", "12th"),
        "academic_verified": student["academic_verified"] if academic_verified is None else academic_verified,
        "income_cert_valid": student["income_cert_valid"] if income_cert_valid is None else income_cert_valid,
        "domicile_cert_valid": student["domicile_cert_valid"] if domicile_cert_valid is None else domicile_cert_valid,
    }
    evaluations = evaluate_scholarships(effective_profile, scholarship_id=scholarship_id, submitted_codes=submitted_codes)

    mismatched_eval = next((e for e in evaluations if e.get("mismatched_field")), None)
    if mismatched_eval:
        bad_field = mismatched_eval["mismatched_field"]
        return VerificationResult(
            state="HUMAN_REVIEW",
            reason_code="VERIFICATION_MISMATCH",
            confidence=0.62,
            details={
                "masked_id": student["masked_id"],
                "application_name": application_name or mismatched_eval["name"],
                "wrong_field": bad_field,
                "input_name": str(submitted_codes.get(bad_field) or ""),
                "name_match_score": score_pct,
                "district": effective_profile["district"],
                "institution": student["institution"],
                "evaluations": evaluations,
            },
        )

    eligible = [e for e in evaluations if e["status"] == "eligible"]
    almost = [e for e in evaluations if e["status"] == "almost_eligible"]

    if eligible:
        return VerificationResult(
            state="APPROVED",
            reason_code="VERIFICATION_APPROVED",
            confidence=confidence,
            details={
                "masked_id": student["masked_id"],
                "application_name": application_name or eligible[0]["name"],
                "district": effective_profile["district"],
                "institution": student["institution"],
                "eligible_count": len(eligible),
                "eligible_names": ", ".join(e["name"] for e in eligible),
                "deadline": eligible[0]["deadline"],
                "exam_roll_no": exam_roll_no or "",
                "name_match_score": score_pct,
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
                "application_name": application_name or almost[0]["name"],
                "district": effective_profile["district"],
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
            "application_name": application_name or (evaluations[0]["name"] if evaluations else "Scholarship"),
            "district": effective_profile["district"],
            "institution": student["institution"],
            "primary_reason": evaluations[0]["reason"] if evaluations else "No matching scholarship rules.",
            "deadline": evaluations[0]["deadline"] if evaluations else "2026-12-31",
            "evaluations": evaluations,
        },
    )
