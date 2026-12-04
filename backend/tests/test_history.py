"""Row history for tables that loaders update in place, in a scratch database (see conftest.py).

Observations keep their own history (superseded rows, covered in test_review_flow.py). Every other
loaded table copies the row that is about to change or disappear into meta.row_history.
"""
from __future__ import annotations

import json

import psycopg
import pytest


@pytest.fixture(autouse=True)
def _scratch(scratch):
    """Every test in this module runs against the scratch database."""


def history(db, table: str, key_like: str = "%") -> list[dict]:
    return db.execute("SELECT * FROM meta.row_history WHERE table_name=%s AND row_key LIKE %s ORDER BY history_id",
                      (table, key_like)).fetchall()


def new_version(db, dataset_id: str, digest_char: str) -> int:
    return db.execute("INSERT INTO meta.dataset_version (dataset_id, content_sha256) VALUES (%s, %s) RETURNING version_id",
                      (dataset_id, digest_char * 64)).fetchone()["version_id"]


def loader_ctx(db, dataset_id: str, version_id: int, files: list):
    from naqsha.ingest import framework as fw
    return fw.Ctx(conn=db, dataset={"dataset_id": dataset_id}, run_id=0, version_id=version_id,
                  files=[fw.Fetched(path=p, sha256=fw.sha256_file(p)) for p in files])


# ------------------------------------------------------------- the triggers

def test_a_changed_place_keeps_its_old_row_and_a_new_version_stamp_alone_does_not(db):
    db.execute("UPDATE geo.entity SET name_en='Mahmud Raqi' WHERE entity_id='AF0201'")
    db.execute("UPDATE geo.entity SET last_verified_at=now() WHERE entity_id='AF0201'")   # stamp only

    rows = history(db, "geo.entity", "AF0201")

    assert [(r["op"], r["old_row"]["name_en"]) for r in rows] == [("update", "Mahmud-e-Raqi")]
    assert rows[0]["dataset_id"] == "test.geo" and rows[0]["version_id"] is not None


def test_replacing_a_slice_with_the_same_rows_records_nothing(db, dataset):
    ds = dataset("names_same")
    insert = ("INSERT INTO geo.entity_name (entity_id, name, lang, name_type, dataset_id) "
              "VALUES ('AF01', 'Kabul Province', 'en', 'alternative', %s)")
    db.execute(insert, (ds,))

    with db.transaction():                       # how loaders refresh their rows: delete, then insert again
        db.execute("DELETE FROM geo.entity_name WHERE dataset_id=%s", (ds,))
        db.execute(insert, (ds,))

    assert history(db, "geo.entity_name", f"%|{ds}") == []


def test_a_row_that_comes_back_changed_is_an_update_and_one_that_does_not_is_a_delete(db, dataset):
    ds = dataset("names_changed")
    for name in ("Kabul Province", "Kabul Wilayat"):
        db.execute("INSERT INTO geo.entity_name (entity_id, name, lang, name_type, dataset_id) "
                   "VALUES ('AF01', %s, 'en', 'alternative', %s)", (name, ds))

    with db.transaction():
        db.execute("DELETE FROM geo.entity_name WHERE dataset_id=%s", (ds,))
        db.execute("INSERT INTO geo.entity_name (entity_id, name, lang, name_type, dataset_id) "
                   "VALUES ('AF01', 'Kabul Province', 'en', 'former', %s)", (ds,))

    rows = {r["old_row"]["name"]: r for r in history(db, "geo.entity_name", f"%|{ds}")}
    assert rows["Kabul Province"]["op"] == "update" and rows["Kabul Province"]["old_row"]["name_type"] == "alternative"
    assert rows["Kabul Wilayat"]["op"] == "delete"


def test_history_is_append_only(db):
    db.execute("UPDATE geo.entity SET name_prs='کاپیسا ' WHERE entity_id='AF02'")
    row = history(db, "geo.entity", "AF02")[-1]

    with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
        db.execute("UPDATE meta.row_history SET old_row='{}' WHERE history_id=%s", (row["history_id"],))
    with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
        db.execute("DELETE FROM meta.row_history WHERE history_id=%s", (row["history_id"],))


def test_the_admin_api_lists_changes_without_geometry(db, reviewer):
    db.execute("UPDATE geo.entity SET name_en='Kabul City' WHERE entity_id='AF0101'")

    rows = reviewer.get("/api/admin/history").json()

    mine = next(r for r in rows if r["table_name"] == "geo.entity" and r["row_key"] == "AF0101")
    assert mine["op"] == "update" and '"name_en": "Kabul"' in mine["was"] and "geom" not in mine["was"]


def test_history_needs_a_session(scratch):
    from fastapi.testclient import TestClient

    from naqsha.api.app import app
    with TestClient(app) as c:
        assert c.get("/api/admin/history").status_code == 401


# ------------------------------------------------------- loaders and history

MARKETS = "market_id,market,admin1,admin2,latitude,longitude\n101,Kabul,Kabul,Kabul,34.52,69.18\n"
PRICE_HEAD = "market_id,commodity,unit,pricetype,currency,price,usdprice,date\n"


def test_a_revised_price_keeps_the_earlier_figure(db, dataset, tmp_path):
    from naqsha.ingest.connectors.humanitarian import load_wfp
    ds = dataset("prices", connector="wfp_prices")
    markets, prices = tmp_path / "wfp_markets_afg.csv", tmp_path / "wfp_food_prices_afg.csv"
    markets.write_text(MARKETS)
    prices.write_text(PRICE_HEAD + "101,Wheat,KG,Retail,AFN,30,0.42,2026-09-15\n101,Rice,KG,Retail,AFN,90,1.26,2026-09-15\n")
    v1 = new_version(db, ds, "1")
    first = loader_ctx(db, ds, v1, [markets, prices])
    with db.transaction():
        load_wfp(first)

    # WFP revises one figure and adds a month; the other figure is untouched.
    prices.write_text(PRICE_HEAD + "101,Wheat,KG,Retail,AFN,32,0.45,2026-09-15\n101,Rice,KG,Retail,AFN,90,1.26,2026-09-15\n"
                      "101,Wheat,KG,Retail,AFN,33,0.46,2026-10-15\n")
    v2 = new_version(db, ds, "2")
    second = loader_ctx(db, ds, v2, [markets, prices])
    with db.transaction():
        load_wfp(second)

    assert (first.stats["prices_new"], first.stats["prices_revised"]) == (2, 0)
    assert (second.stats["prices_new"], second.stats["prices_revised"]) == (1, 1)
    now = db.execute("SELECT price::float8 AS price, version_id FROM stat.price WHERE dataset_id=%s AND commodity='Wheat' "
                     "AND obs_date='2026-09-15'", (ds,)).fetchone()
    assert (now["price"], now["version_id"]) == (32.0, v2)
    kept, = history(db, "stat.price", "wfp:101|%")
    assert kept["op"] == "update" and float(kept["old_row"]["price"]) == 30.0
    assert (kept["version_id"], kept["replaced_by_version_id"]) == (v1, v2)
    # The market itself did not change (same name, same point): a new version stamp is not history.
    assert history(db, "geo.feature", "wfp:101") == []


def _square(db, entity_id: str, level: int, x0: float, y0: float, x1: float, y1: float) -> None:
    v = db.execute("SELECT version_id FROM geo.entity WHERE entity_id=%s", (entity_id,)).fetchone()["version_id"]
    db.execute("""INSERT INTO geo.boundary (entity_id, dataset_id, version_id, level, source_code, source_name, is_primary, geom)
                  VALUES (%s, 'test.geo', %s, %s, %s, %s, true, ST_Multi(ST_MakeEnvelope(%s,%s,%s,%s,4326)))
                  ON CONFLICT DO NOTHING""", (entity_id, v, level, entity_id, entity_id, x0, y0, x1, y1))


def _osm_names(path, kabul_ps: str) -> None:
    def unit(level: str, en: str, ps: str, lon: float, lat: float) -> dict:
        return {"type": "relation", "center": {"lon": lon, "lat": lat},
                "tags": {"admin_level": level, "name:en": en, "name:ps": ps}}
    path.write_text(json.dumps({"elements": [unit("4", "Kabul Province", kabul_ps, 69.5, 34.5),
                                             unit("4", "Kapisa Province", "کاپيسا ولايت", 69.5, 35.5)]}, ensure_ascii=False))


def test_pashto_display_names_come_from_osm_with_their_origin_and_never_replace_another_source(db, dataset, tmp_path):
    from naqsha.ingest.connectors.osm import load_names
    ds = dataset("osmnames", connector="overpass_names")
    _square(db, "AF01", 1, 69, 34, 70, 35)
    _square(db, "AF02", 1, 69, 35, 70, 36)
    db.execute("UPDATE geo.entity SET name_ps='کاپیسا' WHERE entity_id='AF02'")     # a Pashto name from another source
    names = tmp_path / "admin_names.json"

    _osm_names(names, "کابل ولايت")
    first = loader_ctx(db, ds, new_version(db, ds, "1"), [names])
    with db.transaction():
        load_names(first)

    got = {r["entity_id"]: r for r in db.execute(
        "SELECT entity_id, name_ps, name_ps_dataset FROM geo.entity WHERE entity_id IN ('AF01','AF02')")}
    assert (got["AF01"]["name_ps"], got["AF01"]["name_ps_dataset"]) == ("کابل", ds)       # type word dropped, origin kept
    assert (got["AF02"]["name_ps"], got["AF02"]["name_ps_dataset"]) == ("کاپیسا", None)   # not replaced
    assert first.stats["pashto_display_names"] == 1 and first.stats["matched_l1"] == 2
    as_tagged = {r["name"] for r in db.execute("SELECT name FROM geo.entity_name WHERE dataset_id=%s AND lang='ps'", (ds,))}
    assert as_tagged == {"کابل ولايت", "کاپيسا ولايت"}                                    # stored exactly as OSM has them

    # The same file again changes nothing; a corrected OSM name replaces our own earlier one, with history.
    marks = len(history(db, "geo.entity_name", f"%|{ds}")), len(history(db, "geo.entity", "AF01"))
    again = loader_ctx(db, ds, new_version(db, ds, "2"), [names])
    with db.transaction():
        load_names(again)
    assert (len(history(db, "geo.entity_name", f"%|{ds}")), len(history(db, "geo.entity", "AF01"))) == marks

    _osm_names(names, "کابل ښار ولايت")
    third = loader_ctx(db, ds, new_version(db, ds, "3"), [names])
    with db.transaction():
        load_names(third)
    assert db.execute("SELECT name_ps FROM geo.entity WHERE entity_id='AF01'").fetchone()["name_ps"] == "کابل ښار"
    assert history(db, "geo.entity", "AF01")[-1]["old_row"]["name_ps"] == "کابل"


def _infra_file(path, *names: str) -> None:
    path.write_text(json.dumps({"elements": [
        {"type": "node", "id": i + 1, "lat": 34.5, "lon": 69.1 + i / 10, "tags": {"amenity": "townhall", "name": n}}
        for i, n in enumerate(names)]}))


def test_reloading_the_same_features_writes_no_history_and_a_removed_one_is_retired_once(db, dataset, tmp_path):
    from naqsha.ingest.connectors.osm import load_infra
    ds = dataset("infra", connector="overpass_infra")
    f = tmp_path / "infra.json"

    def load(digest_char: str) -> None:
        with db.transaction():
            load_infra(loader_ctx(db, ds, new_version(db, ds, digest_char), [f]))

    def current() -> set[str]:
        return {r["name"] for r in db.execute("SELECT name FROM geo.feature WHERE dataset_id=%s AND is_current", (ds,))}

    _infra_file(f, "Kabul Municipality", "Herat Governor Office")
    load("1")
    load("2")                                             # a new version of the dataset with the same content
    assert current() == {"Kabul Municipality", "Herat Governor Office"}
    assert history(db, "geo.feature", "osm.infra:%") == []

    _infra_file(f, "Kabul Municipality")                 # the second office is no longer mapped
    load("3")
    assert current() == {"Kabul Municipality"}
    retired, = history(db, "geo.feature", "osm.infra:%")
    assert retired["op"] == "update" and retired["old_row"]["name"] == "Herat Governor Office"
    assert retired["old_row"]["is_current"] is True

    _infra_file(f, "Kabul Municipality", "Herat Governor Office")
    load("4")                                             # and it comes back
    assert current() == {"Kabul Municipality", "Herat Governor Office"}
    assert len(history(db, "geo.feature", "osm.infra:%")) == 2


def test_a_border_post_just_outside_the_boundary_line_takes_the_nearest_district(db, dataset, tmp_path):
    """The boundary file draws the border a few metres from where OpenStreetMap has the post. The post is
    placed in the district it stands beside; nothing else across the line is, and neither is a post far out."""
    from naqsha.ingest.connectors.osm import BORDER_POST_M, load_infra
    ds = dataset("posts", connector="overpass_infra")
    post = {"barrier": "border_control"}
    f = tmp_path / "infra.json"
    f.write_text(json.dumps({"elements": [
        {"type": "node", "id": 701, "lat": 30.5, "lon": 61.0005, "tags": post},     # about 48 m east of the line
        {"type": "node", "id": 702, "lat": 30.5, "lon": 61.03, "tags": post},       # about 2.9 km out
        {"type": "node", "id": 703, "lat": 30.5, "lon": 61.0005, "tags": {"amenity": "townhall", "name": "Office across the line"}},
        {"type": "node", "id": 704, "lat": 30.5, "lon": 60.5, "tags": post}]}))     # inside the district
    assert 48 < BORDER_POST_M < 2900
    _square(db, "AF0201", 2, 60.0, 30.0, 61.0, 31.0)
    try:
        with db.transaction():
            load_infra(loader_ctx(db, ds, new_version(db, ds, "7"), [f]))
        placed = {r["feature_id"]: (r["adm2_id"], r["adm1_id"]) for r in db.execute(
            "SELECT feature_id, adm2_id, adm1_id FROM geo.feature WHERE dataset_id=%s", (ds,))}
    finally:   # the other tests of this module load points with no district polygon under them
        db.execute("DELETE FROM geo.boundary WHERE entity_id='AF0201' AND level=2 AND dataset_id='test.geo'")
    assert placed == {"osm.infra:node/701": ("AF0201", "AF02"), "osm.infra:node/702": (None, None),
                      "osm.infra:node/703": (None, None), "osm.infra:node/704": ("AF0201", "AF02")}


# ------------------------------------------------- sites that are never shown

def _stored(db, ds: str) -> set[str]:
    """Names of every feature of the dataset still in the public table, current or not."""
    return {r["name"] or r["name_local"] for r in
            db.execute("SELECT name, name_local FROM geo.feature WHERE dataset_id=%s", (ds,))}


