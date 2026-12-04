#!/bin/bash
# Builds and publishes the public copy (the site named in deploy/vercel/.env.site).
#
#   scripts/publish.sh tiles      draw the map tiles into static archives and check them against the database
#   scripts/publish.sh database   make a scrubbed copy of the database, test it under the public login's rights, dump it
#   scripts/publish.sh upload     send archives the file store does not have yet (they are named by content)
#   scripts/publish.sh restore    load the dump into a second hosted database, check it, then swap it in for the live one
#   scripts/publish.sh site       build the page and assemble deploy/vercel
#   scripts/publish.sh deploy     assemble the site again and deploy it to production
#   scripts/publish.sh check      test the live site
#   scripts/publish.sh prune      delete what the present build no longer names: old archives, the previous database
#   scripts/publish.sh rollback   put the previous hosted database back in place (possible until prune has run)
#   scripts/publish.sh all        tiles database upload restore site deploy check prune, in that order
#   scripts/publish.sh rehearse   try restore, swap, rollback and prune against this machine's own database server
#
# Nothing here reaches the internet before the local checks pass: the tile archives are compared with the
# database, and the database copy runs the read-only API tests before it is dumped. upload, restore, site and
# deploy first ask whether the builds on disk still belong together and were made under the present
# sensitive-site rule (python -m naqsha.cli publish-guard), so a run of only some steps cannot send an older build.
# Passwords and connection strings travel in environment variables and pipes, never as process arguments.
# The read-only login's password is read from the Keychain and never made up on the way: a step that cannot
# read it stops. The live database is never closed: a swap that fails changes nothing (db/public/swap.sql).
# Needs: Docker (container naqsha-db), the project .env, and deploy/vercel/.env.local (vercel env pull).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/data/build/public"
SITE_DIR="$ROOT/deploy/vercel"
SQL="$ROOT/db/public"
PY="$ROOT/.venv/bin/python"
# Where the public copy lives. The three values are this installation's own and are not part of the source:
# deploy/vercel/.env.site (never committed; see .env.site.example there), or the same names in the environment.
if [ -f "$SITE_DIR/.env.site" ]; then
  # shellcheck disable=SC1091
  . "$SITE_DIR/.env.site"
fi
SITE_URL="${NAQSHA_SITE_URL:?set NAQSHA_SITE_URL in deploy/vercel/.env.site (see .env.site.example)}"
STORE_URL="${NAQSHA_TILE_STORE_URL:?set NAQSHA_TILE_STORE_URL in deploy/vercel/.env.site (see .env.site.example)}"
KEYCHAIN_ITEM="${NAQSHA_READER_KEYCHAIN_ITEM:?set NAQSHA_READER_KEYCHAIN_ITEM in deploy/vercel/.env.site (see .env.site.example)}"
CONTAINER="naqsha-db"; DB_USER="naqsha"; LOCAL_DB="naqsha"; STAGING_DB="naqsha_public"; GATE_ROLE="publish_gate_reader"
KEYCHAIN_NO_ITEM=44                       # exit status of 'security' when the item does not exist
SWAP_TRIES="${SWAP_TRIES:-3}"
HOSTED_ROOM_MB="${HOSTED_ROOM_MB:-480}"   # the hosted plan holds 512 MB; a swap needs the live copy and the new one at once
LIBPQ_ENV=(-e PGHOST -e PGPORT -e PGUSER -e PGPASSWORD -e PGDATABASE -e PGSSLMODE -e PGCHANNELBINDING -e PGOPTIONS)

local_env() { set -a; . "$ROOT/.env"; set +a; }
site_env()  { [ -f "$SITE_DIR/.env.local" ] || { echo "missing $SITE_DIR/.env.local: run 'vercel env pull .env.local --environment development' there" >&2; exit 1; }
              set -a; . "$SITE_DIR/.env.local"; set +a; }
manifest()  { "$PY" -c 'import json,sys; m=json.load(open(sys.argv[1])); [print(k, v["file"]) for k, v in m["archives"].items()]' "$OUT/tiles.json"; }
guard()     { ( local_env; cd "$ROOT/backend"; "$PY" -m naqsha.cli publish-guard ) || { echo "stopped: the builds on disk may not be sent as they are" >&2; exit 1; }; }

