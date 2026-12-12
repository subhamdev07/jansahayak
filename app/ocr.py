from __future__ import annotations

import io
import re
from typing import Any

from app import verification


def extract_text_from_image_bytes(image_bytes: bytes) -> tuple[str, str]:
    try:
        from PIL import Image
        import pytesseract

        img = Image.open(io.BytesIO(image_bytes))
        text = pytesseract.image_to_string(img)
        return text.strip(), "pytesseract"
    except Exception:
        return "", "unavailable"


def parse_forgiving_ocr(
    *,
    raw_text: str,
    doc_type: str,
    expected_name: str = "",
) -> dict[str, Any]:
    normalized = re.sub(r"\s+", " ", raw_text.replace("0", "0")).strip()
    upper_text = normalized.upper()

    code_match = re.search(
        r"\b(?:BC|CC|INC|BSE10|CHSE12)-[A-Z0-9]{2,4}-\d{4}-[A-Z0-9]{3,6}\b",
        upper_text,
    )
    roll_match = re.search(r"\b\d{2}[A-Z]{2}\d{6}\b", upper_text)
    dob_match = re.search(r"\b(\d{4}-\d{2}-\d{2}|\d{2}[/-]\d{2}[/-]\d{4})\b", normalized)
    year_match = re.search(r"\b(19\d{2}|20[0-3]\d)\b", normalized)

    income_val: int | None = None
    income_match = re.search(
        r"(?:RS\.?|INR|₹|INCOME[:\s]*)\s*([0-9][0-9,]{3,8})",
        upper_text,
    )
    if income_match:
        digits = income_match.group(1).replace(",", "")
        if digits.isdigit():
            income_val = int(digits)

    name_match = re.search(
        r"(?:NAME|APPLICANT|STUDENT|FATHER|PARENT)[:\s]+([A-Za-z][A-Za-z.\s]{2,50})",
        normalized,
        flags=re.IGNORECASE,
    )
    extracted_name = name_match.group(1).strip() if name_match else ""
    if extracted_name:
        extracted_name = re.split(r"\b(?:DOB|YEAR|INCOME|CERT|ROLL|DISTRICT)\b", extracted_name, flags=re.IGNORECASE)[0].strip()

    score = verification.name_match_score(expected_name, extracted_name) if (expected_name and extracted_name) else 0
    fields_found = sum(
        1
        for val in [
            code_match,
            roll_match,
            dob_match,
            year_match,
            income_val,
            extracted_name,
        ]
        if val is not None and val != ""
    )

    confidence = min(0.88, round(0.32 + 0.12 * fields_found + (0.15 if score >= 80 else 0.0), 2))
    return {
        "doc_type": doc_type,
        "extracted_name": extracted_name or None,
        "detected_code": code_match.group(0) if code_match else None,
        "detected_roll": roll_match.group(0) if roll_match else None,
        "detected_dob": dob_match.group(0) if dob_match else None,
        "detected_year": int(year_match.group(0)) if year_match else None,
        "detected_income": income_val,
        "name_match_score": score,
        "confidence": confidence,
        "requires_human_review": True,
    }
