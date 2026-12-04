"""Public read API. Every number leaves with its dataset, source, tier, period and status."""
from __future__ import annotations

import csv
import io
import json
import re
import time
from datetime import date
from statistics import median
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from . import db
from .security import declared_query_only

router = APIRouter(prefix="/api", dependencies=[Depends(declared_query_only)])
ENTITY_RE = re.compile(r"^AF(\d{2}(\d{2})?)?$")
IND_RE = re.compile(r"^[a-z0-9_.]{2,60}$")
DS_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{1,60}$")
_cache: dict[str, tuple[float, Any]] = {}


def cached(key: str, ttl: float, fn):
    hit = _cache.get(key)
    now = time.monotonic()
    if hit and now - hit[0] < ttl:
        return hit[1]
    val = fn()
    _cache[key] = (now, val)
    return val


def _check_entity(eid: str) -> str:
    if not ENTITY_RE.match(eid):
        raise HTTPException(404, "Unknown place")
    return eid


def _check_indicator(iid: str) -> str:
    if not IND_RE.match(iid):
        raise HTTPException(404, "Unknown indicator")
    return iid


def _num(v):
    if v is None:
        return None
    f = float(v)
    return int(f) if f.is_integer() and abs(f) < 1e15 else f


def _prov(r: dict) -> dict:
    return dict(dataset_id=r["dataset_id"], dataset=r.get("dataset_title"), source=r.get("source_name"),
                organization=r.get("source_org"), tier=r.get("tier"), period=r["period_label"],
                period_start=str(r["period_start"]), period_end=str(r["period_end"]), estimate_type=r["estimate_type"],
                confidence=r["confidence"], status=r["verification_status"],
                published=str(r["publication_date"]) if r.get("publication_date") else None,
                ingested=r["ingested_at"].isoformat() if r.get("ingested_at") else None,
                verified=r["last_verified_at"].isoformat() if r.get("last_verified_at") else None,
                methodology=r.get("methodology"), boundary_basis=r.get("boundary_basis"), notes=r.get("notes"),
                url=r.get("source_url"))


# ------------------------------------------------------------------ meta

def _indicator_catalogue() -> dict[str, dict]:
    inds = {r["indicator_id"]: dict(r, coverage={}) for r in db.rows(
        "SELECT indicator_id, domain, name_en, name_prs, name_ps, unit, unit_type, decimals, description, higher_is, "
        "aggregation, is_derived, derivation, preferred_datasets FROM stat.indicator")}
    for r in db.rows(
            """SELECT o.indicator_id, e.level, o.dataset_id, count(DISTINCT o.entity_id) n, max(o.period_label) latest,
                      count(DISTINCT o.period_label) periods
               FROM stat.observation o JOIN geo.entity e USING (entity_id)
               WHERE o.is_current AND o.disagg = 'total' GROUP BY 1,2,3"""):
        i = inds.get(r["indicator_id"])
        if i:
            i["coverage"].setdefault(str(r["level"]), []).append(
                dict(dataset_id=r["dataset_id"], units=r["n"], latest=r["latest"], periods=r["periods"]))
    return {k: v for k, v in inds.items() if v["coverage"]}


def catalogue() -> dict[str, dict]:
    return cached("catalogue", 120, _indicator_catalogue)


@router.get("/meta")
def meta() -> dict:
    def build():
        counts = db.one(
            """SELECT (SELECT count(*) FROM geo.entity WHERE level=1) provinces,
                      (SELECT count(*) FROM geo.entity WHERE level=2) districts,
                      (SELECT count(*) FROM stat.observation WHERE is_current) observations,
                      (SELECT count(*) FROM stat.observation WHERE NOT is_current) superseded,
                      (SELECT count(*) FROM meta.dataset WHERE current_version_id IS NOT NULL) datasets,
                      (SELECT count(*) FROM meta.source) sources,
                      (SELECT count(DISTINCT source_id) FROM meta.dataset WHERE current_version_id IS NOT NULL) sources_used,
                      (SELECT count(*) FROM geo.feature WHERE is_current AND adm1_id IS NOT NULL) features,
                      (SELECT count(*) FROM geo.event) events,
                      (SELECT count(*) FROM stat.price) prices,
                      (SELECT count(*) FROM geo.network WHERE is_current) segments,
                      (SELECT count(*) FROM org.organization) organizations,
                      (SELECT count(*) FROM meta.review_item WHERE status='open') open_reviews,
                      (SELECT max(last_changed_at) FROM meta.dataset) last_changed,
                      (SELECT max(last_checked_at) FROM meta.dataset) last_checked""")
        # A stored point with no province lies outside the boundaries used here (the OpenStreetMap extract reaches
        # a little past the border). It is never drawn, so it is not counted or searched either.
        layers = db.rows("""SELECT layer, subtype, count(*) n FROM geo.feature WHERE is_current AND adm1_id IS NOT NULL
                            GROUP BY 1,2 ORDER BY 1,3 DESC""")
        areas = db.rows("SELECT layer, count(*) n FROM geo.area WHERE is_current GROUP BY 1 ORDER BY 1")
        networks = db.rows("SELECT dataset_id, count(*) n FROM geo.network WHERE is_current GROUP BY 1 ORDER BY 1")
        return dict(counts={k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in counts.items()},
                    layers=layers, areas=areas, networks=networks, indicators=list(catalogue().values()))
    return cached("meta", 60, build)


@router.get("/entities")
def entities(level: int = Query(1, ge=0, le=2), parent: str | None = None) -> list[dict]:
    if parent:
        _check_entity(parent)
    return db.rows(
        """SELECT entity_id, parent_id, level, name_en, name_prs, coalesce(name_ps, name_prs) name_ps, adm_type,
                  area_km2::float8 area_km2, ST_X(centroid) lon, ST_Y(centroid) lat
           FROM geo.entity WHERE level=%s AND (%s::text IS NULL OR parent_id=%s) ORDER BY name_en""",
        (level, parent, parent))


@router.get("/labels.geojson")
def labels() -> Response:
    def build():
        rs = db.rows("""SELECT e.entity_id, e.level, e.name_en, e.name_prs, coalesce(e.name_ps, e.name_prs) name_ps,
                               ST_X(ST_PointOnSurface(b.geom)) lon, ST_Y(ST_PointOnSurface(b.geom)) lat, e.area_km2::float8 a
                        FROM geo.entity e JOIN geo.boundary b USING (entity_id) WHERE b.is_primary AND e.level IN (1,2)""")
        fc = dict(type="FeatureCollection", features=[
            dict(type="Feature", geometry=dict(type="Point", coordinates=[round(r["lon"], 5), round(r["lat"], 5)]),
                 properties=dict(id=r["entity_id"], level=r["level"], en=r["name_en"], prs=r["name_prs"], ps=r["name_ps"],
                                 a=r["a"])) for r in rs])
        return json.dumps(fc, ensure_ascii=False)
    return Response(cached("labels", 600, build), media_type="application/geo+json")


# ------------------------------------------------------------------ choropleth

def _pick_dataset(iid: str, level: int, dataset: str | None, period: str | None, disagg: str) -> tuple[str, str]:
    cands = db.rows(
        """SELECT o.dataset_id, o.period_label, count(*) n, max(o.period_end) pe,
                  coalesce(array_position(i.preferred_datasets, o.dataset_id), 99) pref, min(s.tier) tier
           FROM stat.observation o JOIN geo.entity e USING (entity_id) JOIN stat.indicator i USING (indicator_id)
           JOIN meta.dataset d ON d.dataset_id = o.dataset_id JOIN meta.source s ON s.source_id = d.source_id
           WHERE o.is_current AND o.indicator_id=%s AND e.level=%s AND o.disagg=%s
           GROUP BY 1,2,5 ORDER BY 5, 6, 4 DESC""", (iid, level, disagg))
    if dataset:
        cands = [c for c in cands if c["dataset_id"] == dataset]
    if period:
        cands = [c for c in cands if c["period_label"] == period]
    if not cands:
        raise HTTPException(404, "No data for this indicator at this level")
    best = max(c["n"] for c in cands)
    # Prefer the most-preferred dataset whose latest period covers most units; avoid thin, partial periods.
    for c in cands:
        if c["n"] >= 0.6 * best:
            return c["dataset_id"], c["period_label"]
    return cands[0]["dataset_id"], cands[0]["period_label"]