def test_a_security_site_is_never_stored_and_one_stored_earlier_is_deleted(db, dataset, tmp_path):
    from naqsha.ingest.connectors.osm import load_infra
    ds = dataset("infra_sensitive", connector="overpass_infra")
    f = tmp_path / "infra.json"
    f.write_text(json.dumps({"elements": [
        {"type": "way", "id": 501, "center": {"lat": 34.5, "lon": 69.1}, "tags": {"office": "government", "name": "Kabul Customs"}},
        {"type": "way", "id": 502, "center": {"lat": 34.5, "lon": 69.2}, "tags": {"office": "government", "name": "Provincial Prison"}},
        {"type": "way", "id": 503, "center": {"lat": 34.5, "lon": 69.3},
         "tags": {"office": "government", "landuse": "military", "name": "Office"}}]}))
    version = new_version(db, ds, "1")

    with db.transaction():
        first = loader_ctx(db, ds, version, [f])
        load_infra(first)

    assert _stored(db, ds) == {"Kabul Customs"}
    assert first.stats["excluded_sensitive"] == 2

    # Rows from before the rule existed: one the file still has, and a retired one it no longer has.
    db.execute(
        """INSERT INTO geo.feature (feature_id, layer, subtype, name, name_local, geom, dataset_id, version_id,
                                    verification_status, is_current)
           VALUES ('osm.infra:way/502', 'infrastructure', 'government', 'Provincial Prison', NULL,
                   ST_SetSRID(ST_MakePoint(69.2, 34.5), 4326), %(ds)s, %(v)s, 'provisional', true),
                  ('osm.infra:way/599', 'infrastructure', 'government', NULL, 'قوماندانی امنیه',
                   ST_SetSRID(ST_MakePoint(69.4, 34.5), 4326), %(ds)s, %(v)s, 'provisional', false)""",
        {"ds": ds, "v": version})

    with db.transaction():                        # the same version again, as `ingest --force` reloads it
        again = loader_ctx(db, ds, version, [f])
        load_infra(again)

    assert _stored(db, ds) == {"Kabul Customs"}
    assert again.stats["removed_sensitive"] == 2
    deleted = [r for r in history(db, "geo.feature", "osm.infra:way/5%") if r["op"] == "delete"]
    assert sorted(r["row_key"] for r in deleted) == ["osm.infra:way/502", "osm.infra:way/599"]


def test_a_military_airfield_in_a_hot_export_is_left_out(db, dataset, tmp_path, monkeypatch):
    import zipfile
    from naqsha.ingest.connectors import osm
    ds = dataset("airfields", connector="hot_points")
    monkeypatch.setitem(osm.POINT_LAYERS, ds, ("fixture", "fixture_geojson.zip", "airport"))

    def feature(osm_id: str, lon: float, **names: str) -> dict:
        return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, 34.5]},
                "properties": {"id": osm_id, "aeroway": "aerodrome", **names}}

    z = tmp_path / "fixture_geojson.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("airports.geojson", json.dumps({"type": "FeatureCollection", "features": [
            feature("way/701", 69.1, name="Bamyan Airport", name_ps="د بامیان هوايي ډګر"),
            feature("way/702", 69.2, name="Bagram Air Base"),
            feature("way/703", 69.3, name="Shindand", name_fa="فرودگاه نظامی شیندند"),
            feature("way/704", 69.4, name="Camp Shorabak")]}))

    with db.transaction():
        ctx = loader_ctx(db, ds, new_version(db, ds, "1"), [z])
        osm.load_hot_points(ctx)

    assert _stored(db, ds) == {"Bamyan Airport"}
    assert ctx.stats["excluded_sensitive"] == 3


def _office(osm_id: int, **tags: str) -> dict:
    return {"type": "way", "id": osm_id, "center": {"lat": 34.5, "lon": 69.0 + osm_id / 10000},
            "tags": {"office": "government", **tags}}


def _store_directly(db, ds: str, version: int, feature_id: str, name: str | None, attrs: dict | None = None) -> None:
    """A row as an earlier load, under an earlier rule, would have left it."""
    db.execute(
        """INSERT INTO geo.feature (feature_id, layer, subtype, name, attrs, geom, dataset_id, version_id,
                                    verification_status, is_current)
           VALUES (%s, 'infrastructure', 'government', %s, %s, ST_SetSRID(ST_MakePoint(69.2, 34.5), 4326), %s, %s,
                   'provisional', true)""", (feature_id, name, json.dumps(attrs or {}), ds, version))


def test_an_office_with_no_name_and_no_stated_kind_is_not_stored(db, dataset, tmp_path):
    """Found by the review of the rule (29 Nov 2026): three offices tagged government=police were on the
    map, and 27 offices had neither a name nor a kind, so nothing could say they were not such a site."""
    from naqsha.ingest.connectors.osm import load_infra
    from naqsha.ingest.sensitive import RULE_ID
    ds = dataset("infra_unnamed", connector="overpass_infra")
    f = tmp_path / "infra.json"
    f.write_text(json.dumps({"elements": [
        _office(601),                                             # nothing to judge it by
        _office(602, government="customs"),                       # no name, but its kind is stated
        {"type": "way", "id": 603, "center": {"lat": 34.5, "lon": 69.3}, "tags": {"amenity": "townhall"}},
        _office(604, government="police"),
        _office(605, name="Kabul Customs")]}))
    version = new_version(db, ds, "1")
    _store_directly(db, ds, version, "osm.infra:way/601", None)   # both were stored by an earlier load
    _store_directly(db, ds, version, "osm.infra:way/604", None, {"government": "police"})

    with db.transaction():
        ctx = loader_ctx(db, ds, version, [f])
        load_infra(ctx)

    stored = {r["feature_id"]: r["attrs"] for r in
              db.execute("SELECT feature_id, attrs FROM geo.feature WHERE dataset_id=%s", (ds,))}
    assert set(stored) == {"osm.infra:way/602", "osm.infra:way/603", "osm.infra:way/605"}
    assert stored["osm.infra:way/602"]["government"] == "customs"           # kept, so a later rule can judge the row
    assert (ctx.stats["excluded_sensitive"], ctx.stats["skipped_unnamed_office"]) == (1, 1)
    assert (ctx.stats["removed_sensitive"], ctx.stats["removed_unnamed_office"]) == (1, 1)
    assert ctx.never_public == {"osm.infra:way/601", "osm.infra:way/604"}
    assert ctx.stats["sensitive_rule"] == RULE_ID


def test_an_address_that_names_a_security_site_is_not_stored_with_the_feature(db, dataset, tmp_path, monkeypatch):
    import zipfile
    from naqsha.ingest.connectors import osm
    ds = dataset("schools", connector="hot_points")
    monkeypatch.setitem(osm.POINT_LAYERS, ds, ("fixture", "fixture_geojson.zip", "education"))
    z = tmp_path / "fixture_geojson.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("schools.geojson", json.dumps({"type": "FeatureCollection", "features": [
            {"type": "Feature", "geometry": {"type": "Point", "coordinates": [69.1, 34.5]},
             "properties": {"id": "way/711", "amenity": "school", "name": "Lycee", "addr_city": "Police Station Zone # 5"}},
            {"type": "Feature", "geometry": {"type": "Point", "coordinates": [69.2, 34.5]},
             "properties": {"id": "way/712", "amenity": "school", "name": "Maktab", "addr_city": "Kabul"}}]}))

    with db.transaction():
        osm.load_hot_points(loader_ctx(db, ds, new_version(db, ds, "1"), [z]))

    cities = {r["name"]: r["attrs"].get("addr_city") for r in
              db.execute("SELECT name, attrs FROM geo.feature WHERE dataset_id=%s", (ds,))}
    assert cities == {"Lycee": None, "Maktab": "Kabul"}                      # the school stays, that address does not


def test_a_road_named_after_a_security_site_keeps_its_line_and_loses_the_name(db, dataset, tmp_path, monkeypatch):
    """Road names went into the tiles unjudged, and a road without a name was stored with the text "nan"."""
    import zipfile
    import geopandas
    from shapely.geometry import LineString
    from naqsha.ingest import framework as fw
    from naqsha.ingest.connectors import osm
    from naqsha.ingest.sensitive import RULE_ID
    ds = dataset("roads", connector="hot_lines")
    monkeypatch.setitem(osm.LINE_LAYERS, ds, ("fixture", "GeoPackage", "Geopackage", "fixture_roads_gpkg.zip", "road"))
    monkeypatch.setattr(osm, "WORK", tmp_path / "work")
    line = LineString([(69.1, 34.5), (69.2, 34.6)])
    roads = geopandas.GeoDataFrame(
        {"id": ["way/1", "way/2", "way/3", "way/4"],
         "name": ["Darulaman Road", "Mahbas Street", None, "سرک"],
         "name_en": [None, None, None, None],
         "name_ps": [None, None, None, "د امنیه قومنداني لار"],
         "name_fa": ["جاده دارالامان", None, None, None],
         "highway": ["primary"] * 4, "surface": ["asphalt", None, None, None]},
        geometry=[line] * 4, crs="EPSG:4326")
    gpkg = tmp_path / "fixture_roads.gpkg"
    roads.to_file(gpkg, driver="GPKG")
    z = tmp_path / "fixture_roads_gpkg.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.write(gpkg, gpkg.name)

    with db.transaction():
        ctx = fw.Ctx(conn=db, dataset={"dataset_id": ds}, run_id=0, version_id=new_version(db, ds, "1"),
                     files=[fw.Fetched(path=z, sha256=fw.sha256_file(z))])
        osm.load_hot_lines(ctx)

    stored = {r["segment_id"].split(":")[1]: (r["name"], r["name_local"], r["surface"]) for r in
              db.execute("SELECT segment_id, name, name_local, surface FROM geo.network WHERE dataset_id=%s", (ds,))}
    assert stored == {"way/1": ("Darulaman Road", "جاده دارالامان", "asphalt"),
                      "way/2": (None, None, None),              # named after a prison
                      "way/3": (None, None, None),              # no name: an empty cell, not the text "nan"
                      "way/4": (None, None, None)}              # the Pashto name alone is enough
    assert (ctx.stats["segments"], ctx.stats["names_hidden"], ctx.stats["sensitive_rule"]) == (4, 2, RULE_ID)


def test_a_feature_that_is_no_longer_current_is_not_served(db, dataset, reviewer):
    """Retired rows stay in the table for the record. The public endpoint handed them out by id."""
    ds = dataset("retired", connector="overpass_infra")
    version = new_version(db, ds, "1")
    _store_directly(db, ds, version, "osm.infra:way/1001", "Kabul Customs")
    _store_directly(db, ds, version, "osm.infra:way/1002", "Old Customs House")
    _store_directly(db, ds, version, "osm.infra:way/1003", "Customs Across The Line")
    # The scratch database has no boundary polygons, so the province a load would find is written here.
    db.execute("UPDATE geo.feature SET adm1_id='AF01' WHERE feature_id IN ('osm.infra:way/1001', 'osm.infra:way/1002')")
    db.execute("UPDATE geo.feature SET is_current=false WHERE feature_id='osm.infra:way/1002'")

    assert reviewer.get("/api/feature/osm.infra:way/1001").status_code == 200
    assert reviewer.get("/api/feature/osm.infra:way/1002").status_code == 404
    assert reviewer.get("/api/feature/osm.infra:way/1003").status_code == 404   # current, but outside every province


INFRA_SERVED: dict = {}


def _register_infra_fixture() -> None:
    """The real infrastructure loader behind a fixture source, so whole runs can be tested."""
    from naqsha.ingest import framework as fw
    from naqsha.ingest.connectors import osm

    def fetch(ctx: fw.Ctx) -> list[fw.Fetched]:
        return [fw.snapshot_json(INFRA_SERVED, fw.RAW / "fixture" / "infra.json")]

    fw.connector("test_infra", fetch)(osm.load_infra)


def _serve_offices(*offices: dict) -> None:
    INFRA_SERVED.clear()
    INFRA_SERVED["elements"] = list(offices)


def test_a_version_held_for_review_still_removes_what_the_rule_excludes(db, dataset):
    """A held version rolls its load back. The deletion of a site the rule excludes must not go with it."""
    from naqsha.ingest import framework as fw
    _register_infra_fixture()
    ds = dataset("infra_held", connector="test_infra")
    _serve_offices(_office(801, name="Kabul Customs"), _office(802, name="Passport Office"))
    first = fw.run_dataset(ds, "cli")
    assert first["status"] == "published"
    version = db.execute("SELECT current_version_id v FROM meta.dataset WHERE dataset_id=%s", (ds,)).fetchone()["v"]
    _store_directly(db, ds, version, "osm.infra:way/803", "Provincial Prison")

    _serve_offices(_office(801, name="Kabul Customs"), _office(802, name="Passport Office"),
                   _office(803, name="Provincial Prison"), _office(804, name="Revenue Office"))
    held = fw.run_dataset(ds, "schedule")

    assert held["status"] == "pending_review"
    assert _stored(db, ds) == {"Kabul Customs", "Passport Office"}           # no prison, and no unreviewed office
    assert held["stats"]["removed_sensitive_while_held"] == 1
    deleted, = [r for r in history(db, "geo.feature", "osm.infra:way/803") if r["op"] == "delete"]
    assert deleted["changed_by_dataset_id"] == ds


PEGMATITE_SERVED: dict = {}


def _register_pegmatite_fixture() -> None:
    """The real pegmatite store behind a fixture source: each served field is a small square in Nuristan."""
    import pandas as pd
    from shapely.geometry import box

    from naqsha.ingest import framework as fw
    from naqsha.ingest.connectors import minerals

    def fetch(ctx: fw.Ctx) -> list[fw.Fetched]:
        return [fw.snapshot_json(PEGMATITE_SERVED, fw.RAW / "fixture" / "pegmatite.json")]

    def load(ctx: fw.Ctx) -> None:
        minerals._store_pegmatite(ctx, pd.DataFrame([
            dict(DEPOSITE_N=name, MAJOR="Li", MINOR="", DEPOSIT_TY="Pegmatite", DEPOSIT_SI="", PROVINCE="Nuristan",
                 UN_ID=uid, geometry=box(70 + uid / 100, 35, 70.005 + uid / 100, 35.005))
            for uid, name in PEGMATITE_SERVED["fields"]]))

    fw.connector("test_pegmatite", fetch)(load)


def test_a_version_held_for_review_still_removes_an_area_the_rule_excludes(db, dataset):
    """An area gets what a point gets: the deletion of what the rule excludes survives a held, rolled-back load."""
    from naqsha.ingest import framework as fw
    _register_pegmatite_fixture()
    ds = dataset("pegmatite_held", connector="test_pegmatite")
    PEGMATITE_SERVED.update(fields=[[1, "Alinghar"], [2, "Dara-e Pech"]])
    assert fw.run_dataset(ds, "cli")["status"] == "published"
    version = db.execute("SELECT current_version_id v FROM meta.dataset WHERE dataset_id=%s", (ds,)).fetchone()["v"]
    # A field as a load under an earlier rule, one that did not yet leave the word out, would have stored it.
    db.execute("""INSERT INTO geo.area (area_id, layer, label, geom, dataset_id, version_id, verification_status)
                  VALUES (%s, 'pegmatite', 'Kandak pegmatite field', ST_Multi(ST_MakeEnvelope(71, 35, 71.005, 35.005, 4326)),
                          %s, %s, 'verified')""", (f"{ds}:peg:3-9", ds, version))

    PEGMATITE_SERVED.update(fields=[[1, "Alinghar"], [2, "Dara-e Pech"], [4, "Pasghushta"]])
    held = fw.run_dataset(ds, "schedule")

    assert held["status"] == "pending_review"
    stored = {r["label"] for r in db.execute("SELECT label FROM geo.area WHERE dataset_id=%s", (ds,))}
    assert stored == {"Alinghar", "Dara-e Pech"}                 # the excluded field is gone, the unreviewed one not added
    assert held["stats"]["removed_sensitive_while_held"] == 1


