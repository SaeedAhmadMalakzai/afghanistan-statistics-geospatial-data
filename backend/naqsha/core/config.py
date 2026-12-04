"""Project paths and settings. Secrets come from the project .env (never committed)."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _load_env() -> None:
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


_load_env()

# The public copy (deploy/vercel) is read-only: no admin pages, no ingestion, map tiles from static archives.
PUBLIC = os.environ.get("NAQSHA_PUBLIC", "") == "1"
DATA = Path(os.environ.get("NAQSHA_DATA_DIR") or ROOT / "data")   # the public copy can only write under /tmp
RAW = DATA / "raw"
CACHE = DATA / "cache"
BUILD = DATA / "build"
MIGRATIONS = ROOT / "db" / "migrations"
WEB_DIST = ROOT / "web" / "dist"
BASEMAP = RAW / "basemap" / "afghanistan-z12.pmtiles"      # as downloaded; never served (ingest/basemap.py)
BASEMAP_PUBLIC = BUILD / "basemap-public.pmtiles"          # the filtered archive the API serves
PUBLIC_BUILD = BUILD / "public"                            # tile archives and manifest for the public copy

DB_URL = os.environ.get("NAQSHA_DB_URL", "")
# Sent to publishers and map-asset hosts. A plain client name: it carries no project or personal name.
USER_AGENT = "open-data-atlas/0.1 (public statistics and maps)"
ADMIN_PASSWORD_HASH = os.environ.get("NAQSHA_ADMIN_HASH", "")
SESSION_SECRET = os.environ.get("NAQSHA_SESSION_SECRET", "")