@router.get("/choropleth")
def choropleth(indicator: str, level: int = Query(1, ge=1, le=2), dataset: str | None = None,
               period: str | None = None, disagg: str = "total", parent: str | None = None) -> dict:
    iid = _check_indicator(indicator)
    if dataset and not DS_RE.match(dataset):
        raise HTTPException(404)
    ind = catalogue().get(iid)
    if not ind:
        raise HTTPException(404, "Unknown indicator")
    ds, pl = _pick_dataset(iid, level, dataset, period, disagg)
    rs = db.rows(
        """SELECT v.* FROM stat.v_obs v JOIN geo.entity e USING (entity_id)
           WHERE v.indicator_id=%s AND v.dataset_id=%s AND v.period_label=%s AND v.disagg=%s AND e.level=%s
             AND (%s::text IS NULL OR e.parent_id=%s)""", (iid, ds, pl, disagg, level, parent, parent))
    values = {r["entity_id"]: _num(r["value"]) for r in rs}
    vals = sorted(v for v in values.values() if v is not None)
    breaks = []
    if vals:
        k = 6
        breaks = [vals[min(len(vals) - 1, int(len(vals) * q / k))] for q in range(1, k)]
    nat = db.one("SELECT * FROM stat.v_obs WHERE indicator_id=%s AND entity_id='AF' AND dataset_id=%s AND period_label=%s "
                 "AND disagg=%s", (iid, ds, pl, disagg))
    # Each source and period, with the period's dates: the time slider spaces periods as far apart as they are.
    alts = db.rows(
        """SELECT o.dataset_id, d.title, o.period_label, min(o.period_start)::text period_start,
                  max(o.period_end)::text period_end, count(*) n
           FROM stat.observation o JOIN geo.entity e USING (entity_id) JOIN meta.dataset d ON d.dataset_id=o.dataset_id
           WHERE o.is_current AND o.indicator_id=%s AND e.level=%s AND o.disagg=%s
           GROUP BY 1,2,3 ORDER BY 1, 4 DESC, 3 DESC""",
        (iid, level, disagg))
    disaggs = [r["disagg"] for r in db.rows(
        "SELECT DISTINCT disagg FROM stat.observation WHERE is_current AND indicator_id=%s AND dataset_id=%s "
        "AND period_label=%s ORDER BY 1", (iid, ds, pl))]
    caveats = db.one("SELECT caveats FROM meta.dataset WHERE dataset_id=%s", (ds,))
    return dict(indicator={k: ind[k] for k in ("indicator_id", "name_en", "name_prs", "name_ps", "unit", "unit_type",
                                                "decimals", "higher_is", "domain", "description", "derivation")},
                level=level, disagg=disagg, disaggs=disaggs, values=values,
                ci={r["entity_id"]: [_num(r["value_low"]), _num(r["value_high"])] for r in rs if r["value_low"] is not None},
                status={r["entity_id"]: r["verification_status"] for r in rs},
                stats=dict(min=vals[0] if vals else None, max=vals[-1] if vals else None,
                           median=median(vals) if vals else None, count=len(vals), breaks=breaks),
                national=_num(nat["value"]) if nat else None,
                provenance=_prov(rs[0]) | {"caveats": caveats["caveats"] if caveats else None} if rs else None,
                alternatives=alts)


@router.get("/rank")
def rank(indicator: str, level: int = Query(1, ge=1, le=2), dataset: str | None = None, period: str | None = None,
         parent: str | None = None, disagg: str = "total") -> dict:
    c = choropleth(indicator, level, dataset, period, disagg, parent)
    names = {r["entity_id"]: r for r in db.rows("SELECT entity_id, name_en, name_prs, coalesce(name_ps,name_prs) name_ps, "
                                                 "parent_id FROM geo.entity WHERE level=%s", (level,))}
    order = sorted(c["values"].items(), key=lambda kv: (kv[1] is None, -(kv[1] or 0)))
    return dict(indicator=c["indicator"], provenance=c["provenance"], national=c["national"],
                items=[dict(entity_id=e, value=v, **{k: names.get(e, {}).get(k) for k in
                                                     ("name_en", "name_prs", "name_ps", "parent_id")})
                       for e, v in order])


# ------------------------------------------------------------------ entity profile

@router.get("/entity/{eid}")
def entity(eid: str) -> dict:
    eid = _check_entity(eid)
    e = db.one("""SELECT entity_id, level, kind, parent_id, name_en, name_prs, coalesce(name_ps, name_prs) name_ps,
                         name_ps IS NULL AS ps_missing, name_ps_dataset AS ps_source, adm_type,
                         area_km2::float8 area_km2, ST_X(centroid) lon,
                         ST_Y(centroid) lat, ST_XMin(bbox) x0, ST_YMin(bbox) y0, ST_XMax(bbox) x1, ST_YMax(bbox) y1,
                         dataset_id, confidence, verification_status
                  FROM geo.entity WHERE entity_id=%s""", (eid,))
    if not e:
        raise HTTPException(404, "Unknown place")
    chain = db.rows("""WITH RECURSIVE up AS (SELECT entity_id, parent_id, name_en, name_prs, name_ps, level FROM geo.entity
                         WHERE entity_id=%s UNION ALL SELECT p.entity_id, p.parent_id, p.name_en, p.name_prs, p.name_ps, p.level
                         FROM geo.entity p JOIN up ON p.entity_id = up.parent_id)
                       SELECT entity_id, name_en, name_prs, coalesce(name_ps, name_prs) name_ps, level FROM up
                       WHERE entity_id <> %s ORDER BY level""", (eid, eid))
    children = db.rows("SELECT entity_id, name_en, name_prs, coalesce(name_ps,name_prs) name_ps, adm_type FROM geo.entity "
                       "WHERE parent_id=%s ORDER BY name_en", (eid,))
    names = db.rows("SELECT DISTINCT name, lang FROM geo.entity_name WHERE entity_id=%s ORDER BY lang, name", (eid,))
    head = db.rows("SELECT * FROM stat.v_headline WHERE entity_id=%s AND disagg='total'", (eid,))
    cat = catalogue()
    # Rank among peers (same level, same dataset and period), with the peer count and how many other places share the
    # value (competition ranking: places with the same value share a rank, and the page says so).
    ranks = {r["indicator_id"]: r for r in db.rows(
        """WITH me AS (SELECT indicator_id, dataset_id, period_label, value FROM stat.v_headline WHERE entity_id=%s AND disagg='total')
           SELECT me.indicator_id, 1 + count(*) FILTER (WHERE o.value > me.value) AS rank, count(*) AS of,
                  count(*) FILTER (WHERE o.value = me.value) - 1 AS tied
           FROM me JOIN stat.observation o ON o.is_current AND o.indicator_id=me.indicator_id AND o.dataset_id=me.dataset_id
             AND o.period_label=me.period_label AND o.disagg='total'
           JOIN geo.entity pe ON pe.entity_id=o.entity_id AND pe.level=%s
           GROUP BY me.indicator_id""", (eid, e["level"]))} if e["level"] > 0 else {}
    alt_counts = {r["indicator_id"]: r["n"] for r in db.rows(
        "SELECT indicator_id, count(DISTINCT dataset_id) n FROM stat.observation WHERE is_current AND entity_id=%s "
        "AND disagg='total' GROUP BY 1", (eid,))}
    stats = []
    for r in head:
        i = cat.get(r["indicator_id"])
        if not i:
            continue
        rk = ranks.get(r["indicator_id"])
        stats.append(dict(indicator_id=r["indicator_id"], domain=i["domain"], name_en=i["name_en"], name_prs=i["name_prs"],
                          name_ps=i["name_ps"], unit=i["unit"], unit_type=i["unit_type"], decimals=i["decimals"],
                          higher_is=i["higher_is"], value=_num(r["value"]), low=_num(r["value_low"]),
                          high=_num(r["value_high"]), rank=rk["rank"] if rk and rk["of"] > 1 else None,
                          of=rk["of"] if rk else None, tied=rk["tied"] if rk and rk["of"] > 1 else None,
                          sources=alt_counts.get(r["indicator_id"], 1), **_prov(r)))
    area_source = _area_source(e)
    pop_alts = [dict(value=_num(r["value"]), **_prov(r)) for r in db.rows(
        """SELECT DISTINCT ON (dataset_id) * FROM stat.v_obs WHERE entity_id=%s AND indicator_id IN ('pop.total')
           AND disagg='total' ORDER BY dataset_id, period_end DESC""", (eid,))]
    col = "adm1_id" if e["level"] == 1 else "adm2_id"
    layers = db.rows(f"SELECT layer, subtype, count(*) n FROM geo.feature WHERE is_current AND {col}=%s GROUP BY 1,2 "
                     "ORDER BY 1, 3 DESC", (eid,)) if e["level"] > 0 else db.rows(
        "SELECT layer, subtype, count(*) n FROM geo.feature WHERE is_current AND adm1_id IS NOT NULL GROUP BY 1,2 "
        "ORDER BY 1,3 DESC")
    ecol = "adm1_id" if e["level"] == 1 else ("adm2_id" if e["level"] == 2 else None)
    where = f"AND {ecol}=%(e)s" if ecol else "AND adm1_id IS NOT NULL"
    quakes = db.rows(f"""SELECT event_id, occurred_at, magnitude::float8 mag, depth_km::float8 depth, title, source_url
                         FROM geo.event WHERE kind='earthquake' {where} ORDER BY magnitude DESC, occurred_at DESC LIMIT 5""",
                     {"e": eid})
    disasters = db.rows(f"""SELECT attrs->>'type' AS type, count(*) n, sum((attrs->>'people')::int) people,
                                   sum((attrs->>'killed')::int) killed, max(occurred_at) last
                            FROM geo.event WHERE kind='disaster' {where} GROUP BY 1 ORDER BY 2 DESC LIMIT 8""", {"e": eid})
    pres_where = "p.entity_id IN (SELECT entity_id FROM geo.entity WHERE parent_id=%(e)s)" if e["level"] == 1 else (
        "p.entity_id=%(e)s" if e["level"] == 2 else "true")
    sectors = db.rows(f"""SELECT sector, count(DISTINCT org_id) orgs FROM org.presence p WHERE {pres_where}
                          GROUP BY 1 ORDER BY 2 DESC""", {"e": eid})
    orgs = db.rows(f"""SELECT o.org_id, o.name, o.acronym, o.org_type, count(DISTINCT p.sector) sectors,
                              count(DISTINCT p.entity_id) districts
                       FROM org.presence p JOIN org.organization o USING (org_id) WHERE {pres_where}
                       GROUP BY 1,2,3,4 ORDER BY 6 DESC, 5 DESC LIMIT 12""", {"e": eid})
    # The list above stops at 12, so the page needs the place's own total to say how many work here in all.
    orgs_total = (db.one(f"""SELECT count(DISTINCT org_id) n FROM org.presence p JOIN org.organization o USING (org_id)
                             WHERE {pres_where}""", {"e": eid}) or {"n": 0})["n"]
    # How many mineral records here carry each class of their source: most are occurrences, and a profile must say so.
    mineral_classes = db.rows(f"""SELECT attrs->>'status' cls, count(*) n FROM geo.feature
                                  WHERE is_current AND layer='mineral' {where} GROUP BY 1 ORDER BY 2 DESC""", {"e": eid})
    return dict(entity=e, chain=chain, children=children, names=names, stats=stats, population=pop_alts,
                area_source=area_source, layers=layers, quakes=quakes, disasters=disasters, sectors=sectors,
                organizations=orgs, organizations_total=orgs_total, mineral_classes=mineral_classes)