# Rewrites the connection string in $CONN: another database ($1), and another login when $2 and $LOGIN_PASSWORD are given.
conn_for() {
  CONN="$CONN" DB="$1" LOGIN="${2:-}" "$PY" -c '
import os, urllib.parse as u
p = u.urlsplit(os.environ["CONN"]); login = os.environ["LOGIN"]
netloc = p.netloc
if login:
    netloc = u.quote(login, safe="") + ":" + u.quote(os.environ["LOGIN_PASSWORD"], safe="") + "@" + p.netloc.rpartition("@")[2]
print(u.urlunsplit(p._replace(netloc=netloc, path="/" + os.environ["DB"])))'
}
# Prints the libpq environment variables for database $1 of the server in $CONN, as shell assignments.
pg_env() {
  CONN="$CONN" DB="$1" "$PY" -c '
import os, shlex, urllib.parse as u
p = u.urlsplit(os.environ["CONN"]); q = dict(u.parse_qsl(p.query))
env = {"PGHOST": p.hostname or "", "PGPORT": str(p.port or 5432), "PGUSER": u.unquote(p.username or ""),
       "PGPASSWORD": u.unquote(p.password or ""), "PGDATABASE": os.environ["DB"], "PGSSLMODE": q.get("sslmode", "prefer"),
       "PGCHANNELBINDING": q.get("channel_binding", ""), "PGOPTIONS": q.get("options", "")}
print("\n".join(f"export {k}={shlex.quote(v)}" for k, v in env.items() if v))'
}
# hosted <database> <command...>: runs psql or pg_restore inside the database container against the target server.
hosted() {
  local db="$1"; shift
  ( unset PGHOST PGPORT PGUSER PGPASSWORD PGDATABASE PGSSLMODE PGCHANNELBINDING PGOPTIONS
    eval "$(CONN="${HOSTED_AS:-$TARGET_ADMIN}" pg_env "$db")"
    docker exec -i "${LIBPQ_ENV[@]}" ${READER_PASSWORD:+-e READER_PASSWORD} "$CONTAINER" "$@" )
}

# ---------------------------------------------------------------- where a copy is published to

