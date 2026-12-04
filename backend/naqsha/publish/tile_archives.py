"""Static tile archives for the public copy.

The public copy has no database behind its map. Every tile a layer can produce is drawn once, here, by the same
SQL the local API uses (api/tiles.py), and written into one PMTiles file per layer. A file is named after the
tiles inside it, so a layer that did not change keeps its address and is not uploaded again.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import logging
import math
import os
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from ..api import db
from ..api.tiles import LAYERS, _render
from ..core.config import BASEMAP_PUBLIC, PUBLIC_BUILD

log = logging.getLogger("naqsha.publish")

# Zooms written for each layer: the range the page asks the local API for (web/src/map/style.ts). Past the last
# one MapLibre stretches the deepest tile, as it does locally.
ARCHIVE_ZOOMS: dict[str, tuple[int, int]] = {
    "adm1": (0, 12), "adm2": (3, 12), "alt_gb2": (5, 12), "roads": (5, 13), "water": (5, 13), "ipc": (0, 10),
    "landform": (5, 12), "rivers": (4, 11),
}
MARGIN_DEG = 0.25   # tiles this far outside the country outline are drawn too: the sources disagree on the border
MANIFEST = "tiles.json"
WORKERS = 6


def _outline_box() -> tuple[float, float, float, float]:
    r = db.one("""SELECT ST_XMin(e) w, ST_YMin(e) s, ST_XMax(e) e, ST_YMax(e) n
                  FROM (SELECT ST_Extent(ST_Buffer(geom_low, %s)) e FROM geo.boundary WHERE is_primary AND level = 0) q""",
               (MARGIN_DEG,))
    if not r or r["w"] is None:
        raise RuntimeError("no country outline in geo.boundary; load codab.afg first")
    return float(r["w"]), float(r["s"]), float(r["e"]), float(r["n"])


def _tile_xy(lon: float, lat: float, z: int) -> tuple[int, int]:
    n = 2 ** z
    x = int((lon + 180.0) / 360.0 * n)
    y = int((1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n)
    return min(max(x, 0), n - 1), min(max(y, 0), n - 1)


@lru_cache(maxsize=32)   # the same for every layer, and slow to work out at the deep zooms
def tiles_to_draw(z: int, box: tuple[float, float, float, float]) -> tuple[tuple[int, int], ...]:
    """The tiles of zoom z that touch Afghanistan or the margin around it, in a fixed order."""
    w, s, e, n = box
    x0, y0 = _tile_xy(w, n, z)
    x1, y1 = _tile_xy(e, s, z)
    rows = db.rows(
        # MATERIALIZED: the outline is buffered once, not once for every tile it is compared with.
        """WITH c AS MATERIALIZED (SELECT ST_Transform(ST_Buffer(geom_low, %(m)s), 3857) g FROM geo.boundary
                                   WHERE is_primary AND level = 0)
           SELECT x, y FROM c, generate_series(%(x0)s::int, %(x1)s::int) x, generate_series(%(y0)s::int, %(y1)s::int) y
           WHERE ST_Intersects(ST_TileEnvelope(%(z)s, x, y), c.g) ORDER BY x, y""",
        {"m": MARGIN_DEG, "z": z, "x0": x0, "x1": x1, "y0": y0, "y1": y1})
    return tuple((r["x"], r["y"]) for r in rows)


def draw_layer(layer: str, workers: int = WORKERS) -> dict[int, bytes]:
    """Every non-empty tile of a layer, gzipped, keyed by PMTiles tile id."""
    from pmtiles.tile import zxy_to_tileid

    minz, maxz = ARCHIVE_ZOOMS[layer]
    if minz < LAYERS[layer][0] or maxz > LAYERS[layer][1]:
        raise ValueError(f"{layer}: zooms {minz}-{maxz} are outside what the layer can draw")
    box = _outline_box()
    drawn: dict[int, bytes] = {}
    with ThreadPoolExecutor(workers) as pool:
        for z in range(minz, maxz + 1):
            todo = tiles_to_draw(z, box)
            for (x, y), data in zip(todo, pool.map(lambda t, z=z: _render(layer, z, t[0], t[1]), todo)):
                if data:
                    drawn[zxy_to_tileid(z, x, y)] = gzip.compress(data, 6, mtime=0)
    return drawn


def content_id(tiles: dict[int, bytes]) -> str:
    """A name for a set of tiles that changes when any tile does, and only then."""
    h = hashlib.sha256()
    for tile_id in sorted(tiles):
        h.update(tile_id.to_bytes(8, "big"))
        h.update(len(tiles[tile_id]).to_bytes(4, "big"))
        h.update(tiles[tile_id])
    return h.hexdigest()


def write_archive(layer: str, tiles: dict[int, bytes], out_dir: Path, box: tuple[float, float, float, float]) -> dict:
    """Write the tiles of one layer to <layer>-<content id>.pmtiles and remove that layer's earlier file."""
    from pmtiles.tile import Compression, TileType
    from pmtiles.writer import Writer

    if not tiles:
        raise RuntimeError(f"{layer}: no tiles were drawn; is its dataset loaded?")
    minz, maxz = ARCHIVE_ZOOMS[layer]
    w, s, e, n = box
    digest = content_id(tiles)
    target = out_dir / f"{layer}-{digest[:12]}.pmtiles"
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = out_dir / f"{layer}.{os.getpid()}.part"
    try:
        with tmp.open("wb") as f:
            writer = Writer(f)
            for tile_id in sorted(tiles):
                writer.write_tile(tile_id, tiles[tile_id])
            writer.finalize(
                {"tile_type": TileType.MVT, "tile_compression": Compression.GZIP,
                 "min_lon_e7": int(w * 1e7), "min_lat_e7": int(s * 1e7), "max_lon_e7": int(e * 1e7),
                 "max_lat_e7": int(n * 1e7), "center_zoom": max(minz, 5),
                 "center_lon_e7": int((w + e) / 2 * 1e7), "center_lat_e7": int((s + n) / 2 * 1e7)},
                {"name": layer, "format": "pbf", "vector_layers": [{"id": layer, "fields": {}, "minzoom": minz, "maxzoom": maxz}]})
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)
    for other in out_dir.glob(f"{layer}-*.pmtiles"):   # an earlier build of this layer; never read again
        if other != target:
            other.unlink()
    return {"file": target.name, "content": digest, "bytes": target.stat().st_size, "tiles": len(tiles),
            "minzoom": minz, "maxzoom": maxz}


