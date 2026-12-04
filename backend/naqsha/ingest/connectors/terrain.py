"""Named landforms and water bodies from the GeoNames gazetteer for Afghanistan.

GeoNames publishes one file per country (CC BY 4.0), merged from national and international name lists. Kept
here: mountain ranges, mountains, peaks, hills, ridges, valleys, plains, plateaus, deserts, gorges and depressions
(layer `landform`); lakes, reservoirs and glaciers (layer `waterbody`). Passes are not taken: the USGS passes are
already on the map.

A record is a name with a position, not a surveyed outline: a range or a plain is one point. The gazetteer's own
elevation is kept apart from the terrain model's value at the point (`dem`), which is modelled. An elevation no
ground in Afghanistan has is kept with the record but not stored as its elevation (see GROUND_LOWEST_M). Names in Arabic
script come from the gazetteer's alternate names, which do not say whether a name is Dari or Pashto. The name shown
is the gazetteer's plain spelling ("Koh-e Baba"); its romanised form with diacritics ("Kōh-e Bābā", "Das̲h̲tah",
whose combining underlines read as faults on a map) is kept beside it.

The downloaded archive is read in memory and deleted. What is kept, and hashed as the version, is a reduced copy
with only the records and fields loaded here, so a change elsewhere in the country file is not a new version.
"""
from __future__ import annotations

import io
import json
import re
import zipfile

from ..framework import Ctx, Fetched, connector, download, raw_path, snapshot_json
from ..sensitive import sensitive, stored_tags
from .minerals import _store_points

GEONAMES_URL = "https://download.geonames.org/export/dump/AF.zip"
MEMBER = "AF.txt"
MAX_MEMBER_BYTES = 128 * 2**20         # the file is 16 MB; anything far larger is not this file
COLUMNS = 19
LANDFORM = {"T.MTS": "range", "T.MT": "mountain", "T.PK": "peak", "T.HLL": "hill", "T.HLLS": "hill", "T.RDGE": "ridge",
            "T.VAL": "valley", "T.PLN": "plain", "T.PLAT": "plateau", "T.DSRT": "desert", "T.GRGE": "gorge",
            "T.DPR": "depression"}
WATERBODY = {"H.LK": "lake", "H.LKS": "lake", "H.RSV": "reservoir", "H.GLCR": "glacier"}
KINDS = {**{k: ("landform", v) for k, v in LANDFORM.items()}, **{k: ("waterbody", v) for k, v in WATERBODY.items()}}
NO_DEM = -9999
# No ground in Afghanistan lies outside this range: the land runs from about 250 m (on the Amu Darya) to 7,492 m
# (Noshaq). The same range is used for the terrain model (connectors/elevation.py). A gazetteer elevation outside
# it is an error in the gazetteer (record 1125140, the range Shin Ghar in Kandahar, is listed at 3 m). It is kept
# with the record under `elevation_doubtful_m`, with a note, and never stored or drawn as the record's elevation.
GROUND_LOWEST_M, GROUND_HIGHEST_M = 150, 7600
DOUBTFUL_NOTE = ("The gazetteer gives {v} m. No ground in Afghanistan is that {word}, so it is not shown as the "
                 "elevation.")
# The records with such an elevation that the geonames.af caveats name (id: name). A load that finds another set
# reports it, so the caveats can be brought up to date.
DOUBTFUL_NAMED = {1125140: "Shin Ghar"}
ARABIC = re.compile(r"[؀-ۿ]")
LATIN = re.compile(r"[A-Za-z]")         # a few alternates mix the two scripts: "twr ghwnډ"
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
LOCAL_NAME_SOURCE = "GeoNames alternate name in Arabic script; the gazetteer does not say whether it is Dari or Pashto"


def _int(v: str) -> int | None:
    v = v.strip()
    if not re.fullmatch(r"-?\d{1,5}", v):
        return None
    n = int(v)
    return None if n <= NO_DEM else n


def elevation_attrs(elevation: int | None) -> dict:
    """The gazetteer's own elevation as stored: `elevation_m` when it can be ground in Afghanistan, otherwise the
    value kept apart (`elevation_doubtful_m`) with a note that says why it is not shown."""
    if elevation is None:
        return {}
    if GROUND_LOWEST_M <= elevation <= GROUND_HIGHEST_M:
        return {"elevation_m": elevation}
    word = "low" if elevation < GROUND_LOWEST_M else "high"
    return {"elevation_doubtful_m": elevation,
            "elevation_doubtful_note": DOUBTFUL_NOTE.format(v=f"{elevation:,}", word=word)}


def doubtful_change(ids: list[int]) -> dict | None:
    """How the records with a doubtful elevation differ from those the caveats name, or None if they do not."""
    new, gone = sorted(set(ids) - set(DOUBTFUL_NAMED)), sorted(set(DOUBTFUL_NAMED) - set(ids))
    return {"new": new, "gone": gone} if new or gone else None


