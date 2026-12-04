"""Data fixes for osm.names, hot.roads and hot.waterways (audit of 30 Nov 2026, package osm_a). Pure: no database.

The loaders and the derived road and canal figures run with stand-ins for the database.
"""
from __future__ import annotations

import json
import zipfile
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
import shapely

from naqsha.ingest import framework as fw
from naqsha.ingest.connectors import osm
from naqsha.ingest.registry import DATASETS
from naqsha.stats import derive
from naqsha.stats.indicators import INDICATORS

IND = {i["indicator_id"]: i for i in INDICATORS}
DS = {d["dataset_id"]: d for d in DATASETS}


# ------------------------------------------------------------------ stand-in database for the names loader

class _Rows(list):
    rowcount = 0

    def fetchall(self):
        return list(self)

    def fetchone(self):
        return self[0] if self else None


# Units, parents and names as COD-AB and the gazetteer give them (dataset 'codab.afg').
UNITS = {
    "AF01": (1, None, "Kabul", "کابل"), "AF03": (1, None, "Parwan", "پروان"), "AF04": (1, None, "Maidan Wardak", "میدان وردک"),
    "AF06": (1, None, "Nangarhar", "ننگرهار"), "AF17": (1, None, "Badakhshan", "بدخشان"),
    "AF0104": (2, "AF01", "Bagrami", "بگرامی"), "AF0302": (2, "AF03", "Bagram", "بگرام"),
    "AF0407": (2, "AF04", "Hesa-e-Awal-e-Behsud", "حصه اول بهسود"), "AF0601": (2, "AF06", "Jalalabad", "جلال آباد"),
    "AF0602": (2, "AF06", "Behsud", "بهسود"), "AF0614": (2, "AF06", "Goshta", "گوشته"),
    "AF1706": (2, "AF17", "Baharak", "بهارک"), "AF1708": (2, "AF17", "Kohistan", "کوهستان"),
}


class _NamesDB:
    """Just enough of the database for load_names: names, boundaries by relation centre, and the label updates."""

    def __init__(self, elements: list[dict], here: dict[int, dict[int, str]], name_ps: dict[str, tuple]):
        self.entity = {e: dict(level=lv, parent_id=p, name_en=en, name_prs=prs, name_ps=None, name_ps_dataset=None)
                       for e, (lv, p, en, prs) in UNITS.items()}
        for e, (ps, ds) in name_ps.items():
            self.entity[e].update(name_ps=ps, name_ps_dataset=ds)
        self.names = [dict(entity_id=e, name=n, dataset_id="codab.afg") for e, (_, _, en, prs) in UNITS.items()
                      for n in (en, prs)]
        # What an earlier osm.names load stored: it must not decide this load.
        self.names.append(dict(entity_id="AF1708", name="بهارک ولسوالۍ", dataset_id="osm.names"))
        self.at = {(el["center"]["lon"], el["center"]["lat"]): here[el["id"]] for el in elements}

    def execute(self, sql: str, p=None):
        s = " ".join(sql.split())
        if s.startswith("SELECT count(*) AS n FROM geo.entity_name"):
            return _Rows([{"n": sum(n["dataset_id"] == p[0] for n in self.names)}])
        if s.startswith("DELETE FROM geo.entity_name"):
            self.names = [n for n in self.names if n["dataset_id"] != p[0]]
            return _Rows()
        if s.startswith("SELECT entity_id, name_en FROM geo.entity"):
            return _Rows({"entity_id": e, "name_en": r["name_en"]} for e, r in self.entity.items())
        if "JOIN geo.entity_name n USING (entity_id)" in s:
            return _Rows({"entity_id": n["entity_id"], "level": self.entity[n["entity_id"]]["level"],
                          "parent_id": self.entity[n["entity_id"]]["parent_id"], "name": n["name"]} for n in self.names)
        if s.startswith("SELECT b.entity_id, b.level FROM geo.boundary"):
            return _Rows({"level": lv, "entity_id": e} for lv, e in self.at[(p[0], p[1])].items())
        if s.startswith("INSERT INTO geo.entity_name"):
            self.names.append(dict(entity_id=p[0], name=p[1], lang=p[2], dataset_id=p[3]))
            return _Rows()
        if s.startswith("UPDATE geo.entity SET name_ps=%s"):
            display, ds, eid, _, _ = p
            e, out = self.entity[eid], _Rows()
            if (e["name_ps"] is None or e["name_ps_dataset"] == ds) and e["name_ps"] != display:
                e.update(name_ps=display, name_ps_dataset=ds)
                out.rowcount = 1
            return out
        if s.startswith("UPDATE geo.entity SET name_ps=NULL"):
            eid, ds = p
            e, out = self.entity[eid], _Rows()
            if e["name_ps_dataset"] == ds:
                e.update(name_ps=None, name_ps_dataset=None)
                out.rowcount = 1
            return out
        raise AssertionError(f"unexpected SQL: {s[:80]}")