def _refuse_if_stale() -> str:
    """The public copy must not be built from data an older sensitive-site rule let through."""
    from ..ingest import basemap
    from ..ingest.reapply import outdated
    from ..ingest.sensitive import RULE_ID

    stale = outdated()
    if stale:
        raise RuntimeError("stored data was loaded under an older sensitive-site rule (" + ", ".join(stale) +
                           "); run: python -m naqsha.cli reapply-rule")
    if not basemap.is_current():
        raise RuntimeError("the served basemap is older than its download or the rule; run: python -m naqsha.cli basemap")
    return RULE_ID


def build_all(out_dir: Path = PUBLIC_BUILD, layers: list[str] | None = None) -> dict:
    """Write the archives and the manifest the public page is built from. Returns the manifest."""
    from ..ingest.basemap import build_info

    rule = _refuse_if_stale()
    manifest_path = out_dir / MANIFEST
    earlier = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    # An archive that is not drawn again keeps the rule it was drawn under. Drawing one layer after a rule
    # change must not make the others look as if they were drawn under the new rule (publish/guard.py).
    archives = {layer: {"sensitive_rule": earlier.get("sensitive_rule"), **entry}
                for layer, entry in (earlier.get("archives") or {}).items()}
    box = _outline_box()
    for layer in layers or list(ARCHIVE_ZOOMS):
        archives[layer] = {**write_archive(layer, draw_layer(layer), out_dir, box), "sensitive_rule": rule}
        log.info("%s: %s tiles, %s bytes", layer, archives[layer]["tiles"], archives[layer]["bytes"])
    base = build_info()
    # The basemap is not copied: the upload step sends data/build/basemap-public.pmtiles under this name.
    # _refuse_if_stale has just confirmed that it was built under the present rule.
    archives["basemap"] = {"file": f"basemap-{base['sha256'][:12]}.pmtiles", "content": base["sha256"],
                           "bytes": base["bytes"], "tiles": base["tiles"], "source": BASEMAP_PUBLIC.name,
                           "sensitive_rule": rule}
    manifest = {"sensitive_rule": rule, "archives": dict(sorted(archives.items()))}
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def tile_contents(tile: bytes) -> list[tuple]:
    """What a vector tile holds, whatever order it was written in: one entry per feature, with its layer, id,
    kind, drawing commands and attributes. PostgreSQL does not promise the order of the features in a tile, and
    the attribute tables follow that order, so two drawings of the same data can differ byte for byte."""
    from ..ingest.basemap import _fields, _packed

    found = []
    for field, _, layer, _ in _fields(tile):
        if field != 3:
            continue
        name, extent, keys, values, features = "", 4096, [], [], []
        for n, _, v, _ in _fields(layer):
            if n == 1:
                name = bytes(v).decode()
            elif n == 2:
                features.append(bytes(v))
            elif n == 3:
                keys.append(bytes(v).decode())
            elif n == 4:
                values.append(bytes(v))
            elif n == 5:
                extent = v
        for feature in features:
            fid, kind, tags, geometry = None, 0, [], b""
            for n, _, v, _ in _fields(feature):
                if n == 1:
                    fid = v
                elif n == 2:
                    tags = _packed(bytes(v))
                elif n == 3:
                    kind = v
                elif n == 4:
                    geometry = bytes(v)
            attrs = tuple(sorted((keys[k], values[val]) for k, val in zip(tags[::2], tags[1::2])))
            found.append((name, extent, -1 if fid is None else fid, kind, geometry, attrs))
    return sorted(found)


