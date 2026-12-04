-- Puts the database :new in the place of :live and keeps what was live as :kept (scripts/publish.sh restore, rollback).
-- Run while connected to another database of the same server (postgres). psql variables: new, live, kept, reader.
--
-- The new copy is complete and checked before this runs, so readers lose the data for about a second and not
-- for the length of a load. The live database is never closed to new sessions: ending the sessions inside and
-- changing the two names travel as one message and run as one transaction. A statement that fails (a session
-- this login may not end, a dropped connection) leaves both databases under the names they had, open.
\set ON_ERROR_STOP on
-- Nothing is touched unless the copy to swap in is there.
SELECT NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'new') AS no_new \gset
\if :no_new
  DO $$ BEGIN RAISE EXCEPTION 'the database to swap in does not exist'; END $$;
\endif
SELECT format('DROP DATABASE IF EXISTS %I WITH (FORCE)', :'kept') \gexec
SELECT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'live') AS has_live \gset
-- Only sessions this login may end are ended: the read-only login's and its own. A hosted server's own workers
-- (autovacuum comes within a minute of a load) are not this login's to end, and asking would be an error;
-- RENAME sends them away itself and waits five seconds for whatever else is inside.
\if :has_live
  SELECT format('SELECT count(pg_terminate_backend(pid)) AS sessions_ended FROM pg_stat_activity '
                'WHERE datname IN (%L, %L) AND usename IN (%L, current_user) AND pid <> pg_backend_pid(); '
                'ALTER DATABASE %I RENAME TO %I; ALTER DATABASE %I RENAME TO %I',
                :'live', :'new', :'reader', :'live', :'kept', :'new', :'live') \gexec
\else
  SELECT format('SELECT count(pg_terminate_backend(pid)) AS sessions_ended FROM pg_stat_activity '
                'WHERE datname = %L AND usename IN (%L, current_user) AND pid <> pg_backend_pid(); '
                'ALTER DATABASE %I RENAME TO %I', :'new', :'reader', :'new', :'live') \gexec
\endif