def _area_source(e: dict) -> dict | None:
    """The record behind a place's area, in the shape of a value's provenance so the page gives it a source chip like
    any other figure. The area is measured on this site from the boundary file the place comes from (its dataset says
    so), so it is marked as computed here; the file gives no reference period, so none is invented."""
    if e["area_km2"] is None:
        return None
    r = db.one("""SELECT d.dataset_id, d.title, s.name source_name, s.organization source_org, s.tier, d.publication_date,
                         d.methodology, d.caveats, d.url, v.fetched_at
                  FROM meta.dataset d JOIN meta.source s ON s.source_id=d.source_id
                  LEFT JOIN meta.dataset_version v ON v.version_id=d.current_version_id
                  WHERE d.dataset_id=%s""", (e["dataset_id"],))
    if not r:
        return None
    return dict(dataset_id=r["dataset_id"], dataset=r["title"], source=r["source_name"], organization=r["source_org"],
                tier=r["tier"], period="", period_start="", period_end="", estimate_type="derived",
                confidence=e["confidence"], status=e["verification_status"],
                published=str(r["publication_date"]) if r["publication_date"] else None,
                ingested=r["fetched_at"].isoformat() if r["fetched_at"] else None, verified=None,
                methodology=r["methodology"], caveats=r["caveats"], boundary_basis=None, notes=None, url=r["url"])


@router.get("/entity/{eid}/series")
def series(eid: str, indicator: str, disagg: str = "total") -> dict:
    eid, iid = _check_entity(eid), _check_indicator(indicator)
    rs = db.rows("SELECT * FROM stat.v_obs WHERE entity_id=%s AND indicator_id=%s AND disagg=%s ORDER BY period_end",
                 (eid, iid, disagg))
    out: dict[str, dict] = {}
    for r in rs:
        s = out.setdefault(r["dataset_id"], dict(dataset_id=r["dataset_id"], dataset=r["dataset_title"],
                                                 source=r["source_name"], tier=r["tier"], points=[]))
        s["points"].append(dict(period=r["period_label"], start=str(r["period_start"]), end=str(r["period_end"]),
                                value=_num(r["value"]), low=_num(r["value_low"]), high=_num(r["value_high"]),
                                status=r["verification_status"], estimate_type=r["estimate_type"], notes=r["notes"]))
    # Values that are no longer current: replaced by a newer figure, or withdrawn by a reviewer.
    hist = db.rows("""SELECT o.value::float8 value, o.period_label, o.dataset_id, o.ingested_at, o.superseded_by,
                             o.withdrawn_at, o.withdrawn_reason
                      FROM stat.observation o WHERE o.entity_id=%s AND o.indicator_id=%s AND o.disagg=%s AND NOT o.is_current
                      ORDER BY o.ingested_at DESC LIMIT 50""", (eid, iid, disagg))
    return dict(indicator=catalogue().get(iid), series=list(out.values()),
                superseded=[dict(h, ingested_at=h["ingested_at"].isoformat(),
                                 withdrawn_at=h["withdrawn_at"].isoformat() if h["withdrawn_at"] else None)
                            for h in hist])


@router.get("/entity/{eid}/breakdown")
def breakdown(eid: str, indicator: str) -> dict:
    eid, iid = _check_entity(eid), _check_indicator(indicator)
    head = db.one("SELECT dataset_id, period_label FROM stat.v_headline WHERE entity_id=%s AND indicator_id=%s "
                  "AND disagg='total'", (eid, iid))
    if not head:
        head = db.one("SELECT dataset_id, period_label FROM stat.v_obs WHERE entity_id=%s AND indicator_id=%s "
                      "ORDER BY pref_rank, period_end DESC LIMIT 1", (eid, iid))
    if not head:
        # Most districts have no breakdown; an empty answer is not an error.
        return dict(dataset_id=None, period=None, parts=[])
    rs = db.rows("SELECT disagg, value FROM stat.v_obs WHERE entity_id=%s AND indicator_id=%s AND dataset_id=%s "
                 "AND period_label=%s ORDER BY disagg", (eid, iid, head["dataset_id"], head["period_label"]))
    return dict(dataset_id=head["dataset_id"], period=head["period_label"],
                parts=[dict(disagg=r["disagg"], value=_num(r["value"])) for r in rs])


# ------------------------------------------------------------------ search

AR = re.compile(r"[؀-ۿ]")
# Mineral records found by commodity are listed deposits first: the source's larger classes before its occurrences.
# The source does not define an order between its "occurrence" and "showing"; the page draws the two alike.
DEPOSIT_RANK = ["deposit_large", "deposit_medium", "deposit_small", "occurrence", "showing"]
# Scores given to a commodity match: above pg_trgm's default match threshold (0.3), below a close name match. A record
# that names the commodity itself comes before one found only through the words of its group ("rare metals").
OWN_COMMODITY_SCORE = 0.4
COMMODITY_MATCH_SCORE = 0.35


