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

import math
import os
from typing import Any, Dict, List, Optional


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r_km = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlon / 2) ** 2
    return round(2 * r_km * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 2)


def _query_postgis_nearest_facility(
    lat: float,
    lon: float,
    tenant_id: str,
    require_emonc: bool = False,
) -> Optional[Dict[str, Any]]:
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        return None

    try:
        import psycopg  # type: ignore
    except ImportError:
        return None

    sql = """
        SELECT
            facility_id,
            name,
            tier,
            emonc_ready,
            lga,
            ROUND(
                (ST_Distance(geom, ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography) / 1000.0)::numeric,
                2
            ) AS distance_km
        FROM mama_g.health_facilities
        WHERE tenant_id = %s
          AND (%s = FALSE OR emonc_ready = TRUE)
        ORDER BY geom <-> ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography
        LIMIT 1;
    """

    try:
        with psycopg.connect(database_url, connect_timeout=3) as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (lon, lat, tenant_id, require_emonc, lon, lat))
                row = cur.fetchone()
                if not row:
                    return None
                return {
                    "facility_id": row[0],
                    "name": row[1],
                    "tier": int(row[2]),
                    "emonc_ready": bool(row[3]),
                    "lga": row[4],
                    "distance_km": float(row[5]),
                    "source": "postgis_mama_g",
                }
    except Exception:
        return None


def resolve_nearest_facility(
    lat: float,
    lon: float,
    tenant_id: str,
    facilities: List[Dict[str, Any]],
    require_emonc: bool = False,
) -> Optional[Dict[str, Any]]:
    pg_match = _query_postgis_nearest_facility(
        lat=lat,
        lon=lon,
        tenant_id=tenant_id,
        require_emonc=require_emonc,
    )
    if pg_match:
        return pg_match

    candidates = [
        f for f in facilities if (not require_emonc or bool(f.get("emonc_ready")))
    ]
    if not candidates:
        return None

    best = min(
        candidates,
        key=lambda f: haversine_km(lat, lon, float(f["lat"]), float(f["lon"])),
    )
    dist = haversine_km(lat, lon, float(best["lat"]), float(best["lon"]))
    return {
        "facility_id": best["facility_id"],
        "name": best["name"],
        "tier": best["tier"],
        "emonc_ready": bool(best.get("emonc_ready")),
        "lga": best["lga"],
        "sms_dispatch_number": best.get("sms_dispatch_number"),
        "distance_km": dist,
        "source": "haversine_pack_fallback",
    }

from dataclasses import dataclass
import hashlib
import json
import os
import random
import time
from typing import Any, Callable

import httpx


@dataclass(frozen=True)
class EscalationResult:
    status: str  # "dry_run" | "sent" | "deduplicated" | "failed"
    channel: str  # "sms" | "ussd"
    idempotency_key: str
    attempts: int
    provider_message_id: str | None = None
    error: str | None = None


