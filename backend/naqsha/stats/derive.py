"""Derived statistics. Every derived value is stored under the dataset of its
main input, with estimate_type 'derived' and the formula in `methodology`, so
the provenance chain points at real published data. Rerunning is idempotent:
unchanged values are only touched, changed values supersede the old row, and a
value whose inputs are no longer current is withdrawn (kept, marked, not shown
as current).
"""
from __future__ import annotations

import json
import logging
from datetime import date

import psycopg

from ..core.db import connect
from ..ingest.framework import (Ctx, _flush_observations, ensure_indicators, log_relabelling, log_rewording,
                                withdraw_observations)
from .indicators import INDICATORS

log = logging.getLogger(__name__)


def _ctx(conn: psycopg.Connection, dataset_id: str) -> Ctx | None:
    ds = conn.execute("SELECT * FROM meta.dataset WHERE dataset_id=%s", (dataset_id,)).fetchone()
    if not ds or not ds["current_version_id"]:
        log.warning("derive: %s has no published version, skipped", dataset_id)
        return None
    ctx = Ctx(conn=conn, dataset=dict(ds), run_id=0)
    ctx.version_id = ds["current_version_id"]
    return ctx


INPUT_GONE = "an input of this derived value was withdrawn or is no longer current"


def _store(ctx: Ctx, outputs: tuple[str, ...], period: str | None = None) -> int:
    """Write this run's derived values, then withdraw the ones it did not produce again.

    A derived value exists only while its inputs do: when a reviewer withdraws an input, or a source
    revises it away, the value computed from it must not stay public. The scope is what the calling
    function owns: these output indicators in this dataset, for one period label or (None) for all."""
    _flush_observations(ctx)
    log_rewording(ctx, "derive", "derived values computed again")
    log_relabelling(ctx, "derive", "derived values computed again")
    produced = {(o["indicator_id"], o["entity_id"], o["disagg"], o["period_label"]) for o in ctx._obs}
    rows = ctx.conn.execute(
        "SELECT obs_id, indicator_id, entity_id, disagg, period_label FROM stat.observation "
        "WHERE is_current AND dataset_id=%s AND estimate_type='derived' AND indicator_id = ANY(%s) "
        "AND (%s::text IS NULL OR period_label=%s)", (ctx.dataset_id, list(outputs), period, period)).fetchall()
    stale = [r["obs_id"] for r in rows
             if (r["indicator_id"], r["entity_id"], r["disagg"], r["period_label"]) not in produced]
    withdrawn = withdraw_observations(ctx.conn, stale, ctx.dataset_id, INPUT_GONE)
    if withdrawn:
        log.info("derive: withdrew %s value(s) of %s in %s: inputs gone", withdrawn, ", ".join(outputs), ctx.dataset_id)
    return len(ctx._obs)


def _ratio(conn, dataset_id: str, out: str, num: tuple[str, str, str], den: tuple[str, str, str], scale: float,
           formula: str, den_dataset: str | None = None, levels=(0, 1, 2), digits: int = 2,
           notes: dict[str, str] | None = None) -> int:
    """out = num / den * scale, matched on entity. num/den = (indicator, disagg, period_label).
    notes: an optional note for the value of some entities, by entity id."""
    ctx = _ctx(conn, dataset_id)
    if not ctx:
        return 0
    rows = conn.execute(
        """SELECT n.entity_id, n.value::float8 AS nv, d.value::float8 AS dv, n.period_label, n.period_start, n.period_end,
                  n.confidence, n.verification_status
           FROM stat.observation n
           JOIN stat.observation d ON d.entity_id = n.entity_id AND d.is_current AND d.indicator_id = %s
                AND d.disagg = %s AND d.period_label = %s AND d.dataset_id = %s
           JOIN geo.entity e ON e.entity_id = n.entity_id
           WHERE n.is_current AND n.indicator_id = %s AND n.disagg = %s AND n.period_label = %s AND n.dataset_id = %s
             AND e.level = ANY(%s)""",
        (den[0], den[1], den[2], den_dataset or dataset_id, num[0], num[1], num[2], dataset_id, list(levels))).fetchall()
    for r in rows:
        if not r["dv"]:
            continue
        ctx.obs(out, r["entity_id"], round(r["nv"] / r["dv"] * scale, digits), period_label=r["period_label"],
                period_start=r["period_start"], period_end=r["period_end"], estimate_type="derived",
                confidence=r["confidence"], verification_status=r["verification_status"], methodology=formula,
                boundary_basis="Same units as the inputs", notes=(notes or {}).get(r["entity_id"]))
    return _store(ctx, (out,), num[2])


