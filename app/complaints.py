"""Feature 2: Public Complaint Routing using SQLite departments table."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app import db


@dataclass
class ComplaintRoutingResult:
    """Scored department routing decision for any public citizen complaint."""

    state: str
    reason_code: str
    department_name: str
    canonical_category: str
    helpline: str
    sla_hours: int
    confidence: float
    clarification_question: str | None = None
    candidates: list[dict[str, Any]] | None = None


def _pin_matches(pin_code: str, prefixes_str: str) -> bool:
    if not pin_code or not prefixes_str or prefixes_str.strip() == "*":
        return False
    return any(pin_code.startswith(p.strip()) for p in prefixes_str.split(",") if p.strip())


_CODE_MIXED_ALIASES = {
    "pani": "water",
    "paani": "water",
    "nal": "tap",
    "chapakal": "handpump",
    "hand pump": "handpump",
    "bijli": "electricity",
    "bijuli": "electricity",
    "current": "electricity",
    "chawal": "rice",
    "chaur": "rice",
    "rasan": "ration",
    "nala": "drain",
    "naali": "drain",
    "kachra": "garbage",
    "sadak": "road",
}


def _normalize_complaint_text(text: str) -> str:
    lowered = text.lower()
    for alias, canonical in _CODE_MIXED_ALIASES.items():
        if alias in lowered and canonical not in lowered:
            lowered = f"{lowered} {canonical}"
    return lowered


def route_public_complaint(
    *,
    complaint_text: str,
    state: str,
    district: str,
    pin_code: str = "",
    area_type: str = "auto",
) -> ComplaintRoutingResult:
    """Shortlist local departments from SQLite and score the complaint text."""
    all_depts = db.list_departments()
    state_l = state.strip().lower()
    dist_l = district.strip().lower()
    pin_s = pin_code.strip()
    area_l = area_type.strip().lower()

    shortlist = [
        d for d in all_depts
        if d["state"].lower() == state_l
        and (d["district"].lower() == dist_l or d["district"].upper() == "DEFAULT")
    ]
    if not shortlist:
        shortlist = [d for d in all_depts if d["state"].lower() == state_l]

    lowered = _normalize_complaint_text(complaint_text)
    scored: list[tuple[int, dict[str, Any]]] = []
    for dept in shortlist:
        hits = sum(1 for kw in dept["keywords"] if kw in lowered)
        if hits > 0:
            bonus = 2 if pin_s and _pin_matches(pin_s, dept["pin_prefixes"]) else 0
            if area_l in {"urban", "rural"} and dept["area_type"].lower() == area_l:
                bonus += 2
            scored.append((hits + bonus, dept))

    if not scored:
        return ComplaintRoutingResult(
            state="HUMAN_REVIEW",
            reason_code="LOW_CONFIDENCE",
            department_name=f"{district} District Human Triage Desk",
            canonical_category="AMBIGUOUS",
            helpline="181",
            sla_hours=24,
            confidence=0.25,
            candidates=[],
        )

    scored.sort(key=lambda item: item[0], reverse=True)
    top_score, top_dept = scored[0]

    if len(scored) > 1 and scored[1][0] == top_score:
        same_cat = scored[1][1]["canonical_category"] == top_dept["canonical_category"]
        question = (
            f"Multiple {top_dept['canonical_category'].lower().replace('_', ' ')} offices serve {district}. "
            "Enter your 6-digit PIN code or select Urban (home tap) vs Rural (handpump)."
            if same_cat
            else f"Did you mean {top_dept['department_name']} or {scored[1][1]['department_name']}?"
        )
        return ComplaintRoutingResult(
            state="HUMAN_REVIEW",
            reason_code="COMPLAINT_CLARIFY",
            department_name=f"{district} Nodal Triage Desk",
            canonical_category=top_dept["canonical_category"],
            helpline="181",
            sla_hours=24,
            confidence=0.50,
            clarification_question=question,
            candidates=[
                {"department_name": d["department_name"], "score": s}
                for s, d in scored[:3]
            ],
        )

    confidence = min(0.96, round(0.65 + 0.08 * top_score, 2))
    return ComplaintRoutingResult(
        state="ROUTED",
        reason_code="COMPLAINT_ROUTED",
        department_name=top_dept["department_name"],
        canonical_category=top_dept["canonical_category"],
        helpline=top_dept["helpline"],
        sla_hours=int(top_dept["sla_hours"]),
        confidence=confidence,
        candidates=[{"department_name": d["department_name"], "score": s} for s, d in scored[:3]],
    )
