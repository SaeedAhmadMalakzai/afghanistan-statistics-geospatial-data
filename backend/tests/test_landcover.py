"""ESA WorldCover land cover: the cell areas, the block counter on a small made-up grid, the merging of tiles, and the
loader against the scratch database (see conftest.py)."""
from __future__ import annotations

import json
import math
from types import SimpleNamespace

import numpy as np
import pytest
from shapely.geometry import Point, Polygon, box

from naqsha.ingest.connectors import landcover as lc

CPD, BLOCK = 16, 16                  # a coarse grid for the tests: 3 by 3 blocks of 16 cells in a 3-degree tile
SIZE = lc.TILE_DEG * CPD


# ------------------------------------------------------------------ cell areas

def test_a_cells_area_matches_the_ellipsoid_area_pyproj_computes():
    from pyproj import Geod
    geod = Geod(ellps="WGS84")
    d = 1 / lc.CELLS_PER_DEGREE
    for top in (29.5, 34.52, 38.47):
        got = lc.row_areas(top, 1)[0]
        want, _ = geod.polygon_area_perimeter([61.0, 61.0 + d, 61.0 + d, 61.0], [top, top, top - d, top - d])
        assert got == pytest.approx(abs(want), rel=1e-6)
    # A whole band of one degree adds up to the area of a one-degree box, its edges along the parallels.
    band = lc.row_areas(35.0, CPD, CPD).sum() * CPD
    along = np.linspace(60, 61, 2001)
    want, _ = geod.polygon_area_perimeter([*along, *along[::-1]], [35.0] * 2001 + [34.0] * 2001)
    assert band == pytest.approx(abs(want), rel=1e-7)
    assert lc.row_areas(35.0, 2)[0] < lc.row_areas(34.0, 1)[0]      # cells shrink towards the pole


def test_tiles_are_named_by_their_south_west_corner_and_only_touched_ones_are_listed():
    assert lc.tile_name(60, 27) == "N27E060" and lc.tile_name(72, 36) == "N36E072"
    got = lc.tiles_over(box(61.0, 29.0, 64.5, 31.0))
    assert [t[0] for t in got] == ["N27E060", "N27E063", "N30E060", "N30E063"]
    assert lc.tiles_over(box(60.5, 30.5, 61.0, 31.0)) == [("N30E060", 60, 30)]


# ------------------------------------------------------------------ the block counter

def _grid() -> np.ndarray:
    """Class codes in a made-up pattern, with some cells of no data (0) and some of a value the legend lacks (7)."""
    codes = np.array([c[0] for c in lc.CLASSES] + [0, 7], dtype=np.uint8)
    i, j = np.indices((SIZE, SIZE))
    return codes[(i * 7 + j * 3 + (i * j) % 5) % len(codes)]


def _brute_force(grid: np.ndarray, lon0: float, lat0: float, polygons: list) -> np.ndarray:
    """Each cell's centre tested against each polygon one by one."""
    d = 1 / CPD
    top = lat0 + lc.TILE_DEG
    area = lc.row_areas(top, SIZE, CPD)
    out = np.zeros((len(polygons), lc.NCOL))
    for r in range(SIZE):
        for c in range(SIZE):
            p = Point(lon0 + (c + 0.5) * d, top - (r + 0.5) * d)
            for k, poly in enumerate(polygons):
                if poly.contains(p):
                    out[k, lc.LUT[grid[r, c]]] += area[r]
    return out


def test_the_block_counter_gives_each_polygon_the_area_of_the_cells_whose_centres_it_holds():
    grid = _grid()
    lon0, lat0 = 60, 27
    # A: a box that holds one block whole (lon 60-61, lat 27-28) and clips three more. B: a triangle away from it.
    a = box(59.9, 26.9, 61.05, 28.2)
    b = Polygon([(61.3, 28.5), (62.8, 28.9), (61.6, 29.8)])
    windows = []

    def read(c, r, w, h):
        windows.append((c, r, w, h))
        return grid[r:r + h, c:c + w]

    table, blocks = lc.count_tile(read, lon0, lat0, [a, b], cells_per_degree=CPD, block=BLOCK)
    assert np.allclose(table[1:], _brute_force(grid, lon0, lat0, [a, b]), rtol=1e-9)
    assert table[1:, lc.NODATA].sum() > 0 and table[1:, lc.OTHER].sum() > 0     # both kept apart, not dropped
    # Seven of the nine blocks touch a polygon: the top-left and bottom-right blocks are never read.
    assert blocks == 7
    assert windows == [(16, 0, 32, 16), (0, 16, 48, 16), (0, 32, 32, 16)]       # neighbouring blocks in one read
    read_area = sum(lc.row_areas(lat0 + 3 - r / CPD, h, CPD).sum() * w for c, r, w, h in windows)
    assert table.sum() == pytest.approx(read_area, rel=1e-9)                     # every cell read is counted once


