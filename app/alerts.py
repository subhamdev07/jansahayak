"""Feature 3: Timely Alert job for students (deadlines) and public citizens (case status)."""

from __future__ import annotations

from datetime import date
from typing import Any

from app import db

ALERT_WINDOWS = (30, 15, 7)


def run_daily_alert_job() -> dict[str, Any]:
    """Evaluate active watchlists and queue non-duplicate SMS/voice alerts."""
    today = date.today()
    active_items = db.list_watchlists(active_only=True)
    sent_alerts: list[dict[str, Any]] = []
    skipped = 0

    for item in active_items:
        alert_tag: str | None = None
        message: str | None = None

        if item["target_type"] == "scholarship":
            sch = db.get_scholarship(item["target_id"])
            if sch:
                deadline_date = date.fromisoformat(sch["deadline"])
                days_left = (deadline_date - today).days
                for window in sorted(ALERT_WINDOWS):
                    if 0 <= days_left <= window:
                        alert_tag = f"DEADLINE_{window}D_{sch['deadline']}"
                        message = (
                            f"Timely Alert ({item['channel'].upper()}): {sch['name']} deadline is in "
                            f"{days_left} day(s) ({sch['deadline']})."
                        )
                        break

        elif item["target_type"] == "case":
            case = db.get_case(item["target_id"])
            if case:
                alert_tag = f"STATUS_{case['state']}"
                message = (
                    f"Timely Alert ({item['channel'].upper()}): Tracking ID {case['tracking_id']} "
                    f"is currently {case['state']} ({case['decision_reason']})."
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

    return {"sent_count": len(sent_alerts), "skipped_count": skipped, "alerts": sent_alerts}
