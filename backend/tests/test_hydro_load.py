"""HydroATLAS rivers and basins loaded into the scratch database (see conftest.py), and the endpoints that read them.

The network is small and drawn by hand:

    41  42          41 and 42 join at 43, which runs into 44; 44 flows on to 45, which was not kept: the system
     \\ /            leaves the area there. 50, outside the district squares, is a system of its own that ends in an
      43 -> 44 ->   inland sink. A named OpenStreetMap river runs along 43 and 44.
"""
from __future__ import annotations

import json

import pytest

RIVERS, BASINS = "hydroatlas.rivers", "hydroatlas.basins"
KM = {41: 25.0, 42: 22.0, 43: 19.0, 44: 38.0, 50: 18.0}


@pytest.fixture(autouse=True)
def _scratch(scratch):
    """Every test in this module runs against the scratch database."""


@pytest.fixture(autouse=True)
def _fresh_cache(monkeypatch):
    from naqsha.api import public
    monkeypatch.setattr(public, "_cache", {})


def _reach(i: int, down: int, line: list[tuple[float, float]], up_km2: float, **kw) -> dict:
    return dict(HYRIV_ID=i, NEXT_DOWN=down, MAIN_RIV=kw.get("main", 44), LENGTH_KM=KM[i], DIST_DN_KM=5.0, DIST_UP_KM=30.0,
                CATCH_SKM=12.0, UPLAND_SKM=up_km2, ENDORHEIC=kw.get("endo", 0), DIS_AV_CMS=up_km2 / 100,
                ORD_STRA=kw.get("order", 1), ORD_CLAS=1, ORD_FLOW=6, dis_m3_pmn=up_km2 / 400, dis_m3_pmx=up_km2 / 40,
                gla_pc_use=0, ire_pc_use=5, parts=[[list(p) for p in line]], outside=kw.get("outside", False))


# Three vertices each: a reach is placed by a point on its line, and the middle vertex keeps that point off the
# line between the two level-6 basins below (60.5 E).
REACHES = [
    _reach(41, 43, [(60.1, 30.8), (60.2, 30.7), (60.3, 30.6)], 50),
    _reach(42, 43, [(60.1, 30.4), (60.2, 30.5), (60.3, 30.6)], 60),
    _reach(43, 44, [(60.3, 30.6), (60.4, 30.6), (60.5, 30.6)], 150, order=2),
    _reach(44, 45, [(60.5, 30.6), (60.7, 30.6), (60.9, 30.6)], 400, order=2),
    _reach(50, 0, [(61.2, 30.2), (61.3, 30.15), (61.4, 30.1)], 30, main=50, endo=1, outside=True),
]


def _box(x0: float, y0: float, x1: float, y1: float) -> str:
    return f"POLYGON(({x0} {y0},{x1} {y0},{x1} {y1},{x0} {y1},{x0} {y0}))"


def _basin(i: int, down: int, wkt: str, level: int, **kw) -> dict:
    return dict(HYBAS_ID=i, NEXT_DOWN=down, NEXT_SINK=kw.get("sink", 0), MAIN_BAS=kw.get("main", i), DIST_SINK=0.0,
                DIST_MAIN=0.0, SUB_AREA=kw.get("area", 6000.0), UP_AREA=kw.get("up", 6000.0), PFAF_ID=kw.get("pfaf", 2911),
                ENDO=kw.get("endo", 0), COAST=0, ORDER_=1, dis_m3_pyr=4.0, dis_m3_pmn=1.0, dis_m3_pmx=12.0, run_mm_syr=55,
                ele_mt_sav=1800, gla_pc_use=0.5, ire_pc_use=6.0, share_in_country=kw.get("share", 1.0), wkt=wkt)


BASIN_LEVELS = {
    "4": [_basin(4000000001, 0, _box(60.0, 30.0, 61.0, 31.0), 4, area=10700.0, up=10700.0, share=0.62)],
    "6": [_basin(4000000011, 4000000012, _box(60.0, 30.0, 60.5, 31.0), 6),
          _basin(4000000012, 0, _box(60.5, 30.0, 61.0, 31.0), 6, up=12000.0)],
}


