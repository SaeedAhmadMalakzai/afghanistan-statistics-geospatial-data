"""Mineral records, pegmatite fields and mountain passes from USGS Open-File Report 2007-1214.

The report ("Non-Fuel Mineral Resource Assessment GIS of Afghanistan", prepared with the Afghanistan
Geological Survey) is published as self-extracting RAR archives. Nothing in them is run: the few
shapefiles needed are taken out with `unar` and read as data.

What the loader keeps exactly as the source gives it:

* the size class of each record (occurrence, showing, small, medium or large deposit, or not stated).
  None of these is a reserve estimate and the word "reserve" is never written here;
* a resource figure, where the source quotes one, as the source's own text.

What the loader adds: a commodity group for filtering, taken from the first commodity the record lists, and the
flag `quoted_resource_cut` = true on a resource figure that reaches the end of its 26-character field in the 2007
file, or stops one place short of it (a figure of 25 characters may have lost a space and more after it). The end
of such a text may be missing, though some of them are complete. `quoted_resource` itself stays the source's exact
text: no mark is written into it, so a page that shows it as the 2007 text is right, and a page that wants to show
the possible cut ('…' and a note) does so from the flag. A resource cell with no letter or digit in it (Jawkhar,
167, gives '?') is not a figure.

What the loader does not read: the database's layer of 7 placer stretches (lines: 5 gold, 2 tin; 4 rated as
deposits, 3 as occurrences; Anjir, Nooraba and Khasar are one line, UN_ID 714). It is not among the files this
dataset fetches and archives, so no published version holds it. Seven figures of the resource table have no id
and match no record: the 4 placer gold figures, Bini-Kama, Haji-alam and an unnamed chromite site in Logar.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from ..framework import (Ctx, Fetched, assign_nearest_district, check_shrink, connector, download, raw_path,
                         sha256_file)
from ..sensitive import RULE_ID, drop_stored, sensitive

FOLDER = ("usgs", "ofr2007-1214")
SHAPE_PARTS = (".shp", ".shx", ".dbf", ".prj")
MINERAL_SETS = ("minerals_non_fuel_afghan-db", "minerals_energy_afghan-db", "mineral_resources_known_afghan-db",
                "pegmatite_field_afghan-db")
RECORD_YEAR = "2007-01-01"   # the database was published in 2007; the fieldwork behind it is older
UNAR_TIMEOUT_S = 900
# Positions in this report are read off 1:250,000 maps, and the passes are rounded to minutes of arc. A point on the
# frontier (a pass on the ridge, gravel in a border river) therefore falls a little outside the boundary file.
ON_THE_LINE_M = 1500
SAME_PLACE_DEG = 0.05      # about 5 km: two tables of the source agree on a place within this
RESOURCE_FILE = "mineral_resources_known_afghan-db.dbf"
RESOURCE_FIELD = "RESOURCE"
DBF_HEAD = 32              # a dBASE header is 32 bytes, then one 32-byte descriptor per field, then 0x0D
DBF_MAX_FIELDS = 255

# group: (family, names in English, Dari, Pashto). The Dari and Pashto words are a draft.
GROUPS: dict[str, tuple[str, str, str, str]] = {
    "copper": ("metal", "copper", "مس", "مس"),
    "iron": ("metal", "iron", "آهن", "اوسپنه"),
    "gold": ("precious", "gold", "طلا", "سره زر"),
    "lead_zinc": ("metal", "lead and zinc", "سرب و جست", "سرپ او جست"),
    "tin_tungsten": ("metal", "tin and tungsten", "قلعی و تنگستن", "قلعي او ټنګسټن"),
    "chromium": ("metal", "chromite", "کرومایت", "کرومایټ"),
    "mercury": ("metal", "mercury", "سیماب", "سیماب"),
    "aluminium": ("metal", "bauxite aluminium", "بوکسیت المونیم", "بوکسایټ المونیم"),
    "other_metals": ("metal", "other metals", "سایر فلزات", "نور فلزات"),
    "rare_metals": ("rare", "lithium rare metals rare earths", "لیتیم فلزات نادر", "لیتیم نادر فلزات"),
    "gemstones": ("precious", "gemstones", "احجار قیمتی", "قیمتي ډبرې"),
    "industrial": ("industrial", "industrial minerals", "منرال های صنعتی", "صنعتي منرالونه"),
    "construction": ("stone", "stone and building materials", "سنگ و مواد ساختمانی", "ډبرې او ساختماني مواد"),
    "coal": ("energy", "coal", "زغال سنگ", "د ډبرو سکاره"),
    "oil_gas": ("energy", "oil and gas", "نفت و گاز", "تېل او ګاز"),
    "peat": ("energy", "peat", "پیت", "پیټ"),
}

# The first commodity code of a record decides its group. Codes are the database's own abbreviations.
CODE_GROUP = {
    "cu": "copper", "fe": "iron", "au": "gold", "pb": "lead_zinc", "zn": "lead_zinc", "cr": "chromium",
    "sn": "tin_tungsten", "w": "tin_tungsten", "hg": "mercury", "al": "aluminium",
    "ag": "other_metals", "mo": "other_metals", "mn": "other_metals", "bi": "other_metals", "u": "other_metals",
    "li": "rare_metals", "be": "rare_metals", "ta": "rare_metals", "nb": "rare_metals", "cs": "rare_metals",
    "rb": "rare_metals", "ree": "rare_metals",
    "gem": "gemstones", "em": "gemstones", "lapis": "gemstones", "tourmaline": "gemstones", "ku": "gemstones",
    "gar": "gemstones",
    "asb": "industrial", "ba": "industrial", "fl": "industrial", "gyp": "industrial", "hal": "industrial",
    "bri": "industrial", "s": "industrial", "talc": "industrial", "grf": "industrial", "mu": "industrial",
    "qtz": "industrial", "cls": "industrial", "phosphorite": "industrial", "mg": "industrial", "china": "industrial",
    "clay": "industrial", "fireclay": "industrial", "glass": "industrial", "si": "industrial", "sp": "industrial",
    "epi": "industrial", "serpentine": "industrial", "fluxstone": "industrial",
    "aragonite": "construction", "building": "construction", "facing": "construction", "limestone": "construction",
    "marble": "construction", "sand": "construction", "quartzose": "construction", "brick": "construction",
}
ENERGY_GROUP = {"hard coal": "coal", "brown coal": "coal", "oil": "oil_gas", "gas": "oil_gas",
                "petroliferous": "oil_gas", "peat": "peat"}

CODE_NAME = {
    "cu": "copper", "fe": "iron", "au": "gold", "ag": "silver", "pb": "lead", "zn": "zinc", "cr": "chromium",
    "sn": "tin", "w": "tungsten", "hg": "mercury", "al": "aluminium (bauxite)", "li": "lithium", "be": "beryllium",
    "ta": "tantalum", "nb": "niobium", "cs": "caesium", "rb": "rubidium", "ree": "rare earths", "u": "uranium",
    "mo": "molybdenum", "mn": "manganese", "bi": "bismuth", "as": "arsenic", "sb": "antimony", "ba": "barite",
    "fl": "fluorspar", "gyp": "gypsum", "hal": "salt (halite)", "bri": "brine", "s": "sulfur", "asb": "asbestos",
    "grf": "graphite", "mu": "mica (muscovite)", "qtz": "quartz", "cls": "celestite", "mg": "magnesite",
    "em": "emerald", "ku": "kunzite", "gar": "garnet", "epi": "epidote", "sp": "Iceland spar", "si": "silica",
}

# The source's size classes. Both spellings in the two files are listed.
STATUS = {
    "occurrence": "occurrence", "mineral occurrence": "occurrence", "showing": "showing",
    "small": "deposit_small", "small deposit": "deposit_small", "medium": "deposit_medium",
    "middle deposit": "deposit_medium", "large": "deposit_large",
}
EMPTY = {"", "_", "nan", "none", "not data", "no data"}
_SPLIT = re.compile(r"[\s,;()/+]+")
_LETTER_OR_DIGIT = re.compile(r"[0-9A-Za-z]")
GEM_TYPE = re.compile(r"\b(ruby|sapphire|emerald|lazurite|spinel|garnet)\b", re.I)


def text(v: object) -> str | None:
    """A cell as text, or None when the source left it empty ('_', 'Not data')."""
    s = " ".join(str(v).split()) if v is not None else ""
    return None if s.lower() in EMPTY else s


def figure_text(v: object) -> str | None:
    """A resource cell as text, or None when it says nothing: empty, or only marks such as the '?' the table gives
    for Jawkhar (167). Only the resource figure is read this way; other cells keep what `text` gives."""
    s = text(v)
    return s if s and _LETTER_OR_DIGIT.search(s) else None


def commodity_group(major: str | None, dep_type: str | None = None) -> str | None:
    """The group of a record: from its first commodity code, else from a code in its deposit type. A deposit
    type that names a gemstone decides first: the source writes 'Rb' for the Jegdalek ruby deposit, which as a
    code is rubidium everywhere else."""
    if dep_type and GEM_TYPE.search(dep_type):
        return "gemstones"
    for source in (major, dep_type):
        for token in _SPLIT.split((source or "").lower()):
            if token in CODE_GROUP:
                return CODE_GROUP[token]
        if source is major and major and major.strip().lower() in ENERGY_GROUP:
            return ENERGY_GROUP[major.strip().lower()]
    return None


def commodity_names(codes: str | None, dep_type: str | None = None) -> str | None:
    """'Cu Pb Zn' -> 'copper, lead, zinc'. Words the table does not know are kept as the source wrote them."""
    if not codes:
        return None
    if codes.strip() == "Rb" and dep_type and "ruby" in dep_type.lower():
        return "ruby"
    tokens = [t for t in re.split(r"[,\s]+", codes) if t]
    if "(" in codes or not any(t.lower() in CODE_NAME for t in tokens):
        return codes.strip()                       # already words: 'GEM (lapiz lazuli)', 'Sand and gravel'
    out: list[str] = []
    for token in tokens:
        name = CODE_NAME.get(token.lower(), token)
        if name not in out:
            out.append(name)
    return ", ".join(out)


def status_class(size: str | None) -> str:
    return STATUS.get((size or "").strip().lower(), "not_stated")


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40] or "unnamed"


def field_width(dbf: Path, field: str) -> int | None:
    """The width the header of a .dbf file gives a text (C) field, or None if it has no such text field."""
    with dbf.open("rb") as fh:
        head = fh.read(DBF_HEAD * (DBF_MAX_FIELDS + 1) + 1)
    if len(head) <= DBF_HEAD:
        return None
    end = min(int.from_bytes(head[8:10], "little"), len(head))
    for pos in range(DBF_HEAD, end - DBF_HEAD + 1, DBF_HEAD):
        if head[pos] == 0x0D:
            break
        name = head[pos:pos + 11].split(b"\0")[0].decode("ascii", "replace").strip()
        if name.upper() == field.upper():
            # Some writers keep the high byte of a long text field's width where a number keeps its decimals.
            return head[pos + 16] + 256 * head[pos + 17] if head[pos + 11:pos + 12] == b"C" else None
    return None


def may_be_cut(raw: object, width: int | None) -> bool:
    """True when a text cell fills its whole field, so the source it was copied from may go on. A text that stops
    one character short counts too: a space in the last place cannot be told apart from the padding."""
    return bool(width) and raw is not None and len(str(raw).rstrip()) >= width - 1


def types_agree(a: str | None, b: str | None) -> bool:
    """Two deposit types agree when one is missing or one starts with the other (the resource table cuts them)."""
    a, b = (a or "").strip().lower(), (b or "").strip().lower()
    return not a or not b or a.startswith(b) or b.startswith(a)


# ------------------------------------------------------------------ fetching

def _extract(archive: Path, wanted: dict[str, Path]) -> None:
    """Take the wanted members (path inside the archive -> destination) out of a RAR archive with unar."""
    exe = shutil.which("unar")
    if not exe:
        raise RuntimeError("the USGS archives are RAR files and need the `unar` tool (macOS: brew install unar)")
    with tempfile.TemporaryDirectory(prefix="ofr2007-", dir=archive.parent) as tmp:
        subprocess.run([exe, "-quiet", "-force-overwrite", "-no-directory", "-output-directory", tmp, str(archive)],
                       check=True, timeout=UNAR_TIMEOUT_S, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        root = Path(tmp).resolve()
        for member, dest in wanted.items():
            src = (root / member).resolve()
            if not src.is_relative_to(root) or not src.is_file():
                raise RuntimeError(f"{archive.name}: member {member} was not in the archive")
            shutil.copyfile(src, dest)


def _shape_files(ctx: Ctx, archive: str, inner: str, names: tuple[str, ...]) -> list[Fetched]:
    """The shapefile parts for `names`, extracted once into raw/usgs/ofr2007-1214/."""
    folder = raw_path(*FOLDER)
    folder.mkdir(parents=True, exist_ok=True)
    wanted = {f"{inner}/{n}{part}": folder / f"{n}{part}" for n in names for part in SHAPE_PARTS}
    if ctx.dataset.get("refresh") or not all(p.is_file() and p.stat().st_size for p in wanted.values()):
        url = ctx.dataset["url"]
        _extract(download(url, folder / archive, refresh=bool(ctx.dataset.get("refresh"))).path, wanted)
    return [Fetched(path=p, sha256=sha256_file(p), url=ctx.dataset["url"]) for p in sorted(wanted.values())]


def fetch_minerals(ctx: Ctx) -> list[Fetched]:
    return _shape_files(ctx, "min.exe", "min/deposits_afghan-db", MINERAL_SETS)


def fetch_passes(ctx: Ctx) -> list[Fetched]:
    return _shape_files(ctx, "geog.exe", "geog", ("passes",))


def _read(path: Path):
    """A shapefile as a GeoDataFrame in longitude and latitude."""
    import pyogrio

    return pyogrio.read_dataframe(path).to_crs(4326)


# ------------------------------------------------------------------ loading

def left_out(name: str, attrs: dict, layer: str) -> bool:
    """The sensitive-site rule, applied to a record as it would be judged once stored: its name and its attributes,
    under its own layer, so with the full word list. These are names of localities, and the full list now and
    then leaves out a civil record (a salt lake at "Khwaja Mod"). The rule prefers that to showing a site."""
    return bool(sensitive({**attrs, "name": name}, layer))


FEATURE_UPSERT = """
INSERT INTO geo.feature (feature_id, layer, subtype, name, name_local, names, attrs, geom, dataset_id, version_id,
                         observed_on, verification_status, is_current)
