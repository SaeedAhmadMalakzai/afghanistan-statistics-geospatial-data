"""Administrative geography: COD-AB (primary), gazetteer name variants,
geoBoundaries and DHS survey regions (alternative versions), OSM names."""
from __future__ import annotations

import difflib
import io
import json
import re
import shutil
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Mapping

import geopandas as gpd
import pandas as pd
from shapely.geometry import MultiPolygon, Polygon, mapping, shape
from shapely.validation import make_valid

from ...core.config import RAW
from ..framework import (Ctx, Fetched, assign_admin, connector, download, fold, get_json, raw_path, sha256_file,
                         squash)
from .hdx import hdx_fetch

LEVEL_KIND = {0: "country", 1: "province", 2: "district"}


def _multi(geom):
    g = make_valid(geom)
    if isinstance(g, Polygon):
        return MultiPolygon([g])
    if isinstance(g, MultiPolygon):
        return g
    polys = [p for p in getattr(g, "geoms", []) if isinstance(p, (Polygon, MultiPolygon))]
    flat = []
    for p in polys:
        flat.extend(p.geoms if isinstance(p, MultiPolygon) else [p])
    return MultiPolygon(flat)


def _wkb(geom) -> bytes:
    return _multi(geom).wkb


# ------------------------------------------------------------------ names
# Pure helpers (no database), shared by the COD-AB and gazetteer loaders.

