from fastapi import FastAPI
from fastapi.testclient import TestClient

import triage_router

app = FastAPI()
app.include_router(triage_router.router)
client = TestClient(app)

HEADERS = {"X-Tenant-ID": "aksmoh_prod"}


def test_assess_returns_200_offline_when_database_url_unset(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)

    res = client.post(
        "/v1/triage/assess",
        headers=HEADERS,
        json={
            "symptom_ids": ["SX_HEAVY_BLEEDING"],
            "patient_lat": 4.5686,
            "patient_lng": 7.9764,
            "locale": "ibb-NG",
        },
    )

    assert res.status_code == 200
    data = res.json()
    assert data["tenant_id"] == "aksmoh_prod"
    assert data["pack_id"] == "ng_ak_v1"
    assert data["risk_tier"] == "RED"
    assert data["immediate_escalate"] is True
    assert data["sla_rule"]["escalate_to_tier"] == 3
    assert data["nearest_facility"]["facility_id"] == "AK_UYO_UUTH_01"


def test_assess_returns_200_when_coordinates_omitted(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)

    res = client.post(
        "/v1/triage/assess",
        headers=HEADERS,
        json={
            "symptom_ids": ["SX_HIGH_FEVER_CHILLS"],
            "patient_lat": None,
            "patient_lng": None,
            "locale": "en-NG",
        },
    )

    assert res.status_code == 200
    data = res.json()
    assert data["tenant_id"] == "aksmoh_prod"
    assert data["pack_id"] == "ng_ak_v1"
    assert data["nearest_facility"]["facility_id"] == "AK_UYO_PHC_01"
    assert data["nearest_facility"]["emonc_ready"] is False


def test_assess_non_red_acuity_sla_and_fallback_routing(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)

    res = client.post(
        "/v1/triage/assess",
        headers=HEADERS,
        json={
            "symptom_ids": ["SX_HIGH_FEVER_CHILLS"],
            "patient_lat": None,
            "patient_lng": None,
            "locale": "en-NG",
        },
    )

    assert res.status_code == 200
    data = res.json()
    assert data["tenant_id"] == "aksmoh_prod"
    assert data["pack_id"] == "ng_ak_v1"
    assert data["risk_tier"] in {"AMBER", "GREEN"}
    assert data["immediate_escalate"] is False
    assert isinstance(data["sla_rule"], dict)
    assert data["sla_rule"]["ack_timeout_minutes"] > 0
    assert data["sla_rule"]["fallback_channel"] in {"sms", "none", "infobip_sms_ussd"}
    assert data["nearest_facility"]["facility_id"] == "AK_UYO_PHC_01"
    assert data["nearest_facility"]["emonc_ready"] is False
