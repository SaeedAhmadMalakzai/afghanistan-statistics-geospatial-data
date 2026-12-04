-- 007: close the gaps the 28 Nov 2026 review left open.
--   1. History for tables that loaders update in place (boundaries, names, features, events, partners, prices).
--   2. Durable approvals: an approved version is a state, not a background thread.
--   3. Values that disappear from a source can be withdrawn by a reviewer (never silently).
--   4. Admin sessions that sign-out really ends.

-- ------------------------------------------------------------ 1. row history
-- Observations already keep their own history (superseded rows). Every other loaded table is updated
-- in place, so the row that is about to change or disappear is copied here first.
CREATE TABLE meta.row_history (
  history_id   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  table_name   text NOT NULL,
  row_key      text NOT NULL,                       -- key columns joined with '|'
  op           text NOT NULL CHECK (op IN ('update','delete')),
  changed_at   timestamptz NOT NULL DEFAULT now(),
  txid         bigint NOT NULL DEFAULT txid_current(),
  dataset_id   text,
  version_id   bigint,                              -- dataset version the old row came from
  replaced_by_version_id bigint,                    -- dataset version that changed it (updates)
  old_row      jsonb NOT NULL                       -- the row as it was; geometry as GeoJSON
);
CREATE INDEX row_history_key_idx ON meta.row_history (table_name, row_key, changed_at DESC);
CREATE INDEX row_history_version_idx ON meta.row_history (version_id);

-- Append-only, like the audit log. The one exception: the transaction that wrote a history row may
-- still take it back (a loader that deletes and re-inserts an identical row changed nothing).
CREATE FUNCTION meta.row_history_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.txid <> txid_current() THEN
    RAISE EXCEPTION 'meta.row_history is append-only';
  END IF;
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER row_history_append_only BEFORE UPDATE OR DELETE ON meta.row_history
  FOR EACH ROW EXECUTE FUNCTION meta.row_history_guard();

-- Arguments: key columns (comma separated), then columns to ignore when deciding whether a row changed
-- (the version stamp and values derived from other columns).
CREATE FUNCTION meta.keep_history() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  keys   text[] := string_to_array(TG_ARGV[0], ',');
  ignore text[] := string_to_array(coalesce(TG_ARGV[1], ''), ',');
  old_j  jsonb  := to_jsonb(OLD) - ignore;
  key    text;
BEGIN
  IF TG_OP = 'UPDATE' AND old_j = (to_jsonb(NEW) - ignore) THEN
    RETURN NEW;                                     -- same content, new version stamp: not a change
  END IF;
  SELECT string_agg(old_j ->> k, '|' ORDER BY ord) INTO key FROM unnest(keys) WITH ORDINALITY AS u(k, ord);
  INSERT INTO meta.row_history (table_name, row_key, op, dataset_id, version_id, replaced_by_version_id, old_row)
  VALUES (TG_TABLE_SCHEMA || '.' || TG_TABLE_NAME, key, lower(TG_OP), old_j ->> 'dataset_id',
          (to_jsonb(OLD) ->> 'version_id')::bigint,
          CASE WHEN TG_OP = 'UPDATE' THEN (to_jsonb(NEW) ->> 'version_id')::bigint END, old_j);
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END $$;

-- For loaders that replace a slice with DELETE + INSERT: an identical row coming back in the same
-- transaction removes its history row again; a changed one turns the 'delete' into an 'update'.
CREATE FUNCTION meta.settle_history() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  keys   text[] := string_to_array(TG_ARGV[0], ',');
  ignore text[] := string_to_array(coalesce(TG_ARGV[1], ''), ',');
  new_j  jsonb  := to_jsonb(NEW) - ignore;
  tbl    text   := TG_TABLE_SCHEMA || '.' || TG_TABLE_NAME;
  key    text;
BEGIN
  SELECT string_agg(new_j ->> k, '|' ORDER BY ord) INTO key FROM unnest(keys) WITH ORDINALITY AS u(k, ord);
  DELETE FROM meta.row_history h
   WHERE h.table_name = tbl AND h.row_key = key AND h.txid = txid_current() AND h.op = 'delete' AND h.old_row = new_j;
  UPDATE meta.row_history h
     SET op = 'update', replaced_by_version_id = (to_jsonb(NEW) ->> 'version_id')::bigint
   WHERE h.table_name = tbl AND h.row_key = key AND h.txid = txid_current() AND h.op = 'delete';
  RETURN NULL;
END $$;

CREATE TRIGGER entity_history BEFORE UPDATE OR DELETE ON geo.entity FOR EACH ROW
  EXECUTE FUNCTION meta.keep_history('entity_id', 'version_id,last_verified_at,centroid,bbox,area_km2');
CREATE TRIGGER entity_name_history BEFORE UPDATE OR DELETE ON geo.entity_name FOR EACH ROW
  EXECUTE FUNCTION meta.keep_history('entity_id,name,lang,dataset_id', 'norm,tkey');
