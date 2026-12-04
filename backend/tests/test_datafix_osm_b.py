"""Data fixes for hot.education, hot.health, hot.places, hot.airports and osm.infra (audit of 30 Nov 2026,
package osm_b). Pure: no database.

The loaders run with a stand-in for the database that records what they would write.
"""
from __future__ import annotations

import json
import re
import zipfile
from datetime import date
from pathlib import Path

import pytest

from naqsha.ingest import framework as fw
from naqsha.ingest.connectors import osm
from naqsha.ingest.registry import DATASETS
from naqsha.stats.indicators import INDICATORS

IND = {i["indicator_id"]: i for i in INDICATORS}
DS = {d["dataset_id"]: d for d in DATASETS}


# ------------------------------------------------------------------ stand-in database

class _Rows(list):
    rowcount = 0

    def fetchall(self):
        return list(self)

    def fetchone(self):
        return self[0] if self else None


class _Copy:
    def __init__(self, rows: list):
        self.rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def write_row(self, row):
        self.rows.append(row)


class _Db:
    """Answers what the loaders ask and records what they write."""

    def __init__(self, counts=None, border_km=None, national=True):
        self.copied: list[list] = []
        self.inserted: list[tuple] = []
        self.sql: list[tuple[str, object]] = []
        self.counts = counts or []
        self.border_km = border_km or {}
        self.national = national

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def copy(self, sql):
        return _Copy(self.copied)

    def execute(self, sql, params=None):
        self.sql.append((sql, params))
        if "count(*) n FROM geo.feature" in sql or "count(*) AS n FROM geo.feature" in sql:
            return _Rows([{"n": 0}])
        if "source_modified_at" in sql:
            return _Rows([{"source_modified_at": None}])
        if "SELECT unit, count(*) n" in sql:
            return _Rows(self.counts)
        if "level=0 AND is_primary LIMIT 1" in sql:
            return _Rows([{"x": 1}] if self.national else [])
        if "unnest" in sql and "ST_Distance" in sql:
            return _Rows([{"id": i, "km": self.border_km[i]} for i in params[0]])
        if sql.lstrip().startswith("INSERT INTO geo.feature"):
            self.inserted.append(params)
        return _Rows()

    def retire_keeps(self) -> list[str]:
        """The ids the 'not current' update spares."""
        hit = [p for s, p in self.sql if "SET is_current=false" in s]
        assert len(hit) == 1
        return hit[0][2]


def _square(x0, y0, x1, y1) -> dict:
    return {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}


def _point(x, y) -> dict:
    return {"type": "Point", "coordinates": [x, y]}


def _feature(osm_id: str, geometry: dict, **props) -> dict:
    return {"type": "Feature", "geometry": geometry, "properties": {"id": osm_id, **props}}


def _hot_zip(path: Path, features: list[dict], snapshot: str | None = "2026-11-02") -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("layer.geojson", json.dumps({"type": "FeatureCollection", "features": features}))
        if snapshot:
            zf.writestr("README.txt", f"oex export\n\nSnapshot:         {snapshot}\nLicense: ODbL\n")
    return path


def _load_points(tmp_path, dataset_id: str, features: list[dict], db: _Db | None = None, **kw):
    db = db or _Db()
    z = _hot_zip(tmp_path / "export_geojson.zip", features, **kw)
    ctx = fw.Ctx(conn=db, dataset={"dataset_id": dataset_id}, run_id=0, version_id=7,
                 files=[fw.Fetched(path=z, sha256="0" * 64)])
    osm.load_hot_points(ctx)
    rows = {r[0].split(":", 1)[1]: dict(sub=r[1], name=r[2], local=r[3], names=json.loads(r[4]), attrs=json.loads(r[5]))
            for r in db.copied}
    return ctx, db, rows


# ------------------------------------------------------------------ 1. school buildings inside listed grounds

GROUNDS = _square(65.0, 31.0, 65.01, 31.01)


def _campus() -> list[dict]:
    return [
        _feature("way/841339369", GROUNDS, amenity="school", name_en="Hazrat Bilal High School"),
        _feature("way/841339370", _square(65.002, 31.002, 65.003, 31.003), building="school"),   # on the grounds
        _feature("way/841339371", _square(65.006, 31.006, 65.007, 31.007), building="school"),   # on the grounds
        _feature("way/2", _square(65.05, 31.05, 65.051, 31.051), building="school"),             # no grounds around it
        _feature("node/3", _point(65.004, 31.004), amenity="kindergarten", name="Kindergarten"),  # its own facility
    ]


def test_school_buildings_inside_listed_grounds_are_parts_of_that_school():
    parts, left_out = osm._site_parts(_campus(), "education")
    assert parts == {"way/841339370", "way/841339371"}
    assert left_out == set()


