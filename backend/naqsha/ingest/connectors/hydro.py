"""River reaches and drainage basins for Afghanistan, from HydroATLAS version 1.0 (RiverATLAS and BasinATLAS).

HydroATLAS (Linke et al. 2019, CC BY 4.0) carries the HydroSHEDS river network and sub-basins with attributes.
Both were derived from the SRTM elevation model at 15 arc-seconds, about 450 m. HydroRIVERS and HydroBASINS, the
same lines and outlines without the attributes, are under a licence that lets them be passed on only inside a
product with its own end-user terms; HydroATLAS is open, so it is the one read here.

The global archives (2.4 and 4.3 GB) are not downloaded. Their directories are read with range requests; the river
members of the two regions that cover Afghanistan and two basin levels are streamed and decompressed as they
arrive, records whose bounding box misses the country are dropped without being decoded, and the rest are cut to
the reaches and basins that touch its outline. A reach just outside is kept when a river leaves the country and
comes back (the Panj and the Amu Darya wander across the border line), so the network stays joined. What is kept,
and hashed as the version, is that reduced copy.

Everything here is modelled. A reach is where water would run on the elevation model, not a surveyed channel, and
discharge is a long-term model average (WaterGAP, 1971-2000), not a gauge reading. Reaches carry no names: a name is
copied from a named OpenStreetMap river that runs along most of the reach, and is marked as matched.

For tracing, the reaches of each river system (and the basins of each level) are numbered depth first from the
last one downstream. The reaches upstream of a reach are then the ones numbered from its own number up to its
number plus the count of reaches above it, so the map can draw a trace from the tiles without asking the server.
"""
from __future__ import annotations

import json
from collections import defaultdict
from contextlib import closing

from ..framework import Ctx, Fetched, connector, http, raw_path, sha256_file, snapshot_json
from .. import remote_zip
from ..shapefile import read_dbf, read_shp

RIVERS_URL = "https://ndownloader.figshare.com/files/20087486"     # RiverATLAS_Data_v10_shp.zip
BASINS_URL = "https://ndownloader.figshare.com/files/20087237"     # BasinATLAS_Data_v10_shp.zip
# HydroSHEDS cuts the world into regions along basin divides, and two of them cover Afghanistan: "Europe and Middle
# East" reaches 69.5 E (the Helmand, Hari Rud and Murghab basins) and "Asia" starts at 57.6 E (the Amu Darya and
# the Indus). The first of a HydroBASINS id's ten digits is its region; 2 and 4 are these two.
RIVER_MEMBERS = ("RiverATLAS_v10_shp/RiverATLAS_v10_eu", "RiverATLAS_v10_shp/RiverATLAS_v10_as")
BASIN_MEMBER = "BasinATLAS_v10_shp/BasinATLAS_v10_lev{:02d}"
BASIN_LEVELS = (4, 6)        # river basins, and sub-basins of a few thousand km2
BASIN_REGIONS = (2, 4)
MIN_COVER = 0.99             # the basins kept must cover this share of the country, or a region was missed
NEAR_DEG = 0.05              # reaches this close to the outline (about 5 km) are read, to join border rivers up
MAX_GAP = 25                 # at most this many reaches outside the outline are kept between two inside it
MAX_MEMBER_BYTES = 3 * 2**30
WORKERS = 4                  # connections per member read: this line gives each one about 100 KB/s
DECIMALS = 6                 # the source grid is 1/240 degree; six places keep each vertex where it was
RIVER_FIELDS = ("HYRIV_ID", "NEXT_DOWN", "MAIN_RIV", "LENGTH_KM", "DIST_DN_KM", "DIST_UP_KM", "CATCH_SKM",
                "UPLAND_SKM", "ENDORHEIC", "DIS_AV_CMS", "ORD_STRA", "ORD_CLAS", "ORD_FLOW", "dis_m3_pmn",
                "dis_m3_pmx", "gla_pc_use", "ire_pc_use")
BASIN_FIELDS = ("HYBAS_ID", "NEXT_DOWN", "NEXT_SINK", "MAIN_BAS", "DIST_SINK", "DIST_MAIN", "SUB_AREA", "UP_AREA",
                "PFAF_ID", "ENDO", "COAST", "ORDER_", "dis_m3_pyr", "dis_m3_pmn", "dis_m3_pmx", "run_mm_syr",
                "ele_mt_sav", "gla_pc_use", "ire_pc_use")
