"""Vector tiles (MVT) straight from PostGIS, cached in memory and on disk."""
from __future__ import annotations

import hashlib
import os
import shutil
import threading
from collections import OrderedDict
from threading import Lock

from fastapi import APIRouter, HTTPException, Response

from ..core.config import CACHE
from . import db

router = APIRouter()
TILE_CACHE = CACHE / "tiles"
MEM_MAX = 4000
_mem: OrderedDict[str, bytes] = OrderedDict()
_lock = Lock()


def _tol(z: int) -> float:
    """Simplification tolerance in metres (EPSG:3857) for zoom z: about a quarter pixel."""
    return 40075016.0 / (256 * 2 ** z) / 4


LAYERS: dict[str, tuple[int, int, str]] = {
    # name: (minzoom, maxzoom, SQL producing (geom in 3857 clipped, properties...))
    "adm1": (0, 14, """
        SELECT ST_AsMVTGeom(ST_Transform(CASE WHEN %(z)s < 7 THEN b.geom_low ELSE b.geom END, 3857), env.e, 4096, 64, true) AS geom,
               e.entity_id, e.name_en, e.name_prs, coalesce(e.name_ps, e.name_prs) AS name_ps
        FROM geo.boundary b JOIN geo.entity e USING (entity_id), env
        WHERE b.is_primary AND b.level = 1 AND b.geom && ST_Transform(env.e, 4326)"""),
    "adm2": (3, 14, """
        SELECT ST_AsMVTGeom(ST_Transform(CASE WHEN %(z)s < 8 THEN b.geom_low ELSE b.geom END, 3857), env.e, 4096, 64, true) AS geom,
               e.entity_id, e.parent_id, e.name_en, e.name_prs, coalesce(e.name_ps, e.name_prs) AS name_ps, e.adm_type
        FROM geo.boundary b JOIN geo.entity e USING (entity_id), env
        WHERE b.is_primary AND b.level = 2 AND b.geom && ST_Transform(env.e, 4326)"""),
    "alt_gb2": (5, 14, """
        SELECT ST_AsMVTGeom(ST_Transform(ST_SimplifyPreserveTopology(b.geom, %(tol_deg)s), 3857), env.e, 4096, 64, true) AS geom,
               b.source_name AS name, b.entity_id, b.match_iou::float8 AS iou
        FROM geo.boundary b, env WHERE b.dataset_id = 'gb.afg' AND b.level = 2 AND b.geom && ST_Transform(env.e, 4326)"""),
    "roads": (5, 14, """
        SELECT ST_AsMVTGeom(ST_Transform(ST_Simplify(n.geom, %(tol_deg)s), 3857), env.e, 4096, 64, true) AS geom,
               n.class, n.name, n.name_local, n.surface
        FROM geo.network n, env
        WHERE n.is_current AND n.layer = 'road' AND n.zmin <= %(z)s AND n.geom && ST_Transform(env.e, 4326)"""),
    "water": (5, 14, """
        SELECT ST_AsMVTGeom(ST_Transform(ST_Simplify(n.geom, %(tol_deg)s), 3857), env.e, 4096, 64, true) AS geom,
               n.class, n.name, n.name_local
        FROM geo.network n, env
        WHERE n.is_current AND n.dataset_id = 'hot.waterways' AND n.zmin <= %(z)s AND n.geom && ST_Transform(env.e, 4326)"""),
    # The modelled river network (HydroATLAS). `o` and `n` number each system depth first, so the page can draw
    # what lies upstream or downstream of a reach from the tiles alone (connectors/hydro.py).
    "rivers": (4, 14, """
        SELECT ST_AsMVTGeom(ST_Transform(ST_Simplify(n.geom, %(tol_deg)s), 3857), env.e, 4096, 64, true) AS geom,
               (n.attrs->>'hyriv_id')::int AS id, (n.attrs->>'o')::int AS o, (n.attrs->>'n')::int AS n,
               (n.attrs->>'ord_clas')::smallint AS cls, round((n.attrs->>'upland_km2')::numeric)::int AS up,
               n.name, n.name_local AS local
        FROM geo.network n, env
        WHERE n.is_current AND n.dataset_id = 'hydroatlas.rivers' AND n.zmin <= %(z)s AND n.geom && ST_Transform(env.e, 4326)"""),
    # Named landforms (GeoNames). A kind is drawn from the zoom where its names can be read: ranges first,
    # then peaks and deserts, plains, valleys, and mountains (those with a stated elevation one zoom earlier).
    "landform": (5, 14, """
        SELECT ST_AsMVTGeom(ST_Transform(f.geom, 3857), env.e, 4096, 64, true) AS geom,
               f.feature_id AS fid, f.subtype AS sub, f.name, f.name_local AS local, (f.attrs->>'elevation_m')::int AS elev
        FROM geo.feature f, env
        WHERE f.is_current AND f.layer = 'landform' AND f.adm1_id IS NOT NULL AND f.geom && ST_Transform(env.e, 4326)
          AND %(z)s >= CASE f.subtype WHEN 'range' THEN 5 WHEN 'peak' THEN 6 WHEN 'desert' THEN 6 WHEN 'plain' THEN 7
                                      WHEN 'plateau' THEN 7 WHEN 'valley' THEN 8
                                      WHEN 'mountain' THEN CASE WHEN f.attrs ? 'elevation_m' THEN 8 ELSE 9 END
                                      ELSE 9 END"""),
    "ipc": (0, 12, """
        SELECT ST_AsMVTGeom(ST_Transform(ST_SimplifyPreserveTopology(a.geom, %(tol_deg)s), 3857), env.e, 4096, 64, true) AS geom,
               a.value::float8 AS phase, a.label
        FROM geo.area a, env WHERE a.is_current AND a.layer = 'ipc' AND a.geom && ST_Transform(env.e, 4326)"""),
}


