-- 008: fixes from the independent review of migration 007 (29 Nov 2026).
--   1. A history row names the load that made the change. Until now it copied the changed row's own
--      dataset and version, which is wrong when one dataset changes another's row (OSM names set the
--      Pashto display name on a COD-AB place) and empty for tables without a version column.
--   2. TRUNCATE cannot empty the append-only tables.
--   3. Indicator definitions keep their history too.

-- ------------------------------------------------- 1. who changed the row
-- A load announces itself for the length of its transaction:
--   SELECT set_config('naqsha.dataset_id', <dataset>, true), set_config('naqsha.version_id', <version>, true)
-- The triggers read those settings. Outside a load they are empty: replaced_by_version_id then falls
-- back to the new row's own version stamp (as in 007) and changed_by_dataset_id stays NULL (not known).
ALTER TABLE meta.row_history ADD COLUMN changed_by_dataset_id text;
COMMENT ON COLUMN meta.row_history.dataset_id IS 'dataset the old row belonged to';
COMMENT ON COLUMN meta.row_history.version_id IS 'dataset version the old row came from';
COMMENT ON COLUMN meta.row_history.changed_by_dataset_id IS
  'dataset whose load changed or removed the row; NULL = not recorded (rows written before migration 008, or a change outside a load)';
COMMENT ON COLUMN meta.row_history.replaced_by_version_id IS
  'version of changed_by_dataset_id whose load changed or removed the row. Rows written before migration 008 hold the new row''s own version stamp instead';

CREATE OR REPLACE FUNCTION meta.keep_history() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  keys    text[] := string_to_array(TG_ARGV[0], ',');
  ignore  text[] := string_to_array(coalesce(TG_ARGV[1], ''), ',');
  old_j   jsonb  := to_jsonb(OLD) - ignore;
  by_ds   text   := nullif(current_setting('naqsha.dataset_id', true), '');
  by_ver  bigint := nullif(current_setting('naqsha.version_id', true), '')::bigint;
  key     text;
BEGIN
  IF TG_OP = 'UPDATE' AND old_j = (to_jsonb(NEW) - ignore) THEN
    RETURN NEW;                                     -- same content, new version stamp: not a change
  END IF;
  SELECT string_agg(old_j ->> k, '|' ORDER BY ord) INTO key FROM unnest(keys) WITH ORDINALITY AS u(k, ord);
  INSERT INTO meta.row_history (table_name, row_key, op, dataset_id, version_id, replaced_by_version_id,
                                changed_by_dataset_id, old_row)
  VALUES (TG_TABLE_SCHEMA || '.' || TG_TABLE_NAME, key, lower(TG_OP), old_j ->> 'dataset_id',
          (to_jsonb(OLD) ->> 'version_id')::bigint,
          coalesce(by_ver, CASE WHEN TG_OP = 'UPDATE' THEN (to_jsonb(NEW) ->> 'version_id')::bigint END),
          by_ds, old_j);
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION meta.settle_history() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  keys    text[] := string_to_array(TG_ARGV[0], ',');
  ignore  text[] := string_to_array(coalesce(TG_ARGV[1], ''), ',');
  new_j   jsonb  := to_jsonb(NEW) - ignore;
  tbl     text   := TG_TABLE_SCHEMA || '.' || TG_TABLE_NAME;
  by_ver  bigint := nullif(current_setting('naqsha.version_id', true), '')::bigint;
  key     text;
BEGIN
  SELECT string_agg(new_j ->> k, '|' ORDER BY ord) INTO key FROM unnest(keys) WITH ORDINALITY AS u(k, ord);
  DELETE FROM meta.row_history h
   WHERE h.table_name = tbl AND h.row_key = key AND h.txid = txid_current() AND h.op = 'delete' AND h.old_row = new_j;
  UPDATE meta.row_history h
     SET op = 'update', replaced_by_version_id = coalesce(by_ver, (to_jsonb(NEW) ->> 'version_id')::bigint)
   WHERE h.table_name = tbl AND h.row_key = key AND h.txid = txid_current() AND h.op = 'delete';
  RETURN NULL;
END $$;

-- ------------------------------------------------------ 2. no TRUNCATE
-- Row triggers do not fire on TRUNCATE, so the append-only rule needs its own statement trigger.
CREATE FUNCTION meta.append_only_no_truncate() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION '%.% is append-only', TG_TABLE_SCHEMA, TG_TABLE_NAME;
END $$;
CREATE TRIGGER row_history_no_truncate BEFORE TRUNCATE ON meta.row_history
  FOR EACH STATEMENT EXECUTE FUNCTION meta.append_only_no_truncate();
CREATE TRIGGER audit_log_no_truncate BEFORE TRUNCATE ON meta.audit_log
  FOR EACH STATEMENT EXECUTE FUNCTION meta.append_only_no_truncate();

-- ------------------------------------------- 3. indicator definitions
-- Loaders upsert indicator definitions (name, unit, how to read it). A changed definition changes
-- what every value of that indicator means, so the earlier one is kept.
CREATE TRIGGER indicator_history BEFORE UPDATE OR DELETE ON stat.indicator FOR EACH ROW
  EXECUTE FUNCTION meta.keep_history('indicator_id', '');