# The hosted database of the live site.
target_hosted() {
  site_env
  unset REHEARSAL_PASSWORD SWAP_ADMIN   # a rehearsal's throwaway password or login never stands in for the live ones
  TARGET="the hosted database"; TARGET_ADMIN="$ADMIN_DATABASE_URL_UNPOOLED"
  LIVE_DB="atlas"; READER="site_reader"; READER_ADDRESS="postgresql://$ADMIN_PGHOST/?sslmode=require"
}
# This machine's own server, under names nothing else uses: the same steps, tried where a mistake costs nothing.
target_rehearsal() {
  local_env
  TARGET="this machine's server (rehearsal)"; TARGET_ADMIN="postgresql://$DB_USER@/postgres"
  LIVE_DB="atlas_rehearsal"; READER="site_reader_rehearsal"
  # The swap runs as a login that is no superuser, as on a hosted server: it owns the rehearsal's databases,
  # may end the read-only login's sessions and nothing else (step_rehearse makes it).
  SWAP_ROLE="${LIVE_DB}_admin"; SWAP_ADMIN="postgresql://$SWAP_ROLE@/postgres"
  READER_ADDRESS="$NAQSHA_DB_URL"   # host and port are taken from it; reader_url puts the rehearsal login in
  REHEARSAL_PASSWORD="${REHEARSAL_PASSWORD:-$(openssl rand -hex 24)}"; export REHEARSAL_PASSWORD
}
# The read-only login's password, from the macOS Keychain; a throwaway one in a rehearsal. It is only read here.
# A Keychain that cannot be read (locked, access denied, a session without it) is an error and never "no
# password yet": otherwise the live login would get a new password that is stored nowhere.
# Call it as a statement of its own (pw="$(reader_password)" || exit 1): a failure inside an assignment that
# prefixes a command, or at the head of a pipe, does not stop that command.
reader_password() {
  if [ -n "${REHEARSAL_PASSWORD:-}" ]; then printf '%s' "$REHEARSAL_PASSWORD"; return 0; fi
  local pw status=0
  pw="$(security find-generic-password -s "$KEYCHAIN_ITEM" -a "$READER" -w 2>/dev/null)" || status=$?
  if [ "$status" -ne 0 ] || [ -z "$pw" ]; then
    echo "could not read the Keychain item $KEYCHAIN_ITEM (security exit $status). Unlock the login keychain and run again; nothing was changed." >&2
    return 1
  fi
  printf '%s' "$pw"
}
# Makes the password of a login the server does not have yet, and only when the Keychain answers that it holds
# none. It is stored, read back and compared before anything is sent to the server.
make_reader_password() {
  local pw back status=0
  security find-generic-password -s "$KEYCHAIN_ITEM" -a "$READER" > /dev/null 2>&1 || status=$?
  [ "$status" -ne 0 ] || return 0                                   # there is one: it is used as it is
  if [ "$status" -ne "$KEYCHAIN_NO_ITEM" ]; then
    echo "the Keychain did not answer 'no such item' for $KEYCHAIN_ITEM (security exit $status): no password is made" >&2
    return 1
  fi
  pw="$(openssl rand -base64 36 | tr -d '/+=\n' | cut -c1-40)"
  # Through the tool's own command reader, so the password is not an argument of any process.
  printf 'add-generic-password -s %s -a %s -w %s -U\n' "$KEYCHAIN_ITEM" "$READER" "$pw" | security -i > /dev/null \
      || { echo "the Keychain did not take the new password" >&2; return 1; }
  back="$(security find-generic-password -s "$KEYCHAIN_ITEM" -a "$READER" -w 2>/dev/null)" || true
  [ "$back" = "$pw" ] || { echo "the Keychain did not give the new password back: nothing was sent to the server" >&2; return 1; }
}
# The connection string a reader uses for database $1: the read-only login, on the pooled host for the live site.
reader_url() {
  local pw; pw="$(reader_password)" || return 1
  CONN="$READER_ADDRESS" LOGIN_PASSWORD="$pw" conn_for "$1" "$READER"
}
# Runs the checker's database part as the read-only login on database $1. No address, no check, is an error.
check_as_reader() {
  local url; url="$(reader_url "$1")" || exit 1
  [ -n "$url" ] || { echo "no address for the read-only login: the checks would have been skipped" >&2; exit 1; }
  READER_URL="$url" "$PY" "$ROOT/scripts/check_public.py" --database
}

# ---------------------------------------------------------------- steps

step_tiles() {
  local_env; cd "$ROOT/backend"
  "$PY" -m naqsha.cli tile-archives > /dev/null
  "$PY" -m naqsha.cli tile-archives --verify
}

