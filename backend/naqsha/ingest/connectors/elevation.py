"""Mean elevation of each district and province, from the terrain tiles the map's relief is drawn with.

The tiles (Terrain Tiles on AWS, terrarium encoding) are read at zoom 8. Over land at that zoom they are built from
SRTM, the radar survey flown in February 2000, with GMTED2010 where SRTM has gaps: each tile lists the files it was
made from. A cell is about 500 m across over Afghanistan.

A district's mean is the mean of the cells whose centres fall inside its COD-AB polygon, each cell weighted by its
true ground area (a Web Mercator cell covers less ground the further it is from the equator: its area goes with the
square of the cosine of the latitude). Province and national means are taken over the same cells, not averaged
from district means. The range of the cell values is kept in each value's note.

The mean is a modelled figure. It depends on the grid, and it is not the height of the highest or lowest point.
The tiles are kept as downloaded; they do not change, so a later run reads the same copies.
"""
from __future__ import annotations

import math
import re
import warnings
from datetime import date

import numpy as np

from ...stats.indicators import INDICATORS
from ..framework import Ctx, Fetched, connector, download, ensure_indicators, raw_path

TILE_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
ZOOM = 8
TILE_PX = 256
EARTH_RADIUS_M = 6378137.0
HALF_WORLD_M = math.pi * EARTH_RADIUS_M        # half the width of the Web Mercator world
NAME = re.compile(rf"^terrarium_{ZOOM}_(\d+)_(\d+)\.png$")
INDICATOR = "land.elevation_mean"
# A cell outside this range is a fill error, not ground: Afghanistan's land lies between about 250 m (on the
# Amu Darya) and 7,492 m (Noshaq). Water bodies are filled from other data, and one cell reads -430 m.
LOWEST_M, HIGHEST_M = 150, 7600
MAX_MISSING_SHARE = 0.01                       # more cells than this without a value, and the value says so
SRTM_FLOWN = (date(2000, 2, 11), date(2000, 2, 22))