def _rel(rid: int, lon: float, tags: dict) -> dict:
    return {"type": "relation", "id": rid, "center": {"lat": 34.0, "lon": lon}, "tags": {"admin_level": "5", **tags}}


# The tags of the archived file (osm.names version 41) for the cases the audit found, and two good ones.
ELEMENTS = [
    _rel(6565334, 70.1, {"name": "لسوالی کوهستان", "name:en": "Kohistan", "name:fa": "ولسوالی کوهستان",
                         "name:ps": "بهارک ولسوالۍ", "alt_name": "Kohistan District"}),
    _rel(6564668, 70.2, {"name:en": "Baharak", "name:fa": "ولسوالی بهارک", "name:ps": "بهارک ولسوالۍ"}),
    _rel(6615842, 69.3, {"name": "ولسوالی بگرام", "name:en": "Bagram", "name:fa": "ولسوالی بگرام",
                         "name:ps": "بگرامي ولسوالۍ", "alt_name": "Bagram District"}),
    _rel(6616213, 69.2, {"name:en": "Bagrami District", "name:fa": "ولسوالی بگرامی", "name:ps": "بگرامي ولسوالۍ"}),
    _rel(6604566, 68.1, {"name:en": "Hesa Awal Behsood", "name:fa": "ولسوالی حصه اول بهسود", "name:ps": "بهسود ولسوالۍ",
                         "alt_name": "Hesa Awal Behsood District;Hesa-e-Awal-e-Behsud;Hisa-I-Awali Bihsud"}),
    _rel(6607912, 70.5, {"name": "بهسود ولسوالۍ", "name:en": "Bihsud", "name:fa": "ولسوالی جلال‌آبا",
                         "name:ps": "بهسود ولسوالۍ", "old_name": "Jalalabad District;ولسوالی بهسود",
                         "alt_name": "Bihsud District;Behsud"}),
    _rel(6608824, 70.6, {"name": "گوشته ولسوالۍ", "name:en": "Goshta", "name:fa": "ولسوالی گوشت",
                         "name:ps": "گوشته ولسوالۍ"}),
]
HERE = {6565334: {1: "AF17", 2: "AF1708"}, 6564668: {1: "AF17", 2: "AF1706"}, 6615842: {1: "AF03", 2: "AF0302"},
        6616213: {1: "AF01", 2: "AF0104"}, 6604566: {1: "AF04", 2: "AF0407"}, 6607912: {1: "AF06", 2: "AF0602"},
        6608824: {1: "AF06", 2: "AF0614"}}


def _load_names(tmp_path: Path, name_ps: dict[str, tuple]) -> tuple[fw.Ctx, _NamesDB]:
    path = tmp_path / "admin_names.json"
    path.write_text(json.dumps({"elements": ELEMENTS}, ensure_ascii=False))
    db = _NamesDB(ELEMENTS, HERE, name_ps)
    ctx = fw.Ctx(conn=db, dataset={"dataset_id": "osm.names"}, run_id=0, files=[fw.Fetched(path=path, sha256="x")])
    osm.load_names(ctx)
    return ctx, db


def _stored(db: _NamesDB, eid: str) -> set[str]:
    return {n["name"] for n in db.names if n["dataset_id"] == "osm.names" and n["entity_id"] == eid}