# A reach is drawn from the zoom where a river of its upstream area is worth a line (km2 upstream, first zoom).
ZOOMS = ((20000, 4), (5000, 5), (1000, 6), (250, 8), (50, 9))
LAST_ZOOM = 10
NAME_BUFFER_DEG = 0.0055     # a named OSM river this close (about 500 m) along a reach ...
NAME_SHARE = 0.6             # ... for this share of the reach's length gives the reach its name
NAMED_FROM_KM2 = 100         # smaller reaches are not given names: OSM rarely names a stream that small
BASIN_NAME_SHARE = 0.5       # a basin takes the name of its largest named river if that drains this share of the
                             # land its largest river drains (its outlet is often unnamed in flat delta land)


def _outline(conn):
    import shapely
    r = conn.execute("SELECT ST_AsBinary(ST_Union(geom)) g FROM geo.boundary WHERE is_primary AND level = 0").fetchone()
    if not r or r["g"] is None:
        raise RuntimeError("no country outline in geo.boundary; load codab.afg first")
    return shapely.from_wkb(bytes(r["g"]))


def _box(bounds):
    w, s, e, n = bounds
    return lambda b: b[0] <= e and b[2] >= w and b[1] <= n and b[3] >= s


def _kept(name: str, url: str, refresh: bool) -> list[Fetched] | None:
    """The reduced copy from an earlier run: the source is a fixed release, so it is read again only on --refresh."""
    path = raw_path("hydroatlas", name)
    if path.exists() and not refresh:
        return [Fetched(path=path, sha256=sha256_file(path), url=url)]
    return None


def bridges(inside: set[int], down: dict[int, int | None]) -> set[int]:
    """Reaches outside the outline that join two reaches inside it: a border river that crosses out and back in.

    `down` maps a reach to the next one downstream among those read (None when that one was not read).
    """
    extra: set[int] = set()
    for i in inside:
        path, d = [], down.get(i)
        while d is not None and d not in inside and len(path) < MAX_GAP:
            path.append(d)
            d = down.get(d)
        if path and d in inside:
            extra.update(path)
    return extra


def fetch_rivers(ctx: Ctx) -> list[Fetched]:
    import shapely
    from shapely.geometry import LineString, MultiLineString
    again = _kept("rivers_af.json", RIVERS_URL, bool(ctx.dataset.get("refresh")))
    if again:
        return again
    outline = _outline(ctx.conn)
    zone = outline.buffer(NEAR_DEG)
    shapely.prepare(outline)
    shapely.prepare(zone)
    reaches = []
    with http() as client:
        found = remote_zip.members(RIVERS_URL, client)
        for member in RIVER_MEMBERS:
            near: dict[int, list] = {}          # record -> parts, for the reaches near the outline or inside it
            inside: set[int] = set()
            with closing(remote_zip.stream(RIVERS_URL, found[f"{member}.shp"], client, limit=MAX_MEMBER_BYTES, workers=WORKERS)) as chunks:
                for sh in read_shp(chunks, keep=_box(zone.bounds)):
                    g = LineString(sh.parts[0]) if len(sh.parts) == 1 else MultiLineString(sh.parts)
                    if zone.intersects(g):
                        near[sh.index] = sh.parts
                        if outline.intersects(g):
                            inside.add(sh.index)
            if not inside:
                continue
            with closing(remote_zip.stream(RIVERS_URL, found[f"{member}.dbf"], client, limit=MAX_MEMBER_BYTES, workers=WORKERS)) as chunks:
                table = dict(read_dbf(chunks, RIVER_FIELDS, rows=near.__contains__, stop_after=max(near)))
            row_of = {r["HYRIV_ID"]: i for i, r in table.items()}
            keep = inside | bridges(inside, {i: row_of.get(r["NEXT_DOWN"]) for i, r in table.items()})
            reaches += [dict(table[i], parts=[[[round(x, DECIMALS), round(y, DECIMALS)] for x, y in p] for p in near[i]],
                             outside=i not in inside)
                        for i in sorted(keep)]
    if not reaches:
        raise ValueError("no river reach of the archive touches the country outline")
    kept = snapshot_json(dict(archive=RIVERS_URL, members=list(RIVER_MEMBERS), reaches=reaches),
                         raw_path("hydroatlas", "rivers_af.json"))
    return [Fetched(path=kept.path, sha256=kept.sha256, url=RIVERS_URL)]


