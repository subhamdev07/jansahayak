from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass
from typing import Any

from app import db

try:
    from sarvamai import SarvamAI
except ImportError:
    SarvamAI = None

_SEVERITY_LEVELS = ["trivial", "minor", "moderate", "major", "critical"]

_CATEGORY_CONTEXT_HINTS: dict[str, str] = {
    "ELECTRICITY": "Power cut, low voltage, sparking wire, transformer fault, or water motor/pump not running due to no electricity",
    "WATER_SUPPLY": "Broken water pipe, no municipal tap water, handpump/tubewell mechanical fault, or dirty drinking water when electricity is normal",
    "ROAD_SANITATION": "Damaged road, blocked drain/naali, garbage collection delay, or street waterlogging",
    "RATION_PDS": "Ration card issue, PDS dealer closed, missing rice/wheat quota, or e-POS biometric issue",
}

_PIN_ZONES: list[dict[str, Any]] = [
    {"state": "Odisha", "district": "Khordha", "pin_code": "751001", "area_type": "urban", "locality": "Unit-1 / Central Bhubaneswar", "lat": 20.2706, "lng": 85.8334},
    {"state": "Odisha", "district": "Khordha", "pin_code": "751007", "area_type": "urban", "locality": "Saheed Nagar, Bhubaneswar", "lat": 20.2896, "lng": 85.8458},
    {"state": "Odisha", "district": "Khordha", "pin_code": "751024", "area_type": "urban", "locality": "Patia / Chandrasekharpur, Bhubaneswar", "lat": 20.3490, "lng": 85.8180},
    {"state": "Odisha", "district": "Khordha", "pin_code": "752055", "area_type": "rural", "locality": "Khordha Rural Block", "lat": 20.1822, "lng": 85.6164},
    {"state": "Odisha", "district": "Cuttack", "pin_code": "753001", "area_type": "urban", "locality": "Buxi Bazar / Badambadi, Cuttack", "lat": 20.4625, "lng": 85.8830},
    {"state": "Odisha", "district": "Puri", "pin_code": "752001", "area_type": "urban", "locality": "Puri Town", "lat": 19.8135, "lng": 85.8312},
    {"state": "West Bengal", "district": "Kolkata", "pin_code": "700001", "area_type": "urban", "locality": "BBD Bagh / Central Kolkata", "lat": 22.5726, "lng": 88.3639},
    {"state": "West Bengal", "district": "South 24 Parganas", "pin_code": "743312", "area_type": "rural", "locality": "Baruipur Rural Block", "lat": 22.3563, "lng": 88.4316},
    {"state": "Bihar", "district": "Patna", "pin_code": "800001", "area_type": "urban", "locality": "Patna Municipal Zone", "lat": 25.6127, "lng": 85.1589},
    {"state": "Bihar", "district": "Patna", "pin_code": "801103", "area_type": "rural", "locality": "Bihta Rural Block, Patna", "lat": 25.5542, "lng": 84.8691},
]


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def resolve_location_from_coords(lat: float, lng: float, max_km: float = 60.0) -> dict[str, Any]:
    """Resolve GPS coordinates locally to the nearest seeded PIN/ward zone without external APIs."""
    ranked = sorted(
        ((round(_haversine_km(lat, lng, z["lat"], z["lng"]), 2), z) for z in _PIN_ZONES),
        key=lambda item: item[0],
    )
    dist_km, best = ranked[0]
    matched = dist_km <= max_km
    return {
        "matched": matched,
        "source": "local_haversine",
        "distance_km": dist_km,
        "state": best["state"] if matched else None,
        "district": best["district"] if matched else None,
        "pin_code": best["pin_code"] if matched else None,
        "area_type": best["area_type"] if matched else "auto",
        "locality": best["locality"] if matched else None,
        "nearest_suggestion": {
            "state": best["state"],
            "district": best["district"],
            "pin_code": best["pin_code"],
            "locality": best["locality"],
            "distance_km": dist_km,
        },
        "message": (
            f"Detected {best['locality']} ({best['district']}, PIN {best['pin_code']}, ~{dist_km} km)"
            if matched
            else f"GPS is ~{dist_km} km from nearest seeded zone ({best['district']} {best['pin_code']}). Enter State/District/PIN manually."
        ),
    }