def test_the_education_load_stores_and_counts_each_site_once(tmp_path):
    ctx, db, rows = _load_points(tmp_path, "hot.education", _campus())
    assert set(rows) == {"way/841339369", "way/2", "node/3"}
    assert ctx.stats["buildings_inside_listed_grounds"] == 2
    # A building an earlier load stored is no longer current: the update spares only what this load stored, also
    # when the same version is loaded again (its rows then carry this version's stamp).
    assert sorted(db.retire_keeps()) == sorted(f"hot.education:{i}" for i in rows)


def test_a_feature_inside_a_site_the_rule_leaves_out_is_left_out_with_it():
    academy = _feature("way/8", GROUNDS, amenity="university", name="اکادمی ملی پولیس")
    hall = _feature("way/9", _square(65.002, 31.002, 65.003, 31.003), building="university")
    library = _feature("node/10", _point(65.005, 31.005), amenity="school", name="School")
    parts, left_out = osm._site_parts([academy, hall, library], "education")
    assert parts == set()
    assert {"way/9", "node/10"} <= left_out


def test_buildings_are_parts_only_in_the_education_layer():
    health = [_feature("way/1", GROUNDS, amenity="hospital"), _feature("way/2", _square(65.002, 31.002, 65.003, 31.003),
                                                                        healthcare="clinic")]
    assert osm._site_parts(health, "health") == (set(), set())


def test_the_education_count_is_described():
    d = IND["edu.facilities_osm"]["description"]
    assert d and "not counted again" in d and "not an official count" in d


# ------------------------------------------------------------------ 2. universities are not schools

@pytest.mark.parametrize("props, expected", [
    ({"building": "university", "name": "Faculty of Islamic Laws"}, "university"),
    ({"building": "college"}, "college"),
    ({"building": "kindergarten"}, "kindergarten"),
    ({"building": "school"}, "school"),
    ({"building": "yes"}, "school"),
    ({"amenity": "university", "building": "school"}, "university"),
    ({"amenity": "school", "building": "university"}, "school"),
])
def test_an_education_feature_takes_its_kind_from_amenity_then_building(props, expected):
    assert osm._subtype("education", props) == expected


# ------------------------------------------------------------------ 5. the counts are dated by the snapshot

def test_facility_counts_end_on_the_export_snapshot_day(tmp_path):
    db = _Db(counts=[{"unit": "AF", "n": 3}, {"unit": "AF12", "n": 3}])
    ctx, _, _ = _load_points(tmp_path, "hot.health", [_feature("node/1", _point(65, 31), amenity="clinic")], db)
    assert ctx.stats["osm_snapshot"] == "2026-11-02"
    o = {r["entity_id"]: r for r in ctx._obs}
    assert set(o) == {"AF", "AF12"}
    assert (o["AF"]["period_label"], o["AF"]["period_start"], o["AF"]["period_end"]) == \
        ("2026-11", date(2026, 11, 1), date(2026, 11, 2))
    assert o["AF"]["notes"].endswith("OpenStreetMap as mapped on 2 November 2026 (the snapshot date of the HOT export).")


def test_without_a_snapshot_date_the_note_does_not_claim_one(tmp_path):
    db = _Db(counts=[{"unit": "AF", "n": 1}])
    ctx, _, _ = _load_points(tmp_path, "hot.health", [_feature("node/1", _point(65, 31), amenity="clinic")], db,
                             snapshot=None)
    assert "osm_snapshot" not in ctx.stats
    assert "snapshot" not in ctx._obs[0]["notes"]
    assert ctx._obs[0]["period_end"] == date.today()


# ------------------------------------------------------------------ 6. readable health kinds

@pytest.mark.parametrize("props, expected", [
    ({"healthcare": "yes"}, "health_facility"),
    ({"healthcare": "yes", "amenity": "clinic"}, "clinic"),
    ({"healthcare": "alternative", "healthcare_speciality": "homeopathy"}, "alternative_medicine"),
    ({"healthcare": "doctor", "amenity": "doctors"}, "doctors"),
    ({"amenity": "doctors"}, "doctors"),
    ({"healthcare": "doctor"}, "doctors"),
    ({"healthcare": "hospital", "amenity": "university"}, "hospital"),
    ({"healthcare": "laboratory"}, "laboratory"),
    ({}, "health_facility"),
])
def test_health_kinds_are_readable_and_one_kind_has_one_label(props, expected):
    assert osm._subtype("health", props) == expected


# ------------------------------------------------------------------ 7. no machine transliteration as a name

def test_the_export_transliteration_is_not_an_english_name():
    p = {"name": "شفاخانه نساجی و پوهنتون حکیم سنایی", "name_latin": "shfkhnh nsjy w pwhntwn Hkhym snyy"}
    en, local, names = osm._names(p)
    assert en is None and local == p["name"]
    assert names["name_latin"] == p["name_latin"]        # kept under its own key, never as the name