def _signed_area(ring) -> float:
    return sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(ring, ring[1:])) / 2


def polygon(rings):
    """A shapefile polygon's rings as one geometry: outer rings run clockwise, holes the other way."""
    from shapely.geometry import MultiPolygon, Point, Polygon
    from shapely.validation import make_valid
    outers = [r for r in rings if len(r) >= 4 and _signed_area(r) < 0]
    holes = [r for r in rings if len(r) >= 4 and _signed_area(r) > 0]
    shells = [Polygon(o) for o in outers]
    inner: list[list] = [[] for _ in outers]
    for h in holes:
        for k, shell in enumerate(shells):
            if shell.contains(Point(h[0])):
                inner[k].append(h)
                break
    parts = [Polygon(o, inner[k]) for k, o in enumerate(outers)]
    if not parts:
        raise ValueError("a basin record has no outer ring")
    g = parts[0] if len(parts) == 1 else MultiPolygon(parts)
    return g if g.is_valid else make_valid(g)


def fetch_basins(ctx: Ctx) -> list[Fetched]:
    import shapely
    from pyproj import Geod
    again = _kept("basins_af.json", BASINS_URL, bool(ctx.dataset.get("refresh")))
    if again:
        return again
    outline = _outline(ctx.conn)
    shapely.prepare(outline)
    geod = Geod(ellps="WGS84")
    levels: dict[str, list] = {}
    with http() as client:
        found = remote_zip.members(BASINS_URL, client)
        for level in BASIN_LEVELS:
            stem = BASIN_MEMBER.format(level)
            with closing(remote_zip.stream(BASINS_URL, found[f"{stem}.dbf"], client, limit=MAX_MEMBER_BYTES, workers=WORKERS)) as chunks:
                table = dict(read_dbf(chunks, BASIN_FIELDS))
            wanted = [i for i, r in table.items() if r["HYBAS_ID"] // 10**9 in BASIN_REGIONS]
            if not wanted:
                raise ValueError(f"level {level} of the archive has no basin in the regions read")
            kept, pieces = [], []
            with closing(remote_zip.stream(BASINS_URL, found[f"{stem}.shp"], client, limit=MAX_MEMBER_BYTES, workers=WORKERS)) as chunks:
                for sh in read_shp(chunks, keep=_box(outline.bounds), stop_after=max(wanted)):
                    row = table[sh.index]
                    if row["HYBAS_ID"] // 10**9 not in BASIN_REGIONS:
                        continue
                    whole = polygon(sh.parts)
                    if not outline.intersects(whole):
                        continue
                    inside = whole.intersection(outline)
                    share = abs(geod.geometry_area_perimeter(inside)[0]) / abs(geod.geometry_area_perimeter(whole)[0])
                    kept.append(dict(row, share_in_country=round(min(share, 1.0), 4),
                                     wkt=shapely.to_wkt(inside, rounding_precision=DECIMALS)))
                    pieces.append(inside)
            cover = shapely.union_all(pieces).area / outline.area if pieces else 0.0
            if cover < MIN_COVER:
                raise ValueError(f"the level {level} basins cover {cover:.1%} of the country; a region was missed")
            levels[str(level)] = kept
    snap = snapshot_json(dict(archive=BASINS_URL, member=BASIN_MEMBER, levels=levels), raw_path("hydroatlas", "basins_af.json"))
    return [Fetched(path=snap.path, sha256=snap.sha256, url=BASINS_URL)]


def number(down: dict[int, int]) -> tuple[dict[int, int], dict[int, int]]:
    """Depth-first numbers and the size of what lies upstream of each id (itself included).

    `down` maps an id to the next id downstream; an id whose next one is not in `down` ends its system here (it
    leaves the area, or it is the system's last reach). Ids upstream of x are those numbered from order[x] to
    order[x] + size[x] - 1; ids downstream of x are those y with order[y] <= order[x] < order[y] + size[y].
    """
    kids: dict[int, list[int]] = defaultdict(list)
    roots = []
    for i, d in down.items():
        (kids[d] if d in down else roots).append(i)
    order: dict[int, int] = {}
    size: dict[int, int] = {}
    k = 0
    for root in sorted(roots):
        stack = [(root, False)]
        while stack:
            node, closed = stack.pop()
            if closed:
                size[node] = 1 + sum(size[c] for c in kids[node])
                continue
            order[node] = k
            k += 1
            stack.append((node, True))
            stack.extend((c, False) for c in sorted(kids[node], reverse=True))
    if len(order) != len(down):
        raise ValueError(f"{len(down) - len(order)} ids lie on a loop and cannot be numbered")
    return order, size


def _zoom(upland_km2: float | None) -> int:
    return next((z for area, z in ZOOMS if (upland_km2 or 0) >= area), LAST_ZOOM)


def _clean(v):
    return None if v is None or (isinstance(v, (int, float)) and v < 0) else v   # the source writes -999 for no value


@connector("hydroatlas_rivers", fetch_rivers)
def load_rivers(ctx: Ctx) -> None:
    from shapely.geometry import MultiLineString
    reaches = json.loads(ctx.file("rivers_af.json").read_text(encoding="utf-8"))["reaches"]
    by_id = {r["HYRIV_ID"]: r for r in reaches}
    if len(by_id) != len(reaches):
        ctx.finding("anomaly", "critical", "Two reaches share an id", check="duplicate_id")
        return
    down = {i: r["NEXT_DOWN"] for i, r in by_id.items()}
    order, size = number(down)
    # Length of river above each reach (itself included) and down to where the system leaves the area or ends.
    kids: dict[int, list[int]] = defaultdict(list)
    for i, d in down.items():
        if d in by_id:
            kids[d].append(i)
    up_km: dict[int, float] = {}
    for i in sorted(order, key=order.get, reverse=True):          # upstream reaches come first
        up_km[i] = by_id[i]["LENGTH_KM"] + sum(up_km[c] for c in kids[i])
    dn_km: dict[int, float] = {}
    for i in sorted(order, key=order.get):
        d = down[i]
        dn_km[i] = by_id[i]["LENGTH_KM"] + (dn_km[d] if d in by_id else 0.0)
    rows = []
    for i, r in by_id.items():
        g = MultiLineString([[tuple(p) for p in part] for part in r["parts"]])
        at = g.point_on_surface()        # a point on the line: where the reach is placed, here and in the public copy
        attrs = dict(hyriv_id=i, next_down=r["NEXT_DOWN"] or None, main_riv=r["MAIN_RIV"], o=order[i], n=size[i],
                     leaves_area=bool(r["NEXT_DOWN"]) and r["NEXT_DOWN"] not in by_id, upland_km2=_clean(r["UPLAND_SKM"]),
                     catch_km2=_clean(r["CATCH_SKM"]), dist_dn_km=_clean(r["DIST_DN_KM"]), dist_up_km=_clean(r["DIST_UP_KM"]),
                     endorheic=bool(r["ENDORHEIC"]), dis_avg_m3s=_clean(r["DIS_AV_CMS"]), dis_min_m3s=_clean(r["dis_m3_pmn"]),
                     dis_max_m3s=_clean(r["dis_m3_pmx"]), ord_stra=_clean(r["ORD_STRA"]), ord_clas=_clean(r["ORD_CLAS"]),
                     ord_flow=_clean(r["ORD_FLOW"]), glacier_pct_up=_clean(r["gla_pc_use"]),
                     irrigated_pct_up=_clean(r["ire_pc_use"]), up_km_area=round(up_km[i], 1), dn_km_area=round(dn_km[i], 1),
                     outside=True if r.get("outside") else None, lon=round(at.x, 5), lat=round(at.y, 5))
        rows.append((f"{ctx.dataset_id}:{i}", json.dumps({k: v for k, v in attrs.items() if v is not None}), g.wkt,
                     r["LENGTH_KM"], _zoom(r["UPLAND_SKM"]), attrs["lon"], attrs["lat"]))
    with ctx.conn.cursor() as cur:
        cur.execute("""CREATE TEMP TABLE _reach_in (segment_id text PRIMARY KEY, attrs jsonb, wkt text, length_km numeric,
                                                    zmin smallint, lon float8, lat float8) ON COMMIT DROP""")
        with cur.copy("COPY _reach_in FROM STDIN") as cp:
            for row in rows:
                cp.write_row(row)
        cur.execute("""ALTER TABLE _reach_in ADD COLUMN geom geometry, ADD COLUMN adm1_id text, ADD COLUMN adm2_id text,
                                             ADD COLUMN name text, ADD COLUMN name_local text""")
        cur.execute("UPDATE _reach_in SET geom = ST_Multi(ST_SetSRID(ST_GeomFromText(wkt), 4326))")
        # The district (and so the province) that holds the reach's point; a reach just outside the outline has none.
        cur.execute("""UPDATE _reach_in r SET adm2_id = b.entity_id, adm1_id = e.parent_id
                       FROM geo.boundary b JOIN geo.entity e USING (entity_id)
                       WHERE b.is_primary AND b.level = 2
                         AND ST_Intersects(b.geom, ST_SetSRID(ST_MakePoint(r.lon, r.lat), 4326))""")
        cur.execute("""UPDATE _reach_in SET attrs = attrs || jsonb_build_object('adm2_id', adm2_id)
                       WHERE adm2_id IS NOT NULL""")
        named = _match_names(cur)
        cur.execute("UPDATE geo.network SET is_current=false WHERE dataset_id=%s AND is_current", (ctx.dataset_id,))
        n = cur.execute(
            """INSERT INTO geo.network (segment_id, layer, class, name, name_local, attrs, geom, length_km, zmin, adm1_id,
                                        dataset_id, version_id, is_current)
               SELECT segment_id, 'waterway', 'reach', name, name_local, attrs, geom, length_km, zmin, adm1_id, %s, %s, true
               FROM _reach_in
               ON CONFLICT (segment_id) DO UPDATE SET name=EXCLUDED.name, name_local=EXCLUDED.name_local,
                 attrs=EXCLUDED.attrs, geom=EXCLUDED.geom, length_km=EXCLUDED.length_km, zmin=EXCLUDED.zmin,
                 adm1_id=EXCLUDED.adm1_id, version_id=EXCLUDED.version_id, is_current=true""",
            (ctx.dataset_id, ctx.version_id)).rowcount
    ctx.stats.update(reaches=n, systems=sum(1 for i in by_id if down[i] not in by_id), named_from_osm=named,
                     leave_the_area=sum(1 for i, d in down.items() if d and d not in by_id),
                     outside_joining=sum(1 for r in reaches if r.get("outside")))


def _match_names(cur) -> int:
    """Give a reach (in _reach_in) the name of the named OpenStreetMap river that runs along most of it. Where the
    OpenStreetMap name lists several spellings ("Khowst Sin;Khost Sin"), the first is used.

    The test is done in degrees for speed: a buffer of NAME_BUFFER_DEG is 500 m east-west at 35 degrees north and a
    little more north-south. One buffer is drawn per name, so a river mapped in many short pieces counts once.

    At a confluence the reach below can lie near both rivers, and the tributary can win by a few metres (the Kunar on
    the Kabul River below Jalalabad). A river keeps its name past a tributary's mouth: where a reach's main branch
    upstream (the reach above it that drains the most land) carries a name that also passes the test for the reach,
    that name is used.
    """
    params = dict(d=NAME_BUFFER_DEG, min=NAMED_FROM_KM2, share=NAME_SHARE)
    cur.execute("DROP TABLE IF EXISTS _name_cand")
    cur.execute(
        """CREATE TEMP TABLE _name_cand ON COMMIT DROP AS
           WITH cand AS (
             SELECT r.segment_id, btrim(split_part(coalesce(o.name, ''), ';', 1)) nm,
                    btrim(split_part(coalesce(o.name_local, ''), ';', 1)) nl, r.geom rg, r.length_km,
                    ST_Buffer(o.geom, %(d)s) b
             FROM _reach_in r
             JOIN geo.network o ON o.dataset_id = 'hot.waterways' AND o.is_current AND o.class = 'river'
                               AND (o.name IS NOT NULL OR o.name_local IS NOT NULL) AND ST_DWithin(o.geom, r.geom, %(d)s)
             WHERE (r.attrs->>'upland_km2')::numeric >= %(min)s),
           per AS (
             SELECT segment_id, nm, nl, max(length_km) length_km,
                    ST_Length(ST_Intersection((array_agg(rg))[1], ST_Union(b))::geography) / 1000 shared_km
             FROM cand GROUP BY segment_id, nm, nl)
           SELECT segment_id, nm, nl, shared_km, round(least(shared_km / length_km, 1)::numeric, 2) share
           FROM per WHERE length_km > 0 AND shared_km / length_km >= %(share)s AND (nm <> '' OR nl <> '')""", params)
    named = cur.execute(
        """WITH best AS (SELECT DISTINCT ON (segment_id) * FROM _name_cand ORDER BY segment_id, shared_km DESC, nm, nl)
           UPDATE _reach_in n SET name = nullif(b.nm, ''), name_local = nullif(b.nl, ''),
                  attrs = n.attrs || jsonb_build_object('name_from', 'osm', 'name_share', b.share)
           FROM best b WHERE n.segment_id = b.segment_id""").rowcount
    cur.execute(
        """WITH branch AS (
             SELECT DISTINCT ON (attrs->>'next_down') (attrs->>'next_down')::bigint dn,
                    coalesce(name, '') nm, coalesce(name_local, '') nl
             FROM _reach_in WHERE attrs ? 'next_down'
             ORDER BY attrs->>'next_down', (attrs->>'upland_km2')::numeric DESC NULLS LAST, segment_id)
           UPDATE _reach_in n SET name = nullif(c.nm, ''), name_local = nullif(c.nl, ''),
                  attrs = n.attrs || jsonb_build_object('name_share', c.share)
           FROM branch b JOIN _name_cand c ON c.nm = b.nm AND c.nl = b.nl
           WHERE (n.attrs->>'hyriv_id')::bigint = b.dn AND c.segment_id = n.segment_id
             AND (coalesce(n.name, ''), coalesce(n.name_local, '')) <> (b.nm, b.nl)""")
    return named


@connector("hydroatlas_basins", fetch_basins)
def load_basins(ctx: Ctx) -> None:
    levels = json.loads(ctx.file("basins_af.json").read_text(encoding="utf-8"))["levels"]
    rows = []
    for level, basins in levels.items():
        by_id = {b["HYBAS_ID"]: b for b in basins}
        if len(by_id) != len(basins):
            ctx.finding("anomaly", "critical", f"Two level {level} basins share an id", check="duplicate_id")
            return
        order, size = number({i: b["NEXT_DOWN"] for i, b in by_id.items()})
        for i, b in by_id.items():
            attrs = dict(level=int(level), hybas_id=i, pfaf=b["PFAF_ID"], next_down=b["NEXT_DOWN"] or None,
                         next_sink=b["NEXT_SINK"], main_bas=b["MAIN_BAS"], o=order[i], n=size[i],
                         leaves_area=bool(b["NEXT_DOWN"]) and b["NEXT_DOWN"] not in by_id,
                         sub_area_km2=_clean(b["SUB_AREA"]), up_area_km2=_clean(b["UP_AREA"]),
                         share_in_country=b["share_in_country"], endorheic=bool(b["ENDO"]), coastal=bool(b["COAST"]),
                         dist_sink_km=_clean(b["DIST_SINK"]), dist_main_km=_clean(b["DIST_MAIN"]),
                         dis_avg_m3s=_clean(b["dis_m3_pyr"]), dis_min_m3s=_clean(b["dis_m3_pmn"]),
                         dis_max_m3s=_clean(b["dis_m3_pmx"]), runoff_mm=_clean(b["run_mm_syr"]),
                         elevation_m=_clean(b["ele_mt_sav"]), glacier_pct_up=_clean(b["gla_pc_use"]),
                         irrigated_pct_up=_clean(b["ire_pc_use"]))
            rows.append((f"{ctx.dataset_id}:{i}", json.dumps({k: v for k, v in attrs.items() if v is not None}),
                         b["wkt"], _clean(b["UP_AREA"])))
    with ctx.conn.cursor() as cur:
        cur.execute("CREATE TEMP TABLE _basin_in (area_id text PRIMARY KEY, attrs jsonb, wkt text, value numeric) ON COMMIT DROP")
        with cur.copy("COPY _basin_in FROM STDIN") as cp:
            for row in rows:
                cp.write_row(row)
        cur.execute("ALTER TABLE _basin_in ADD COLUMN geom geometry, ADD COLUMN label text")
        cur.execute("""UPDATE _basin_in SET geom = ST_Multi(ST_CollectionExtract(
                         ST_MakeValid(ST_SetSRID(ST_GeomFromText(wkt), 4326)), 3))""")
        # The basin's largest river is the reach with most land upstream whose point lies in it. The basin takes the
        # matched names of the largest named reach in it that drains at least BASIN_NAME_SHARE of that land: the reach
        # at a basin's outlet is often unnamed (the Helmand's, in the flat Sistan delta), and a small named tributary
        # must not name a basin. Set before the rows are written, so a load that changes nothing leaves no history.
        cur.execute(
            """WITH inb AS (
                 SELECT b.area_id, n.name, n.name_local, (n.attrs->>'hyriv_id')::bigint hyriv_id,
                        (n.attrs->>'upland_km2')::numeric up
                 FROM _basin_in b JOIN geo.network n ON n.dataset_id = 'hydroatlas.rivers' AND n.is_current
                      AND n.geom && b.geom
                      AND ST_Intersects(b.geom, ST_SetSRID(ST_MakePoint((n.attrs->>'lon')::float8,
                                                                        (n.attrs->>'lat')::float8), 4326))),
               top AS (SELECT DISTINCT ON (area_id) area_id, hyriv_id, up FROM inb
                       ORDER BY area_id, up DESC NULLS LAST, hyriv_id),
               named AS (SELECT DISTINCT ON (i.area_id) i.area_id, i.name, i.name_local, i.hyriv_id
                         FROM inb i JOIN top t USING (area_id)
                         WHERE (i.name IS NOT NULL OR i.name_local IS NOT NULL) AND i.up >= %s * t.up
                         ORDER BY i.area_id, i.up DESC, i.hyriv_id)
               UPDATE _basin_in a SET label = m.name,
                      attrs = a.attrs || jsonb_strip_nulls(jsonb_build_object('largest_reach', t.hyriv_id,
                                                                              'named_reach', m.hyriv_id,
                                                                              'name_local', m.name_local))
               FROM top t LEFT JOIN named m USING (area_id)
               WHERE a.area_id = t.area_id""", (BASIN_NAME_SHARE,))
        # How much of each province the basin covers, in km2: its panel says so, on the public copy too.
        cur.execute(
            """UPDATE _basin_in a SET attrs = a.attrs || jsonb_build_object('provinces', p.list)
               FROM (SELECT x.area_id, jsonb_agg(jsonb_build_object('id', x.entity_id, 'km2', round(x.km2::numeric))
                                                 ORDER BY x.km2 DESC) list
                     FROM (SELECT b.area_id, g.entity_id, ST_Area(ST_Intersection(g.geom, b.geom)::geography) / 1e6 km2
                           FROM _basin_in b JOIN geo.boundary g ON g.is_primary AND g.level = 1
                                AND g.geom && b.geom AND ST_Intersects(g.geom, b.geom)) x
                     WHERE x.km2 >= 1 GROUP BY x.area_id) p
               WHERE a.area_id = p.area_id""")
        n = cur.execute(
            """INSERT INTO geo.area (area_id, layer, value, label, attrs, geom, dataset_id, version_id, verification_status,
                                     is_current)
               SELECT area_id, 'basin', value, label, attrs, geom, %s, %s, 'provisional', true
               FROM _basin_in
               ON CONFLICT (area_id) DO UPDATE SET value=EXCLUDED.value, label=EXCLUDED.label, attrs=EXCLUDED.attrs,
                 geom=EXCLUDED.geom, version_id=EXCLUDED.version_id, verification_status=EXCLUDED.verification_status,
                 is_current=true""",
            (ctx.dataset_id, ctx.version_id)).rowcount
        # Only a basin this load no longer has is retired. Retiring all and writing them back would record every
        # unchanged basin twice in the row history (gone, then back).
        cur.execute("""UPDATE geo.area a SET is_current=false WHERE a.dataset_id=%s AND a.is_current
                       AND NOT EXISTS (SELECT 1 FROM _basin_in b WHERE b.area_id = a.area_id)""", (ctx.dataset_id,))
    ctx.stats.update(basins=n, **{f"level_{k}": len(v) for k, v in levels.items()})