def test_a_read_of_the_wrong_size_is_an_error_not_a_count():
    with pytest.raises(ValueError, match="returned"):
        lc.count_tile(lambda c, r, w, h: np.zeros((h - 1, w), dtype=np.uint8), 60, 27, [box(60.1, 27.1, 60.4, 27.4)],
                      cells_per_degree=CPD, block=BLOCK)


def _src(**kw) -> SimpleNamespace:
    from rasterio.coords import BoundingBox
    from rasterio.crs import CRS
    tags = dict(product_version="V2.0.0", time_start="2021-01-01T00:00:00Z", product_tile="N33E066",
                license="CC-BY 4.0 - https://creativecommons.org/licenses/by/4.0/")
    tags.update(kw.pop("tags", {}))
    base = dict(width=36000, height=36000, crs=CRS.from_epsg(4326), bounds=BoundingBox(66.0, 33.0, 69.0, 36.0))
    base.update(kw)
    return SimpleNamespace(tags=lambda: tags, **base)


def test_a_tile_must_be_the_2021_v200_file_for_its_place():
    lc._check_tile(_src(), "N33E066", 66, 33)
    with pytest.raises(ValueError, match="version V1.0.0"):
        lc._check_tile(_src(tags=dict(product_version="V1.0.0")), "N33E066", 66, 33)
    with pytest.raises(ValueError, match="start 2020"):
        lc._check_tile(_src(tags=dict(time_start="2020-01-01")), "N33E066", 66, 33)
    with pytest.raises(ValueError, match="crs None"):
        lc._check_tile(_src(crs=None), "N33E066", 66, 33)
    with pytest.raises(ValueError, match="bounds"):
        lc._check_tile(_src(), "N33E066", 63, 33)


# ------------------------------------------------------------------ with the scratch database (the db fixture)

def _ensure_district(db, entity_id: str, x0: float, y0: float, x1: float, y1: float):
    """Give a district a primary boundary if it has none, and return what removes it again."""
    if db.execute("SELECT 1 FROM geo.boundary WHERE entity_id=%s AND is_primary", (entity_id,)).fetchone():
        return lambda c: None
    v = db.execute("SELECT version_id FROM geo.entity WHERE entity_id=%s", (entity_id,)).fetchone()["version_id"]
    bid = db.execute("""INSERT INTO geo.boundary (entity_id, dataset_id, version_id, level, source_code, source_name,
                          is_primary, geom)
                        VALUES (%s, 'test.geo', %s, 2, %s, %s, true, ST_Multi(ST_MakeEnvelope(%s,%s,%s,%s,4326)))
                        RETURNING boundary_id""",
                     (entity_id, v, f"{entity_id}-lc", entity_id, x0, y0, x1, y1)).fetchone()["boundary_id"]
    return lambda c: c.execute("DELETE FROM geo.boundary WHERE boundary_id=%s", (bid,))


@pytest.fixture()
def districts(db):
    """The scratch database's two districts, each with a primary boundary, and their areas set for the test."""
    undo = [_ensure_district(db, "AF0101", 69.0, 34.4, 69.3, 34.6), _ensure_district(db, "AF0201", 69.3, 34.9, 69.6, 35.1)]
    kept = {r["entity_id"]: r["area_km2"] for r in db.execute(
        "SELECT entity_id, area_km2 FROM geo.boundary WHERE is_primary AND level = 2").fetchall()}
    db.execute("UPDATE geo.boundary SET area_km2 = NULL WHERE is_primary AND level = 2")
    ids, _, key = lc._districts(db)
    yield dict(ids=ids, key=key)
    for eid, area in kept.items():
        db.execute("UPDATE geo.boundary SET area_km2=%s WHERE entity_id=%s AND is_primary AND level = 2", (area, eid))
    for f in undo:
        f(db)