def test_an_english_or_latin_name_of_its_own_is_kept():
    assert osm._names({"name": "قلعه", "name_en": "Qala", "name_latin": "qlh"})[0] == "Qala"
    assert osm._names({"name": "Zarghūn Shahr", "name_latin": "Zarghun Shahr"})[0] == "Zarghūn Shahr"


def test_the_point_loader_stores_no_transliteration_as_the_name(tmp_path):
    _, _, rows = _load_points(tmp_path, "hot.places", [
        _feature("node/10199908218", _point(65, 31), place="village", name="قلعه محمد حسن خان رکاه",
                 name_latin="ql`h mHmd Hsn khn rkhh")])
    assert rows["node/10199908218"]["name"] is None
    assert rows["node/10199908218"]["local"] == "قلعه محمد حسن خان رکاه"


# ------------------------------------------------------------------ 8. an undated population tag is no population

def test_an_osm_population_tag_is_kept_as_an_undated_tag(tmp_path):
    _, _, rows = _load_points(tmp_path, "hot.places", [
        _feature("node/312368833", _point(64.36, 31.59), place="city", name="Lashkar Gah", population="45846")])
    attrs = rows["node/312368833"]["attrs"]
    assert "population" not in attrs                     # the panel prints attrs.population as 'Population'
    assert attrs["population_osm_undated"] == "45846"    # the value as the file gives it


def test_the_places_caveat_says_the_population_tag_is_undated():
    assert "no date" in DS["hot.places"]["caveats"] and "not shown as the population" in DS["hot.places"]["caveats"]


# ------------------------------------------------------------------ 4. the second 'Bamyan Airport'

def test_the_panjab_airstrip_is_not_shown_as_bamyan_airport(tmp_path):
    ctx, _, rows = _load_points(tmp_path, "hot.airports", [
        _feature("node/1042050793", _point(67.0199098, 34.3913697), aeroway="aerodrome", name="مطار بامیان",
                 name_en="Bamyan Airport", source="ourairports.com"),
        _feature("way/553063117", _square(67.8, 34.8, 67.82, 34.82), aeroway="aerodrome",
                 name="د بامیان هوايي ډګر", name_en="Bamiyan Airport", name_ps="د بامیان هوايي ډګر")])
    panjab = rows["node/1042050793"]
    assert (panjab["sub"], panjab["name"], panjab["local"], panjab["names"]) == ("aerodrome", None, None, {})
    assert rows["way/553063117"]["name"] == "Bamiyan Airport"
    withheld, = ctx.stats["names_withheld"]
    assert withheld["feature"] == "hot.airports:node/1042050793" and "86.6 km" in withheld["why"]


# ------------------------------------------------------------------ osm.infra: 3, 9, 10, 11

def _el(kind: str, osm_id: int, lat: float, lon: float, **tags) -> dict:
    el = {"type": kind, "id": osm_id, "tags": tags}
    if kind == "node":
        el.update(lat=lat, lon=lon)
    else:
        el["center"] = {"lat": lat, "lon": lon}
    return el


# Every id, name and position below is invented. A real OpenStreetMap id points at one exact place, and some of
# these stand for places the load leaves out for safety.
INFRA = [
    _el("way", 9001, 35.0, 66.0, area="yes", barrier="border_control", building="yes"),
    _el("node", 9002, 35.1, 66.1, barrier="border_control"),
    _el("way", 9003, 34.5, 69.1, amenity="university", name="Kabul University"),
    _el("node", 9004, 34.5, 69.2, office="government", government="register_office",
        name="Kabul Green Wedding Hall", **{"name:fa": "صالون عروسی کابل سبز"}),
    _el("way", 9005, 36.2, 68.7, office="government", government="register_office", name="قصر عروسی گلستان"),
    _el("way", 9006, 34.4, 70.6, highway="primary", name="Sample District Road", waterway="dam"),
    _el("node", 9007, 35.2, 66.2, office="government", name="Register here, they make copies"),
    _el("node", 9008, 35.3, 66.3, office="government", **{"name:en": "Sample Village"}),
    _el("node", 9009, 37.0, 66.9, office="government", name="تالار مولانا"),
    _el("node", 9010, 36.7, 68.9, office="government", name="Afghan Tour - Ministry of Information and Culture"),
    _el("way", 2, 34.4, 70.5, waterway="dam", name="Darunta Dam"),
]
BORDER_KM = {"way/9001": 13.70, "node/9002": 0.4}
# What a working copy's hand-checked list (data/review/osm_infra_reviewed.json) holds for the elements above.
REVIEWED = {
    "way/9006": ("not_infrastructure", "a primary road also tagged as a dam"),
    "node/9007": ("unjudged", "a traveller's note, not a name"),
    "node/9008": ("unjudged", "named only after a village"),
}