def test_a_changed_rule_loads_the_published_version_again_from_its_archive(db, dataset, monkeypatch):
    """An unchanged file is not loaded again, so without this a new word in the rule would never reach
    data that is already stored."""
    from naqsha.ingest import framework as fw
    from naqsha.ingest import reapply
    _register_infra_fixture()
    monkeypatch.setattr(reapply, "RULED_CONNECTORS", ("test_infra",))
    monkeypatch.setattr(reapply, "rebuild_basemap", lambda: "current")      # the real archive is not under test here
    ds = dataset("infra_rule", connector="test_infra", auto_publish=True)
    _serve_offices(_office(901, name="Kabul Customs"), _office(902, name="Passport Office"))
    assert fw.run_dataset(ds, "cli")["status"] == "published"
    assert ds not in reapply.outdated()                                       # loaded under the present rule
    version = db.execute("SELECT current_version_id v FROM meta.dataset WHERE dataset_id=%s", (ds,)).fetchone()["v"]

    # As if the rule had changed since: the version names another rule, and a row it now excludes is stored.
    db.execute("""UPDATE meta.dataset_version SET validation = validation || '{"sensitive_rule": "an-older-rule"}'
                  WHERE version_id=%s""", (version,))
    _store_directly(db, ds, version, "osm.infra:way/903", "Provincial Prison")
    notice = db.execute("""INSERT INTO meta.review_item (dataset_id, version_id, kind, severity, title)
                           VALUES (%s, %s, 'anomaly', 'warning', 'A question for the reviewer') RETURNING review_id""",
                        (ds, version)).fetchone()["review_id"]
    # The source meanwhile serves something nobody has reviewed, and the working copy already holds it.
    _serve_offices(_office(901, name="Kabul Customs"), _office(904, name="Unreviewed Office"))
    (fw.RAW / "fixture" / "infra.json").write_text(json.dumps(INFRA_SERVED))
    assert reapply.outdated() == [ds]

    assert reapply.reapply() == {ds: "published"}

    assert _stored(db, ds) == {"Kabul Customs", "Passport Office"}           # the published file, without the prison
    now = db.execute("""SELECT d.current_version_id v, x.validation ->> 'sensitive_rule' rule
                        FROM meta.dataset d JOIN meta.dataset_version x ON x.version_id = d.current_version_id
                        WHERE d.dataset_id=%s""", (ds,)).fetchone()
    assert (now["v"], now["rule"]) == (version, reapply.RULE_ID)
    assert reapply.outdated() == []
    assert db.execute("SELECT status FROM meta.review_item WHERE review_id=%s", (notice,)).fetchone()["status"] == "open"
    reason = db.execute("""SELECT reason FROM meta.audit_log WHERE action='publish' AND object_id=%s
                           ORDER BY audit_id DESC LIMIT 1""", (str(version),)).fetchone()["reason"]
    assert reason.endswith("(published version loaded again)")


def test_a_version_without_an_archive_is_loaded_again_only_from_its_own_bytes(db, dataset, monkeypatch):
    """Versions published before archiving began have only a working copy. A reload may use it when its hash is the
    published version's, and never when a later download has replaced it."""
    from naqsha.ingest import framework as fw
    from naqsha.ingest import reapply
    _register_infra_fixture()
    monkeypatch.setattr(reapply, "RULED_CONNECTORS", ("test_infra",))
    monkeypatch.setattr(reapply, "rebuild_basemap", lambda: "current")      # the real archive is not under test here
    ds = dataset("infra_no_archive", connector="test_infra", auto_publish=True)
    _serve_offices(_office(951, name="Kabul Customs"))
    assert fw.run_dataset(ds, "cli")["status"] == "published"
    work = fw.RAW / "fixture" / "infra.json"
    published_bytes = work.read_bytes()

    def forget_the_archive() -> None:
        db.execute("""UPDATE meta.dataset_version SET local_path='fixture/infra.json', work_paths=NULL,
                             validation = validation || '{"sensitive_rule": "an-older-rule"}'
                      WHERE dataset_id=%s""", (ds,))

    # A later download has replaced the working copy: those bytes were never published, so nothing is loaded.
    forget_the_archive()
    _serve_offices(_office(952, name="Unreviewed Office"))
    work.write_text(json.dumps(INFRA_SERVED))
    assert reapply.reapply() == {ds: "not_reloaded"}
    assert _stored(db, ds) == {"Kabul Customs"}

    # The working copy is gone: nothing to load, and nothing is fetched in its place.
    work.unlink()
    assert reapply.reapply() == {ds: "not_reloaded"}
    assert _stored(db, ds) == {"Kabul Customs"} and not work.exists()

    # The working copy is the published file, byte for byte: it is loaded, and the version has an archive from now on.
    work.write_bytes(published_bytes)
    _store_directly(db, ds, db.execute("SELECT current_version_id v FROM meta.dataset WHERE dataset_id=%s",
                                       (ds,)).fetchone()["v"], "osm.infra:way/953", "Provincial Prison")
    assert reapply.reapply() == {ds: "published"}
    assert _stored(db, ds) == {"Kabul Customs"}
    kept = db.execute("""SELECT v.local_path, v.work_paths FROM meta.dataset d JOIN meta.dataset_version v
                         ON v.version_id = d.current_version_id WHERE d.dataset_id=%s""", (ds,)).fetchone()
    assert kept["local_path"].startswith("_versions/") and kept["work_paths"] == "fixture/infra.json"


LEARNED: dict = {"finding": None}


def _register_learning_fixture() -> None:
    """A loader that, from some day on, reads more of the same file and finds something in it."""
    from naqsha.ingest import framework as fw

    def fetch(ctx: fw.Ctx) -> list[fw.Fetched]:
        return [fw.snapshot_json({"rows": [1, 2, 3]}, fw.RAW / "fixture" / "learning.json")]

    def load(ctx: fw.Ctx) -> None:
        if LEARNED["finding"]:
            ctx.finding("anomaly", "warning", LEARNED["finding"], check="total_mismatch")

    fw.connector("test_learning", fetch)(load)


def test_a_reload_files_what_it_finds_for_the_reviewer_once(db, dataset):
    """A reload publishes without a review, because the file is already public. What the loader newly finds in
    that file was never shown to anyone, so it must reach the reviewer, and not again on every reload."""
    from naqsha.ingest import framework as fw
    _register_learning_fixture()
    LEARNED["finding"] = None
    ds = dataset("learning", connector="test_learning")
    assert fw.run_dataset(ds, "cli")["status"] == "published"
    version = db.execute("SELECT current_version_id v FROM meta.dataset WHERE dataset_id=%s", (ds,)).fetchone()["v"]

    def items() -> list[tuple]:
        return [(r["title"], r["status"], r["version_id"]) for r in db.execute(
            "SELECT title, status, version_id FROM meta.review_item WHERE dataset_id=%s ORDER BY review_id", (ds,))]
    assert items() == []

    LEARNED["finding"] = "provinces sum to 90, the table total says 100"
    try:
        first = fw.run_dataset(ds, "cli", reload_current=True, actor="cli")
        second = fw.run_dataset(ds, "cli", reload_current=True, actor="cli")
    finally:
        LEARNED["finding"] = None

    assert (first["status"], second["status"]) == ("published", "published")
    assert items() == [("provinces sum to 90, the table total says 100", "open", version)]
    assert first["stats"]["findings_at_publish"] == ["provinces sum to 90, the table total says 100"]


WORDING: dict = {"note": "Sum of the items the table lists.", "value": 40, "edition": 1}


def _register_wording_fixture() -> None:
    """A loader whose figures stay the same while it words their note differently."""
    from naqsha.ingest import framework as fw

    def fetch(ctx: fw.Ctx) -> list[fw.Fetched]:
        return [fw.snapshot_json({"rows": [WORDING["edition"]]}, fw.RAW / "fixture" / "wording.json")]

    def load(ctx: fw.Ctx) -> None:
        label, start, end = fw.year_period(2024)
        for place in ("AF01", "AF02"):
            ctx.obs("test.count", place, WORDING["value"], label, start, end, "official_estimate", "high", "verified",
                    methodology="Read from the table.", notes=WORDING["note"])

    fw.connector("test_wording", fetch)(load)


def test_a_reload_may_reword_a_note_and_the_old_wording_is_kept_in_the_audit_log(db, dataset):
    """The figure, its row and its dates stay; only the text changes, and what it said before is not lost."""
    from naqsha.ingest import framework as fw
    _register_wording_fixture()
    WORDING.update(note="Sum of the items the table lists.", value=40)
    ds = dataset("wording", connector="test_wording")
    assert fw.run_dataset(ds, "cli")["status"] == "published"

    def rows() -> list[tuple]:
        return [(r["obs_id"], r["entity_id"], float(r["value"]), r["notes"], r["is_current"]) for r in db.execute(
            "SELECT obs_id, entity_id, value, notes, is_current FROM stat.observation WHERE dataset_id=%s ORDER BY obs_id", (ds,))]
    before = rows()

    WORDING["note"] = "Sum of the items the table lists. The table has no figure for apple here."
    try:
        again = fw.run_dataset(ds, "cli", reload_current=True, actor="cli")
        once_more = fw.run_dataset(ds, "cli", reload_current=True, actor="cli")
    finally:
        WORDING["note"] = "Sum of the items the table lists."

    assert again["status"] == "published" and again["stats"]["obs_reworded"] == 2
    assert "obs_reworded" not in once_more["stats"]              # nothing left to reword the second time
    assert rows() == [(i, e, v, "Sum of the items the table lists. The table has no figure for apple here.", True)
                      for i, e, v, _, _ in before]               # same rows, same values, nothing superseded
    version = db.execute("SELECT current_version_id v FROM meta.dataset WHERE dataset_id=%s", (ds,)).fetchone()["v"]
    logged = db.execute("""SELECT before, after, reason FROM meta.audit_log
                           WHERE action='reword' AND object_id=%s""", (str(version),)).fetchall()
    assert len(logged) == 1
    # The earlier wording is kept with the rows that carried it.
    assert logged[0]["before"] == [{"methodology": "Read from the table.", "notes": "Sum of the items the table lists.", "values": 2,
                                    "obs_ids": [i for i, *_ in before]}]
    assert logged[0]["after"][0]["notes"].endswith("no figure for apple here.") and "2 unchanged value(s)" in logged[0]["reason"]
    # The change of text went to the reviewer once, old wording beside new, and is not asked again by the next reload.
    asked = db.execute("""SELECT kind, severity, status, title, payload FROM meta.review_item
                          WHERE version_id=%s AND payload->>'check' = 'reworded'""", (version,)).fetchall()
    assert [(r["kind"], r["severity"], r["status"], r["title"]) for r in asked] == [
        ("changed_dataset", "info", "open", f"2 unchanged value(s) of {ds} get a new note or method text")]
    assert asked[0]["payload"]["changes"] == [{
        "values": 2, "methodology_before": "Read from the table.", "notes_before": "Sum of the items the table lists.",
        "methodology_after": "Read from the table.",
        "notes_after": "Sum of the items the table lists. The table has no figure for apple here."}]


def test_a_version_held_for_review_tells_the_reviewer_that_only_the_wording_changed(db, dataset):
    """Nothing is published and no text is replaced while the version waits; the reviewer still sees what would change."""
    from naqsha.ingest import framework as fw
    _register_wording_fixture()
    WORDING.update(note="Sum of the items the table lists.", value=40)
    ds = dataset("wording_held", connector="test_wording")
    assert fw.run_dataset(ds, "cli")["status"] == "published"

    WORDING.update(note="Sum of the items the table lists, as printed.", edition=2)     # a new file with the same figures
    try:
        held = fw.run_dataset(ds, "schedule")
    finally:
        WORDING.update(note="Sum of the items the table lists.", edition=1)

    assert held["status"] == "pending_review"
    items = db.execute("""SELECT r.title, r.severity, r.payload FROM meta.review_item r JOIN meta.dataset_version v USING (version_id)
                          WHERE r.dataset_id=%s AND v.status='pending_review'""", (ds,)).fetchall()
    assert [(r["title"], r["severity"]) for r in items] == [(f"2 unchanged value(s) of {ds} get a new note or method text", "info")]
    assert items[0]["payload"]["changes"][0]["notes_after"] == "Sum of the items the table lists, as printed."
    assert {r["notes"] for r in db.execute("SELECT notes FROM stat.observation WHERE dataset_id=%s", (ds,))} == {
        "Sum of the items the table lists."}                    # the published text is untouched while the version waits
    assert db.execute("SELECT count(*) n FROM meta.audit_log WHERE action='reword' AND reason LIKE %s",
                      (f"%{ds}%",)).fetchone()["n"] == 0


# ------------------------------------------------- who changed the row (008)

RENAMER: dict = {}


def _register_renamer() -> None:
    """A fixture dataset that, like the OSM names, changes rows another dataset owns."""
    from naqsha.ingest import framework as fw

    def fetch(ctx: fw.Ctx) -> list[fw.Fetched]:
        return [fw.snapshot_json(RENAMER, fw.RAW / "fixture" / "renamer.json")]

    def load(ctx: fw.Ctx) -> None:
        served = json.loads(ctx.file("renamer.json").read_text())
        ctx.conn.execute("UPDATE geo.entity SET name_ps=%s WHERE entity_id='AF0201'", (served["name_ps"],))
        ctx.conn.execute("DELETE FROM geo.entity_name WHERE dataset_id=%s", (ctx.dataset_id,))
        for name in served["also_known_as"]:
            ctx.conn.execute("INSERT INTO geo.entity_name (entity_id, name, lang, name_type, dataset_id) "
                             "VALUES ('AF0201', %s, 'en', 'alternative', %s)", (name, ctx.dataset_id))

    fw.connector("test_renamer", fetch)(load)


def test_history_names_the_load_that_changed_a_row_even_in_another_datasets_table(db, dataset):
    from naqsha.ingest.framework import run_dataset
    _register_renamer()
    ds = dataset("renamer", auto_publish=True, connector="test_renamer")

    def publish(**served) -> int:
        RENAMER.clear()
        RENAMER.update(served)
        assert run_dataset(ds, "schedule", refresh=True)["status"] == "published"
        return db.execute("SELECT current_version_id AS v FROM meta.dataset WHERE dataset_id=%s", (ds,)).fetchone()["v"]

    owner_version = db.execute("SELECT version_id FROM geo.entity WHERE entity_id='AF0201'").fetchone()["version_id"]
    earlier = len(history(db, "geo.entity", "AF0201"))
    v1 = publish(name_ps="محمود راقي", also_known_as=["Mahmud Raqi", "Mahmood Raqi"])
    v2 = publish(name_ps="محمود راقي", also_known_as=["Mahmud Raqi"])

    # The place belongs to the boundary dataset; the row that was replaced says so, and says who replaced it.
    renamed, = history(db, "geo.entity", "AF0201")[earlier:]
    assert (renamed["dataset_id"], renamed["version_id"]) == ("test.geo", owner_version)
    assert (renamed["changed_by_dataset_id"], renamed["replaced_by_version_id"]) == (ds, v1)
    # A table without a version column: the removed name is attributed to the load that removed it.
    removed, = history(db, "geo.entity_name", f"AF0201|Mahmood Raqi|en|{ds}")
    assert (removed["op"], removed["changed_by_dataset_id"], removed["replaced_by_version_id"]) == ("delete", ds, v2)


