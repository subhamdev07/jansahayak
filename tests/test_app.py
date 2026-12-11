"""End-to-end tests for Jan Sahayak (Shared Layer + Features 1, 2, 3)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import security
from app.main import app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db_file = tmp_path / "test_jan_sahayak.db"
    monkeypatch.setenv("JAN_SAHAYAK_DB_PATH", str(db_file))
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    security._RATE_BUCKETS.clear()
    with TestClient(app) as test_client:
        yield test_client


def _login_student(client: TestClient, identifier: str, password: str = "pass1234") -> None:
    res = client.post("/api/student/login", json={"identifier": identifier, "password": password})
    assert res.status_code == 200


def test_feature1_multi_scholarship_verification_and_masked_id(client: TestClient) -> None:
    _login_student(client, "20260000001001")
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
    assert body["boolean_status"]["verified_or_routed"] is True
    assert body["boolean_status"]["consent_active"] is True
    assert len(body["roadmap_stages"]) == 5
    assert all(stage["status"] == "done" for stage in body["roadmap_stages"])
    assert len(body["details"]["evaluations"]) == 12
    assert len(body["audit_logs"]) == 2


def test_feature1_mismatch_flags_wrong_field_and_human_review(client: TestClient) -> None:
    _login_student(client, "20260000001002")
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
    assert body["roadmap_stages"][3]["status"] == "active"
    assert "With Officer" in body["roadmap_stages"][3]["subtitle"]
    assert body["roadmap_stages"][4]["status"] == "pending"

    student_rev = client.post(
        f"/api/cases/{body['tracking_id']}/review",
        json={"decision": "approve", "note": "Student cannot review own case"},
    )
    assert student_rev.status_code == 403

    unauth_client = TestClient(app)
    assert unauth_client.post(
        f"/api/cases/{body['tracking_id']}/review",
        json={"decision": "approve", "note": "Unauthenticated attempt"},
    ).status_code == 401

    off_login = client.post("/api/officer/login", json={"officer_id": "OFF-01", "password": "Officer@2026"})
    assert off_login.status_code == 200

    rev = client.post(
        f"/api/cases/{body['tracking_id']}/review",
        json={"officer_id": "SPOOFED-ID", "decision": "approve", "note": "Middle initial verified"},
    )
    assert rev.status_code == 200
    assert rev.json()["state"] == "APPROVED"
    assert rev.json()["details"]["officer_id"] == "OFF-01"


def test_feature1_timeout_and_idempotent_retry(client: TestClient) -> None:
    _login_student(client, "20260000001001")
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
    assert urban["roadmap_stages"][2]["status"] == "done"
    assert urban["roadmap_stages"][3]["status"] == "active"
    assert urban["roadmap_stages"][4]["status"] == "pending"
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

    alerts_state = client.get("/api/alerts").json()
    assert len(alerts_state["alerts"]) >= 2

    assert client.post("/api/alerts/run").status_code == 401
    assert client.post("/api/officer/login", json={"officer_id": "OFF-01", "password": "Officer@2026"}).status_code == 200

    second_run = client.post("/api/alerts/run").json()
    assert second_run["sent_count"] == 0
    assert second_run["skipped_count"] >= 2

    wid = sub_student.json()["watchlist"]["watchlist_id"]
    opt_out = client.post(f"/api/watchlists/{wid}/opt-out").json()
    assert opt_out["watchlist"]["opted_out"] == 1


def test_consent_compulsory_and_withdrawal(client: TestClient) -> None:
    _login_student(client, "20260000001001")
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


def test_user_entered_eligibility_inputs_and_recent_cases_list(client: TestClient) -> None:
    _login_student(client, "20261268700653")
    subham_verified = client.post(
        "/api/verifications",
        json={
            "student_id": "20261268700653",
            "applicant_name": "Subham Moharana",
            "state": "Odisha",
            "district": "Khordha",
            "category": "OBC",
            "annual_income": 150000,
            "exam_score": 85,
            "highest_education": "12th",
            "birth_cert_code": "BC-OD-2007-6644",
            "caste_cert_code": "CC-OD-2024-6644",
            "edu_10_code": "BSE10-2023-6644",
            "edu_12_code": "CHSE12-2025-6644",
            "academic_verified": True,
            "income_cert_valid": True,
            "domicile_cert_valid": True,
            "consent_granted": True,
        },
    ).json()
    assert subham_verified["tracking_id"].startswith("VER-")
    assert subham_verified["state"] == "APPROVED"
    assert len(subham_verified["details"]["evaluations"]) == 12

    reg_kiran = client.post(
        "/api/student/register",
        json={"full_name": "Kiran Patra", "aadhaar_number": "888899991111", "password": "pass1234"},
    )
    assert reg_kiran.status_code == 200
    kiran_uid = reg_kiran.json()["account"]["unique_id"]
    custom_unknown_cert = client.post(
        "/api/verifications",
        json={
            "student_id": kiran_uid,
            "applicant_name": "Kiran Patra",
            "state": "Odisha",
            "district": "Khordha",
            "category": "SC",
            "annual_income": 150000,
            "birth_cert_code": "BC-UNKNOWN-9999",
            "consent_granted": True,
        },
    ).json()
    assert custom_unknown_cert["state"] == "HUMAN_REVIEW"
    assert custom_unknown_cert["details"]["wrong_field"] == "birth_cert_code"

    _login_student(client, "20260000001001")
    override = client.post(
        "/api/verifications",
        json={
            "student_id": "STU-1001",
            "applicant_name": "Ramesh Kumar Mohanty",
            "annual_income": 300000,
            "scholarship_id": "ODISHA_POST_MATRIC",
            "consent_granted": True,
        },
    ).json()
    assert len(override["details"]["evaluations"]) == 1
    assert override["details"]["evaluations"][0]["status"] == "not_eligible"

    recent = client.get("/api/cases").json()["cases"]
    assert len(recent) >= 2

    assert client.get("/api/certificates").status_code == 403
    client.post("/api/logout")
    assert client.get("/api/certificates").status_code == 401
    assert client.post("/api/officer/login", json={"officer_id": "OFF-ODISHA-01", "password": "Officer@2026"}).status_code == 200
    assert len(client.get("/api/cases").json()["cases"]) >= 4
    certs = client.get("/api/certificates").json()
    assert len(certs["birth_certificates"]) >= 7
    assert len(certs["class10_certificates"]) >= 7
    assert len(certs["class12_certificates"]) >= 5
    assert len(certs["caste_certificates"]) >= 5
    assert len(certs["parents"]) >= 7
    assert len(certs["income_certificates"]) >= 7
    client.post("/api/logout")
    _login_student(client, "20261268700653")

    roll_verified = client.post(
        "/api/verifications",
        json={
            "student_id": "20261268700653",
            "applicant_name": "Subham Moharana",
            "state": "Odisha",
            "district": "Khordha",
            "category": "OBC",
            "annual_income": 150000,
            "exam_score": 86,
            "highest_education": "12th",
            "scholarship_id": "ODISHA_MERIT_EXAM",
            "birth_cert_code": "BC-OD-2007-6644",
            "edu_10_roll": "10OD236644",
            "edu_10_year": 2023,
            "edu_12_roll": "12OD256644",
            "edu_12_year": 2025,
            "consent_granted": True,
        },
    ).json()
    assert roll_verified["state"] == "APPROVED"

    wrong_year = client.post(
        "/api/verifications",
        json={
            "student_id": "20261268700653",
            "applicant_name": "Subham Moharana",
            "state": "Odisha",
            "district": "Khordha",
            "category": "OBC",
            "annual_income": 150000,
            "exam_score": 86,
            "highest_education": "12th",
            "scholarship_id": "ODISHA_MERIT_EXAM",
            "birth_cert_code": "BC-OD-2007-6644",
            "edu_10_roll": "10OD236644",
            "edu_10_year": 2020,
            "edu_12_roll": "12OD256644",
            "edu_12_year": 2025,
            "consent_granted": True,
        },
    ).json()
    assert wrong_year["state"] == "HUMAN_REVIEW"
    assert wrong_year["details"]["wrong_field"] == "edu_10_roll"

    id_ok = client.post(
        "/api/verify-document",
        json={
            "doc_type": "identity",
            "cert_code": "20261268700653",
        },
    ).json()
    assert id_ok["verified"] is True
    assert id_ok["data"]["full_name"] == "Subham Moharana"
    assert id_ok["data"]["parent_id"] == "PAR-6644"
    assert id_ok["data"]["parent_name"] == "Dillip Kumar Moharana"
    assert id_ok["data"]["parent_relation"] == "Father"

    doc_ok = client.post(
        "/api/verify-document",
        json={
            "doc_type": "education_10th",
            "roll_number": "10OD236644",
            "passing_year": 2023,
            "applicant_name": "Subham Moharana",
        },
    ).json()
    assert doc_ok["verified"] is True
    assert doc_ok["data"]["percentage"] == 85

    doc_missing_year = client.post(
        "/api/verify-document",
        json={
            "doc_type": "education_10th",
            "roll_number": "10OD236644",
            "applicant_name": "Subham Moharana",
        },
    ).json()
    assert doc_missing_year["verified"] is False
    assert "compulsory" in doc_missing_year["error"].lower()

    inc_ok = client.post(
        "/api/verify-document",
        json={
            "doc_type": "income_cert",
            "cert_code": "INC-OD-2025-6644",
            "parent_id": "PAR-6644",
            "parent_name": "Dillip Kumar Moharana",
        },
    ).json()
    assert inc_ok["verified"] is True
    assert inc_ok["data"]["annual_income"] == 150000
    assert inc_ok["data"]["parent_id"] == "PAR-6644"
    assert inc_ok["data"]["parent_name"] == "Dillip Kumar Moharana"

    inc_mismatch = client.post(
        "/api/verify-document",
        json={
            "doc_type": "income_cert",
            "cert_code": "INC-OD-2025-6644",
            "parent_id": "PAR-1001",
            "parent_name": "Basanta Kumar Mohanty",
        },
    ).json()
    assert inc_mismatch["verified"] is False
    assert "parent" in inc_mismatch["error"].lower()

    birth_ok = client.post(
        "/api/verify-document",
        json={
            "doc_type": "birth_cert",
            "cert_code": "BC-OD-2007-6644",
            "applicant_name": "Subham Moharana",
        },
    ).json()
    assert birth_ok["verified"] is True
    assert set(birth_ok["data"].keys()) == {"cert_code", "person_name", "dob", "father_name", "mother_name"}
    assert birth_ok["data"]["father_name"] == "Dillip Kumar Moharana"
    assert birth_ok["data"]["mother_name"] == "Sagarika Moharana"

    doc_mismatch = client.post(
        "/api/verify-document",
        json={
            "doc_type": "birth_cert",
            "cert_code": "BC-OD-2007-1001",
            "applicant_name": "Subham Moharana",
        },
    ).json()
    assert doc_mismatch["verified"] is False
    assert "mismatch" in doc_mismatch["error"].lower()


def test_existing_scholarships_catalog_exam_rule_and_separate_pages(client: TestClient) -> None:
    catalog = client.get("/api/scholarships").json()["scholarships"]
    assert len(catalog) == 12
    counts: dict[str, int] = {}
    for s in catalog:
        counts[s["scheme_type"]] = counts.get(s["scheme_type"], 0) + 1
    assert counts == {"SC/ST": 3, "SC/ST/OBC": 3, "Exam-Based": 3, "Income & Merit": 3}

    _login_student(client, "20260000001001")
    low_exam = client.post(
        "/api/verifications",
        json={
            "student_id": "STU-1001",
            "applicant_name": "Ramesh Kumar Mohanty",
            "exam_score": 45,
            "scholarship_id": "ODISHA_MERIT_EXAM",
            "consent_granted": True,
        },
    ).json()
    assert low_exam["details"]["evaluations"][0]["status"] == "not_eligible"
    assert "exam score 45%" in low_exam["details"]["evaluations"][0]["reason"].lower()
    assert low_exam["details"]["evaluations"][0]["rule_engine"] == "strict_deterministic_v1"
    checks = {c["rule"]: c["verdict"] for c in low_exam["details"]["evaluations"][0]["rule_checks"]}
    assert checks["min_exam_score"] == "FAIL"

    bad_caste = client.post(
        "/api/verifications",
        json={
            "student_id": "STU-1001",
            "applicant_name": "Ramesh Kumar Mohanty",
            "application_name": "Post-Matric Grant",
            "scholarship_id": "ODISHA_POST_MATRIC",
            "birth_cert_code": "BC-OD-2007-1001",
            "caste_cert_code": "CC-WRONG-999",
            "edu_10_code": "BSE10-2023-1001",
            "consent_granted": True,
        },
    ).json()
    assert bad_caste["state"] == "HUMAN_REVIEW"
    assert bad_caste["details"]["wrong_field"] == "caste_cert_code"

    _login_student(client, "20260000001005")
    edu_check = client.post(
        "/api/verifications",
        json={
            "student_id": "STU-1005",
            "applicant_name": "Harihar Majhi",
            "highest_education": "10th",
            "scholarship_id": "ODISHA_SC_ST_HIGHER_TECH",
            "consent_granted": True,
        },
    ).json()
    assert edu_check["details"]["evaluations"][0]["status"] == "not_eligible"
    assert "below required 12th" in edu_check["details"]["evaluations"][0]["reason"].lower()

    client.post(
        "/api/watchlists",
        json={
            "subscriber_id": "STU-1004",
            "subscriber_type": "student",
            "target_type": "scholarship",
            "target_id": "ODISHA_MERIT_MEANS",
            "channel": "sms",
            "consent_granted": True,
        },
    )
    assert client.post("/api/officer/login", json={"officer_id": "OFF-ODISHA-01", "password": "Officer@2026"}).status_code == 200
    alert_run = client.post("/api/alerts/run").json()
    assert alert_run["rule_engine"] == "strict_deterministic_v1"
    all_alerts = client.get("/api/alerts").json()["alerts"]
    assert any("Missing: Domicile Certificate" in a["message"] for a in all_alerts)

    for route in ["/", "/student-login", "/scholarships", "/apply", "/complaints", "/track", "/alerts", "/service-desk", "/officer"]:
        page_res = client.get(route)
        assert page_res.status_code == 200
        assert page_res.headers.get("X-Frame-Options") == "DENY"
        assert page_res.headers.get("X-Content-Type-Options") == "nosniff"


def test_student_registration_14_digit_id_and_login(client: TestClient) -> None:
    reg = client.post(
        "/api/student/register",
        json={"full_name": "Kiran Patra", "aadhaar_number": "888812345678", "password": "mypassword"},
    )
    assert reg.status_code == 200
    uid = reg.json()["account"]["unique_id"]
    assert len(uid) == 14
    assert uid.isdigit()
    assert reg.json()["account"]["aadhaar_masked"] == "XXXX-XXXX-5678"

    dup = client.post(
        "/api/student/register",
        json={"full_name": "Kiran Patra", "aadhaar_number": "888812345678", "password": "mypassword"},
    )
    assert dup.status_code == 400

    login_uid = client.post("/api/student/login", json={"identifier": uid, "password": "mypassword"})
    assert login_uid.status_code == 200
    assert login_uid.json()["account"]["unique_id"] == uid

    login_aadhaar = client.post("/api/student/login", json={"identifier": "888812345678", "password": "mypassword"})
    assert login_aadhaar.status_code == 200

    bad_pw = client.post("/api/student/login", json={"identifier": uid, "password": "wrongpass"})
    assert bad_pw.status_code == 401

    demo_login = client.post("/api/student/login", json={"identifier": "20260000001001", "password": "pass1234"})
    assert demo_login.status_code == 200
    assert demo_login.json()["profile"]["student_id"] == "STU-1001"

    assert client.post(
        "/api/student/forgot-password/verify",
        json={"identifier": "000000000000"},
    ).status_code == 404

    assert client.post(
        "/api/student/forgot-password/reset",
        json={"identifier": uid, "new_password": "NewPass@2026", "confirm_password": "NewPass@2026"},
    ).status_code == 401

    assert client.post(
        "/api/student/forgot-password/verify",
        json={"identifier": "888812345678"},
    ).status_code == 200

    assert client.post(
        "/api/student/forgot-password/reset",
        json={"identifier": "888812345678", "new_password": "NewPass@2026", "confirm_password": "Mismatch@2026"},
    ).status_code == 400

    assert client.post(
        "/api/student/forgot-password/reset",
        json={"identifier": "888812345678", "new_password": "NewPass@2026", "confirm_password": "NewPass@2026"},
    ).status_code == 200

    assert client.post("/api/student/login", json={"identifier": uid, "password": "mypassword"}).status_code == 401
    assert client.post("/api/student/login", json={"identifier": uid, "password": "NewPass@2026"}).status_code == 200
    assert "show-forgot-btn" in client.get("/student-login").text


def test_automatic_complaint_verification_and_alertness_jobs(client: TestClient) -> None:
    cmp_res = client.post(
        "/api/complaints",
        json={
            "citizen_name": "Kiran Citizen",
            "state": "Odisha",
            "district": "Khordha",
            "pin_code": "751001",
            "complaint_text": "water pipe leaking on main road",
            "consent_granted": True,
        },
    ).json()
    tid = cmp_res["tracking_id"]
    assert cmp_res["state"] == "ROUTED"

    assert client.post("/api/jobs/run").status_code == 401
    assert client.post("/api/officer/login", json={"officer_id": "OFF-ODISHA-01", "password": "Officer@2026"}).status_code == 200

    job1 = client.post("/api/jobs/run").json()
    assert tid in job1["updated_tracking_ids"]
    acked = client.get(f"/api/cases/{tid}").json()
    assert acked["state"] == "DEPARTMENT_ACKNOWLEDGED"
    assert acked["details"]["department_verified"] is True
    assert acked["roadmap_stages"][3]["subtitle"] == "Verified & working"

    job2 = client.post("/api/jobs/run").json()
    assert tid in job2["updated_tracking_ids"]
    resolved = client.get(f"/api/cases/{tid}").json()
    assert resolved["state"] == "APPROVED"
    assert resolved["roadmap_stages"][4]["status"] == "done"

    alerts_list = client.get("/api/alerts").json()["alerts"]
    assert any(tid in a["message"] and "APPROVED" in a["message"] for a in alerts_list)


def test_security_controls_rbac_csrf_idor_and_server_checks(client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert client.get("/api/meta").status_code == 401
    assert client.get("/api/certificates").status_code == 401
    assert client.get("/api/review-queue").status_code == 401
    assert client.post(
        "/api/verifications",
        json={"student_id": "STU-1001", "applicant_name": "Ramesh Kumar Mohanty", "consent_granted": True},
    ).status_code == 401
    assert client.post(
        "/api/verify-document",
        json={"doc_type": "identity", "cert_code": "20260000001001"},
    ).status_code == 401
    assert client.post(
        "/api/ocr-fallback",
        json={"doc_type": "birth_cert", "student_id": "STU-1001", "applicant_name": "Ramesh", "raw_text": "NAME: Ramesh", "consent_granted": True},
    ).status_code == 401

    weak_pw = client.post(
        "/api/student/register",
        json={"full_name": "Weak User", "aadhaar_number": "777712345678", "password": "123"},
    )
    assert weak_pw.status_code == 422

    assert client.post("/api/student/login", json={"identifier": "20260000001001", "password": "pass1234"}).status_code == 200
    assert client.get("/api/meta").status_code == 403
    assert client.get("/api/review-queue").status_code == 403

    forged_income = client.post(
        "/api/verifications",
        json={
            "student_id": "STU-1001",
            "applicant_name": "Ramesh Kumar Mohanty",
            "income_cert_code": "INC-OD-2025-6644",
            "consent_granted": True,
        },
    )
    assert forged_income.status_code == 400

    spoofed_score = client.post(
        "/api/verifications",
        json={
            "student_id": "STU-1001",
            "applicant_name": "Ramesh Kumar Mohanty",
            "annual_income": 1000,
            "exam_score": 99,
            "scholarship_id": "ODISHA_OJEE_ENTRANCE_MERIT",
            "consent_granted": True,
        },
    ).json()
    score_check = next(c for c in spoofed_score["details"]["evaluations"][0]["rule_checks"] if c["rule"] == "min_exam_score")
    assert score_check["actual"] == "78%"

    client.post("/api/logout")
    _login_student(client, "20260000001003")
    spoofed_income = client.post(
        "/api/verifications",
        json={
            "student_id": "STU-1003",
            "applicant_name": "Bikash Nayak",
            "annual_income": 1000,
            "scholarship_id": "ODISHA_POST_MATRIC",
            "consent_granted": True,
        },
    ).json()
    assert spoofed_income["details"]["evaluations"][0]["status"] == "not_eligible"
    tid = spoofed_income["tracking_id"]
    assert len(tid) == 16

    stranger = TestClient(app)
    assert stranger.get(f"/api/cases/{tid}").status_code == 403
    assert stranger.post(f"/api/cases/{tid}/consent/withdraw", json={"reason": "hijack"}).status_code == 403
    assert stranger.get(f"/api/cases/{tid}?verify_last4=1003").status_code == 200

    csrf = stranger.post(
        "/api/complaints",
        headers={"Origin": "https://evil.example", "Host": "testserver"},
        json={"citizen_name": "Test User", "complaint_text": "water leak", "consent_granted": True},
    )
    assert csrf.status_code == 403

    common_js = client.get("/static/common.js").text
    assert "function escapeHtml(" in common_js
    assert "STUDENT_IDLE_LIMIT_MS = 5 * 60 * 1000" in common_js

    login_html = client.get("/student-login").text
    assert "rect-card" in login_html
    apply_html = client.get("/apply").text
    assert "apply-auth-gate" in apply_html

    _login_student(client, "20261268700653")
    assert client.post("/api/student/heartbeat").status_code == 200

    exp_client = TestClient(app)
    expired_tok = security.create_session_token(
        sub="20261268700653",
        role="student",
        name="Subham Moharana",
        ttl_seconds=-10,
    )
    exp_client.cookies.set(security.SESSION_COOKIE_NAME, expired_tok)
    assert exp_client.post("/api/student/heartbeat").status_code == 401
    assert exp_client.post(
        "/api/verifications",
        json={"student_id": "20261268700653", "applicant_name": "Subham Moharana", "consent_granted": True},
    ).status_code == 401

    _login_student(client, "20261268700653")
    inc_leak = client.post(
        "/api/verify-document",
        json={
            "doc_type": "income_cert",
            "cert_code": "INC-OD-2025-1006",
            "parent_id": "PAR-6644",
            "parent_name": "Dillip Kumar Moharana",
        },
    ).json()
    assert inc_leak["verified"] is False
    assert "sujata" not in inc_leak["error"].lower()
    assert "par-1006" not in inc_leak["error"].lower()
    assert "name match score:" in inc_leak["error"].lower()
    assert isinstance(inc_leak["name_match_score"], int)

    birth_leak = client.post(
        "/api/verify-document",
        json={
            "doc_type": "birth_cert",
            "cert_code": "BC-OD-2007-1001",
            "applicant_name": "Subham Moharana",
        },
    ).json()
    assert birth_leak["verified"] is False
    assert "ramesh" not in birth_leak["error"].lower()
    assert "name match score:" in birth_leak["error"].lower()
    assert 0 <= birth_leak["name_match_score"] < 100

    no_id_inc = client.post(
        "/api/verify-document",
        json={"doc_type": "income_cert", "cert_code": "INC-OD-2025-1006"},
    ).json()
    assert no_id_inc["verified"] is False
    assert "step 1" in no_id_inc["error"].lower()


def test_advancements_ocr_expiry_receipt_dept_officer_and_multistate(client: TestClient) -> None:
    _login_student(client, "20260000001001")
    exp_doc = client.post(
        "/api/verify-document",
        json={
            "doc_type": "income_cert",
            "cert_code": "INC-OD-2024-EXP1",
            "parent_id": "PAR-1001",
            "parent_name": "Basanta Kumar Mohanty",
        },
    ).json()
    assert exp_doc["verified"] is False
    assert "expired" in exp_doc["error"].lower()

    exp_submit = client.post(
        "/api/verifications",
        json={
            "student_id": "STU-1001",
            "applicant_name": "Ramesh Kumar Mohanty",
            "income_cert_code": "INC-OD-2024-EXP1",
            "consent_granted": True,
        },
    )
    assert exp_submit.status_code == 400

    _login_student(client, "20260000001007")
    ocr_case = client.post(
        "/api/ocr-fallback",
        json={
            "doc_type": "income_cert",
            "student_id": "STU-1007",
            "applicant_name": "Meera Rani Sahoo",
            "raw_text": "APPLICANT: Meera Rani Sahoo\nINCOME: Rs 250000\nCODE: INC-OD-2025-1007\nYEAR: 2025",
            "language": "hi",
            "consent_granted": True,
        },
    )
    assert ocr_case.status_code == 200
    ocr_body = ocr_case.json()
    assert ocr_body["state"] == "HUMAN_REVIEW"
    assert ocr_body["decision_reason"] == "OCR_FALLBACK_REVIEW"
    assert ocr_body["details"]["ocr_extracted"]["detected_income"] == 250000
    assert ocr_body["details"]["ocr_extracted"]["name_match_score"] == 100

    rcpt = client.get(f"/api/cases/{ocr_body['tracking_id']}/receipt")
    assert rcpt.status_code == 200
    assert rcpt.json()["receipt_id"] == f"RCPT-{ocr_body['tracking_id']}"
    assert len(rcpt.json()["signature_sha256"]) == 24

    stranger = TestClient(app)
    assert stranger.get(f"/api/cases/{ocr_body['tracking_id']}/receipt").status_code == 403

    wb_cmp = client.post(
        "/api/complaints",
        json={
            "citizen_name": "Anirban Chatterjee",
            "state": "West Bengal",
            "district": "Kolkata",
            "pin_code": "700001",
            "language": "bn",
            "complaint_text": "জলের পাইপ ভেঙে গেছে",
            "consent_granted": True,
        },
    ).json()
    assert wb_cmp["state"] == "ROUTED"
    assert "KMC" in wb_cmp["details"]["department_name"]

    hinglish_cmp = client.post(
        "/api/complaints",
        json={
            "citizen_name": "Ramesh Kumar",
            "state": "Odisha",
            "district": "Khordha",
            "pin_code": "751001",
            "language": "hi",
            "complaint_text": "bbsr ward 5 me paani ka pipe tuta hai",
            "consent_granted": True,
        },
    ).json()
    assert hinglish_cmp["state"] == "ROUTED"
    assert "WATCO" in hinglish_cmp["details"]["department_name"]

    off = TestClient(app)
    assert off.post("/api/officer/login", json={"officer_id": "OFF-WATCO-01", "password": "Officer@2026"}).status_code == 200
    watco_cases = off.get("/api/cases").json()["cases"]
    assert all("watco" in (c.get("details", {}).get("department_name", "")).lower() for c in watco_cases)
    assert off.post(f"/api/cases/{ocr_body['tracking_id']}/review", json={"decision": "approve", "note": "Cross-dept blocked"}).status_code == 403


def test_sarvam_clef_decision_integration_and_fallback(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace
    from app import complaints

    captured: dict[str, object] = {}

    class _FakeDecisions:
        def create(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(
                answers={
                    "urgent": SimpleNamespace(type="noul", noul=0.92),
                    "department": SimpleNamespace(
                        type="choice",
                        choice="DEPT-KHD-TPCODL",
                        confidence=0.94,
                        probabilities={"DEPT-KHD-TPCODL": 0.94, "DEPT-KHD-WATCO": 0.04},
                    ),
                    "severity": SimpleNamespace(
                        type="score",
                        score=5.0,
                        confidence=0.89,
                        legend={"5": "critical"},
                        probabilities={"5": 0.89, "4": 0.11},
                    ),
                }
            )

    class _FakeSarvamClient:
        def __init__(self, api_subscription_key: str) -> None:
            captured["api_key"] = api_subscription_key
            self.decisions = _FakeDecisions()

    monkeypatch.setenv("SARVAM_API_KEY", "test-sarvam-key-123")
    monkeypatch.setattr(complaints, "SarvamAI", _FakeSarvamClient)

    res = client.post(
        "/api/complaints",
        json={
            "citizen_name": "Ramesh Kumar",
            "state": "Odisha",
            "district": "Khordha",
            "pin_code": "751001",
            "language": "hi",
            "complaint_text": "Live transformer wire broken call 9876543210 immediately",
            "consent_granted": True,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["state"] == "ROUTED"
    assert "TPCODL" in body["details"]["department_name"]
    assert body["details"]["decision_source"] == "sarvam_clef"
    assert body["details"]["urgent"] is True
    assert body["details"]["severity"] == "critical"
    assert captured["model"] == "clef"
    assert "motor/pump not running due to no electricity" in captured["questions"]["department"]["criteria"]["DEPT-KHD-TPCODL"]
    assert "9876543210" not in str(captured["state"])
    assert "[REDACTED_NUMBER]" in str(captured["state"])
    assert body["audit_logs"][-1]["actor"] == "sarvam_clef_decision"

    class _FailingClient:
        def __init__(self, api_subscription_key: str) -> None:
            raise RuntimeError("Sarvam unreachable")

    monkeypatch.setattr(complaints, "SarvamAI", _FailingClient)
    fb = client.post(
        "/api/complaints",
        json={
            "citizen_name": "Ramesh Kumar",
            "state": "Odisha",
            "district": "Khordha",
            "pin_code": "751001",
            "language": "hi",
            "complaint_text": "पाइप टूट गया है और पानी नहीं आ रहा",
            "consent_granted": True,
        },
    ).json()
    assert fb["state"] == "ROUTED"
    assert "WATCO" in fb["details"]["department_name"]
    assert fb["details"]["decision_source"] == "rule_fallback"


def test_local_gps_location_resolve_and_complaint_routing(client: TestClient) -> None:
    page = client.get("/complaints")
    assert page.status_code == 200
    assert "geolocation=(self)" in page.headers.get("permissions-policy", "")
    assert "microphone=(self)" in page.headers.get("permissions-policy", "")
    assert "detect-loc-btn" in page.text
    assert 'id="mic-lang"' in page.text
    assert 'value="Ramesh Kumar Mohanty"' not in page.text
    assert 'value="4321"' not in page.text
    assert 'id="c-state" value="Odisha"' not in page.text
    assert "issue-input-wrap" in page.text
    assert "mic-icon-btn" in page.text
    assert "stop-icon-svg" in page.text
    assert "rec.continuous = true" in page.text

    urban = client.post("/api/location/resolve", json={"lat": 20.271, "lng": 85.833})
    assert urban.status_code == 200
    u_data = urban.json()
    assert u_data["matched"] is True
    assert u_data["source"] == "local_haversine"
    assert u_data["pin_code"] == "751001"
    assert u_data["area_type"] == "urban"

    rural = client.post("/api/location/resolve", json={"lat": 20.182, "lng": 85.616})
    assert rural.status_code == 200
    assert rural.json()["pin_code"] == "752055"
    assert rural.json()["area_type"] == "rural"

    far = client.post("/api/location/resolve", json={"lat": 28.6139, "lng": 77.2090})
    assert far.status_code == 200
    assert far.json()["matched"] is False

    routed = client.post(
        "/api/complaints",
        json={
            "citizen_name": "Harihar Majhi",
            "state": "Odisha",
            "district": "Khordha",
            "lat": 20.182,
            "lng": 85.616,
            "complaint_text": "handpump broken",
            "consent_granted": True,
        },
    )
    assert routed.status_code == 200
    body = routed.json()
    assert body["details"]["pin_code"] == "752055"
    assert body["details"]["area_type"] == "rural"
    assert "RWSS" in body["details"]["department_name"]


def test_offline_pwa_and_capacitor_assets(client: TestClient) -> None:
    sw = client.get("/static/sw.js")
    assert sw.status_code == 200
    assert "jan-sahayak-shell-v1" in sw.text

    manifest = client.get("/static/manifest.json")
    assert manifest.status_code == 200
    assert manifest.json()["short_name"] == "JanSahayak"

    js = client.get("/static/common.js")
    assert js.status_code == 200
    assert "jan_sahayak_offline_db" in js.text
    assert "deleteOfflineItem" in js.text
    assert "getApiBase" in js.text
    assert "UI_TRANSLATIONS" in js.text
    assert "mountMobileNav" in js.text

    css = client.get("/static/styles.css")
    assert css.status_code == 200
    assert ".mobile-nav" in css.text
    assert "@media (min-width: 1024px)" in css.text

    home = client.get("/")
    assert home.status_code == 200
    assert 'rel="manifest"' in home.text
    assert 'data-i18n="hero_title"' in home.text


def test_tight_security_headers_and_csrf_guards(client: TestClient) -> None:
    null_origin = client.post("/api/logout", headers={"Origin": "null"})
    assert null_origin.status_code == 403

    cross_site = client.post("/api/logout", headers={"Sec-Fetch-Site": "cross-site"})
    assert cross_site.status_code == 403

    bad_referer = client.post("/api/logout", headers={"Referer": "https://evil.example/form", "Host": "testserver"})
    assert bad_referer.status_code == 403

    api_res = client.get("/api/auth/me")
    assert api_res.status_code == 200
    assert "no-store" in api_res.headers.get("cache-control", "")
    assert api_res.headers.get("cross-origin-opener-policy") == "same-origin"
    assert api_res.headers.get("cross-origin-resource-policy") == "same-origin"
    assert api_res.headers.get("x-permitted-cross-domain-policies") == "none"

    from app import security
    tok = security.create_session_token(sub="STU-1001", role="student", name="Ramesh")
    parsed = security._verify_payload(tok)
    assert parsed is not None
    assert "jti" in parsed and "iat" in parsed


def test_vercel_single_entrypoint_and_config(monkeypatch: pytest.MonkeyPatch) -> None:
    import json
    from pathlib import Path
    from main import app as root_app
    from api.index import app as vercel_app
    from app import db

    assert root_app is vercel_app
    assert vercel_app.title.startswith("Jan Sahayak")
    vjson = json.loads(Path("vercel.json").read_text(encoding="utf-8"))
    assert vjson["rewrites"][0]["destination"] == "/api/index"
    assert "static/**" in vjson["functions"]["api/index.py"]["includeFiles"]

    monkeypatch.delenv("JAN_SAHAYAK_DB_PATH", raising=False)
    monkeypatch.setenv("VERCEL", "1")
    assert db.get_db_path() == "/tmp/jan_sahayak.db"
    monkeypatch.setenv("JAN_SAHAYAK_DB_PATH", "jan_sahayak.db")
    assert db.get_db_path() == "/tmp/jan_sahayak.db"


def test_tricolor_typescript_and_tailwind_ui(client: TestClient) -> None:
    home = client.get("/")
    assert home.status_code == 200
    assert "tricolor-light-strip" in home.text
    assert 'id="cnt-schemes"' in home.text
    assert 'id="cnt-accuracy"' in home.text
    assert 'id="cnt-alerts"' in home.text
    assert "/static/tailwind.css" in home.text
    assert "/static/js/tricolor.js" in home.text

    tw = client.get("/static/tailwind.css")
    assert tw.status_code == 200
    assert "tricolor-light-strip" in tw.text

    ts_out = client.get("/static/js/tricolor.js")
    assert ts_out.status_code == 200
    assert "animateLightCount" in ts_out.text

    officer_page = client.get("/officer")
    assert officer_page.status_code == 200
    assert "PIN Code:" in officer_page.text
    assert "item.created_at" in officer_page.text