def verify(out_dir: Path = PUBLIC_BUILD, sample: int = 150) -> dict[str, int]:
    """Check each archive against the database as it is now: every tile of a fixed sample must hold what the
    API draws (tile_contents), and a tile the archive lacks must be one the API draws empty. Raises on the
    first difference."""
    import random

    from pmtiles.reader import MmapSource, Reader

    _refuse_if_stale()
    manifest = json.loads((out_dir / MANIFEST).read_text())
    missing = [layer for layer in ARCHIVE_ZOOMS if layer not in manifest["archives"]]
    if missing:
        raise RuntimeError("no archive for: " + ", ".join(missing))
    box, checked = _outline_box(), {}
    rng = random.Random(20261129)   # a fixed sample, so a failure can be looked at again
    for layer, (minz, maxz) in ARCHIVE_ZOOMS.items():
        with (out_dir / manifest["archives"][layer]["file"]).open("rb") as f:
            reader = Reader(MmapSource(f))
            header = reader.header()
            # A layer with nothing to draw at its first zooms has no tiles there, and the archive starts deeper.
            if not minz <= header["min_zoom"] <= header["max_zoom"] <= maxz:
                raise RuntimeError(f"{layer}: archive covers zooms {header['min_zoom']}-{header['max_zoom']}, outside {minz}-{maxz}")
            wanted = [(z, x, y) for z in range(minz, maxz + 1) for x, y in tiles_to_draw(z, box)]
            for z, x, y in rng.sample(wanted, min(sample, len(wanted))):
                stored = reader.get(z, x, y)
                drawn = _render(layer, z, x, y)
                held = gzip.decompress(stored) if stored else b""
                if held != drawn and tile_contents(held) != tile_contents(drawn):
                    raise RuntimeError(f"{layer}: tile {z}/{x}/{y} in the archive is not what the database draws now; "
                                       "run: python -m naqsha.cli tile-archives")
        checked[layer] = min(sample, len(wanted))
    return checked
