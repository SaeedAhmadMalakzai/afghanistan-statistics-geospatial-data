"""Land cover of each district and province in 2021, from ESA WorldCover (10 m).

ESA WorldCover 2021 v200 sorts the land into eleven classes from Sentinel-1 and Sentinel-2 images taken in 2021, on a
grid of 1/12,000 of a degree (about 10 m). ESA's validation gives it an overall accuracy of 76.7 percent worldwide.
The map is published as cloud-optimised GeoTIFF tiles of 3 by 3 degrees on AWS. Only the 1,024-cell blocks that touch
a district are read, with HTTP range requests (about 430 MB of the 830 MB the 15 tiles over Afghanistan hold), and no
part of the map is stored: the fetch keeps the area of each class in each district, and the tiles' identity.

The files' overviews are not used. They keep the most common class of each block, which overstates the commonest
class: near Kabul the 80 m overview reads 74 percent built-up where the 10 m cells give 68.

A district's area of a class is the ground area of the 10 m cells of that class whose centres lie inside its COD-AB
polygon. A cell's ground area is computed on the WGS84 ellipsoid from its latitude. Province and national values add
up the same cells; they are not averages of district shares.
"""
from __future__ import annotations

import json
import logging
import math
import os
import shutil
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Callable

import numpy as np

from ...core.config import USER_AGENT
from ...stats.indicators import INDICATORS
from ..framework import Ctx, Fetched, connector, ensure_indicators, http, raw_path, sha256_file, snapshot_json

log = logging.getLogger(__name__)

TILE_URL = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{tile}_Map.tif"
PRODUCT_VERSION = "V2.0.0"
CELLS_PER_DEGREE = 12000          # the grid: 1/12,000 of a degree
TILE_DEG = 3
BLOCK = 1024                      # the files' internal blocks; a read never splits one
WORKERS = 4
OUT = "landcover_af.json"
# (code in the file, key, name). Mangroves (95) do not grow in Afghanistan; a cell of them would be counted and
# reported, and no indicator is kept for a class with no cell anywhere in the country.
CLASSES = ((10, "tree", "Tree cover"), (20, "shrub", "Shrubland"), (30, "grass", "Grassland"), (40, "crop", "Cropland"),
           (50, "built", "Built-up"), (60, "bare", "Bare or sparse vegetation"), (70, "snow", "Snow and ice"),
           (80, "water", "Permanent water"), (90, "wetland", "Herbaceous wetland"), (95, "mangrove", "Mangroves"),
           (100, "moss", "Moss and lichen"))
# Column of the count table: 0 no data, 1..11 the classes in order, 12 a value the legend does not list.
NODATA, OTHER = 0, len(CLASSES) + 1
NCOL = len(CLASSES) + 2
LUT = np.full(256, OTHER, dtype=np.int64)
LUT[0] = NODATA
for _k, (_code, _key, _name) in enumerate(CLASSES, start=1):
    LUT[_code] = _k
MAX_NODATA_SHARE = 0.001          # more of a district without a class than this, and its values say so
AREA_TOLERANCE = 0.01             # the cells counted must cover the boundary's own area to within this share
PERIOD = (date(2021, 1, 1), date(2021, 12, 31))
BOUNDARY_BASIS = "COD-AB applied to the 10 m WorldCover grid"

# WGS84, for the ground area of a cell.
_A = 6378137.0
_F = 1 / 298.257223563
_E2 = _F * (2 - _F)
_E = math.sqrt(_E2)
_B = _A * (1 - _F)


def _q(lat_deg: np.ndarray) -> np.ndarray:
    s = np.sin(np.radians(lat_deg))
    return s / (1 - _E2 * s * s) + np.log((1 + _E * s) / (1 - _E * s)) / (2 * _E)


def row_areas(top_lat: float, rows: int, cells_per_degree: int = CELLS_PER_DEGREE) -> np.ndarray:
    """Ground area in m2 of one cell in each of `rows` rows of the grid, the first row's top edge at top_lat."""
    d = 1.0 / cells_per_degree
    top = top_lat - np.arange(rows) * d
    return (_B ** 2 * math.radians(d) / 2) * (_q(top) - _q(top - d))


def tile_name(lon0: int, lat0: int) -> str:
    return f"{'N' if lat0 >= 0 else 'S'}{abs(lat0):02d}{'E' if lon0 >= 0 else 'W'}{abs(lon0):03d}"