def _like(text: str) -> str:
    """Text for use inside a LIKE pattern: its wildcard characters are taken literally."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("/search")
def search(q: str = Query(..., min_length=1, max_length=80), limit: int = Query(8, ge=1, le=25)) -> dict:
    q = q.strip()
    places = db.rows(
        """WITH qq AS (SELECT geo.norm(%(q)s) n, geo.translit_key(%(q)s) k)
           SELECT e.entity_id, e.level, e.name_en, e.name_prs, coalesce(e.name_ps, e.name_prs) name_ps, e.parent_id,
                  p.name_en parent_en, p.name_prs parent_prs, max(s.score) score, (array_agg(s.name ORDER BY s.score DESC))[1] matched
           FROM (SELECT n.entity_id, n.name,
                        greatest(similarity(n.norm, qq.n), CASE WHEN n.norm LIKE qq.n || '%%' THEN 0.9 ELSE 0 END,
                                 CASE WHEN n.norm = qq.n THEN 1.2 ELSE 0 END,
                                 CASE WHEN qq.k <> '' AND n.tkey = qq.k THEN 0.85 ELSE 0 END) score
                 FROM geo.entity_name n, qq
                 WHERE n.norm %% qq.n OR n.norm LIKE qq.n || '%%' OR (qq.k <> '' AND n.tkey = qq.k)) s
           JOIN geo.entity e USING (entity_id) LEFT JOIN geo.entity p ON p.entity_id = e.parent_id
           GROUP BY 1,2,3,4,5,6,7,8 ORDER BY score DESC, e.level LIMIT %(l)s""", {"q": q, "l": limit})
    # A mineral record is also found by its commodity, in any of the three languages. Such a match counts as a
    # weak name match, so real name matches come first and the commodity matches follow, deposits before occurrences.
    feats = db.rows(
        """SELECT feature_id, layer, subtype, name, name_local, lon, lat, adm1_id, adm2_id, cls, com,
                  greatest(sim, CASE WHEN own_commodity THEN %(own)s WHEN by_commodity THEN %(floor)s ELSE 0 END) score
           FROM (SELECT feature_id, layer, subtype, name, name_local, ST_X(geom) lon, ST_Y(geom) lat, adm1_id, adm2_id,
                        attrs->>'status' cls, attrs->>'commodities' com,
                        similarity(geo.norm(coalesce(name,'') || ' ' || coalesce(name_local,'')), geo.norm(%(q)s)) sim,
                        (layer = 'mineral' AND attrs->>'commodities' ILIKE %(p)s) own_commodity,
                        (layer = 'mineral' AND attrs->>'search' ILIKE %(p)s) by_commodity
                 FROM geo.feature WHERE is_current AND adm1_id IS NOT NULL
                   AND (geo.norm(coalesce(name,'') || ' ' || coalesce(name_local,'')) %% geo.norm(%(q)s)
                        OR (layer = 'mineral' AND attrs->>'search' ILIKE %(p)s))) f
           ORDER BY score DESC, (layer <> 'place'), array_position(%(rank)s::text[], cls) NULLS LAST, subtype, name
           LIMIT %(l)s""",
        {"q": q, "l": limit, "p": f"%{_like(q)}%", "rank": DEPOSIT_RANK, "own": OWN_COMMODITY_SCORE,
         "floor": COMMODITY_MATCH_SCORE}
    ) if len(q) >= 3 or (len(q) == 2 and AR.search(q)) else []
    inds = db.rows(
        """SELECT indicator_id, domain, name_en, name_prs, name_ps, unit FROM stat.indicator
           WHERE name_en ILIKE %(p)s OR name_prs ILIKE %(p)s OR name_ps ILIKE %(p)s OR indicator_id ILIKE %(p)s
              OR similarity(lower(name_en), lower(%(q)s)) > 0.3
           ORDER BY similarity(lower(name_en), lower(%(q)s)) DESC LIMIT %(l)s""", {"q": q, "p": f"%{_like(q)}%", "l": 6})
    cat = catalogue()
    inds = [i for i in inds if i["indicator_id"] in cat]
    orgs = db.rows(
        """SELECT org_id, name, acronym, org_type FROM org.organization
           WHERE norm %% geo.norm(%(q)s) OR norm LIKE '%%' || geo.norm(%(q)s) || '%%'
           ORDER BY similarity(norm, geo.norm(%(q)s)) DESC LIMIT 5""", {"q": q}) if len(q) >= 2 else []
    return dict(q=q, script="arabic" if AR.search(q) else "latin", places=places, features=feats, indicators=inds,
                organizations=orgs)


# ------------------------------------------------------------------ point layers

POINT_SQL = {
    "health": "layer='health'", "education": "layer='education'", "airport": "layer='airport'",
    "place": "layer='place' AND subtype IN ('city','town','village')", "infrastructure": "layer='infrastructure'",
    "market": "layer='market'", "mineral": "layer='mineral'", "terrain": "layer='terrain'",
    "waterbody": "layer='waterbody'",
}
# Small sets of areas drawn from GeoJSON instead of tiles.
AREA_SQL = {"pegmatite": "layer='pegmatite'", "basin": "layer='basin'"}
AREA_TOLERANCE_DEG = {"pegmatite": 0.0005,   # about 50 m: finer than the 1:250,000 maps these areas were read from
                      "basin": 0.002}        # about 200 m: the basins were drawn on a 450 m elevation grid
# What a basin's panel and trace need, under short names (connectors/hydro.py writes the long ones).
BASIN_PROPS = {"lvl": "level", "id": "hybas_id", "down": "next_down", "o": "o", "n": "n", "pfaf": "pfaf", "local": "name_local",
               "sub": "sub_area_km2", "up": "up_area_km2", "share": "share_in_country", "endo": "endorheic",
               "out": "leaves_area", "dis": "dis_avg_m3s", "dmin": "dis_min_m3s", "dmax": "dis_max_m3s",
               "run": "runoff_mm", "ele": "elevation_m", "gla": "glacier_pct_up", "irr": "irrigated_pct_up"}


def _area_props(name: str, r: dict) -> dict:
    a = r["attrs"] or {}
    if name == "basin":   # with a point inside the basin for its label: a polygon cut into tiles would get one per tile
        return dict({k: a[src] for k, src in BASIN_PROPS.items() if a.get(src) is not None},
                    lx=round(r["lx"], 4), ly=round(r["ly"], 4))
    return dict(com=a.get("commodities"), **_classes(a))


def _classes(attrs: dict | None) -> dict:
    """The class and family a record's source data give it (mineral records), for the map's legend and filter."""
    a = attrs or {}
    return {k: a[src] for k, src in (("cls", "status"), ("fam", "family")) if a.get(src)}


@router.get("/layer/{name}.geojson")
def layer(name: str) -> Response:
    if name in POINT_SQL:
        def build():
            rs = db.rows(f"""SELECT f.feature_id, f.subtype, f.name, f.name_local, f.attrs, ST_X(f.geom) lon, ST_Y(f.geom) lat,
                                    f.adm1_id, f.adm2_id, f.dataset_id, f.verification_status
                             FROM geo.feature f WHERE f.is_current AND f.adm1_id IS NOT NULL AND {POINT_SQL[name]}""")
            feats = [dict(type="Feature", id=i, geometry=dict(type="Point", coordinates=[round(r["lon"], 5), round(r["lat"], 5)]),
                          properties=dict(fid=r["feature_id"], sub=r["subtype"], name=r["name"], local=r["name_local"],
                                          adm1=r["adm1_id"], adm2=r["adm2_id"], ds=r["dataset_id"], st=r["verification_status"],
                                          op=(r["attrs"] or {}).get("operator_type"), pop=(r["attrs"] or {}).get("population"),
                                          **_classes(r["attrs"])))
                     for i, r in enumerate(rs)]
            return json.dumps(dict(type="FeatureCollection", features=feats), ensure_ascii=False, separators=(",", ":"))
    elif name in AREA_SQL:
        def build():
            rs = db.rows(f"""SELECT a.area_id, a.label, a.attrs, a.dataset_id, a.verification_status,
                                    ST_AsGeoJSON(ST_SimplifyPreserveTopology(a.geom, %s), 5) g,
                                    ST_X(ST_PointOnSurface(a.geom)) lx, ST_Y(ST_PointOnSurface(a.geom)) ly
                             FROM geo.area a WHERE a.is_current AND {AREA_SQL[name]}
                             ORDER BY a.area_id""", (AREA_TOLERANCE_DEG[name],))
            feats = [dict(type="Feature", id=i, geometry=json.loads(r["g"]),
                          properties=dict(aid=r["area_id"], name=r["label"], ds=r["dataset_id"], st=r["verification_status"],
                                          **_area_props(name, r)))
                     for i, r in enumerate(rs)]
            return json.dumps(dict(type="FeatureCollection", features=feats), ensure_ascii=False, separators=(",", ":"))
    elif name == "earthquakes":
        def build():
            rs = db.rows("""SELECT event_id, occurred_at, magnitude::float8 m, depth_km::float8 d, title, adm1_id, adm2_id,
                                   ST_X(geom) lon, ST_Y(geom) lat, verification_status FROM geo.event
                            WHERE kind='earthquake' AND (magnitude >= 4 OR occurred_at > now() - interval '30 days')""")
            feats = [dict(type="Feature", id=i, geometry=dict(type="Point", coordinates=[round(r["lon"], 4), round(r["lat"], 4)]),
                          properties=dict(id=r["event_id"], m=r["m"], d=r["d"], t=int(r["occurred_at"].timestamp()),
                                          title=r["title"], adm1=r["adm1_id"], st=r["verification_status"]))
                     for i, r in enumerate(rs)]
            return json.dumps(dict(type="FeatureCollection", features=feats), separators=(",", ":"))
    elif name == "disasters":
        def build():
            rs = db.rows("""SELECT event_id, occurred_at, attrs, adm1_id, adm2_id, ST_X(geom) lon, ST_Y(geom) lat
                            FROM geo.event WHERE kind='disaster'""")
            feats = [dict(type="Feature", id=i, geometry=dict(type="Point", coordinates=[round(r["lon"], 4), round(r["lat"], 4)]),
                          properties=dict(t=int(r["occurred_at"].timestamp()), type=r["attrs"].get("type"),
                                          people=r["attrs"].get("people"), killed=r["attrs"].get("killed"),
                                          district=r["attrs"].get("district"), province=r["attrs"].get("province"),
                                          adm1=r["adm1_id"], adm2=r["adm2_id"]))
                     for i, r in enumerate(rs)]
            return json.dumps(dict(type="FeatureCollection", features=feats), ensure_ascii=False, separators=(",", ":"))
    else:
        raise HTTPException(404)
    return Response(cached(f"layer:{name}", 300, build), media_type="application/geo+json",
                    headers={"Cache-Control": "public, max-age=300, s-maxage=300"})   # s-maxage: the CDN may keep it too


@router.get("/feature/{fid:path}")
def feature(fid: str) -> dict:
    if len(fid) > 120:
        raise HTTPException(404)
    r = db.one("""SELECT f.*, ST_X(f.geom) lon, ST_Y(f.geom) lat, d.title dataset, d.license, s.name source, s.tier,
                         e1.name_en adm1_name, e2.name_en adm2_name
                  FROM geo.feature f JOIN meta.dataset d USING (dataset_id) JOIN meta.source s ON s.source_id=d.source_id
                  LEFT JOIN geo.entity e1 ON e1.entity_id=f.adm1_id LEFT JOIN geo.entity e2 ON e2.entity_id=f.adm2_id
                  WHERE f.feature_id=%s AND f.is_current AND f.adm1_id IS NOT NULL""", (fid,))   # as in /meta: a point outside the boundaries is not served
    if not r:
        raise HTTPException(404)
    r.pop("geom", None)
    out = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in r.items()}
    if r["layer"] == "market":
        out["prices"] = db.rows(
            """SELECT DISTINCT ON (commodity, unit, pricetype) commodity, unit, pricetype, currency, price::float8 price,
                      usdprice::float8 usd, obs_date FROM stat.price WHERE market_id=%s
               ORDER BY commodity, unit, pricetype, obs_date DESC""", (fid,))
    return out


@router.get("/area/{aid:path}")
def area(aid: str) -> dict:
    """One mapped area (a pegmatite field or a river basin) with its source and the provinces it lies in."""
    if len(aid) > 120:
        raise HTTPException(404)
    r = db.one("""SELECT a.area_id, a.layer, a.label, a.attrs, a.dataset_id, a.verification_status,
                         ST_Area(a.geom::geography) / 1e6 area_km2, d.title dataset, d.license,
                         d.temporal_coverage period, s.name source, s.tier
                  FROM geo.area a JOIN meta.dataset d USING (dataset_id) JOIN meta.source s ON s.source_id = d.source_id
                  WHERE a.area_id = %s AND a.is_current AND a.layer = ANY(%s)""", (aid, list(AREA_SQL)))
    if not r:
        raise HTTPException(404)
    a = r["attrs"] or {}
    # A basin's share of each province was measured when it was loaded (connectors/hydro.py); a pegmatite field
    # is small, so the provinces it touches are looked up here.
    shares = {p["id"]: p.get("km2") for p in a.get("provinces") or []}
    ids = list(shares) or [x["entity_id"] for x in db.rows(
        """SELECT b.entity_id FROM geo.area a JOIN geo.boundary b ON b.is_primary AND b.level = 1
                  AND b.geom && a.geom AND ST_Intersects(b.geom, a.geom)
           WHERE a.area_id = %s AND a.is_current""", (aid,))]
    names = {e["entity_id"]: e for e in db.rows(
        "SELECT entity_id, name_en, name_prs, coalesce(name_ps, name_prs) name_ps FROM geo.entity WHERE entity_id = ANY(%s)",
        (ids,))}
    provinces = [dict(id=i, en=names[i]["name_en"], prs=names[i]["name_prs"], ps=names[i]["name_ps"], km2=shares.get(i))
                 for i in ids if i in names]
    return dict(area_id=r["area_id"], layer=r["layer"], name=r["label"], attrs={k: v for k, v in a.items() if k != "provinces"},
                area_km2=round(r["area_km2"]), provinces=provinces, dataset_id=r["dataset_id"], dataset=r["dataset"],
                source=r["source"], tier=r["tier"], license=r["license"], period=r["period"],
                status=r["verification_status"])


# ------------------------------------------------------------------ river reaches

REACH_DATASET = "hydroatlas.rivers"
REACH_ID_MAX = 99_999_999        # HydroRIVERS ids have eight digits, the first naming the region
REACH_PATH_MAX = 5000            # reaches followed downstream; the longest system in the country has far fewer
REACH_ATTRS = ("o", "n", "upland_km2", "catch_km2", "dis_avg_m3s", "dis_min_m3s", "dis_max_m3s", "ord_stra", "ord_clas",
               "ord_flow", "glacier_pct_up", "irrigated_pct_up", "endorheic", "dist_dn_km", "dist_up_km", "up_km_area",
               "dn_km_area", "leaves_area", "outside", "lon", "lat", "name_from", "name_share", "main_riv")


def _river_key(v: str | None) -> str:
    return re.sub(r"[\W_]+", "", (v or "").lower())


def _same_river(a: dict, b: dict) -> bool:
    """One river under two spellings ("Amu Darya", "Amudarya"), or under one local name, is one river."""
    return bool((a["name"] and _river_key(a["name"]) == _river_key(b["name"]))
                or (a["name_local"] and a["name_local"] == b["name_local"]))


@router.get("/reach/{rid}")
def reach(rid: int) -> dict:
    """One modelled river reach: its attributes, where it is, the basins that hold it, and the names met downstream.

    Read from the reach's attributes and its stored point, not its line, so it answers the same on the public copy
    (which keeps no river lines: they reach the page as tiles).
    """
    if not 0 < rid <= REACH_ID_MAX:
        raise HTTPException(404, "Unknown reach")
    sid = f"{REACH_DATASET}:{rid}"
    r = db.one("""SELECT n.name, n.name_local, n.attrs, n.length_km::float8 length_km, n.adm1_id, n.dataset_id,
                         d.title dataset, d.license, d.temporal_coverage period, s.name source, s.tier,
                         e1.name_en adm1_en, e1.name_prs adm1_prs, coalesce(e1.name_ps, e1.name_prs) adm1_ps,
                         e2.entity_id adm2_id, e2.name_en adm2_en, e2.name_prs adm2_prs,
                         coalesce(e2.name_ps, e2.name_prs) adm2_ps
                  FROM geo.network n JOIN meta.dataset d USING (dataset_id) JOIN meta.source s ON s.source_id = d.source_id
                  LEFT JOIN geo.entity e1 ON e1.entity_id = n.adm1_id
                  LEFT JOIN geo.entity e2 ON e2.entity_id = n.attrs->>'adm2_id'
                  WHERE n.segment_id = %s AND n.is_current""", (sid,))
    if not r:
        raise HTTPException(404, "Unknown reach")
    a = r["attrs"] or {}
    path = db.rows(
        """WITH RECURSIVE dn(segment_id, name, name_local, nd, km, depth) AS (
             SELECT segment_id, name, name_local, (attrs->>'next_down')::bigint, 0::float8, 0
             FROM geo.network WHERE segment_id = %(s)s AND is_current
             UNION ALL
             SELECT n.segment_id, n.name, n.name_local, (n.attrs->>'next_down')::bigint, dn.km + n.length_km::float8,
                    dn.depth + 1
             FROM dn JOIN geo.network n ON n.segment_id = %(p)s || dn.nd::text AND n.is_current
             WHERE dn.nd IS NOT NULL AND dn.depth < %(max)s)
           SELECT name, name_local, nd, km, depth FROM dn ORDER BY depth""",
        {"s": sid, "p": f"{REACH_DATASET}:", "max": REACH_PATH_MAX})
    # The names met below this reach, each with the distance from this reach's lower end to where it starts. The
    # reach's own river is not news, an unnamed stretch does not end a river, and OpenStreetMap spells some rivers
    # two ways ("Amu Darya", "Amudarya"): a change of spelling is not a new river.
    downstream: list[dict] = []
    start = 0.0
    named = path[0] if path else None
    for p in path[1:]:
        if p["name"] or p["name_local"]:
            if not (named and _same_river(named, p)):
                downstream.append(dict(name=p["name"], name_local=p["name_local"], from_km=round(start, 1)))
            named = p
        start = p["km"]
    last = path[-1] if path else None
    cut = bool(last) and last["depth"] >= REACH_PATH_MAX
    end = None if not last or cut else ("leaves" if last["nd"] else ("sink" if a.get("endorheic") else "outlet"))
    basins = []
    if a.get("lon") is not None and a.get("lat") is not None:
        basins = db.rows(
            """SELECT (attrs->>'level')::int level, (attrs->>'hybas_id')::bigint id, label name,
                      (attrs->>'sub_area_km2')::float8 area_km2, (attrs->>'share_in_country')::float8 share
               FROM geo.area WHERE dataset_id = 'hydroatlas.basins' AND is_current AND layer = 'basin'
                 AND ST_Intersects(geom, ST_SetSRID(ST_MakePoint(%s, %s), 4326))
               ORDER BY 1""", (a["lon"], a["lat"]))
    return dict(id=rid, name=r["name"], name_local=r["name_local"], length_km=r["length_km"],
                adm1_id=r["adm1_id"], adm1_en=r["adm1_en"], adm1_prs=r["adm1_prs"], adm1_ps=r["adm1_ps"],
                adm2_id=r["adm2_id"], adm2_en=r["adm2_en"], adm2_prs=r["adm2_prs"], adm2_ps=r["adm2_ps"],
                **{k: a.get(k) for k in REACH_ATTRS}, upstream_reaches=max((a.get("n") or 1) - 1, 0),
                downstream=downstream, end=end, end_km=round(last["km"], 1) if last else None, cut=cut, basins=basins,
                dataset_id=r["dataset_id"], dataset=r["dataset"], source=r["source"], tier=r["tier"],
                license=r["license"], period=r["period"], estimate_type="modeled", status="provisional")


# ------------------------------------------------------------------ prices

@router.get("/prices/commodities")
def commodities() -> list[dict]:
    return cached("commodities", 600, lambda: db.rows(
        """SELECT commodity, unit, count(DISTINCT market_id) markets, max(obs_date) latest, count(*) n
           FROM stat.price WHERE pricetype='Retail' AND currency='AFN' GROUP BY 1,2 HAVING count(*) > 200 ORDER BY 5 DESC"""))


@router.get("/prices/series")
def price_series(commodity: str = Query(..., max_length=80), unit: str = Query(..., max_length=20),
                 market: str | None = Query(None, max_length=40)) -> dict:
    if market:
        rs = db.rows("""SELECT obs_date, price::float8 p FROM stat.price WHERE commodity=%s AND unit=%s AND market_id=%s
                        AND pricetype='Retail' AND currency='AFN' ORDER BY obs_date""", (commodity, unit, market))
    else:
        rs = db.rows("""SELECT obs_date, percentile_cont(0.5) WITHIN GROUP (ORDER BY price)::float8 p, count(*) markets
                        FROM stat.price WHERE commodity=%s AND unit=%s AND pricetype='Retail' AND currency='AFN'
                        GROUP BY 1 ORDER BY 1""", (commodity, unit))
    return dict(commodity=commodity, unit=unit, market=market, currency="AFN",
                source="WFP Food Prices (via HDX), CC BY-IGO", points=[dict(r, obs_date=str(r["obs_date"])) for r in rs])


@router.get("/prices/latest")
def price_latest(commodity: str = Query(..., max_length=80), unit: str = Query(..., max_length=20)) -> dict:
    rs = db.rows("""SELECT DISTINCT ON (p.market_id) p.market_id, f.name, f.adm1_id, ST_X(f.geom) lon, ST_Y(f.geom) lat,
                           p.price::float8 price, p.obs_date
                    FROM stat.price p JOIN geo.feature f ON f.feature_id=p.market_id
                    WHERE p.commodity=%s AND p.unit=%s AND p.pricetype='Retail' AND p.currency='AFN'
                    ORDER BY p.market_id, p.obs_date DESC""", (commodity, unit))
    return dict(commodity=commodity, unit=unit, markets=[dict(r, obs_date=str(r["obs_date"])) for r in rs])


# ------------------------------------------------------------------ trade and transit (national tables)
# Every row is a row of a GSIA table for the whole country. Nothing here is by province, and no endpoint adds
# rows up: a total is the table's own grand total, read from the indicator values like every other figure.
TRADE_TOTALS = {"export": "trade.exports", "import": "trade.imports", "duty_free_import": "trade.duty_free_imports",
                "reexport": "trade.reexports", "transit": "trade.transit"}
TRADE_KINDS = ("sector", "group", "commodity", "partner", "partner_commodity", "origin", "origin_partner",
               "origin_partner_commodity", "post_in", "post_out", "post_pair", "post_pair_commodity")
TRADE_PLACES = ("sector", "commodity_group", "partner", "origin", "post_in", "post_out")   # exact-match filters
TRADE_FIELDS = ("sector", "commodity_group", "commodity", "hs_code", "partner", "partner_code", "origin",
                "origin_code", "post_in", "post_out", "unit")
PERIOD_RE = re.compile(r"^\d{4}(-\d{2})?$")


@router.get("/trade")
def trade() -> dict:
    """The trade tables that are loaded: per flow its total with its source, and the views its tables give."""
    totals = {r["indicator_id"]: r for r in db.rows(
        "SELECT * FROM stat.v_headline WHERE entity_id='AF' AND disagg='total' AND indicator_id = ANY(%s)",
        (list(TRADE_TOTALS.values()),))}
    views = db.rows("""SELECT flow, period_label, kind, source_table, count(*) AS n FROM stat.trade_flow
                       GROUP BY 1, 2, 3, 4 ORDER BY flow, period_label DESC, source_table, kind""")
    cat = catalogue()
    flows = []
    for flow, indicator in TRADE_TOTALS.items():
        head = totals.get(indicator)
        if not head or indicator not in cat:        # a load can add a total before the kept catalogue is renewed
            continue
        flows.append(dict(flow=flow, indicator_id=indicator, unit=cat[indicator]["unit"], value=_num(head["value"]),
                          **_prov(head),
                          views=[dict(kind=v["kind"], table=v["source_table"], rows=v["n"]) for v in views
                                 if v["flow"] == flow and v["period_label"] == head["period_label"]]))
    return dict(flows=flows)


@router.get("/trade/{flow}")
def trade_rows(flow: str, kind: str = Query(..., max_length=30), period: str | None = Query(None, max_length=10),
               sector: str | None = Query(None, max_length=120), commodity_group: str | None = Query(None, max_length=120),
               partner: str | None = Query(None, max_length=80), origin: str | None = Query(None, max_length=80),
               post_in: str | None = Query(None, max_length=80), post_out: str | None = Query(None, max_length=80),
               q: str | None = Query(None, max_length=60), limit: int = Query(20, ge=1, le=200),
               offset: int = Query(0, ge=0, le=20000)) -> dict:
    """Rows of one table of one flow, largest first: by value in US dollars, or by tonnes for transit."""
    if flow not in TRADE_TOTALS or kind not in TRADE_KINDS or (period and not PERIOD_RE.match(period)):
        raise HTTPException(404, "Unknown trade table")
    if not period:
        latest = db.one("SELECT period_label FROM stat.trade_flow WHERE flow=%s ORDER BY period_end DESC LIMIT 1", (flow,))
        period = latest["period_label"] if latest else None
    where, args = ["flow=%(flow)s", "kind=%(kind)s", "period_label=%(period)s"], dict(flow=flow, kind=kind, period=period)
    for name, wanted in zip(TRADE_PLACES, (sector, commodity_group, partner, origin, post_in, post_out)):
        if wanted:
            where.append(f"{name}=%({name})s")
            args[name] = wanted
    if q and q.strip():
        where.append("(commodity ILIKE %(q)s OR hs_code LIKE %(q)s OR partner ILIKE %(q)s OR origin ILIKE %(q)s "
                     "OR post_in ILIKE %(q)s OR post_out ILIKE %(q)s OR sector ILIKE %(q)s OR commodity_group ILIKE %(q)s)")
        args["q"] = f"%{_like(q.strip())}%"
    cond = " AND ".join(where)
    measure = "quantity" if flow == "transit" else "value_usd"
    rows = db.rows(f"""SELECT {', '.join(TRADE_FIELDS)}, quantity, value_usd, source_table, dataset_id
                       FROM stat.trade_flow WHERE {cond}
                       ORDER BY {measure} DESC NULLS LAST, row_key LIMIT %(limit)s OFFSET %(offset)s""",
                   {**args, "limit": limit, "offset": offset})
    found = db.one(f"SELECT count(*) AS n, max({measure}) AS top FROM stat.trade_flow WHERE {cond}", args)
    ds = db.one("SELECT d.dataset_id, d.title, s.name AS source FROM meta.dataset d JOIN meta.source s USING (source_id) "
                "WHERE d.dataset_id=%s", (rows[0]["dataset_id"],)) if rows else None
    return dict(flow=flow, kind=kind, period=period, measure=measure, total_rows=found["n"], top=_num(found["top"]),
                table=rows[0]["source_table"] if rows else None, dataset=ds,
                rows=[{**{f: r[f] for f in TRADE_FIELDS if r[f] is not None},
                       "quantity": _num(r["quantity"]), "value_usd": _num(r["value_usd"])} for r in rows])


# ------------------------------------------------------------------ funders' lists of financing records

PROJECT_LISTS = {"wb.projects": "dev.wb_projects", "adb.iati": "dev.adb_activities"}     # list -> the figure that counts it
PROJECT_STATUSES = ("pipeline", "active", "finalisation", "closed", "cancelled", "suspended", "unknown")
PROJECT_DATES = ("approved_on", "closing_on", "start_planned", "start_actual", "end_planned", "end_actual",
                 "last_disbursed_on")
PROJECT_FIELDS = ("source_ref", "title", "status", "status_source", *PROJECT_DATES[:-1], "amount_usd", "amount_basis",
                  "disbursed_usd", PROJECT_DATES[-1], "instrument", "sectors", "sector_codes", "agency", "url")


@router.get("/projects")
def project_lists() -> dict:
    """The funders' lists that are loaded: per list its count with its source, and the records each status has."""
    totals = {r["dataset_id"]: r for r in db.rows(
        "SELECT * FROM stat.v_headline WHERE entity_id='AF' AND disagg='total' AND indicator_id = ANY(%s)",
        (list(PROJECT_LISTS.values()),))}
    counted = db.rows("SELECT dataset_id, status, min(funder) AS funder, count(*) AS n FROM org.project GROUP BY 1, 2")
    lists = []
    for dataset_id, indicator in PROJECT_LISTS.items():
        by = {c["status"]: c for c in counted if c["dataset_id"] == dataset_id}
        head = totals.get(dataset_id)
        if not by or not head or head["indicator_id"] != indicator:
            continue
        lists.append(dict(_prov(head), indicator_id=indicator, funder=next(iter(by.values()))["funder"],
                          records=sum(c["n"] for c in by.values()),
                          statuses=[dict(status=s, records=by[s]["n"]) for s in PROJECT_STATUSES if s in by]))
    return dict(lists=lists)