SELECT feature_id, %(layer)s, subtype, name, name_local, names, attrs, ST_SetSRID(ST_MakePoint(lon, lat), 4326), %(ds)s,
       %(v)s, %(on)s, %(status)s, true
FROM _feat_in
ON CONFLICT (feature_id) DO UPDATE SET subtype=EXCLUDED.subtype, name=EXCLUDED.name, name_local=EXCLUDED.name_local,
  names=EXCLUDED.names,
  attrs=EXCLUDED.attrs, geom=EXCLUDED.geom, version_id=EXCLUDED.version_id, observed_on=EXCLUDED.observed_on,
  verification_status=EXCLUDED.verification_status, is_current=true"""


def _store_points(ctx: Ctx, layer: str, rows: list[tuple], hidden: list[str], *, status: str = "verified",
                  on: str | None = RECORD_YEAR) -> int:
    """Upsert (feature_id, subtype, name, names, attrs, lon, lat[, name_local]) rows, retire what the file no longer
    has and place the points in districts. `hidden` are the ids the sensitive-site rule left out: a row an earlier
    load stored under one of them is deleted. `status` and `on` are the verification status and the date stored
    with every row. Returns how many points lie inside the boundaries."""
    with ctx.conn.cursor() as cur:
        before = cur.execute("SELECT count(*) n FROM geo.feature WHERE dataset_id=%s AND layer=%s AND is_current",
                             (ctx.dataset_id, layer)).fetchone()["n"]
        check_shrink(ctx, f"{layer} points", before, len(rows))
        cur.execute("CREATE TEMP TABLE _feat_in (feature_id text, subtype text, name text, names jsonb, attrs jsonb,"
                    " lon float8, lat float8, name_local text) ON COMMIT DROP")
        with cur.copy("COPY _feat_in FROM STDIN") as cp:
            for r in rows:
                cp.write_row(r if len(r) == 8 else (*r, None))
        cur.execute(FEATURE_UPSERT, {"layer": layer, "ds": ctx.dataset_id, "v": ctx.version_id, "on": on,
                                     "status": status})
        removed = drop_stored(cur, ctx.dataset_id, layer, hidden)
        ctx.never_public.update(hidden, removed)
        cur.execute("UPDATE geo.feature SET is_current=false WHERE dataset_id=%s AND layer=%s AND is_current "
                    "AND version_id<>%s", (ctx.dataset_id, layer, ctx.version_id))
        placed = cur.execute(
            """UPDATE geo.feature f SET adm2_id=b.entity_id, adm1_id=e.parent_id FROM geo.boundary b
               JOIN geo.entity e USING (entity_id) WHERE f.dataset_id=%s AND f.layer=%s AND f.is_current
               AND b.is_primary AND b.level=2 AND ST_Intersects(b.geom, f.geom)""", (ctx.dataset_id, layer)).rowcount
        assign_nearest_district(cur, ctx.dataset_id, ON_THE_LINE_M, layer=layer)
        # Counted from what is stored, not from this run's update: a second load of the same file places nothing new.
        on_the_line = cur.execute(
            """SELECT count(*) n FROM geo.feature f WHERE f.dataset_id=%s AND f.layer=%s AND f.is_current
               AND f.adm2_id IS NOT NULL AND NOT EXISTS (
                 SELECT 1 FROM geo.boundary b WHERE b.is_primary AND b.level=2 AND b.entity_id=f.adm2_id
                   AND ST_Intersects(b.geom, f.geom))""", (ctx.dataset_id, layer)).fetchone()["n"]
        cur.execute("DROP TABLE _feat_in")
    ctx.stats.update({f"{layer}_points": len(rows), f"{layer}_inside_boundaries": placed,
                      f"{layer}_placed_on_the_line": on_the_line,
                      "excluded_sensitive": len(hidden), "removed_sensitive": len(removed), "sensitive_rule": RULE_ID})
    return placed


def mineral_rows(dataset_id: str, non_fuel, energy, known,
                 resource_width: int | None = None) -> tuple[list[tuple], dict]:
    """Rows for geo.feature from the three tables, and counts of what was seen. `resource_width` is the width of the
    resource table's RESOURCE field: a figure that reaches it, or stops one place short, gets `quoted_resource_cut` =
    true. `quoted_resource` is always the source's text as it stands, with nothing added to it."""
    stats: dict = {"ungrouped": [], "hidden": [], "resource_rows_unmatched": [], "resource_marked_cut": [],
                   "resource_rows_no_figure": sorted(f"{(text(r.NAME) or '').lower()} ({int(r.UNID)})"
                                                     for r in known.itertuples()
                                                     if text(r.RESOURCE) and not figure_text(r.RESOURCE))}
    # A quoted resource figure belongs to the record with the same id, when the names agree too (the resource
    # table cuts long names short). Id 0 is used for several unrelated places, so those rows join by the same
    # name at the same position instead, and only when the deposit types agree: the table's id-0 row "Zarkashan"
    # is the placer gold of that name, not the skarn copper record 634 at the same point.
    quoted = [(int(r.UNID), (text(r.NAME) or "").lower(), float(r.geometry.x), float(r.geometry.y),
               figure_text(r.RESOURCE), text(getattr(r, "DEP_TYPE", None)), may_be_cut(r.RESOURCE, resource_width))
              for r in known.itertuples() if figure_text(r.RESOURCE) and r.geometry is not None]
    used: set[int] = set()

    def figure_for(unid: int, name: str, lon: float, lat: float, dep_type: str | None) -> tuple[str, bool] | None:
        low = name.lower()
        free = [(i, q) for i, q in enumerate(quoted) if i not in used and q[1]]
        # The record's own row first, wherever it stands in the table; an id-0 row only when there is none.
        own = [i for i, (k_id, k_name, *_rest) in free
               if k_id and k_id == unid and (low.startswith(k_name) or k_name.startswith(low))]
        same_place = [i for i, (k_id, k_name, k_lon, k_lat, _f, k_type, _c) in free
                      if not k_id and k_name == low and low != "unnamed" and types_agree(k_type, dep_type)
                      and abs(k_lon - lon) < SAME_PLACE_DEG and abs(k_lat - lat) < SAME_PLACE_DEG]
        pick = own or same_place
        if not pick:
            return None
        used.add(pick[0])
        return quoted[pick[0]][4], quoted[pick[0]][6]

    rows: list[tuple] = []
    seen: set[str] = set()
    for kind, frame in (("nf", non_fuel), ("en", energy)):
        for r in frame.itertuples():
            name = text(r.NAME) or "Unnamed"
            major, dep_type = text(r.MAJOR_COM), text(r.DEP_TYPE)
            group = commodity_group(major, dep_type)
            if not group:
                stats["ungrouped"].append(f"{name}: {major}")
                continue
            unid = int(r.UNID)
            fid = f"{dataset_id}:{kind}:{unid}" if unid else f"{dataset_id}:{kind}:0-{slug(name)}"
            if fid in seen:
                fid = f"{fid}-{slug(name)}"
            seen.add(fid)
            family, en, prs, ps = GROUPS[group]
            geom = r.geometry
            found = figure_for(unid, name, float(geom.x), float(geom.y), dep_type) if kind == "nf" else None
            figure, cut = found or (None, False)
            attrs = {
                "status": status_class(text(r.DEP_SIZE)), "size_class_source": text(r.DEP_SIZE), "family": family,
                "deposit_type": dep_type, "deposit_subtype": text(getattr(r, "DEP_SUBTYP", None)),
                "commodities": commodity_names(major, dep_type), "commodities_source": major,
                "minor_commodities": commodity_names(text(r.MINOR_COM)),
                "quoted_resource": figure,
                "quoted_resource_cut": True if figure and cut else None,
                "ore_age": text(r.ORE_AGE), "host_rock": text(getattr(r, "HOST_LITH", None)),
                "extent": text(getattr(r, "SIZE", None)), "source_province": text(r.PROVINCE),
                "source_reference": text(r.REFERENCE), "source_id": unid,
                "search": " ".join(x for x in (en, prs, ps, commodity_names(major, dep_type)) if x),
            }
            attrs = {k: v for k, v in attrs.items() if v is not None}
            if left_out(name, attrs, "mineral"):
                stats["hidden"].append(fid)
                continue
            if attrs.get("quoted_resource_cut"):
                stats["resource_marked_cut"].append(fid)
            rows.append((fid, group, name, json.dumps({"name": name}, ensure_ascii=False),
                         json.dumps(attrs, ensure_ascii=False), float(geom.x), float(geom.y)))
    stats["resource_rows_unmatched"] = sorted(f"{q[1]} ({q[0]})" for i, q in enumerate(quoted) if i not in used)
    return rows, stats