def read_country_file(data: bytes) -> dict:
    """The records this loader keeps, from the bytes of the country archive. Raises ValueError if it is not one."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ValueError("the GeoNames download is not a zip archive") from exc
    with zf:
        try:
            info = zf.getinfo(MEMBER)
        except KeyError as exc:
            raise ValueError(f"the GeoNames archive has no {MEMBER}") from exc
        if info.file_size > MAX_MEMBER_BYTES:
            raise ValueError("the GeoNames country file is larger than this loader reads")
        text = zf.read(info).decode("utf-8")
    records, bad = [], 0
    for line in text.splitlines():
        f = line.split("\t")
        if len(f) != COLUMNS:
            bad += 1
            continue
        code = f"{f[6]}.{f[7]}"
        if code not in KINDS or f[8] != "AF":
            continue
        try:
            gid, lat, lon = int(f[0]), float(f[4]), float(f[5])
        except ValueError:
            bad += 1
            continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180) or not f[1].strip():
            bad += 1
            continue
        local = next((n.strip() for n in f[3].split(",") if ARABIC.search(n) and not LATIN.search(n)), None)
        modified = f[18].strip() if DAY.match(f[18].strip()) else None
        records.append(dict(id=gid, code=code, name=" ".join(f[1].split()), ascii=" ".join(f[2].split()) or None,
                            local=" ".join(local.split()) if local else None, lat=round(lat, 5), lon=round(lon, 5),
                            elevation=_int(f[15]), dem=_int(f[16]), modified=modified))
    if not records:
        raise ValueError("the GeoNames country file has none of the records this loader reads")
    records.sort(key=lambda r: r["id"])
    return dict(as_of=max((r["modified"] for r in records if r["modified"]), default=None), records=records,
                unreadable_lines=bad)


def fetch_geonames(ctx: Ctx) -> list[Fetched]:
    folder = raw_path("geonames")
    archive = folder / "AF.zip"
    try:
        got = download(ctx.dataset["url"], archive, refresh=True)
        listed = read_country_file(got.path.read_bytes())
    finally:
        archive.unlink(missing_ok=True)
    kept = snapshot_json(listed, folder / "landforms_af.json")
    return [Fetched(path=kept.path, sha256=kept.sha256, url=ctx.dataset["url"], etag=got.etag, modified=got.modified)]


@connector("geonames_terrain", fetch_geonames)
def load_geonames(ctx: Ctx) -> None:
    try:
        listed = json.loads(ctx.file("landforms_af.json").read_text(encoding="utf-8"))
        records = listed["records"]
    except (OSError, ValueError, KeyError) as exc:
        ctx.finding("anomaly", "critical", f"The kept GeoNames list cannot be read: {exc}", check="unreadable_list")
        return
    if listed.get("unreadable_lines"):
        ctx.finding("anomaly", "info", f"{listed['unreadable_lines']} line(s) of the GeoNames file could not be read",
                    check="unreadable_lines", count=listed["unreadable_lines"])
    rows: dict[str, list[tuple]] = {"landform": [], "waterbody": []}
    hidden: dict[str, list[str]] = {"landform": [], "waterbody": []}
    doubtful: list[int] = []
    for r in records:
        layer, subtype = KINDS[r["code"]]
        fid = f"{ctx.dataset_id}:{r['id']}"
        plain = r["ascii"] or r["name"]
        romanised = r["name"] if r["name"] != plain else None
        attrs = {"feature_code": r["code"], "geonames_id": r["id"], **elevation_attrs(r["elevation"]),
                 "dem_m": r["dem"], "modified": r["modified"], "romanised_name": romanised,
                 "local_name_source": LOCAL_NAME_SOURCE if r["local"] else None}
        attrs = {k: v for k, v in attrs.items() if v is not None}
        names = {"name": plain, **({"romanised": romanised} if romanised else {}), **({"local": r["local"]} if r["local"] else {})}
        row = dict(name=plain, name_local=r["local"], names=names, attrs=attrs)
        if sensitive(stored_tags(row), layer):
            hidden[layer].append(fid)
            continue
        if "elevation_doubtful_m" in attrs:
            doubtful.append(r["id"])
        rows[layer].append((fid, subtype, plain, json.dumps(names, ensure_ascii=False),
                            json.dumps(attrs, ensure_ascii=False), r["lon"], r["lat"], r["local"]))
    ctx.stats["elevation_doubtful"] = sorted(doubtful)
    change = doubtful_change(doubtful)
    if change:
        ctx.finding("anomaly", "warning", f"The records with an elevation below {GROUND_LOWEST_M:,} m or above "
                    f"{GROUND_HIGHEST_M:,} m are not the ones the geonames.af caveats name; update the caveats",
                    check="elevation_doubtful_changed", **change)
    on = listed.get("as_of")
    for layer in ("landform", "waterbody"):
        _store_points(ctx, layer, rows[layer], hidden[layer], status="provisional", on=on)
        ctx.stats[f"{layer}_excluded_sensitive"] = len(hidden[layer])