@pytest.fixture(autouse=True)
def _hand_checked_list(monkeypatch):
    """The tests never read the list of the machine they run on."""
    monkeypatch.setattr(osm, "INFRA_REVIEWED", dict(REVIEWED))


def _load_infra(tmp_path, elements=INFRA, **kw):
    f = tmp_path / "infra.json"
    f.write_text(json.dumps({"elements": elements}, ensure_ascii=False))
    db = _Db(**kw)
    ctx = fw.Ctx(conn=db, dataset={"dataset_id": "osm.infra"}, run_id=0, version_id=45,
                 files=[fw.Fetched(path=f, sha256="0" * 64)])
    osm.load_infra(ctx)
    return ctx, db, {p[0].split(":", 1)[1]: p[1] for p in db.inserted}


def test_a_border_control_far_inside_the_country_is_a_checkpoint_and_never_shown(tmp_path):
    ctx, _, stored = _load_infra(tmp_path, border_km=BORDER_KM)
    assert "way/9001" not in stored
    assert stored["node/9002"] == "border_crossing"
    assert "osm.infra:way/9001" in ctx.never_public
    assert ctx.stats["left_out_security"] == 1


def test_without_a_national_boundary_the_posts_are_kept_and_the_gap_is_recorded(tmp_path):
    ctx, _, stored = _load_infra(tmp_path, border_km=BORDER_KM, national=False)
    assert stored["way/9001"] == "border_crossing"
    assert ctx.stats["border_posts_unchecked"]


@pytest.mark.parametrize("km, left_out", [(0.0, False), (2.38, False), (3.0, False), (3.1, True), (13.7, True)])
def test_the_inland_limit_for_a_border_control(km, left_out):
    verdict = osm._infra_verdict("way/1", "border_crossing", {"barrier": "border_control"}, km)
    assert (verdict is not None and verdict[0] == "security") == left_out


def test_universities_are_shown_once_in_the_education_layer(tmp_path):
    ctx, db, stored = _load_infra(tmp_path, border_km=BORDER_KM)
    assert "way/9003" not in stored
    assert ctx.stats["left_out_elsewhere"] == 1
    assert "osm.infra:way/9003" not in db.retire_keeps()     # a stored row of it is no longer current


def test_tagging_errors_are_not_shown_as_public_infrastructure(tmp_path):
    ctx, db, stored = _load_infra(tmp_path, border_km=BORDER_KM)
    for gone in ("node/9004", "way/9005", "way/9006", "node/9007", "node/9008"):
        assert gone not in stored, gone
    assert stored["node/9009"] == "government"            # a hall that is not a wedding hall stays
    assert stored["node/9010"] == "government"            # a named tourism office stays
    assert stored["way/2"] == "dam"
    # Notes and bare village names: nothing says which office it is, so never shown (deleted if stored).
    assert {"osm.infra:node/9007", "osm.infra:node/9008"} <= ctx.never_public
    # Wedding halls and the road are mis-tags, not security sites: no longer current, not deleted.
    assert "osm.infra:node/9004" not in ctx.never_public
    assert sorted(db.retire_keeps()) == sorted(f"osm.infra:{i}" for i in stored)
    verdicts = {r["element"]: r["verdict"] for r in ctx.stats["left_out_list"]}
    assert verdicts["way/9006"] == verdicts["node/9004"] == "not_infrastructure"


def test_the_hand_checked_list_is_read_from_a_file_outside_the_source(tmp_path):
    f = tmp_path / "osm_infra_reviewed.json"
    f.write_text(json.dumps({k: list(v) for k, v in REVIEWED.items()}))
    assert osm.read_reviewed(f) == REVIEWED
    assert osm.read_reviewed(tmp_path / "missing.json") == {}        # no file: nothing is on the list
    from naqsha.core.config import DATA
    assert osm.INFRA_REVIEWED_FILE == DATA / "review" / "osm_infra_reviewed.json"    # in the data folder, never committed


@pytest.mark.parametrize("entry", [
    {"node/1": ["shown", "why"]},            # a verdict nobody defined
    {"node/1": ["unjudged", " "]},           # no reason
    {"node/1": "unjudged"},                  # not [verdict, why]
    {"place/1": ["unjudged", "why"]},        # not an OpenStreetMap id
])
def test_a_bad_entry_in_the_hand_checked_list_stops_the_load(tmp_path, entry):
    f = tmp_path / "osm_infra_reviewed.json"
    f.write_text(json.dumps(entry))
    with pytest.raises(ValueError):
        osm.read_reviewed(f)


def test_the_example_of_the_hand_checked_list_is_valid_and_holds_no_real_id():
    example = Path(osm.__file__).with_name("osm_infra_reviewed.example.json")
    assert set(osm.read_reviewed(example)) == {"node/1", "way/2"}