step_database() {
  local_env; mkdir -p "$OUT"
  local psql_local=(docker exec -i "$CONTAINER" psql -q -U "$DB_USER" -v ON_ERROR_STOP=1)
  docker exec "$CONTAINER" dropdb -U "$DB_USER" --if-exists "$STAGING_DB"
  # The gate login is made anew each time (db/public/reader_role.sql sets a password only on a login it makes).
  docker exec "$CONTAINER" psql -q -U "$DB_USER" -d postgres -c "DROP ROLE IF EXISTS $GATE_ROLE"
  docker exec "$CONTAINER" createdb -U "$DB_USER" "$STAGING_DB"
  # The three tables left out hold sessions, the audit log and every row the sensitive-site rule removed.
  # The three extensions left out come with the database image; the schema never uses them (db/migrations/001_core.sql).
  docker exec "$CONTAINER" sh -ec "
      pg_dump -U $DB_USER -Fc -N tiger -N tiger_data -N topology \
          --exclude-table-data=meta.row_history --exclude-table-data=meta.audit_log --exclude-table-data=meta.admin_session \
          -f /tmp/staging.dump $LOCAL_DB
      pg_restore -l /tmp/staging.dump | grep -vE 'EXTENSION (- )?(postgis_tiger_geocoder|postgis_topology|fuzzystrmatch)' > /tmp/staging.list
      pg_restore -U $DB_USER --no-owner --exit-on-error -L /tmp/staging.list -d $STAGING_DB /tmp/staging.dump
      rm -f /tmp/staging.dump /tmp/staging.list"
  "${psql_local[@]}" -d "$STAGING_DB" < "$SQL/scrub.sql"

  # The read-only API tests, run against the copy as a login that holds exactly the public login's rights
  # (db/public/reader.sql): among them, that no stored feature or name is a sensitive site. A table the API reads
  # and the grants forgot fails here, on this machine.
  local gate_pw gate_url summary
  gate_pw="$(openssl rand -hex 24)"
  READER_PASSWORD="$gate_pw" docker exec -i -e READER_PASSWORD "$CONTAINER" psql -q -U "$DB_USER" -v ON_ERROR_STOP=1 \
      -d "$STAGING_DB" -v reader="$GATE_ROLE" < "$SQL/reader_role.sql"
  "${psql_local[@]}" -d "$STAGING_DB" -v reader="$GATE_ROLE" < "$SQL/reader.sql"
  gate_url="$(CONN="$NAQSHA_DB_URL" LOGIN_PASSWORD="$gate_pw" conn_for "$STAGING_DB" "$GATE_ROLE")"
  [ -n "$gate_url" ] || { echo "no address for the staging copy: the tests would have been skipped" >&2; exit 1; }
  summary="$( cd "$ROOT/backend" && NAQSHA_DB_URL="$gate_url" "$PY" -m pytest -q -p no:cacheprovider tests/test_api.py | tee /dev/stderr | tail -1 )"
  case "$summary" in
    *passed*) ;;
    *) echo "the tests against the staging copy did not pass" >&2; exit 1 ;;
  esac
  case "$summary" in
    *skipped*|*failed*|*error*) echo "a test against the staging copy was skipped or failed: $summary" >&2; exit 1 ;;
  esac

  docker exec "$CONTAINER" pg_dump -U "$DB_USER" -Fc --no-owner --no-acl "$STAGING_DB" > "$OUT/database.dump.part"
  mv "$OUT/database.dump.part" "$OUT/database.dump"
  "${psql_local[@]}" -At -d "$STAGING_DB" < "$SQL/counts.sql" | ( cd "$ROOT/backend" && "$PY" -m naqsha.cli publish-guard --record-dump > /dev/null )
  docker exec "$CONTAINER" dropdb -U "$DB_USER" "$STAGING_DB"
  docker exec "$CONTAINER" psql -q -U "$DB_USER" -d postgres -c "DROP ROLE IF EXISTS $GATE_ROLE"
  ls -lh "$OUT/database.dump"
}

step_upload() {
  guard
  cd "$SITE_DIR"
  manifest | while read -r layer file; do
    if curl -sfI -m 30 "$STORE_URL/tiles/$file" > /dev/null; then echo "in the store: $file"; continue; fi
    local src="$OUT/$file"; [ "$layer" = basemap ] && src="$ROOT/data/build/basemap-public.pmtiles"
    echo "uploading: $file"
    vercel blob put "$src" --pathname "tiles/$file" --access public --cache-control-max-age 31536000 \
        --content-type application/octet-stream > /dev/null
  done
}

after_load() { :; }   # the rehearsal hands a loaded copy to its non-superuser login here