def test_a_change_outside_a_load_names_no_dataset(db):
    db.execute("UPDATE geo.entity SET name_prs='محمود راقی' WHERE entity_id='AF0201'")

    by_hand = history(db, "geo.entity", "AF0201")[-1]

    assert by_hand["changed_by_dataset_id"] is None


@pytest.mark.parametrize("table", ["meta.row_history", "meta.audit_log"])
def test_append_only_tables_cannot_be_truncated(db, table):
    with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
        db.execute(f"TRUNCATE {table}")


def test_a_changed_indicator_definition_keeps_the_earlier_one(db):
    from naqsha.ingest.framework import ensure_indicators
    wells = dict(indicator_id="test.wells", domain="test", name_en="Wells", unit="wells", unit_type="count")
    ensure_indicators(db, [wells])
    ensure_indicators(db, [wells])                        # the same definition again: nothing to record
    assert history(db, "stat.indicator", "test.wells") == []

    ensure_indicators(db, [{**wells, "unit": "working wells"}])

    earlier, = history(db, "stat.indicator", "test.wells")
    assert (earlier["op"], earlier["old_row"]["unit"]) == ("update", "wells")


def test_a_revised_dollar_figure_alone_is_recorded_too(db, dataset, tmp_path):
    from naqsha.ingest.connectors.humanitarian import load_wfp
    ds = dataset("usdprices", connector="wfp_prices")
    markets, prices = tmp_path / "wfp_markets_afg.csv", tmp_path / "wfp_food_prices_afg.csv"
    markets.write_text(MARKETS.replace("101,Kabul", "102,Kabul"))
    prices.write_text(PRICE_HEAD + "102,Wheat,KG,Retail,AFN,30,0.42,2026-09-15\n")
    with db.transaction():
        load_wfp(loader_ctx(db, ds, new_version(db, ds, "1"), [markets, prices]))

    prices.write_text(PRICE_HEAD + "102,Wheat,KG,Retail,AFN,30,0.44,2026-09-15\n")    # same afghani price
    second = loader_ctx(db, ds, new_version(db, ds, "2"), [markets, prices])
    with db.transaction():
        load_wfp(second)

    assert second.stats["prices_revised"] == 1
    now = db.execute("SELECT usdprice::float8 AS usd FROM stat.price WHERE market_id='wfp:102'").fetchone()
    earlier, = history(db, "stat.price", "wfp:102|%")
    assert (now["usd"], float(earlier["old_row"]["usdprice"])) == (0.44, 0.42)


# ------------------------------------------------- mineral records (USGS Open-File Report 2007-1214)

def _mineral_files(folder, non_fuel: list[dict], energy: list[dict], known: list[dict], fields: list[dict]):
    """Write the four shapefiles the loader reads, with the source's column names. Returns their paths."""
    import geopandas as gpd
    from shapely.geometry import Point, box

    from naqsha.ingest.connectors.minerals import MINERAL_SETS

    def point(r: dict) -> dict:
        base = dict(UNID=0, NAME=None, PROVINCE="Test", DEP_TYPE=None, DEP_SUBTYP=None, MAJOR_COM=None, MINOR_COM=None,
                    DEP_SIZE=None, ORE_AGE="_", HOST_LITH="Not data", SIZE=None, REFERENCE="[1]", RESOURCE=None)
        return {**base, **{k: v for k, v in r.items() if k not in ("lon", "lat")}, "geometry": Point(r["lon"], r["lat"])}

    def area(r: dict) -> dict:
        return dict(UN_ID=r["id"], PROVINCE="Test", DEPOSITE_N=r["name"], DEPOSIT_SI=r.get("size"), DEPOSIT_TY="pegmatite",
                    MAJOR=r.get("major", "Li"), MINOR=None, geometry=box(*r["box"]))

    paths = []
    for name, rows, make in zip(MINERAL_SETS, (non_fuel, energy, known, fields), (point, point, point, area)):
        frame = gpd.GeoDataFrame([make(r) for r in rows], crs="EPSG:4326")
        frame.to_file(folder / f"{name}.shp")
        paths += [folder / f"{name}{part}" for part in (".shp", ".shx", ".dbf", ".prj")]
    return paths


def test_mineral_records_keep_the_class_of_their_source_and_a_resource_figure_is_only_quoted(db, dataset, tmp_path):
    from naqsha.ingest.connectors.minerals import load_minerals
    from naqsha.ingest.sensitive import sensitive, stored_tags
    ds = dataset("minerals", connector="usgs_minerals")
    copper = dict(UNID=11, NAME="Test Copper Hill", MAJOR_COM="Cu Pb", DEP_TYPE="sediment-hosted Cu", DEP_SIZE="large",
                  lon=60.5, lat=30.5)
    lithium = dict(UNID=12, NAME="Test Pegmatite", MAJOR_COM="Li Ta", DEP_TYPE="pegmatite", DEP_SIZE="occurrence", lon=60.6, lat=30.6)
    gold = dict(UNID=13, NAME="Test Gold Showing", MAJOR_COM="Au", DEP_TYPE="vein Au", DEP_SIZE=None, lon=62.0, lat=30.5)
    unknown = dict(UNID=14, NAME="Test Unknown", MAJOR_COM="Xx", DEP_TYPE="unclassified", lon=60.7, lat=30.7)
    post = dict(UNID=15, NAME="Police Checkpoint Quarry", MAJOR_COM="marble", DEP_SIZE="small", lon=60.4, lat=30.4)
    # Only the full word list reads this name as a site. A record is judged like any stored row, not like a village.
    lake = dict(UNID=16, NAME="Test Salt Lake (Khwaja Mod)", MAJOR_COM="Hal", DEP_TYPE="lacustrine halite", lon=60.3, lat=30.3)
    # About 770 m east of the district: the source's positions are read off small-scale maps, so it is on the line.
    edge = dict(UNID=17, NAME="Test Border Copper", MAJOR_COM="Cu", DEP_TYPE="vein Cu", DEP_SIZE="occurrence", lon=61.008, lat=30.5)
    coal = dict(UNID=11, NAME="Test Coal", MAJOR_COM="Hard coal", DEP_TYPE="coal", DEP_SIZE="Small deposit", lon=60.8, lat=30.8)
    figure = dict(UNID=11, NAME="Test Copper H", RESOURCE="1,200,000 tonnes ore", lon=60.5, lat=30.5)   # the name is cut short there
    field = dict(id=7, name="Test Field", size="small", box=(60.55, 30.55, 60.65, 30.65))
    _square(db, "AF0201", 2, 60.0, 30.0, 61.0, 31.0)
    try:
        ctx = loader_ctx(db, ds, new_version(db, ds, "a"),
                         _mineral_files(tmp_path, [copper, lithium, gold, unknown, post, lake, edge], [coal], [figure], [field]))
        with db.transaction():
            load_minerals(ctx)
        rows = {r["name"]: r for r in db.execute(
            "SELECT feature_id, name, layer, subtype, attrs, adm1_id, verification_status, observed_on::text seen, is_current "
            "FROM geo.feature WHERE dataset_id=%s", (ds,))}
        areas = db.execute("SELECT label, layer, attrs, ST_GeometryType(geom) kind, is_current FROM geo.area WHERE dataset_id=%s",
                           (ds,)).fetchall()

        # The same file without the lithium record: it is retired, the others are untouched.
        (tmp_path / "second").mkdir()
        again = loader_ctx(db, ds, new_version(db, ds, "b"),
                           _mineral_files(tmp_path / "second", [copper, gold], [coal], [figure], [field]))
        with db.transaction():
            load_minerals(again)
        current = {r["name"] for r in db.execute("SELECT name FROM geo.feature WHERE dataset_id=%s AND is_current", (ds,))}
        stored = db.execute("SELECT name, name_local, names, attrs, layer FROM geo.feature WHERE dataset_id=%s", (ds,)).fetchall()
        field_current = [r["is_current"] for r in db.execute("SELECT is_current FROM geo.area WHERE dataset_id=%s", (ds,))]
        field_history = history(db, "geo.area", f"{ds}:%")
    finally:
        db.execute("DELETE FROM geo.boundary WHERE entity_id='AF0201' AND level=2 AND dataset_id='test.geo'")

    assert set(rows) == {"Test Copper Hill", "Test Pegmatite", "Test Gold Showing", "Test Coal",
                         "Test Border Copper"}                                        # no unknown commodity, no site
    assert [r["name"] for r in stored if sensitive(stored_tags(r), r["layer"])] == []
    c = rows["Test Copper Hill"]
    assert (c["layer"], c["subtype"], c["verification_status"], c["seen"], c["adm1_id"]) == ("mineral", "copper", "verified", "2007-01-01", "AF02")
    assert c["attrs"]["status"] == "deposit_large" and c["attrs"]["size_class_source"] == "large"
    assert c["attrs"]["commodities"] == "copper, lead" and c["attrs"]["quoted_resource"] == "1,200,000 tonnes ore"
    assert "ore_age" not in c["attrs"] and "host_rock" not in c["attrs"]              # '_' and 'Not data' are empty cells
    assert rows["Test Pegmatite"]["subtype"] == "rare_metals" and rows["Test Pegmatite"]["attrs"]["status"] == "occurrence"
    assert rows["Test Gold Showing"]["attrs"]["status"] == "not_stated" and rows["Test Gold Showing"]["adm1_id"] is None
    # 770 m outside is on the line and takes the nearest district; 96 km outside (the gold showing) is outside.
    assert rows["Test Border Copper"]["adm1_id"] == "AF02" and ctx.stats["mineral_placed_on_the_line"] == 1
    # Coal shares id 11 with the copper record: the two tables number their rows separately.
    assert rows["Test Coal"]["feature_id"].endswith(":en:11") and c["feature_id"].endswith(":nf:11")
    assert rows["Test Coal"]["subtype"] == "coal" and "quoted_resource" not in rows["Test Coal"]["attrs"]
    assert not any("reserve" in json.dumps(r["attrs"]).lower() for r in rows.values())
    assert [(a["label"], a["layer"], a["kind"], a["is_current"]) for a in areas] == [("Test Field", "pegmatite", "ST_MultiPolygon", True)]
    assert ctx.stats["ungrouped"] == 1 and ctx.stats["excluded_sensitive"] == 2 and ctx.stats["mineral_points"] == 5
    assert [f["payload"]["check"] for f in ctx.findings] == ["ungrouped_commodity"]
    assert current == {"Test Copper Hill", "Test Gold Showing", "Test Coal"}
    # The field came back unchanged: it stays current and the row history records nothing for it.
    assert field_current == [True] and field_history == []


def test_mountain_passes_are_stored_with_readable_names(db, dataset, tmp_path):
    import geopandas as gpd
    from shapely.geometry import Point

    from naqsha.ingest.connectors.minerals import load_passes
    ds = dataset("passes", connector="usgs_passes")
    gpd.GeoDataFrame([dict(KARIA="Mazari, Kowtal-e", JPAGE="NH41-11", RPAGE="Bk.2 Pg.85", geometry=Point(64.15, 29.45)),
                      dict(KARIA="Mazari, Kowtal-e", JPAGE="NH41-12", RPAGE="Bk.2 Pg.86", geometry=Point(64.5, 29.6)),
                      dict(KARIA=None, JPAGE="NH41-12", RPAGE=None, geometry=Point(64.6, 29.6))], crs="EPSG:4326"
                     ).to_file(tmp_path / "passes.shp")
    ctx = loader_ctx(db, ds, new_version(db, ds, "c"), [tmp_path / f"passes{part}" for part in (".shp", ".shx", ".dbf", ".prj")])
    with db.transaction():
        load_passes(ctx)
    rows = db.execute("SELECT feature_id, layer, subtype, name, attrs FROM geo.feature WHERE dataset_id=%s ORDER BY feature_id",
                      (ds,)).fetchall()
    assert [(r["layer"], r["subtype"], r["name"]) for r in rows] == [("terrain", "pass", "Kowtal-e Mazari")] * 2
    assert len({r["feature_id"] for r in rows}) == 2 and rows[0]["attrs"]["name_source"] == "Mazari, Kowtal-e"



def test_gazetteer_landforms_are_provisional_points_and_a_name_of_a_security_site_is_left_out(db, dataset, tmp_path):
    from naqsha.ingest.connectors.terrain import LOCAL_NAME_SOURCE, load_geonames
    ds = dataset("geonames", connector="geonames_terrain")
    rec = dict(ascii=None, local=None, lat=30.5, lon=60.5, elevation=None, dem=None, modified="2024-05-01")
    f = tmp_path / "landforms_af.json"
    f.write_text(json.dumps(dict(as_of="2025-01-02", unreadable_lines=0, records=[
        {**rec, "id": 1, "code": "T.PK", "name": "Test Peak", "elevation": 5048, "dem": 4950},
        {**rec, "id": 5, "code": "T.PLN", "name": "Pasāw Das̲h̲tah", "ascii": "Pasaw Dashtah"},
        {**rec, "id": 2, "code": "H.LK", "name": "Test Lake", "local": "بند امیر"},
        {**rec, "id": 3, "code": "T.HLL", "name": "Military Hill"},
        {**rec, "id": 4, "code": "T.VAL", "name": "Test Valley", "lon": 75.5}])), encoding="utf-8")   # far outside
    _square(db, "AF0201", 2, 60.0, 30.0, 61.0, 31.0)
    try:
        with db.transaction():
            ctx = loader_ctx(db, ds, new_version(db, ds, "e"), [f])
            load_geonames(ctx)
        rows = {r["name"]: r for r in db.execute(
            """SELECT name, name_local, layer, subtype, attrs, verification_status, observed_on::text AS seen_on, adm1_id
               FROM geo.feature WHERE dataset_id=%s AND is_current""", (ds,))}
    finally:
        db.execute("DELETE FROM geo.boundary WHERE entity_id='AF0201' AND level=2 AND dataset_id='test.geo'")
    assert set(rows) == {"Test Peak", "Test Lake", "Test Valley", "Pasaw Dashtah"}
    assert rows["Pasaw Dashtah"]["attrs"]["romanised_name"] == "Pasāw Das̲h̲tah" and "romanised_name" not in rows["Test Peak"]["attrs"]
    peak, lake = rows["Test Peak"], rows["Test Lake"]
    assert (peak["layer"], peak["subtype"], lake["layer"], lake["subtype"]) == ("landform", "peak", "waterbody", "lake")
    assert peak["attrs"]["elevation_m"] == 5048 and peak["attrs"]["dem_m"] == 4950 and "local_name_source" not in peak["attrs"]
    assert lake["name_local"] == "بند امیر" and lake["attrs"]["local_name_source"] == LOCAL_NAME_SOURCE
    assert "elevation_m" not in lake["attrs"]
    assert {r["verification_status"] for r in rows.values()} == {"provisional"} and peak["seen_on"] == "2025-01-02"
    assert peak["adm1_id"] == "AF02" and rows["Test Valley"]["adm1_id"] is None
    assert ctx.stats["landform_excluded_sensitive"] == 1 and ctx.stats["waterbody_excluded_sensitive"] == 0
    assert "test.geonames:3" in ctx.never_public



