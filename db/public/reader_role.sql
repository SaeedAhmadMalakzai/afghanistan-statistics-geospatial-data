-- Makes the read-only login if the server does not have it (scripts/publish.sh). A login that is there keeps
-- its password: the live site is signed in with it, so loading a copy must never change it.
-- psql variable: reader (role name). The password is read from the environment variable READER_PASSWORD, so it is
-- never part of a command line.
\set ON_ERROR_STOP on
\getenv pw READER_PASSWORD
\if :{?pw}
\else
  \set pw ''
\endif
SELECT NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'reader') AS is_new, :'pw' = '' AS no_password \gset
\if :is_new
  \if :no_password
    DO $$ BEGIN RAISE EXCEPTION 'no password was given for the login to make'; END $$;
  \endif
  CREATE ROLE :"reader" LOGIN PASSWORD :'pw';
\endif
