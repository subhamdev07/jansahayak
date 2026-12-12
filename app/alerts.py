"""Feature 3: Strict rule-based Timely Alert engine (no LLM)."""

from __future__ import annotations

from datetime import date
from typing import Any

from app import db

ALERT_WINDOWS = (3, 7, 15, 30)


def evaluate_alert_rule(
    item: dict[str, Any],
    today: date | None = None,
    *,
    scholarships_by_id: dict[str, dict[str, Any]] | None = None,
    students_by_id: dict[str, dict[str, Any]] | None = None,
    cases_by_id: dict[str, dict[str, Any]] | None = None,
) -> tuple[str | None, str | None]:
    """Evaluate strict deterministic alert rules for a watchlist item."""
    ref_date = today or date.today()
    channel_tag = item["channel"].upper()

    if item["target_type"] == "scholarship":
        target_key = item["target_id"].strip().upper()
        sch = (
            scholarships_by_id.get(target_key)
            if scholarships_by_id is not None
            else db.get_scholarship(item["target_id"])
        )
        if not sch:
            return None, None
        deadline_date = date.fromisoformat(sch["deadline"])
        days_left = (deadline_date - ref_date).days

        if days_left < 0:
            return None, None

        if item["subscriber_type"] == "student":
            sub_key = item["subscriber_id"].strip().upper()
            student = (
                students_by_id.get(sub_key)
                if students_by_id is not None
                else db.get_student(item["subscriber_id"])
            )
        else:
            student = None
        missing_docs: list[str] = []
        if student:
            if not student["academic_verified"]:
                missing_docs.append("Academic Record")
            if not student["income_cert_valid"]:
                missing_docs.append("Income Certificate")
            if not student["domicile_cert_valid"]:
                missing_docs.append("Domicile Certificate")

        for window in ALERT_WINDOWS:
            if days_left <= window:
                if missing_docs:
                    alert_tag = f"MISSING_DOC_{window}D_{sch['deadline']}"
                    message = (
                        f"Timely Alert ({channel_tag}): {sch['name']} closes in {days_left} day(s) "
                        f"({sch['deadline']}). Missing: {', '.join(missing_docs)}."
                    )
                else:
                    alert_tag = f"DEADLINE_{window}D_{sch['deadline']}"
                    message = (
                        f"Timely Alert ({channel_tag}): {sch['name']} deadline is in "
                        f"{days_left} day(s) ({sch['deadline']})."
                    )
                return alert_tag, message

    elif item["target_type"] == "case":
        case_key = item["target_id"].strip().upper()
        case = (
            cases_by_id.get(case_key)
            if cases_by_id is not None
            else db.get_case(item["target_id"])
        )
        if case:
            alert_tag = f"STATUS_{case['state']}"
            message = (
                f"Timely Alert ({channel_tag}): Tracking ID {case['tracking_id']} "
                f"is currently {case['state']} ({case['decision_reason']})."
            )
            return alert_tag, message

    return None, None


def run_daily_alert_job(today: date | None = None) -> dict[str, Any]:
    """Run strict rule-based alert evaluation across active watchlists."""
    active_items = db.list_watchlists(active_only=True)
    if not active_items:
        return {
            "rule_engine": "strict_deterministic_v1",
            "sent_count": 0,
            "skipped_count": 0,
            "alerts": [],
        }

    has_scholarship_items = any(i["target_type"] == "scholarship" for i in active_items)
    scholarships_by_id = (
        {s["scholarship_id"].upper(): s for s in db.list_scholarships()}
        if has_scholarship_items
        else {}
    )
    students_by_id = (
        {st["student_id"].upper(): st for st in db.list_students()}
        if has_scholarship_items and any(i["subscriber_type"] == "student" for i in active_items)
        else {}
    )
    case_ids = [i["target_id"] for i in active_items if i["target_type"] == "case"]
    cases_by_id = db.get_cases_by_ids(case_ids) if case_ids else {}

    sent_alerts: list[dict[str, Any]] = []
    skipped = 0

    for item in active_items:
        alert_tag, message = evaluate_alert_rule(
            item,
            today=today,
            scholarships_by_id=scholarships_by_id,
            students_by_id=students_by_id,
            cases_by_id=cases_by_id,
        )
        if not alert_tag or not message:
            skipped += 1
            continue

        if item.get("last_alert_tag") == alert_tag:
            skipped += 1
            continue

        logged = db.create_alert_log(
            watchlist_id=item["watchlist_id"],
            subscriber_id=item["subscriber_id"],
            subscriber_type=item["subscriber_type"],
            channel=item["channel"],
            alert_tag=alert_tag,
            message=message,
        )
        db.mark_watchlist_alerted(item["watchlist_id"], alert_tag)
        sent_alerts.append(logged)

    return {
        "rule_engine": "strict_deterministic_v1",
        "sent_count": len(sent_alerts),
        "skipped_count": skipped,
        "alerts": sent_alerts,
    }
