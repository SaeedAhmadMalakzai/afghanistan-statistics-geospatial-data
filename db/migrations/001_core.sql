-- Naqsha core schema: sources and provenance, geography, statistics,
-- organisations, events, governance. PostgreSQL 16 + PostGIS 3.4.
--
-- Design rules enforced here (see docs/ARCHITECTURE.md):
--  * Every observation and feature points to a dataset version, which points
--    to a source. Nothing is stored without provenance.
--  * Observations are never overwritten: a newer value inserts a new row and
--    marks the old one superseded (is_current = false, superseded_by set).
--  * Publication date, observation period, ingestion time and last verification
--    are separate columns.
--  * The audit log is append-only (trigger blocks UPDATE and DELETE).

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS unaccent;

CREATE SCHEMA IF NOT EXISTS meta;
CREATE SCHEMA IF NOT EXISTS geo;
CREATE SCHEMA IF NOT EXISTS stat;
CREATE SCHEMA IF NOT EXISTS org;

-- ---------------------------------------------------------------- meta ----

CREATE TABLE meta.source (
  source_id        text PRIMARY KEY CHECK (source_id ~ '^[a-z0-9][a-z0-9_.-]*$'),
  name             text NOT NULL,
  organization     text NOT NULL,
  tier             smallint NOT NULL CHECK (tier BETWEEN 1 AND 5),
  tier_rationale   text NOT NULL,
  homepage_url     text,
  api_url          text,
  access_method    text NOT NULL CHECK (access_method IN ('api','download','manual','unavailable')),
  license          text,
  license_url      text,
  update_frequency text,
  terms_notes      text,
  reliability_notes text,
  accessed_status  text NOT NULL DEFAULT 'not_checked'
                   CHECK (accessed_status IN ('accessed','reachable_no_data','unreachable','not_checked','manual_only')),
  accessed_at      timestamptz,
  active           boolean NOT NULL DEFAULT true,
  created_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE meta.dataset (
  dataset_id        text PRIMARY KEY CHECK (dataset_id ~ '^[a-z0-9][a-z0-9_.-]*$'),
  source_id         text NOT NULL REFERENCES meta.source,
  title             text NOT NULL,
  description       text,
  domain            text NOT NULL,
  url               text,
  format            text,
  license           text,
  geographic_resolution text NOT NULL,
  temporal_coverage text,
  publication_date  date,
  update_frequency  text,
  methodology       text,
  caveats           text,
  connector         text NOT NULL,
  schedule_minutes  integer CHECK (schedule_minutes IS NULL OR schedule_minutes >= 5),
  auto_publish      boolean NOT NULL DEFAULT false,
  last_checked_at   timestamptz,
  last_changed_at   timestamptz,
  current_version_id bigint,
  created_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE meta.dataset_version (
  version_id        bigserial PRIMARY KEY,
  dataset_id        text NOT NULL REFERENCES meta.dataset,
  fetched_at        timestamptz NOT NULL DEFAULT now(),
  source_modified_at timestamptz,
  source_url        text,
  etag              text,
  content_sha256    text NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
  byte_size         bigint,
  local_path        text,
  status            text NOT NULL DEFAULT 'fetched'
                    CHECK (status IN ('fetched','validated','published','pending_review','rejected','superseded','failed')),
  row_count         integer,
  validation        jsonb NOT NULL DEFAULT '{}'::jsonb,
  notes             text,
  UNIQUE (dataset_id, content_sha256)
);
ALTER TABLE meta.dataset
  ADD CONSTRAINT dataset_current_version_fk
  FOREIGN KEY (current_version_id) REFERENCES meta.dataset_version DEFERRABLE INITIALLY DEFERRED;

CREATE TABLE meta.ingestion_run (
  run_id       bigserial PRIMARY KEY,
  dataset_id   text NOT NULL REFERENCES meta.dataset,
  trigger      text NOT NULL CHECK (trigger IN ('cli','schedule','admin')),
  started_at   timestamptz NOT NULL DEFAULT now(),
  finished_at  timestamptz,
  status       text NOT NULL DEFAULT 'running'
               CHECK (status IN ('running','succeeded','no_change','pending_review','failed')),
  version_id   bigint REFERENCES meta.dataset_version,
  stats        jsonb NOT NULL DEFAULT '{}'::jsonb,
  error        text
);
CREATE INDEX ingestion_run_dataset_idx ON meta.ingestion_run (dataset_id, started_at DESC);

CREATE TABLE meta.review_item (
  review_id    bigserial PRIMARY KEY,
  dataset_id   text REFERENCES meta.dataset,
  version_id   bigint REFERENCES meta.dataset_version,
  kind         text NOT NULL CHECK (kind IN ('conflict','anomaly','changed_dataset','high_impact','low_confidence','boundary_discrepancy')),
  severity     text NOT NULL CHECK (severity IN ('info','warning','critical')),
  entity_id    text,
  indicator_id text,
  title        text NOT NULL,
  payload      jsonb NOT NULL DEFAULT '{}'::jsonb,
  status       text NOT NULL DEFAULT 'open' CHECK (status IN ('open','approved','rejected','acknowledged')),
  created_at   timestamptz NOT NULL DEFAULT now(),
  decided_at   timestamptz,
  decided_by   text,
  decision_note text,
  CHECK ((status = 'open') = (decided_at IS NULL))
);
CREATE INDEX review_item_open_idx ON meta.review_item (status, created_at DESC);

CREATE TABLE meta.audit_log (
  audit_id    bigserial PRIMARY KEY,
  at          timestamptz NOT NULL DEFAULT now(),
  actor       text NOT NULL,
  action      text NOT NULL,
  object_type text NOT NULL,
  object_id   text NOT NULL,
  before      jsonb,
  after       jsonb,
  reason      text
);
CREATE OR REPLACE FUNCTION meta.audit_log_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'meta.audit_log is append-only';
END $$;
CREATE TRIGGER audit_log_no_update BEFORE UPDATE OR DELETE ON meta.audit_log
  FOR EACH ROW EXECUTE FUNCTION meta.audit_log_immutable();

-- ----------------------------------------------------------------- geo ----

-- Text normalisation used by search. Arabic-script: strip diacritics, tatweel
-- and ZWNJ; fold Arabic yeh/kaf/teh-marbuta/alef variants to Persian forms.
-- Latin: unaccent, lower, punctuation to spaces.
CREATE OR REPLACE FUNCTION geo.norm(t text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
  SELECT btrim(regexp_replace(
           regexp_replace(
             translate(
               lower(public.unaccent('public.unaccent'::regdictionary, coalesce(t,''))),
               'يىكةأإآۀؤئ' || chr(1600) || chr(8204) || chr(8205),
               'ییکهاااهوی'),
             '[ً-ٰٟ]', '', 'g'),
           '[^[:alnum:]]+', ' ', 'g'))
$$;

-- Loose Latin key for transliteration variants (Qandahar/Kandahar,
-- Hirat/Herat, Ningarhar/Nangarhar): fold q->k, drop vowels and h after the
-- first letter, collapse repeats.
CREATE OR REPLACE FUNCTION geo.translit_key(t text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
  WITH s AS (SELECT replace(replace(replace(geo.norm(t),' ',''),'q','k'),'-','') AS v)
  SELECT CASE WHEN v ~ '^[a-z]' THEN
           left(v,1) || regexp_replace(regexp_replace(substr(v,2), '[aeiouhyw]', '', 'g'), '(.)\1+', '\1', 'g')
         ELSE NULL END
  FROM s
$$;

CREATE TABLE geo.entity (
  entity_id     text PRIMARY KEY,
  level         smallint NOT NULL CHECK (level BETWEEN 0 AND 7),
  kind          text NOT NULL CHECK (kind IN ('country','province','district','region','settlement')),
  parent_id     text REFERENCES geo.entity,
  pcode         text UNIQUE,
  name_en       text NOT NULL,
  name_prs      text,
  name_ps       text,
  adm_type      text,
  area_km2      numeric(12,2),
  centroid      geometry(Point,4326),
  bbox          box2d,
  attrs         jsonb NOT NULL DEFAULT '{}'::jsonb,
  dataset_id    text NOT NULL REFERENCES meta.dataset,
  version_id    bigint NOT NULL REFERENCES meta.dataset_version,
  confidence    text NOT NULL CHECK (confidence IN ('high','medium','low')),
  verification_status text NOT NULL CHECK (verification_status IN ('verified','provisional','unverified')),
  valid_from    date,
  valid_to      date,
  last_verified_at timestamptz,
  CHECK ((level = 0) = (parent_id IS NULL))
);
CREATE INDEX entity_parent_idx ON geo.entity (parent_id);
CREATE INDEX entity_level_idx ON geo.entity (level);
CREATE INDEX entity_centroid_gix ON geo.entity USING gist (centroid);

CREATE TABLE geo.entity_name (
  entity_id  text NOT NULL REFERENCES geo.entity ON DELETE CASCADE,
  name       text NOT NULL,
  lang       text NOT NULL CHECK (lang IN ('en','prs','ps','und')),
  name_type  text NOT NULL CHECK (name_type IN ('official','alternative','former','source_variant','transliteration')),
  dataset_id text NOT NULL REFERENCES meta.dataset,
  norm       text GENERATED ALWAYS AS (geo.norm(name)) STORED,
  tkey       text GENERATED ALWAYS AS (geo.translit_key(name)) STORED,
  PRIMARY KEY (entity_id, name, lang, dataset_id)
);
CREATE INDEX entity_name_trgm ON geo.entity_name USING gin (norm gin_trgm_ops);
CREATE INDEX entity_name_tkey ON geo.entity_name (tkey);

-- Several boundary versions per unit (COD-AB 2026, geoBoundaries/AIMS 2014,
-- DHS survey regions). Exactly one primary version per entity.
CREATE TABLE geo.boundary (
  boundary_id   bigserial PRIMARY KEY,
  entity_id     text REFERENCES geo.entity,
  dataset_id    text NOT NULL REFERENCES meta.dataset,
  version_id    bigint NOT NULL REFERENCES meta.dataset_version,
  level         smallint NOT NULL,
  source_code   text NOT NULL,
  source_name   text NOT NULL,
  valid_on      date,
  is_primary    boolean NOT NULL DEFAULT false,
  area_km2      numeric(12,2),
  geom          geometry(MultiPolygon,4326) NOT NULL,
  geom_low      geometry(MultiPolygon,4326),
  match_iou     numeric(5,4),
  match_note    text,
  UNIQUE (dataset_id, source_code)
);
CREATE UNIQUE INDEX boundary_one_primary ON geo.boundary (entity_id) WHERE is_primary;
CREATE INDEX boundary_geom_gix ON geo.boundary USING gist (geom);
CREATE INDEX boundary_dataset_idx ON geo.boundary (dataset_id, level);

-- Point features (facilities, settlements, airports, markets, crossings ...)
CREATE TABLE geo.feature (
  feature_id   text PRIMARY KEY,
  layer        text NOT NULL,
  subtype      text,
  name         text,
  name_local   text,
  names        jsonb NOT NULL DEFAULT '{}'::jsonb,
  attrs        jsonb NOT NULL DEFAULT '{}'::jsonb,
  geom         geometry(Point,4326) NOT NULL,
  adm1_id      text REFERENCES geo.entity,
  adm2_id      text REFERENCES geo.entity,
  dataset_id   text NOT NULL REFERENCES meta.dataset,
  version_id   bigint NOT NULL REFERENCES meta.dataset_version,
  observed_on  date,
  verification_status text NOT NULL CHECK (verification_status IN ('verified','provisional','unverified')),
  is_current   boolean NOT NULL DEFAULT true
);
CREATE INDEX feature_geom_gix ON geo.feature USING gist (geom);
CREATE INDEX feature_layer_idx ON geo.feature (layer, subtype) WHERE is_current;
CREATE INDEX feature_adm2_idx ON geo.feature (adm2_id, layer) WHERE is_current;
CREATE INDEX feature_adm1_idx ON geo.feature (adm1_id, layer) WHERE is_current;
CREATE INDEX feature_name_trgm ON geo.feature USING gin (geo.norm(coalesce(name,'') || ' ' || coalesce(name_local,'')) gin_trgm_ops);

-- Line networks (roads, waterways). Stored per source segment.
CREATE TABLE geo.network (
  segment_id   text PRIMARY KEY,
  layer        text NOT NULL CHECK (layer IN ('road','waterway','rail')),
  class        text NOT NULL,
  name         text,
  name_local   text,
  surface      text,
  attrs        jsonb NOT NULL DEFAULT '{}'::jsonb,
  geom         geometry(MultiLineString,4326) NOT NULL,
  length_km    numeric(12,3),
  zmin         smallint NOT NULL DEFAULT 0,
  adm1_id      text REFERENCES geo.entity,
  dataset_id   text NOT NULL REFERENCES meta.dataset,
  version_id   bigint NOT NULL REFERENCES meta.dataset_version,
  is_current   boolean NOT NULL DEFAULT true
);
CREATE INDEX network_geom_gix ON geo.network USING gist (geom);
CREATE INDEX network_layer_idx ON geo.network (layer, zmin) WHERE is_current;

-- Time-stamped events (earthquakes, natural-disaster incidents)
CREATE TABLE geo.event (
  event_id     text PRIMARY KEY,
  kind         text NOT NULL,
  occurred_at  timestamptz NOT NULL,
  magnitude    numeric(4,2),
  depth_km     numeric(7,2),
  title        text,
  attrs        jsonb NOT NULL DEFAULT '{}'::jsonb,
  geom         geometry(Point,4326),
  adm1_id      text REFERENCES geo.entity,
  adm2_id      text REFERENCES geo.entity,
  dataset_id   text NOT NULL REFERENCES meta.dataset,
  version_id   bigint NOT NULL REFERENCES meta.dataset_version,
  source_url   text,
  verification_status text NOT NULL CHECK (verification_status IN ('verified','provisional','unverified'))
);
CREATE INDEX event_time_idx ON geo.event (kind, occurred_at DESC);
CREATE INDEX event_geom_gix ON geo.event USING gist (geom);

-- ---------------------------------------------------------------- stat ----

CREATE TABLE stat.indicator (
  indicator_id  text PRIMARY KEY CHECK (indicator_id ~ '^[a-z0-9_.]+$'),
  domain        text NOT NULL,
  name_en       text NOT NULL,
  name_prs      text,
  name_ps       text,
  unit          text NOT NULL,
  unit_type     text NOT NULL CHECK (unit_type IN ('count','percent','rate','ratio','currency','index','per_100k','density','years','area','length','mass','other')),
  decimals      smallint NOT NULL DEFAULT 0,
  description   text,
  higher_is     text NOT NULL DEFAULT 'neutral' CHECK (higher_is IN ('better','worse','neutral')),
  aggregation   text NOT NULL DEFAULT 'none' CHECK (aggregation IN ('sum','none','weighted_mean')),
  is_derived    boolean NOT NULL DEFAULT false,
  derivation    text
);

CREATE TABLE stat.observation (
  obs_id         bigserial PRIMARY KEY,
  indicator_id   text NOT NULL REFERENCES stat.indicator,
  entity_id      text NOT NULL REFERENCES geo.entity,
  disagg         text NOT NULL DEFAULT 'total',
  value          numeric NOT NULL,
  value_low      numeric,
  value_high     numeric,
  period_label   text NOT NULL,
  period_start   date NOT NULL,
  period_end     date NOT NULL,
  estimate_type  text NOT NULL CHECK (estimate_type IN
                   ('census','survey','official_estimate','international_estimate','modeled','projection','administrative','crowdsourced','derived','assessment')),
  dataset_id     text NOT NULL REFERENCES meta.dataset,
  version_id     bigint NOT NULL REFERENCES meta.dataset_version,
  source_url     text,
  publication_date date,
  ingested_at    timestamptz NOT NULL DEFAULT now(),
  last_verified_at timestamptz,
  methodology    text,
  boundary_basis text,
  confidence     text NOT NULL CHECK (confidence IN ('high','medium','low')),
  verification_status text NOT NULL CHECK (verification_status IN ('verified','provisional','unverified')),
  is_current     boolean NOT NULL DEFAULT true,
  superseded_by  bigint REFERENCES stat.observation,
  notes          text,
  CHECK (period_end >= period_start),
  CHECK (value_low IS NULL OR value_high IS NULL OR value_low <= value_high),
  CHECK (is_current OR superseded_by IS NOT NULL OR verification_status = 'unverified')
);
CREATE UNIQUE INDEX observation_current_uq
  ON stat.observation (indicator_id, entity_id, disagg, period_label, dataset_id) WHERE is_current;
CREATE INDEX observation_entity_idx ON stat.observation (entity_id, indicator_id) WHERE is_current;
CREATE INDEX observation_indicator_idx ON stat.observation (indicator_id, period_end DESC) WHERE is_current;

-- Market price series (WFP). Money is NUMERIC, never float.
CREATE TABLE stat.price (
  market_id    text NOT NULL REFERENCES geo.feature,
  commodity    text NOT NULL,
  unit         text NOT NULL,
  pricetype    text NOT NULL,
  currency     char(3) NOT NULL,
  price        numeric(14,4) NOT NULL CHECK (price >= 0),
  usdprice     numeric(14,4),
  obs_date     date NOT NULL,
  dataset_id   text NOT NULL REFERENCES meta.dataset,
  version_id   bigint NOT NULL REFERENCES meta.dataset_version,
  PRIMARY KEY (market_id, commodity, unit, pricetype, obs_date)
);

-- ----------------------------------------------------------------- org ----

CREATE TABLE org.organization (
  org_id     text PRIMARY KEY,
  name       text NOT NULL,
  acronym    text,
  org_type   text,
  names      jsonb NOT NULL DEFAULT '[]'::jsonb,
  dataset_id text NOT NULL REFERENCES meta.dataset,
  norm       text GENERATED ALWAYS AS (geo.norm(coalesce(acronym,'') || ' ' || name)) STORED
);
CREATE INDEX organization_trgm ON org.organization USING gin (norm gin_trgm_ops);

CREATE TABLE org.presence (
  org_id      text NOT NULL REFERENCES org.organization,
  entity_id   text NOT NULL REFERENCES geo.entity,
  sector      text NOT NULL,
  period_label text NOT NULL,
  activities  integer NOT NULL DEFAULT 1,
  attrs       jsonb NOT NULL DEFAULT '{}'::jsonb,
  dataset_id  text NOT NULL REFERENCES meta.dataset,
  version_id  bigint NOT NULL REFERENCES meta.dataset_version,
  PRIMARY KEY (org_id, entity_id, sector, period_label, dataset_id)
);
CREATE INDEX presence_entity_idx ON org.presence (entity_id);