def tiles_over(shape) -> list[tuple[str, int, int]]:
    """The 3-degree tiles (name, west, south) that a shape touches."""
    from shapely.geometry import box
    w, s, e, n = shape.bounds
    out = []
    for lat0 in range(math.floor(s / TILE_DEG) * TILE_DEG, math.ceil(n / TILE_DEG) * TILE_DEG, TILE_DEG):
        for lon0 in range(math.floor(w / TILE_DEG) * TILE_DEG, math.ceil(e / TILE_DEG) * TILE_DEG, TILE_DEG):
            if shape.intersects(box(lon0, lat0, lon0 + TILE_DEG, lat0 + TILE_DEG)):
                out.append((tile_name(lon0, lat0), lon0, lat0))
    return out


def count_tile(read: Callable[[int, int, int, int], np.ndarray], lon0: float, lat0: float, polygons: list,
               cells_per_degree: int = CELLS_PER_DEGREE, block: int = BLOCK) -> tuple[np.ndarray, int]:
    """Area in m2 of each column of the count table in each polygon, over one tile.

    `read(col, row, width, height)` returns the tile's cells in that window. Rows of the result follow `polygons`,
    plus a first row for cells outside all of them. Returns the table and the number of blocks read.
    """
    import shapely
    from rasterio.features import rasterize
    from rasterio.transform import Affine
    from shapely.geometry import box

    size = TILE_DEG * cells_per_degree
    d = 1.0 / cells_per_degree
    tree = shapely.STRtree(polygons)
    for p in polygons:
        shapely.prepare(p)
    union = shapely.union_all(polygons)
    shapely.prepare(union)
    table = np.zeros((len(polygons) + 1, NCOL))
    top = lat0 + TILE_DEG
    nblocks = math.ceil(size / block)
    read_count = 0

    def cell_box(i: int, j: int, h: int, w: int):
        x0, y1 = lon0 + j * block * d, top - i * block * d
        return box(x0, y1 - h * d, x0 + w * d, y1)

    for i in range(nblocks):
        h = min(block, size - i * block)
        cols = [j for j in range(nblocks) if union.intersects(cell_box(i, j, h, min(block, size - j * block)))]
        runs: list[list[int]] = []
        for j in cols:
            if runs and j == runs[-1][-1] + 1:
                runs[-1].append(j)
            else:
                runs.append([j])
        if not runs:
            continue
        area = row_areas(top - i * block * d, h, cells_per_degree)
        for run in runs:
            c0 = run[0] * block
            width = min((run[-1] + 1) * block, size) - c0
            cells = read(c0, i * block, width, h)
            if cells.shape != (h, width):
                raise ValueError(f"a read of {h} by {width} cells returned {cells.shape}")
            for j in run:
                w = min(block, size - j * block)
                sub = cells[:, j * block - c0: j * block - c0 + w]
                weights = np.broadcast_to(area[:, None], sub.shape).ravel()
                bx = cell_box(i, j, h, w)
                hits = [int(k) for k in tree.query(bx, predicate="intersects")]
                inside = [k for k in hits if polygons[k].contains(bx)]
                if inside:                       # the whole block lies in one polygon: no need to draw it
                    table[inside[0] + 1] += np.bincount(LUT[sub].ravel(), weights=weights, minlength=NCOL)
                    continue
                labels = rasterize(((polygons[k], k + 1) for k in hits), out_shape=sub.shape,
                                   transform=Affine(d, 0, lon0 + j * block * d, 0, -d, top - i * block * d),
                                   fill=0, dtype="int32") if hits else np.zeros(sub.shape, dtype="int32")
                key = labels.astype(np.int64).ravel() * NCOL + LUT[sub].ravel()
                table += np.bincount(key, weights=weights, minlength=table.size).reshape(table.shape)
            read_count += len(run)
    return table, read_count


# ------------------------------------------------------------------ fetch

def _districts(conn) -> tuple[list[str], list, str]:
    """The primary districts, their polygons, and a key that changes when any of them changes."""
    import shapely
    rows = conn.execute("""SELECT entity_id, ST_AsBinary(geom) g, md5(ST_AsBinary(geom)) h
                           FROM geo.boundary WHERE is_primary AND level = 2 ORDER BY entity_id""").fetchall()
    if not rows:
        raise RuntimeError("no district boundaries in geo.boundary; load codab.afg first")
    import hashlib
    key = hashlib.sha256("".join(f"{r['entity_id']}:{r['h']};" for r in rows).encode()).hexdigest()
    return [r["entity_id"] for r in rows], [shapely.from_wkb(bytes(r["g"])) for r in rows], key