@router.get("/projects/{dataset_id}")
def project_rows(dataset_id: str, status: str | None = Query(None, max_length=20),
                 q: str | None = Query(None, max_length=60), limit: int = Query(20, ge=1, le=200),
                 offset: int = Query(0, ge=0, le=20000)) -> dict:
    """Records of one funder's list, newest first by the first date the funder gives. Each amount is the record's own."""
    if dataset_id not in PROJECT_LISTS or (status and status not in PROJECT_STATUSES):
        raise HTTPException(404, "Unknown list")
    where, args = ["dataset_id=%(dataset_id)s"], dict(dataset_id=dataset_id)
    if status:
        where.append("status=%(status)s")
        args["status"] = status
    if q and q.strip():
        where.append("(title ILIKE %(q)s OR agency ILIKE %(q)s OR source_ref ILIKE %(q)s "
                     "OR array_to_string(sectors, ' | ') ILIKE %(q)s)")
        args["q"] = f"%{_like(q.strip())}%"
    cond = " AND ".join(where)
    rows = db.rows(f"""SELECT {', '.join(PROJECT_FIELDS)} FROM org.project WHERE {cond}
                       ORDER BY coalesce(approved_on, start_actual, start_planned) DESC NULLS LAST, title, source_ref
                       LIMIT %(limit)s OFFSET %(offset)s""", {**args, "limit": limit, "offset": offset})
    found = db.one(f"SELECT count(*) AS n FROM org.project WHERE {cond}", args)
    return dict(dataset_id=dataset_id, status=status, total_rows=found["n"],
                rows=[{**r, **{d: r[d].isoformat() if r[d] else None for d in PROJECT_DATES},
                       "amount_usd": _num(r["amount_usd"]), "disbursed_usd": _num(r["disbursed_usd"])} for r in rows])