# Direction marks are never part of a name. Other format characters, such as the zero-width non-joiner, belong to
# a Dari spelling inside a word, so they are only taken off the ends of a name. Written as escapes: ALM, LRM, RLM,
# the bidi embeddings and overrides, the bidi isolates and the BOM.
_DIRECTION_MARKS = re.compile("[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
_SHEET_ERRORS = {"#REF!", "#N/A", "#NAME?", "#VALUE!", "#DIV/0!", "#NULL!", "#NUM!", "#SPILL!", "#CALC!"}
# GSIA labels a province's centre "Provincial Capital (Herat)", "Province Center (Bazarak)" or
# "Kapisa Center (Mahmood Raqi)". The name is the part in brackets.
_CENTRE_LABEL = re.compile(r"^(?:provincial\s+capital|province\s+cent(?:er|re)|[a-z][a-z' -]*\s+cent(?:er|re))\s*"
                           r"\((?P<name>.*)\)$", re.IGNORECASE)
_CENTRE_ONLY = re.compile(r"^(?:provincial\s+capital|province\s+cent(?:er|re))$", re.IGNORECASE)
# GSIA writes Khost's capital 'Provincial Capital (Khost "Matun")': two names, the second in quotes.
_QUOTED_NAME = re.compile(r"^(?P<outer>[^\"“”]+?)\s*[\"“](?P<inner>[^\"“”]+)[\"”]$")
# '<Province> Centre' with no name in brackets (Kapisa Centre, Laghman Centre) only says the district is the
# centre of its province. 'Behsud Centre' is different: it translates the district's own name, Markaz-e-Behsud.
_PLAIN_CENTRE = re.compile(r"^(?P<place>.+?)\s+cent(?:er|re)$", re.IGNORECASE)


def clean_name(value: object) -> str:
    """A name cell as plain text. An empty cell or a spreadsheet error such as '#REF!' gives ''."""
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return ""
    s = _DIRECTION_MARKS.sub("", str(value))
    while s and (s[0].isspace() or unicodedata.category(s[0]) == "Cf"):
        s = s[1:]
    while s and (s[-1].isspace() or unicodedata.category(s[-1]) == "Cf"):
        s = s[:-1]
    return "" if s.upper() in _SHEET_ERRORS else s


def strip_centre_label(name: str) -> str:
    """'Provincial Capital (Herat)' gives 'Herat'. A bare 'Provincial Capital' names nothing and gives ''."""
    m = _CENTRE_LABEL.match(name)
    if m:
        return clean_name(m.group("name"))
    return "" if _CENTRE_ONLY.match(name) else name


def name_parts(value: object) -> list[str]:
    """The names one cell gives. 'Provincial Capital (Herat)' gives ['Herat']; 'Provincial Capital (Khost "Matun")'
    gives ['Khost', 'Matun'], because the quote marks set off a second name, not part of one."""
    name = strip_centre_label(clean_name(value))
    m = _QUOTED_NAME.match(name)
    if m:
        return [n for n in (clean_name(m.group("outer")), clean_name(m.group("inner"))) if n]
    return [name] if name else []


def is_province_centre_label(name: str, province: str) -> bool:
    """True for 'Kapisa Centre' on a district of Kapisa: a label for the province's centre, not a name."""
    m = _PLAIN_CENTRE.match(name)
    return bool(m and province and fold(m.group("place")) == fold(province))


@dataclass(frozen=True)
class Lineage:
    """What a gazetteer's adm2_pcode_old says about each current district."""
    former_pcode: dict[str, str] = field(default_factory=dict)            # renumbered: unit -> its own older pcode
    split_from: dict[str, tuple[str, str]] = field(default_factory=dict)  # unit -> (pcode, name) it was split from


LINEAGE_KEYS = ["former_pcode", "split_from", "split_from_name"]


def read_lineage(rows: Iterable[Mapping]) -> Lineage:
    """adm2_pcode_old gives the district a unit's area belonged to before.

    When that is another district that still exists, the unit was split from it, and adm2_name_old is the name of
    that other district, not a name of this unit. Only two units that each give the other's pcode were renumbered
    (AF2506 and AF2507 in the 2026 files). An older pcode that no current unit holds is a plain renumbering."""
    old: dict[str, str] = {}
    old_name: dict[str, str] = {}
    for r in rows:
        pcode = clean_name(r.get("adm2_pcode"))
        if pcode:
            old[pcode] = clean_name(r.get("adm2_pcode_old"))
            old_name[pcode] = clean_name(r.get("adm2_name_old"))
    former: dict[str, str] = {}
    split: dict[str, tuple[str, str]] = {}
    for pcode, before in old.items():
        if not before or before == pcode:
            continue
        if before in old and old[before] != pcode:
            split[pcode] = (before, old_name[pcode])
        else:
            former[pcode] = before
    return Lineage(former, split)


def lineage_attrs(pcode: str, lineage: Lineage) -> dict:
    if pcode in lineage.split_from:
        parent, name = lineage.split_from[pcode]
        return {"split_from": parent, "split_from_name": name} if name else {"split_from": parent}
    if pcode in lineage.former_pcode:
        return {"former_pcode": lineage.former_pcode[pcode]}
    return {}


def is_parent_name(pcode: str, name: str, lineage: Lineage) -> bool:
    """True when `name` is the name of the district this unit was split from (COD-AB's adm2_ref_name is the
    gazetteer's adm2_name_old, so for a split unit it names the other district)."""
    parent = lineage.split_from.get(pcode)
    return bool(parent and name and parent[1] and fold(name) == fold(parent[1]))


# Name columns of the gazetteer's afg_admin2 sheet, the name type each is stored as, and the pcode column paired with it.
VARIANT_COLUMNS = (("adm2_name_old", "former", None), ("adm2_name_gsia", "source_variant", "adm2_pcode_gsia"),
                   ("adm2_name_arazi", "source_variant", "adm2_pcode_arazi"), ("adm2_ref_name", "alternative", None),
                   ("adm2_ref_name1", "alternative", None))


def _unit_names(row: Mapping, lineage: Lineage) -> list[str]:
    """The names a gazetteer row gives its own district (for comparing spellings)."""
    pcode = clean_name(row.get("adm2_pcode"))
    out = [clean_name(row.get(c)) for c in ("adm2_name", "adm2_ref_name", "adm2_ref_name1")]
    if pcode not in lineage.split_from:
        out.append(clean_name(row.get("adm2_name_old")))
    for col, _, pcol in VARIANT_COLUMNS:
        if pcol and clean_name(row.get(pcol)) == pcode:
            out.extend(name_parts(row.get(col)))
    return [n for n in out if n]


def _likeness(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, squash(a), squash(b)).ratio()


def names_other_unit(name: str, row: Mapping, paired_pcode: str, units: Mapping[str, Mapping],
                     lineage: Lineage) -> bool:
    """True when a GSIA or ARAZI name, given with the pcode of another current district, spells that district.

    ARAZI gives temporary districts the name and pcode of the district they were split from (Zerekoh: 'Shendand',
    AF3214). In a few provinces its pcodes are only numbered differently and the name still spells the unit itself
    (Chahi: 'Chahe', AF2117). The name goes with whichever of the two districts it spells more closely."""
    pcode = clean_name(row.get("adm2_pcode"))
    if not paired_pcode or paired_pcode == pcode or paired_pcode not in units:
        return False
    own = max((_likeness(name, n) for n in _unit_names(row, lineage)), default=0.0)
    other = max((_likeness(name, n) for n in _unit_names(units[paired_pcode], lineage)), default=0.0)
    return other >= own


def gazetteer_names(row: Mapping, units: Mapping[str, Mapping], lineage: Lineage) -> list[tuple[str, str]]:
    """The (name, name type) pairs one afg_admin2 row gives its own district.

    Left out: empty cells and spreadsheet errors; a name that differs from the unit's official name (COD-AB stores
    that) or from a name already kept only in capitals, spaces or punctuation, since search and matching treat those
    as the same name; the name of the district the unit was split from; a GSIA or ARAZI name that spells another
    current district; a '<Province> Centre' label; and a part of a two-name cell such as 'Khost "Matun"' that another
    column of the row gives on its own (it is stored from that column)."""
    pcode = clean_name(row.get("adm2_pcode"))
    official = clean_name(row.get("adm2_name"))
    province = clean_name(row.get("adm1_name"))
    split = pcode in lineage.split_from
    out: list[tuple[str, str]] = []
    for col, ntype, pcol in VARIANT_COLUMNS:
        if col == "adm2_name_old" and split:
            continue
        parts = name_parts(row.get(col))
        for name in parts:
            if fold(name) == fold(official) or any(fold(name) == fold(n) for n, _ in out):
                continue
            if len(parts) > 1 and _given_alone(name, row, col, split):
                continue
            if is_province_centre_label(name, province):
                continue
            if pcol and names_other_unit(name, row, clean_name(row.get(pcol)), units, lineage):
                continue
            out.append((name, ntype))
    return out


def _given_alone(name: str, row: Mapping, col: str, split: bool) -> bool:
    """True when another name column of the row gives `name` as its whole value."""
    for other, _, _ in VARIANT_COLUMNS:
        if other == col or (other == "adm2_name_old" and split):
            continue
        given = name_parts(row.get(other))
        if len(given) == 1 and fold(given[0]) == fold(name):
            return True
    return False


def _lang(name: str) -> str:
    return "prs" if any("\u0600" <= ch <= "\u06ff" for ch in name) else "en"


# Dari names the COD-AB file gives to the wrong unit, left out while the file still gives exactly that value.
# AF0901 Pul-e-Khumri: COD-AB v04 (every layer, and the COD-PS gazetteer) gives it بغلان مرکزی, which the same file
# gives as the Dari name of AF0905 Baghlan-e-Markazi, its neighbour in Baghlan ('Baghlan-e-Markazi' is that name
# written in Latin letters). GSIA's 1405 population table writes the provincial capital پلخمری.
WRONG_DARI_NAMES = {"AF0901": "بغلان مرکزی"}


def dari_name(pcode: str, value: object) -> str | None:
    name = clean_name(value)
    if not name or WRONG_DARI_NAMES.get(pcode) == name:
        return None
    return name


def source_area_attr(given: object, measured_km2: float | None) -> dict:
    """The file's area_sqkm under a key that says its unit.

    COD-AB v04 gives the 34 provinces in square metres under that column name; the country and the districts are in
    km². The unit is told from the area measured on the boundary itself. The value is kept as the file gives it."""
    if given is None or pd.isna(given):
        return {}
    value = float(given)
    if not measured_km2 or measured_km2 <= 0:
        return {"source_area_unit_unclear": value}
    ratio = value / float(measured_km2)
    if 0.5 <= ratio <= 2:
        return {"source_area_sqkm": value}
    if 5e5 <= ratio <= 2e6:
        return {"source_area_m2": value}
    return {"source_area_unit_unclear": value}


CAPITAL_SUBTYPE = {0: "national_capital", 1: "province_capital", 2: "district_center"}


def capital_subtype(adm_p_lvl: object) -> str:
    """COD-AB's adm_p_lvl: 0 is the national capital (Kabul), 1 a province capital, 2 a district centre."""
    lvl = int(adm_p_lvl)
    return CAPITAL_SUBTYPE.get(lvl, f"level_{lvl}_center")


def stored_rows(stats: Mapping[str, object], keys: Iterable[str]) -> int:
    """The rows a geographic load stored, from its count stats. The framework saves stats['rows'] as the version's
    row count, which the Sources page shows for a dataset with no statistics."""
    return sum(v for k in keys if isinstance(v := stats.get(k, 0), int))


# ------------------------------------------------------------------ COD-AB

def fetch_codab(ctx: Ctx) -> list[Fetched]:
    return [hdx_fetch(ctx, "cod-ab-afg", "geojson", "geojson", raw_path("cod_ab", "afg_admin_boundaries.geojson.zip")),
            hdx_fetch(ctx, "cod-ab-afg", "xlsx", "xlsx", raw_path("cod_ab", "afg_admin_boundaries.xlsx"))]


_GZT_MEMBER = re.compile(r"(?:^|/)afg_admin2_gzt[^/]*\.csv$", re.IGNORECASE)
LINEAGE_COLUMNS = frozenset({"adm2_pcode", "adm2_pcode_old", "adm2_name_old"})


def gazetteer_member(names: Iterable[str]) -> str | None:
    """The gazetteer CSV inside a COD-AB zip: afg_admin2_gzt.csv, or a renamed or moved file of that name."""
    found = [n for n in names if _GZT_MEMBER.search(n)]
    if not found:
        return None
    return min(found, key=lambda n: (Path(n).name.lower() != "afg_admin2_gzt.csv", n))


def _zip_lineage(z: Path) -> Lineage | None:
    """The lineage columns of the gazetteer that comes inside the COD-AB zip (afg_admin2_gzt.csv)."""
    with zipfile.ZipFile(z) as zf:
        member = gazetteer_member(zf.namelist())
        if member is None:
            return None
        text = zf.read(member).decode("utf-8-sig")
    df = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False)
    if not LINEAGE_COLUMNS <= set(df.columns):
        return None
    return read_lineage(df.to_dict("records"))


