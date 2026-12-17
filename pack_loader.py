import json
from pathlib import Path
from typing import Any
from fastapi import HTTPException

PACKS_DIR = Path(__file__).resolve().parent / "packs"

_CANONICAL_SCHEMA: dict[str, Any] = {}
_TENANT_PACKS: dict[str, dict[str, Any]] = {}


def load_all_packs() -> None:
    """Load canonical schema and all *_v1.pack.json files into memory."""
    global _CANONICAL_SCHEMA, _TENANT_PACKS

    canonical_path = PACKS_DIR / "canonical_triage.json"
    if not canonical_path.exists():
        raise FileNotFoundError(f"Missing canonical schema at {canonical_path}")

    with canonical_path.open("r", encoding="utf-8-sig") as f:
        _CANONICAL_SCHEMA = json.load(f)

    packs: dict[str, dict[str, Any]] = {}
    for pack_file in PACKS_DIR.glob("*.pack.json"):
        with pack_file.open("r", encoding="utf-8-sig") as f:
            data = json.load(f)
            tenant_id = data.get("tenant_id")
            if tenant_id:
                packs[tenant_id] = data

    _TENANT_PACKS = packs


def get_canonical_schema() -> dict[str, Any]:
    if not _CANONICAL_SCHEMA:
        load_all_packs()
    return _CANONICAL_SCHEMA


def get_pack_by_tenant(tenant_id: str) -> dict[str, Any]:
    if not _TENANT_PACKS:
        load_all_packs()
    pack = _TENANT_PACKS.get(tenant_id)
    if not pack:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown tenant_id '{tenant_id}'. No matching Data Pack loaded."
        )
    return pack