def _place(db, entity_id: str, level: int, x0: float, y0: float, x1: float, y1: float):
    """Give a place this square as its primary boundary and return what puts the earlier one back.

    A place has one primary boundary, and other modules leave theirs behind (test_history.py draws Kapisa
    elsewhere), so the square replaces it for this module only.
    """
    box = (x0, y0, x1, y1)
    prev = db.execute("SELECT boundary_id, ST_AsText(geom) wkt FROM geo.boundary WHERE entity_id=%s AND is_primary",
                      (entity_id,)).fetchone()
    if prev:
        db.execute("UPDATE geo.boundary SET geom = ST_Multi(ST_MakeEnvelope(%s,%s,%s,%s,4326)) WHERE boundary_id=%s",
                   (*box, prev["boundary_id"]))
        return lambda c: c.execute("UPDATE geo.boundary SET geom = ST_GeomFromText(%s, 4326) WHERE boundary_id=%s",
                                   (prev["wkt"], prev["boundary_id"]))
    v = db.execute("SELECT version_id FROM geo.entity WHERE entity_id=%s", (entity_id,)).fetchone()["version_id"]
    bid = db.execute("""INSERT INTO geo.boundary (entity_id, dataset_id, version_id, level, source_code, source_name,
                          is_primary, geom)
                        VALUES (%s, 'test.geo', %s, %s, %s, %s, true, ST_Multi(ST_MakeEnvelope(%s,%s,%s,%s,4326)))
                        RETURNING boundary_id""", (entity_id, v, level, f"{entity_id}-hydro", entity_id, *box)).fetchone()["boundary_id"]
    return lambda c: c.execute("DELETE FROM geo.boundary WHERE boundary_id=%s", (bid,))


def _dataset(db, dataset_id: str, connector: str) -> int:
    """The real dataset ids: the loaders and the endpoints name them (the basin labels read the rivers)."""
    db.execute("""INSERT INTO meta.dataset (dataset_id, source_id, title, domain, geographic_resolution, connector,
                    temporal_coverage, license)
                  VALUES (%s, 'test.src', %s, 'land', 'line', %s, '1971-2000 (model)', 'CC BY 4.0') ON CONFLICT DO NOTHING""",
               (dataset_id, f"Fixture {dataset_id}", connector))
    return new_version(db, dataset_id)


def new_version(db, dataset_id: str) -> int:
    n = db.execute("SELECT count(*) n FROM meta.dataset_version WHERE dataset_id=%s", (dataset_id,)).fetchone()["n"]
    return db.execute("INSERT INTO meta.dataset_version (dataset_id, content_sha256) VALUES (%s, %s) RETURNING version_id",
                      (dataset_id, f"{n:064x}")).fetchone()["version_id"]


def _ctx(db, dataset_id: str, version_id: int, path):
    from naqsha.ingest import framework as fw
    return fw.Ctx(conn=db, dataset={"dataset_id": dataset_id}, run_id=0, version_id=version_id,
                  files=[fw.Fetched(path=path, sha256=fw.sha256_file(path))])


@pytest.fixture(scope="module")
def loaded(scratch, tmp_path_factory):
    """Districts, an OpenStreetMap river, and both HydroATLAS sets loaded once for the module."""
    from naqsha.core import db as core_db
    from naqsha.ingest.connectors import hydro
    tmp = tmp_path_factory.mktemp("hydro")
    rivers, basins = tmp / "rivers_af.json", tmp / "basins_af.json"
    rivers.write_text(json.dumps(dict(archive="fixture", members=["eu", "as"], reaches=REACHES)), encoding="utf-8")
    basins.write_text(json.dumps(dict(archive="fixture", member="lev", levels=BASIN_LEVELS)), encoding="utf-8")
    with core_db.connect(autocommit=True) as db:
        restore = [_place(db, "AF0201", 2, 60.0, 30.0, 61.0, 31.0), _place(db, "AF02", 1, 60.0, 30.0, 61.0, 31.0)]
        osm = _dataset(db, "hot.waterways", "hot_waterways")
        db.execute("""INSERT INTO geo.network (segment_id, layer, class, name, name_local, geom, length_km, dataset_id, version_id)
                      VALUES ('hot.waterways:t1', 'waterway', 'river', 'Test River', 'ازمېښتي سیند',
                              ST_Multi(ST_GeomFromText('LINESTRING(60.3 30.601, 60.9 30.601)', 4326)), 57, 'hot.waterways', %s)
                      ON CONFLICT DO NOTHING""", (osm,))
        with db.transaction():
            rctx = _ctx(db, RIVERS, _dataset(db, RIVERS, "hydroatlas_rivers"), rivers)
            hydro.load_rivers(rctx)
        with db.transaction():
            bctx = _ctx(db, BASINS, _dataset(db, BASINS, "hydroatlas_basins"), basins)
            hydro.load_basins(bctx)
    yield dict(rivers=rctx, basins=bctx, basins_file=basins)
    with core_db.connect(autocommit=True) as db:
        for t in ("geo.network", "geo.area"):
            db.execute(f"DELETE FROM {t} WHERE dataset_id IN ('hot.waterways', %s, %s)", (RIVERS, BASINS))
        for put_back in restore:
            put_back(db)


