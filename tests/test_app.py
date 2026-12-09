"""End-to-end tests for Jan Sahayak (Shared Layer + Features 1, 2, 3)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db_file = tmp_path / "test_jan_sahayak.db"
    monkeypatch.setenv("JAN_SAHAYAK_DB_PATH", str(db_file))
    with TestClient(app) as test_client:
        yield test_client


def test_feature1_multi_scholarship_verification_and_masked_id(client: TestClient) -> None:
    res = client.post(
        "/api/verifications",
        json={
            "student_id": "STU-1001",
            "applicant_name": "Ramesh Kumar Mohanty",
            "language": "or",
            "consent_granted": True,
            "idempotency_key": "ver-1001",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["tracking_id"].startswith("VER-")
    assert body["state"] == "APPROVED"
    assert body["details"]["masked_id"] == "****1001"
    assert len(body["details"]["evaluations"]) == 3
    assert len(body["audit_logs"]) == 2


def test_feature1_mismatch_flags_wrong_field_and_human_review(client: TestClient) -> None:
    res = client.post(
        "/api/verifications",
        json={
            "student_id": "STU-1002",
            "applicant_name": "Sita Devi Panda",
            "consent_granted": True,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["state"] == "HUMAN_REVIEW"
    assert body["details"]["wrong_field"] == "applicant_name"

    rev = client.post(
        f"/api/cases/{body['tracking_id']}/review",
        json={"officer_id": "OFF-01", "decision": "approve", "note": "Middle initial verified"},
    )
    assert rev.status_code == 200
    assert rev.json()["state"] == "APPROVED"


def test_feature1_timeout_and_idempotent_retry(client: TestClient) -> None:
    payload = {
        "student_id": "STU-1001",
        "applicant_name": "Ramesh Kumar Mohanty",
        "consent_granted": True,
        "idempotency_key": "net-drop-1",
        "simulate_outcome": "timeout",
    }
    first = client.post("/api/verifications", json=payload).json()
    second = client.post("/api/verifications", json=payload).json()
    assert first["tracking_id"] == second["tracking_id"]
    assert second["idempotency_replay"] is True
    assert first["state"] == "VERIFICATION_PENDING"

    recovered = client.post(
        f"/api/cases/{first['tracking_id']}/retry",
        json={"simulate_outcome": "auto"},
    ).json()
    assert recovered["state"] == "APPROVED"


def test_feature2_public_complaint_routing_distinct_tracking_id(client: TestClient) -> None:
    urban = client.post(
        "/api/complaints",
        json={
            "citizen_name": "Subham Moharana",
            "state": "Odisha",
            "district": "Khordha",
            "pin_code": "751001",
            "language": "hi",
            "complaint_text": "हमारे वार्ड में पानी का पाइप टूटा है",
            "consent_granted": True,
        },
    ).json()
    rural = client.post(
        "/api/complaints",
        json={
            "citizen_name": "Harihar Majhi",
            "state": "Odisha",
            "district": "Khordha",
            "pin_code": "752055",
            "language": "hi",
            "complaint_text": "गाँव में हैंडपंप खराब है",
            "consent_granted": True,
        },
    ).json()
    assert urban["tracking_id"].startswith("CMP-")
    assert rural["tracking_id"].startswith("CMP-")
    assert "WATCO" in urban["details"]["department_name"]
    assert "RWSS" in rural["details"]["department_name"]


def test_feature2_ambiguous_complaint_asks_clarification(client: TestClient) -> None:
    res = client.post(
        "/api/complaints",
        json={
            "citizen_name": "Test Citizen",
            "state": "Odisha",
            "district": "Khordha",
            "complaint_text": "पानी की समस्या है",
            "consent_granted": True,
        },
    ).json()
    assert res["state"] == "HUMAN_REVIEW"
    assert res["details"]["clarification_question"] is not None


def test_feature3_timely_alert_for_students_and_public_with_frequency_cap(client: TestClient) -> None:
    sub_student = client.post(
        "/api/watchlists",
        json={
            "subscriber_id": "STU-1001",
            "subscriber_type": "student",
            "target_type": "scholarship",
            "target_id": "ODISHA_POST_MATRIC",
            "channel": "sms",
            "consent_granted": True,
        },
    )
    assert sub_student.status_code == 200

    cmp_case = client.post(
        "/api/complaints",
        json={
            "citizen_name": "Public User",
            "state": "Odisha",
            "district": "Khordha",
            "pin_code": "751001",
            "complaint_text": "water pipe broken",
            "consent_granted": True,
        },
    ).json()
    sub_public = client.post(
        "/api/watchlists",
        json={
            "subscriber_id": "PUB-0000",
            "subscriber_type": "public",
            "target_type": "case",
            "target_id": cmp_case["tracking_id"],
            "channel": "voice",
            "consent_granted": True,
        },
    )
    assert sub_public.status_code == 200

    first_run = client.post("/api/alerts/run").json()
    assert first_run["sent_count"] == 2

    second_run = client.post("/api/alerts/run").json()
    assert second_run["sent_count"] == 0
    assert second_run["skipped_count"] == 2

    wid = sub_student.json()["watchlist"]["watchlist_id"]
    opt_out = client.post(f"/api/watchlists/{wid}/opt-out").json()
    assert opt_out["watchlist"]["opted_out"] == 1


def test_consent_compulsory_and_withdrawal(client: TestClient) -> None:
    denied = client.post(
        "/api/verifications",
        json={"student_id": "STU-1001", "applicant_name": "Ramesh Kumar Mohanty", "consent_granted": False},
    )
    assert denied.status_code == 400

    created = client.post(
        "/api/verifications",
        json={
            "student_id": "STU-1001",
            "applicant_name": "Ramesh Kumar Mohanty",
            "consent_granted": True,
            "simulate_outcome": "timeout",
        },
    ).json()
    withdrawn = client.post(
        f"/api/cases/{created['tracking_id']}/consent/withdraw",
        json={"actor": "citizen", "reason": "Stop checks"},
    ).json()
    assert withdrawn["state"] == "CONSENT_WITHDRAWN"
    retry = client.post(f"/api/cases/{created['tracking_id']}/retry", json={"simulate_outcome": "auto"})
    assert retry.status_code == 400


def test_sms_gateway_commands(client: TestClient) -> None:
    res = client.post(
        "/api/sms",
        json={"message": "CHECK STU-1005 Harihar Majhi CONSENT", "language": "en"},
    ).json()
    assert res["case"]["state"] == "APPROVED"
    tid = res["case"]["tracking_id"]
    status = client.post("/api/sms", json={"message": f"STATUS {tid}"}).json()
    assert tid in status["reply"]