def test_no_hand_checked_id_is_written_in_the_source():
    source = Path(osm.__file__).read_text(encoding="utf-8")
    assert "INFRA_REVIEWED = read_reviewed(INFRA_REVIEWED_FILE)" in source
    assert not re.search(r'"(node|way|relation)/\d+":\s*\(\s*"(unjudged|not_infrastructure)"', source)


def test_the_infrastructure_title_promises_only_what_it_holds():
    title = DS["osm.infra"]["title"]
    assert "court" not in title.lower() and "universit" not in title.lower()
    assert "mosques" in title and "border crossings" in title
    m = DS["osm.infra"]["methodology"]
    assert "3 km" in m and "education layer" in m and "No courthouse" in m


# ------------------------------------------------------------------ wording

@pytest.mark.parametrize("ds", ["hot.health", "hot.education", "hot.airports", "hot.places", "osm.infra"])
def test_dataset_texts_are_plain(ds):
    for key in ("title", "methodology", "caveats"):
        text = DS[ds].get(key) or ""
        assert text and "—" not in text and "–" not in text, (ds, key)


# ================================================================== repair round 1 (checkers' findings)

# ------------------------------------------------------------------ R3. a school listed twice counts once

def _ids(features: list[dict]) -> dict[str, str]:
    return osm._mapped_twice(features, "education")


def test_an_unnamed_school_point_inside_unnamed_school_grounds_is_that_school():
    # node/3818372109 inside way/378489792: both amenity=school, neither named.
    twice = _ids([_feature("way/378489792", GROUNDS, amenity="school"),
                  _feature("node/3818372109", _point(65.005, 31.005), amenity="school")])
    assert twice == {"node/3818372109": "way/378489792"}


def test_two_shapes_that_hold_each_other_count_once_and_one_of_them_stays():
    # way/740174206 and way/740174207 each hold the other's point: the larger one is kept, never both dropped.
    small = _feature("way/740174206", _square(65.001, 31.001, 65.008, 31.008), amenity="school", building="yes")
    large = _feature("way/740174207", _square(65.0, 31.0, 65.009, 31.009), amenity="school")
    assert _ids([small, large]) == {"way/740174206": "way/740174207"}


def test_the_named_one_of_a_pair_is_kept():
    # way/1359981718 'Roi Darai Shutal High School' and the unnamed way/1355990151 around it.
    named = _feature("way/1359981718", _square(65.002, 31.002, 65.004, 31.004), amenity="school",
                     name="Roi Darai Shutal High School")
    unnamed = _feature("way/1355990151", GROUNDS, amenity="school")
    assert _ids([named, unnamed]) == {"way/1355990151": "way/1359981718"}


def test_a_feature_with_the_name_of_its_grounds_is_that_site_whatever_its_kind():
    # node/2036014671 is tagged kindergarten but named 'Khurasan University', inside the grounds of that name.
    uni = _feature("way/123172213", GROUNDS, amenity="university", name="Khurasan University")
    kg = _feature("node/2036014671", _point(65.005, 31.005), amenity="kindergarten", name="Khurasan  university")
    assert _ids([uni, kg]) == {"node/2036014671": "way/123172213"}


def test_faculties_other_schools_and_other_kinds_stay_sites_of_their_own():
    uni = _feature("way/199999770", GROUNDS, amenity="university", name="کابل پوهنتون")
    keep = [
        _feature("way/915490579", _square(65.001, 31.001, 65.002, 31.002), amenity="kindergarten",
                 name="Kabul University Kindergarten"),                                  # a named kindergarten
        _feature("node/5210419221", _point(65.005, 31.005), amenity="college", name="Faculty of Engineering"),
        _feature("node/4636516689", _point(65.006, 31.006), amenity="school"),            # unnamed, another kind
    ]
    assert _ids([uni, *keep]) == {}
    # Two schools with different names on one compound are two schools.
    lycee = _feature("way/1359112978", GROUNDS, amenity="school", name="لیسه ایبک")
    other = _feature("node/8852187872", _point(65.005, 31.005), amenity="school", name="لیسه نمیر اول ایبک")
    assert _ids([lycee, other]) == {}


def test_a_site_the_rule_leaves_out_takes_no_part_in_the_pairing():
    academy = _feature("way/1", GROUNDS, amenity="university", name="اکادمی ملی پولیس")
    inside = _feature("node/2", _point(65.005, 31.005), amenity="university")
    assert _ids([academy, inside]) == {}
    assert osm._mapped_twice([academy, inside], "health") == {}


