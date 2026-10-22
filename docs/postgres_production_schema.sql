-- MOAI Catch Ledger: production schema (PostgreSQL 15+ with PostGIS).
-- The local/demo backend uses SQLite with the same tables (backend/ledger/store.py),
-- minus the geometry columns.

CREATE EXTENSION IF NOT EXISTS postgis;

-- Reference data -------------------------------------------------------------
CREATE TABLE bmus (
  id            text PRIMARY KEY,                 -- e.g. 'takaungu'
  name          text NOT NULL,
  landing_site  text NOT NULL,
  zone          geometry(Polygon, 4326)           -- aggregated zone used for maps and sharing
);

CREATE TABLE species (
  key           text PRIMARY KEY,                 -- Swahili key, e.g. 'tafi'
  english       text NOT NULL,
  scientific    text NOT NULL,
  price_min     numeric, price_max numeric,       -- validation ranges (KES/kg)
  weight_max    numeric
);

CREATE TABLE collectors (
  id            serial PRIMARY KEY,
  bmu_id        text NOT NULL REFERENCES bmus(id),
  display_name  text NOT NULL,
  phone_hash    text UNIQUE,                      -- hashed, never the raw number
  consent_at    timestamptz,                      -- Swahili informed consent recorded
  active        boolean NOT NULL DEFAULT true
);

-- Capture -> draft -> record --------------------------------------------------
CREATE TABLE reports (
  id            bigserial PRIMARY KEY,
  kind          text NOT NULL CHECK (kind IN ('voice','text','photo','log')),
  text          text,                             -- message or transcript
  media_path    text,                             -- object storage key (audio/photo/page)
  collector_id  integer REFERENCES collectors(id),
  bmu_id        text NOT NULL REFERENCES bmus(id),
  created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE drafts (
  id            bigserial PRIMARY KEY,
  report_id     bigint NOT NULL REFERENCES reports(id),
  data          jsonb NOT NULL,                   -- AI or rule-based draft
  flags         jsonb NOT NULL DEFAULT '{}',      -- field -> reason to confirm
  mode          text NOT NULL,                    -- 'live_ai' | 'rules'
  model         text,                             -- model id used, for traceability
  prompt_version text,
  status        text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','discarded')),
  created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE records (
  id              bigserial PRIMARY KEY,
  draft_id        bigint REFERENCES drafts(id),
  bmu_id          text NOT NULL REFERENCES bmus(id),
  landing_site    text NOT NULL,
  vessel          text,
  crew            integer,
  gear            text,
  species_key     text NOT NULL REFERENCES species(key),
  weight_kg       numeric NOT NULL CHECK (weight_kg > 0),
  price_kes_per_kg numeric NOT NULL CHECK (price_kes_per_kg > 0),
  source          text NOT NULL,
  approved_by     integer REFERENCES collectors(id),
  landed_at       timestamptz NOT NULL,
  verified_at     timestamptz NOT NULL DEFAULT now(),
  corrected       boolean NOT NULL DEFAULT false,
  corrections     jsonb,                          -- field -> {from, to}
  fishing_point   geometry(Point, 4326)           -- precise, restricted; never exported
);
CREATE INDEX records_bmu_landed ON records (bmu_id, landed_at);

CREATE TABLE audit_events (
  id          bigserial PRIMARY KEY,
  entity      text NOT NULL,                      -- 'report' | 'draft' | 'record'
  entity_id   bigint NOT NULL,
  event       text NOT NULL,                      -- captured, drafted, approved, discarded, exported
  actor       text,
  detail      jsonb,
  at          timestamptz NOT NULL DEFAULT now()
);

-- What partners and the county see: aggregated, no individual fishing points.
CREATE VIEW records_shared AS
SELECT id, bmu_id, landing_site, species_key, weight_kg, price_kes_per_kg, crew, gear,
       source, date_trunc('day', landed_at) AS landed_day, corrected
FROM records;
