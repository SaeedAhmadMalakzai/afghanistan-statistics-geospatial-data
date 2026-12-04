#!/bin/bash
# Starts one Naqsha service with the settings in ../.env. Used by the launchd agents in deploy/launchd/.
#   run-service.sh api        API + web app on 127.0.0.1:8740
#   run-service.sh scheduler  update engine (runs due datasets forever)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
set -a; . "$ROOT/.env"; set +a
cd "$ROOT/backend"
case "${1:-}" in
  api)       exec "$ROOT/.venv/bin/python" -m uvicorn naqsha.api.app:app --host 127.0.0.1 --port "${NAQSHA_PORT:-8740}" --workers 1 --no-access-log ;;
  scheduler) exec "$ROOT/.venv/bin/python" -m naqsha.cli scheduler ;;
  *) echo "usage: run-service.sh api|scheduler" >&2; exit 2 ;;
esac
