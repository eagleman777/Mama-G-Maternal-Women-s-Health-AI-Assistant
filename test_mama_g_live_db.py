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
