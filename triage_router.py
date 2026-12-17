import math
from typing import Optional
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from pack_loader import get_canonical_schema, get_pack_by_tenant

router = APIRouter(prefix="/v1/triage", tags=["Modular Triage Engine"])


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlng = math.radians(lng2 - lng1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(dlng / 2) ** 2
    )
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


class TriageAssessRequest(BaseModel):
    symptom_ids: list[str] = Field(..., min_length=1)
    patient_lat: Optional[float] = None
    patient_lng: Optional[float] = None
    locale: Optional[str] = None


class FacilityMatch(BaseModel):
    facility_id: str
    name: str
    tier: int
    emonc_ready: bool
    lga: str
    sms_dispatch_number: str
    distance_km: Optional[float] = None


class TriageAssessResponse(BaseModel):
    tenant_id: str
    pack_id: str
    locale: str
    total_score: int
    immediate_escalate: bool
    risk_tier: str
    recommended_action: str
    sla_rule: dict
    localized_symptoms: list[dict[str, str]]
    nearest_facility: Optional[FacilityMatch] = None


@router.get("/pack/meta")
def get_pack_meta(x_tenant_id: str = Header(..., alias="X-Tenant-ID")):
    pack = get_pack_by_tenant(x_tenant_id)
    return {
        "tenant_id": pack["tenant_id"],
        "pack_id": pack["pack_id"],
        "region": pack["region"],
        "default_locale": pack["default_locale"],
        "supported_locales": pack["supported_locales"],
    }


@router.post("/assess", response_model=TriageAssessResponse)
def assess_triage(
    payload: TriageAssessRequest,
    x_tenant_id: str = Header(..., alias="X-Tenant-ID"),
):
    canonical = get_canonical_schema()
    pack = get_pack_by_tenant(x_tenant_id)

    symptom_index = {s["id"]: s for s in canonical["symptoms"]}
    locale = payload.locale or pack["default_locale"]
    if locale not in pack["supported_locales"]:
        locale = pack["default_locale"]

    total_score = 0
    immediate_escalate = False
    localized_symptoms: list[dict[str, str]] = []

    for sx_id in payload.symptom_ids:
        sx = symptom_index.get(sx_id)
        if not sx:
            raise HTTPException(status_code=400, detail=f"Unknown symptom_id: {sx_id}")
        total_score += int(sx["severity_weight"])
        if sx.get("immediate_escalate"):
            immediate_escalate = True

        mapping = pack.get("locale_mappings", {}).get(sx_id, {})
        localized_symptoms.append(
            {
                "id": sx_id,
                "label": mapping.get(locale) or mapping.get(pack["default_locale"], sx_id),
                "sms_short_code": mapping.get("sms_short_code", sx_id[:4]),
            }
        )

    risk_tier = "GREEN"
    if immediate_escalate or total_score >= canonical["risk_tiers"]["RED"]["min_score"]:
        risk_tier = "RED"
    elif total_score >= canonical["risk_tiers"]["AMBER"]["min_score"]:
        risk_tier = "AMBER"

    recommended_action = canonical["risk_tiers"][risk_tier]["action"]
    sla_rule = pack.get("sla_rules", {}).get(risk_tier, {})

    facilities = pack.get("facilities", [])
    candidates = facilities
    if risk_tier == "RED":
        candidates = [f for f in facilities if f.get("emonc_ready")] or facilities
    elif risk_tier == "AMBER":
        candidates = [f for f in facilities if f.get("tier", 0) >= 2] or facilities

    nearest_facility: Optional[FacilityMatch] = None
    if candidates:
        if payload.patient_lat is not None and payload.patient_lng is not None:
            scored = sorted(
                candidates,
                key=lambda f: _haversine_km(
                    payload.patient_lat, payload.patient_lng, f["lat"], f["lng"]
                ),
            )
            chosen = scored[0]
            dist = round(
                _haversine_km(
                    payload.patient_lat, payload.patient_lng, chosen["lat"], chosen["lng"]
                ),
                2,
            )
        else:
            chosen = candidates[0]
            dist = None

        nearest_facility = FacilityMatch(
            facility_id=chosen["facility_id"],
            name=chosen["name"],
            tier=chosen["tier"],
            emonc_ready=chosen["emonc_ready"],
            lga=chosen["lga"],
            sms_dispatch_number=chosen["sms_dispatch_number"],
            distance_km=dist,
        )

    return TriageAssessResponse(
        tenant_id=pack["tenant_id"],
        pack_id=pack["pack_id"],
        locale=locale,
        total_score=total_score,
        immediate_escalate=immediate_escalate,
        risk_tier=risk_tier,
        recommended_action=recommended_action,
        sla_rule=sla_rule,
        localized_symptoms=localized_symptoms,
        nearest_facility=nearest_facility,
    )