def test_a_pashto_tag_that_names_another_district_is_not_used_and_its_old_label_goes(tmp_path):
    # Labels as the earlier load left them (all from osm.names), and one Pashto name from another source.
    ctx, db = _load_names(tmp_path, {"AF1708": ("بهارک", "osm.names"), "AF0302": ("بگرامي", "osm.names"),
                                     "AF0407": ("بهسود", "osm.names"), "AF0104": ("بگرامي", "osm.names"),
                                     "AF1706": ("بهارک", "osm.names"), "AF0602": ("بهسود", "osm.names")})
    e = db.entity
    # Kohistan (Badakhshan) was tagged with Baharak's name, Bagram with Bagrami's, Hesa-e-Awal-e-Behsud with Behsud's.
    assert (e["AF1708"]["name_ps"], e["AF1708"]["name_ps_dataset"]) == (None, None)
    assert (e["AF0302"]["name_ps"], e["AF0302"]["name_ps_dataset"]) == (None, None)
    assert (e["AF0407"]["name_ps"], e["AF0407"]["name_ps_dataset"]) == (None, None)
    # The districts whose names they are keep them.
    assert e["AF1706"]["name_ps"] == "بهارک" and e["AF0104"]["name_ps"] == "بگرامي" and e["AF0602"]["name_ps"] == "بهسود"
    # The wrong tags are not stored as other names of the wrong units either.
    assert "بهارک ولسوالۍ" not in _stored(db, "AF1708") and "ولسوالی کوهستان" in _stored(db, "AF1708")
    assert "بگرامي ولسوالۍ" not in _stored(db, "AF0302") and "بگرامي ولسوالۍ" in _stored(db, "AF0104")
    assert "بهسود ولسوالۍ" not in _stored(db, "AF0407") and "بهسود ولسوالۍ" in _stored(db, "AF0602")
    assert ctx.stats["pashto_display_names_removed"] == 3
    refused = {(r["unit"], r["tag"]) for r in ctx.stats["names_refused_list"]}
    assert {("AF1708", "name:ps"), ("AF0302", "name:ps"), ("AF0407", "name:ps")} <= refused


def test_cut_off_dari_names_are_not_stored(tmp_path):
    ctx, db = _load_names(tmp_path, {})
    # 'ولسوالی جلال‌آبا' is Jalalabad cut off (and Jalalabad is another district); 'گوشت' is 'گوشته' cut off.
    assert "ولسوالی جلال‌آبا" not in _stored(db, "AF0602")
    assert {"Bihsud", "بهسود ولسوالۍ"} <= _stored(db, "AF0602")
    assert "ولسوالی گوشت" not in _stored(db, "AF0614") and "گوشته ولسوالۍ" in _stored(db, "AF0614")
    why = {(r["unit"], r["tag"]): r["why"] for r in ctx.stats["names_refused_list"]}
    assert why[("AF0602", "name:fa")] == "the name of AF0601 in the same province"
    assert why[("AF0614", "name:fa")].startswith("cut off")
    # A label from another dataset is never touched, and a new label is set where nothing argues against it.
    assert db.entity["AF0614"]["name_ps"] == "گوشته"


def test_a_pashto_label_from_another_dataset_is_never_removed(tmp_path):
    _, db = _load_names(tmp_path, {"AF1708": ("کوهستان", "reviewed.names")})
    assert (db.entity["AF1708"]["name_ps"], db.entity["AF1708"]["name_ps_dataset"]) == ("کوهستان", "reviewed.names")


def test_tags_are_judged_against_other_sources_not_against_the_last_load(tmp_path):
    # The earlier load stored 'بهارک ولسوالۍ' for AF1708 (see _NamesDB). It must not make the tag look like AF1708's.
    ctx, _ = _load_names(tmp_path, {})
    assert any(r["unit"] == "AF1708" and r["tag"] == "name:ps" for r in ctx.stats["names_refused_list"])


# ------------------------------------------------------------------ the name check on its own

