"""The basemap that is served: the downloaded archive without the sites this atlas never shows.

The downloaded archive (data/raw/basemap/) is an OpenStreetMap extract made by Protomaps. It holds a
layer of points of interest, the outlines of military areas and airfields, and labels and road names
that name police stations, prisons and bases. Hiding those in the map style is not enough: the file is
served whole, and anyone can read it. This module writes a second archive, data/build/basemap-public.pmtiles,
and that is the only one the API serves:

  * the points-of-interest layer is left out (the map never drew it);
  * land-use areas of the kinds in AREA_KINDS (military, airfield, aerodrome, runway) and the runway and
    taxiway lines are left out. The tiles do not say which airfields are military, so none is outlined;
    civil airports are points in the atlas's own airports layer;
  * a place label, a land-use area or a building whose name the rule in sensitive.py matches is left out;
  * a road, a river or a land or water shape with such a name keeps its shape and loses its names.

Every text field counts, not only the names: OpenStreetMap's free-text values reach the tiles in other
fields too (a service road's kind was "Way To Halipad(ARMY)").

Tiles are edited at the level of the vector-tile encoding: features are dropped or lose tags, geometry
is copied byte for byte, and a layer's key and value tables are rebuilt so a dropped name is not left
behind in them.

Run `python -m naqsha.cli basemap` after replacing the downloaded archive. The build records the hash of
its source and the id of the rule; `reapply.py` rebuilds it when the rule changes, and a test compares
both with what is in use. Limits: see docs/ARCHITECTURE.md, ADR-18.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
from collections import Counter
from pathlib import Path

from ..core.config import BASEMAP, BASEMAP_PUBLIC
from .sensitive import RULE_ID, names_a_site

BUILD_INFO = BASEMAP_PUBLIC.with_suffix(".json")

DROPPED_LAYERS = {"pois"}
# layer -> key -> values: a feature with one of these is left out.
DROPPED_KINDS = {
    "landuse": {"kind": {"military", "naval_base", "airfield", "aerodrome", "runway", "taxiway", "apron", "helipad",
                         "heliport", "prison", "police", "barracks", "bunker", "danger_area", "range"}},
    "roads": {"kind": {"aeroway"}, "kind_detail": {"runway", "taxiway"}},
}
# Layers where a matching text removes the feature. Everywhere else the text is removed and the shape stays.
DROPPED_WHEN_NAMED = {"places", "landuse", "buildings"}
NAME_KEY = re.compile(r"^(?:pgf:)?name\d*(?::.+)?$")        # name, name2, name:en, pgf:name
PLACE_LAYER = "places"                                       # judged by the shorter word list, like settlements


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


# ------------------------------------------------------------------ protocol buffers, as far as needed

def _varint(buf: bytes, pos: int) -> tuple[int, int]:
    result = shift = 0
    while True:
        b = buf[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not b & 0x80:
            return result, pos
        shift += 7


def _put_varint(out: bytearray, n: int) -> None:
    while n > 0x7F:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    out.append(n)


def _fields(buf: bytes):
    """Yield (field number, wire type, value, raw bytes of the whole field) for each field of a message."""
    pos, end = 0, len(buf)
    while pos < end:
        start = pos
        tag, pos = _varint(buf, pos)
        wire = tag & 7
        if wire == 0:
            value, pos = _varint(buf, pos)
        elif wire == 2:
            size, pos = _varint(buf, pos)
            value = buf[pos:pos + size]
            pos += size
        elif wire == 5:
            value = buf[pos:pos + 4]
            pos += 4
        elif wire == 1:
            value = buf[pos:pos + 8]
            pos += 8
        else:
            raise ValueError(f"unsupported wire type {wire}")
        yield tag >> 3, wire, value, buf[start:pos]


def _put_bytes(out: bytearray, field: int, data: bytes) -> None:
    _put_varint(out, (field << 3) | 2)
    _put_varint(out, len(data))
    out += data


def _packed(buf: bytes) -> list[int]:
    out, pos = [], 0
    while pos < len(buf):
        n, pos = _varint(buf, pos)
        out.append(n)
    return out


def _string_value(value: bytes) -> str | None:
    """The text of a vector-tile Value message, or None when it is a number or a boolean."""
    for field, wire, v, _ in _fields(value):
        if field == 1 and wire == 2:
            return bytes(v).decode("utf-8", "replace")
    return None


# ------------------------------------------------------------------------------- one layer, one tile

class _Judge:
    """Remembers what the rule said about a name: the same names recur in thousands of tiles."""

    def __init__(self) -> None:
        self._seen: dict[tuple[str, bool], bool] = {}

    def __call__(self, text: str, place: bool) -> bool:
        key = (text, place)
        if key not in self._seen:
            self._seen[key] = names_a_site(text, "place" if place else None)
        return self._seen[key]


def filter_layer(layer: bytes, judge: _Judge, counts: Counter) -> bytes | None:
    """One encoded layer without the features and names the atlas does not serve. None: nothing is left.
    A layer that needs no change is returned as the same bytes."""
    name, keys, values, features, rest = "", [], [], [], []
    for field, wire, value, raw in _fields(layer):
        if field == 1 and wire == 2:
            name = bytes(value).decode("utf-8", "replace")
            rest.append(raw)
        elif field == 3 and wire == 2:
            keys.append(bytes(value).decode("utf-8", "replace"))
        elif field == 4 and wire == 2:
            values.append(bytes(value))
        elif field == 2 and wire == 2:
            features.append(bytes(value))
        else:
            rest.append(raw)                              # version, extent, anything a later spec adds
    if name in DROPPED_LAYERS:
        counts[f"{name}: layer left out"] += 1
        counts[f"{name}: features left out"] += len(features)
        return None

    name_keys = {i for i, k in enumerate(keys) if NAME_KEY.match(k)}
    kind_rules = {i: DROPPED_KINDS[name][k] for i, k in enumerate(keys) if k in DROPPED_KINDS.get(name, {})}
    texts = [_string_value(v) for v in values]
    named = {i for i, t in enumerate(texts) if t and judge(t, name == PLACE_LAYER)}
    kinds = {i for i, t in enumerate(texts) if t and any(t in wanted for wanted in kind_rules.values())}
    if not named and not kinds:
        return layer

    kept: list[tuple[bytes, list[int]]] = []              # (the feature's other fields, its tags)
    changed = False
    for feature in features:
        tags: list[int] = []
        other = bytearray()
        for field, wire, value, raw in _fields(feature):
            if field == 2 and wire == 2:
                tags += _packed(value)
            elif field == 2 and wire == 0:                # tags written unpacked
                tags.append(value)
            else:
                other += raw
        pairs = list(zip(tags[::2], tags[1::2]))
        if any(k in kind_rules and v in kinds and texts[v] in kind_rules[k] for k, v in pairs):
            counts[f"{name}: left out by kind"] += 1
            changed = True
            continue
        told_by = {k for k, v in pairs if v in named}
        if told_by:
            changed = True
            if name in DROPPED_WHEN_NAMED:
                counts[f"{name}: left out by name"] += 1
                continue
            counts[f"{name}: names removed"] += 1
            # The matching field goes; if it was one of the names, every name of the feature goes with it.
            all_names = name_keys if told_by & name_keys else set()
            pairs = [(k, v) for k, v in pairs if k not in told_by and k not in all_names]
        kept.append((bytes(other), [n for pair in pairs for n in pair]))
    if not changed:
        return layer
    if not kept:
        return None

    # Key and value tables with only what the remaining features use: a removed name must not stay behind.
    new_keys: dict[int, int] = {}
    new_values: dict[int, int] = {}
    out = bytearray()
    for raw in rest:
        out += raw
    body = bytearray()
    for other, tags in kept:
        remapped = bytearray()
        for k, v in zip(tags[::2], tags[1::2]):
            _put_varint(remapped, new_keys.setdefault(k, len(new_keys)))
            _put_varint(remapped, new_values.setdefault(v, len(new_values)))
        feature = bytearray(other)
        if remapped:
            _put_bytes(feature, 2, bytes(remapped))
        _put_bytes(body, 2, bytes(feature))
    out += body
    for k in new_keys:                                    # dicts keep insertion order: index 0, 1, 2 ...
        _put_bytes(out, 3, keys[k].encode("utf-8"))
    for v in new_values:
        _put_bytes(out, 4, values[v])
    return bytes(out)


def filter_tile(tile: bytes, judge: _Judge, counts: Counter) -> bytes:
    """One decoded vector tile without what the atlas does not serve. Unchanged tiles come back as they were."""
    out = bytearray()
    changed = False
    for field, wire, value, raw in _fields(tile):
        if field == 3 and wire == 2:
            layer = bytes(value)
            kept = filter_layer(layer, judge, counts)
            if kept is None:
                changed = True
                continue
            if kept is not layer:
                changed = True
                _put_bytes(out, 3, kept)
                continue
        out += raw
    return bytes(out) if changed else tile


# ------------------------------------------------------------------------------------ the archive

def build_info() -> dict | None:
    """What the served archive was built from, or None when there is none."""
    if not (BASEMAP_PUBLIC.is_file() and BUILD_INFO.is_file()):
        return None
    return json.loads(BUILD_INFO.read_text(encoding="utf-8"))


def is_current() -> bool:
    """True when the served archive was built from the downloaded one under the present rule."""
    info = build_info()
    return bool(info and BASEMAP.is_file() and info.get("rule") == RULE_ID
                and info.get("source_bytes") == BASEMAP.stat().st_size and info.get("source_sha256") == sha256(BASEMAP))


def build_public_basemap() -> dict:
    """Write data/build/basemap-public.pmtiles from the downloaded archive and return what was left out."""
    from pmtiles.reader import MmapSource, Reader, all_tiles
    from pmtiles.tile import Compression, zxy_to_tileid
    from pmtiles.writer import Writer

    if not BASEMAP.is_file():
        raise FileNotFoundError(f"no basemap archive at {BASEMAP}")
    judge, counts = _Judge(), Counter()
    BASEMAP_PUBLIC.parent.mkdir(parents=True, exist_ok=True)
    tmp = BASEMAP_PUBLIC.with_suffix(f".{os.getpid()}.part")
    try:
        with BASEMAP.open("rb") as src, tmp.open("wb") as dst:
            source = MmapSource(src)
            reader = Reader(source)
            header = reader.header()
            zipped = header["tile_compression"] == Compression.GZIP
            if not zipped and header["tile_compression"] != Compression.NONE:
                raise ValueError(f"tile compression {header['tile_compression']} is not handled")
            writer = Writer(dst)
            tiles = sorted(((zxy_to_tileid(*zxy), data) for zxy, data in all_tiles(source)), key=lambda t: t[0])
            for tile_id, data in tiles:
                raw = gzip.decompress(data) if zipped else bytes(data)
                kept = filter_tile(raw, judge, counts)
                if kept is raw:
                    writer.write_tile(tile_id, bytes(data))          # untouched tiles keep their exact bytes
                else:
                    counts["tiles changed"] += 1
                    writer.write_tile(tile_id, gzip.compress(kept, 6, mtime=0) if zipped else kept)
            metadata = reader.metadata()
            metadata["vector_layers"] = [v for v in metadata.get("vector_layers", []) if v.get("id") not in DROPPED_LAYERS]
            metadata["description"] = ((metadata.get("description") or "") +
                                       " Filtered copy: points of interest and the sites this atlas never shows were left out.").strip()
            writer.finalize({k: header[k] for k in ("tile_type", "tile_compression", "min_lon_e7", "min_lat_e7",
                                                    "max_lon_e7", "max_lat_e7", "center_zoom", "center_lon_e7",
                                                    "center_lat_e7")}, metadata)
        info = {"source": BASEMAP.name, "source_bytes": BASEMAP.stat().st_size, "source_sha256": sha256(BASEMAP),
                "rule": RULE_ID, "tiles": len(tiles), "left_out": dict(sorted(counts.items()))}
        tmp.replace(BASEMAP_PUBLIC)
        info.update(bytes=BASEMAP_PUBLIC.stat().st_size, sha256=sha256(BASEMAP_PUBLIC))
        BUILD_INFO.write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return info
    finally:
        tmp.unlink(missing_ok=True)