def _gdal_env() -> dict:
    """GDAL's options for reading the tiles over HTTP. Set as environment variables once, before the worker threads
    start: a rasterio.Env opened and closed in each thread would set and clear process-wide options under the others."""
    return dict(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif",
                GDAL_HTTP_USERAGENT=USER_AGENT, GDAL_HTTP_MAX_RETRY="6", GDAL_HTTP_RETRY_DELAY="5",
                GDAL_HTTP_TIMEOUT="180", GDAL_HTTP_MERGE_CONSECUTIVE_RANGES="YES", VSI_CACHE="FALSE")


def _check_tile(src, tile: str, lon0: int, lat0: int) -> None:
    """The file is the product and tile it is named for: version, year, grid and place."""
    tags = src.tags()
    size = TILE_DEG * CELLS_PER_DEGREE
    problems = [
        tags.get("product_version") != PRODUCT_VERSION and f"version {tags.get('product_version')}",
        not str(tags.get("time_start", "")).startswith("2021-01-01") and f"start {tags.get('time_start')}",
        tags.get("product_tile") != tile and f"tile {tags.get('product_tile')}",
        not str(tags.get("license", "")).startswith("CC-BY 4.0") and f"licence {tags.get('license')}",
        (src.width, src.height) != (size, size) and f"size {src.width} by {src.height}",
        (src.crs is None or src.crs.to_epsg() != 4326) and f"crs {src.crs}",
        (round(src.bounds.left, 6), round(src.bounds.bottom, 6)) != (lon0, lat0) and f"bounds {src.bounds}",
    ]
    bad = [p for p in problems if p]
    if bad:
        raise ValueError(f"{tile} is not the WorldCover 2021 v200 tile it should be: {', '.join(bad)}")


def _head(client, url: str) -> dict:
    r = client.head(url)
    r.raise_for_status()
    return dict(etag=r.headers.get("etag"), bytes=int(r.headers.get("content-length") or 0),
                last_modified=r.headers.get("last-modified"))


def _one_tile(tile: str, lon0: int, lat0: int, ids: list[str], polygons: list, key: str, parts) -> dict:
    """Count one tile, or reuse an earlier count of the same file over the same districts."""
    import rasterio
    from rasterio.windows import Window
    url = TILE_URL.format(tile=tile)
    with http() as client:
        head = _head(client, url)
    part = parts / f"{tile}.json"
    if part.exists():
        kept = json.loads(part.read_text(encoding="utf-8"))
        if kept.get("etag") == head["etag"] and kept.get("boundary") == key:
            return kept
    with rasterio.open(f"/vsicurl/{url}") as src:
        _check_tile(src, tile, lon0, lat0)
        table, blocks = count_tile(lambda c, r, w, h: src.read(1, window=Window(c, r, w, h)), lon0, lat0, polygons)
    areas = {ids[k]: [round(float(v), 1) for v in table[k + 1]] for k in range(len(ids)) if table[k + 1].any()}
    out = dict(tile=tile, url=url, boundary=key, blocks=blocks, areas=areas, **head)
    tmp = part.with_suffix(f".{os.getpid()}.part")
    tmp.write_text(json.dumps(out), encoding="utf-8")
    tmp.replace(part)
    log.info("worldcover %s: %d blocks", tile, blocks)
    return out


def fetch_landcover(ctx: Ctx) -> list[Fetched]:
    import shapely
    path = raw_path("esa-worldcover", OUT)
    ids, polygons, key = _districts(ctx.conn)
    if path.exists() and not ctx.dataset.get("refresh"):
        kept = json.loads(path.read_text(encoding="utf-8"))
        if kept.get("boundary", {}).get("key") == key:
            return [Fetched(path=path, sha256=sha256_file(path), url=TILE_URL)]
    for k, v in _gdal_env().items():
        os.environ.setdefault(k, v)
    parts = raw_path("esa-worldcover", "parts")
    parts.mkdir(parents=True, exist_ok=True)
    tiles = tiles_over(shapely.union_all(polygons))
    with ThreadPoolExecutor(WORKERS) as pool:
        done = list(pool.map(lambda t: _one_tile(*t, ids, polygons, key, parts), tiles))
    totals: dict[str, list[float]] = {}
    for t in done:
        for eid, row in t["areas"].items():
            acc = totals.setdefault(eid, [0.0] * NCOL)
            for k, v in enumerate(row):
                acc[k] += v
    snap = snapshot_json(dict(
        product="ESA WorldCover 10 m 2021 v200", doi="https://doi.org/10.5281/zenodo.7254221",
        columns=["nodata", *[c[1] for c in CLASSES], "other"], boundary=dict(key=key, districts=len(ids)),
        tiles=[{k: t[k] for k in ("tile", "url", "etag", "bytes", "last_modified", "blocks")} for t in done],
        districts={eid: [round(v, 1) for v in row] for eid, row in sorted(totals.items())}), path)
    shutil.rmtree(parts, ignore_errors=True)          # the per-tile counts were only there to resume a broken run
    return [Fetched(path=snap.path, sha256=snap.sha256, url=TILE_URL)]