@connector("usgs_minerals", fetch_minerals)
def load_minerals(ctx: Ctx) -> None:
    def frame(name: str):
        return _read(ctx.file(f"{name}.shp"))

    width = field_width(ctx.file(RESOURCE_FILE), RESOURCE_FIELD)
    rows, stats = mineral_rows(ctx.dataset_id, frame(MINERAL_SETS[0]), frame(MINERAL_SETS[1]), frame(MINERAL_SETS[2]),
                               resource_width=width)
    if stats["ungrouped"]:
        ctx.finding("anomaly", "warning", f"{len(stats['ungrouped'])} mineral records have a commodity the loader "
                    "does not know and were left out", check="ungrouped_commodity", records=stats["ungrouped"][:40])
    ctx.stats.update(ungrouped=len(stats["ungrouped"]), resource_rows_unmatched=stats["resource_rows_unmatched"],
                     resource_field_width=width, resource_marked_cut=len(stats["resource_marked_cut"]),
                     resource_rows_no_figure=stats["resource_rows_no_figure"])
    _store_points(ctx, "mineral", rows, stats["hidden"])
    _store_pegmatite(ctx, frame(MINERAL_SETS[3]))


def _store_pegmatite(ctx: Ctx, fields) -> None:
    """Pegmatite fields: areas in which the source maps pegmatite bodies (lithium, beryllium, tantalum, gems)."""
    with ctx.conn.cursor() as cur:
        n = left = 0
        kept: list[str] = []
        for i, r in enumerate(fields.itertuples()):
            name = text(r.DEPOSITE_N) or "Pegmatite field"
            if r.geometry is None or r.geometry.is_empty:
                continue
            attrs = {"commodities": commodity_names(text(r.MAJOR)), "commodities_source": text(r.MAJOR),
                     "minor_commodities": commodity_names(text(r.MINOR)), "deposit_type": text(r.DEPOSIT_TY),
                     "status": status_class(text(r.DEPOSIT_SI)), "size_class_source": text(r.DEPOSIT_SI),
                     "source_province": text(r.PROVINCE), "source_id": int(r.UN_ID)}
            attrs = {k: v for k, v in attrs.items() if v is not None}
            if left_out(name, attrs, "pegmatite"):
                left += 1
                continue
            area_id = f"{ctx.dataset_id}:peg:{int(r.UN_ID)}-{i}"
            cur.execute(
                """INSERT INTO geo.area (area_id, layer, label, attrs, geom, valid_from, dataset_id, version_id,
                                         verification_status, is_current)
                   VALUES (%s, 'pegmatite', %s, %s, ST_Multi(ST_CollectionExtract(ST_MakeValid(ST_GeomFromText(%s, 4326)), 3)),
                           %s, %s, %s, 'verified', true)
                   ON CONFLICT (area_id) DO UPDATE SET label=EXCLUDED.label, attrs=EXCLUDED.attrs, geom=EXCLUDED.geom,
                     version_id=EXCLUDED.version_id, is_current=true""",
                (area_id, name, json.dumps(attrs, ensure_ascii=False), r.geometry.wkt,
                 RECORD_YEAR, ctx.dataset_id, ctx.version_id))
            kept.append(area_id)
            n += 1
        # Only a field this load no longer has is retired: retiring all and writing them back would record every
        # unchanged field twice in the row history (gone, then back).
        cur.execute("UPDATE geo.area SET is_current=false WHERE dataset_id=%s AND layer='pegmatite' AND is_current "
                    "AND NOT (area_id = ANY(%s))", (ctx.dataset_id, kept))
        # A field an earlier load stored and the rule now leaves out is deleted, as drop_stored does for points.
        stale = [r["area_id"] for r in cur.execute("SELECT area_id, label, attrs FROM geo.area WHERE dataset_id=%s "
                                                   "AND layer='pegmatite'", (ctx.dataset_id,)).fetchall()
                 if left_out(r["label"] or "", r["attrs"] or {}, "pegmatite")]
        if stale:
            cur.execute("DELETE FROM geo.area WHERE area_id = ANY(%s)", (stale,))
        ctx.never_public.update(stale)              # deleted again if this version is held and its load rolled back
    ctx.stats.update({"pegmatite_fields": n, "pegmatite_excluded_sensitive": left, "pegmatite_removed_sensitive": len(stale)})