def _row(**m2: float) -> list[float]:
    cols = ["nodata", *[c[1] for c in lc.CLASSES], "other"]
    return [m2.get(c, 0.0) for c in cols]


ROWS = {"AF0101": _row(tree=1e6, crop=3e6, built=1e6, bare=5e6),
        "AF0201": _row(nodata=0.5e6, crop=2e6, bare=6e6, snow=2e6)}


def _doc(tmp_path, ids: list[str], key: str, rows: dict | None = None, **kw):
    rows = rows or ROWS
    doc = dict(product="fixture", columns=["nodata", *[c[1] for c in lc.CLASSES], "other"],
               boundary=dict(key=key, districts=len(ids)), tiles=[dict(tile="N33E066", blocks=4)],
               districts={eid: rows.get(eid, _row(bare=1e6)) for eid in ids})
    doc.update(kw)
    path = tmp_path / lc.OUT
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def _load(db, path):
    from naqsha.ingest import framework as fw
    ctx = fw.Ctx(conn=db, dataset={"dataset_id": "esa.worldcover"}, run_id=0,
                 files=[fw.Fetched(path=path, sha256=fw.sha256_file(path))])
    with db.transaction():
        lc.load_landcover(ctx)
    return ctx


def _values(ctx) -> dict[tuple[str, str], dict]:
    return {(o["indicator_id"], o["entity_id"]): o for o in ctx._obs}


def test_shares_are_of_the_classified_area_and_provinces_add_up_their_districts_cells(db, districts, tmp_path):
    assert set(districts["ids"]) == {"AF0101", "AF0201"}
    ctx = _load(db, _doc(tmp_path, districts["ids"], districts["key"]))
    assert ctx.findings == []
    v = _values(ctx)
    # Only the classes found somewhere in the country get a value; a class found nowhere gets no zeros.
    assert {i for i, _ in v} == {"land.cover_tree_pct", "land.cover_crop_pct", "land.cover_built_pct",
                                 "land.cover_bare_pct", "land.cover_snow_pct", "land.cropland_km2", "land.builtup_km2"}
    assert v[("land.cover_crop_pct", "AF0101")]["value"] == 30.0 and v[("land.cover_bare_pct", "AF0101")]["value"] == 50.0
    # The 0.5 km2 with no class is left out of the shares and said so in the note.
    assert v[("land.cover_crop_pct", "AF0201")]["value"] == 20.0 and v[("land.cover_tree_pct", "AF0201")]["value"] == 0.0
    assert "0.5 km² has no class" in v[("land.cover_crop_pct", "AF0201")]["notes"]
    assert "no class" not in v[("land.cover_crop_pct", "AF0101")]["notes"]
    assert v[("land.cropland_km2", "AF0101")]["value"] == 3.0 and v[("land.builtup_km2", "AF0201")]["value"] == 0.0
    # Province and country values come from the same cells, not from averaging the district shares.
    assert v[("land.cover_crop_pct", "AF01")]["value"] == 30.0 and v[("land.cover_snow_pct", "AF02")]["value"] == 20.0
    assert v[("land.cover_crop_pct", "AF")]["value"] == 25.0 and v[("land.cropland_km2", "AF")]["value"] == 5.0
    o = v[("land.cover_crop_pct", "AF")]
    assert (o["period_label"], o["estimate_type"], o["verification_status"], o["boundary_basis"]) == \
        ("2021", "modeled", "provisional", lc.BOUNDARY_BASIS)
    assert ctx.stats["classes"] == 5 and ctx.stats["km2_classified"] == 20 and ctx.stats["km2_no_class"] == 0.5
    names = {r["indicator_id"] for r in db.execute("SELECT indicator_id FROM stat.indicator WHERE indicator_id LIKE 'land.c%'")}
    assert {"land.cover_crop_pct", "land.cropland_km2"} <= names