def _sum_obs(conn, dataset_id: str, out: str, parts: list[tuple[str, str]], period: str, formula: str) -> int:
    """Sum several indicators into a temporary 'sum' disagg used as numerator (stored as its own row)."""
    ctx = _ctx(conn, dataset_id)
    if not ctx:
        return 0
    cond = " OR ".join(["(indicator_id=%s AND disagg=%s)"] * len(parts))
    args = [a for p in parts for a in p]
    rows = conn.execute(
        f"""SELECT entity_id, sum(value)::float8 v, count(*) n, min(period_start) ps, max(period_end) pe
            FROM stat.observation WHERE is_current AND dataset_id=%s AND period_label=%s AND ({cond})
            GROUP BY entity_id""", [dataset_id, period, *args]).fetchall()
    for r in rows:
        if r["n"] != len(parts):
            continue
        ctx.obs(out, r["entity_id"], r["v"], period_label=period, period_start=r["ps"],
                period_end=r["pe"], estimate_type="derived", confidence="medium", verification_status="verified",
                methodology=formula)
    return _store(ctx, (out,), period)


def density(conn) -> int:
    """People per km2 for every population dataset and period, on the COD-AB v04 area."""
    n = 0
    for ds in ("gsia.pop1405", "codps.pop2027", "worldpop.pop", "wb.wdi"):
        ctx = _ctx(conn, ds)
        if not ctx:
            continue
        ind = "pop.modeled" if ds == "worldpop.pop" else "pop.total"
        rows = conn.execute(
            """SELECT o.entity_id, o.value::float8 v, e.area_km2::float8 a, o.period_label, o.period_start, o.period_end,
                      o.confidence, o.verification_status
               FROM stat.observation o JOIN geo.entity e USING (entity_id)
               WHERE o.is_current AND o.dataset_id=%s AND o.indicator_id=%s AND o.disagg='total' AND e.area_km2 > 0""",
            (ds, ind)).fetchall()
        for r in rows:
            # WorldPop's national figure is its whole grid, which reaches a little beyond the COD-AB outline.
            whole_grid = ds == "worldpop.pop" and r["entity_id"] == "AF"
            ctx.obs("pop.density", r["entity_id"], round(r["v"] / r["a"], 2), period_label=r["period_label"],
                    period_start=r["period_start"], period_end=r["period_end"], estimate_type="derived",
                    confidence=r["confidence"], verification_status=r["verification_status"],
                    methodology=f"{ind} ({ds}) / area of the COD-AB v04 polygon (geodesic km²).",
                    boundary_basis="COD-AB v04",
                    notes=("The population is WorldPop's whole grid, which reaches a little beyond the COD-AB border, "
                           "so this is slightly higher than the provinces' figures imply.") if whole_grid else None)
        n += _store(ctx, ("pop.density",))
    return n


# connectors/population.py writes this on the GSIA urban rows of the provinces whose urban areas GSIA has not received.
GSIA_NO_URBAN_MARK = "GSIA has no urban areas on record"


def gsia_urban_share_notes(urban_notes: dict[str, str | None], national: dict[str, float]) -> dict[str, str]:
    """Notes for GSIA urban shares, by entity. The national share divides by a total that includes the nomads,
    whom GSIA counts as neither rural nor urban; a 0 share where GSIA has no urban areas on record is not a
    true 0. urban_notes: notes of the pop.urban rows; national: AF pop.urban, pop.settled and pop.nomadic."""
    out = {}
    for eid, note in urban_notes.items():
        if eid != "AF" and note and GSIA_NO_URBAN_MARK in note:
            where = "this province" if len(eid) == 4 else "this district's province"
            out[eid] = (f"GSIA has no urban areas on record for {where} yet, so this share is 0 by GSIA's records, "
                        "not because there are no towns.")
    urban, settled, nomads = national.get("pop.urban"), national.get("pop.settled"), national.get("pop.nomadic")
    if urban is not None and settled and nomads:
        out["AF"] = (f"Urban population divided by the whole population, including the {nomads:,.0f} nomadic (Kuchi) "
                     f"people, whom GSIA counts as neither rural nor urban. Of the settled population, "
                     f"{urban / settled * 100:.1f} percent is urban.")
    return out