def pass_name(raw: str) -> str:
    """'Mazari, Kowtal-e' -> 'Kowtal-e Mazari': the gazetteer writes the generic word last."""
    head, sep, tail = raw.partition(",")
    return f"{tail.strip()} {head.strip()}" if sep and tail.strip() else raw.strip()


@connector("usgs_passes", fetch_passes)
def load_passes(ctx: Ctx) -> None:
    rows: list[tuple] = []
    seen: set[str] = set()
    hidden: list[str] = []
    for i, r in enumerate(_read(ctx.file("passes.shp")).itertuples()):
        raw = text(r.KARIA)
        if not raw or r.geometry is None:
            continue
        name = pass_name(raw)
        fid = f"{ctx.dataset_id}:{slug(raw)}"
        if fid in seen:
            fid = f"{fid}-{i}"
        seen.add(fid)
        attrs = {"map_sheet": text(r.JPAGE), "gazetteer_page": text(r.RPAGE), "name_source": raw}
        attrs = {k: v for k, v in attrs.items() if v is not None}
        if left_out(name, attrs, "terrain"):
            hidden.append(fid)
            continue
        rows.append((fid, "pass", name, json.dumps({"name": name, "name_source": raw}, ensure_ascii=False),
                     json.dumps(attrs, ensure_ascii=False), float(r.geometry.x), float(r.geometry.y)))
    _store_points(ctx, "terrain", rows, hidden)
