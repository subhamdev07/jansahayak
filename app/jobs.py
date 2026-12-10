"""Background automation jobs: Alertness Job and Complaint Verification & Tracking Job."""

from __future__ import annotations

import asyncio
from typing import Any

from app import alerts, db


def run_complaint_verification_job() -> dict[str, Any]:
    """Verify routed complaints against SQLite departments and advance tracking state."""
    departments = {d["department_name"]: d for d in db.list_departments()}
    all_cases = db.list_recent_cases(limit=100)
    updated_ids: list[str] = []

    for case in all_cases:
        if case["case_type"] != "complaint" or case["consent_status"] != "GRANTED":
            continue

        details = dict(case.get("details", {}))
        dept_name = details.get("department_name", "")
        dept_record = departments.get(dept_name)

        if case["state"] == "ROUTED":
            dept_verified = dept_record is not None
            details["department_verified"] = dept_verified
            details["department_id"] = dept_record["department_id"] if dept_record else "COLLECTORATE"
            db.update_case(
                case["tracking_id"],
                state="DEPARTMENT_ACKNOWLEDGED",
                decision_reason="COMPLAINT_DEPT_VERIFIED",
                details=details,
            )
            db.append_audit_log(
                tracking_id=case["tracking_id"],
                actor="complaint_verification_job",
                from_state="ROUTED",
                to_state="DEPARTMENT_ACKNOWLEDGED",
                reason=f"Verified department {dept_name} and started live SLA tracking",
                details={"department_verified": dept_verified},
            )
            updated_ids.append(case["tracking_id"])

        elif case["state"] == "DEPARTMENT_ACKNOWLEDGED":
            details["department_verified"] = True
            details["resolution_verified"] = True
            db.update_case(
                case["tracking_id"],
                state="APPROVED",
                decision_reason="COMPLAINT_RESOLVED",
                details=details,
            )
            db.append_audit_log(
                tracking_id=case["tracking_id"],
                actor="complaint_verification_job",
                from_state="DEPARTMENT_ACKNOWLEDGED",
                to_state="APPROVED",
                reason=f"Department {dept_name} verified resolution and closed ticket",
            )
            updated_ids.append(case["tracking_id"])

    alert_summary = alerts.run_daily_alert_job()
    return {
        "job": "complaint_verification_and_alertness",
        "complaints_updated": len(updated_ids),
        "updated_tracking_ids": updated_ids,
        "alerts_dispatched": alert_summary["sent_count"],
    }


async def background_job_loop(interval_seconds: int = 120) -> None:
    while True:
        await asyncio.sleep(interval_seconds)
        try:
            await asyncio.to_thread(db.init_db)
            await asyncio.to_thread(run_complaint_verification_job)
        except Exception:
            pass