# ------------------------------------------------------------------ sources and datasets

@router.get("/sources")
def sources() -> dict:
    srcs = db.rows("SELECT * FROM meta.source ORDER BY tier, name")
    dss = db.rows("""SELECT d.dataset_id, d.source_id, d.title, d.domain, d.url, d.license, d.geographic_resolution,
                            d.temporal_coverage, d.publication_date, d.methodology, d.caveats, d.schedule_minutes,
                            d.auto_publish, d.last_checked_at, d.last_changed_at, v.status version_status, v.row_count,
                            v.content_sha256, v.fetched_at,
                            (SELECT count(*) FROM stat.observation o WHERE o.dataset_id=d.dataset_id AND o.is_current) obs,
                            (SELECT count(*) FROM stat.trade_flow f WHERE f.dataset_id=d.dataset_id) trade_rows,
                            (SELECT count(*) FROM org.project p WHERE p.dataset_id=d.dataset_id) project_rows,
                            (SELECT status FROM meta.ingestion_run r WHERE r.dataset_id=d.dataset_id ORDER BY run_id DESC LIMIT 1) last_run
                     FROM meta.dataset d LEFT JOIN meta.dataset_version v ON v.version_id=d.current_version_id
                     ORDER BY d.domain, d.dataset_id""")
    fix = lambda r: {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in r.items()}  # noqa: E731
    return dict(sources=[fix(s) for s in srcs], datasets=[fix(d) for d in dss])