# Loads the dump into database $1 of the target, gives the read-only login its rights there and checks the result.
load_copy() {
  local db="$1" has_login pw
  hosted postgres psql -q -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS $db WITH (FORCE)" -c "CREATE DATABASE $db" < /dev/null
  docker cp "$OUT/database.dump" "$CONTAINER:/tmp/public.dump"
  hosted "$db" pg_restore --no-owner --no-acl --exit-on-error -d "$db" /tmp/public.dump < /dev/null
  docker exec "$CONTAINER" rm -f /tmp/public.dump
  # The login keeps the password it has: the live site is signed in with it while this copy loads. Only a
  # server that has no such login yet gets one, with a password the Keychain holds or is given now.
  has_login="$(hosted postgres psql -qAt -v ON_ERROR_STOP=1 -c "SELECT count(*) FROM pg_roles WHERE rolname = '$READER'" < /dev/null)" || exit 1
  if [ "$has_login" = "0" ] && [ -z "${REHEARSAL_PASSWORD:-}" ]; then make_reader_password || exit 1; fi
  pw="$(reader_password)" || exit 1
  READER_PASSWORD="$pw" hosted "$db" psql -q -v ON_ERROR_STOP=1 -v reader="$READER" < "$SQL/reader_role.sql"
  hosted "$db" psql -q -v ON_ERROR_STOP=1 -v reader="$READER" < "$SQL/reader.sql"
  hosted "$db" psql -q -v ON_ERROR_STOP=1 -c "ANALYZE" < /dev/null
  # The loaded copy must hold what the dump held, and the read-only login must be able to read it and nothing more.
  hosted "$db" psql -qAt -v ON_ERROR_STOP=1 < "$SQL/counts.sql" | ( local_env; cd "$ROOT/backend"; "$PY" -m naqsha.cli publish-guard --match-dump )
  check_as_reader "$db"
  after_load "$db"
}

# swap <new> <kept>: the database <new> takes the live name; what was live is kept under <kept>.
# The live database is never closed for this, so a swap that does not complete leaves it as it was, open.
swap() {
  local try
  for try in $(seq 1 "$SWAP_TRIES"); do
    if HOSTED_AS="${SWAP_ADMIN:-}" hosted postgres psql -q -v ON_ERROR_STOP=1 -v new="$1" -v live="$LIVE_DB" -v kept="$2" \
          -v reader="$READER" < "$SQL/swap.sql"; then return 0; fi
    echo "swap attempt $try of $SWAP_TRIES did not complete" >&2
  done
  echo "the swap did not complete. The databases as they are now (name, MB, open to readers):" >&2
  databases >&2 || echo "(the server did not answer)" >&2
  exit 1
}

databases() { hosted postgres psql -qAt -v ON_ERROR_STOP=1 -c "SELECT datname, pg_database_size(datname) / 1048576, datallowconn FROM pg_database WHERE datname LIKE '${LIVE_DB}%' ORDER BY 1" < /dev/null; }

restore_into_target() {
  local next="${LIVE_DB}_next" previous="${LIVE_DB}_previous" live_mb new_mb in_place=0
  live_mb="$(databases | awk -F'|' -v d="$LIVE_DB" '$1 == d {print $2}')" || exit 1; live_mb="${live_mb:-0}"
  new_mb="$("$PY" -c 'import json,sys; print(json.load(open(sys.argv[1]))["database_bytes"] // 1048576 + 1)' "$OUT/database.json")"
  echo "$TARGET: the live copy is ${live_mb} MB, the new one about ${new_mb} MB, room for ${HOSTED_ROOM_MB} MB"
  if [ $(( live_mb + new_mb )) -gt "$HOSTED_ROOM_MB" ]; then
    if [ "${PUBLISH_IN_PLACE:-}" != "1" ]; then
      echo "not enough room to keep the live copy while the new one loads. Nothing was changed." >&2
      echo "To load over the live copy instead, run again with PUBLISH_IN_PLACE=1. The site then has no data until the" >&2
      echo "load ends, the previous copy is deleted first, and a copy that fails its checks stays under the live name." >&2
      exit 1
    fi
    in_place=1
  fi
  # Leftovers of an earlier run go now, not before the room was measured: there is room for two copies, not three.
  hosted postgres psql -q -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS $next WITH (FORCE)" -c "DROP DATABASE IF EXISTS $previous WITH (FORCE)" < /dev/null
  if [ "$in_place" = 1 ]; then
    echo "loading over the live copy: the site has no data until this ends, and there is no copy to go back to"
    load_copy "$LIVE_DB"
  else
    load_copy "$next"
    swap "$next" "$previous"
  fi
  databases
  echo "$LIVE_DB now holds the new copy on $TARGET"
}