def test_a_district_whose_cells_do_not_cover_its_boundary_is_flagged(db, districts, tmp_path):
    db.execute("UPDATE geo.boundary SET area_km2 = 10.0 WHERE entity_id='AF0101' AND is_primary")
    db.execute("UPDATE geo.boundary SET area_km2 = 12.0 WHERE entity_id='AF0201' AND is_primary")
    ctx = _load(db, _doc(tmp_path, districts["ids"], districts["key"]))
    gaps = [f for f in ctx.findings if f["payload"].get("check") == "area_gap"]
    assert [f["payload"]["entity_id"] for f in gaps] == ["AF0201"] and gaps[0]["severity"] == "warning"
    assert ctx.stats["largest_area_gap_pct"] == 12.5                   # 10.5 km2 of cells against 12 km2


def test_counts_made_over_other_boundaries_or_with_unknown_values_are_not_loaded(db, districts, tmp_path):
    ctx = _load(db, _doc(tmp_path, districts["ids"], "0" * 64))
    assert [f["payload"]["check"] for f in ctx.findings] == ["boundary_changed"] and ctx._obs == []
    odd = {**ROWS, "AF0101": _row(crop=3e6, other=1e4)}
    ctx = _load(db, _doc(tmp_path, districts["ids"], districts["key"], rows=odd))
    assert [f["payload"]["check"] for f in ctx.findings] == ["other_values"] and ctx._obs == []
    ctx = _load(db, _doc(tmp_path, districts["ids"], districts["key"], districts={"AF0101": ROWS["AF0101"]}))
    assert [f["payload"]["check"] for f in ctx.findings] == ["missing"] and ctx._obs == []
    ctx = _load(db, _doc(tmp_path, districts["ids"], districts["key"], columns=["nodata", "tree"]))
    assert [f["payload"]["check"] for f in ctx.findings] == ["columns"] and ctx._obs == []


def test_the_fetch_adds_up_a_district_split_between_tiles_and_reuses_its_count(db, districts, monkeypatch):
    from naqsha.ingest import framework as fw
    calls = []

    def one_tile(tile, lon0, lat0, ids, polygons, key, parts):
        calls.append(tile)
        part = {"N33E066": {"AF0101": _row(crop=1e6), "AF0201": _row(bare=2e6)}, "N33E069": {"AF0101": _row(crop=2e6)}}
        return dict(tile=tile, url=f"u/{tile}", etag=f"e-{tile}", bytes=1, last_modified="x", blocks=3, areas=part[tile])

    monkeypatch.setattr(lc, "_one_tile", one_tile)
    monkeypatch.setattr(lc, "tiles_over", lambda shape: [("N33E066", 66, 33), ("N33E069", 69, 33)])
    ctx = fw.Ctx(conn=db, dataset={"dataset_id": "esa.worldcover"}, run_id=0)
    got = lc.fetch_landcover(ctx)
    doc = json.loads(got[0].path.read_text(encoding="utf-8"))
    crop = 1 + [c[1] for c in lc.CLASSES].index("crop")
    assert doc["districts"]["AF0101"][crop] == 3e6 and doc["boundary"]["key"] == districts["key"]
    assert [t["tile"] for t in doc["tiles"]] == ["N33E066", "N33E069"] and "areas" not in doc["tiles"][0]
    assert not fw.raw_path("esa-worldcover", "parts").exists()       # the per-tile counts go once the file is whole
    lc.fetch_landcover(ctx)                                           # same boundaries: the file is reused
    assert len(calls) == 2
    lc.fetch_landcover(fw.Ctx(conn=db, dataset={"dataset_id": "esa.worldcover", "refresh": True}, run_id=0))
    assert len(calls) == 4


def test_row_areas_cover_the_whole_grid_without_gaps():
    # The rows of a tile, end to end, cover the tile's latitude band exactly.
    rows = lc.row_areas(36.0, SIZE, CPD)
    d = math.radians(1 / CPD)
    whole = (lc._B ** 2 * d / 2) * (lc._q(np.array([36.0]))[0] - lc._q(np.array([33.0]))[0])
    assert rows.sum() == pytest.approx(whole, rel=1e-12)