def older_name_use(pcode: str, ref: str, official: str, lineage: Lineage | None) -> str:
    """What load_codab does with a district's adm2_ref_name: 'store' it as an alternative name, leave it out as the
    'parent' district's name (counted in the run stats), or 'skip' it (empty, or nothing to add).

    Without lineage, a ref name cannot be told from a parent's name, so only one that repeats the official name is
    stored. AF3014 Nahr-e-Saraj gives the name of the district it was split from, which is also its own official
    name: nothing to add, and no name of another district is left out."""
    if not ref:
        return "skip"
    if lineage is not None and is_parent_name(pcode, ref, lineage):
        return "skip" if fold(ref) == fold(official) else "parent"
    if lineage is not None or fold(ref) == fold(official):
        return "store"
    return "skip"


def lineage_from_attrs(rows: Iterable[Mapping]) -> Lineage | None:
    """The lineage the codps.gazetteer load recorded on the districts (geo.entity attrs). None when it recorded none,
    for example before the gazetteer was ever loaded."""
    former: dict[str, str] = {}
    split: dict[str, tuple[str, str]] = {}
    for r in rows:
        if r.get("split_from"):
            split[r["entity_id"]] = (r["split_from"], r.get("split_from_name") or "")
        elif r.get("former_pcode"):
            former[r["entity_id"]] = r["former_pcode"]
    return Lineage(former, split) if former or split else None