step_restore() {
  guard; target_hosted
  restore_into_target
  echo "reader login: Keychain item $KEYCHAIN_ITEM. The previous copy stays as ${LIVE_DB}_previous until 'prune'; 'rollback' puts it back."
  stale_answers
}

# After the live name changes hands, answers of the copy it replaced are still about: say so, and empty the CDN.
stale_answers() {
  if ( cd "$SITE_DIR" && vercel cache purge --yes > /dev/null 2>&1 ); then echo "the CDN's kept answers were emptied"
  else echo "the CDN's kept answers could not be emptied: answers of the replaced copy may be served for up to 15 minutes" >&2; fi
  echo "a warm instance of the site keeps its own answers for up to 10 minutes more; 'deploy' ends that at once"
}

step_rollback() {
  target_hosted
  databases | grep -q "^${LIVE_DB}_previous|" || { echo "there is no previous copy to put back" >&2; exit 1; }
  swap "${LIVE_DB}_previous" "${LIVE_DB}_next"
  databases
  echo "the previous copy is live again; the copy it replaced is kept as ${LIVE_DB}_next until the next restore"
  echo "note: the copy put back is not checked against the present sensitive-site rule; it is the copy that was live before"
  stale_answers
}

# deploy/vercel/vercel.json is made from vercel.template.json: the address of the tile store is filled in here.
site_config() {
  STORE_URL="$STORE_URL" "$PY" -c '
import os, pathlib, sys
template = pathlib.Path(sys.argv[1]).read_text(encoding="utf-8")
if template.count("__TILE_STORE_URL__") != 1:
    sys.exit("vercel.template.json must hold __TILE_STORE_URL__ exactly once")
pathlib.Path(sys.argv[2]).write_text(template.replace("__TILE_STORE_URL__", os.environ["STORE_URL"].rstrip("/")), encoding="utf-8")
' "$SITE_DIR/vercel.template.json" "$SITE_DIR/vercel.json"
}

step_site() {
  guard
  site_config
  local archives
  archives="$("$PY" -c 'import json,sys; m=json.load(open(sys.argv[1])); print(json.dumps({k: "/tiles/"+v["file"] for k, v in m["archives"].items()}))' "$OUT/tiles.json")"
  ( cd "$ROOT/web" && VITE_PUBLIC_SITE=1 VITE_SITE_URL="$SITE_URL" VITE_TILE_ARCHIVES="$archives" \
      npm run build -- --outDir "$SITE_DIR/public" --emptyOutDir )
  # Only the files the read-only API is made of are copied, by name (deploy/vercel/package.txt): no admin pages,
  # no ingestion, no command line, and nothing that is added to the package later without being added there.
  rm -rf "$SITE_DIR/naqsha"
  rsync -a --files-from="$SITE_DIR/package.txt" "$ROOT/backend/naqsha/" "$SITE_DIR/naqsha/"
  ( cd "$SITE_DIR" && PYTHONDONTWRITEBYTECODE=1 NAQSHA_DB_URL="postgresql://unused" "$PY" -c 'import api.index as i; print(len(i.app.routes), "routes")' )
  # Which archives this page reads, as a file the live site serves: prune asks the live site before it deletes.
  manifest | awk '{print $2}' | sort | "$PY" -c 'import json,sys; print(json.dumps({"files": sys.stdin.read().split()}))' > "$SITE_DIR/public/archives.json"
}

