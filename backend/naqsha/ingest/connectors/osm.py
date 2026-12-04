"""OpenStreetMap layers: HOT exports (points and line networks) and two small Overpass queries.

OSM features are Tier 4 and stored as 'provisional': they show what volunteers
mapped, not whether a facility operates. Critical-infrastructure policy:
substations, transmission lines, telecom masts, military, police and embassy
locations are never requested or stored.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
import unicodedata
import zipfile
from datetime import date
from pathlib import Path
from typing import Callable

import httpx

from ...stats.indicators import INDICATORS
from ...core.config import CACHE, RAW, USER_AGENT
from ..framework import (Ctx, Fetched, Matcher, assign_nearest_district, check_shrink, connector, ensure_indicators,
                         fold, raw_path, sha256_file, snapshot_json, squash)
from ..sensitive import RULE_ID, drop_stored, names_a_site, sensitive
from .hdx import hdx_fetch

WORK = RAW.parent / "work"
log = logging.getLogger("naqsha.ingest.osm")

POINT_LAYERS = {
    # dataset: (hdx package, zip name, layer)
    "hot.health": ("hotosm_afg_health_facilities", "hotosm_afg_health_facilities_geojson.zip", "health"),
    "hot.education": ("hotosm_afg_education_facilities", "hotosm_afg_education_facilities_geojson.zip", "education"),
    "hot.airports": ("hotosm_afg_airports", "hotosm_afg_airports_geojson.zip", "airport"),
    "hot.places": ("hotosm_afg_populated_places", "hotosm_afg_populated_places_geojson.zip", "place"),
}
PLACE_TYPES = {"city", "town", "village", "hamlet", "suburb", "locality", "isolated_dwelling", "neighbourhood"}
AIRPORT_TYPES = {"aerodrome", "airport", "airstrip"}
# The kinds of education facility HOT's export selects, by amenity or by building (its config.yaml).
EDU_KINDS = {"school", "university", "college", "kindergarten"}
# OpenStreetMap writes one kind of health facility two ways: healthcare=doctor beside amenity=doctors.
HEALTH_SAME_KIND = {"doctor": "doctors"}
# A tag value that is not a word a reader knows, as the words of its OpenStreetMap definition.
HEALTH_KIND_WORDS = {"alternative": "alternative_medicine"}
HEALTH_UNSTATED = "health_facility"     # healthcare=yes, or no kind at all: a health facility of a kind not stated
# Attributes stored under another key because the export's key would label them wrongly. A place's population tag
# has no date and is often decades old: it is an OpenStreetMap tag, not the population (the panel prints
# attrs.population as "Population").
ATTR_KEYS = {"population": "population_osm_undated"}
# Names a source gives wrongly, checked by hand against the export: feature -> (the wrong names, why). The feature
# stays; while it still carries one of these names, none of its names is shown. Once OpenStreetMap names it
# otherwise, its new name is shown and the validation lists it under name_errors_resolved: the entry can go.
NAME_ERRORS = {
    # Checked 30 Nov 2026: an aerodrome node in Panjab (AF1006), with a 693 m runway (way/772867903) and an apron
    # (way/556030228) beside it, is named 'Bamyan Airport' / 'مطار بامیان' (imported from ourairports.com).
    # Bamyan airport is way/553063117 near Bamyan city, 86.6 km away. The Panjab airstrip has no name of its own.
    "hot.airports:node/1042050793": (frozenset({"Bamyan Airport", "مطار بامیان"}),
                                     "the name of Bamyan airport (way/553063117), 86.6 km away; "
                                     "this is a separate airstrip in Panjab"),
}


def _is_latin(s: str | None) -> bool:
    return bool(s) and all(ord(c) < 0x250 for c in s if c.isalpha())


def _text(v: object) -> str | None:
    """A cell of a data frame as text. An empty cell arrives as a float NaN, which is neither empty nor text."""
    return v.strip() or None if isinstance(v, str) else None


def _is_mark(c: str) -> bool:
    """A combining mark or an invisible format character: it has no shape of its own."""
    return unicodedata.category(c) in ("Mn", "Me", "Cf")


def _latin_letter(c: str) -> bool:
    """A Latin letter, with or without accents ('ā', 'ṟ', 'ḩ' as in romanised names like 'Muḩammad')."""
    return c.isalpha() and unicodedata.name(c, "").startswith("LATIN")


def _latin_only(s: str) -> bool:
    """True when every letter of s is Latin. A name with no letters at all (a road numbered '10') counts as
    Latin, as it always did here."""
    return bool(s) and all(_latin_letter(c) for c in s if c.isalpha())


def _other_script(s: str) -> bool:
    """True when s has a letter of another script than Latin (Arabic script for Dari and Pashto)."""
    return any(c.isalpha() and not _latin_letter(c) for c in s)


def _clean(v: object) -> str | None:
    """A name as text, without spaces at its ends and without a mark that has no letter to sit on. A name cannot
    begin with a mark ('ّIstiqlal High School' begins with an Arabic shadda), nor end with an invisible character.
    At the end of a name in Latin letters, a mark from another script (Arabic) is a stray too; an accent that
    belongs to the Latin letters is kept."""
    s = _text(v)
    while s and _is_mark(s[0]):
        s = s[1:].strip()
    while s and unicodedata.category(s[-1]) == "Cf":
        s = s[:-1].strip()
    end = len(s or "")
    while end and _is_mark(s[end - 1]) and ord(s[end - 1]) >= 0x370:
        end -= 1
    if s and end < len(s) and _latin_only(s[:end]):
        s = s[:end].strip()
    return s or None


def _parts(v: object) -> list[str]:
    """The names in one tag. OpenStreetMap separates several values with ';', the first being the main one:
    'Khowst Sin;Khost Sin', or a Latin and an Arabic-script name side by side."""
    return [p for p in map(_clean, v.split(";")) if p] if isinstance(v, str) else []


RUN_EDGE = " /|\\,.:-_"     # what may stand between a Latin and an Arabic-script name written side by side


def _tidy(run: str) -> str:
    """A run of text cut out of a longer name, without separators or a lone bracket at its ends."""
    r = run.strip(RUN_EDGE)
    while r:
        if r[-1] == "(" or (r[-1] == ")" and r.count(")") > r.count("(")):
            r = r[:-1].strip(RUN_EDGE)
        elif r[0] == ")" or (r[0] == "(" and r.count("(") > r.count(")")):
            r = r[1:].strip(RUN_EDGE)
        elif r[0] == "(" and r[-1] == ")" and r[1:-1].count("(") == r[1:-1].count(")"):
            r = r[1:-1].strip(RUN_EDGE)     # '(nawar school)ناور ښوونځۍ': the brackets only set the name apart
        else:
            break
    return r


def _latin_run(part: str) -> str | None:
    """The first stretch in Latin letters of a name written in two scripts side by side ('Hila Hospital شفاخانه
    هیله', 'لیسه عالی بهزادی (Behzadi High School)'), or None. A single letter (a block 'A') is no name."""
    runs: list[list] = [[None, ""]]          # [script of the run's letters, its text]; signs stay with the run
    for c in part:
        k = ("L" if _latin_letter(c) else "N") if c.isalpha() else None
        if k and runs[-1][0] not in (None, k):
            runs.append([k, ""])
        elif k:
            runs[-1][0] = k
        runs[-1][1] += c
    for k, r in runs:
        r = _tidy(r)
        if k == "L" and sum(c.isalpha() for c in r) >= 2:
            return r
    return None


def _latin_first(*tags: object) -> str | None:
    """The English name among these tags, in order: the first name in Latin letters, else the Latin part of the
    first name written in both scripts."""
    parts = [p for t in tags for p in _parts(t)]
    whole = next((p for p in parts if _latin_only(p)), None)
    return whole or next((r for p in parts if _other_script(p) for r in [_latin_run(p)] if r), None)


def _local_first(*tags: object) -> str | None:
    """The first name with letters of another script among these tags, in order: the local (Dari or Pashto) name."""
    return next((p for t in tags for p in _parts(t) if _other_script(p)), None)


def _subtype(layer: str, p: dict) -> str | None:
    if layer == "health":
        # healthcare=yes says only that it is a health facility: the amenity tag, if any, says which kind.
        kind = p.get("healthcare") if p.get("healthcare") not in (None, "", "yes") else p.get("amenity")
        kind = HEALTH_SAME_KIND.get(kind, kind) or HEALTH_UNSTATED
        return HEALTH_KIND_WORDS.get(kind, kind)
    if layer == "education":
        # A feature with no amenity is in the export for its building tag, which then says what it is.
        if p.get("amenity"):
            return p["amenity"]
        return p.get("building") if p.get("building") in EDU_KINDS else "school"
    if layer == "airport":
        a = p.get("aeroway")
        return a if a in AIRPORT_TYPES else None
    if layer == "place":
        pl = p.get("place")
        return pl if pl in PLACE_TYPES else None
    return None


def fetch_hot_points(ctx: Ctx) -> list[Fetched]:
    pkg, name, _ = POINT_LAYERS[ctx.dataset_id]
    return [hdx_fetch(ctx, pkg, "GeoJSON", "GeoJSON", raw_path("hot", name))]


def _names(p: dict) -> tuple[str | None, str | None, dict]:
    """(English name, local name, every name tag). name_latin is not a name: HOT's export makes it from `name`
    letter by letter, without vowels ('shfkhnh nsjy'). It stays among the tags under its own key, and a feature
    with no English name of its own has none; the map then shows its local name.
    A tag can hold several names ('Bayan Khel;Bian Khel', 'Taloqan Airport;د تالقان هوایي ډګر'): the English name
    is the first one in Latin letters, the local name the first one in another script."""
    names = {k: p.get(k) for k in ("name", "name_en", "name_ps", "name_fa", "name_latin") if p.get(k)}
    en = _latin_first(p.get("name_en"), p.get("name"))
    # An Arabic-script name typed into name:en is no English name, but it may be the only name the feature has.
    local = _local_first(p.get("name_ps"), p.get("name_fa"), p.get("name"), p.get("name_en"))
    return en, local, names


SHAPES = ("Polygon", "MultiPolygon")
SITE_SHARE = 0.5    # a building with at least this share of its area on listed grounds stands on those grounds


def _shapes(features: list[dict], layer: str) -> list[tuple[dict, object]]:
    """(properties, shape) of each feature the load would store, as shapely shapes."""
    import shapely
    from shapely.geometry import shape

    rows: list[tuple[dict, object]] = []
    for f in features:
        p, g = f.get("properties") or {}, f.get("geometry")
        if not (g and p.get("id") and _subtype(layer, p)):
            continue
        try:
            rows.append((p, shapely.make_valid(shape(g))))
        except (ValueError, TypeError, KeyError, AttributeError, shapely.errors.GEOSException):
            continue                    # a shape this check cannot read: the load stores it as before
    return rows


def _stored_point(g):
    """The point the load stores for a shape: the point itself, or a point on its surface."""
    return g if g.geom_type == "Point" else g.point_on_surface()


def _site_parts(features: list[dict], layer: str) -> tuple[set[str], set[str]]:
    """OpenStreetMap ids of the features of HOT's education export that are part of another site it lists:
    (parts, in_left_out). Other layers have no such parts: both sets are empty.

    parts        The export lists a school's grounds (amenity=school, college, university or kindergarten) and,
                 as features of their own, the buildings on them (building=school and no amenity). A building
                 whose point lies inside such grounds, or with at least half of its area on them, belongs to that
                 school; it is not another one.
    in_left_out  A feature whose point lies inside the grounds of a site the sensitive-site rule leaves out (a
                 military or police academy) is part of that site, and is left out with it.
    The point is the one the load stores, a point on the surface of the shape. Only a feature with no amenity is
    a part here; a site mapped twice is found by _mapped_twice."""
    from shapely.strtree import STRtree

    if layer != "education":
        return set(), set()
    rows = _shapes(features, layer)
    left_out = [g for p, g in rows if g.geom_type in SHAPES and sensitive(p, layer)]
    grounds = [g for p, g in rows if g.geom_type in SHAPES and p.get("amenity") in EDU_KINDS and not sensitive(p, layer)]
    parts: set[str] = set()
    in_left_out: set[str] = set()
    if not left_out and not grounds:
        return parts, in_left_out
    out_tree = STRtree(left_out) if left_out else None
    grounds_tree = STRtree(grounds) if grounds else None
    for p, g in rows:
        pt = _stored_point(g)
        if out_tree is not None and len(out_tree.query(pt, predicate="within")):
            in_left_out.add(p["id"])
        elif grounds_tree is None or p.get("amenity"):
            continue
        elif len(grounds_tree.query(pt, predicate="within")):
            parts.add(p["id"])
        elif g.geom_type in SHAPES and g.area > 0 and any(
                g.intersection(grounds[i]).area >= SITE_SHARE * g.area
                for i in grounds_tree.query(g, predicate="intersects")):
            parts.add(p["id"])          # its point falls just outside, but it stands on the grounds
    return parts, in_left_out


def _name_keys(p: dict) -> set[str]:
    """A feature's own names (not the export's transliteration), compared without case or extra spaces."""
    return {" ".join(v.split()).casefold() for k in ("name", "name_en", "name_ps", "name_fa")
            if isinstance(v := p.get(k), str) and v.strip()}


def _mapped_twice(features: list[dict], layer: str) -> dict[str, str]:
    """Education sites the export lists twice: {OpenStreetMap id not stored: id of the feature kept for that site}.
    Other layers: empty.

    A school, college, university or kindergarten (an amenity tag) whose point lies inside the grounds of another
    one the export lists is the same site when
      - it carries a name of those grounds, whatever its kind, or
      - it is of the same kind and at most one of the two has a name.
    Of the two, the one kept has a name if only one of them does, else it is the larger shape. A faculty or a
    kindergarten with a name of its own inside a university stays a site of its own, and so do two schools with
    different names on one compound. Grounds and features the sensitive-site rule leaves out take no part."""
    from shapely.strtree import STRtree

    if layer != "education":
        return {}
    rows = [(p, g) for p, g in _shapes(features, layer) if p.get("amenity") and not sensitive(p, layer)]
    grounds = [(p, g) for p, g in rows if g.geom_type in SHAPES and p["amenity"] in EDU_KINDS]
    if not grounds:
        return {}
    tree = STRtree([g for _, g in grounds])

    def rank(p: dict, g) -> tuple:
        return bool(_name_keys(p)), g.area, p["id"]

    twice: dict[str, str] = {}
    for p, g in rows:
        names = _name_keys(p)
        for i in tree.query(_stored_point(g), predicate="within"):
            gp, gg = grounds[i]
            if gp["id"] == p["id"]:
                continue
            own = _name_keys(gp)
            if not (names & own or (p["amenity"] == gp["amenity"] and not (names and own))):
                continue
            (lost, _), (kept, _) = sorted(((p, g), (gp, gg)), key=lambda r: rank(*r))
            twice.setdefault(lost["id"], kept["id"])
    return twice


def _data_day(ctx: Ctx, zip_path: Path) -> tuple[date, bool]:
    """(day of the data, True if that is the export's own snapshot date). The snapshot date is the day the counts
    describe, not the day they were loaded. A version whose export states none falls back to the day the source
    last changed the file, and only then to today."""
    snap = _hot_snapshot(zip_path)
    if snap:
        ctx.stats["osm_snapshot"] = snap
        return date.fromisoformat(snap), True
    r = ctx.conn.execute("SELECT source_modified_at FROM meta.dataset_version WHERE version_id=%s",
                         (ctx.version_id,)).fetchone()
    if r and r["source_modified_at"]:
        return r["source_modified_at"].date(), False
    return date.today(), False


@connector("hot_points", fetch_hot_points)
def load_hot_points(ctx: Ctx) -> None:
    _, _, layer = POINT_LAYERS[ctx.dataset_id]
    zf = zipfile.ZipFile(ctx.file(".zip"))
    data = json.loads(zf.read(next(n for n in zf.namelist() if n.endswith(".geojson"))))
    keep_attrs = ("amenity", "healthcare", "healthcare_speciality", "operator_type", "capacity_persons", "addr_city",
                  "place", "population", "aeroway", "building", "source")
    parts, in_left_out = _site_parts(data["features"], layer)
    twice = _mapped_twice(data["features"], layer)
    with ctx.conn.cursor() as cur:
        cur.execute("CREATE TEMP TABLE _feat_in (feature_id text, subtype text, name text, name_local text, names jsonb,"
                    " attrs jsonb, g text) ON COMMIT DROP")
        seen = set()
        hidden: list[str] = []
        withheld: list[dict] = []
        resolved: list[str] = []
        same_site: list[dict] = []
        with cur.copy("COPY _feat_in FROM STDIN") as cp:
            for f in data["features"]:
                p = f["properties"]
                sub = _subtype(layer, p)
                if not sub or not f.get("geometry"):
                    ctx.stat("skipped")
                    continue
                fid = f"{ctx.dataset_id}:{p['id']}"
                if fid in seen:
                    continue
                if sensitive(p, layer):
                    ctx.stat("excluded_sensitive")
                    hidden.append(fid)
                    continue
                if p["id"] in in_left_out:
                    ctx.stat("excluded_inside_excluded_site")
                    hidden.append(fid)
                    continue
                if p["id"] in parts:
                    # A building on the grounds of a school the export also lists: that school, not another one.
                    ctx.stat("buildings_inside_listed_grounds")
                    continue
                if p["id"] in twice:
                    # The same school listed a second time, inside its own grounds: counted once, as the other.
                    ctx.stat("sites_listed_twice")
                    same_site.append({"feature": p["id"], "kept": twice[p["id"]]})
                    continue
                seen.add(fid)
                en, local, names = _names(p)
                if fid in NAME_ERRORS:
                    wrong, why = NAME_ERRORS[fid]
                    if wrong & {v.strip() for v in (en, local, *names.values()) if isinstance(v, str)}:
                        withheld.append({"feature": fid, "name": en or local, "why": why})
                        en, local, names = None, None, {}
                    else:
                        resolved.append(fid)        # OpenStreetMap now names it otherwise: the entry can go
                # An address that is itself the name of a security site (a city zone called after its
                # police station) is left out; the feature stays.
                attrs = {ATTR_KEYS.get(k, k): p[k] for k in keep_attrs if p.get(k) not in (None, "")
                         and not (k == "addr_city" and names_a_site(p[k], "place"))}
                attrs["osm_id"] = p["id"]
                cp.write_row([fid, sub, en, local, json.dumps(names, ensure_ascii=False),
                              json.dumps(attrs, ensure_ascii=False), json.dumps(f["geometry"])])
        if withheld:
            ctx.stats["names_withheld"] = withheld
        if resolved:
            ctx.stats["name_errors_resolved"] = resolved
        if same_site:
            ctx.stats["sites_listed_twice_list"] = same_site
        cur.execute(
            """INSERT INTO geo.feature (feature_id, layer, subtype, name, name_local, names, attrs, geom, dataset_id,
                 version_id, verification_status, is_current)
               SELECT feature_id, %s, subtype, name, name_local, names, attrs,
                      ST_PointOnSurface(ST_MakeValid(ST_SetSRID(ST_GeomFromGeoJSON(g),4326))), %s, %s, 'provisional', true
               FROM _feat_in
               ON CONFLICT (feature_id) DO UPDATE SET subtype=EXCLUDED.subtype, name=EXCLUDED.name,
                 name_local=EXCLUDED.name_local, names=EXCLUDED.names, attrs=EXCLUDED.attrs, geom=EXCLUDED.geom,
                 version_id=EXCLUDED.version_id, is_current=true""",
            (layer, ctx.dataset_id, ctx.version_id))
        removed = drop_stored(cur, ctx.dataset_id, layer, hidden)
        if removed:
            ctx.stats["removed_sensitive"] = len(removed)
        ctx.never_public.update(hidden, removed)
        ctx.stats["sensitive_rule"] = RULE_ID
        # Features the file no longer has are marked not current. This runs after the upsert and goes by the
        # version stamp, so a feature that is still there is touched once and, if unchanged, leaves no history.
        # A feature this load no longer stores (a building of listed grounds) is marked too: when the same
        # version is loaded again, its rows carry this version's stamp.
        cur.execute("UPDATE geo.feature SET is_current=false WHERE dataset_id=%s AND is_current "
                    "AND (version_id<>%s OR NOT feature_id = ANY(%s))", (ctx.dataset_id, ctx.version_id, sorted(seen)))
        n = cur.execute(
            """UPDATE geo.feature f SET adm2_id=b.entity_id, adm1_id=e.parent_id FROM geo.boundary b
               JOIN geo.entity e USING (entity_id) WHERE f.dataset_id=%s AND f.is_current AND b.is_primary
               AND b.level=2 AND ST_Intersects(b.geom, f.geom)""", (ctx.dataset_id,)).rowcount
        retired = cur.execute("SELECT count(*) n FROM geo.feature WHERE dataset_id=%s AND NOT is_current",
                              (ctx.dataset_id,)).fetchone()["n"]
    ctx.stats.update(features=len(seen), located=n, retired_total=retired)
    # The counts describe OpenStreetMap on the export's snapshot day, not on the day of this load.
    day, is_snapshot = _data_day(ctx, ctx.file(".zip"))
    # Counts per district/province/country as provisional observations (what is mapped, not what exists).
    ind = {"health": "health.facilities_osm", "education": "edu.facilities_osm"}.get(layer)
    if ind:
        ensure_indicators(ctx.conn, [i for i in INDICATORS if i["indicator_id"] == ind])
        rows = ctx.conn.execute(
            """SELECT unit, count(*) n FROM (
                 SELECT adm2_id unit FROM geo.feature WHERE dataset_id=%(d)s AND is_current AND adm2_id IS NOT NULL
                 UNION ALL SELECT adm1_id FROM geo.feature WHERE dataset_id=%(d)s AND is_current AND adm1_id IS NOT NULL
                 UNION ALL SELECT 'AF' FROM geo.feature WHERE dataset_id=%(d)s AND is_current AND adm1_id IS NOT NULL
               ) s GROUP BY unit""", {"d": ctx.dataset_id}).fetchall()
        for r in rows:
            ctx.obs(ind, r["unit"], r["n"], **_count_period(day, is_snapshot))


def _count_period(day: date, is_snapshot: bool) -> dict:
    """Period and labels of a count of features mapped in OpenStreetMap on `day`."""
    when = (f" OpenStreetMap as mapped on {day.day} {day:%B %Y} (the snapshot date of the HOT export)."
            if is_snapshot else "")
    return dict(period_label=f"{day:%Y-%m}", period_start=day.replace(day=1), period_end=day,
                estimate_type="crowdsourced", confidence="low", verification_status="provisional",
                boundary_basis="COD-AB v04 (point in polygon)",
                notes="Features mapped in OpenStreetMap. Completeness varies by area; not an official count." + when)


# ------------------------------------------------------------ line networks

ROAD_CLASSES = {
    # class: zmin (first zoom where the class is drawn from Naqsha tiles)
    "motorway": 5, "trunk": 5, "primary": 6, "secondary": 7, "tertiary": 8, "unclassified": 10, "road": 10,
    "track": 10, "residential": 12, "living_street": 13,
    "trunk_link": 9, "primary_link": 10, "secondary_link": 11, "tertiary_link": 12,
}
WATER_CLASSES = {"river": 6, "canal": 7, "stream": 11}
LINE_LAYERS = {
    "hot.roads": ("hotosm_afg_roads", "GeoPackage", "Geopackage", "hotosm_afg_roads_gpkg.zip", "road"),
    "hot.waterways": ("hotosm_afg_waterways", "GeoJSON", "GeoJSON", "hotosm_afg_waterways_geojson.zip", "waterway"),
}


def fetch_hot_lines(ctx: Ctx) -> list[Fetched]:
    pkg, key, fmt, name, _ = LINE_LAYERS[ctx.dataset_id]
    return [hdx_fetch(ctx, pkg, key, fmt, raw_path("hot", name))]


SNAPSHOT_LINE = re.compile(r"^Snapshot:\s*(\d{4}-\d{2}-\d{2})\s*$", re.M)
SIDE_FILE_MAX = 1 << 20     # README.txt and metadata.json of a HOT export are a few kB; anything larger is not read


def _iso_day(v: object) -> str | None:
    """'2026-11-02' if v is a real calendar day written that way, else None."""
    from datetime import date
    try:
        return date.fromisoformat(v).isoformat() if isinstance(v, str) and len(v) == 10 else None
    except ValueError:
        return None


def _hot_snapshot(zip_path: Path) -> str | None:
    """The day of the OpenStreetMap data in a HOT export: 'oex:snapshot' in its metadata.json, or the
    'Snapshot:' line of its README.txt. None when the export states neither.

    This is the date the figures computed from the export describe, not the day they were computed."""
    with zipfile.ZipFile(zip_path) as zf:
        members = {n.rsplit("/", 1)[-1]: zf.getinfo(n) for n in zf.namelist()}
        meta = members.get("metadata.json")
        if meta and meta.file_size <= SIDE_FILE_MAX:
            try:
                props = json.loads(zf.read(meta)).get("properties")
            except (ValueError, AttributeError):
                props = None
            day = _iso_day(props.get("oex:snapshot")) if isinstance(props, dict) else None
            if day:
                return day
        readme = members.get("README.txt")
        if readme and readme.file_size <= SIDE_FILE_MAX:
            m = SNAPSHOT_LINE.search(zf.read(readme).decode("utf-8", "replace"))
            if m:
                return _iso_day(m.group(1))
    return None


# The closed road ways of the export of 2 Nov 2026 that the road load keeps as lines (_as_road_line), by OpenStreetMap
# way id. All 329 were checked against the OpenStreetMap API on 30 Nov 2026: each is tagged junction=roundabout
# (325) or junction=circular (4), none area=yes. The export has no area or junction column, so the load cannot tell
# a roundabout from a square mapped as a road area: a closed way not on this list is still kept as a line, and a
# review finding names it until it is checked and added here.
ROAD_POLYGONS_CHECKED = frozenset(int(i) for i in """
    27953598 34046097 50884984 110581082 124819927 125847621 138965624 140163523 140377180 140380372 151237541
    151238172 151241866 151241869 151241871 151242438 151244853 151520259 151548502 152258599 154476079
    163745742 163834276 163834281 163834286 163834296 163834297 163834300 170784030 181379079 181379092
    198680947 200228172 200237118 200295405 201346699 201346702 207468420 225451388 225451389 225451391
    225451393 225451395 225451397 225451398 225451400 256334933 256334942 267204082 267204084 276208183
    276210581 276211184 286613457 318280992 318280994 332686627 332686628 337794170 337795027 337827553
    337835044 337835052 338261880 338265792 338378658 338378661 338378663 338378664 338379839 338631681
    338739563 338740437 338793486 338794673 338814835 339798846 339798849 339948936 339948944 340321614
    342608840 342626080 342627243 342638428 342639720 343913553 346023478 347524613 347524614 347556419
    347630342 347657152 347735694 347776664 347776667 347940013 347944609 348033397 350107850 350134779
    350161463 350161464 354673155 355441884 355578841 365869573 373288862 384586076 384586078 386909118
    386915533 386979942 387253557 387874870 388550003 388608917 388612073 388612082 391006498 391391413
    391400605 392727223 394409060 415356136 417404798 421791894 421791902 421791916 421791927 424978742
    424982394 424986053 424986054 425645673 426197085 426377001 428090857 429175821 429175822 429175823
    429175824 429175825 429175826 429175827 429175828 429175829 429175830 429175831 429175833 429175834
    429175835 429175836 429175837 429175894 429175895 429213908 429369259 429398510 429398511 429398512
    429398515 430412183 430412184 430412191 430412192 430446952 430618050 430618051 430618131 430624301
    430651801 430656364 430659641 430849759 430859939 430859944 430874775 430874776 431942053 434868142
    441901943 441903384 484508972 517428516 522576087 526777723 527675751 527678701 529152382 529556343
    534236589 534238432 539722688 539722690 540198474 543629034 552393264 553509802 553540683 553553684
    556037953 565094441 565159691 569440970 570426416 575607498 575712614 578806089 584206846 584817499
    600893271 605098604 611733803 612013311 615295418 615295420 628634330 651195694 651195707 651199585
    651208588 652132481 654233425 657112204 661090833 670533540 672160260 672950773 682437164 682676191
    693782551 699346472 700895681 721149417 722435900 722435905 722435908 722435912 722688729 722692196
    722692208 724028689 727603777 736292538 744765405 745992013 750664695 750664701 753095519 754510509
    754623237 769765653 773653669 773880477 780559774 793845154 797065520 797065521 797065522 797065523
    797065524 797365569 797365570 802326133 805817021 809217043 810357845 813636750 817856571 826517766
    893324681 930241774 930703918 932883852 964421290 967214372 983238062 983238065 993778252 1116585730
    1122159127 1122159132 1181807583 1250558116 1250558119 1252325828 1264590294 1303455194 1303455218
    1308261325 1308261328 1308261330 1308261332 1308261333 1308261334 1324729274 1324738856 1324742077
    1324743453 1324743454 1342068400 1342099121 1343083832 1351869986 1351871266 1351871270 1353708971
    1357825792 1359394686 1365287295 1365287296 1365289349 1374207275 1376182416 1382118638 1390569152
    1411305873 1452462849 1456974815 1457206392 1469300675 1486989028 1486989039 1490611422 1497780732
    1531349099 1551244864 1559006036
""".split())


def _unchecked_road_polygons(kept_as_lines: list[str]) -> list[str]:
    """The closed road ways kept as lines that nobody has checked by hand (not in ROAD_POLYGONS_CHECKED)."""
    return sorted(w for w in kept_as_lines
                  if not (w.startswith("way/") and w[4:].isdigit() and int(w[4:]) in ROAD_POLYGONS_CHECKED))


def _as_road_line(fid: str, geom):
    """A road as a line. The HOT export writes a closed road way as a polygon: in the 2 Nov 2026 export all
    329 such ways in the loaded classes were roundabouts or traffic circles (checked against OpenStreetMap).
    A polygon made from one way, with no hole, is that way's line, so its outline is kept as the road.
    Anything else that is not a line (a point, a shape built from a relation) is no road line and is
    returned unchanged; the load then leaves it out."""
    import shapely
    if fid.startswith("way/") and geom.geom_type == "Polygon" and not geom.interiors and not geom.is_empty:
        return shapely.LineString(geom.exterior.coords)
    return geom


def _extract(zip_path: Path, suffix: str, digest: str) -> Path:
    """Unpack one member of a zip into data/work/<zip name>/<zip hash>/ and return its path.

    The folder is named after the zip's content hash: a different zip (a new download, or an older
    version put back for an approved load) can never be read through a stale extract. Extracts of other
    versions of the same zip are removed; they are rebuilt from the zip on demand."""
    base = WORK / zip_path.stem
    folder = base / digest[:16]
    with zipfile.ZipFile(zip_path) as zf:
        member = next(n for n in zf.namelist() if n.endswith(suffix))
        out = folder / member
        if not out.exists() or out.stat().st_size != zf.getinfo(member).file_size:
            folder.mkdir(parents=True, exist_ok=True)
            zf.extract(member, folder)
    for other in base.iterdir():
        if other.is_dir() and other != folder:
            shutil.rmtree(other, ignore_errors=True)
    return out


@connector("hot_lines", fetch_hot_lines)
def load_hot_lines(ctx: Ctx) -> None:
    import pyogrio
    import shapely

    _, _, _, _, layer = LINE_LAYERS[ctx.dataset_id]
    zipped = next(f for f in ctx.files if f.path.name.endswith(".zip"))
    path = _extract(zipped.path, ".gpkg" if layer == "road" else ".geojson", zipped.sha256)
    attr = "highway" if layer == "road" else "waterway"
    classes = ROAD_CLASSES if layer == "road" else WATER_CLASSES
    cols = ["id", "name", "name_en", "name_ps", "name_fa", attr] + (["surface"] if layer == "road" else [])
    df = pyogrio.read_dataframe(path, columns=cols)
    df = df[df[attr].isin(classes.keys())]
    df = df[df.geometry.notna()]
    geoms = shapely.get_parts(df.geometry.values)  # noqa: F841 (validates geometry types early)
    lines = list(df.geometry.values)
    if layer == "road":
        road_lines = [_as_road_line(str(fid), g) for fid, g in zip(df["id"], lines)]
        turned = [str(fid) for fid, a, b in zip(df["id"], lines, road_lines) if a.geom_type != b.geom_type]
        ctx.stats["closed_ways_kept_as_lines"] = len(turned)
        unchecked = _unchecked_road_polygons(turned)
        if unchecked:
            # Most likely new roundabouts; but a square mapped as a road area would add its outline to the road
            # length. Someone checks them and adds the ids to ROAD_POLYGONS_CHECKED.
            ctx.stats["closed_ways_unchecked"] = unchecked
            ctx.finding("anomaly", "warning",
                        f"{ctx.dataset_id}: {len(unchecked)} closed road way(s) not yet checked by hand are kept as "
                        "road lines; check that each is a roundabout, not a square", check="closed_ways_unchecked",
                        ways=unchecked[:100], checked=len(ROAD_POLYGONS_CHECKED))
        lines = road_lines
    snapshot = _hot_snapshot(zipped.path)
    if snapshot:
        ctx.stats["osm_snapshot"] = snapshot     # derive.py dates the figures computed from this export by it
    with ctx.conn.cursor() as cur:
        cur.execute("CREATE TEMP TABLE _net_in (segment_id text, class text, name text, name_local text, surface text,"
                    " zmin smallint, g bytea) ON COMMIT DROP")
        with cur.copy("COPY _net_in FROM STDIN") as cp:
            for row, wkb in zip(df.itertuples(index=False), shapely.to_wkb(lines)):
                cls = getattr(row, attr)
                name = _text(row.name)
                name_en = _latin_first(row.name_en, name)
                local = _local_first(row.name_ps, row.name_fa, name, row.name_en)
                # A road or canal named after a security site keeps its line and loses that name.
                if any(names_a_site(n) for n in (name, name_en, local, _text(row.name_ps), _text(row.name_fa),
                                                 _text(row.name_en))):
                    ctx.stat("names_hidden")
                    name_en = local = None
                cp.write_row([f"{ctx.dataset_id}:{row.id}", cls, name_en, local,
                              _text(getattr(row, "surface", None)) if layer == "road" else None, classes[cls], wkb])
        cur.execute("UPDATE geo.network SET is_current=false WHERE dataset_id=%s AND is_current", (ctx.dataset_id,))
        n = cur.execute(
            """INSERT INTO geo.network (segment_id, layer, class, name, name_local, surface, geom, length_km, zmin,
                 dataset_id, version_id, is_current)
               SELECT segment_id, %s, class, name, name_local, surface, g2, round((ST_Length(g2::geography)/1000)::numeric, 3),
                      zmin, %s, %s, true
               FROM (SELECT *, ST_Multi(ST_CollectionExtract(ST_SetSRID(ST_GeomFromWKB(g),4326),2)) g2 FROM _net_in) s
               WHERE NOT ST_IsEmpty(g2)
               ON CONFLICT (segment_id) DO UPDATE SET class=EXCLUDED.class, name=EXCLUDED.name,
                 name_local=EXCLUDED.name_local, surface=EXCLUDED.surface, geom=EXCLUDED.geom,
                 length_km=EXCLUDED.length_km, zmin=EXCLUDED.zmin, version_id=EXCLUDED.version_id, is_current=true""",
            (layer, ctx.dataset_id, ctx.version_id)).rowcount
    ctx.stats.update(segments=n, sensitive_rule=RULE_ID, not_lines_left_out=len(df) - n)


# ------------------------------------------------------------ Overpass

OVERPASS = "https://overpass-api.de/api/interpreter"
# Public Overpass servers (all serve the same OpenStreetMap data, ODbL). The one that answered last is asked first.
OVERPASS_MIRRORS = [OVERPASS, "https://overpass.private.coffee/api/interpreter",
                    "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]
# Afghanistan is OpenStreetMap relation 303427; Overpass numbers a relation's area 3600000000 + its id.
# Naming the area by id skips the tag search for the country, which was what timed out at the servers'
# gateways (about 40 s by tag, about 12 s by id, measured on 29 Nov 2026).
AF_AREA = 3600000000 + 303427
# One query per kind. A single union over the whole country was dropped by the public servers
# ("server disconnected"); small queries with a pause between them go through.
INFRA_FILTERS = (
    'nwr["amenity"="townhall"]', 'nwr["office"="government"]', 'nwr["amenity"="courthouse"]',
    'nwr["barrier"="border_control"]', 'nwr["amenity"="marketplace"]', 'nwr["waterway"="dam"]["name"]',
    'nwr["power"="plant"]["name"]', 'nwr["amenity"="university"]',
    'nwr["amenity"="place_of_worship"]["name"]["religion"="muslim"]["building"="mosque"]',
)
INFRA_QUERY = """[out:json][timeout:120];
area({area})->.af;
{filter}(area.af);
out center tags;"""
INFRA_PAUSE = 8   # seconds between queries, to stay inside the public servers' fair-use limits
INFRA_PART_HOURS = 12   # how long a failed run's answers are kept, so the next try asks only for the rest
INFRA_GIVE_UP = 3       # unanswered queries in a row after which a run stops asking
BORDER_POST_M = 250     # a border post this close to a district is placed in it (place_border_posts)
# A barrier=border_control farther than this from the national boundary (COD-AB v04) stands at no crossing: it is
# a control post inside the country, a security site, and is left out like barrier=checkpoint. In the snapshot of
# 29 Nov 2026 the 44 posts at crossings are at most 2.4 km from the line; the one post with no crossing near it
# is 13.7 km from it.
BORDER_POST_MAX_KM = 3.0
# Elements of an Overpass snapshot checked by hand, by OpenStreetMap id: (verdict, why).
#   unjudged            a note or a bare place name stands where the name should be. Nothing says which office it
#                       is, so it is treated like an office with no name: never shown (see load_infra).
#   not_infrastructure  a tagging error: the element is not the public facility its tags say.
# The list is not part of the source code. An id points at one exact place, and some of these elements are left
# out for safety, so each working copy keeps its own list in data/review/osm_infra_reviewed.json (never committed;
# the format is in osm_infra_reviewed.example.json beside this module). Without the file nothing is on the list.
INFRA_VERDICTS = ("unjudged", "not_infrastructure")
INFRA_REVIEWED_FILE = RAW.parent / "review" / "osm_infra_reviewed.json"


def read_reviewed(path: Path) -> dict[str, tuple[str, str]]:
    """The hand-checked list in a file: {"node/123": ["unjudged", "why"], ...}. A bad entry stops the load."""
    if not path.is_file():
        return {}
    reviewed: dict[str, tuple[str, str]] = {}
    for osm_id, entry in json.loads(path.read_text(encoding="utf-8")).items():
        if (not re.fullmatch(r"(node|way|relation)/\d+", osm_id) or not isinstance(entry, list) or len(entry) != 2
                or entry[0] not in INFRA_VERDICTS or not isinstance(entry[1], str) or not entry[1].strip()):
            raise ValueError(f"{path.name}: the entry for {osm_id!r} is not [verdict, why]")
        reviewed[osm_id] = (entry[0], entry[1])
    return reviewed


INFRA_REVIEWED = read_reviewed(INFRA_REVIEWED_FILE)
# A government office named as a wedding hall is a wedding hall: five in Kabul and Pul-e-Khumri were tagged
# government=register_office in the snapshot of 29 Nov 2026.
WEDDING_HALL = re.compile(r"\bwedding\b|عروسی", re.I)



def _overpass(query: str, rounds: int = 2) -> dict:
    """One query. Each public server is tried in turn, with a pause before each further round."""
    import time
    last: Exception | None = None
    for attempt in range(rounds):
        if attempt:
            time.sleep(30)
        for url in list(OVERPASS_MIRRORS):
            try:
                with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=httpx.Timeout(150, connect=20)) as c:
                    r = c.post(url, data={"data": query})
                    r.raise_for_status()
                    data = r.json()
                if not isinstance(data, dict) or not isinstance(data.get("elements"), list):
                    raise ValueError("the answer has no element list")
                if data.get("remark"):
                    # Overpass reports a query that timed out or ran out of memory with HTTP 200 and a
                    # "remark"; the element list is then empty or cut short. That is not the data.
                    raise ValueError(f"incomplete answer: {str(data['remark'])[:160]}")
            except (httpx.HTTPError, ValueError) as exc:
                last = exc
                log.info("Overpass server %s did not answer: %s", url.split("/")[2], str(exc)[:120])
                continue
            if url != OVERPASS_MIRRORS[0]:
                OVERPASS_MIRRORS.remove(url)
                OVERPASS_MIRRORS.insert(0, url)
            return data
    raise RuntimeError(f"Overpass unavailable: {last}")


def _cached_overpass(ctx: Ctx, query: str, name: str) -> list[Fetched]:
    dest = raw_path("osm", name)
    if dest.exists() and not ctx.dataset.get("refresh"):
        return [Fetched(path=dest, sha256=sha256_file(dest), url=OVERPASS)]
    return [snapshot_json(_overpass(query), dest)]


def fetch_infra(ctx: Ctx) -> list[Fetched]:
    import time
    dest = raw_path("osm", "infra.json")
    if dest.exists() and not ctx.dataset.get("refresh"):
        return [Fetched(path=dest, sha256=sha256_file(dest), url=OVERPASS)]
    # All nine queries are needed, and on a bad day the public servers drop a good share of them. Each
    # answer is kept until the set is complete, so a failed run is continued by the next one, not
    # repeated. A query nobody answers is skipped for now; after a few in a row the run stops asking.
    elements: dict[tuple[str, int], dict] = {}
    parts: list[Path] = []
    asked, unanswered, in_a_row, last = False, 0, 0, None
    for flt in INFRA_FILTERS:
        query = INFRA_QUERY.format(area=AF_AREA, filter=flt)
        part = CACHE / "overpass" / f"{hashlib.sha256(query.encode()).hexdigest()[:20]}.json"
        parts.append(part)
        if part.exists() and time.time() - part.stat().st_mtime < INFRA_PART_HOURS * 3600:
            answer = json.loads(part.read_text())
        elif in_a_row >= INFRA_GIVE_UP:
            unanswered += 1
            continue
        else:
            if asked:
                time.sleep(INFRA_PAUSE)
            asked = True
            try:
                answer = _overpass(query, rounds=1)
            except RuntimeError as exc:
                unanswered, in_a_row, last = unanswered + 1, in_a_row + 1, exc
                continue
            in_a_row = 0
            part.parent.mkdir(parents=True, exist_ok=True)
            tmp = part.with_suffix(".part")
            tmp.write_text(json.dumps(answer, ensure_ascii=False))
            tmp.replace(part)
        for el in answer["elements"]:
            elements[(el["type"], el["id"])] = el            # one copy of an object matched by two filters
    if unanswered:
        raise RuntimeError(f"Overpass unavailable for {unanswered} of {len(INFRA_FILTERS)} queries; "
                           f"the answers received are kept for the next try ({last})")
    for part in parts:                                       # complete: the next refresh starts from nothing
        part.unlink(missing_ok=True)
    ordered = [elements[k] for k in sorted(elements)]        # stable order: the same data hashes the same
    return [snapshot_json({"elements": ordered}, dest)]


def _infra_subtype(t: dict) -> str | None:
    if sensitive(t, "infrastructure"):
        return None
    if t.get("waterway") == "dam":
        return "dam"
    if t.get("power") == "plant":
        return "power_plant"
    if t.get("barrier") == "border_control":
        return "border_crossing"
    if t.get("amenity") == "courthouse":
        return "court"
    if t.get("amenity") == "marketplace":
        return "market"
    if t.get("amenity") == "university":
        return "university"
    if t.get("amenity") == "place_of_worship":
        return "mosque"
    if t.get("amenity") == "townhall" or t.get("office") == "government":
        return "government"
    return None


def place_border_posts(cur, dataset_id: str) -> int:
    """Give a border crossing that lies just outside every district the nearest one. Returns how many.

    A border post stands on the border itself, and the boundary file draws that line a few metres to one side
    of where OpenStreetMap has the post. Point-in-polygon then leaves the post with no district, and a point
    with no district is never drawn. Farther out than BORDER_POST_M it stays unplaced: by the boundaries used
    here it is in another country. Only border crossings are placed this way; a school or a village across
    the line is across the line.
    """
    return assign_nearest_district(cur, dataset_id, BORDER_POST_M, subtype="border_crossing")


def _border_km(conn, elements: list[dict]) -> dict[str, float] | None:
    """Distance in km from each barrier=border_control element to the national boundary line (the primary level-0
    boundary, COD-AB v04), by OpenStreetMap id. None when no national boundary is loaded."""
    posts = []
    for el in elements:
        if (el.get("tags") or {}).get("barrier") != "border_control":
            continue
        lat = el.get("lat") or (el.get("center") or {}).get("lat")
        lon = el.get("lon") or (el.get("center") or {}).get("lon")
        if lat is not None and lon is not None:
            posts.append((f"{el['type']}/{el['id']}", float(lon), float(lat)))
    if not posts:
        return {}
    if not conn.execute("SELECT 1 FROM geo.boundary WHERE level=0 AND is_primary LIMIT 1").fetchone():
        return None
    rows = conn.execute(
        """SELECT u.id, ST_Distance(ST_SetSRID(ST_MakePoint(u.lon, u.lat), 4326)::geography, b.line::geography) / 1000 km
           FROM unnest(%s::text[], %s::float8[], %s::float8[]) AS u(id, lon, lat),
                (SELECT ST_Boundary(geom) line FROM geo.boundary WHERE level=0 AND is_primary
                 ORDER BY entity_id LIMIT 1) b""",
        ([p[0] for p in posts], [p[1] for p in posts], [p[2] for p in posts])).fetchall()
    return {r["id"]: float(r["km"]) for r in rows}


def _infra_verdict(osm_id: str, sub: str, tags: dict, border_km: float | None) -> tuple[str, str] | None:
    """Why an element that passed the sensitive-site rule is still not stored as public infrastructure, or None.

    security            a border control far inside the country: a checkpoint, never shown
    unjudged            checked by hand: nothing says which office it is; never shown (INFRA_REVIEWED)
    not_infrastructure  a tagging error (INFRA_REVIEWED, or an office named as a wedding hall)
    elsewhere           a university: hot.education holds the same OpenStreetMap object
    """
    if sub == "border_crossing" and border_km is not None and border_km > BORDER_POST_MAX_KM:
        return "security", f"a border control {border_km:.1f} km inside the national boundary, at no crossing"
    if sub == "university":
        return "elsewhere", "held by hot.education"
    if osm_id in INFRA_REVIEWED:
        return INFRA_REVIEWED[osm_id]
    if sub == "government" and any(WEDDING_HALL.search(v) for k, v in tags.items()
                                   if (k == "name" or k.startswith("name:")) and isinstance(v, str)):
        return "not_infrastructure", "named as a wedding hall"
    return None


@connector("overpass_infra", fetch_infra)
def load_infra(ctx: Ctx) -> None:
    data = json.loads(ctx.file("infra.json").read_text())
    border_km = _border_km(ctx.conn, data.get("elements", []))
    if border_km is None:
        ctx.stats["border_posts_unchecked"] = "no national boundary is loaded"
    with ctx.conn.cursor() as cur:
        before = cur.execute("SELECT count(*) AS n FROM geo.feature WHERE dataset_id=%s AND is_current",
                             (ctx.dataset_id,)).fetchone()["n"]
        loaded = 0
        hidden: list[str] = []          # excluded by the sensitive-site rule
        unjudged: list[str] = []        # offices the rule has nothing to judge by
        reviewed: list[str] = []        # checked by hand: nothing says which office it is (INFRA_REVIEWED)
        stored: list[str] = []
        set_aside: list[dict] = []
        for el in data.get("elements", []):
            t = el.get("tags", {})
            if sensitive(t, "infrastructure"):
                ctx.stat("excluded_sensitive")
                hidden.append(f"osm.infra:{el['type']}/{el['id']}")
                continue
            sub = _infra_subtype(t)
            lat = el.get("lat") or (el.get("center") or {}).get("lat")
            lon = el.get("lon") or (el.get("center") or {}).get("lon")
            if not sub or lat is None:
                ctx.stat("skipped")
                continue
            oid = f"{el['type']}/{el['id']}"
            verdict = _infra_verdict(oid, sub, t, (border_km or {}).get(oid))
            if verdict:
                kind, why = verdict
                ctx.stat(f"left_out_{kind}")
                if kind == "security":
                    hidden.append(f"osm.infra:{oid}")
                elif kind == "unjudged":
                    reviewed.append(f"osm.infra:{oid}")
                if kind != "elsewhere":
                    set_aside.append({"element": oid, "subtype": sub, "verdict": kind, "why": why})
                continue
            named = any(k == "name" or k.startswith("name:") for k in t)
            if sub == "government" and not named and not t.get("government") and t.get("amenity") != "townhall":
                # An office with no name and no stated kind: the rule has nothing to judge it by and the
                # map could not say what it is.
                ctx.stat("skipped_unnamed_office")
                unjudged.append(f"osm.infra:{el['type']}/{el['id']}")
                continue
            en = _latin_first(t.get("name:en"), t.get("name"))
            local = _local_first(t.get("name:ps"), t.get("name:fa"), t.get("name:prs"), t.get("name"), t.get("name:en"))
            names = {k: v for k, v in t.items() if k == "name" or k.startswith("name:")}
            attrs = {k: t[k] for k in ("operator", "plant:source", "plant:output:electricity", "website", "start_date")
                     if k in t and sub in ("power_plant", "dam")}
            if sub == "government" and t.get("government"):
                attrs["government"] = t["government"]        # the kind of office: customs, tax, ministry ...
            attrs["osm_id"] = f"{el['type']}/{el['id']}"
            cur.execute(
                """INSERT INTO geo.feature (feature_id, layer, subtype, name, name_local, names, attrs, geom, dataset_id,
                     version_id, verification_status, is_current)
                   VALUES (%s,'infrastructure',%s,%s,%s,%s,%s,ST_SetSRID(ST_MakePoint(%s,%s),4326),%s,%s,'provisional',true)
                   ON CONFLICT (feature_id) DO UPDATE SET subtype=EXCLUDED.subtype, name=EXCLUDED.name,
                     name_local=EXCLUDED.name_local, names=EXCLUDED.names, attrs=EXCLUDED.attrs, geom=EXCLUDED.geom,
                     version_id=EXCLUDED.version_id, is_current=true""",
                (f"osm.infra:{el['type']}/{el['id']}", sub, en, local, json.dumps(names, ensure_ascii=False),
                 json.dumps(attrs, ensure_ascii=False), lon, lat, ctx.dataset_id, ctx.version_id))
            ctx.stat(sub)
            stored.append(f"osm.infra:{el['type']}/{el['id']}")
            loaded += 1
        if set_aside:
            ctx.stats["left_out_list"] = set_aside
        removed = drop_stored(cur, ctx.dataset_id, "infrastructure", hidden + unjudged + reviewed)
        unnamed = set(unjudged).intersection(removed)
        by_hand = set(reviewed).intersection(removed)
        if len(removed) > len(unnamed) + len(by_hand):
            ctx.stats["removed_sensitive"] = len(removed) - len(unnamed) - len(by_hand)
        if unnamed:
            ctx.stats["removed_unnamed_office"] = len(unnamed)
        if by_hand:
            ctx.stats["removed_reviewed_office"] = len(by_hand)
        ctx.never_public.update(hidden, unjudged, reviewed, removed)
        ctx.stats["sensitive_rule"] = RULE_ID
        check_shrink(ctx, "mapped features", before - len(removed), loaded)
        # Not in the file any more: marked not current (after the upsert, by version stamp; see load_hot_points).
        # So is what this load no longer stores (a university, a tagging error): when the same version is loaded
        # again, its rows carry this version's stamp.
        cur.execute("UPDATE geo.feature SET is_current=false WHERE dataset_id=%s AND is_current "
                    "AND (version_id<>%s OR NOT feature_id = ANY(%s))", (ctx.dataset_id, ctx.version_id, stored))
        cur.execute("""UPDATE geo.feature f SET adm2_id=b.entity_id, adm1_id=e.parent_id FROM geo.boundary b
                       JOIN geo.entity e USING (entity_id) WHERE f.dataset_id=%s AND f.is_current AND b.is_primary
                       AND b.level=2 AND ST_Intersects(b.geom, f.geom)""", (ctx.dataset_id,))
        on_the_line = place_border_posts(cur, ctx.dataset_id)
        if on_the_line:
            ctx.stats["border_posts_placed_by_distance"] = on_the_line


NAMES_QUERY = """[out:json][timeout:180];
area({area})->.af;
rel(area.af)["boundary"="administrative"]["admin_level"~"^(4|5|6)$"];
out tags center;"""


def fetch_names(ctx: Ctx) -> list[Fetched]:
    return _cached_overpass(ctx, NAMES_QUERY.format(area=AF_AREA), "admin_names.json")


PS_TYPE = "ولايت|ولایت|ولسوالۍ|ولسوالی|ولسوالي|ښاروالۍ"       # province, district, municipality
PS_TYPE_WORD = re.compile(rf"\s+(?:{PS_TYPE})$")
PS_TYPE_FIRST = re.compile(rf"^(?:{PS_TYPE})\s+")              # Dari word order: "ولایت جاغوری"
PS_TYPE_ONLY = re.compile(rf"^(?:{PS_TYPE})$")
PS_SCRIPT = re.compile(r"^[\u0600-\u06FF\u200c ]{2,40}$")


def _bare_pashto(name: str | None) -> str | None:
    """'کونړ ولايت' -> 'کونړ', 'د بهارک ولسوالۍ' -> 'بهارک', 'ولایت جاغوری' -> 'جاغوری': the place name
    without the word for its type.

    English and Dari display names carry no "Province" or "District" either. Returns None unless the
    result is plain Arabic-script text, so a mis-tagged value never becomes a display name."""
    n = " ".join((name or "").split())
    m = PS_TYPE_WORD.search(n)
    if m:
        n = n[:m.start()].strip()
        if n.startswith("د "):          # "of X district"
            n = n[2:].strip()
    else:
        n = PS_TYPE_FIRST.sub("", n)
    if PS_TYPE_ONLY.match(n):           # the tag held nothing but "district" or "province"
        return None
    return n if PS_SCRIPT.match(n) else None


LATIN_TYPE_WORD = re.compile(r"\s+(?:district|province)$", re.I)
# Tags in which an OpenStreetMap unit lists other names of its own (each may have a language suffix, and may hold
# several names separated by ';'). A former name that another district still bears is listed here, for example.
OWN_NAME_KEYS = ("alt_name", "old_name", "official_name", "short_name", "loc_name")
DARI_KEYS = ("name:fa", "name:prs")
CUT_OFF_MAX = 2     # a Dari tag this many letters (or fewer) short of a known name of its unit is a cut-off copy
# Dari tags the cut-off rule would refuse that are real names, checked by hand: (unit, tag value) -> why. A spelling
# that differs from the unit's known name only by its last letters looks like a cut-off copy to the rule.
CUT_OFF_KEPT = {
    ("AF0618", "ولسوالی لعل‌پور"): "the Dari spelling of 'Lalpur' ('لعل پوره' is the Pashto-style form); the "
                                     "OpenStreetMap unit lists 'Lalpur' in its alt_name, and COD-AB gives it too",
}


def _bare_name(name: str | None) -> str | None:
    """A name tag without the word for its type, in Arabic script ('بهارک ولسوالۍ' -> 'بهارک') or in Latin
    script ('Bagram District' -> 'Bagram'). None when nothing usable is left."""
    n = " ".join((name or "").split())
    if n and _is_latin(n):
        return LATIN_TYPE_WORD.sub("", n).strip() or None
    return _bare_pashto(n)


def _listed_names(tags: dict) -> set[str]:
    """The names an OpenStreetMap unit lists as other names of its own, as matching keys."""
    out: set[str] = set()
    for k, v in tags.items():
        if k.split(":")[0] in OWN_NAME_KEYS and isinstance(v, str):
            out.update(squash(b) for b in map(_bare_name, v.split(";")) if b)
    return out


def _not_its_name(eid: str, key: str, value: str, known: dict[str, set[str]], own: set[str],
                  resolve: Callable[[str], str | None], listed: set[str]) -> str | None:
    """Why one name tag of the OpenStreetMap unit matched to `eid` is not a name of that unit; None when
    nothing says so.

    The unit itself was matched by name and by place. A single tag can still be wrong at the source: it can
    carry the name of another district (Kohistan in Badakhshan was tagged in Pashto with the name of Baharak
    next to it), or be cut off ('ولسوالی جلال‌آبا'). The check is made against names from the other sources:
      known    matching key -> units at this level that bear that name
      own      the matching keys of eid's own names
      resolve  the unit this name gives inside eid's province, by close spelling as well (Matcher)
      listed   the names the OpenStreetMap unit lists as its own (alt_name, old_name ...)
    A tag is refused when it is another unit's name and not one of eid's, unless the unit lists it as its own;
    and a Dari tag is refused when it is one or two letters short of one of eid's known names, unless it was
    checked by hand and found to be a real spelling (CUT_OFF_KEPT)."""
    b = _bare_name(value)
    if not b:
        return None                                     # nothing to judge by; kept as before
    f, s = fold(b), squash(b)
    if own & {f, s} or s in listed:
        return None
    others = sorted((known.get(f, set()) | known.get(s, set())) - {eid})
    if others:
        return f"the name of {', '.join(others)}"
    hit = resolve(b)
    if hit and hit != eid:
        return f"the name of {hit} in the same province"
    if (eid, value) in CUT_OFF_KEPT:
        return None
    if key in DARI_KEYS and len(s) >= 3 and any(" " not in k and k.startswith(s) and 0 < len(k) - len(s) <= CUT_OFF_MAX
                                                 for k in own):
        return "cut off: one or two letters short of the unit's own name"
    return None


@connector("overpass_names", fetch_names)
def load_names(ctx: Ctx) -> None:
    """Add Pashto/Dari names from OSM where the OSM unit matches a COD unit by name AND by location.

    Every name is stored as an alternative name of its unit. COD-AB has no Pashto, so the Pashto name
    also becomes the unit's display name, marked with this dataset as its origin; a Pashto name from any
    other dataset is never replaced.

    Each name tag is checked on its own first (_not_its_name): a tag that is the name of another unit, or a
    cut-off copy, is not stored, and its unit keeps no Pashto label from it. A label an earlier load took
    from such a tag is removed, so Pashto mode shows the unit's Dari name instead."""
    data = json.loads(ctx.file("admin_names.json").read_text())
    conn = ctx.conn
    before = conn.execute("SELECT count(*) AS n FROM geo.entity_name WHERE dataset_id=%s",
                          (ctx.dataset_id,)).fetchone()["n"]
    conn.execute("DELETE FROM geo.entity_name WHERE dataset_id=%s", (ctx.dataset_id,))
    # Built after the delete: units are matched, and their tags judged, against the names of the other sources
    # only, never against what this dataset stored the last time.
    m = Matcher(conn)
    own: dict[str, set[str]] = {}
    for keys in m.by_level.values():
        for k, ids in keys.items():
            for i in ids:
                own.setdefault(i, set()).add(k)
    refused: list[dict] = []
    ps_refused: set[str] = set()      # units whose Pashto tag was refused
    ps_given: set[str] = set()        # units that got a Pashto label from this file
    for el in data.get("elements", []):
        t = el.get("tags", {})
        c = el.get("center") or {}
        if not c:
            continue
        hit = conn.execute(
            """SELECT b.entity_id, b.level FROM geo.boundary b WHERE b.is_primary AND b.level IN (1,2)
               AND ST_Intersects(b.geom, ST_SetSRID(ST_MakePoint(%s,%s),4326))""", (c["lon"], c["lat"])).fetchall()
        here = {r["level"]: r["entity_id"] for r in hit}
        level = 1 if t.get("admin_level") == "4" else 2
        candidates = [t.get(k) for k in ("name:en", "name", "name:fa", "name:prs", "int_name") if t.get(k)]
        eid = None
        for nm in candidates:
            clean = fold(nm).replace(" province", "").replace(" district", "").replace("ولایت ", "").replace("ولسوالی ", "")
            eid = m.province(clean) if level == 1 else m.district(clean, here.get(1))
            if eid:
                break
        if not eid or (level == 2 and here.get(2) != eid) or (level == 1 and here.get(1) != eid):
            ctx.stat("unmatched")
            continue
        listed = _listed_names(t)
        province = here.get(1)
        resolve = m.province if level == 1 else (lambda b, p=province: m.district(b, p))
        ps_ok = True
        for key, lang in (("name:ps", "ps"), ("name:fa", "prs"), ("name:prs", "prs"), ("name:en", "en")):
            v = t.get(key)
            if not v:
                continue
            why = _not_its_name(eid, key, v.strip(), m.by_level[level], own.get(eid, set()), resolve, listed)
            if why:
                ctx.stat("names_refused")
                refused.append({"relation": el.get("id"), "unit": eid, "tag": key, "value": v.strip(), "why": why})
                ps_ok = ps_ok and key != "name:ps"
                continue
            conn.execute("INSERT INTO geo.entity_name (entity_id, name, lang, name_type, dataset_id) "
                         "VALUES (%s,%s,%s,'alternative',%s) ON CONFLICT DO NOTHING", (eid, v.strip(), lang, ctx.dataset_id))
            ctx.stat(f"names_{lang}")
        display = _bare_pashto(t.get("name:ps")) if ps_ok else None
        if display:
            ps_given.add(eid)
            ctx.stat("pashto_display_names", conn.execute(
                """UPDATE geo.entity SET name_ps=%s, name_ps_dataset=%s
                   WHERE entity_id=%s AND (name_ps IS NULL OR name_ps_dataset=%s) AND name_ps IS DISTINCT FROM %s""",
                (display, ctx.dataset_id, eid, ctx.dataset_id, display)).rowcount)
        elif not ps_ok:
            ps_refused.add(eid)
        ctx.stat(f"matched_l{level}")
    # A label an earlier load took from a tag refused now is removed; Pashto mode then shows the Dari name.
    # A Pashto name from another dataset is never touched.
    for eid in sorted(ps_refused - ps_given):
        ctx.stat("pashto_display_names_removed", conn.execute(
            "UPDATE geo.entity SET name_ps=NULL, name_ps_dataset=NULL WHERE entity_id=%s AND name_ps_dataset=%s",
            (eid, ctx.dataset_id)).rowcount)
    if refused:
        ctx.stats["names_refused_list"] = refused
    check_shrink(ctx, "names", before, conn.execute("SELECT count(*) AS n FROM geo.entity_name WHERE dataset_id=%s",
                                                     (ctx.dataset_id,)).fetchone()["n"])