def _reaches(db) -> dict[int, dict]:
    rows = db.execute("SELECT name, name_local, adm1_id, attrs, zmin FROM geo.network WHERE dataset_id=%s AND is_current",
                      (RIVERS,)).fetchall()
    return {r["attrs"]["hyriv_id"]: r for r in rows}


def test_reaches_are_numbered_so_upstream_and_downstream_are_ranges(db, loaded):
    got = _reaches(db)
    assert set(got) == {41, 42, 43, 44, 50}
    a = {i: r["attrs"] for i, r in got.items()}
    o = {i: a[i]["o"] for i in a}
    up = {i for i in a if o[44] <= o[i] < o[44] + a[44]["n"]}
    assert up == {41, 42, 43, 44} and a[41]["n"] == 1 and a[43]["n"] == 3
    assert len(set(o.values())) == 5                              # one number per reach, across both systems
    assert a[44]["leaves_area"] is True and a[50]["leaves_area"] is False and a[50]["endorheic"] is True
    assert a[44]["up_km_area"] == round(KM[41] + KM[42] + KM[43] + KM[44], 1) and a[41]["dn_km_area"] == KM[41] + KM[43] + KM[44]
    assert loaded["rivers"].stats == dict(reaches=5, systems=2, named_from_osm=2, leave_the_area=1, outside_joining=1)


def test_a_reach_is_placed_by_a_point_on_its_line_and_named_only_from_a_river_along_it(db, loaded):
    got = _reaches(db)
    assert {i: r["adm1_id"] for i, r in got.items()} == {41: "AF02", 42: "AF02", 43: "AF02", 44: "AF02", 50: None}
    assert got[43]["attrs"]["adm2_id"] == "AF0201" and "adm2_id" not in got[50]["attrs"]
    assert (got[44]["name"], got[44]["name_local"], got[44]["attrs"]["name_from"]) == ("Test River", "ازمېښتي سیند", "osm")
    assert got[44]["attrs"]["name_share"] == 1
    # 41 ends where the named river starts, but less than 100 km2 drains to it, so it is not matched at all.
    assert got[41]["name"] is None and "name_from" not in got[41]["attrs"]
    assert got[50]["attrs"]["outside"] is True and "outside" not in got[44]["attrs"]


def test_basins_are_named_after_their_largest_river_and_carry_their_provinces(db, loaded):
    rows = {r["attrs"]["hybas_id"]: r for r in db.execute(
        "SELECT label, attrs, verification_status FROM geo.area WHERE dataset_id=%s AND is_current", (BASINS,)).fetchall()}
    assert set(rows) == {4000000001, 4000000011, 4000000012}
    big = rows[4000000001]
    assert big["label"] == "Test River" and big["attrs"]["largest_reach"] == 44 and big["attrs"]["name_local"] == "ازمېښتي سیند"
    assert [p["id"] for p in big["attrs"]["provinces"]] == ["AF02"] and 10_000 < big["attrs"]["provinces"][0]["km2"] < 11_500
    assert rows[4000000011]["attrs"]["largest_reach"] == 43          # 41 to 43 lie in the upstream half
    six = {i: rows[i]["attrs"] for i in (4000000011, 4000000012)}
    assert six[4000000012]["o"] < six[4000000011]["o"] < six[4000000012]["o"] + six[4000000012]["n"]
    assert {r["verification_status"] for r in rows.values()} == {"provisional"}
    assert loaded["basins"].stats == {"basins": 3, "level_4": 1, "level_6": 2}


