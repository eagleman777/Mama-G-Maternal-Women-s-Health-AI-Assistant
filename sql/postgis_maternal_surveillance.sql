-- ============================================================
-- Mama-G PostGIS Maternal & Climate-Health Surveillance Schema
-- Isolated schema: mama_g
-- ============================================================

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE SCHEMA IF NOT EXISTS mama_g;

CREATE TABLE IF NOT EXISTS mama_g.health_facilities (
    facility_id          TEXT PRIMARY KEY,
    tenant_id            TEXT NOT NULL,
    name                 TEXT NOT NULL,
    tier                 SMALLINT NOT NULL CHECK (tier BETWEEN 1 AND 4),
    emonc_ready          BOOLEAN NOT NULL DEFAULT FALSE,
    lga                  TEXT NOT NULL,
    geom                 GEOGRAPHY(POINT, 4326) NOT NULL,
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_mamag_health_facilities_geom
    ON mama_g.health_facilities USING GIST (geom);

CREATE TABLE IF NOT EXISTS mama_g.maternal_encounters_geo (
    encounter_id         TEXT PRIMARY KEY,
    tenant_id            TEXT NOT NULL,
    pack_id              TEXT NOT NULL,
    risk_tier            TEXT NOT NULL CHECK (risk_tier IN ('GREEN', 'AMBER', 'RED')),
    lga                  TEXT,
    patient_geom         GEOGRAPHY(POINT, 4326) NOT NULL,
    nearest_emonc_id     TEXT REFERENCES mama_g.health_facilities(facility_id),
    straight_line_km     NUMERIC(8, 2),
    estimated_travel_min INTEGER,
    rainfall_mm_24h      NUMERIC(6, 1),
    heat_index_c         NUMERIC(5, 1),
    flood_disruption     BOOLEAN NOT NULL DEFAULT FALSE,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_mamag_maternal_encounters_geom
    ON mama_g.maternal_encounters_geo USING GIST (patient_geom);

CREATE INDEX IF NOT EXISTS idx_mamag_maternal_encounters_tenant_tier
    ON mama_g.maternal_encounters_geo (tenant_id, risk_tier, created_at DESC);

CREATE OR REPLACE VIEW mama_g.v_emonc_access_gaps AS
SELECT
    e.tenant_id,
    COALESCE(e.lga, 'Unspecified') AS lga,
    COUNT(*) FILTER (WHERE e.risk_tier = 'RED') AS red_cases,
    COUNT(*) FILTER (
        WHERE e.risk_tier = 'RED'
          AND (COALESCE(e.estimated_travel_min, 999) > 45 OR e.flood_disruption)
    ) AS high_delay_red_cases,
    ROUND(AVG(e.straight_line_km)::numeric, 2) AS avg_straight_line_km,
    ROUND(AVG(e.estimated_travel_min)::numeric, 1) AS avg_est_travel_min,
    ROUND(AVG(e.rainfall_mm_24h)::numeric, 1) AS avg_rainfall_mm_24h,
    ROUND(AVG(e.heat_index_c)::numeric, 1) AS avg_heat_index_c
FROM mama_g.maternal_encounters_geo e
GROUP BY e.tenant_id, COALESCE(e.lga, 'Unspecified');

-- ============================================================
-- Seed Data: Uyo & Ibeno (aksmoh_prod)
-- ============================================================

INSERT INTO mama_g.health_facilities (
    facility_id,
    tenant_id,
    name,
    tier,
    emonc_ready,
    lga,
    geom
)
VALUES
    (
        'AK_UYO_UUTH_01',
        'aksmoh_prod',
        'University of Uyo Teaching Hospital (Tertiary)',
        4,
        TRUE,
        'Uyo',
        ST_SetSRID(ST_MakePoint(7.9350, 5.0377), 4326)::geography
    ),
    (
        'AK_IBN_GH_01',
        'aksmoh_prod',
        'General Hospital Ibeno',
        2,
        TRUE,
        'Ibeno',
        ST_SetSRID(ST_MakePoint(7.9775, 4.5681), 4326)::geography
    )
ON CONFLICT (facility_id) DO UPDATE SET
    name = EXCLUDED.name,
    tier = EXCLUDED.tier,
    emonc_ready = EXCLUDED.emonc_ready,
    lga = EXCLUDED.lga,
    geom = EXCLUDED.geom,
    updated_at = NOW();

INSERT INTO mama_g.maternal_encounters_geo (
    encounter_id,
    tenant_id,
    pack_id,
    risk_tier,
    lga,
    patient_geom,
    nearest_emonc_id,
    straight_line_km,
    estimated_travel_min,
    rainfall_mm_24h,
    heat_index_c,
    flood_disruption
)
VALUES
    (
        'ENC_UYO_001',
        'aksmoh_prod',
        'akwa_ibom_v1',
        'RED',
        'Uyo',
        ST_SetSRID(ST_MakePoint(7.9350, 5.0250), 4326)::geography,
        'AK_UYO_UUTH_01',
        1.41,
        18,
        14.2,
        33.4,
        FALSE
    ),
    (
        'ENC_UYO_002',
        'aksmoh_prod',
        'akwa_ibom_v1',
        'AMBER',
        'Uyo',
        ST_SetSRID(ST_MakePoint(7.9120, 5.0180), 4326)::geography,
        'AK_UYO_UUTH_01',
        3.35,
        25,
        16.0,
        34.1,
        FALSE
    ),
    (
        'ENC_IBN_001',
        'aksmoh_prod',
        'akwa_ibom_v1',
        'RED',
        'Ibeno',
        ST_SetSRID(ST_MakePoint(7.9510, 4.5520), 4326)::geography,
        'AK_IBN_GH_01',
        3.44,
        68,
        64.5,
        31.8,
        TRUE
    ),
    (
        'ENC_IBN_002',
        'aksmoh_prod',
        'akwa_ibom_v1',
        'RED',
        'Ibeno',
        ST_SetSRID(ST_MakePoint(7.9920, 4.5790), 4326)::geography,
        'AK_IBN_GH_01',
        2.01,
        54,
        58.0,
        32.2,
        FALSE
    )
ON CONFLICT (encounter_id) DO UPDATE SET
    risk_tier = EXCLUDED.risk_tier,
    lga = EXCLUDED.lga,
    patient_geom = EXCLUDED.patient_geom,
    nearest_emonc_id = EXCLUDED.nearest_emonc_id,
    straight_line_km = EXCLUDED.straight_line_km,
    estimated_travel_min = EXCLUDED.estimated_travel_min,
    rainfall_mm_24h = EXCLUDED.rainfall_mm_24h,
    heat_index_c = EXCLUDED.heat_index_c,
    flood_disruption = EXCLUDED.flood_disruption;