def _png(path, rgb: tuple[int, int, int]) -> None:
    """A 256 px RGB PNG of one colour, written without an imaging library."""
    import struct
    import zlib

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    rows = b"".join(b"\x00" + bytes(rgb) * 256 for _ in range(256))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 256, 256, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def test_a_districts_elevation_is_the_mean_of_its_cells_and_a_province_is_taken_over_the_same_cells(db, dataset, tmp_path):
    import math

    from naqsha.ingest.connectors import elevation as el
    ds = dataset("elevation", connector="terrain_elevation")
    x, y = el.tile_of(69.0, 34.5)
    n = 2 ** el.ZOOM
    west_edge, split = x / n * 360 - 180, (x + 1) / n * 360 - 180
    south = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + 1) / n))))
    west, east = tmp_path / f"terrarium_8_{x}_{y}.png", tmp_path / f"terrarium_8_{x + 1}_{y}.png"
    _png(west, (131, 232, 0))                     # 1,000 m
    _png(east, (135, 208, 0))                     # 2,000 m
    _square(db, "AF0101", 2, west_edge + 0.2, south + 0.2, west_edge + 0.6, south + 0.6)    # all in the west tile
    _square(db, "AF0201", 2, split - 0.3, south + 0.2, split + 0.3, south + 0.6)            # half in each
    try:
        with db.transaction():
            ctx = loader_ctx(db, ds, new_version(db, ds, "d"), [west, east])
            el.load_elevation(ctx)
    finally:
        db.execute("DELETE FROM geo.boundary WHERE entity_id IN ('AF0101', 'AF0201') AND level=2 AND dataset_id='test.geo'")
    got = {o["entity_id"]: o for o in ctx._obs}
    assert set(got) == {"AF0101", "AF0201", "AF01", "AF02", "AF"}
    assert got["AF0101"]["value"] == 1000 and got["AF01"]["value"] == 1000
    assert abs(got["AF0201"]["value"] - 1500) < 15 and got["AF02"]["value"] == got["AF0201"]["value"]
    assert 1250 < got["AF"]["value"] < 1350       # the larger district has more cells: not the mean of two means
    assert got["AF0201"]["notes"].startswith("Cells of about 500 m range from 1,000 m to 2,000 m")
    assert {o["estimate_type"] for o in ctx._obs} == {"modeled"} and {o["period_label"] for o in ctx._obs} == {"2000"}
    assert ctx.stats["tiles"] == 2 and ctx.stats["mosaic_cells_out_of_range"] == 0


# ------------------------------------------------- GSIA yearbook tables

def _workbook(path, sheets: dict[str, list[list]]):
    import openpyxl
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    wb.save(path)
    return path


def test_crop_tables_keep_blank_cells_blank_and_national_rows_national(db, dataset, tmp_path):
    """The agriculture yearbook: a province table with a blank cell, a table by region, and a national table by year."""
    from naqsha.ingest.connectors.yearbooks import PULSES, SeriesSpec, TableSpec, _pairs, _years, load_tables
    ds = dataset("crops", connector="gsia_agriculture")
    book = _workbook(tmp_path / "crops.xlsx", {
        "Pulses": [["Area and amount of major pulses"], ["No", "Province", "mung", None, "peas", None, "beans"], [],
                   [None, "Total", 30, 12, 9, 6, 50, 20],
                   [1, "Kabul", 10, 4, None, 0, 20, 8],            # no figure for peas in Kabul
                   [2, "Kapisa", 20, 8, 9, 6, 30, 12],
                   ["Source: Ministry"], [None, "Kabul", 999, 999, 999, 999, 999, 999]],
        "Cotton": [["Cotton by region and year"], ["No", "Region", "2025-26", "2024-25"], [],
                   [None, "Total (1+2)", 30, 25], [1, "Kabul Region", 30, 25], ["1-1", "Kabul", 10, 9],
                   ["1-2", "Kapisa", 20, 16], ["Source: Ministry"]],
        "By year": [["Production by year"], ["No", "Indicator", "2025-26", "2024-25", "2023-24"],
                    [1, "Pulses", None, None, None], ["1-1", "Beans", 50, 44, 40], ["1-2", "Pease", 9, 8, 7],
                    ["1-3", "Mung bean", 31, 28, 25],              # the province table's total says 30
                    ["2-1", "Potatoes", 70, 60, 50], ["Source: Ministry"], ["9", "Beans", 1, 1, 1]],
    })
    specs = (TableSpec("Pulses", 3, (1,), _pairs("agri.pulses_prod", "agri.pulses_area", 2, PULSES), provinces=2),
             TableSpec("Cotton", 3, (1,), tuple(_years("agri.cotton_prod", 2, ("2025-26", "2024-25"))), provinces=2,
                       skip=r"\bregion$"))
    series = (SeriesSpec("By year", 2, 1, ((2, "2025-26"), (3, "2024-25"), (4, "2023-24")), (
        ("Beans", "agri.pulses_prod", "beans"), ("Pease", "agri.pulses_prod", "peas"),
        ("Mung bean", "agri.pulses_prod", "mung_beans"), ("Potatoes", "agri.veg_prod", "potato"),
        ("Wheat", "agri.wheat_prod", "total")), "National table by year."),)
    ctx = loader_ctx(db, ds, new_version(db, ds, "e"), [book])

    load_tables(ctx, specs, series)

    got = {(o["indicator_id"], o["entity_id"], o["disagg"], o["period_label"]): o for o in ctx._obs}
    value = {k: float(o["value"]) for k, o in got.items()}
    # A blank cell is no value. The sum beside it says what it leaves out, as the table's own total does.
    assert ("agri.pulses_prod", "AF01", "peas", "2025-26") not in value
    assert value[("agri.pulses_area", "AF01", "peas", "2025-26")] == 0          # a zero the source wrote is a value
    assert value[("agri.pulses_prod", "AF01", "total", "2025-26")] == 30
    assert got[("agri.pulses_prod", "AF01", "total", "2025-26")]["notes"].endswith("The table has no figure for peas here.")
    assert value[("agri.pulses_prod", "AF02", "total", "2025-26")] == 59
    assert "no figure" not in got[("agri.pulses_prod", "AF02", "total", "2025-26")]["notes"]
    assert value[("agri.pulses_prod", "AF", "total", "2025-26")] == 89 and value[("agri.pulses_area", "AF", "total", "2025-26")] == 38
    # Rows after the source line are another block of the sheet and are not read.
    assert value[("agri.pulses_prod", "AF01", "mung_beans", "2025-26")] == 10
    # A region subtotal is not a province, and both years of the table are read.
    assert "unmatched" not in ctx.stats
    assert [value[("agri.cotton_prod", e, "total", y)] for e in ("AF", "AF01", "AF02") for y in ("2025-26", "2024-25")] == [
        30, 25, 10, 9, 20, 16]
    # The national table adds earlier years for Afghanistan only, and never a province figure.
    assert value[("agri.pulses_prod", "AF", "beans", "2024-25")] == 44 and value[("agri.pulses_prod", "AF", "peas", "2023-24")] == 7
    assert value[("agri.pulses_prod", "AF", "total", "2024-25")] == 80          # all three items are in the national table
    assert not [k for k in value if k[3] != "2025-26" and k[1] != "AF" and k[0] != "agri.cotton_prod"]
    assert got[("agri.pulses_prod", "AF", "beans", "2024-25")]["notes"] == "National table by year."
    # Where both tables have the year, the province table's total stays and the difference goes to a reviewer.
    assert value[("agri.pulses_prod", "AF", "mung_beans", "2025-26")] == 30
    # One crop of a group is not the group: potatoes alone give no vegetable total.
    assert value[("agri.veg_prod", "AF", "potato", "2023-24")] == 50
    assert not [k for k in value if k[0] == "agri.veg_prod" and k[2] == "total"] and ctx.stats["group_totals_not_listed"] == 3
    checks = sorted((f["payload"]["check"], f["title"]) for f in ctx.findings)
    assert [c for c, _ in checks] == ["series_rows", "tables_disagree"]
    assert "wheat" in checks[0][1] and "31" in checks[1][1] and "30" in checks[1][1]


def test_industry_tables_are_national_follow_their_own_header_and_keep_a_dash_as_no_figure(db, dataset, tmp_path):
    """The industry yearbook: mining by mineral (a value row, then a quantity row in its own unit) and private
    industry by ISIC division. The years and columns come from the header, so another edition loads as it is."""
    from naqsha.ingest.connectors.industry import (COAL_NOTE, COAL_ONE_ROW_NOTE, MINING_SHEET, NUMBER_SHEET,
                                                   REPORTING_NOTE, VALUE_SHEET, load_industry)
    ds = dataset("industry", connector="gsia_industry")
    dash = "ـ"
    book = _workbook(tmp_path / "industry.xlsx", {
        MINING_SHEET: [["Tabal 9-5: Quantity and Value of Mining by Year"],
                       ["ISIC Code1", "2026-27", "2025-26", "Unit", "Indicator", "No"],
                       [None, 950, 400, "Milion AFN", "Total"],
                       ["051", 300, 100, "Milion AFN", "Coal", "1"], [None, 30, 10, "Thousand Tons"],
                       ["062", 200, 150, "Milion AFN", "Natural Gas", "2"], [None, 20, 15, "Million M3"],
                       ["051", 400, dash, "Milion AFN", "Coal(*)", "3"], [None, 40, dash, "Thousand Tons"],
                       ["089", 50, 50, "Milion AFN", "Salt", "4"], [None, 5, 5, "Kg"],          # not the unit of the indicator
                       ["072", 50, 100, "Milion AFN", "Uranium", "5"], [None, 1, 1, "Ton"],     # a row nobody mapped
                       ["Source:Ministry of Mines and Petroleum"], ["081", 9, 9, "Milion AFN", "Limestone", "9"]],
        VALUE_SHEET: [["Table 9-6: Production Value of Private Industries by ISIC and Year (Million AFN)"],
                      ["ISIC Code1", "2025-26", "2026-27", "Indicator", "No"],
                      [None, 30, 61.5, "Total Production Value"],
                      [10, 10, 20.5, "Food", 1], [35, dash, 1, "Electricity, gas, steam and air conditioning supply", 2],
                      [24, 20, 40, "Basic Metals ", 3], [99, 7, 7, "Space craft", 4],
                      ["Source:  private companies "]],
        NUMBER_SHEET: [["Table 9-7: Number of private industries by type of activity"],
                       [None, "2025-26", "2026-27", "Indicator", "No"], ["ISIC Code1", "Number", "Number"],
                       [None, 9, 11, "Total"], [10, 4, 5, "Food", 1], [24, 5, 6, "Basic Metals ", 2],
                       ["Source: private companies"]],
    })
    ctx = loader_ctx(db, ds, new_version(db, ds, "8"), [book])

    load_industry(ctx)

    got = {(o["indicator_id"], o["disagg"], o["period_label"]): o for o in ctx._obs}
    value = {k: float(o["value"]) for k, o in got.items()}
    # Every figure is the country's. No province gets a share of a national table.
    assert {o["entity_id"] for o in ctx._obs} == {"AF"} and {o["boundary_basis"] for o in ctx._obs} == {"National"}
    # The value of each mineral is a part of the table's own total, under the year its column is headed with.
    assert value[("mining.value", "total", "2026-27")] == 950 and value[("mining.value", "total", "2025-26")] == 400
    assert value[("mining.value", "coal", "2026-27")] == 300 and value[("mining.value", "natural_gas", "2025-26")] == 150
    # A dash is no figure: nothing is stored for it, not a zero.
    assert ("mining.value", "coal_north_companies", "2025-26") not in value
    assert not [v for k, v in value.items() if k[0].startswith("mining.") and v == 0]
    # The quantity of a mineral is its own indicator, in the table's unit.
    assert value[("mining.natural_gas", "total", "2026-27")] == 20
    # Coal stands in two rows. Both are kept, and their sum says what it is.
    assert value[("mining.coal", "coal", "2026-27")] == 30 and value[("mining.coal", "coal_north_companies", "2026-27")] == 40
    assert value[("mining.coal", "total", "2026-27")] == 70 and got[("mining.coal", "total", "2026-27")]["notes"] == COAL_NOTE
    assert value[("mining.coal", "total", "2025-26")] == 10
    assert got[("mining.coal", "total", "2025-26")]["notes"] == COAL_ONE_ROW_NOTE
    # A quantity in another unit than the indicator's is not stored; the value beside it is.
    assert value[("mining.value", "salt", "2026-27")] == 50 and not [k for k in value if k[0] == "mining.salt"]
    # A row the loader does not know is not stored under a guessed name, and a row after the source line is not read.
    assert not [k for k in value if "uranium" in k[1] or k[1] == "limestone" or k[0] == "mining.limestone"]

    # Private industry: parts by division, the table's total, and the table's own caution on every figure.
    assert value[("industry.private_value", "food", "2026-27")] == 20.5
    assert value[("industry.private_value", "total", "2026-27")] == 61.5
    assert ("industry.private_value", "electricity_gas_steam_supply", "2025-26") not in value
    assert value[("industry.private_value", "electricity_gas_steam_supply", "2026-27")] == 1
    assert value[("industry.private_companies", "basic_metals", "2025-26")] == 5
    assert value[("industry.private_companies", "total", "2026-27")] == 11
    assert {o["notes"] for o in ctx._obs if o["indicator_id"].startswith("industry.")} == {REPORTING_NOTE}

    checks = sorted((f["payload"]["check"], f["payload"].get("sheet"), f["title"]) for f in ctx.findings)
    assert [(c, s) for c, s, _ in checks] == [
        # The hand-made tables are short: the rows a real table has and these lack are named, once per table.
        ("series_rows", NUMBER_SHEET.strip()), ("series_rows", MINING_SHEET.strip()), ("series_rows", VALUE_SHEET.strip()),
        # 2025-26: the mining rows add up to 300 where the total says 400 (the unknown row is not counted).
        ("total_mismatch", MINING_SHEET.strip()),
        ("unit", MINING_SHEET.strip()),
        ("unknown_row", MINING_SHEET.strip()), ("unknown_row", VALUE_SHEET.strip())]
    assert "400" in checks[3][2] and "'kg'" in checks[4][2] and "Uranium" in checks[5][2] and "99" in checks[6][2]


def test_an_industry_table_without_its_year_header_is_reported_and_nothing_is_stored(db, dataset):
    from naqsha.ingest.connectors.industry import MINING_SHEET, VALUE_SHEET, load_by_division, load_mining
    ds = dataset("industry_header", connector="gsia_industry")
    ctx = loader_ctx(db, ds, new_version(db, ds, "9"), [])

    load_mining(ctx, [("Quantity and Value of Mining",), ("Code", "Last year", "This year", "Unit", "Indicator"),
                      (None, 5, 6, "Milion AFN", "Total")])
    load_by_division(ctx, [("Production value",), ("2025-26", "Indicator"), (10, "Food")], VALUE_SHEET, "industry.private_value")

    assert ctx._obs == []
    assert [(f["severity"], f["payload"]["check"], f["payload"]["sheet"]) for f in ctx.findings] == [
        ("error", "header", MINING_SHEET.strip()), ("error", "header", VALUE_SHEET.strip())]


