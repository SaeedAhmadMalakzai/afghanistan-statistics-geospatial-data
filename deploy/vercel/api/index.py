"""Entry point of the public copy on Vercel.

The read-only mode is switched on here, before the application is imported, so this deployment can never
start with the admin pages or the ingestion code: neither is even copied into it (scripts/publish.sh site).
"""
import os
import sys
from pathlib import Path

os.environ["NAQSHA_PUBLIC"] = "1"
os.environ.setdefault("NAQSHA_DATA_DIR", "/tmp/naqsha")   # the only place a function may write
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from naqsha.api.app import app  # noqa: E402,F401
