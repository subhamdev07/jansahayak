"""Tests for two-stage regional grievance classification and department routing."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.grievance_router import route_grievance
from app.main import app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db_file = tmp_path / "test_grievance.db"
    monkeypatch.setenv("HAQSETU_DB_PATH", str(db_file))
    with TestClient(app) as test_client:
        yield test_client


def test_same_water_complaint_routes_to_different_regional_departments() -> None:
    khordha_urban = route_grievance(
        complaint_text="Drinking water pipe is broken in our ward",
        state="Odisha",
        district="Khordha",
        pin_code="751001",
    )
    khordha_rural = route_grievance(
        complaint_text="Drinking water handpump is broken in our village",
        state="Odisha",
        district="Khordha",
        pin_code="752055",
    )
    cuttack_urban = route_grievance(
        complaint_text="Drinking water pipe is broken in our ward",
        state="Odisha",
        district="Cuttack",
        area_type="urban",
    )
    kalahandi = route_grievance(
        complaint_text="Drinking water handpump is broken",
        state="Odisha",
        district="Kalahandi",
    )
    kolkata = route_grievance(
        complaint_text="No drinking water supply in tap",
        state="West Bengal",
        district="Kolkata",
        pin_code="700001",
    )

    assert khordha_urban.canonical_category == "WATER_SUPPLY"
    assert "WATCO" in khordha_urban.department_name
    assert "RWSS" in khordha_rural.department_name
    assert "PHEO" in cuttack_urban.department_name
    assert "RWSS" in kalahandi.department_name
    assert "KMC" in kolkata.department_name


def test_same_district_without_pin_or_area_asks_clarification() -> None:
    res = route_grievance(
        complaint_text="Drinking water pipe is broken",
        state="Odisha",
        district="Khordha",
    )
    assert res.needs_human_review is True
    assert res.clarification_question is not None
    assert "PIN" in res.clarification_question


def test_multilingual_hindi_odia_bengali_routing() -> None:
    hi = route_grievance(complaint_text="मेरे गाँव में पानी का नल खराब है", state="Odisha", district="Khordha")
    or_res = route_grievance(complaint_text="ବିଜୁଳି ତାର ଛିଣ୍ଡି ଯାଇଛି", state="Odisha", district="Ganjam")
    bn = route_grievance(complaint_text="রেশন কার্ডে চাল পাচ্ছি না", state="West Bengal", district="Howrah")

    assert hi.canonical_category == "WATER_SUPPLY"
    assert or_res.canonical_category == "ELECTRICITY"
    assert "TPSODL" in or_res.department_name
    assert bn.canonical_category == "RATION_PDS"
    assert "Khadya Sathi" in bn.department_name


def test_ambiguous_complaint_routes_to_human_triage() -> None:
    result = route_grievance(complaint_text="Please help with my issue", state="Odisha", district="Puri")
    assert result.needs_human_review is True
    assert result.canonical_category == "AMBIGUOUS"
    assert "Human Triage" in result.department_name


def test_grievance_api_endpoint_and_idempotency(client: TestClient) -> None:
    payload = {
        "citizen_name": "Subham Moharana",
        "state": "Odisha",
        "district": "Cuttack",
        "language": "hi",
        "complaint_text": "हमारे वार्ड में बिजली का ट्रांसफार्मर खराब है",
        "channel": "voice",
        "consent_granted": True,
        "idempotency_key": "grv-ctc-01",
    }
    first = client.post("/api/grievances", json=payload)
    assert first.status_code == 200
    body = first.json()
    assert body["state"] == "COMPLETED"
    assert body["decision_reason"] == "GRIEVANCE_ROUTED"
    assert "TPCODL" in body["summary"]["department_name"]
    assert "TPCODL" in body["plain_message"]

    second = client.post("/api/grievances", json=payload)
    assert second.status_code == 200
    assert second.json()["idempotency_replay"] is True
    assert second.json()["tracking_id"] == body["tracking_id"]