def test_crops_with_no_province_table_and_the_cereal_balance_are_stored_for_the_country(db, dataset, tmp_path):
    """Sugar crops and oil seeds stand only in the national tables. The cereal balance has a column per cereal."""
    from naqsha.ingest.connectors.yearbooks import (BALANCE_NOTE, BALANCE_SHEET, OIL_SEEDS, SeriesSpec, load_balance,
                                                    load_tables)
    from naqsha.ingest.sheets import load_rows
    ds = dataset("national_crops", connector="gsia_agriculture")
    book = _workbook(tmp_path / "national.xlsx", {
        "By year": [["Production by year (Ton)"], ["No", "Indicator", "2025-26", "2024-25"],
                    ["5", "Oil seed"], ["5-1", "Sesame seed ", 14, 15], ["5-2", "Common flax ", 35, 47],
                    ["5-3", "Mustard", 2, None],                    # no mustard figure in the earlier year
                    ["6-3", "Walnut", 38, 32], ["Source: Ministry"]],
        BALANCE_SHEET: [[" Cereal Balance Sheet - 2025-26 Thousand Ton"],
                        ["NO", "Indicator", "   Wheat  ", " Rice ", "  Maize ", "  \u200cBarley   ", "   Total  "],
                        ["1", "Total requirement", 6871, 719, 408, 184, 8182],
                        ["2", "Domestic Product", 4540, 447, 399, 158, 5544],
                        ["3", "Import  requirements", 2331, 272, 9, 26, 2638],
                        ["4", "Commercial import", 3256, 338, 265, 2, 3862],
                        ["5", "World Food Program (WFP)"],
                        ["6", "Deficit /Surplus", 925, 66, 256, -24, 1224],
                        ["Source: Ministry"], [None, "Commercial import", 1, 1, 1, 1, 1]],
    })
    series = (SeriesSpec("By year", 2, 1, ((2, "2025-26"), (3, "2024-25")), (
        ("Sesame seed", "agri.oilseed_prod", "sesame"), ("Common flax", "agri.oilseed_prod", "flax"),
        ("Mustard", "agri.oilseed_prod", "mustard"), ("Walnut", "agri.walnut_prod", "total")), "No province table.", "National"),)
    ctx = loader_ctx(db, ds, new_version(db, ds, "7"), [book])

    load_tables(ctx, (), series)
    load_balance(ctx, load_rows(book, BALANCE_SHEET))

    got = {(o["indicator_id"], o["disagg"], o["period_label"]): o for o in ctx._obs}
    value = {k: float(o["value"]) for k, o in got.items()}
    assert {o["entity_id"] for o in ctx._obs} == {"AF"} and {o["boundary_basis"] for o in ctx._obs} == {"National"}
    assert value[("agri.walnut_prod", "total", "2024-25")] == 32
    # The group is the sum of the three seeds the table lists. A year that lacks one of them gets no total.
    assert set(OIL_SEEDS) == {"sesame", "flax", "mustard"}
    assert value[("agri.oilseed_prod", "total", "2025-26")] == 51
    assert got[("agri.oilseed_prod", "total", "2025-26")]["notes"].startswith("Sum of sesame, flax and mustard")
    assert ("agri.oilseed_prod", "total", "2024-25") not in value and value[("agri.oilseed_prod", "flax", "2024-25")] == 47
    # The balance: a figure per cereal and the table's own total, under the year of the title. A deficit stays negative.
    assert value[("agri.cereal_requirement", "wheat", "2025-26")] == 6871 and value[("agri.cereal_requirement", "total", "2025-26")] == 8182
    assert value[("agri.cereal_import_need", "maize", "2025-26")] == 9
    assert value[("agri.cereal_commercial_import", "total", "2025-26")] == 3862       # not the row after the source line
    assert value[("agri.cereal_balance", "barley", "2025-26")] == -24 and value[("agri.cereal_balance", "total", "2025-26")] == 1224
    assert got[("agri.cereal_balance", "total", "2025-26")]["notes"] == BALANCE_NOTE
    # Domestic production is not read a second time, and the empty food-aid row gives nothing.
    assert sorted({k[0] for k in value if k[0].startswith("agri.cereal_")}) == [
        "agri.cereal_balance", "agri.cereal_commercial_import", "agri.cereal_import_need", "agri.cereal_requirement"]
    assert ctx.findings == []


def test_yields_are_stored_as_given_and_one_that_is_not_production_by_area_goes_to_a_reviewer(db, dataset, tmp_path):
    """The yield table is national. A yield that disagrees with the same yearbook's production and area stays as printed."""
    from naqsha.ingest.connectors.yearbooks import (AGRICULTURE_SERIES, GROUP_SUMS, YIELDS, SeriesSpec, _check_yields,
                                                    load_tables)
    from naqsha.stats.indicators import INDICATORS, YIELD_CROPS
    ds = dataset("national_yields", connector="gsia_agriculture")
    head = ["No", "Indicator", "2025-26", "2024-25"]
    treated = [["No", "Type of Animal ", "Measurment", "2025-26", "2024-25", "2023-24"],
               [1, "Cattle& buffaloes", "heads", 2720481, 1856452, 2485649], [2, "Goat", "heads", 2936437, 2011157, 3058151],
               [3, "Sheep ", "heads", 8363401, 5724066, 7271652], [4, "Horse", "heads", 1820, 1515, 1570],
               [5, "Camel", "Number", 730, 470, 355], [6, "Donkey & mule", "heads", 1900, 1358, 1494],
               [7, "Dog  & cat ", "Collar", 94230, 63426, None],               # no figure for one kind in one year
               [8, "Domestic birds", " Birds", 8376684, 5812010, 7748060], ["Source : Ministry"]]
    book = _workbook(tmp_path / "yields.xlsx", {
        "Prod": [["Production"], head, ["1-1", "Wheat", 2403, 2280], ["2-2", "Pease", 515, 1048], ["Source: Ministry"]],
        "Area": [["Area"], head, ["1-1", "Wheat", 1000, 1000], ["2-2", "Pease", 1000, 1000], ["Source: Ministry"]],
        " Crops yield": [["Yield (Kg)"], head, [1, "Cereals"], ["1-1", "Wheat", 2403, 2280], ["2", "Pulses"],
                         ["2-2", "Pease", 444, 1048], [" Source : Ministry"]],
        " Treatment and Immunization ": [["Treatment and Immunization by Type"], *treated],
    })
    years = ((2, "2025-26"), (3, "2024-25"))
    treatment, = (s for s in AGRICULTURE_SERIES if s.sheet == " Treatment and Immunization ")
    series = (
        SeriesSpec("Prod", 2, 1, years, (("Wheat", "agri.wheat_prod", "total"), ("Pease", "agri.pulses_prod", "peas"))),
        SeriesSpec("Area", 2, 1, years, (("Wheat", "agri.wheat_area", "total"), ("Pease", "agri.pulses_area", "peas"))),
        SeriesSpec(" Crops yield", 2, 1, years, (("Wheat", "agri.wheat_yield", "total"), ("Pease", "agri.peas_yield", "total")),
                   "No province table.", "National"),
        treatment)
    ctx = loader_ctx(db, ds, new_version(db, ds, "8"), [book])

    load_tables(ctx, (), series)
    _check_yields(ctx)

    value = {(o["indicator_id"], o["disagg"], o["period_label"]): float(o["value"]) for o in ctx._obs}
    assert value[("agri.wheat_yield", "total", "2025-26")] == 2403
    assert value[("agri.peas_yield", "total", "2025-26")] == 444                 # as printed, not 515
    flagged = [f for f in ctx.findings if f["payload"].get("check") == "yield_not_production_by_area"]
    assert [(f["payload"]["indicator_id"], f["payload"]["period"], f["payload"]["production_by_area"]) for f in flagged] == [
        ("agri.peas_yield", "2025-26", 515)]
    # Animals treated: one figure per kind. The kinds are counted in different units (heads, collars, birds) and the
    # table gives no total, so none is made; an empty cell is no figure, not a zero.
    assert value[("agri.animals_treated", "sheep", "2025-26")] == 8363401
    assert {d for (i, d, _) in value if i == "agri.animals_treated"} == {
        "cattle_buffaloes", "goats", "sheep", "horses", "camels", "donkeys_mules", "dogs_cats", "domestic_birds"}
    assert "agri.animals_treated" not in GROUP_SUMS
    assert ("agri.animals_treated", "dogs_cats", "2023-24") not in value
    assert {o["boundary_basis"] for o in ctx._obs if o["indicator_id"] == "agri.animals_treated"} == {"National"}
    # Every crop of the table has its indicator, and no yield has a breakdown to add up.
    assert {key for _, key, _, _ in YIELDS} == {key for key, *_ in YIELD_CROPS}
    ids = {i["indicator_id"] for i in INDICATORS}
    assert all(f"agri.{key}_yield" in ids for key, *_ in YIELD_CROPS)
    assert {d for (i, d, _) in value if i.endswith("_yield")} == {"total"}


def test_a_cereal_balance_without_its_year_or_columns_is_reported(db, dataset):
    from naqsha.ingest.connectors.yearbooks import load_balance
    ds = dataset("balance_header", connector="gsia_agriculture")
    ctx = loader_ctx(db, ds, new_version(db, ds, "6"), [])

    load_balance(ctx, [("Cereal Balance Sheet",), ("NO", "Indicator", "Wheat", "Rice", "Total"), ("1", "Total requirement", 1, 2, 3)])
    load_balance(ctx, [("Cereal Balance Sheet - 2025-26",), ("NO", "Indicator", "Wheat", "Rice", "Maize", "Barley", "Total"),
                       ("3", "Import requirements", 1, 2, 3, 4, 10), ("Source: Ministry",)])

    assert [(f["severity"], f["payload"]["check"]) for f in ctx.findings] == [("error", "header"), ("warning", "series_rows")]
    assert {(o["indicator_id"], o["disagg"], float(o["value"])) for o in ctx._obs} == {
        ("agri.cereal_import_need", c, v) for c, v in (("wheat", 1), ("rice", 2), ("maize", 3), ("barley", 4), ("total", 10))}


def test_post_office_telephone_and_ngo_tables_read_their_own_columns(db, dataset, tmp_path):
    """The two yearbooks put the province name after the figures. A variant spelling and a repeated header are handled."""
    from dataclasses import replace
    from naqsha.ingest.connectors.yearbooks import COMMUNICATION, NGOS, load_tables
    from naqsha.ingest.framework import PROVINCE_ALIASES
    ds = dataset("comm_ngos", connector="gsia_ngos")
    pad = [None] * 3
    book = _workbook(tmp_path / "comm.xlsx", {
        "Number of Post Offices": [[], [], ["Table 10-9"], [1403, 1404, "Province", "number"], ["2024-2025", "2025-2026"],
                                   [57, 56, "Total"], [49, 48, "Kabul", 1], [8, 8, "Kapisa", 3], ["Source: Ministry"]],
        " Number of Fixed  Telephones": [[], [], ["Table 10-13"], ["2023-2024", None, None, "2024-2025"],
                                         ["DIGF", "CDMA", "Total"] * 3 + ["Province", "Number"],
                                         [10, 5, 15, 11, 5, 16, 12, 5, 17, "Total"], [10, 4, 14, 11, 4, 15, 12, 4, 16, "Kabul", 1],
                                         [0, 1, 1, 0, 1, 1, 0, 1, 1, "Kapisa", 2], ["Source"]],
        "NGOs by Province": [["NGOs by Province"], ["2025/26", None, None, "2024/25"], ["Total", "International", "Domistic"] * 3,
                             [9, 2, 7, 8, 2, 6, 7, 1, 6, "Total "], [6, 2, 4, 5, 2, 3, 4, 1, 3, "Kabul", 1],
                             [3, 0, 3, 3, 0, 3, 3, 0, 3, "Kapesa", 2], ["Source"]],
        "NGOs by Sector and Province": [["NGO projects (US$)"], ["Health"], ["Expenditures", "No"],
                                        [30, 3, *[0] * 12, 30, 3, *pad, "Total "], [20, 2, *[0] * 12, 20, 2, *pad, "Kabul", 1],
                                        [*[None] * 13, "Continues of Table"], [*[None] * 19, "Province"],
                                        [10, 1, *[0] * 12, 10, 1, *pad, "Kapesa", 2], ["Source"]],
    })
    ctx = loader_ctx(db, ds, new_version(db, ds, "c"), [book])

    load_tables(ctx, tuple(replace(t, provinces=2) for t in (COMMUNICATION[0], COMMUNICATION[2], *NGOS)))

    value = {(o["indicator_id"], o["entity_id"], o["disagg"], o["period_label"]): float(o["value"]) for o in ctx._obs}
    assert value[("telecom.post_offices", "AF01", "total", "2024-25")] == 49
    assert value[("telecom.post_offices", "AF02", "total", "2025-26")] == 8
    assert value[("telecom.fixed_lines", "AF01", "cdma", "2023-24")] == 4
    assert value[("telecom.fixed_lines", "AF01", "total", "2025-26")] == 16
    assert value[("org.ngos", "AF02", "domestic", "2025-26")] == 3
    assert value[("org.ngos", "AF01", "international", "2023-24")] == 1
    assert value[("org.ngo_spending", "AF02", "health", "2025-26")] == 10
    assert value[("org.ngo_projects", "AF", "total", "2025-26")] == 3
    assert "unmatched" not in ctx.stats and ctx.findings == []
    assert PROVINCE_ALIASES["khsot"] == "Khost"                                      # as the NGO tables spell it


def test_a_province_table_reports_a_total_that_its_rows_do_not_add_up_to(db, dataset, tmp_path):
    from naqsha.ingest.connectors.yearbooks import Col, TableSpec, load_tables
    ds = dataset("crops_gap", connector="gsia_agriculture")
    book = _workbook(tmp_path / "gap.xlsx", {"Maize": [["Maize"], ["No", "Province", "Production"], [],
                                                       [None, "Total", 100], [1, "Kabul", 40], [2, "Kapisa", 50],
                                                       [3, "Atlantis", 10], ["Source: Ministry"]]})
    ctx = loader_ctx(db, ds, new_version(db, ds, "f"), [book])

    load_tables(ctx, (TableSpec("Maize", 3, (1,), (Col(2, "agri.maize_prod", "2025-26"),), provinces=3),))

    assert sorted(f["payload"]["check"] for f in ctx.findings) == ["coverage", "total_mismatch"]
    assert ctx.stats["unmatched"] == ["Maize:Atlantis"]
    assert {(o["entity_id"], float(o["value"])) for o in ctx._obs} == {("AF", 100), ("AF01", 40), ("AF02", 50)}



# ------------------------------------------------------------------ trade and transit tables (stat.trade_flow)