step_deploy() {
  # The site is assembled again first, so what is deployed is the present source tree and the present builds,
  # not whatever an earlier run left in deploy/vercel.
  step_site
  target_hosted
  # The code about to go live reads the hosted copy and the file store as they are now. The copy must be the one
  # the present dump made (an older one can lack a table the new code reads), and every archive must be there.
  hosted "$LIVE_DB" psql -qAt -v ON_ERROR_STOP=1 < "$SQL/counts.sql" | ( local_env; cd "$ROOT/backend"; "$PY" -m naqsha.cli publish-guard --match-dump ) \
      || { echo "stopped: the hosted copy is not the one this build was made with. Run 'restore' first; nothing was deployed." >&2; exit 1; }
  manifest | while read -r layer file; do
    curl -sfI -m 30 "$STORE_URL/tiles/$file" > /dev/null || { echo "not in the file store: $file. Run 'upload' first; nothing was deployed." >&2; exit 1; }
  done || exit 1
  local url; url="$(reader_url "$LIVE_DB")" || exit 1
  cd "$SITE_DIR"
  printf '%s' "$url" | vercel env add NAQSHA_DB_URL production --sensitive --force > /dev/null
  vercel deploy --prod --yes
}

step_check() {
  target_hosted
  local url; url="$(reader_url "$LIVE_DB")" || exit 1
  [ -n "$url" ] || { echo "no address for the read-only login: the database checks would have been skipped" >&2; exit 1; }
  READER_URL="$url" REQUIRE_DATABASE_CHECKS=1 "$PY" "$ROOT/scripts/check_public.py" "$SITE_URL"
}

step_prune() {
  guard; target_hosted
  cd "$SITE_DIR"
  local keep live_names; keep="$(manifest | awk '{print "tiles/" $2}' | sort)"
  # Archives are deleted by what the live page reads, not by what was built here last: after 'tiles' and
  # 'upload' without 'deploy', the page still reads the archives of the build before.
  live_names="$(curl -sf -m 30 "$SITE_URL/archives.json" | "$PY" -c 'import json,sys; print("\n".join(sorted("tiles/" + f for f in json.load(sys.stdin)["files"])))')" \
      || { echo "the live page does not say which archives it reads (no /archives.json): run 'deploy' first. Nothing was deleted." >&2; exit 1; }
  [ "$live_names" = "$keep" ] || { echo "the live page reads other archives than the present build names: run 'deploy' first. Nothing was deleted." >&2; exit 1; }
  # The CLI prints its table on stderr (vercel 53), so both streams are read. A listing that lacks an archive the
  # live page reads is not a listing to delete by: the step stops instead of deleting nothing and saying nothing.
  local listing stored path
  listing="$(vercel blob list --prefix tiles/ --limit 1000 2>&1)" || { echo "the file store could not be listed. Nothing was deleted." >&2; exit 1; }
  stored="$(printf '%s\n' "$listing" | grep -o 'tiles/[A-Za-z0-9._-]*\.pmtiles' | sort -u)" || true
  for path in $keep; do
    printf '%s\n' "$stored" | grep -qxF "$path" || { echo "the store's listing does not name $path, which the live page reads. Nothing was deleted." >&2; exit 1; }
  done
  for path in $stored; do
    if ! printf '%s\n' "$keep" | grep -qxF "$path"; then echo "deleting: $path"; vercel blob del "$path" > /dev/null; fi
  done
  hosted postgres psql -q -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS ${LIVE_DB}_previous WITH (FORCE)" -c "DROP DATABASE IF EXISTS ${LIVE_DB}_next WITH (FORCE)" < /dev/null
  databases
}