CREATE TRIGGER entity_name_settle AFTER INSERT ON geo.entity_name FOR EACH ROW
  EXECUTE FUNCTION meta.settle_history('entity_id,name,lang,dataset_id', 'norm,tkey');
CREATE TRIGGER boundary_history BEFORE UPDATE OR DELETE ON geo.boundary FOR EACH ROW
  EXECUTE FUNCTION meta.keep_history('dataset_id,source_code', 'version_id,geom_low,area_km2,match_iou,match_note');
CREATE TRIGGER feature_history BEFORE UPDATE OR DELETE ON geo.feature FOR EACH ROW
  EXECUTE FUNCTION meta.keep_history('feature_id', 'version_id,adm1_id,adm2_id');
CREATE TRIGGER area_history BEFORE UPDATE OR DELETE ON geo.area FOR EACH ROW
  EXECUTE FUNCTION meta.keep_history('area_id', 'version_id');
CREATE TRIGGER event_history BEFORE UPDATE OR DELETE ON geo.event FOR EACH ROW
  EXECUTE FUNCTION meta.keep_history('event_id', 'version_id,adm1_id,adm2_id');
CREATE TRIGGER event_settle AFTER INSERT ON geo.event FOR EACH ROW
  EXECUTE FUNCTION meta.settle_history('event_id', 'version_id,adm1_id,adm2_id');
CREATE TRIGGER organization_history BEFORE UPDATE OR DELETE ON org.organization FOR EACH ROW
  EXECUTE FUNCTION meta.keep_history('org_id', 'norm');
CREATE TRIGGER presence_history BEFORE UPDATE OR DELETE ON org.presence FOR EACH ROW
  EXECUTE FUNCTION meta.keep_history('org_id,entity_id,sector,period_label,dataset_id', 'version_id');
CREATE TRIGGER presence_settle AFTER INSERT ON org.presence FOR EACH ROW
  EXECUTE FUNCTION meta.settle_history('org_id,entity_id,sector,period_label,dataset_id', 'version_id');
CREATE TRIGGER price_history BEFORE UPDATE OR DELETE ON stat.price FOR EACH ROW
  EXECUTE FUNCTION meta.keep_history('market_id,commodity,unit,pricetype,obs_date', 'version_id');
-- geo.network (road and river segments) is left out on purpose: about 275,000 OpenStreetMap segments
-- per load, whose history OpenStreetMap itself keeps.

-- ------------------------------------------------------- 2. durable approvals
-- 'approved' = every finding on a held version was accepted; it publishes as soon as a worker picks it up
-- (the API thread at once, the scheduler otherwise), so a restart between decision and load loses nothing.
ALTER TABLE meta.dataset_version DROP CONSTRAINT dataset_version_status_check;
ALTER TABLE meta.dataset_version ADD CONSTRAINT dataset_version_status_check
  CHECK (status IN ('fetched','validated','published','pending_review','approved','rejected','superseded','failed'));
-- Where each archived file belongs in the working folder, so the reviewed bytes can be put back before loading.
ALTER TABLE meta.dataset_version ADD COLUMN work_paths text;

-- ------------------------------------------------------- 3. withdrawn values
ALTER TABLE meta.review_item DROP CONSTRAINT review_item_kind_check;
ALTER TABLE meta.review_item ADD CONSTRAINT review_item_kind_check
  CHECK (kind IN ('conflict','anomaly','changed_dataset','high_impact','low_confidence','boundary_discrepancy',
                  'missing_value'));

ALTER TABLE stat.observation ADD COLUMN withdrawn_at timestamptz;
ALTER TABLE stat.observation ADD COLUMN withdrawn_reason text;
ALTER TABLE stat.observation DROP CONSTRAINT observation_check2;
ALTER TABLE stat.observation ADD CONSTRAINT observation_not_current_has_reason
  CHECK (is_current OR superseded_by IS NOT NULL OR withdrawn_at IS NOT NULL OR verification_status = 'unverified');
ALTER TABLE stat.observation ADD CONSTRAINT observation_withdrawn_is_not_current
  CHECK (withdrawn_at IS NULL OR (NOT is_current AND withdrawn_reason IS NOT NULL));

-- --------------------------------------------------------- 4. admin sessions
-- The cookie carries a random id; only its SHA-256 is stored. Sign-out sets revoked_at.
CREATE TABLE meta.admin_session (
  sid_hash    text PRIMARY KEY CHECK (sid_hash ~ '^[0-9a-f]{64}$'),
  actor       text NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now(),
  expires_at  timestamptz NOT NULL,
  revoked_at  timestamptz
);
CREATE INDEX admin_session_expiry_idx ON meta.admin_session (expires_at);

-- ------------------------------------------- 5. where a Pashto name came from
-- COD-AB has English and Dari names only. A Pashto display name taken from another dataset keeps its origin.
ALTER TABLE geo.entity ADD COLUMN name_ps_dataset text REFERENCES meta.dataset;
