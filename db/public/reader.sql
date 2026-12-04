-- Gives the public API's login read access to what that API reads, and nothing else (scripts/publish.sh).
-- psql variable: reader (role name). The role itself is created by the script, which holds its password.
--
-- Tables are named one by one: a table added later cannot be read until it is added here. The tests of the
-- read-only API run under these very grants before a copy is published (scripts/publish.sh database), so a
-- table the API needs and this file forgot stops the publish and not the live site.
\set ON_ERROR_STOP on
REVOKE ALL ON ALL TABLES IN SCHEMA geo, stat, meta, org, public FROM :"reader";
GRANT USAGE ON SCHEMA geo, stat, meta, org, public TO :"reader";
GRANT SELECT ON geo.entity, geo.entity_name, geo.boundary, geo.feature, geo.network, geo.event, geo.area TO :"reader";
GRANT SELECT ON stat.indicator, stat.observation, stat.price, stat.trade_flow, stat.v_obs, stat.v_headline TO :"reader";
GRANT SELECT ON org.organization, org.presence, org.project TO :"reader";
GRANT SELECT ON meta.source, meta.dataset, meta.dataset_version, meta.ingestion_run, meta.review_item TO :"reader";
GRANT SELECT ON public.spatial_ref_sys, public.geometry_columns, public.geography_columns TO :"reader";
-- The three tables below are empty in the public copy; the login cannot read them either.
REVOKE ALL ON meta.row_history, meta.audit_log, meta.admin_session FROM :"reader";
-- No table can be made in this database, not even a temporary one, also by a session that asks for a writing
-- transaction. That is this database only: every login of a server may make a temporary table in the server's
-- other databases unless their owner takes that away, and this script does not reach into them.
SELECT format('REVOKE TEMPORARY ON DATABASE %I FROM PUBLIC', current_database()) \gexec
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
-- One thing needs no table: a large object, which any login may store through the server's own functions. They
-- are taken from everyone here. Only a superuser may do that, so on a hosted server whose administrator is
-- not one the lines below end in a warning and change nothing; scripts/check_public.py says which it was.
SELECT format('REVOKE EXECUTE ON FUNCTION pg_catalog.%I(%s) FROM PUBLIC', proname, pg_get_function_identity_arguments(oid))
FROM pg_proc WHERE pronamespace = 'pg_catalog'::regnamespace AND proname IN ('lo_creat', 'lo_create', 'lo_from_bytea')
ORDER BY 1 \gexec
-- Defaults for the login. A session can change them for itself, so they are a courtesy to the database and
-- not the protection: that is the absence of any right to write, above.
ALTER ROLE :"reader" SET default_transaction_read_only = on;
ALTER ROLE :"reader" SET statement_timeout = '20s';
ALTER ROLE :"reader" SET idle_in_transaction_session_timeout = '30s';