def tile_of(lon: float, lat: float, z: int = ZOOM) -> tuple[int, int]:
    """The x and y of the Web Mercator tile at zoom z that holds a point."""
    n = 2 ** z
    x = int((lon + 180.0) / 360.0 * n)
    y = int((1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n)
    return min(max(x, 0), n - 1), min(max(y, 0), n - 1)


def decode(rgb: np.ndarray) -> np.ndarray:
    """Elevation in metres from the red, green and blue bands of a terrarium tile."""
    r, g, b = (rgb[i].astype("float64") for i in range(3))
    return r * 256.0 + g + b / 256.0 - 32768.0


def fetch_tiles(ctx: Ctx) -> list[Fetched]:
    box = ctx.conn.execute("""SELECT ST_XMin(e) w, ST_YMin(e) s, ST_XMax(e) e, ST_YMax(e) n
                              FROM (SELECT ST_Extent(geom) e FROM geo.boundary WHERE is_primary AND level = 0) q""").fetchone()
    if not box or box["w"] is None:
        raise RuntimeError("no country outline in geo.boundary; load codab.afg first")
    (x0, y0), (x1, y1) = tile_of(box["w"], box["n"]), tile_of(box["e"], box["s"])
    return [download(TILE_URL.format(z=ZOOM, x=x, y=y), raw_path("aws-terrain", f"terrarium_{ZOOM}_{x}_{y}.png"))
            for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]


def mosaic(files: dict[tuple[int, int], object]) -> tuple[np.ndarray, int, int, int]:
    """One array of elevations from the tiles, its top-left tile, and the count of cells that were not terrain."""
    import rasterio
    from rasterio.errors import NotGeoreferencedWarning

    xs, ys = sorted({x for x, _ in files}), sorted({y for _, y in files})
    x0, y0 = xs[0], ys[0]
    out = np.full(((ys[-1] - y0 + 1) * TILE_PX, (xs[-1] - x0 + 1) * TILE_PX), np.nan)
    for (x, y), path in files.items():
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", NotGeoreferencedWarning)
            with rasterio.open(path) as src:
                if (src.count, src.height, src.width) not in ((3, TILE_PX, TILE_PX), (4, TILE_PX, TILE_PX)):
                    raise ValueError(f"{path.name} is not a {TILE_PX} px terrarium tile")
                rgb = src.read()
        r, c = (y - y0) * TILE_PX, (x - x0) * TILE_PX
        out[r:r + TILE_PX, c:c + TILE_PX] = decode(rgb)
    broken = (out < LOWEST_M) | (out > HIGHEST_M)
    out[broken] = np.nan
    return out, x0, y0, int(broken.sum())


def zonal(elev: np.ndarray, labels: np.ndarray, top_row_m: float, cell_m: float, n: int) -> dict[str, np.ndarray]:
    """Per label 1..n: area-weighted sum of elevations, sum of weights, cells, missing cells, lowest and highest cell."""
    yc = top_row_m - (np.arange(elev.shape[0]) + 0.5) * cell_m
    weight = (np.cos(np.arctan(np.sinh(yc / EARTH_RADIUS_M))) ** 2)[:, None] * np.ones((1, elev.shape[1]))
    inside = labels > 0
    have = inside & np.isfinite(elev)
    lab, e, w = labels[have], elev[have], weight[have]
    low, high = np.full(n + 1, np.inf), np.full(n + 1, -np.inf)
    np.minimum.at(low, lab, e)
    np.maximum.at(high, lab, e)
    return dict(wsum=np.bincount(lab, weights=w, minlength=n + 1), esum=np.bincount(lab, weights=w * e, minlength=n + 1),
                cells=np.bincount(lab, minlength=n + 1), missing=np.bincount(labels[inside & ~have], minlength=n + 1),
                low=low, high=high)


@connector("terrain_elevation", fetch_tiles)
def load_elevation(ctx: Ctx) -> None:
    from rasterio.features import rasterize
    from rasterio.transform import Affine
    from shapely import wkb as _wkb

    ensure_indicators(ctx.conn, [i for i in INDICATORS if i["indicator_id"] == INDICATOR])
    files = {}
    for f in ctx.files:
        m = NAME.match(f.path.name)
        if m:
            files[(int(m[1]), int(m[2]))] = f.path
    xs, ys = {x for x, _ in files}, {y for _, y in files}
    if not files or len(files) != (max(xs) - min(xs) + 1) * (max(ys) - min(ys) + 1):
        ctx.finding("anomaly", "critical", "The terrain tiles do not make a full rectangle", check="missing_tiles",
                    tiles=len(files))
        return
    elev, x0, y0, broken = mosaic(files)
    cell = 2 * HALF_WORLD_M / 2 ** ZOOM / TILE_PX
    top, left = HALF_WORLD_M - y0 * TILE_PX * cell, -HALF_WORLD_M + x0 * TILE_PX * cell
    rows = ctx.conn.execute("""SELECT b.entity_id, e.parent_id, ST_AsBinary(ST_Transform(b.geom, 3857)) g
                               FROM geo.boundary b JOIN geo.entity e USING (entity_id)
                               WHERE b.is_primary AND b.level = 2 ORDER BY b.entity_id""").fetchall()
    labels = rasterize(((_wkb.loads(bytes(r["g"])), i + 1) for i, r in enumerate(rows)), out_shape=elev.shape,
                       transform=Affine(cell, 0, left, 0, -cell, top), fill=0, dtype="int32")
    z = zonal(elev, labels, top, cell, len(rows))
    common = dict(period_label="2000", period_start=SRTM_FLOWN[0], period_end=SRTM_FLOWN[1], estimate_type="modeled",
                  confidence="medium", verification_status="provisional",
                  boundary_basis="COD-AB v04 applied to the zoom-8 terrain grid")

    def put(entity_id: str, idx: list[int]) -> None:
        wsum, cells = float(z["wsum"][idx].sum()), int(z["cells"][idx].sum())
        if not cells:
            ctx.finding("anomaly", "warning", f"No terrain cell falls inside {entity_id}", check="no_cells",
                        entity_id=entity_id)
            return
        missing = int(z["missing"][idx].sum())
        note = f"Cells of about 500 m range from {z['low'][idx].min():,.0f} m to {z['high'][idx].max():,.0f} m."
        if missing > MAX_MISSING_SHARE * (cells + missing):
            note += f" {missing:,} of {cells + missing:,} cells had no value and are left out."
        ctx.obs(INDICATOR, entity_id, round(float(z["esum"][idx].sum()) / wsum), notes=note, **common)

    by_province: dict[str, list[int]] = {}
    for i, r in enumerate(rows):
        put(r["entity_id"], [i + 1])
        by_province.setdefault(r["parent_id"], []).append(i + 1)
    for province, idx in by_province.items():
        put(province, idx)
    put("AF", list(range(1, len(rows) + 1)))
    ctx.stats.update(tiles=len(files), districts=len(rows), mosaic_cells_out_of_range=broken,
                     cells_inside=int(z["cells"].sum()), cells_without_value=int(z["missing"].sum()))