@router.get("/conflicts")
def conflicts() -> list[dict]:
    # Findings on a version still waiting for review describe data nobody can see yet: leave them out.
    rs = db.rows("""SELECT r.review_id, r.kind, r.severity, r.entity_id, r.indicator_id, r.title, r.payload, r.status,
                           r.created_at, r.dataset_id
                    FROM meta.review_item r LEFT JOIN meta.dataset_version v USING (version_id)
                    WHERE r.kind IN ('conflict','boundary_discrepancy','anomaly') AND r.status='open'
                      AND (r.version_id IS NULL OR v.status = 'published')
                    ORDER BY r.severity DESC, r.created_at DESC LIMIT 200""")
    return [dict(r, created_at=r["created_at"].isoformat()) for r in rs]


# ------------------------------------------------------------------ coverage

OLD_AFTER_YEARS = 5   # a statistic whose newest figure ended more than this long ago is marked as old
MISSING_LISTED = 12   # name the places without a figure when there are at most this many


def _years_before(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year - years)
    except ValueError:   # 29 February
        return d.replace(year=d.year - years, day=28)


def _coverage() -> dict:
    """What the site holds for each statistic and each place. Counts only: it adds no figure and fills no gap.

    A statistic counts for a place when it has a current, whole-population figure there from any source and any
    period. Mapped records are counted by the boundaries the pipeline put them in, as the place profile counts them."""
    totals = {r["level"]: r["n"] for r in db.rows("SELECT level, count(*) n FROM geo.entity GROUP BY 1")}
    per = db.rows(
        """SELECT o.indicator_id, e.level, count(DISTINCT o.entity_id) units, count(DISTINCT o.dataset_id) sources,
                  count(DISTINCT o.period_label) periods, min(o.period_start) first_start, max(o.period_end) last_end,
                  (array_agg(o.period_label ORDER BY o.period_end DESC, o.period_label DESC))[1] latest,
                  count(*) n, count(*) FILTER (WHERE o.verification_status <> 'verified') unverified
           FROM stat.observation o JOIN geo.entity e USING (entity_id)
           WHERE o.is_current AND o.disagg = 'total'
           GROUP BY 1, 2""")
    missing = {(r["indicator_id"], r["level"]): r["missing"] for r in db.rows(
        """WITH have AS (SELECT DISTINCT indicator_id, entity_id FROM stat.observation WHERE is_current AND disagg = 'total'),
                lv AS (SELECT h.indicator_id, e.level, count(*) n FROM have h JOIN geo.entity e USING (entity_id)
                       WHERE e.level > 0 GROUP BY 1, 2),
                tot AS (SELECT level, count(*) n FROM geo.entity GROUP BY 1)
           SELECT lv.indicator_id, lv.level, array_agg(e.entity_id ORDER BY e.entity_id) missing
           FROM lv JOIN tot USING (level) JOIN geo.entity e ON e.level = lv.level
           WHERE tot.n - lv.n BETWEEN 1 AND %s
             AND NOT EXISTS (SELECT 1 FROM have h WHERE h.indicator_id = lv.indicator_id AND h.entity_id = e.entity_id)
           GROUP BY 1, 2""", (MISSING_LISTED,))}
    # Disagreements the review queue holds open, on data the public can see (as /conflicts lists them).
    conflicts = {r["indicator_id"]: r["n"] for r in db.rows(
        """SELECT r.indicator_id, count(*) n FROM meta.review_item r LEFT JOIN meta.dataset_version v USING (version_id)
           WHERE r.kind = 'conflict' AND r.status = 'open' AND r.indicator_id IS NOT NULL
             AND (r.version_id IS NULL OR v.status = 'published')
           GROUP BY 1""")}
    cutoff = _years_before(date.today(), OLD_AFTER_YEARS)
    cat = catalogue()
    inds: dict[str, dict] = {}
    for r in per:
        i = cat.get(r["indicator_id"])
        if not i:
            continue
        row = inds.setdefault(r["indicator_id"], dict(
            indicator_id=r["indicator_id"], domain=i["domain"], name_en=i["name_en"], name_prs=i["name_prs"],
            name_ps=i["name_ps"], unit=i["unit"], conflicts=conflicts.get(r["indicator_id"], 0), levels={}))
        row["levels"][str(r["level"])] = dict(
            units=r["units"], of=totals.get(r["level"], 0), sources=r["sources"], periods=r["periods"],
            first_start=str(r["first_start"]), last_end=str(r["last_end"]), latest=r["latest"],
            old=r["last_end"] < cutoff, observations=r["n"], unverified=r["unverified"],
            missing=missing.get((r["indicator_id"], r["level"]), []))
    places = {r["entity_id"]: dict(r, domains={}, layers={}, sources=0) for r in db.rows(
        """SELECT entity_id, level, parent_id, name_en, name_prs, coalesce(name_ps, name_prs) name_ps
           FROM geo.entity WHERE level > 0 ORDER BY level, name_en""")}
    for r in db.rows("""SELECT o.entity_id, i.domain, count(DISTINCT o.indicator_id) n
                        FROM stat.observation o JOIN stat.indicator i USING (indicator_id)
                        WHERE o.is_current AND o.disagg = 'total' AND o.entity_id <> 'AF' GROUP BY 1, 2"""):
        if r["entity_id"] in places:
            places[r["entity_id"]]["domains"][r["domain"]] = r["n"]
    for r in db.rows("""SELECT entity_id, count(DISTINCT dataset_id) n FROM stat.observation
                        WHERE is_current AND disagg = 'total' AND entity_id <> 'AF' GROUP BY 1"""):
        if r["entity_id"] in places:
            places[r["entity_id"]]["sources"] = r["n"]
    for r in db.rows("""SELECT adm1_id AS id, layer, count(*) n FROM geo.feature WHERE is_current AND adm1_id IS NOT NULL
                        GROUP BY 1, 2
                        UNION ALL
                        SELECT adm2_id, layer, count(*) FROM geo.feature WHERE is_current AND adm2_id IS NOT NULL
                        GROUP BY 1, 2"""):
        if r["id"] in places:
            places[r["id"]]["layers"][r["layer"]] = r["n"]
    return dict(totals={str(k): v for k, v in totals.items()}, old_before=cutoff.isoformat(),
                missing_listed=MISSING_LISTED, indicators=sorted(inds.values(), key=lambda x: (x["domain"], x["name_en"])),
                places=list(places.values()))


