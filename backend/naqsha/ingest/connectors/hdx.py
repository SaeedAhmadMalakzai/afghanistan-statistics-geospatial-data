"""HDX (CKAN) resource fetcher with change detection.

Resolves the resource by name and format, compares HDX's last_modified with
the cached file, and downloads only when HDX has something newer (or when a
refresh is forced). If HDX is unreachable, the cached copy is used and the run
records that it did.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from ..framework import Ctx, Fetched, download, get_json, sha256_file

HDX_API = "https://data.humdata.org/api/3/action/package_show"


def hdx_resource(package: str, name_contains: str, fmt: str) -> dict | None:
    pkg = get_json(HDX_API, params={"id": package})["result"]
    for r in pkg["resources"]:
        if name_contains.lower() in r["name"].lower() and r.get("format", "").lower() == fmt.lower():
            return r
    return None


def hdx_fetch(ctx: Ctx, package: str, name_contains: str, fmt: str, dest: Path) -> Fetched:
    try:
        res = hdx_resource(package, name_contains, fmt)
    except RuntimeError:
        if dest.exists():
            ctx.stat("hdx_unreachable_used_cache")
            return Fetched(path=dest, sha256=sha256_file(dest))
        raise
    if res is None:
        raise RuntimeError(f"HDX {package}: no resource matching {name_contains!r} ({fmt})")
    remote_mod = None
    if res.get("last_modified"):
        remote_mod = datetime.fromisoformat(res["last_modified"]).replace(tzinfo=timezone.utc)
    stale = dest.exists() and remote_mod and datetime.fromtimestamp(dest.stat().st_mtime, timezone.utc) < remote_mod
    refresh = bool(ctx.dataset.get("refresh")) or bool(stale) or not dest.exists()
    f = download(res["url"], dest, refresh=refresh)
    ctx.stats.setdefault("resources", []).append(res["name"])
    return Fetched(path=f.path, sha256=f.sha256, url=res["url"], etag=f.etag, modified=remote_mod)
