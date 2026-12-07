"""End-to-end tests for HaqSetu API, consent gate, and failure recovery."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db_file = tmp_path / "test_haqsetu.db"
    monkeypatch.setenv("HAQSETU_DB_PATH", str(db_file))
    with TestClient(app) as test_client:
        yield test_client


def test_happy_path_and_audit_log(client: TestClient) -> None:
    res = client.post(
        "/api/cases",
        json={
            "applicant_id": "STU-1001",
            "applicant_name": "Ramesh Kumar Mohanty",
            "scheme_id": "ODISHA_POST_MATRIC",
            "language": "or",
            "channel": "web",
            "consent_granted": True,
            "idempotency_key": "happy-1",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["state"] == "COMPLETED"
    assert body["decision_reason"] == "ELIGIBLE_VERIFIED"
    assert "ଶୁଭ ଖବର" in body["plain_message"]
    assert len(body["audit_logs"]) == 2
    assert body["audit_logs"][0]["to_state"] == "CONSENT_GIVEN"
    assert body["audit_logs"][1]["to_state"] == "COMPLETED"


def test_consent_is_compulsory(client: TestClient) -> None:
    res = client.post(
        "/api/cases",
        json={
            "applicant_id": "STU-1001",
            "applicant_name": "Ramesh Kumar Mohanty",
            "consent_granted": False,
        },
    )
    assert res.status_code == 400
    assert "consent" in res.json()["detail"].lower()


def test_idempotency_prevents_duplicate_on_network_drop(client: TestClient) -> None:
    payload = {
        "applicant_id": "STU-1001",
        "applicant_name": "Ramesh Kumar Mohanty",
        "consent_granted": True,
        "idempotency_key": "drop-retry-42",
    }
    first = client.post("/api/cases", json=payload).json()
    second = client.post("/api/cases", json=payload).json()
    assert first["tracking_id"] == second["tracking_id"]
    assert first["idempotency_replay"] is False
    assert second["idempotency_replay"] is True


def test_api_timeout_and_retry_recovery(client: TestClient) -> None:
    res = client.post(
        "/api/cases",
        json={
            "applicant_id": "STU-1001",
            "applicant_name": "Ramesh Kumar Mohanty",
            "consent_granted": True,
            "simulate_failure": "timeout",
            "language": "hi",
        },
    )
    assert res.status_code == 200
    pending = res.json()
    assert pending["state"] == "VERIFICATION_PENDING"
    assert pending["decision_reason"] == "API_TIMEOUT"

    retry = client.post(
        f"/api/cases/{pending['tracking_id']}/retry",
        json={"simulate_failure": "normal"},
    )
    assert retry.status_code == 200
    recovered = retry.json()
    assert recovered["state"] == "COMPLETED"
    assert recovered["decision_reason"] == "ELIGIBLE_VERIFIED"


def test_partial_name_routes_to_human_review_and_approval(client: TestClient) -> None:
    res = client.post(
        "/api/cases",
        json={
            "applicant_id": "STU-1002",
            "applicant_name": "Sita Devi Panda",
            "consent_granted": True,
        },
    )
    assert res.status_code == 200
    case = res.json()
    assert case["state"] == "HUMAN_REVIEW"
    assert case["decision_reason"] == "NAME_INITIAL_PARTIAL_MATCH"

    queue = client.get("/api/review-queue").json()["review_queue"]
    assert any(item["tracking_id"] == case["tracking_id"] for item in queue)

    review = client.post(
        f"/api/cases/{case['tracking_id']}/review",
        json={
            "officer_id": "OFF-ODISHA-01",
            "decision": "approve",
            "note": "Verified middle initial against college register",
        },
    )
    assert review.status_code == 200
    assert review.json()["state"] == "COMPLETED"


def test_consent_withdrawal_blocks_retry(client: TestClient) -> None:
    created = client.post(
        "/api/cases",
        json={
            "applicant_id": "STU-1001",
            "applicant_name": "Ramesh Kumar Mohanty",
            "consent_granted": True,
            "simulate_failure": "timeout",
        },
    ).json()
    tid = created["tracking_id"]

    withdrawn = client.post(
        f"/api/cases/{tid}/consent/withdraw",
        json={"actor": "citizen", "reason": "No longer wish to share data"},
    )
    assert withdrawn.status_code == 200
    assert withdrawn.json()["state"] == "CONSENT_WITHDRAWN"
    assert withdrawn.json()["consent_status"] == "WITHDRAWN"

    retry = client.post(f"/api/cases/{tid}/retry", json={"simulate_failure": "normal"})
    assert retry.status_code == 400


def test_assisted_mode_requires_operator_id(client: TestClient) -> None:
    res = client.post(
        "/api/cases",
        json={
            "applicant_id": "STU-1001",
            "applicant_name": "Ramesh Kumar Mohanty",
            "channel": "assisted",
            "consent_granted": True,
        },
    )
    assert res.status_code == 400


def test_sms_gateway_check_and_status(client: TestClient) -> None:
    res = client.post(
        "/api/sms",
        json={
            "phone_number": "+91-9876543210",
            "message": "CHECK STU-1001 Ramesh Kumar Mohanty CONSENT",
            "language": "en",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["case"]["state"] == "COMPLETED"
    tid = body["case"]["tracking_id"]

    status_res = client.post(
        "/api/sms",
        json={"phone_number": "+91-9876543210", "message": f"STATUS {tid}"},
    )
    assert status_res.status_code == 200
    assert tid in status_res.json()["reply"]


def test_kalahandi_sms_and_alternate_scheme_recommendation(client: TestClient) -> None:
    sms_res = client.post(
        "/api/sms",
        json={
            "phone_number": "+91-9111111111",
            "message": "CHECK STU-1005 Harihar Majhi CONSENT",
            "language": "or",
        },
    )
    assert sms_res.status_code == 200
    assert sms_res.json()["case"]["state"] == "COMPLETED"
    assert sms_res.json()["case"]["summary"]["district"] == "Kalahandi"

    income_res = client.post(
        "/api/cases",
        json={
            "applicant_id": "STU-1003",
            "applicant_name": "Bikash Nayak",
            "scheme_id": "ODISHA_POST_MATRIC",
            "consent_granted": True,
        },
    )
    assert income_res.status_code == 200
    body = income_res.json()
    assert body["state"] == "HUMAN_REVIEW"
    assert body["summary"]["recommended_scheme"] == "Odisha Merit-cum-Means Scholarship"
    assert "Odisha Merit-cum-Means Scholarship" in body["plain_message"]