# ------------------------------------------------------------------ load

def indicator_id(key: str) -> str:
    return f"land.cover_{key}_pct"


AREA_INDICATORS = {"crop": "land.cropland_km2", "built": "land.builtup_km2"}


@connector("esa_worldcover", fetch_landcover)
def load_landcover(ctx: Ctx) -> None:
    doc = json.loads(ctx.file(OUT).read_text(encoding="utf-8"))
    cols = doc["columns"]
    if cols != ["nodata", *[c[1] for c in CLASSES], "other"]:
        ctx.finding("anomaly", "critical", "The land cover file's columns are not the ones this loader reads",
                    check="columns", columns=cols)
        return
    _, _, key = _districts(ctx.conn)
    if doc["boundary"]["key"] != key:
        ctx.finding("anomaly", "critical", "The land cover was counted over district boundaries that have changed since",
                    check="boundary_changed")
        return
    rows = ctx.conn.execute("""SELECT b.entity_id, e.parent_id, b.area_km2 FROM geo.boundary b JOIN geo.entity e USING (entity_id)
                               WHERE b.is_primary AND b.level = 2 ORDER BY b.entity_id""").fetchall()
    counts = {eid: np.array(v, dtype=float) for eid, v in doc["districts"].items()}
    missing = [r["entity_id"] for r in rows if r["entity_id"] not in counts]
    if missing:
        ctx.finding("anomaly", "critical", "Districts with no land cover counted", check="missing", districts=missing[:20])
        return
    national = sum(counts.values())
    if national[OTHER] > 0:
        ctx.finding("anomaly", "critical", "Cells with a value the WorldCover legend does not list", check="other_values",
                    m2=float(national[OTHER]))
        return
    present = [(k, c) for k, c in enumerate(CLASSES, start=1) if national[k] > 0]
    ensure_indicators(ctx.conn, [i for i in INDICATORS if i["indicator_id"] in
                                 {*(indicator_id(c[1]) for _, c in present), *AREA_INDICATORS.values()}])
    common = dict(period_label="2021", period_start=PERIOD[0], period_end=PERIOD[1], estimate_type="modeled",
                  confidence="medium", verification_status="provisional", boundary_basis=BOUNDARY_BASIS)
    worst = 0.0

    def put(entity_id: str, v: np.ndarray, boundary_km2: float | None) -> None:
        nonlocal worst
        mapped = float(v[1:OTHER].sum())
        if mapped <= 0:
            ctx.finding("anomaly", "warning", f"No classified cell inside {entity_id}", check="empty", entity_id=entity_id)
            return
        if boundary_km2:
            gap = abs(float(v[NODATA:OTHER].sum()) / 1e6 - boundary_km2) / boundary_km2
            worst = max(worst, gap)
            if gap > AREA_TOLERANCE:
                ctx.finding("anomaly", "warning", f"The cells counted in {entity_id} cover {gap:.1%} more or less than its "
                            "boundary", check="area_gap", entity_id=entity_id, gap=round(gap, 4))
        note = f"Of {mapped / 1e6:,.0f} km² classified."
        if v[NODATA] > MAX_NODATA_SHARE * (mapped + v[NODATA]):
            note += f" A further {v[NODATA] / 1e6:,.1f} km² has no class in the map and is left out."
        for k, (_, ckey, _) in present:
            ctx.obs(indicator_id(ckey), entity_id, round(100 * float(v[k]) / mapped, 3), notes=note, **common)
        for ckey, iid in AREA_INDICATORS.items():
            k = next(i for i, c in enumerate(CLASSES, start=1) if c[1] == ckey)
            ctx.obs(iid, entity_id, round(float(v[k]) / 1e6, 2), notes=note, **common)

    by_province: dict[str, list[np.ndarray]] = {}
    for r in rows:
        v = counts[r["entity_id"]]
        put(r["entity_id"], v, float(r["area_km2"]) if r["area_km2"] is not None else None)
        by_province.setdefault(r["parent_id"], []).append(v)
    for province, vs in by_province.items():
        put(province, sum(vs), None)
    put("AF", national, None)
    ctx.stats.update(districts=len(rows), tiles=len(doc["tiles"]), blocks=sum(t["blocks"] for t in doc["tiles"]),
                     classes=len(present), largest_area_gap_pct=round(100 * worst, 2),
                     km2_classified=round(float(national[1:OTHER].sum()) / 1e6), km2_no_class=round(float(national[NODATA]) / 1e6, 1))