@dataclass
class ComplaintRoutingResult:
    state: str
    reason_code: str
    department_name: str
    canonical_category: str
    helpline: str
    sla_hours: int
    confidence: float
    clarification_question: str | None = None
    candidates: list[dict[str, Any]] | None = None
    urgent: bool = False
    severity: str = "moderate"
    decision_source: str = "rule_fallback"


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
    "taar": "wire",
    "तार": "wire",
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


def _sanitize_complaint_for_ai(text: str) -> str:
    return re.sub(r"\b\d{10,14}\b", "[REDACTED_NUMBER]", text).strip()


def _extract_severity_label(sev_ans: Any) -> str:
    if sev_ans is None:
        return "moderate"
    probs = dict(getattr(sev_ans, "probabilities", {}) or {})
    legend = dict(getattr(sev_ans, "legend", {}) or {})
    if probs:
        top_key = max(probs.items(), key=lambda item: float(item[1]))[0]
        if str(top_key) in legend:
            return str(legend[str(top_key)])
        if str(top_key) in _SEVERITY_LEVELS:
            return str(top_key)
    raw_score = getattr(sev_ans, "score", None)
    if isinstance(raw_score, (int, float)):
        idx = max(0, min(len(_SEVERITY_LEVELS) - 1, int(round(float(raw_score))) - 1))
        return _SEVERITY_LEVELS[idx]
    return "moderate"


def _route_with_sarvam_clef(
    *,
    complaint_text: str,
    state: str,
    district: str,
    pin_code: str,
    area_type: str,
    shortlist: list[dict[str, Any]],
) -> ComplaintRoutingResult | None:
    api_key = (os.getenv("SARVAM_API_KEY") or "").strip()
    if not api_key or api_key == "YOUR_SARVAM_API_KEY" or SarvamAI is None or not shortlist:
        return None

    dept_by_id = {d["department_id"]: d for d in shortlist}
    dept_criteria = {
        d["department_id"]: (
            f"{d['department_name']} | Category: {d['canonical_category']} | "
            f"Area: {d['area_type']} | PIN prefixes: {d['pin_prefixes']} | "
            f"Handles: {_CATEGORY_CONTEXT_HINTS.get(d['canonical_category'], d['canonical_category'])}"
        )
        for d in shortlist
    }
    dept_criteria["AMBIGUOUS_NEED_CLARIFICATION"] = (
        "Complaint lacks enough detail or needs Urban vs Rural / PIN disambiguation"
    )

    sanitized_text = _sanitize_complaint_for_ai(complaint_text)
    model_name = (os.getenv("SARVAM_DECISION_MODEL") or "clef").strip() or "clef"

    try:
        client = SarvamAI(api_subscription_key=api_key)
        response = client.decisions.create(
            model=model_name,
            state=(
                f"State: {state} | District: {district} | "
                f"PIN: {pin_code or 'not provided'} | Area: {area_type} | "
                f"Citizen Complaint: {sanitized_text}"
            ),
            questions={
                "urgent": {
                    "type": "noul",
                    "instructions": "Is this urgent?",
                },
                "department": {
                    "type": "choice",
                    "instructions": (
                        "Identify the root-cause local department from the citizen's regional or indirect description "
                        "(e.g., if a water motor/pump is not starting due to power cut or low voltage, route to Electricity; "
                        "if pipe/handpump is physically broken, route to Water Supply; if location/area is unclear, pick AMBIGUOUS_NEED_CLARIFICATION)."
                    ),
                    "criteria": dept_criteria,
                },
                "severity": {
                    "type": "score",
                    "instructions": "Rate the severity.",
                    "criteria": _SEVERITY_LEVELS,
                },
            },
        )
        answers = response.answers or {}
    except Exception:
        return None

    urgent_ans = answers.get("urgent")
    urgent = float(getattr(urgent_ans, "noul", 0.0) or 0.0) > 0.5
    severity = _extract_severity_label(answers.get("severity"))

    dept_ans = answers.get("department")
    if dept_ans is None:
        return None
    chosen_id = str(getattr(dept_ans, "choice", "") or "")
    conf = float(getattr(dept_ans, "confidence", 0.0) or 0.0)
    probs = dict(getattr(dept_ans, "probabilities", {}) or {})

    ranked_depts = sorted(
        [(float(probs.get(d["department_id"], 0.0)), d) for d in shortlist],
        key=lambda item: item[0],
        reverse=True,
    )
    candidates = [
        {"department_name": d["department_name"], "score": round(p, 3)}
        for p, d in ranked_depts[:3]
    ]

    pin_s = pin_code.strip()
    area_l = area_type.strip().lower()
    if (
        len(ranked_depts) > 1
        and not pin_s
        and area_l == "auto"
        and ranked_depts[0][1]["canonical_category"] == ranked_depts[1][1]["canonical_category"]
        and abs(ranked_depts[0][0] - ranked_depts[1][0]) < 0.25
    ):
        cat = ranked_depts[0][1]["canonical_category"].lower().replace("_", " ")
        return ComplaintRoutingResult(
            state="HUMAN_REVIEW",
            reason_code="COMPLAINT_CLARIFY",
            department_name=f"{district} Nodal Triage Desk",
            canonical_category=ranked_depts[0][1]["canonical_category"],
            helpline="181",
            sla_hours=24,
            confidence=round(conf, 2),
            clarification_question=(
                f"Multiple {cat} offices serve {district}. "
                "Enter your 6-digit PIN code or select Urban (home tap) vs Rural (handpump)."
            ),
            candidates=candidates,
            urgent=urgent,
            severity=severity,
            decision_source="sarvam_clef",
        )

    if chosen_id == "AMBIGUOUS_NEED_CLARIFICATION" or chosen_id not in dept_by_id or conf < 0.60:
        top_dept = ranked_depts[0][1] if ranked_depts else shortlist[0]
        return ComplaintRoutingResult(
            state="HUMAN_REVIEW",
            reason_code="COMPLAINT_CLARIFY",
            department_name=f"{district} District Human Triage Desk",
            canonical_category=top_dept["canonical_category"],
            helpline="181",
            sla_hours=24,
            confidence=round(conf, 2),
            clarification_question=(
                f"Please clarify your issue location or 6-digit PIN code in {district} "
                "so we route this to the exact local office."
            ),
            candidates=candidates,
            urgent=urgent,
            severity=severity,
            decision_source="sarvam_clef",
        )

    chosen = dept_by_id[chosen_id]
    return ComplaintRoutingResult(
        state="ROUTED",
        reason_code="COMPLAINT_ROUTED",
        department_name=chosen["department_name"],
        canonical_category=chosen["canonical_category"],
        helpline=chosen["helpline"],
        sla_hours=int(chosen["sla_hours"]),
        confidence=round(conf, 2),
        candidates=candidates,
        urgent=urgent,
        severity=severity,
        decision_source="sarvam_clef",
    )