def _gsia_urban_share_inputs(conn, period: str) -> tuple[dict[str, str | None], dict[str, float]]:
    rows = conn.execute(
        """SELECT indicator_id, entity_id, value::float8 v, notes FROM stat.observation
           WHERE is_current AND dataset_id = 'gsia.pop1405' AND period_label = %s AND disagg = 'total'
             AND (indicator_id = 'pop.urban' OR (entity_id = 'AF' AND indicator_id IN ('pop.settled', 'pop.nomadic')))""",
        (period,)).fetchall()
    return ({r["entity_id"]: r["notes"] for r in rows if r["indicator_id"] == "pop.urban"},
            {r["indicator_id"]: r["v"] for r in rows if r["entity_id"] == "AF"})


# OpenStreetMap lines (hot.roads, hot.waterways). Province polygons are cut into pieces of at most this many points
# before lines are tested against them; the pieces do not overlap, so the lengths are the same, only found faster.
SUBDIVIDE_POINTS = 256
MAIN_ROADS = ("motorway", "trunk", "primary", "secondary", "trunk_link", "primary_link", "secondary_link")
CUT_AT_BOUNDARY = ("cut at the COD-AB v04 province boundary: a line that crosses it counts in each province for the part "
                   "inside it, and a part outside every province counts nowhere. The national figure is the sum of the "
                   "provinces.")


def _km_inside_provinces(conn, dataset_id: str, layer: str,
                         classes: tuple[str, ...] | None = None) -> dict[str, dict[str, float]]:
    """Length in km of the current lines of one dataset inside each province, by class.

    Each line is cut at the province boundary. A line inside one piece of a province keeps its stored length
    (geodesic, connectors/osm.py); the part of a line inside a piece is measured the same way. The HOT exports
    reach 10 km past the border, and what lies outside every province is not counted."""
    rows = conn.execute(
        """WITH piece AS MATERIALIZED (
             SELECT entity_id, ST_Subdivide(geom, %(pts)s) g FROM geo.boundary WHERE is_primary AND level = 1)
           SELECT p.entity_id unit, n.class,
                  sum(CASE WHEN ST_CoveredBy(n.geom, p.g) THEN n.length_km::float8
                           ELSE ST_Length(ST_Intersection(n.geom, p.g)::geography) / 1000 END) km
           FROM piece p JOIN geo.network n ON n.geom && p.g AND ST_Intersects(p.g, n.geom)
           WHERE n.is_current AND n.dataset_id = %(d)s AND n.layer = %(layer)s
             AND (%(classes)s::text[] IS NULL OR n.class = ANY(%(classes)s::text[]))
           GROUP BY 1, 2""",
        {"pts": SUBDIVIDE_POINTS, "d": dataset_id, "layer": layer,
         "classes": list(classes) if classes else None}).fetchall()
    out: dict[str, dict[str, float]] = {}
    for r in rows:
        out.setdefault(r["unit"], {})[r["class"]] = r["km"]
    return out


def _osm_day(conn, ctx: Ctx) -> tuple[date, str]:
    """(day, what that day is) of the OpenStreetMap data behind a HOT export. The day is the snapshot date of the
    export, which the loader records with the published version (connectors/osm.py, 'osm_snapshot'): 'snapshot'.
    A version with none recorded falls back to the day the source last changed the file ('file'), and only then
    to today ('run')."""
    r = conn.execute("SELECT validation->>'osm_snapshot' snap, source_modified_at FROM meta.dataset_version "
                     "WHERE version_id=%s", (ctx.version_id,)).fetchone()
    try:
        if r and r["snap"]:
            return date.fromisoformat(r["snap"]), "snapshot"
    except ValueError:
        pass
    if r and r["source_modified_at"]:
        return r["source_modified_at"].date(), "file"
    return date.today(), "run"


OSM_DATED_BY = {
    "snapshot": "OpenStreetMap as mapped on {d} (the snapshot date of the HOT export).",
    "file": "The HOT export gives no date for its data: figures are dated by the day the file last changed ({d}).",
    "run": "The HOT export gives no date for its data: figures are dated by the day they were computed ({d}).",
}


