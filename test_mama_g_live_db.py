import json
import os
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
import pytest

pytestmark = pytest.mark.live_db

LIVE_ENABLED = os.getenv("RUN_LIVE_DB_TESTS") == "1"
RAW_DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

PLACEHOLDER_SUBSTRINGS = (
    "<paste-",
    "<copy-",
    "<region>",
    "<project-ref>",
    "<encoded-password>",
    "your-project-ref",
    "example.com",
)

skip_reason = (
    "Set RUN_LIVE_DB_TESTS=1 and a real DATABASE_URL to run live Supabase mama_g checks"
)


def _normalize_supabase_url(raw_url: str) -> str:
    if not raw_url:
        pytest.fail("DATABASE_URL is empty while RUN_LIVE_DB_TESTS=1")

    lowered = raw_url.lower()
    if "<" in raw_url or ">" in raw_url or any(tok in lowered for tok in PLACEHOLDER_SUBSTRINGS):
        pytest.fail("DATABASE_URL contains an unreplaced placeholder or template token")

    parsed = urlparse(raw_url)
    if parsed.scheme not in {"postgres", "postgresql"}:
        pytest.fail(f"Unsupported DATABASE_URL scheme: {parsed.scheme!r}")

    if not parsed.hostname or "." not in parsed.hostname:
        pytest.fail(f"Invalid DATABASE_URL hostname: {parsed.hostname!r}")

    query_params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    query_params["sslmode"] = "require"
    normalized_query = urlencode(query_params)

    return urlunparse(parsed._replace(query=normalized_query))


@pytest.mark.skipif(not (LIVE_ENABLED and RAW_DATABASE_URL), reason=skip_reason)
def test_mama_g_schema_objects_and_aksmoh_facilities():
    psycopg = pytest.importorskip("psycopg")
    dsn = _normalize_supabase_url(RAW_DATABASE_URL)

    with psycopg.connect(dsn, connect_timeout=10) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'mama_g'
                  AND table_name IN (
                    'health_facilities',
                    'maternal_encounters_geo',
                    'v_emonc_access_gaps'
                  )
                ORDER BY table_name
                """
            )
            objects = [row[0] for row in cur.fetchall()]
            assert objects == [
                "health_facilities",
                "maternal_encounters_geo",
                "v_emonc_access_gaps",
            ]

            cur.execute(
                """
                SELECT facility_id, emonc_ready
                FROM mama_g.health_facilities
                WHERE facility_id = 'AK_UYO_UUTH_01'
                """
            )
            row = cur.fetchone()
            assert row is not None, "Expected AK_UYO_UUTH_01 in mama_g.health_facilities"
            assert row[1] is True


@pytest.mark.skipif(not (LIVE_ENABLED and RAW_DATABASE_URL), reason=skip_reason)
def test_mama_g_maternal_encounters_geo_rolled_back_probe():
    psycopg = pytest.importorskip("psycopg")
    dsn = _normalize_supabase_url(RAW_DATABASE_URL)

    probe_encounter_id = "probe_aksmoh_prod_smoke_001"
    probe_metadata = json.dumps(
        {
            "data_pack": "aksmoh_prod",
            "pack_version": "ng_ak_v1",
            "synthetic_probe": True,
        }
    )

    with psycopg.connect(dsn, connect_timeout=10, autocommit=False) as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                        """
                        INSERT INTO mama_g.maternal_encounters_geo (
                            encounter_id,
                            tenant_id,
                            pack_id,
                            risk_tier,
                            lga,
                            patient_geom,
                            nearest_emonc_id,
                            flood_disruption
                        )
                        VALUES (
                            %s,
                            %s,
                            %s,
                            %s,
                            %s,
                            ST_SetSRID(ST_MakePoint(%s, %s), 4326),
                            %s,
                            %s
                        )
                        RETURNING encounter_id
                        """,
                        (
                            probe_encounter_id,
                            "aksmoh_prod",
                            "ng_ak_v1",
                            "AMBER",
                            "UYO",
                            7.9266,
                            5.0377,
                            "AK_UYO_UUTH_01",
                            False,
                        ),
                    )
                inserted = cur.fetchone()
                assert inserted is not None and inserted[0] == probe_encounter_id

                cur.execute(
                        """
                        SELECT tenant_id, pack_id, risk_tier, nearest_emonc_id, flood_disruption
                        FROM mama_g.maternal_encounters_geo
                        WHERE encounter_id = %s
                        """,
                        (probe_encounter_id,),
                    )
                fetched = cur.fetchone()
                assert fetched is not None and fetched[0] == "aksmoh_prod"
        finally:
            conn.rollback()

        # Confirm rollback removed the synthetic row on the same connection.
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT 1
                FROM mama_g.maternal_encounters_geo
                WHERE encounter_id = %s
                """,
                (probe_encounter_id,),
            )
            assert cur.fetchone() is None