def test_loading_the_same_basins_again_records_no_history(db, loaded):
    from naqsha.ingest.connectors import hydro
    count = "SELECT count(*) n FROM meta.row_history WHERE table_name='geo.area' AND row_key LIKE 'hydroatlas.basins:%'"
    before = db.execute(count).fetchone()["n"]
    with db.transaction():
        hydro.load_basins(_ctx(db, BASINS, new_version(db, BASINS), loaded["basins_file"]))
    assert db.execute(count).fetchone()["n"] == before
    assert db.execute("SELECT count(*) n FROM geo.area WHERE dataset_id=%s AND is_current", (BASINS,)).fetchone()["n"] == 3


def test_an_unnamed_outlet_passes_the_basin_name_to_its_main_river_but_not_to_a_small_tributary(db, loaded):
    """The reach at a basin's outlet is often unnamed (the Helmand's, in the Sistan delta). The basin then takes the
    name of its largest named reach, if that drains at least half as much land: a small named stream names nothing."""
    from naqsha.ingest.connectors import hydro
    seg = {i: f"{RIVERS}:{i}" for i in (43, 44)}

    def reload_big() -> dict:
        with db.transaction():
            hydro.load_basins(_ctx(db, BASINS, new_version(db, BASINS), loaded["basins_file"]))
        return db.execute("SELECT label, attrs FROM geo.area WHERE area_id=%s AND is_current",
                          (f"{BASINS}:4000000001",)).fetchone()

    kept = db.execute("SELECT attrs->'upland_km2' up FROM geo.network WHERE segment_id=%s", (seg[43],)).fetchone()["up"]
    db.execute("UPDATE geo.network SET name=NULL, name_local=NULL WHERE segment_id=%s", (seg[44],))
    try:
        tributary = reload_big()                                     # named 43 drains 150 km2 of the outlet's 400
        db.execute("UPDATE geo.network SET attrs = jsonb_set(attrs, '{upland_km2}', '250') WHERE segment_id=%s", (seg[43],))
        main = reload_big()                                          # 250 of 400
    finally:
        db.execute("UPDATE geo.network SET name='Test River', name_local='ازمېښتي سیند' WHERE segment_id=%s", (seg[44],))
        db.execute("UPDATE geo.network SET attrs = jsonb_set(attrs, '{upland_km2}', %s::jsonb) WHERE segment_id=%s",
                   (json.dumps(kept), seg[43]))
        again = reload_big()
    assert tributary["label"] is None and tributary["attrs"]["largest_reach"] == 44
    assert "named_reach" not in tributary["attrs"] and "name_local" not in tributary["attrs"]
    assert (main["label"], main["attrs"]["named_reach"], main["attrs"]["largest_reach"]) == ("Test River", 43, 44)
    assert main["attrs"]["name_local"] == "ازمېښتي سیند"
    assert (again["label"], again["attrs"]["named_reach"]) == ("Test River", 44)


def test_a_river_keeps_its_name_past_a_tributary_mouth(db, loaded):
    """Below a confluence a short reach lies along both mapped rivers. The tributary's line covers all of it and the
    main river's only 77 percent, but the reach takes the name of its main branch upstream, which also passes."""
    import psycopg

    from naqsha.ingest.connectors import hydro
    lines = {1: "62.0 32.0, 62.1 32.0", 2: "62.1 32.1, 62.1 32.0", 3: "62.1 32.0, 62.115 32.0", 4: "62.115 32.0, 62.2 32.0"}
    up = {1: 500, 2: 200, 3: 700, 4: 700}
    down = {1: 3, 2: 3, 3: 4}
    osm = new_version(db, "hot.waterways")
    got = {}
    with db.transaction():
        db.execute("""CREATE TEMP TABLE _reach_in (segment_id text PRIMARY KEY, attrs jsonb, geom geometry, length_km numeric,
                                                   name text, name_local text) ON COMMIT DROP""")
        for i, wkt in lines.items():
            attrs = {"hyriv_id": i, "upland_km2": up[i], **({"next_down": down[i]} if i in down else {})}
            db.execute("""INSERT INTO _reach_in (segment_id, attrs, geom, length_km)
                          SELECT %s, %s, g, ST_Length(g::geography) / 1000
                          FROM (SELECT ST_Multi(ST_GeomFromText(%s, 4326)) g) q""",
                       (f"t:{i}", json.dumps(attrs), f"LINESTRING({wkt})"))
        for sid, name, wkt in (("t.big1", "Big River", "MULTILINESTRING((62.0 32.0, 62.1 32.0))"),
                               ("t.big2", "Big River", "MULTILINESTRING((62.1145 32.0, 62.2 32.0))"),
                               ("t.creek", "Small Creek", "MULTILINESTRING((62.1 32.1, 62.1 32.0, 62.12 32.0))")):
            db.execute("""INSERT INTO geo.network (segment_id, layer, class, name, geom, length_km, dataset_id, version_id)
                          VALUES (%s, 'waterway', 'river', %s, ST_GeomFromText(%s, 4326), 1, 'hot.waterways', %s)""",
                       (sid, name, wkt, osm))
        with db.cursor() as cur:
            named = hydro._match_names(cur)
        for r in db.execute("SELECT segment_id, name, attrs FROM _reach_in").fetchall():
            got[int(r["segment_id"][2:])] = (r["name"], r["attrs"].get("name_share"))
        first = db.execute("SELECT nm FROM _name_cand WHERE segment_id = 't:3' ORDER BY shared_km DESC").fetchall()
        raise psycopg.Rollback()
    assert [r["nm"] for r in first] == ["Small Creek", "Big River"]   # the tributary wins on overlap alone
    assert named == 4
    assert {i: g[0] for i, g in got.items()} == {1: "Big River", 2: "Small Creek", 3: "Big River", 4: "Big River"}
    assert 0.6 <= got[3][1] < 0.9                                   # the main river's own share of the short reach