def no_gazetteer_title(dataset_id: str, from_gazetteer: bool) -> str:
    """The review item filed when the COD-AB zip has no gazetteer CSV to tell which districts were split."""
    head = f"{dataset_id}: the zip has no afg_admin2_gzt.csv with the older pcode columns, so "
    if from_gazetteer:
        return head + "the districts split from another district were taken from the last codps.gazetteer load"
    return head + ("the districts split from another district are unknown and older names were stored only where "
                   "they repeat the official name")


@connector("codab", fetch_codab)
def load_codab(ctx: Ctx) -> None:
    z = ctx.file(".geojson.zip")
    conn = ctx.conn
    vid = ctx.version_id
    layers = {lvl: gpd.read_file(f"/vsizip/{z}/afg_admin{lvl}.geojson").to_crs(4326) for lvl in (0, 1, 2)}
    lineage = _zip_lineage(z)
    if lineage is None:
        # Without it every older name would look like the unit's own. The codps.gazetteer load records the same
        # lineage on the districts, so that is used; the run's statistics say so either way.
        ctx.stat("no_gazetteer_in_zip")
        lineage = lineage_from_attrs(conn.execute(
            "SELECT entity_id, attrs->>'split_from' split_from, attrs->>'split_from_name' split_from_name, "
            "attrs->>'former_pcode' former_pcode FROM geo.entity "
            "WHERE level = 2 AND attrs ?| array['split_from', 'former_pcode']").fetchall())
        ctx.stats["lineage_from"] = "codps.gazetteer" if lineage is not None else "none"
        ctx.finding("anomaly", "warning", no_gazetteer_title(ctx.dataset_id, lineage is not None),
                    split_units=len(lineage.split_from) if lineage is not None else 0)
    tol = {0: 0.01, 1: 0.004, 2: 0.0015}
    # This load gives every name of this dataset again, so a name a corrected rule no longer gives is gone.
    conn.execute("DELETE FROM geo.entity_name WHERE dataset_id = %s", (ctx.dataset_id,))
    for lvl in (0, 1, 2):
        gdf = layers[lvl]
        measured_km2 = gdf.geometry.to_crs(6933).area / 1e6      # equal-area, only to tell the unit of area_sqkm
        for idx, r in gdf.iterrows():
            pcode = r[f"adm{lvl}_pcode"]
            eid = pcode
            parent = None if lvl == 0 else r[f"adm{lvl - 1}_pcode"]
            attrs = {k: r.get(k) for k in ("regionname_en", "regioncode", "region_name1", "version", "valid_on",
                                            "adm2_ref_name", "unittype") if k in r and pd.notna(r.get(k))}
            attrs.update(source_area_attr(r.get("area_sqkm"), measured_km2[idx]))
            adm_type = r.get("unittype") if lvl == 2 else ("Province" if lvl == 1 else "Country")
            name_prs = dari_name(eid, r.get(f"adm{lvl}_name1"))
            if name_prs is None and clean_name(r.get(f"adm{lvl}_name1")):
                ctx.stat("dari_name_left_out")
            geom = _wkb(r.geometry)
            conn.execute(
                """INSERT INTO geo.entity (entity_id, level, kind, parent_id, pcode, name_en, name_prs, adm_type,
                       attrs, dataset_id, version_id, confidence, verification_status, valid_from, last_verified_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'high','verified',%s, now())
                   ON CONFLICT (entity_id) DO UPDATE SET level=EXCLUDED.level, kind=EXCLUDED.kind,
                     parent_id=EXCLUDED.parent_id, name_en=EXCLUDED.name_en, name_prs=EXCLUDED.name_prs,
                     adm_type=EXCLUDED.adm_type, dataset_id=EXCLUDED.dataset_id,
                     attrs=EXCLUDED.attrs || jsonb_strip_nulls(jsonb_build_object(      -- set by the gazetteer
                       'former_pcode', geo.entity.attrs->'former_pcode', 'split_from', geo.entity.attrs->'split_from',
                       'split_from_name', geo.entity.attrs->'split_from_name')),
                     version_id=EXCLUDED.version_id, valid_from=EXCLUDED.valid_from, last_verified_at=now()""",
                (eid, lvl, LEVEL_KIND[lvl], parent, pcode, r[f"adm{lvl}_name"], name_prs,
                 adm_type, json.dumps(attrs, default=str), ctx.dataset_id, vid, str(r.get("valid_on"))[:10] or None))
            conn.execute(
                """INSERT INTO geo.boundary (entity_id, dataset_id, version_id, level, source_code, source_name,
                       valid_on, is_primary, geom)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,true, ST_Multi(ST_GeomFromWKB(%s,4326)))
                   ON CONFLICT (dataset_id, source_code) DO UPDATE SET geom=EXCLUDED.geom, version_id=EXCLUDED.version_id,
                     source_name=EXCLUDED.source_name, valid_on=EXCLUDED.valid_on, entity_id=EXCLUDED.entity_id""",
                (eid, ctx.dataset_id, vid, lvl, pcode, r[f"adm{lvl}_name"], str(r.get("valid_on"))[:10] or None, geom))
            official = clean_name(r.get(f"adm{lvl}_name"))
            names = [(official, "en", "official"), (name_prs or "", "prs", "official")]
            ref = clean_name(r.get("adm2_ref_name")) if lvl == 2 else ""
            # adm2_ref_name is the unit's older name. For a unit split from another district that still exists,
            # it is that district's name, so it is not stored as a name of this unit (attrs keep it as given).
            use = older_name_use(eid, ref, official, lineage)
            if use == "parent":
                ctx.stat("parent_name_left_out")
            elif use == "store":
                names.append((ref, "en", "alternative"))
            for name, lang, ntype in names:
                if name:
                    conn.execute("INSERT INTO geo.entity_name (entity_id, name, lang, name_type, dataset_id) "
                                 "VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                                 (eid, name, lang, ntype, ctx.dataset_id))
            ctx.stat(f"adm{lvl}")
        conn.execute(
            """UPDATE geo.boundary SET area_km2 = round((ST_Area(geom::geography)/1e6)::numeric, 2),
                   geom_low = ST_Multi(ST_CollectionExtract(ST_MakeValid(ST_SimplifyPreserveTopology(geom, %s)), 3))
               WHERE dataset_id = %s AND level = %s""", (tol[lvl], ctx.dataset_id, lvl))
    conn.execute(
        """UPDATE geo.entity e SET area_km2 = b.area_km2, centroid = ST_PointOnSurface(b.geom),
               bbox = Box2D(b.geom)
           FROM geo.boundary b WHERE b.entity_id = e.entity_id AND b.is_primary""")
    # The national capital, province capitals and district centres as point features (labels, search).
    caps = gpd.read_file(f"/vsizip/{z}/afg_admincapitals.geojson").to_crs(4326)
    for _, r in caps.iterrows():
        if r.geometry is None:
            continue
        adm2 = clean_name(r.get("adm2_pcode"))
        conn.execute(
            """INSERT INTO geo.feature (feature_id, layer, subtype, name, name_local, geom, dataset_id, version_id,
                   verification_status, attrs)
               VALUES (%s,'admin_center',%s,%s,%s,ST_SetSRID(ST_GeomFromWKB(%s),4326),%s,%s,'verified',%s)
               ON CONFLICT (feature_id) DO UPDATE SET name=EXCLUDED.name, name_local=EXCLUDED.name_local,
                 geom=EXCLUDED.geom, version_id=EXCLUDED.version_id, subtype=EXCLUDED.subtype, attrs=EXCLUDED.attrs""",
            (f"codab:cap:{r['loc_pcode']}:{r['adm_p_lvl']}", capital_subtype(r["adm_p_lvl"]),
             r["name"], dari_name(adm2, r.get("name_1")), r.geometry.wkb, ctx.dataset_id, ctx.version_id,
             json.dumps({"loc_pcode": r["loc_pcode"], "adm_p_lvl": int(r["adm_p_lvl"]),
                         "adm1_pcode": clean_name(r.get("adm1_pcode")) or None, "adm2_pcode": adm2 or None})))
        ctx.stat("capitals")
    assign_admin(conn, "geo.feature", ctx.version_id)
    # A centre belongs to the unit the file names for it. Four district centres lie just outside their own district's
    # outline (by 60 m to 1.9 km); the place they fall in is only the fallback for a centre without a known code.
    ctx.stats["capitals_placed_by_file_code"] = conn.execute(
        """UPDATE geo.feature f SET adm2_id = e.entity_id, adm1_id = e.parent_id
           FROM geo.entity e
           WHERE f.dataset_id = %s AND f.version_id = %s AND f.layer = 'admin_center'
             AND e.entity_id = f.attrs->>'adm2_pcode' AND e.level = 2
             AND (f.adm2_id IS DISTINCT FROM e.entity_id OR f.adm1_id IS DISTINCT FROM e.parent_id)""",
        (ctx.dataset_id, ctx.version_id)).rowcount
    # The Sources page shows a version's row count when a dataset has no statistics: units plus centre points.
    ctx.stats["rows"] = stored_rows(ctx.stats, ("adm0", "adm1", "adm2", "capitals"))


# ---------------------------------------------------------------- gazetteer

def fetch_gazetteer(ctx: Ctx) -> list[Fetched]:
    return [hdx_fetch(ctx, "cod-ps-afg", "gazetteer", "xlsx", raw_path("cod_ps", "afg_gazetteer_202608.xlsx"))]


@connector("codps_gazetteer", fetch_gazetteer)
def load_gazetteer(ctx: Ctx) -> None:
    path = ctx.file(".xlsx")
    conn = ctx.conn
    known = {r["entity_id"] for r in conn.execute("SELECT entity_id FROM geo.entity")}
    rows = pd.read_excel(path, sheet_name="afg_admin2").to_dict("records")
    units = {clean_name(r.get("adm2_pcode")): r for r in rows}
    lineage = read_lineage(rows)
    # This load gives every name of this dataset again, so a name a corrected rule no longer gives is gone.
    conn.execute("DELETE FROM geo.entity_name WHERE dataset_id = %s", (ctx.dataset_id,))
    for r in rows:
        eid = clean_name(r.get("adm2_pcode"))
        if eid not in known:
            ctx.stat("unknown_pcode")
            continue
        for name, ntype in gazetteer_names(r, units, lineage):
            conn.execute("INSERT INTO geo.entity_name (entity_id, name, lang, name_type, dataset_id) "
                         "VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING", (eid, name, _lang(name), ntype, ctx.dataset_id))
            ctx.stat("names")
        # A renumbered unit keeps its older pcode; a split unit records the district it was split from.
        extra = json.dumps(lineage_attrs(eid, lineage))
        conn.execute("UPDATE geo.entity SET attrs = (attrs - %s::text[]) || %s::jsonb WHERE entity_id = %s "
                     "AND attrs IS DISTINCT FROM (attrs - %s::text[]) || %s::jsonb",
                     (LINEAGE_KEYS, extra, eid, LINEAGE_KEYS, extra))
        if eid in lineage.former_pcode:
            ctx.stat("pcode_changes")
        if eid in lineage.split_from:
            ctx.stat("split_from")
    conn.execute("UPDATE geo.entity SET attrs = attrs - %s::text[] WHERE attrs ?| %s::text[] "
                 "AND NOT (entity_id = ANY(%s::text[]))", (LINEAGE_KEYS, LINEAGE_KEYS, sorted(units)))
    ctx.stats["rows"] = stored_rows(ctx.stats, ("names",))


# ------------------------------------------------- alternative boundary sets

def match_counts(ious: Mapping[str, float | None], groups: Mapping[str, str]) -> dict[str, dict[str, int]]:
    """Per group (a survey), how many units match COD-AB closely, differ in outline, or have no counterpart."""
    out: dict[str, dict[str, int]] = {}
    for code, group in groups.items():
        if code not in ious:
            continue
        iou = ious[code]
        c = out.setdefault(group, {"n": 0, "same": 0, "differs": 0, "unmatched": 0})
        c["n"] += 1
        if iou is not None and iou >= 0.95:
            c["same"] += 1
        elif iou is not None and iou >= 0.5:
            c["differs"] += 1
        else:
            c["unmatched"] += 1
    return dict(sorted(out.items()))


def match_title(dataset_id: str, level: int, per_group: Mapping[str, Mapping[str, int]]) -> str:
    parts = [f"{g}: {c['differs']} of {c['n']} units differ and {c['unmatched']} have no COD-AB v04 counterpart"
             for g, c in per_group.items()]
    return f"{dataset_id} level {level}, counted per survey. " + "; ".join(parts)


def _match_versions(ctx: Ctx, level: int, groups: Mapping[str, str] | None = None) -> None:
    """Match an alternative boundary set to COD-AB by intersection-over-union.

    groups: source_code -> survey. Given, the counts are made per survey, because two surveys can share the same
    outlines and a single total would count each outline more than once."""
    ctx.conn.execute(
        """WITH pairs AS (
             SELECT a.boundary_id, p.entity_id,
                    ST_Area(ST_Intersection(a.geom, p.geom)::geography) /
                    NULLIF(ST_Area(ST_Union(a.geom, p.geom)::geography), 0) AS iou
             FROM geo.boundary a JOIN geo.boundary p
               ON p.is_primary AND p.level = %s AND ST_Intersects(a.geom, p.geom)
             WHERE a.dataset_id = %s AND a.level = %s),
           best AS (SELECT DISTINCT ON (boundary_id) boundary_id, entity_id, iou FROM pairs ORDER BY boundary_id, iou DESC)
           UPDATE geo.boundary b SET match_iou = round(best.iou::numeric, 4),
             entity_id = CASE WHEN best.iou >= 0.5 THEN best.entity_id END,
             match_note = CASE WHEN best.iou >= 0.95 THEN 'same unit'
                               WHEN best.iou >= 0.5 THEN 'same unit, boundary differs'
                               ELSE 'no counterpart in COD-AB v04 (split, merged or redrawn)' END
           FROM best WHERE b.boundary_id = best.boundary_id""",
        (level, ctx.dataset_id, level))
    rows = ctx.conn.execute(
        "SELECT count(*) n, count(*) FILTER (WHERE match_iou >= 0.95) same, "
        "count(*) FILTER (WHERE match_iou >= 0.5 AND match_iou < 0.95) differs, "
        "count(*) FILTER (WHERE match_iou < 0.5 OR match_iou IS NULL) unmatched "
        "FROM geo.boundary WHERE dataset_id = %s AND level = %s", (ctx.dataset_id, level)).fetchone()
    ctx.stats[f"adm{level}_match"] = dict(rows)
    if groups is None:
        if rows["differs"] or rows["unmatched"]:
            ctx.finding("boundary_discrepancy", "info",
                        f"{ctx.dataset_id} level {level}: {rows['differs']} units differ and {rows['unmatched']} have no "
                        f"COD-AB v04 counterpart", level=level, **dict(rows))
        return
    ious = {r["source_code"]: (float(r["match_iou"]) if r["match_iou"] is not None else None) for r in ctx.conn.execute(
        "SELECT source_code, match_iou FROM geo.boundary WHERE dataset_id = %s AND level = %s",
        (ctx.dataset_id, level)).fetchall()}
    per_group = match_counts(ious, groups)
    ctx.stats[f"adm{level}_match_by_survey"] = per_group
    if any(c["differs"] or c["unmatched"] for c in per_group.values()):
        ctx.finding("boundary_discrepancy", "info", match_title(ctx.dataset_id, level, per_group),
                    level=level, by_survey=per_group)


def _insert_alt(ctx: Ctx, level: int, code: str, name: str, geom, valid_on: str | None = None) -> None:
    ctx.conn.execute(
        """INSERT INTO geo.boundary (dataset_id, version_id, level, source_code, source_name, valid_on, geom, is_primary)
           VALUES (%s,%s,%s,%s,%s,%s, ST_Multi(ST_GeomFromWKB(%s,4326)), false)
           ON CONFLICT (dataset_id, source_code) DO UPDATE SET geom = EXCLUDED.geom, version_id = EXCLUDED.version_id,
             source_name = EXCLUDED.source_name""",
        (ctx.dataset_id, ctx.version_id, level, code, name, valid_on, _wkb(geom)))
    ctx.stat(f"adm{level}")


def fetch_geoboundaries(ctx: Ctx) -> list[Fetched]:
    out = []
    for lvl in ("ADM1", "ADM2"):
        dest = raw_path("geoboundaries", f"geoBoundaries-AFG-{lvl}.geojson")
        if ctx.dataset.get("refresh") or not dest.exists():
            meta = get_json(f"https://www.geoboundaries.org/api/current/gbOpen/AFG/{lvl}/")
            out.append(download(meta["gjDownloadURL"], dest, refresh=True))
        else:
            out.append(Fetched(path=dest, sha256=sha256_file(dest)))
    return out


@connector("geoboundaries", fetch_geoboundaries)
def load_geoboundaries(ctx: Ctx) -> None:
    for lvl, suffix in ((1, "ADM1.geojson"), (2, "ADM2.geojson")):
        gdf = gpd.read_file(ctx.file(suffix)).to_crs(4326)
        for _, r in gdf.iterrows():
            _insert_alt(ctx, lvl, r["shapeID"], r["shapeName"], r.geometry, "2014-01-01")
        _match_versions(ctx, lvl)
        ctx.conn.execute(
            """INSERT INTO geo.entity_name (entity_id, name, lang, name_type, dataset_id)
               SELECT entity_id, source_name, 'en', 'source_variant', %s FROM geo.boundary
               WHERE dataset_id = %s AND level = %s AND entity_id IS NOT NULL AND match_iou >= 0.8
               ON CONFLICT DO NOTHING""", (ctx.dataset_id, ctx.dataset_id, lvl))
    ctx.stats["rows"] = stored_rows(ctx.stats, ("adm1", "adm2"))


DHS_ZIPS = {
    "dhs2015": "Afghanistan 2015 DHS - sdr_subnational_boundaries_2026-11-28 (1).zip",
    "spa2018": "Afghanistan 2018 SPA - sdr_subnational_boundaries_2026-11-28 (1).zip",
    "ams2010": "Afghanistan 2010 OTH - sdr_subnational_boundaries_2026-11-28 (1).zip",
}


def fetch_dhs_sdr(ctx: Ctx) -> list[Fetched]:
    out = []
    for key, name in DHS_ZIPS.items():
        dest = raw_path("dhs", f"sdr_{key}.zip")
        if not dest.exists():
            src = Path.home() / "Downloads" / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
        out.append(Fetched(path=dest, sha256=sha256_file(dest), url="https://spatialdata.dhsprogram.com"))
    return out


def excluded_from_survey(regnotes: object) -> bool:
    """The SDR file's note on a region the survey left out (SPA 2018: 27 of its 34 provinces)."""
    return "excluded from the survey" in clean_name(regnotes).lower()


@connector("dhs_sdr", fetch_dhs_sdr)
def load_dhs_sdr(ctx: Ctx) -> None:
    surveys: dict[str, str] = {}
    excluded: list[str] = []
    for f in ctx.files:
        with zipfile.ZipFile(f.path) as zf:
            shps = sorted(n for n in zf.namelist() if n.endswith(".shp"))
        for shp in shps:
            gdf = gpd.read_file(f"/vsizip/{f.path}/{shp}").to_crs(4326)
            for _, r in gdf.iterrows():
                code = r["REG_ID"] or f"{r['SVYTYPE']}{int(r['SVYYEAR'])}:{r['LEVELNA']}:{r['DHSREGEN']}"
                if excluded_from_survey(r.get("REGNOTES")):
                    # The file keeps the outline of a province the survey did not cover; it is not a survey region.
                    excluded.append(code)
                    ctx.stat("excluded_from_survey")
                    continue
                # Provinces compare against COD-AB level 1; AMS zones/regions are stored as level 9.
                lvl = 1 if str(r["LEVELNA"]).lower().startswith("province") else 9
                _insert_alt(ctx, lvl, code, f"{r['DHSREGEN']} ({r['SVYTYPE']} {int(r['SVYYEAR'])}, {r['LEVELNA']})",
                            r.geometry, f"{int(r['SVYYEAR'])}-01-01")
                if lvl == 1:
                    surveys[code] = f"{r['SVYTYPE']} {int(r['SVYYEAR'])}"
    if excluded:
        # Outlines an earlier load of this dataset stored for those provinces (history keeps the rows).
        ctx.stats["excluded_rows_removed"] = ctx.conn.execute(
            "DELETE FROM geo.boundary WHERE dataset_id = %s AND source_code = ANY(%s)",
            (ctx.dataset_id, excluded)).rowcount
    _match_versions(ctx, 1, surveys)
    ctx.stats["rows"] = stored_rows(ctx.stats, ("adm1", "adm9"))