def test_a_building_standing_mostly_on_listed_grounds_is_part_of_them():
    # way/777900822 stands 87% on the grounds of way/777900823 (shapes as in the export of 2 Nov 2026), but its
    # point on the surface falls just outside them.
    grounds = _feature("way/777900823", {"type": "Polygon", "coordinates": [[
        [63.4734297, 34.7949009], [63.4739461, 34.7948342], [63.4738363, 34.7943234], [63.4733118, 34.7943768],
        [63.4734297, 34.7949009]]]}, amenity="school")
    straddling = _feature("way/777900822", {"type": "Polygon", "coordinates": [[
        [63.473535, 34.7945582], [63.473627, 34.7945518], [63.4736108, 34.794396], [63.4732634, 34.7944203],
        [63.4732701, 34.7944842], [63.4735255, 34.7944662], [63.473535, 34.7945582]]]}, building="school")
    mostly_out = _feature("way/9", _square(63.4738, 34.7944, 63.4745, 34.7945), building="school")  # a tenth on it
    parts, _ = osm._site_parts([grounds, straddling, mostly_out], "education")
    assert parts == {"way/777900822"}


def test_the_education_load_skips_a_school_listed_twice_and_says_which_was_kept(tmp_path):
    ctx, db, rows = _load_points(tmp_path, "hot.education", [
        _feature("way/542617973", GROUNDS, amenity="school"),
        _feature("way/366614261", _square(65.002, 31.002, 65.003, 31.003), amenity="school", building="yes"),
        _feature("way/366614263", _square(65.006, 31.006, 65.007, 31.007), amenity="school", building="yes"),
        _feature("node/3", _point(65.004, 31.004), amenity="kindergarten", name="Kindergarten")])
    assert set(rows) == {"way/542617973", "node/3"}
    assert ctx.stats["sites_listed_twice"] == 2
    assert {r["feature"] for r in ctx.stats["sites_listed_twice_list"]} == {"way/366614261", "way/366614263"}
    assert sorted(db.retire_keeps()) == sorted(f"hot.education:{i}" for i in rows)


def test_the_education_texts_describe_the_pairing():
    assert "listed twice" in DS["hot.education"]["methodology"]
    assert "different names" in DS["hot.education"]["methodology"]
    d = IND["edu.facilities_osm"]["description"]
    assert "mapped a second time" in d and "not counted again" in d and "—" not in d


# ------------------------------------------------------------------ R8. a real spelling is not cut off

def _lalpur(value: str, eid: str = "AF0618") -> str | None:
    from naqsha.ingest.framework import fold, squash
    own = {fold("لعل پوره"), squash("لعل پوره"), fold("Lalpura"), squash("Lalpura")}
    return osm._not_its_name(eid, "name:fa", value, {}, own, lambda b: None, set())


def test_lalpurs_dari_spelling_is_kept_after_a_hand_check():
    assert _lalpur("ولسوالی لعل‌پور") is None
    # The keep-list is by unit and by value: the same text on another unit is judged as before.
    assert _lalpur("ولسوالی لعل‌پور", eid="AF9999") == "cut off: one or two letters short of the unit's own name"


def test_a_real_cut_is_still_refused():
    from naqsha.ingest.framework import fold, squash
    own = {fold("گوشته"), squash("گوشته")}
    why = osm._not_its_name("AF0614", "name:fa", "ولسوالی گوشت", {}, own, lambda b: None, set())
    assert why and why.startswith("cut off")


def test_every_kept_spelling_has_a_reason_and_the_method_says_so():
    for (eid, value), why in osm.CUT_OFF_KEPT.items():
        assert re.fullmatch(r"AF\d{4}", eid) and value.strip() == value and why
    assert "checked by hand" in DS["osm.names"]["methodology"]


# ------------------------------------------------------------------ R9. a fallback date is not called a snapshot

class _DayDb:
    def __init__(self, snap, modified):
        self.row = {"snap": snap, "source_modified_at": modified}

    def execute(self, sql, params=None):
        return _Rows([self.row])


def test_derived_osm_figures_name_the_snapshot_only_when_there_is_one():
    from datetime import datetime, timezone

    from naqsha.stats import derive

    ctx = fw.Ctx(conn=None, dataset={"dataset_id": "hot.roads"}, run_id=0, version_id=38)
    snap = derive._osm_period(*derive._osm_day(_DayDb("2026-11-02", None), ctx))
    assert snap["notes"] == "OpenStreetMap as mapped on 2 November 2026 (the snapshot date of the HOT export)."
    filed = derive._osm_period(*derive._osm_day(_DayDb(None, datetime(2026, 11, 2, 7, 4, tzinfo=timezone.utc)), ctx))
    assert filed["period_end"] == date(2026, 11, 2) and "snapshot" not in filed["notes"]
    assert "last changed" in filed["notes"]
    today = derive._osm_period(*derive._osm_day(_DayDb("not a day", None), ctx))
    assert today["period_end"] == date.today() and "snapshot" not in today["notes"] and "computed" in today["notes"]