def route_public_complaint(
    *,
    complaint_text: str,
    state: str,
    district: str,
    pin_code: str = "",
    area_type: str = "auto",
) -> ComplaintRoutingResult:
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

    sarvam_result = _route_with_sarvam_clef(
        complaint_text=complaint_text,
        state=state,
        district=district,
        pin_code=pin_s,
        area_type=area_l,
        shortlist=shortlist,
    )
    if sarvam_result is not None:
        return sarvam_result

    lowered = _normalize_complaint_text(complaint_text)
    scored: list[tuple[int, dict[str, Any]]] = []
    for dept in shortlist:
        hits = sum(1 for kw in dept["keywords"] if kw in lowered)
        if hits > 0:
            bonus = 2 if pin_s and _pin_matches(pin_s, dept["pin_prefixes"]) else 0
            if area_l in {"urban", "rural"} and dept["area_type"].lower() == area_l:
                bonus += 2
            scored.append((hits + bonus, dept))

    urgent_rule = any(kw in lowered for kw in ("wire", "transformer", "electric", "fire", "drinking", "टूटा", "तूट", "broken", "ବିଜୁଳି"))
    severity_rule = "major" if urgent_rule else "moderate"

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
            urgent=urgent_rule,
            severity=severity_rule,
            decision_source="rule_fallback",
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
            urgent=urgent_rule,
            severity=severity_rule,
            decision_source="rule_fallback",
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
        urgent=urgent_rule,
        severity=severity_rule,
        decision_source="rule_fallback",
    )