KNOWN = {"بهارک": {"AF1706", "AF1803"}, "بهسود": {"AF0602"}, "khogyani": {"AF0608"}, "خاکریز": {"AF2707"},
         "بکواه": {"AF3308"}, "kohistan": {"AF1708", "AF2910"}}


def _check(eid: str, key: str, value: str, own: set[str], listed: set[str] = frozenset(), resolve=lambda b: None):
    return osm._not_its_name(eid, key, value, KNOWN, own, resolve, set(listed))


def test_a_name_shared_by_two_districts_is_kept_for_both():
    assert _check("AF1706", "name:ps", "بهارک ولسوالۍ", {"بهارک"}) is None
    assert _check("AF1708", "name:en", "Kohistan", {"kohistan"}) is None


def test_a_former_name_the_unit_lists_as_its_own_is_kept():
    # Wal-e-Muhammad-e-Shahid (Ghazni) was called Khogyani, like the district in Nangarhar; OSM lists it in alt_name.
    listed = osm._listed_names({"alt_name": "Khogyani District;Khugyani;Wali Muhammadi Shahid"})
    assert _check("AF1102", "name:en", "Khogyani", {"wal e muhammad e shahid"}, listed) is None
    assert _check("AF1102", "name:en", "Khogyani", {"wal e muhammad e shahid"}) == "the name of AF0608"


def test_a_name_that_spells_another_unit_closely_in_the_same_province_is_refused():
    why = _check("AF0602", "name:fa", "ولسوالی جلال‌آبا", {"بهسود"}, resolve=lambda b: "AF0601")
    assert why == "the name of AF0601 in the same province"


def test_cut_off_applies_to_dari_tags_only():
    assert _check("AF2707", "name:fa", "ولسوالی خاکری", {"خاکریز"}).startswith("cut off")
    # Pashto spells many names without the final letter of the Dari form ('بکوا' for 'بکواه'): kept.
    assert _check("AF3308", "name:ps", "بکوا ولسوالۍ", {"بکواه"}) is None
    # Latin spellings vary the same way ('Taywara', 'Taywarah'): kept.
    assert _check("AF2308", "name:en", "Taywara", {"taywarah"}) is None


def test_bare_name_drops_the_type_word_in_both_scripts():
    assert osm._bare_name("Bagram District") == "Bagram"
    assert osm._bare_name("بهارک ولسوالۍ") == "بهارک"
    assert osm._bare_name("ولسوالی جلال‌آبا") == "جلال‌آبا"
    assert osm._bare_name("ولسوالۍ") is None and osm._bare_name("") is None


# ------------------------------------------------------------------ HOT exports: snapshot date, closed ways

def _zip(tmp_path: Path, name: str, members: dict[str, bytes | str]) -> Path:
    path = tmp_path / name
    with zipfile.ZipFile(path, "w") as zf:
        for member, data in members.items():
            zf.writestr(member, data)
    return path


def test_snapshot_date_is_read_from_metadata_then_readme(tmp_path):
    meta = json.dumps({"properties": {"oex:snapshot": "2026-11-02"}})
    readme = "oex export\n\nGenerated:        2026-11-02 06:58:40 UTC\nSnapshot:         2026-11-01\n"
    assert osm._hot_snapshot(_zip(tmp_path, "a.zip", {"metadata.json": meta, "README.txt": readme})) == "2026-11-02"
    assert osm._hot_snapshot(_zip(tmp_path, "b.zip", {"README.txt": readme})) == "2026-11-01"
    bad = json.dumps({"properties": {"oex:snapshot": "2026-13-45"}})
    assert osm._hot_snapshot(_zip(tmp_path, "c.zip", {"metadata.json": bad, "x.gpkg": "x"})) is None
    assert osm._hot_snapshot(_zip(tmp_path, "d.zip", {"metadata.json": "not json"})) is None