# The whole of restore, swap, rollback and clean-up on this machine's own server, with throwaway names.
# The swaps run as a login that is no superuser, with a reader connected, and one swap is made to fail on purpose.
step_rehearse() {
  guard; target_rehearsal
  local marker open why
  cleanup() { hosted postgres psql -q -c "DROP DATABASE IF EXISTS ${LIVE_DB}_next WITH (FORCE)" -c "DROP DATABASE IF EXISTS ${LIVE_DB}_previous WITH (FORCE)" \
                  -c "DROP DATABASE IF EXISTS $LIVE_DB WITH (FORCE)" -c "DROP ROLE IF EXISTS $READER" -c "DROP ROLE IF EXISTS $SWAP_ROLE" < /dev/null; }
  trap cleanup EXIT
  cleanup
  hosted postgres psql -q -v ON_ERROR_STOP=1 -c "CREATE ROLE $SWAP_ROLE LOGIN CREATEDB NOSUPERUSER" < /dev/null
  # A loaded copy becomes the swap login's, and that login may end the read-only login's sessions, as the
  # owner of a hosted database can. It is given nothing else.
  after_load() { hosted postgres psql -q -v ON_ERROR_STOP=1 -c "ALTER DATABASE $1 OWNER TO $SWAP_ROLE" -c "GRANT $READER TO $SWAP_ROLE" < /dev/null; }
  live_marker() { hosted postgres psql -qAt -c "SELECT coalesce(shobj_description(oid, 'pg_database'), 'none') FROM pg_database WHERE datname = '$LIVE_DB'" < /dev/null; }
  reader_stays() { local url; url="$(reader_url "$LIVE_DB")" || exit 1
                   ( READER_URL="$url" "$PY" -c '
import os, time, psycopg
with psycopg.connect(os.environ["READER_URL"], autocommit=True) as c:
    c.execute("SELECT count(*) FROM geo.entity")
    time.sleep(60)' > /dev/null 2>&1 & ); sleep 2; }

  echo "-- first load: there is no live copy yet"
  restore_into_target
  hosted postgres psql -q -v ON_ERROR_STOP=1 -c "COMMENT ON DATABASE $LIVE_DB IS 'first copy'" < /dev/null
  echo "-- second load: a reader stays connected to the live copy while the new one takes its place"
  reader_stays
  restore_into_target
  marker="$(live_marker)"
  [ "$marker" = "none" ] || { echo "the live name still holds the first copy" >&2; exit 1; }
  check_as_reader "$LIVE_DB"
  echo "-- rollback: the first copy comes back"
  swap "${LIVE_DB}_previous" "${LIVE_DB}_next"
  marker="$(live_marker)"
  [ "$marker" = "first copy" ] || { echo "the rollback did not bring the first copy back" >&2; exit 1; }
  check_as_reader "$LIVE_DB"

  echo "-- a swap that cannot complete: a session the swap login may not end sits in the live copy"
  ( docker exec "$CONTAINER" psql -q -U "$DB_USER" -d "$LIVE_DB" -c "SELECT pg_sleep(25)" > /dev/null 2>&1 & )
  sleep 2
  if why="$( ( SWAP_TRIES=1; swap "${LIVE_DB}_next" "${LIVE_DB}_previous" ) 2>&1 )"; then
    echo "the swap went through although a session it may not end was inside" >&2; exit 1
  fi
  # It has to fail for that reason and no other: a swap login that could not even sign in would fail too.
  case "$why" in
    *"being accessed by other users"*) ;;
    *) echo "the swap failed, but not because of the session inside: $why" >&2; exit 1 ;;
  esac
  marker="$(live_marker)"
  open="$(databases | awk -F'|' -v d="$LIVE_DB" '$1 == d {print $3}')"
  [ "$marker" = "first copy" ] && [ "$open" = "t" ] || { echo "a failed swap changed the live copy (marker: $marker, open: $open)" >&2; exit 1; }
  databases | grep -q "^${LIVE_DB}_next|" || { echo "a failed swap lost the copy that was to be swapped in" >&2; exit 1; }
  check_as_reader "$LIVE_DB"
  echo "ok    a swap that fails leaves the live copy in place, open, and the other copy kept"

  echo "-- the read-only login keeps its password when another copy is loaded"
  ( READER_PASSWORD="another-password-that-must-not-be-set" hosted "$LIVE_DB" psql -q -v ON_ERROR_STOP=1 -v reader="$READER" < "$SQL/reader_role.sql" )
  check_as_reader "$LIVE_DB"
  databases
  echo "-- rehearsal passed; removing its databases and logins"
}

[ $# -gt 0 ] || { sed -n '2,14p' "$0"; exit 2; }
for step in "$@"; do
  case "$step" in
    tiles|database|upload|restore|site|deploy|check|prune|rollback|rehearse) echo "== $step"; ( "step_$step" ) ;;
    all) for s in tiles database upload restore site deploy check prune; do echo "== $s"; ( "step_$s" ); done ;;
    *) echo "unknown step: $step" >&2; exit 2 ;;
  esac
done