def _osm_period(day: date, basis: str = "snapshot") -> dict:
    """Period and labels of a value computed from an OpenStreetMap export dated `day`. The note says what the day
    is: only a snapshot date recorded with the version is called one."""
    return dict(period_label=f"{day:%Y-%m}", period_start=day.replace(day=1), period_end=day,
                estimate_type="derived", confidence="low", verification_status="provisional",
                boundary_basis="COD-AB v04 provinces", notes=OSM_DATED_BY[basis].format(d=f"{day.day} {day:%B %Y}"))


def roads(conn) -> int:
    ctx = _ctx(conn, "hot.roads")
    if not ctx:
        return 0
    conn.execute("""UPDATE geo.network n SET adm1_id = b.entity_id FROM geo.boundary b
                    WHERE n.is_current AND n.adm1_id IS NULL AND b.is_primary AND b.level = 1
                      AND ST_Intersects(b.geom, ST_PointOnSurface(n.geom))""")
    km = {unit: (sum(c.values()), sum(v for k, v in c.items() if k in MAIN_ROADS))
          for unit, c in _km_inside_provinces(conn, "hot.roads", "road").items()}
    if km:
        km["AF"] = (sum(t for t, _ in km.values()), sum(m for _, m in km.values()))
    area = {r["entity_id"]: float(r["area_km2"] or 0) for r in conn.execute("SELECT entity_id, area_km2 FROM geo.entity")}
    common = _osm_period(*_osm_day(conn, ctx))
    for unit, (total, main) in km.items():
        ctx.obs("transport.road_km", unit, round(total), methodology=(
            "Sum of the lengths of OpenStreetMap roads (motorway to track, with residential streets), "
            + CUT_AT_BOUNDARY), **common)
        ctx.obs("transport.main_road_km", unit, round(main), methodology=(
            "Sum of the lengths of OpenStreetMap main roads (motorway, trunk, primary and secondary, with their links), "
            + CUT_AT_BOUNDARY), **common)
        if area.get(unit):
            ctx.obs("transport.road_density", unit, round(total / area[unit] * 100, 2),
                    methodology="Mapped road km / COD-AB area km² x 100.", **common)
    # Earlier months stay as they are: each is what was mapped at that time.
    return _store(ctx, ("transport.road_km", "transport.main_road_km", "transport.road_density"), common["period_label"])


def canals(conn) -> int:
    """Mapped canal length by province. A province with no mapped canal gets no value, not a zero: the map may
    simply not show its canals yet. Nor does a province whose mapped canals come to less than half a km, which
    would show as 0."""
    ctx = _ctx(conn, "hot.waterways")
    if not ctx:
        return 0
    conn.execute("""UPDATE geo.network n SET adm1_id = b.entity_id FROM geo.boundary b
                    WHERE n.is_current AND n.dataset_id = 'hot.waterways' AND n.adm1_id IS NULL AND b.is_primary AND b.level = 1
                      AND ST_Intersects(b.geom, ST_PointOnSurface(n.geom))""")
    km = {unit: c.get("canal", 0.0)
          for unit, c in _km_inside_provinces(conn, "hot.waterways", "waterway", ("canal",)).items()}
    if km:
        km["AF"] = sum(km.values())
    common = _osm_period(*_osm_day(conn, ctx))
    for unit, total in km.items():
        if round(total) > 0:
            ctx.obs("land.canal_km", unit, round(total), methodology=(
                "Sum of the lengths of OpenStreetMap waterways tagged as canals, " + CUT_AT_BOUNDARY), **common)
    return _store(ctx, ("land.canal_km",), common["period_label"])


QUAKE_METHOD = ("Count of the earthquakes of magnitude 4.0 or more in the USGS ComCat catalogue whose epicentre lies "
                "inside the unit, from 1 January 1990 to the latest fetch. It counts the earthquakes USGS has "
                "recorded: 0 means none is recorded.")
QUAKE_NONE = "No earthquake of magnitude 4.0 or more recorded since 1990."