def test_a_closed_road_way_written_as_a_polygon_is_kept_as_its_line():
    ring = [(69.0, 34.0), (69.001, 34.0), (69.001, 34.001), (69.0, 34.0)]
    line = osm._as_road_line("way/967214372", shapely.Polygon(ring))
    assert line.geom_type == "LineString" and list(line.coords) == ring
    # Not a road line: a shape built from a relation, a polygon with a hole, a point. Left as they are.
    rel = shapely.Polygon(ring)
    assert osm._as_road_line("relation/5", rel) is rel
    holed = shapely.Polygon([(0, 0), (4, 0), (4, 4), (0, 4)], [[(1, 1), (2, 1), (2, 2), (1, 1)]])
    assert osm._as_road_line("way/1", holed) is holed
    pt = shapely.Point(69, 34)
    assert osm._as_road_line("node/9785095876", pt) is pt


class _Copy:
    def __init__(self, rows):
        self.rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def write_row(self, r):
        self.rows.append(r)


class _LinesCur:
    def __init__(self):
        self.rows: list = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def copy(self, sql):
        return _Copy(self.rows)

    def execute(self, sql, p=None):
        n = sum(shapely.from_wkb(r[6]).geom_type in ("LineString", "MultiLineString") for r in self.rows) \
            if "INSERT INTO geo.network" in sql else 0
        return type("R", (), {"rowcount": n})()


class _LinesConn:
    def __init__(self):
        self.cur = _LinesCur()

    def cursor(self):
        return self.cur


def test_road_loader_keeps_roundabouts_and_records_the_snapshot(tmp_path, monkeypatch):
    import geopandas as gpd
    import pyogrio

    ring = [(69.0, 34.0), (69.001, 34.0), (69.001, 34.001), (69.0, 34.0)]
    gdf = gpd.GeoDataFrame(
        {"id": ["way/1", "way/2", "node/3"], "name": [None, None, None], "name_en": [None, None, None],
         "name_ps": [None, None, None], "name_fa": [None, None, None], "highway": ["tertiary", "secondary", "track"],
         "surface": ["asphalt", None, None]},
        geometry=[shapely.LineString([(69, 34), (69.01, 34)]), shapely.Polygon(ring), shapely.Point(69, 34)],
        crs="EPSG:4326")
    gpkg = tmp_path / "roads.gpkg"
    pyogrio.write_dataframe(gdf, gpkg, layer="roads", driver="GPKG")
    zpath = _zip(tmp_path, "hotosm_afg_roads_gpkg.zip", {"roads.gpkg": gpkg.read_bytes(),
                                                         "metadata.json": json.dumps({"properties": {"oex:snapshot": "2026-11-02"}})})
    monkeypatch.setattr(osm, "WORK", tmp_path / "work")
    conn = _LinesConn()
    ctx = fw.Ctx(conn=conn, dataset={"dataset_id": "hot.roads"}, run_id=0,
                 files=[fw.Fetched(path=zpath, sha256=fw.sha256_file(zpath))])
    osm.load_hot_lines(ctx)
    kinds = Counter(shapely.from_wkb(r[6]).geom_type for r in conn.cur.rows)
    assert kinds == {"LineString": 2, "Point": 1}
    assert ctx.stats["closed_ways_kept_as_lines"] == 1
    assert ctx.stats["segments"] == 2 and ctx.stats["not_lines_left_out"] == 1
    assert ctx.stats["osm_snapshot"] == "2026-11-02"


# ------------------------------------------------------------------ derived road and canal figures

class _DeriveDB:
    """Answers the queries of roads() and canals(); records nothing."""

    def __init__(self, lengths: list[dict], validation: dict | None, modified: datetime | None):
        self.lengths, self.validation, self.modified = lengths, validation, modified
        self.sql: list[str] = []

    def execute(self, sql, p=None):
        s = " ".join(sql.split())
        self.sql.append(s)
        if s.startswith("UPDATE geo.network"):
            return _Rows()
        if "ST_Subdivide" in s:
            return _Rows(r for r in self.lengths if p["classes"] is None or r["class"] in p["classes"])
        if s.startswith("SELECT entity_id, area_km2 FROM geo.entity"):
            return _Rows([{"entity_id": "AF", "area_km2": 1000}, {"entity_id": "AF28", "area_km2": 500},
                          {"entity_id": "AF21", "area_km2": 500}])
        if s.startswith("SELECT validation->>'osm_snapshot'"):
            snap = (self.validation or {}).get("osm_snapshot")
            return _Rows([{"snap": snap, "source_modified_at": self.modified}])
        raise AssertionError(f"unexpected SQL: {s[:80]}")


