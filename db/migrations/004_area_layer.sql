-- Thematic polygons that are not administrative units (food-security phase areas, livelihood zones).
CREATE TABLE geo.area (
  area_id      text PRIMARY KEY,
  layer        text NOT NULL,
  value        numeric,
  label        text,
  attrs        jsonb NOT NULL DEFAULT '{}'::jsonb,
  geom         geometry(MultiPolygon,4326) NOT NULL,
  valid_from   date,
  valid_to     date,
  dataset_id   text NOT NULL REFERENCES meta.dataset,
  version_id   bigint NOT NULL REFERENCES meta.dataset_version,
  verification_status text NOT NULL CHECK (verification_status IN ('verified','provisional','unverified')),
  is_current   boolean NOT NULL DEFAULT true
);
CREATE INDEX area_geom_gix ON geo.area USING gist (geom);
CREATE INDEX area_layer_idx ON geo.area (layer) WHERE is_current;