@router.get("/coverage")
def coverage() -> dict:
    return cached("coverage", 300, _coverage)


# ------------------------------------------------------------------ export

@router.get("/export")
def export(indicator: str, level: int = Query(1, ge=1, le=2), dataset: str | None = None, period: str | None = None,
           disagg: str = "total", fmt: str = Query("csv", pattern="^(csv|json)$")) -> Response:
    c = choropleth(indicator, level, dataset, period, disagg)
    names = {r["entity_id"]: r for r in db.rows("SELECT entity_id, name_en, name_prs, parent_id FROM geo.entity WHERE level=%s",
                                                 (level,))}
    p = c["provenance"] or {}
    if fmt == "json":
        return Response(json.dumps(c, ensure_ascii=False, default=str), media_type="application/json")
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["pcode", "name_en", "name_prs", "parent_pcode", "indicator", "value", "unit", "period", "dataset",
                "source", "tier", "status", "estimate_type", "boundary_basis"])
    for eid, v in sorted(c["values"].items()):
        n = names.get(eid, {})
        w.writerow([eid, n.get("name_en"), n.get("name_prs"), n.get("parent_id"), indicator, v, c["indicator"]["unit"],
                    p.get("period"), p.get("dataset_id"), p.get("source"), p.get("tier"), c["status"].get(eid),
                    p.get("estimate_type"), p.get("boundary_basis")])
    w.writerow([])
    w.writerow([f"# Source: {p.get('source')} - {p.get('dataset')}. Methodology: {p.get('methodology') or ''}"])
    fname = f"afghanistan_{indicator}_adm{level}_{p.get('period', '')}.csv".replace("/", "-")
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{fname}"'})


@router.get("/mask.geojson")
def mask() -> Response:
    """Everything outside Afghanistan, so the map can veil neighbouring countries."""
    def build():
        r = db.one("""SELECT ST_AsGeoJSON(ST_Difference(ST_MakeEnvelope(40, 15, 100, 55, 4326), geom_low), 4) g
                      FROM geo.boundary WHERE is_primary AND level = 0""")
        return json.dumps(dict(type="FeatureCollection", features=[dict(type="Feature", properties={}, geometry=json.loads(r["g"]))]))
    return Response(cached("mask", 3600, build), media_type="application/geo+json",
                    headers={"Cache-Control": "public, max-age=86400, s-maxage=86400"})