# ------------------------------------------------------------------ the endpoints

@pytest.fixture(scope="module")
def client(loaded):
    from fastapi.testclient import TestClient

    from naqsha.api.app import app
    with TestClient(app) as c:
        yield c


def test_a_reach_lists_the_river_it_becomes_and_where_the_system_leaves(client, db):
    r = client.get("/api/reach/41").json()
    assert r["name"] is None and r["adm1_id"] == "AF02" and r["adm2_id"] == "AF0201"
    assert [(d["name"], d["from_km"]) for d in r["downstream"]] == [("Test River", 0)]
    assert r["end"] == "leaves" and r["end_km"] == KM[43] + KM[44] and r["cut"] is False
    assert [b["level"] for b in r["basins"]] == [4, 6]
    assert (r["estimate_type"], r["status"], r["upstream_reaches"]) == ("modeled", "provisional", 0)
    assert r["period"] == db.execute("SELECT temporal_coverage FROM meta.dataset WHERE dataset_id=%s", (RIVERS,)).fetchone()[
        "temporal_coverage"]


def test_a_named_reach_does_not_list_its_own_river_downstream_and_a_sink_says_so(client):
    r = client.get("/api/reach/43").json()
    assert r["name"] == "Test River" and r["downstream"] == [] and r["upstream_reaches"] == 2
    sink = client.get("/api/reach/50").json()
    assert sink["end"] == "sink" and sink["end_km"] == 0 and sink["outside"] is True and sink["adm1_id"] is None


@pytest.mark.parametrize("rid", ["0", "45", "100000000", "-3"])
def test_an_unknown_reach_is_not_found(client, rid):
    assert client.get(f"/api/reach/{rid}").status_code == 404


def test_the_basin_layer_and_a_basin_carry_what_the_map_and_its_panel_need(client):
    fc = client.get("/api/layer/basin.geojson").json()
    by_id = {f["properties"]["id"]: f["properties"] for f in fc["features"]}
    big = by_id[4000000001]
    assert (big["lvl"], big["name"], big["local"], big["share"]) == (4, "Test River", "ازمېښتي سیند", 0.62)
    assert 60.0 < big["lx"] < 61.0 and 30.0 < big["ly"] < 31.0 and "provinces" not in big
    a = client.get(f"/api/area/{big['aid']}").json()
    assert a["layer"] == "basin" and [p["id"] for p in a["provinces"]] == ["AF02"] and a["provinces"][0]["en"] == "Kapisa"
    assert "provinces" not in a["attrs"] and 10_000 < a["area_km2"] < 11_500 and a["status"] == "provisional"
    assert client.get("/api/area/hydroatlas.basins:nope").status_code == 404


def test_meta_counts_the_reaches_and_the_water_tiles_leave_them_out(client):
    nets = {n["dataset_id"]: n["n"] for n in client.get("/api/meta").json()["networks"]}
    assert nets[RIVERS] == 5 and nets["hot.waterways"] == 1
    from naqsha.api import tiles
    assert "hot.waterways" in tiles.LAYERS["water"][2] and RIVERS in tiles.LAYERS["rivers"][2]