def _render(layer: str, z: int, x: int, y: int) -> bytes:
    minz, maxz, body = LAYERS[layer]
    if z < minz or z > maxz:
        return b""
    tol_deg = _tol(z) / 111_320.0
    sql = f"""WITH env AS (SELECT ST_TileEnvelope(%(z)s, %(x)s, %(y)s) AS e),
              q AS ({body})
              SELECT ST_AsMVT(q, %(layer)s, 4096, 'geom') AS t FROM q WHERE geom IS NOT NULL"""
    r = db.one(sql, {"z": z, "x": x, "y": y, "tol_deg": tol_deg, "layer": layer})
    return bytes(r["t"]) if r and r["t"] else b""


def _drop_earlier(layer: str, version: str) -> None:
    """Remove the cached tiles of a layer's earlier versions. They are never read again, and they may hold
    what a later load left out (a name the sensitive-site rule now hides)."""
    folder = TILE_CACHE / layer
    if not folder.is_dir():
        return
    for other in folder.iterdir():
        if other.is_dir() and other.name != version:
            shutil.rmtree(other, ignore_errors=True)


def tile_bytes(layer: str, z: int, x: int, y: int, version: str) -> bytes:
    key = f"{layer}/{version}/{z}/{x}/{y}"
    with _lock:
        if key in _mem:
            _mem.move_to_end(key)
            return _mem[key]
    path = TILE_CACHE / layer / version / str(z) / str(x) / f"{y}.mvt"
    if path.exists():
        data = path.read_bytes()
    else:
        data = _render(layer, z, x, y)
        if data:   # empty tiles (outside Afghanistan, or outside the layer's zooms) stay in memory only
            if not (TILE_CACHE / layer / version).exists():
                _drop_earlier(layer, version)
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
            tmp.write_bytes(data)
            tmp.replace(path)
    with _lock:
        _mem[key] = data
        if len(_mem) > MEM_MAX:
            _mem.popitem(last=False)
    return data


def layer_version(layer: str) -> str:
    """Cache key changes whenever a dataset behind the layer is published: a new version, or the same
    version loaded again (after a change to a loader or to the sensitive-site rule)."""
    # Boundary tiles carry place names, and the Pashto ones come from osm.names.
    ds = {"adm1": ("codab.afg", "osm.names"), "adm2": ("codab.afg", "osm.names"), "alt_gb2": ("gb.afg",), "roads": ("hot.roads",),
          "water": ("hot.waterways",), "ipc": ("fews.ipc",), "landform": ("geonames.af",),
          "rivers": ("hydroatlas.rivers",)}[layer]
    r = db.one("SELECT string_agg(coalesce(current_version_id::text,'0') || '@' || "
               "coalesce(extract(epoch FROM last_changed_at)::bigint::text,'0'), '-' ORDER BY dataset_id) v "
               "FROM meta.dataset WHERE dataset_id = ANY(%s)", (list(ds),))
    return hashlib.sha1((r["v"] or "0").encode()).hexdigest()[:10]


@router.get("/tiles/{layer}/{z}/{x}/{y}.mvt")
def tile(layer: str, z: int, x: int, y: int) -> Response:
    if layer not in LAYERS or not (0 <= z <= 16) or not (0 <= x < 2 ** z) or not (0 <= y < 2 ** z):
        raise HTTPException(404)
    data = tile_bytes(layer, z, x, y, layer_version(layer))
    return Response(data, media_type="application/vnd.mapbox-vector-tile",
                    headers={"Cache-Control": "public, max-age=3600"})
