"""Cached pass-through for public map assets (terrain, glyphs, sprites).

Only fixed upstream URL templates are used and every path segment is
validated, so the proxy cannot be pointed at arbitrary hosts (no SSRF).
Each file has one address, the one the page writes: a number written another
way, a font the style does not use, a percent sign that stands for a plain
character or anything after a question mark is not found. Otherwise every
spelling would be a new file to the CDN, fetched upstream again.
On the working copy, cached files make the map work offline after the first visit.
The public copy keeps nothing on disk: its function has a small temporary folder that
callers could fill, and the CDN in front of it keeps each answer instead.
"""
from __future__ import annotations

import logging
import math
import os
import re
import threading

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response

from ..core.config import CACHE, PUBLIC, USER_AGENT
from .security import declared_query_only

router = APIRouter(dependencies=[Depends(declared_query_only)])
TERRAIN = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
GLYPHS = "https://protomaps.github.io/basemaps-assets/fonts/{stack}/{range}.pbf"
SPRITE = "https://protomaps.github.io/basemaps-assets/sprites/v4/{name}"
# The fonts the map style names: web/src/map/style.ts and the basemap layers of @protomaps/basemaps. A test reads both.
STACKS = frozenset({"Noto Sans Regular", "Noto Sans Medium", "Noto Sans Italic", "Noto Sans Devanagari Regular v1"})
GLYPH_BLOCK = 256           # a glyph file holds one block of 256 code points: 0-255, 256-511, ... 65280-65535
GLYPH_LAST_START = 65280
NUMBER = re.compile(r"0|[1-9][0-9]{0,6}")       # a whole number as the page writes it: no sign, no leading zero
SPRITE_NAME = re.compile(r"(light|white|grayscale|dark|black)(@2x)?\.(json|png)")
# Terrain: the page asks for nothing deeper than zoom 12 (web/src/map/style.ts). Whole-world tiles are served
# up to zoom 5 (1,365 files); deeper ones only where they touch the country and a wide margin around it, so
# the proxy is a source of Afghanistan's relief and not of the planet's.
TERRAIN_MAX_ZOOM = 12
TERRAIN_WORLD_ZOOM = 5
TERRAIN_BOX = (54.0, 23.0, 81.5, 44.5)   # west, south, east, north: the map's bounds (60.4, 29.3, 75.0, 38.6) and about 6 degrees
log = logging.getLogger("naqsha.proxy")
_client = httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=httpx.Timeout(20, connect=10), follow_redirects=True)


def _fetch(url: str) -> bytes:
    try:
        r = _client.get(url)
    except (httpx.HTTPError, httpx.InvalidURL):
        raise HTTPException(504, "Upstream map asset unavailable")
    if r.status_code == 404:
        raise HTTPException(404)
    if r.status_code != 200:
        raise HTTPException(502, "Upstream map asset unavailable")
    return r.content


def _cached(kind: str, rel: str, url: str, media: str) -> Response:
    # s-maxage lets a CDN in front of the API keep the file, so the public copy asks upstream once, not per visitor.
    headers = {"Cache-Control": "public, max-age=604800, s-maxage=2592000"}
    if PUBLIC:
        return Response(_fetch(url), media_type=media, headers=headers)
    root = (CACHE / kind).resolve()
    path = (root / rel).resolve()
    if not path.is_relative_to(root):
        raise HTTPException(404)
    try:
        return Response(path.read_bytes(), media_type=media, headers=headers)
    except OSError:   # not kept yet, or the cache cannot be read: either way the file comes from upstream
        pass
    body = _fetch(url)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f"{path.suffix}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_bytes(body)
        tmp.replace(path)
    except OSError as exc:   # a full or read-only disk must not cost the caller the file that was just fetched
        log.warning("could not keep %s in the cache: %s", rel, exc)
    return Response(body, media_type=media, headers=headers)


def _tile_bounds(z: int, x: int, y: int) -> tuple[float, float, float, float]:
    """West, south, east and north of a web-mercator tile, in degrees."""
    n = 2 ** z
    lat = lambda row: math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * row / n))))  # noqa: E731
    return x / n * 360 - 180, lat(y + 1), (x + 1) / n * 360 - 180, lat(y)


def terrain_served(z: int, x: int, y: int) -> bool:
    if not (0 <= z <= TERRAIN_MAX_ZOOM and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
        return False
    if z <= TERRAIN_WORLD_ZOOM:
        return True
    west, south, east, north = _tile_bounds(z, x, y)
    return west < TERRAIN_BOX[2] and east > TERRAIN_BOX[0] and south < TERRAIN_BOX[3] and north > TERRAIN_BOX[1]


def written_plainly(request: Request, spaces: bool = False) -> bool:
    """Whether the path arrived as the page writes it: no percent sign, or only the one a space in a font name needs.

    A server that does not hand over the path as it arrived cannot be asked, and the answer is yes."""
    raw = request.scope.get("raw_path")
    if not isinstance(raw, bytes):
        return True
    return b"%" not in (raw.replace(b"%20", b" ") if spaces else raw)


def glyph_range_served(range: str) -> bool:  # noqa: A002
    start, _, end = range.partition("-")
    if not NUMBER.fullmatch(start) or not NUMBER.fullmatch(end):
        return False
    first = int(start)
    return first % GLYPH_BLOCK == 0 and first <= GLYPH_LAST_START and int(end) == first + GLYPH_BLOCK - 1


@router.get("/terrain/{z}/{x}/{y}.png")
def terrain(request: Request, z: str, x: str, y: str) -> Response:
    if not all(NUMBER.fullmatch(n) for n in (z, x, y)) or not written_plainly(request):
        raise HTTPException(404)
    zoom, col, row = int(z), int(x), int(y)
    if not terrain_served(zoom, col, row):
        raise HTTPException(404)
    return _cached("terrain", f"{zoom}/{col}/{row}.png", TERRAIN.format(z=zoom, x=col, y=row), "image/png")


@router.get("/glyphs/{stack}/{range}.pbf")
def glyphs(request: Request, stack: str, range: str) -> Response:  # noqa: A002 (MapLibre's own placeholder name)
    if stack not in STACKS or not glyph_range_served(range) or not written_plainly(request, spaces=True):
        raise HTTPException(404)
    return _cached("glyphs", f"{stack}/{range}.pbf", GLYPHS.format(stack=stack, range=range), "application/x-protobuf")


@router.get("/sprites/{name}")
def sprites(request: Request, name: str) -> Response:
    if not SPRITE_NAME.fullmatch(name) or not written_plainly(request):
        raise HTTPException(404)
    media = "application/json" if name.endswith(".json") else "image/png"
    return _cached("sprites", name, SPRITE.format(name=name), media)