def is_alert_dry_run() -> bool:
    raw = os.getenv("ALERT_DRY_RUN", "true").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def build_escalation_idempotency_key(
    *,
    data_pack: str,
    encounter_id: str,
    facility_id: str,
    channel: str,
    recipient: str,
    acuity: str,
) -> str:
    canonical = json.dumps(
        {
            "data_pack": data_pack,
            "encounter_id": encounter_id,
            "facility_id": facility_id,
            "channel": channel.lower(),
            "recipient": recipient.strip(),
            "acuity": acuity.upper(),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:32]


def _is_retryable_status(status_code: int) -> bool:
    return status_code == 429 or status_code >= 500


def dispatch_infobip_escalation(
    *,
    channel: str,
    recipient: str,
    message: str,
    encounter_id: str,
    facility_id: str,
    acuity: str,
    data_pack: str = "aksmoh_prod",
    seen_keys: set[str] | None = None,
    send_fn: Callable[[str, str, str, str, float], dict[str, Any]] | None = None,
    timeout_seconds: float = 5.0,
    max_attempts: int = 3,
    base_backoff_seconds: float = 0.5,
) -> EscalationResult:
    channel_norm = channel.lower()
    idem_key = build_escalation_idempotency_key(
        data_pack=data_pack,
        encounter_id=encounter_id,
        facility_id=facility_id,
        channel=channel_norm,
        recipient=recipient,
        acuity=acuity,
    )

    if seen_keys is not None and idem_key in seen_keys:
        return EscalationResult(
            status="deduplicated",
            channel=channel_norm,
            idempotency_key=idem_key,
            attempts=0,
        )

    if is_alert_dry_run():
        if seen_keys is not None:
            seen_keys.add(idem_key)
        return EscalationResult(
            status="dry_run",
            channel=channel_norm,
            idempotency_key=idem_key,
            attempts=0,
            provider_message_id=f"dry-{idem_key[:12]}",
        )

    sender = send_fn or _default_infobip_post
    last_error: str | None = None

    for attempt in range(1, max_attempts + 1):
        try:
            payload = sender(channel_norm, recipient, message, idem_key, timeout_seconds)
            if seen_keys is not None:
                seen_keys.add(idem_key)
            return EscalationResult(
                status="sent",
                channel=channel_norm,
                idempotency_key=idem_key,
                attempts=attempt,
                provider_message_id=str(payload.get("messageId") or idem_key[:12]),
            )
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            last_error = f"http_{code}"
            if not _is_retryable_status(code) or attempt == max_attempts:
                break
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_error = type(exc).__name__
            if attempt == max_attempts:
                break

        sleep_for = base_backoff_seconds * (2 ** (attempt - 1)) + random.uniform(0.0, 0.25)
        time.sleep(sleep_for)

    return EscalationResult(
        status="failed",
        channel=channel_norm,
        idempotency_key=idem_key,
        attempts=max_attempts,
        error=last_error,
    )


def _default_infobip_post(
    channel: str,
    recipient: str,
    message: str,
    idempotency_key: str,
    timeout_seconds: float,
) -> dict[str, Any]:
    base_url = os.environ["INFOBIP_BASE_URL"].rstrip("/")
    api_key = os.environ["INFOBIP_API_KEY"]
    sender_id = os.getenv("INFOBIP_SMS_FROM", "MamaG_AK")

    endpoint = "/sms/2/text/advanced" if channel == "sms" else "/ussd/1/session"
    headers = {
        "Authorization": f"App {api_key}",
        "Content-Type": "application/json",
        "Idempotency-Key": idempotency_key,
    }
    body = (
        {
            "messages": [
                {"from": sender_id, "destinations": [{"to": recipient}], "text": message}
            ]
        }
        if channel == "sms"
        else {"to": recipient, "text": message, "sessionId": idempotency_key}
    )

    with httpx.Client(timeout=httpx.Timeout(timeout_seconds)) as client:
        resp = client.post(f"{base_url}{endpoint}", headers=headers, json=body)
        resp.raise_for_status()
        return resp.json() if resp.content else {}

from dataclasses import dataclass
import re
from typing import Mapping


@dataclass(frozen=True)
class OnCallDutyTarget:
    facility_id: str
    zone: str
    env_var: str | None
    recipient: str | None


FACILITY_DUTY_ENV_MAP: dict[str, tuple[str, str]] = {
    "AK_UYO_UUTH_01": ("UYO", "MIDWIFE_ONCALL_UYO"),
    "AK_UYO_PHC_01": ("UYO", "MIDWIFE_ONCALL_UYO"),
    "AK_IBENO_GH_01": ("IBENO", "MIDWIFE_ONCALL_IBENO"),
    "AK_MBO_GH_01": ("MBO", "MIDWIFE_ONCALL_MBO"),
}

ZONE_PREFIX_ENV_MAP: tuple[tuple[str, str, str], ...] = (
    ("AK_UYO_", "UYO", "MIDWIFE_ONCALL_UYO"),
    ("AK_IBENO_", "IBENO", "MIDWIFE_ONCALL_IBENO"),
    ("AK_MBO_", "MBO", "MIDWIFE_ONCALL_MBO"),
)


def _normalize_ng_recipient(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = re.sub(r"[\s\-()]", "", raw.strip())
    if not cleaned:
        return None
    if cleaned.startswith("+"):
        return cleaned
    if cleaned.startswith("234"):
        return f"+{cleaned}"
    if cleaned.startswith("0") and len(cleaned) == 11:
        return f"+234{cleaned[1:]}"
    return cleaned


def resolve_oncall_duty_target(
    facility_id: str,
    *,
    env: Mapping[str, str] | None = None,
    fallback_recipient: str | None = None,
) -> OnCallDutyTarget:
    source = env if env is not None else os.environ
    facility_key = facility_id.strip().upper()

    zone = "UNMAPPED"
    env_var: str | None = None

    if facility_key in FACILITY_DUTY_ENV_MAP:
        zone, env_var = FACILITY_DUTY_ENV_MAP[facility_key]
    else:
        for prefix, mapped_zone, mapped_env in ZONE_PREFIX_ENV_MAP:
            if facility_key.startswith(prefix):
                zone = mapped_zone
                env_var = mapped_env
                break

    raw_number = source.get(env_var) if env_var else None
    recipient = _normalize_ng_recipient(raw_number) or _normalize_ng_recipient(fallback_recipient)

    return OnCallDutyTarget(
        facility_id=facility_key,
        zone=zone,
        env_var=env_var,
        recipient=recipient,
    )


def escalate_encounter_to_oncall(
    *,
    channel: str,
    message: str,
    encounter_id: str,
    facility_id: str,
    acuity: str,
    data_pack: str = "aksmoh_prod",
    fallback_recipient: str | None = None,
    seen_keys: set[str] | None = None,
) -> EscalationResult:
    target = resolve_oncall_duty_target(
        facility_id,
        fallback_recipient=fallback_recipient,
    )
    if not target.recipient:
        idem_key = build_escalation_idempotency_key(
            data_pack=data_pack,
            encounter_id=encounter_id,
            facility_id=target.facility_id,
            channel=channel,
            recipient="UNCONFIGURED_ONCALL",
            acuity=acuity,
        )
        return EscalationResult(
            status="failed",
            channel=channel.lower(),
            idempotency_key=idem_key,
            attempts=0,
            error=f"missing_oncall_recipient:{target.env_var or target.facility_id}",
        )

    return dispatch_infobip_escalation(
        channel=channel,
        recipient=target.recipient,
        message=message,
        encounter_id=encounter_id,
        facility_id=target.facility_id,
        acuity=acuity,
        data_pack=data_pack,
        seen_keys=seen_keys,
    )