def quake_values(rows: list[dict], units: list[str]) -> list[tuple[str, int, str]]:
    """(unit, count, note) for the country and every unit, 0 where no epicentre lies. The USGS query covers the whole
    country (ingest/connectors/international.py BBOX) and a list that may be cut short is held for review, so no
    epicentre in a unit is a true count of 0, not a gap in the data."""
    found = {r["unit"]: r for r in rows}
    out = []
    for unit in dict.fromkeys(["AF", *units, *found]):
        r = found.get(unit)
        out.append((unit, r["n"], f"Largest: M{r['mx']:.1f}") if r else (unit, 0, QUAKE_NONE))
    return out


# The national count only grows (it counts from 1990): a run that would bring it below this share of the stored count
# is reading events that lost their place, not fewer earthquakes.
QUAKE_KEEP_SHARE = 0.7


def quake_skip_reason(af_placed: int, events: int, af_current: float | None) -> str | None:
    """Why this run must not rewrite the counts, or None. quake_values writes 0 wherever no event is placed, so events
    that lost their province (a failed placement, a boundary reload) would turn every count into a confident 0."""
    if not af_placed:
        return f"none of the {events:,} earthquakes of M4+ in the events table is placed in Afghanistan"
    if af_current and af_placed < QUAKE_KEEP_SHARE * af_current:
        return f"the national count would fall from {af_current:,.0f} to {af_placed:,}"
    return None


def quakes(conn) -> int:
    ctx = _ctx(conn, "usgs.quakes")
    if not ctx:
        return 0
    today = date.today()
    rows = conn.execute(
        """SELECT unit, count(*) n, max(magnitude)::float8 mx FROM (
             SELECT adm2_id unit, magnitude FROM geo.event WHERE kind='earthquake' AND magnitude >= 4 AND adm2_id IS NOT NULL
             UNION ALL SELECT adm1_id, magnitude FROM geo.event WHERE kind='earthquake' AND magnitude >= 4 AND adm1_id IS NOT NULL
             UNION ALL SELECT 'AF', magnitude FROM geo.event WHERE kind='earthquake' AND magnitude >= 4 AND adm1_id IS NOT NULL
           ) s GROUP BY unit""").fetchall()
    events = conn.execute("SELECT count(*) n FROM geo.event WHERE kind='earthquake' AND magnitude >= 4").fetchone()["n"]
    now = conn.execute("SELECT value::float8 v FROM stat.observation WHERE dataset_id='usgs.quakes' AND is_current "
                       "AND indicator_id='hazard.quakes_m4' AND entity_id='AF' AND disagg='total' "
                       "ORDER BY period_end DESC LIMIT 1").fetchone()
    skip = quake_skip_reason(next((r["n"] for r in rows if r["unit"] == "AF"), 0), events, now and now["v"])
    if skip:
        log.warning("derive: earthquake counts kept as they are, not computed again: %s", skip)
        return 0
    # The units events are placed in (framework.assign_admin): primary COD-AB districts, and their provinces.
    units = [r["entity_id"] for r in conn.execute(
        "SELECT DISTINCT entity_id, level FROM geo.boundary WHERE is_primary AND level IN (1, 2) "
        "ORDER BY level, entity_id").fetchall()]
    for unit, n, note in quake_values(rows, units):
        ctx.obs("hazard.quakes_m4", unit, n, period_label=f"1990-{today:%Y}", period_start=date(1990, 1, 1),
                period_end=today, estimate_type="derived", confidence="high", verification_status="verified",
                boundary_basis="COD-AB v04", methodology=QUAKE_METHOD, notes=note)
    return _store(ctx, ("hazard.quakes_m4",), f"1990-{today:%Y}")


def population_conflict(conn) -> int:
    """National population disagrees across official, interim and UN-modelled sources: record it for review once."""
    rows = conn.execute(
        """SELECT DISTINCT ON (dataset_id) dataset_id, value::float8 v, period_label FROM stat.observation
           WHERE is_current AND indicator_id='pop.total' AND entity_id='AF' AND disagg='total'
           ORDER BY dataset_id, period_end DESC""").fetchall()
    vals = {r["dataset_id"]: (r["v"], r["period_label"]) for r in rows}
    if len(vals) < 2:
        return 0
    lo, hi = min(v[0] for v in vals.values()), max(v[0] for v in vals.values())
    if hi / lo < 1.05:
        return 0
    exists = conn.execute("SELECT 1 FROM meta.review_item WHERE kind='conflict' AND indicator_id='pop.total' "
                          "AND entity_id='AF' AND status='open'").fetchone()
    if exists:
        return 0
    conn.execute(
        "INSERT INTO meta.review_item (kind, severity, entity_id, indicator_id, title, payload) "
        "VALUES ('conflict','warning','AF','pop.total',%s,%s)",
        (f"National population differs by {hi / lo - 1:.0%} between sources",
         json.dumps({k: {"value": v[0], "period": v[1]} for k, v in vals.items()})))
    return 1


