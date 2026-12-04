-- Scrubs the staging copy of the database before it becomes the public copy (scripts/publish.sh database).
--
-- The copy arrives without the rows of meta.row_history, meta.audit_log and meta.admin_session: pg_dump is told
-- to leave them out. The row history holds every row the sensitive-site rule ever removed, so it must never
-- leave the build machine. What is left here is everything else the public API never serves.
\set ON_ERROR_STOP on

BEGIN;
SET LOCAL session_replication_role = replica;   -- history triggers stay silent: scrubbing is not a data change

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM meta.row_history) OR EXISTS (SELECT 1 FROM meta.audit_log)
     OR EXISTS (SELECT 1 FROM meta.admin_session) THEN
    RAISE EXCEPTION 'row history, audit log or session rows reached the staging copy';
  END IF;
END $$;

-- Of the run log the public API reads one thing: the status of each dataset's newest run.
DELETE FROM meta.ingestion_run r
  WHERE r.run_id <> (SELECT max(x.run_id) FROM meta.ingestion_run x WHERE x.dataset_id = r.dataset_id);
UPDATE meta.ingestion_run SET error = NULL, stats = '{}';                -- error texts can quote local paths
-- Of a version the API serves its status, row count, hash and date. The rule a load ran under stays too:
-- the tests run against this copy ask for it (ingest/reapply.py).
UPDATE meta.dataset_version SET local_path = NULL, work_paths = NULL, notes = NULL,   -- where files sit on the build machine
       validation = CASE WHEN validation ? 'sensitive_rule'
                         THEN jsonb_build_object('sensitive_rule', validation -> 'sensitive_rule') ELSE '{}'::jsonb END;
DELETE FROM meta.review_item WHERE status <> 'open';                     -- decided items are never served
-- A finding on a version that is not the published one is about data this copy does not hold (a version still
-- waiting for review) or no longer shows (a version since replaced). The API lists neither, so neither travels.
DELETE FROM meta.review_item r USING meta.dataset_version v
  WHERE v.version_id = r.version_id AND v.status <> 'published';
DELETE FROM geo.feature WHERE NOT is_current;                            -- only current rows are ever served
DELETE FROM geo.network WHERE NOT is_current;
DELETE FROM geo.area WHERE NOT is_current;
-- Prices of a market that is no longer current went with it (the foreign key is silent in this transaction).
DELETE FROM stat.price p WHERE NOT EXISTS (SELECT 1 FROM geo.feature f WHERE f.feature_id = p.market_id);
-- Roads and rivers reach the public page as tile archives drawn on the build machine. The public API only
-- counts the rows, so their lines stay behind: they were more than half of the copy.
ALTER TABLE geo.network ALTER COLUMN geom DROP NOT NULL;
UPDATE geo.network SET geom = NULL;
COMMIT;

-- Extensions the image ships with and the schema never asked for (db/migrations/001_core.sql names the three it needs).
DROP EXTENSION IF EXISTS postgis_tiger_geocoder;
DROP EXTENSION IF EXISTS postgis_topology;
DROP EXTENSION IF EXISTS fuzzystrmatch;
DROP SCHEMA IF EXISTS tiger, tiger_data, topology CASCADE;
VACUUM FULL geo.network;
ANALYZE;

-- Three guards close the scrub. The deletions above ran with foreign keys silent, so the first one looks for
-- a row that points at a row no longer there.
DO $$
DECLARE c record; n bigint; found text := '';
BEGIN
  FOR c IN SELECT con.conname, con.conrelid::regclass::text child, con.confrelid::regclass::text parent,
                  (SELECT string_agg(format('c.%I = p.%I', a.attname, b.attname), ' AND ')
                   FROM unnest(con.conkey, con.confkey) AS k(child_col, parent_col)
                   JOIN pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = k.child_col
                   JOIN pg_attribute b ON b.attrelid = con.confrelid AND b.attnum = k.parent_col) AS same,
                  (SELECT string_agg(format('c.%I IS NOT NULL', a.attname), ' AND ')
                   FROM unnest(con.conkey) AS k(child_col)
                   JOIN pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = k.child_col) AS filled
           FROM pg_constraint con JOIN pg_namespace ns ON ns.oid = con.connamespace
           WHERE con.contype = 'f' AND ns.nspname IN ('geo', 'stat', 'meta', 'org') LOOP
    EXECUTE format('SELECT count(*) FROM %s c WHERE %s AND NOT EXISTS (SELECT 1 FROM %s p WHERE %s)',
                   c.child, c.filled, c.parent, c.same) INTO n;
    IF n > 0 THEN found := found || format(' %s.%s (%s rows)', c.child, c.conname, n); END IF;
  END LOOP;
  IF found <> '' THEN RAISE EXCEPTION 'rows point at rows the scrub removed:%', found; END IF;
END $$;

-- The second and third read the texts left in the copy. None may name a folder of the build machine (a local
-- path starts the text, follows a space, a quote, a bracket or one of = : ; > ` {, or stands in a file: address;
-- a path from the home folder starts with ~/; the same words inside a web address do not count). And no text this project writes itself (notes, methods, descriptions, the registry, review items) may
-- carry its working name, which readers are never shown. Names of places and organisations are left alone:
-- they are spelled as their sources spell them, and OpenStreetMap has a village called Naqsha.
DO $$
DECLARE c record; n bigint; found text := '';
BEGIN
  FOR c IN SELECT table_schema s, table_name t, column_name col FROM information_schema.columns
           JOIN information_schema.tables USING (table_schema, table_name)
           WHERE table_schema IN ('geo', 'stat', 'meta', 'org', 'public') AND table_type = 'BASE TABLE'
             AND data_type IN ('text', 'character varying', 'json', 'jsonb') AND table_name <> 'spatial_ref_sys' LOOP
    EXECUTE format('SELECT count(*) FROM %I.%I WHERE %I::text ~ %L', c.s, c.t, c.col,
                   '(^|[[:space:]"''=:;>`{(\[,]|file:/*)(/(Users|home|root|tmp|private|var|opt|Volumes)/|~/)') INTO n;
    IF n > 0 THEN found := found || format(' a local path in %s.%s.%s (%s rows);', c.s, c.t, c.col, n); END IF;
    IF c.s IN ('stat', 'meta') THEN
      EXECUTE format('SELECT count(*) FROM %I.%I WHERE %I::text ~* %L', c.s, c.t, c.col, 'naqsha') INTO n;
      IF n > 0 THEN found := found || format(' the working name in %s.%s.%s (%s rows);', c.s, c.t, c.col, n); END IF;
    END IF;
  END LOOP;
  IF found <> '' THEN RAISE EXCEPTION 'the staging copy still holds:%', found; END IF;
END $$;