def test_derived_road_figures_on_the_fallback_path_make_no_snapshot_claim(monkeypatch):
    from datetime import datetime, timezone

    from naqsha.stats import derive

    made: dict[str, fw.Ctx] = {}

    def ctx(conn, dataset_id):
        made[dataset_id] = fw.Ctx(conn=conn, dataset={"dataset_id": dataset_id}, run_id=0, version_id=38)
        return made[dataset_id]

    class Db:
        def execute(self, sql, p=None):
            s = " ".join(sql.split())
            if "ST_Subdivide" in s:
                return _Rows([{"unit": "AF28", "class": "trunk", "km": 10.4}])
            if s.startswith("SELECT entity_id, area_km2"):
                return _Rows([{"entity_id": "AF28", "area_km2": 500}])
            if s.startswith("SELECT validation->>'osm_snapshot'"):
                return _Rows([{"snap": None, "source_modified_at": datetime(2026, 11, 2, 7, 4, tzinfo=timezone.utc)}])
            return _Rows()

    monkeypatch.setattr(derive, "_ctx", ctx)
    monkeypatch.setattr(derive, "_store", lambda c, outputs, period=None: len(c._obs))
    derive.roads(Db())
    for o in made["hot.roads"]._obs:
        assert "snapshot" not in o["notes"] and o["period_end"] == date(2026, 11, 2)


# ------------------------------------------------------------------ R10. closed road ways nobody checked

def test_only_closed_ways_outside_the_checked_list_are_flagged():
    assert len(osm.ROAD_POLYGONS_CHECKED) == 329
    assert osm._unchecked_road_polygons(["way/967214372", "way/27953598"]) == []
    assert osm._unchecked_road_polygons(["way/27953598", "way/5", "way/x"]) == ["way/5", "way/x"]


def _roads_zip(tmp_path, ids: list[str]) -> Path:
    import geopandas as gpd
    import pyogrio
    import shapely

    ring = [(69.0, 34.0), (69.001, 34.0), (69.001, 34.001), (69.0, 34.0)]
    n = len(ids)
    gdf = gpd.GeoDataFrame({"id": ids, "name": [None] * n, "name_en": [None] * n, "name_ps": [None] * n,
                            "name_fa": [None] * n, "highway": ["tertiary"] * n, "surface": [None] * n},
                           geometry=[shapely.Polygon(ring)] * n, crs="EPSG:4326")
    gpkg = tmp_path / "roads.gpkg"
    pyogrio.write_dataframe(gdf, gpkg, layer="roads", driver="GPKG")
    z = tmp_path / "hotosm_afg_roads_gpkg.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("roads.gpkg", gpkg.read_bytes())
    return z


class _NetDb:
    def __init__(self):
        self.rows: list = []

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def copy(self, sql):
        return _Copy(self.rows)

    def execute(self, sql, params=None):
        r = _Rows()
        r.rowcount = len(self.rows) if "INSERT INTO geo.network" in sql else 0
        return r


@pytest.mark.parametrize("ids, unchecked", [(["way/967214372"], None), (["way/967214372", "way/77"], ["way/77"])])
def test_the_road_load_asks_for_a_check_of_a_new_closed_way(tmp_path, monkeypatch, ids, unchecked):
    monkeypatch.setattr(osm, "WORK", tmp_path / "work")
    z = _roads_zip(tmp_path, ids)
    ctx = fw.Ctx(conn=_NetDb(), dataset={"dataset_id": "hot.roads"}, run_id=0,
                 files=[fw.Fetched(path=z, sha256=fw.sha256_file(z))])
    osm.load_hot_lines(ctx)
    assert ctx.stats["closed_ways_kept_as_lines"] == len(ids)     # still kept as lines: a check is asked, not forced
    assert ctx.stats.get("closed_ways_unchecked") == unchecked
    flagged = [f for f in ctx.findings if f["payload"].get("check") == "closed_ways_unchecked"]
    assert len(flagged) == (1 if unchecked else 0)
    if unchecked:
        assert flagged[0]["severity"] == "warning" and flagged[0]["payload"]["ways"] == unchecked


# ------------------------------------------------------------------ R11. a withheld name comes back once corrected

def test_a_corrected_name_is_shown_and_the_entry_reported_as_resolved(tmp_path):
    ctx, _, rows = _load_points(tmp_path, "hot.airports", [
        _feature("node/1042050793", _point(67.0199098, 34.3913697), aeroway="aerodrome", name="Panjab Airstrip")])
    assert rows["node/1042050793"]["name"] == "Panjab Airstrip"
    assert ctx.stats["name_errors_resolved"] == ["hot.airports:node/1042050793"]
    assert "names_withheld" not in ctx.stats


def test_a_name_still_wrong_in_one_tag_keeps_all_names_withheld(tmp_path):
    ctx, _, rows = _load_points(tmp_path, "hot.airports", [
        _feature("node/1042050793", _point(67.0199098, 34.3913697), aeroway="aerodrome", name="مطار بامیان",
                 name_en="Panjab Airstrip")])
    assert (rows["node/1042050793"]["name"], rows["node/1042050793"]["local"]) == (None, None)
    assert "name_errors_resolved" not in ctx.stats