@pytest.fixture()
def derived(monkeypatch):
    out: dict[str, fw.Ctx] = {}

    def ctx(conn, dataset_id):
        c = fw.Ctx(conn=conn, dataset={"dataset_id": dataset_id}, run_id=0)
        c.version_id = 38
        out[dataset_id] = c
        return c

    monkeypatch.setattr(derive, "_ctx", ctx)
    monkeypatch.setattr(derive, "_store", lambda c, outputs, period=None: len(c._obs))
    return out


# The Qosh Tepa Canal way/1130612336 (173.1 km): 86.9 km in Jawzjan, 85.4 in Balkh, 0.8 in Samangan.
QOSH_TEPA = [{"unit": "AF28", "class": "canal", "km": 86.91}, {"unit": "AF21", "class": "canal", "km": 85.37},
             {"unit": "AF20", "class": "canal", "km": 0.84}, {"unit": "AF15", "class": "canal", "km": 0.3}]


def test_canal_length_counts_each_province_for_the_part_inside_it(derived):
    db = _DeriveDB(QOSH_TEPA, {"osm_snapshot": "2026-11-02"}, None)
    derive.canals(db)
    got = {o["entity_id"]: o for o in derived["hot.waterways"]._obs}
    assert {k: v["value"] for k, v in got.items()} == {"AF28": 87, "AF21": 85, "AF20": 1, "AF": 173}
    # Less than half a km would show as 0: no value, as for a province with no mapped canal.
    assert "AF15" not in got
    o = got["AF28"]
    assert "cut at the COD-AB v04 province boundary" in o["methodology"] and "holds a point" not in o["methodology"]
    assert (o["period_label"], o["period_start"], o["period_end"]) == ("2026-11", date(2026, 11, 1), date(2026, 11, 2))
    assert "2 November 2026" in o["notes"]
    assert any("ST_Intersection" in s and "ST_Subdivide" in s for s in db.sql)


def test_road_figures_are_dated_by_the_snapshot_not_by_the_run(derived):
    lengths = [{"unit": "AF28", "class": "trunk", "km": 10.4}, {"unit": "AF28", "class": "track", "km": 20.2},
               {"unit": "AF21", "class": "residential", "km": 5.0}]
    # No snapshot recorded yet (a version loaded by the earlier loader): the day the source last changed the file.
    db = _DeriveDB(lengths, {}, datetime(2026, 11, 2, 7, 4, tzinfo=timezone.utc))
    derive.roads(db)
    got = {(o["indicator_id"], o["entity_id"]): o for o in derived["hot.roads"]._obs}
    assert got[("transport.road_km", "AF28")]["value"] == 31 and got[("transport.main_road_km", "AF28")]["value"] == 10
    assert got[("transport.road_km", "AF")]["value"] == 36 and got[("transport.main_road_km", "AF")]["value"] == 10
    assert got[("transport.road_density", "AF28")]["value"] == round(30.6 / 500 * 100, 2)
    for o in got.values():
        assert o["period_end"] == date(2026, 11, 2) and o["period_label"] == "2026-11"
    assert "midpoint" not in got[("transport.road_km", "AF28")]["methodology"]


def test_catalogue_and_dataset_texts_say_how_lengths_are_computed():
    for iid in ("transport.road_km", "transport.main_road_km", "land.canal_km"):
        text = IND[iid]["derivation"]
        assert text and "cut" in text and "clipped" not in text and "—" not in text
    for ds in ("osm.names", "hot.roads", "hot.waterways"):
        assert DS[ds].get("methodology") and DS[ds].get("caveats")
        assert "—" not in DS[ds]["methodology"] + DS[ds]["caveats"]
    assert "snapshot" in DS["hot.roads"]["methodology"] and "roundabout" in DS["hot.roads"]["methodology"]
    assert "volunteers" in DS["osm.names"]["caveats"]
