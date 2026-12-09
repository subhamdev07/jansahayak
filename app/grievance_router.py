"""Two-stage regional grievance classifier and PIN/zone department router for Jan Sahayak."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEPARTMENTS_CSV = Path(__file__).resolve().parent.parent / "data" / "departments.csv"

CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "WATER_SUPPLY": [
        "water", "pipe", "tap", "drinking", "handpump", "tubewell", "borewell", "drainage",
        "पानी", "जल", "नल", "हैंडपंप", "पीने", "पाइप",
        "ପାଣି", "ଜଳ", "ନଳ", "ନଳକୂପ",
        "জল", "পানি", "কল", "নলকূপ",
        "paani", "pani", "nal", "jal",
    ],
    "ELECTRICITY": [
        "electricity", "power", "current", "transformer", "meter", "outage", "wire", "bill",
        "बिजली", "लाइट", "ट्रांसफार्मर", "मीटर", "कटौती", "तार",
        "ବିଜୁଳି", "ବିଦ୍ୟୁତ", "ଟ୍ରାନ୍ସଫର୍ମର", "ମିଟର", "ଲାଇନ",
        "বিদ্যুৎ", "কারেন্ট", "মিটার", "ট্রান্সফরমার",
        "bijli", "bijuli", "batti", "light",
    ],
    "RATION_PDS": [
        "ration", "pds", "rice", "wheat", "kerosene", "dealer", "card", "food",
        "राशन", "चावल", "गेहूं", "डीलर", "कार्ड", "अनाज",
        "ରାସନ", "ଚାଉଳ", "ଗହମ", "ଡିଲର", "କାର୍ଡ",
        "রেশন", "চাল", "গম", "ডিলার", "কার্ড",
        "rashan", "chawal", "chaula",
    ],
    "SCHOLARSHIP_CERTIFICATE": [
        "scholarship", "caste", "income", "domicile", "certificate", "stipend", "portal",
        "छात्रवृत्ति", "जाति", "आय", "निवास", "प्रमाण",
        "ବୃତ୍ତି", "ଜାତି", "ଆୟ", "ବାସିନ୍ଦା", "ପ୍ରମାଣପତ୍ର",
        "বৃত্তি", "জাতি", "আয়", "সার্টিফিকেট",
        "brutti", "jati", "pramanpatra",
    ],
    "ROAD_SANITATION": [
        "road", "pothole", "garbage", "street", "drain", "cleaning", "streetlight",
        "सड़क", "गड्ढा", "कचरा", "नाली", "सफाई", "स्ट्रीटलाइट",
        "ରାସ୍ତା", "ଅଳିଆ", "ନାଳ", "ସଫେଇ",
        "রাস্তা", "আবর্জনা", "নর্দমা", "পরিষ্কার",
        "sadak", "rasta", "kachra", "nala",
    ],
}

CONFIDENCE_THRESHOLD = 0.60


@dataclass
class RoutingResult:
    """Resolved canonical category, regional department, and human-handoff decision."""

    canonical_category: str
    confidence: float
    department_name: str
    helpline: str
    sla_hours: int
    resolution_scope: str
    needs_human_review: bool
    matched_keywords: list[str]
    clarification_question: str | None = None


def load_department_table() -> list[dict[str, str]]:
    """Load regional department mappings from data/departments.csv."""
    with DEPARTMENTS_CSV.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def classify_complaint(text: str) -> tuple[str, float, list[str]]:
    """Classify multilingual voice/text complaint into a canonical category."""
    lowered = text.lower()
    scores: dict[str, list[str]] = {}

    for category, keywords in CATEGORY_KEYWORDS.items():
        hits = [kw for kw in keywords if kw in lowered]
        if hits:
            scores[category] = hits

    if not scores:
        return "AMBIGUOUS", 0.25, []

    ranked = sorted(scores.items(), key=lambda item: len(item[1]), reverse=True)
    top_cat, top_hits = ranked[0]

    if len(ranked) > 1 and len(ranked[1][1]) == len(top_hits):
        return top_cat, 0.50, top_hits

    confidence = min(0.96, 0.65 + 0.10 * (len(top_hits) - 1))
    return top_cat, round(confidence, 2), top_hits


def _pin_matches(pin_code: str, prefixes_str: str) -> bool:
    if not pin_code or not prefixes_str or prefixes_str.strip() == "*":
        return False
    prefixes = [p.strip() for p in prefixes_str.split(",") if p.strip()]
    return any(pin_code.startswith(p) for p in prefixes)


def resolve_department(
    *,
    category: str,
    state: str,
    district: str,
    pin_code: str = "",
    area_type: str = "auto",
) -> dict[str, Any]:
    """Resolve the exact local department using PIN code, urban/rural zone, or state default."""
    rows = load_department_table()
    state_norm = state.strip().lower()
    district_norm = district.strip().lower()
    pin_norm = pin_code.strip()
    area_norm = area_type.strip().lower()

    district_rows = [
        row
        for row in rows
        if row["canonical_category"] == category
        and row["state"].strip().lower() == state_norm
        and row["district"].strip().lower() == district_norm
    ]

    if pin_norm:
        for row in district_rows:
            if _pin_matches(pin_norm, row.get("pin_prefixes", "")):
                return {**row, "resolution_scope": f"pin_exact ({row['area_type']})"}

    if area_norm in {"urban", "rural"}:
        for row in district_rows:
            if row.get("area_type", "").strip().lower() == area_norm:
                return {**row, "resolution_scope": f"area_type ({area_norm})"}

    urban_or_rural = [
        row for row in district_rows if row.get("area_type", "").strip().lower() in {"urban", "rural"}
    ]
    if len(urban_or_rural) > 1 and area_norm == "auto":
        return {
            "department_name": f"{district} Nodal Water/Civic Triage Desk",
            "helpline": "181",
            "sla_hours": "24",
            "resolution_scope": "needs_area_clarification",
            "needs_clarification": True,
            "clarification_question": (
                f"Multiple departments serve {district}. Enter your 6-digit PIN code or choose "
                "Urban (home tap / municipal) vs Rural (village handpump / block)."
            ),
        }

    for row in district_rows:
        return {**row, "resolution_scope": "district_exact"}

    for row in rows:
        if (
            row["canonical_category"] == category
            and row["state"].strip().lower() == state_norm
            and row["district"].strip().upper() == "DEFAULT"
        ):
            return {**row, "resolution_scope": "state_default"}

    return {
        "department_name": f"{district} District Collectorate Grievance Cell",
        "helpline": "181",
        "sla_hours": "72",
        "resolution_scope": "collectorate_fallback",
    }


def route_grievance(
    *,
    complaint_text: str,
    state: str = "Odisha",
    district: str = "Khordha",
    pin_code: str = "",
    area_type: str = "auto",
) -> RoutingResult:
    """Classify a regional complaint and route it to the area's exact department."""
    category, confidence, matched = classify_complaint(complaint_text)

    if category == "AMBIGUOUS" or confidence < CONFIDENCE_THRESHOLD:
        return RoutingResult(
            canonical_category=category,
            confidence=confidence,
            department_name=f"{district} District Human Triage Desk",
            helpline="181",
            sla_hours=24,
            resolution_scope="human_review_fallback",
            needs_human_review=True,
            matched_keywords=matched,
        )

    dept = resolve_department(
        category=category,
        state=state,
        district=district,
        pin_code=pin_code,
        area_type=area_type,
    )
    needs_clarification = bool(dept.get("needs_clarification"))
    return RoutingResult(
        canonical_category=category,
        confidence=confidence,
        department_name=dept["department_name"],
        helpline=dept["helpline"],
        sla_hours=int(dept["sla_hours"]),
        resolution_scope=dept["resolution_scope"],
        needs_human_review=needs_clarification,
        matched_keywords=matched,
        clarification_question=dept.get("clarification_question"),
    )