def test_every_name_error_lists_the_wrong_names_and_why():
    for fid, (wrong, why) in osm.NAME_ERRORS.items():
        assert fid.startswith("hot.") and wrong and all(isinstance(w, str) and w for w in wrong) and why


# ------------------------------------------------------------------ R12. names in two scripts, stray marks

@pytest.mark.parametrize("props, en, local", [
    # A stray Arabic shadda at the start of a Latin name (node/9265784317).
    ({"name": "ّIstiqlal High School"}, "Istiqlal High School", None),
    # Two names in one tag, Latin first or second (way/775866994, way/377128303).
    ({"name": "Khvej Ghar South Airport;د خوجه غار ولسووالۍ هوايي ډګر"}, "Khvej Ghar South Airport",
     "د خوجه غار ولسووالۍ هوايي ډګر"),
    ({"name": "د تالقان هوایي ډګر;Taloqan Airport", "name_ps": "د تالقان هوايي ډګر"}, "Taloqan Airport",
     "د تالقان هوايي ډګر"),
    # Several spellings: the first is the main one (node/4411147122).
    ({"name_en": "Bayan Khel;Bian Khel;Bayan Kheyl", "name": "بیان خېل"}, "Bayan Khel", "بیان خېل"),
    # Both scripts side by side in one value, without ';'.
    ({"name_en": "Khas Kunar School خاص کنړ ښوٶنځى"}, "Khas Kunar School", "Khas Kunar School خاص کنړ ښوٶنځى"),
    ({"name": "لیسه عالی بهزادی (Behzadi High School)"}, "Behzadi High School", "لیسه عالی بهزادی (Behzadi High School)"),
    ({"name": "(nawar school)ناور ښوونځۍ"}, "nawar school", "(nawar school)ناور ښوونځۍ"),
    # Accented romanisations are Latin ('ṟ' lies past U+0250).
    ({"name": "Andaṟ", "name_ps": "اندړ"}, "Andaṟ", "اندړ"),
    # An Arabic-script name typed as the English name is the local name, not an English one.
    ({"name_en": "فیصل روغتون"}, None, "فیصل روغتون"),
    # A Latin name typed as the Pashto name is no local name.
    ({"name_ps": "Garm Obeh"}, None, None),
])
def test_english_and_local_names_from_mixed_tags(props, en, local):
    got_en, got_local, names = osm._names(props)
    assert (got_en, got_local) == (en, local)
    assert all(names[k] == v for k, v in props.items())           # the tags themselves are kept as given


def test_accents_of_latin_letters_and_numbers_stay():
    assert osm._clean("Café") == "Café"                 # a combining accent on a Latin letter
    assert osm._clean("Kabulّ") == "Kabul"                     # an Arabic mark after Latin letters
    assert osm._clean("‏کابل‌") == "کابل"                 # invisible marks at the ends
    assert osm._latin_first("10") == "10"                           # a road numbered 10 keeps its number
    assert osm._latin_first("مکتب A") is None                      # one letter is no name


def test_infrastructure_and_lines_read_names_the_same_way(tmp_path):
    el = [{"type": "way", "id": 28429335, "center": {"lat": 32.32, "lon": 65.12},
           "tags": {"waterway": "dam", "name": "بند کجکی", "name:en": "Kajkai Dam;Kajakai Dam;Kajkai"}},
          {"type": "node", "id": 4758856822, "lat": 36.7, "lon": 67.1,
           "tags": {"office": "government", "name:en": "ریاست زراعت"}}]
    _, db, _ = _load_infra(tmp_path, elements=el)
    got = {p[0]: (p[2], p[3]) for p in db.inserted}
    assert got["osm.infra:way/28429335"] == ("Kajkai Dam", "بند کجکی")
    assert got["osm.infra:node/4758856822"] == (None, "ریاست زراعت")


# ------------------------------------------------------------------ round 2. one day for every value of one export

@pytest.mark.parametrize("day", [date(2026, 11, 2), date(2026, 2, 28), date(2027, 1, 31)])
def test_counts_and_derived_lengths_of_one_export_end_on_the_day_their_note_names(day):
    """A count and a road or canal length from the same HOT export share one period, and it ends on the day the
    note names. When the framework also moves the dates of an unchanged value, every row lands on that day."""
    from naqsha.stats import derive

    named = f"as mapped on {day.day} {day:%B %Y} (the snapshot date of the HOT export)."
    count, length = osm._count_period(day, True), derive._osm_period(day, "snapshot")
    for p in (count, length):
        assert (p["period_label"], p["period_start"], p["period_end"]) == (f"{day:%Y-%m}", day.replace(day=1), day)
        assert p["notes"].endswith(named)
        assert p["period_start"] <= p["period_end"]                 # the observation check holds