def derive_all() -> dict:
    out = {}
    with connect(autocommit=False) as conn:
        ensure_indicators(conn, INDICATORS)
        out["density"] = density(conn)
        for ds, period in (("gsia.pop1405", "2026-27"), ("codps.pop2027", "2027")):
            notes = gsia_urban_share_notes(*_gsia_urban_share_inputs(conn, period)) if ds == "gsia.pop1405" else None
            out[f"urban_share:{ds}"] = _ratio(conn, ds, "pop.urban_share", ("pop.urban", "total", period),
                                              ("pop.total", "total", period), 100, "Urban / total population x 100.",
                                              notes=notes)
        y = "2024-25"
        out["beds_per_10k"] = _ratio(conn, "gsia.health", "health.beds_per_10k", ("health.beds", "total", y),
                                     ("pop.settled", "total", y), 10_000,
                                     "Beds in Ministry of Public Health hospitals 2024-25 (GSIA table 6-3) / GSIA "
                                     "settled population 2024-25 x 10,000.",
                                     den_dataset="gsia.pop1405", levels=(0, 1))
        out["public_facilities"] = _sum_obs(conn, "gsia.health", "health.public_facilities", [("health.hospitals", "total"), ("health.chc", "total"),
                                                            ("health.bhc", "total"), ("health.shc", "total")], y,
                 "Hospitals + comprehensive + basic + sub health centres of the Ministry of Public Health "
                 "(GSIA 2024-25, tables 6-3 and 6-4).")
        out["facilities_per_100k"] = _ratio(
            conn, "gsia.health", "health.facilities_per_100k", ("health.public_facilities", "total", y),
            ("pop.settled", "total", y), 100_000,
            "(Ministry of Public Health hospitals + CHC + BHC + SHC, GSIA 2024-25) / GSIA settled population "
            "2024-25 x 100,000.",
            den_dataset="gsia.pop1405", levels=(0, 1))
        out["doctors_per_100k"] = _ratio(
            conn, "gsia.health", "health.doctors_per_100k", ("health.doctors", "total", y), ("pop.settled", "total", y),
            100_000, "Ministry of Public Health doctors 2024-25 (GSIA table 6-8) / GSIA settled population 2024-25 "
                     "x 100,000.", den_dataset="gsia.pop1405",
            levels=(0, 1))
        out["schools_per_100k"] = _ratio(
            conn, "gsia.education", "edu.schools_per_100k", ("edu.schools", "total", y), ("pop.settled", "total", y),
            100_000, "GSIA schools 2024-25 / GSIA settled population 2024-25 x 100,000.", den_dataset="gsia.pop1405",
            levels=(0, 1))
        out["pupil_teacher"] = _ratio(conn, "gsia.education", "edu.pupil_teacher", ("edu.students", "public", y),
                                      ("edu.teachers", "public", y), 1,
                                      "Government school students / government school teachers (GSIA 2024-25). "
                                      "Private schools are not counted.", digits=1)
        out["girls_share"] = _ratio(conn, "gsia.education", "edu.students_female_share",
                                    ("edu.students", "public_f", y), ("edu.students", "public", y), 100,
                                    "Girls / all students in government schools x 100 (GSIA 2024-25). "
                                    "Private schools are not counted.", digits=1)
        out["wheat_irrigated"] = _ratio(conn, "gsia.agriculture", "agri.wheat_irrigated_share",
                                        ("agri.wheat_prod", "irrigated", "2025-26"), ("agri.wheat_prod", "total", "2025-26"),
                                        100, "Irrigated / total wheat production x 100 (GSIA 2025-26).", digits=1)
        out["roads"] = roads(conn)
        out["canals"] = canals(conn)
        out["quakes"] = quakes(conn)
        out["conflicts"] = population_conflict(conn)
        conn.commit()
    return out