TRADE_HEAD = ["Number", "Commodity", "HS-code", "Unit", "Quantity", "Value in $"]
PLACE_HEAD = ["Number", "Country", "Country Code", "Value in $"]
BOTH_HEAD = ["Number", "Country", "Country Code", "Commodity", "HS - Code", "Unit", "Quantity", "Value in $"]


def _trade_book(path, grape_to_india=200, other_group=300, drop_other_countries_grape=False, extra=()):
    """A small export file in the shape of GSIA's: by commodity, by country, and by both."""
    both = [["Table 13: Value and Quantity of Exports by Country and Commodity in 2025-26"], BOTH_HEAD,
            [None, "Grand Total", None, None, None, None, None, 1000],
            ["1", "India", "356", None, None, None, None, 600],
            ["1.1", None, None, "Apple", "08081000", "Kg", 10, 400],
            ["1.2", None, None, "Grape", "08061000", "Kg", 3, grape_to_india],
            ["2", "Other countries", "899", None, None, None, None, 400]]
    if not drop_other_countries_grape:
        both.append(["2.1", None, None, "Grape", "08061000", "Kg", 2, 100])
    both += [["70.2", None, None, "Other", "99999999", None, None, 300], *extra]      # the files' numbers skip and repeat
    return _workbook(path, {
        "By commodity": [["Table 11: Value and Quantity of Exports by Sector and Commodity in 2025-26"], TRADE_HEAD,
                         [None, "Grand Total", None, None, None, 1000],
                         ["I", "Farm products", None, None, None, 700], [1, "Fresh fruits", None, None, None, 700],
                         [1.1, "Apple", "08081000", "Kg", 10, 400], [2.1, "Grape", "08061000", "kg", 5, 300],
                         ["II", "Other", None, None, None, 300], [1, "Other", None, None, None, other_group],
                         [1.1, "Other", "99999999", None, None, 300]],
        "By country": [["Table 12: Value of Exports by Country in 2025-26"], PLACE_HEAD,
                       [None, "Grand Total", None, 1000], [1, "India", "356", 600], [2, "Other countries", "899", 400]],
        "By both": both,
    })


def _trade_spec(monkeypatch, dataset_id, **kw):
    from naqsha.ingest.connectors import trade
    spec = trade.Spec(kw.pop("flow", "export"), "fixture.xlsx", kw.pop("indicator", "trade.exports"),
                      kw.pop("by_commodity", "By commodity"), **{"by_place": "By country", "by_place_and_commodity": "By both", **kw})
    monkeypatch.setitem(trade.SPECS, dataset_id, spec)
    return trade


def _trade_rows(db, ds):
    return db.execute("SELECT * FROM stat.trade_flow WHERE dataset_id=%s ORDER BY source_table, kind, row_key", (ds,)).fetchall()


def test_trade_tables_are_stored_row_by_row_for_the_country_only(db, dataset, tmp_path, monkeypatch):
    """One row of a table is one stored row. The grand total is the country's indicator value, nothing more."""
    ds = dataset("trade_rows", connector="gsia_trade")
    trade = _trade_spec(monkeypatch, ds)
    ctx = loader_ctx(db, ds, new_version(db, ds, "a"), [_trade_book(tmp_path / "exports.xlsx")])

    with db.transaction():
        trade.load_trade(ctx)

    total, = ctx._obs
    assert (total["indicator_id"], total["entity_id"], total["period_label"], float(total["value"])) == ("trade.exports", "AF", "2025-26", 1000)
    assert total["boundary_basis"] == "National" and "Table 11" in total["notes"]
    rows = _trade_rows(db, ds)
    assert {r["flow"] for r in rows} == {"export"} and {str(r["period_start"]) for r in rows} == {"2025-03-21"}
    kinds = {}
    for r in rows:
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    assert kinds == {"sector": 2, "group": 2, "commodity": 3, "partner": 2, "partner_commodity": 4}
    by = {(r["kind"], r["partner"], r["commodity"]): r for r in rows}
    # A commodity carries the sector and the group it stands under, whatever number its row has.
    grape = by[("commodity", None, "Grape")]
    assert (grape["sector"], grape["commodity_group"], grape["hs_code"], grape["unit"]) == ("Farm products", "Fresh fruits", "08061000", "Kg")
    assert (float(grape["quantity"]), float(grape["value_usd"])) == (5, 300)
    # A row without a unit or a quantity keeps them empty: an empty cell is not a zero.
    other = by[("commodity", None, "Other")]
    assert other["unit"] is None and other["quantity"] is None and float(other["value_usd"]) == 300
    # The country holds for the rows under it, with the code the table gives; its subtotal row is not stored twice.
    assert by[("partner", "India", None)]["partner_code"] == "356" and float(by[("partner", "India", None)]["value_usd"]) == 600
    assert float(by[("partner_commodity", "India", "Grape")]["value_usd"]) == 200
    assert by[("partner_commodity", "Other countries", "Other")]["partner_code"] == "899"
    assert not [r for r in rows if r["kind"] == "partner" and r["source_table"] == "Table 13"]
    assert ctx.findings == []
    assert ctx.stats["trade_rows"] == 13 and ctx.stats["trade_rows_new"] == 13


def test_a_later_trade_file_changes_only_what_changed_and_keeps_what_it_replaced(db, dataset, tmp_path, monkeypatch):
    ds = dataset("trade_again", connector="gsia_trade")
    trade = _trade_spec(monkeypatch, ds)
    first = new_version(db, ds, "b")
    with db.transaction():
        trade.load_trade(loader_ctx(db, ds, first, [_trade_book(tmp_path / "one.xlsx")]))
    # The next file: India's grapes are revised, the grapes to other countries are gone, a new commodity appears.
    second = new_version(db, ds, "c")
    ctx = loader_ctx(db, ds, second, [_trade_book(tmp_path / "two.xlsx", grape_to_india=250, drop_other_countries_grape=True,
                                                 extra=[["2.9", None, None, "Saffron", "09102000", "Kg", 1, 50]])])

    with db.transaction():
        trade.load_trade(ctx)

    assert (ctx.stats["trade_rows_changed"], ctx.stats["trade_rows_dropped"], ctx.stats["trade_rows_new"], ctx.stats["trade_rows_unchanged"]) == (1, 1, 1, 11)
    rows = {(r["kind"], r["partner"], r["commodity"]): r for r in _trade_rows(db, ds)}
    assert float(rows[("partner_commodity", "India", "Grape")]["value_usd"]) == 250
    assert rows[("partner_commodity", "India", "Grape")]["version_id"] == second
    assert ("partner_commodity", "Other countries", "Grape") not in rows
    assert rows[("partner_commodity", "India", "Apple")]["version_id"] == first      # an unchanged row is not touched
    kept = history(db, "stat.trade_flow", f"{ds}|%")
    assert sorted((h["op"], h["old_row"]["partner"], h["old_row"]["commodity"], h["old_row"]["value_usd"]) for h in kept) == [
        ("delete", "Other countries", "Grape", 100.0), ("update", "India", "Grape", 200.0)]
    # The file no longer adds up, and says so: nothing is rebalanced to hide it.
    assert {(f["severity"], f["payload"]["check"], f["payload"]["what"]) for f in ctx.findings} == {
        ("warning", "total_mismatch", "India"), ("warning", "total_mismatch", "Other countries")}


def test_trade_tables_that_do_not_add_up_or_disagree_are_reported_and_stored_as_listed(db, dataset, tmp_path, monkeypatch):
    ds = dataset("trade_sums", connector="gsia_trade")
    trade = _trade_spec(monkeypatch, ds)
    book = _trade_book(tmp_path / "sums.xlsx", other_group=280,
                       extra=[["2.9", None, None, "Other", "99999999", None, None, 300]])    # the very same row again
    ctx = loader_ctx(db, ds, new_version(db, ds, "d"), [book])

    with db.transaction():
        trade.load_trade(ctx)

    found = {(f["severity"], f["payload"]["check"], f["payload"].get("what")) for f in ctx.findings}
    assert found == {("warning", "total_mismatch", "Other"),               # sector II: its one group says 280, it says 300
                     ("warning", "total_mismatch", "Other / Other"),       # the group says 280, its row 300
                     ("warning", "total_mismatch", "Other countries"),     # 100 + 300 + 300 under a country of 400
                     ("info", "repeated_row", None)}
    rows = _trade_rows(db, ds)
    assert [float(r["value_usd"]) for r in rows if r["kind"] == "group" and r["commodity_group"] == "Other"] == [280]
    twice = [r for r in rows if r["kind"] == "partner_commodity" and r["commodity"] == "Other"]
    assert len(twice) == 2 and sorted(r["row_key"].endswith("|#2") for r in twice) == [False, True]


def test_a_trade_table_without_its_year_or_a_column_stores_nothing(db, dataset, tmp_path, monkeypatch):
    ds = dataset("trade_header", connector="gsia_trade")
    trade = _trade_spec(monkeypatch, ds)
    book = _workbook(tmp_path / "header.xlsx", {
        "By commodity": [["Table 11: Value and Quantity of Exports by Sector and Commodity"], TRADE_HEAD,
                         [None, "Grand Total", None, None, None, 1000], [1, "Apple", "08081000", "Kg", 10, 1000]],
        "By country": [["Table 12: Value of Exports by Country in 2025-26"], PLACE_HEAD, [None, "Grand Total", None, 1000]],
        "By both": [["Table 13: Exports in 2025-26"], BOTH_HEAD, [None, "Grand Total", None, None, None, None, None, 1000]]})
    ctx = loader_ctx(db, ds, new_version(db, ds, "e"), [book])

    with db.transaction():
        trade.load_trade(ctx)

    assert [(f["severity"], f["payload"]["check"], f["payload"]["sheet"]) for f in ctx.findings] == [("error", "header", "By commodity")]
    assert ctx._obs == [] and _trade_rows(db, ds) == []
    # A column under another name is the same: the table is reported, and the tables that could be read are kept.
    book = _trade_book(tmp_path / "column.xlsx")
    import openpyxl
    wb = openpyxl.load_workbook(book)
    wb["By country"]["D2"] = "Value in AFN"
    wb.save(book)
    ctx = loader_ctx(db, ds, new_version(db, ds, "f"), [book])
    with db.transaction():
        trade.load_trade(ctx)
    assert [(f["severity"], f["payload"]["check"], f["payload"]["missing"]) for f in ctx.findings] == [("error", "header", ["value"])]
    assert {r["kind"] for r in _trade_rows(db, ds)} == {"sector", "group", "commodity", "partner_commodity"}


def test_transit_tables_read_which_side_is_entry_and_which_is_exit_from_their_corner_cell(db, dataset, tmp_path, monkeypatch):
    """Rows are the customs post of entry and columns the post of exit only because the corner cell says so."""
    from naqsha.ingest.connectors import trade
    ds = dataset("transit", connector="gsia_trade")
    ports = trade.Matrix("By port", "post_in", "post_out", ("outbound", "inbound"), "post_pair")
    countries = trade.Matrix("By country", "origin", "partner", ("destination", "origin"), "origin_partner")
    _trade_spec(monkeypatch, ds, flow="transit", indicator="trade.transit", by_place=None, by_place_and_commodity=None,
                matrices=(ports, countries))
    corner = "          Outbound Ports                                    Inbound Ports"
    book = _workbook(tmp_path / "transit.xlsx", {
        "By commodity": [["Table 17: Quantity of Transit by Commodity in 2025-26 (Ton)"],
                         ["Number", "Commodity", "HS - Code", "Quantity"], [None, "Grand Total", None, 100.5],
                         ["I", "Food", None, 100.5],     # a heading: in a transit table its one figure is in tonnes
                         [1, "Potato", "07019000", 90], [2, "Rice", "10063000", 10.5]],
        "By port": [["Table 18: Quantity of Transit by Commodity, Inbound and Outbound Ports in 2025-26 (Ton)"],
                    ["Number", corner, "Commodity", "HS - Code", "Hairatan", "Torkham", "Grand Total"],
                    [None, "Grand Total", None, None, 95, 5.5, 100.5],
                    ["1", "Torkham", None, None, 95, None, 95], ["1.1", None, "Potato", "07019000", 90, None, 90],
                    ["1.2", None, "Rice", "10063000", 5, None, 5],
                    ["2", "Hairatan", None, None, None, 5.5, 5.5], ["2.1", None, "Rice", "10063000", None, 5.5, 5.5]],
        "By country": [["Table 19: Quantity of Transit by Commodity and Country of Origin and Destination in 2025-26(Ton)"],
                       ["Number", "Countries", "Commodity", "HS - Code", "Uzbekistan", "Grand Total"],
                       [None, "Grand Total", None, None, 100.5, 100.5], ["1", "Pakistan", None, None, 100.5, 100.5]],
    })
    ctx = loader_ctx(db, ds, new_version(db, ds, "1"), [book])

    with db.transaction():
        trade.load_trade(ctx)

    total, = ctx._obs
    assert (total["indicator_id"], float(total["value"]), total["entity_id"]) == ("trade.transit", 100.5, "AF")
    rows = _trade_rows(db, ds)
    assert {r["unit"] for r in rows} == {"Ton"} and {r["value_usd"] for r in rows} == {None}       # tonnes only, no value
    assert [(r["kind"], r["sector"], float(r["quantity"])) for r in rows
            if r["source_table"] == "Table 17" and r["commodity"] is None] == [("sector", "Food", 100.5)]
    got = {(r["kind"], r["post_in"], r["post_out"], r["commodity"]): float(r["quantity"]) for r in rows if r["source_table"] == "Table 18"}
    assert got == {("post_out", None, "Hairatan", None): 95, ("post_out", None, "Torkham", None): 5.5,
                   ("post_in", "Torkham", None, None): 95, ("post_in", "Hairatan", None, None): 5.5,
                   ("post_pair", "Torkham", "Hairatan", None): 95, ("post_pair", "Hairatan", "Torkham", None): 5.5,
                   ("post_pair_commodity", "Torkham", "Hairatan", "Potato"): 90,
                   ("post_pair_commodity", "Torkham", "Hairatan", "Rice"): 5,
                   ("post_pair_commodity", "Hairatan", "Torkham", "Rice"): 5.5}
    # The second table's corner cell does not say which side is which, so none of its rows are stored.
    assert not [r for r in rows if r["source_table"] == "Table 19"]
    assert [(f["severity"], f["payload"]["check"], f["payload"]["sheet"]) for f in ctx.findings] == [("error", "header", "By country")]


# ------------------------------------------------------------------ funders' lists (org.project)

def _wb_list(path, as_of="2026-11-29", **changes):
    """A small list in the shape of the World Bank's. Keyword arguments replace or (with None) remove a project."""
    projects = {
        "P000001": {"id": "P000001", "project_name": "Rural Roads  Project", "status": "Active", "totalcommamt": "70,000,000",
                    "boardapprovaldate": "2024-12-12T00:00:00Z", "closingdate": "6/30/2027 12:00:00 AM",
                    "mjsector": [{"Name": "Transportation"}, {"Name": "Public Administration"}, {"Name": "Transportation"}],
                    "impagency": "Ministry of Public Works", "lendinginstr": "Investment Project Financing",
                    "url": "https://projects.worldbank.org/en/projects-operations/project-detail/P000001"},
        "P000002": {"id": "P000002", "project_name": "Water Supply", "status": "Pipeline", "totalcommamt": "25,000,000",
                    "url": "http://tracker.example/P000002"},
        "P000003": {"id": "P000003", "project_name": "Extractives", "status": "Dropped", "totalcommamt": "25,000,000"},
        "P000004": {"id": "P000004", "project_name": "Old Irrigation", "status": "Closed", "totalcommamt": "0",
                    "boardapprovaldate": "1971-06-01T00:00:00Z", "closingdate": "12/31/1978 12:00:00 AM"},
        "P000005": {"id": "P000005", "project_name": "Health", "status": "On hold", "totalcommamt": "9,000,000",
                    "closingdate": "next year"},
        "P000006": {"id": "", "project_name": "No identifier", "status": "Active", "totalcommamt": "1"},
    }
    for key, value in changes.items():
        if value is None:
            del projects[key]
        else:
            projects[key] = {**projects.get(key, {"id": key}), **value}
    path.write_text(json.dumps(dict(as_of=as_of, projects=projects)))
    return path


def _projects(db, ds):
    return {r["source_ref"]: r for r in db.execute("SELECT * FROM org.project WHERE dataset_id=%s", (ds,)).fetchall()}


def test_a_funders_records_are_stored_one_by_one_with_the_funders_own_status_and_no_place(db, dataset, tmp_path):
    """A record keeps the status its funder gives it. Only an approved record's amount is a commitment."""
    from naqsha.ingest.connectors import projects
    ds = dataset("wb_list", connector="wb_projects")
    ctx = loader_ctx(db, ds, new_version(db, ds, "a"), [_wb_list(tmp_path / "one_projects_af.json")])

    with db.transaction():
        projects.load_wb_projects(ctx)

    rows = _projects(db, ds)
    assert sorted(rows) == ["P000001", "P000002", "P000003", "P000004", "P000005"]          # the one without an identifier is left out
    road = rows["P000001"]
    assert (road["funder"], road["title"], road["status"], road["status_source"]) == ("World Bank", "Rural Roads Project", "active", "Active")
    assert (str(road["approved_on"]), str(road["closing_on"])) == ("2024-12-12", "2027-06-30")
    assert (float(road["amount_usd"]), road["amount_basis"]) == (70_000_000, "commitment")
    assert road["sectors"] == ["Transportation", "Public Administration"] and road["sector_codes"] == []
    assert (road["agency"], road["instrument"]) == ("Ministry of Public Works", "Investment Project Financing")
    assert road["url"] == "https://projects.worldbank.org/en/projects-operations/project-detail/P000001"
    # The four IATI dates and the disbursements are not this list's: they stay empty, not guessed.
    assert [road[c] for c in ("start_planned", "start_actual", "end_planned", "end_actual", "disbursed_usd", "last_disbursed_on")] == [None] * 6
    # Never approved: the amount is what was proposed. A dropped project is cancelled, in the Bank's word "Dropped".
    assert (rows["P000002"]["status"], rows["P000002"]["amount_basis"], rows["P000002"]["url"]) == ("pipeline", "proposed", None)
    assert (rows["P000003"]["status"], rows["P000003"]["status_source"], rows["P000003"]["amount_basis"]) == ("cancelled", "Dropped", "proposed")
    # A zero is "not given". A status the loader does not know is unknown, and its amount is not called anything.
    assert (rows["P000004"]["status"], rows["P000004"]["amount_usd"], rows["P000004"]["amount_basis"]) == ("closed", None, None)
    assert str(rows["P000004"]["closing_on"]) == "1978-12-31"
    assert (rows["P000005"]["status"], rows["P000005"]["status_source"], rows["P000005"]["amount_usd"], rows["P000005"]["closing_on"]) == (
        "unknown", "On hold", None, None)
    # The figure is a count of records for the country, in the month of the list, with a count per status.
    counted = {o["disagg"]: (o["indicator_id"], o["entity_id"], o["period_label"], o["value"], str(o["period_start"]), str(o["period_end"]))
               for o in ctx._obs}
    assert counted == {k: ("dev.wb_projects", "AF", "2026-11", n, "2026-11-01", "2026-11-30")
                       for k, n in {"total": 5, "active": 1, "pipeline": 1, "cancelled": 1, "closed": 1, "unknown": 1}.items()}
    assert all("2026-11-29" in o["notes"] and o["boundary_basis"] == "National" for o in ctx._obs)
    found = {(f["severity"], f["payload"]["what"].split(",")[0].split(" (")[0], tuple(f["payload"]["records"])) for f in ctx.findings}
    assert found == {("warning", "no usable identifier or name", ("P000006",)),
                     ("warning", "a status this loader does not know", ("P000005",)),
                     ("warning", "a closingdate that is not a date", ("P000005",))}
    assert (ctx.stats["project_rows"], ctx.stats["project_rows_new"]) == (5, 5)


def test_a_later_list_changes_only_what_changed_keeps_what_it_replaced_and_tells_the_reviewer(db, dataset, tmp_path):
    from naqsha.ingest.connectors import projects
    ds = dataset("wb_again", connector="wb_projects")
    first = new_version(db, ds, "b")
    with db.transaction():
        projects.load_wb_projects(loader_ctx(db, ds, first, [_wb_list(tmp_path / "one_projects_af.json")]))
    # The next list: the road project closed, the pipeline project was approved for less, one left, one is new.
    second = new_version(db, ds, "c")
    later = _wb_list(tmp_path / "two_projects_af.json", as_of="2026-12-06", P000001={"status": "Closed"},
                     P000002={"status": "Active", "totalcommamt": "20,000,000"}, P000003=None,
                     P000007={"project_name": "New Schools", "status": "Pipeline", "totalcommamt": "0"})
    ctx = loader_ctx(db, ds, second, [later])

    with db.transaction():
        projects.load_wb_projects(ctx)

    assert (ctx.stats["project_rows_changed"], ctx.stats["project_rows_dropped"], ctx.stats["project_rows_new"],
            ctx.stats["project_rows_unchanged"]) == (2, 1, 1, 2)
    rows = _projects(db, ds)
    assert (rows["P000001"]["status"], rows["P000001"]["version_id"]) == ("closed", second)
    assert (float(rows["P000002"]["amount_usd"]), rows["P000002"]["amount_basis"]) == (20_000_000, "commitment")
    assert "P000003" not in rows and rows["P000007"]["amount_usd"] is None
    assert rows["P000004"]["version_id"] == first                                        # an unchanged record is not touched
    kept = sorted((h["op"], h["old_row"]["source_ref"], h["old_row"]["status"], h["old_row"]["amount_basis"])
                  for h in history(db, "org.project", f"{ds}|%"))
    assert kept == [("delete", "P000003", "cancelled", "proposed"), ("update", "P000001", "active", "commitment"),
                    ("update", "P000002", "pipeline", "proposed")]
    told = {f["payload"]["what"]: (f["kind"], f["severity"], f["payload"]["records"]) for f in ctx.findings
            if f["payload"].get("check") == "project_changes"}
    assert told == {
        "changed status": ("changed_dataset", "warning", ["P000001: Rural Roads Project: Active to Closed",
                                                          "P000002: Water Supply: Pipeline to Active"]),
        "have another amount": ("changed_dataset", "warning", [
            "P000002: Water Supply: proposed of US$ 25,000,000.00 to commitment of US$ 20,000,000.00"]),
        "are new in the list": ("changed_dataset", "info", ["P000007: New Schools (Pipeline)"]),
        "left the list": ("changed_dataset", "warning", ["P000003: Extractives (Dropped)"])}
    assert {o["period_label"] for o in ctx._obs} == {"2026-12"}


def test_a_list_that_cannot_be_read_stores_nothing_and_a_much_shorter_one_is_held(db, dataset, tmp_path):
    from naqsha.ingest.connectors import projects
    ds = dataset("wb_broken", connector="wb_projects")
    for n, text in enumerate(("not json", json.dumps({"projects": {}}), json.dumps({"as_of": "2026-11-29", "projects": []}))):
        path = tmp_path / f"{n}_projects_af.json"
        path.write_text(text)
        ctx = loader_ctx(db, ds, new_version(db, ds, str(n)), [path])
        with db.transaction():
            projects.load_wb_projects(ctx)
        assert [(f["severity"], f["payload"]["check"]) for f in ctx.findings] == [("critical", "unreadable_list")]
        assert ctx._obs == [] and _projects(db, ds) == {}
    # Sixty records are published; an answer with five would retire the other fifty-five.
    many = {f"P1{n:05d}": {"project_name": f"Project {n}", "status": "Closed", "totalcommamt": "1"} for n in range(60)}
    with db.transaction():
        projects.load_wb_projects(loader_ctx(db, ds, new_version(db, ds, "8"), [_wb_list(tmp_path / "many_projects_af.json", **many)]))
    ctx = loader_ctx(db, ds, new_version(db, ds, "9"), [_wb_list(tmp_path / "few_projects_af.json")])
    with db.transaction():
        projects.load_wb_projects(ctx)
    assert ("anomaly", "critical") in {(f["kind"], f["severity"]) for f in ctx.findings}


def _adb_list(path, **changes):
    activity = dict(ref="XM-DAC-46004-36252-013-GRNT0033", title="Western Basins Project", status="2",
                    dates={"1": "2006-03-09", "2": "2006-04-01", "3": "2013-09-30", "4": "2019-11-19"}, finance="110",
                    sectors=[dict(code="21023", vocabulary="1"), dict(code="99999", vocabulary="1"), dict(code="TRA", vocabulary="99")],
                    agencies=["Ministry of Public Works", "Ministry of Finance", "Ministry of Public Works"], currencies=["USD"],
                    commitments=1, committed="14500000.00", disbursed="12000000.25", last_disbursed_on="2019-11-30",
                    unread_amounts=0, page="https://www.adb.org/projects/36252-013/main")
    listed = [activity,
              {**activity, "ref": "XM-DAC-46004-40043-013-LN2304", "title": "A loan in yen", "finance": "421", "currencies": ["JPY"],
               "status": "5", "dates": {"1": "2008-01-01", "9": "2009-01-01"}, "page": "https://example.org/projects/40043-013/main"},
              {**activity, "ref": "XM-DAC-46004-48042-001-GRNT0747", "title": "Nothing paid yet", "status": "7", "commitments": 0,
               "committed": "0", "disbursed": None, "last_disbursed_on": None, "sectors": [], "agencies": [], "finance": "999",
               "currencies": [], "page": None}]
    path.write_text(json.dumps(dict(as_of="2026-08-26", activities=[{**a, **changes.get(a["ref"], {})} for a in listed])))
    return path


def test_an_activity_keeps_its_funders_status_its_four_dates_and_what_was_paid_out(db, dataset, tmp_path):
    from naqsha.ingest.connectors import projects
    ds = dataset("adb_list", connector="adb_iati")
    ctx = loader_ctx(db, ds, new_version(db, ds, "a"), [_adb_list(tmp_path / "one_activities_af.json")])

    with db.transaction():
        projects.load_adb_activities(ctx)

    rows = _projects(db, ds)
    grant = rows["XM-DAC-46004-36252-013-GRNT0033"]
    assert (grant["funder"], grant["status"], grant["status_source"], grant["instrument"]) == (
        "Asian Development Bank", "active", "Implementation", "Standard grant")
    assert [str(grant[c]) for c in ("start_planned", "start_actual", "end_planned", "end_actual")] == [
        "2006-03-09", "2006-04-01", "2013-09-30", "2019-11-19"]
    assert (grant["approved_on"], grant["closing_on"]) == (None, None)                    # those are the World Bank's dates
    assert (float(grant["amount_usd"]), grant["amount_basis"]) == (14_500_000, "commitment")
    assert (str(grant["disbursed_usd"]), str(grant["last_disbursed_on"])) == ("12000000.25", "2019-11-30")
    # A code with a name in the IATI list gets it; a code without one is kept as a code; another vocabulary is not read.
    assert grant["sectors"] == ["National road construction"] and grant["sector_codes"] == ["21023", "99999"]
    assert grant["agency"] == "Ministry of Public Works; Ministry of Finance"
    assert grant["url"] == "https://www.adb.org/projects/36252-013/main"
    # Amounts in another currency are not converted and not stored. A page that is not the funder's is not linked.
    loan = rows["XM-DAC-46004-40043-013-LN2304"]
    assert (loan["status"], loan["status_source"], loan["instrument"]) == ("cancelled", "Cancelled", "Standard loan")
    assert [loan[c] for c in ("amount_usd", "amount_basis", "disbursed_usd", "last_disbursed_on", "url", "start_actual")] == [None] * 6
    assert str(loan["start_planned"]) == "2008-01-01"
    # No disbursement entry is "not stated", which is not a zero.
    bare = rows["XM-DAC-46004-48042-001-GRNT0747"]
    assert (bare["status"], bare["status_source"], bare["amount_usd"], bare["disbursed_usd"], bare["instrument"], bare["agency"]) == (
        "unknown", "code 7", None, None, None, None)
    assert bare["sectors"] == [] and bare["sector_codes"] == []
    counted = {o["disagg"]: (o["indicator_id"], o["period_label"], o["value"]) for o in ctx._obs}
    assert counted == {k: ("dev.adb_activities", "2026-08", n) for k, n in {"total": 3, "active": 1, "cancelled": 1, "unknown": 1}.items()}
    found = {f["payload"]["what"].split(" (")[0].split(",")[0]: f["payload"]["records"] for f in ctx.findings}
    assert found == {"sector code 99999": ["XM-DAC-46004-36252-013-GRNT0033", "XM-DAC-46004-40043-013-LN2304"],
                     "amounts in a currency other than US dollars": ["XM-DAC-46004-40043-013-LN2304"],
                     "a date this loader cannot read": ["XM-DAC-46004-40043-013-LN2304"],
                     "a status code this loader does not know": ["XM-DAC-46004-48042-001-GRNT0747"]}


def test_a_reported_zero_disbursement_is_kept_as_zero_and_the_same_identifier_is_stored_once(db, dataset, tmp_path):
    from naqsha.ingest.connectors import projects
    ds = dataset("adb_zero", connector="adb_iati")
    listed = _adb_list(tmp_path / "zero_activities_af.json", **{
        "XM-DAC-46004-36252-013-GRNT0033": {"disbursed": "0.00", "last_disbursed_on": None},
        "XM-DAC-46004-48042-001-GRNT0747": {"ref": "XM-DAC-46004-36252-013-GRNT0033", "status": "2"}})
    ctx = loader_ctx(db, ds, new_version(db, ds, "a"), [listed])

    with db.transaction():
        projects.load_adb_activities(ctx)

    rows = _projects(db, ds)
    assert sorted(rows) == ["XM-DAC-46004-36252-013-GRNT0033", "XM-DAC-46004-40043-013-LN2304"]
    grant = rows["XM-DAC-46004-36252-013-GRNT0033"]
    assert (str(grant["disbursed_usd"]), grant["last_disbursed_on"], grant["title"]) == ("0.00", None, "Western Basins Project")
    assert ["XM-DAC-46004-36252-013-GRNT0033"] in [f["payload"]["records"] for f in ctx.findings
                                                   if f["payload"]["what"].startswith("no usable identifier")]
