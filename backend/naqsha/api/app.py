"""Afghanistan Statistics and Geospatial Data (code name: naqsha): API, vector tiles, map assets and the single-page app."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from psycopg_pool import PoolTimeout
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.exceptions import HTTPException as StarletteHTTPException

from ..core.config import BASEMAP_PUBLIC, PUBLIC, WEB_DIST
from . import db, proxy, public
from .security import RateLimit, RejectControlCharacters, SecurityHeaders, has_control_characters

log = logging.getLogger("naqsha.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.pool()
    yield
    db.close()


app = FastAPI(title="Afghanistan Statistics and Geospatial Data API", version="0.1.0", lifespan=lifespan,
              docs_url=None if PUBLIC else "/api/docs", redoc_url=None,
              openapi_url=None if PUBLIC else "/api/openapi.json")
app.add_middleware(GZipMiddleware, minimum_size=800)
app.add_middleware(RejectControlCharacters)   # inside the two below: its answer is counted and carries the headers
app.add_middleware(SecurityHeaders)
app.add_middleware(RateLimit)
app.include_router(public.router)
app.include_router(proxy.router)
if not PUBLIC:
    # The public copy has no admin pages, and its map tiles are static archives (publish/tile_archives.py), so neither
    # module is loaded there: nothing on the internet can sign in, start a load or make the database draw a tile.
    from . import admin, tiles
    app.include_router(admin.router)
    app.include_router(tiles.router)


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    return JSONResponse({"type": "about:blank", "title": str(exc.detail), "status": exc.status_code},
                        status_code=exc.status_code, headers=getattr(exc, "headers", None))


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    return JSONResponse({"type": "about:blank", "title": "Invalid request", "status": 422,
                         "errors": [{"loc": e["loc"], "msg": e["msg"]} for e in exc.errors()]}, status_code=422)


@app.exception_handler(PoolTimeout)
async def database_busy(request: Request, exc: PoolTimeout):
    log.warning("no database connection in time for %r", request.url.path)
    return JSONResponse({"type": "about:blank", "title": "The database is busy. Please try again.", "status": 503},
                        status_code=503, headers={"Retry-After": "5"})


@app.exception_handler(Exception)
async def server_error(request: Request, exc: Exception):
    log.exception("unhandled error on %r", request.url.path)   # %r: a path is whatever a client sends
    return JSONResponse({"type": "about:blank", "title": "Server error", "status": 500}, status_code=500)


BREAKS_TO_SPACES = str.maketrans({"\t": " ", "\n": " ", "\r": " "})


class Ask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    q: str = Field(min_length=2, max_length=300)
    lang: str | None = Field(default=None, pattern="^(en|prs|ps)$")

    @field_validator("q")
    @classmethod
    def no_control_characters(cls, q: str) -> str:
        # A question pasted from a table or a document brings its tabs and line breaks: they are spaces here.
        q = q.translate(BREAKS_TO_SPACES)
        if has_control_characters(q):
            raise ValueError("control characters are not allowed")
        return q


@app.post("/api/ask")
def ask(body: Ask) -> dict:
    from ..assistant.engine import answer
    return answer(body.q, body.lang)


@app.get("/api/health")
def health() -> dict:
    r = db.one("SELECT count(*) n FROM geo.entity")
    if PUBLIC:   # the basemap of the public copy is a static file beside the page, not something this process holds
        return {"ok": True, "entities": r["n"]}
    return {"ok": True, "entities": r["n"], "basemap": BASEMAP_PUBLIC.exists()}


@app.get("/basemap.pmtiles")
def basemap():
    # Only the filtered archive is served, never the downloaded one (ingest/basemap.py).
    if PUBLIC:
        raise HTTPException(404)
    if not BASEMAP_PUBLIC.exists():
        raise HTTPException(404, "Basemap not built yet: python -m naqsha.cli basemap")
    return FileResponse(BASEMAP_PUBLIC, media_type="application/octet-stream",
                        headers={"Cache-Control": "public, max-age=86400", "Accept-Ranges": "bytes"})


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    if PUBLIC or path.startswith(("api/", "tiles/")):   # the public copy's pages are static files on the CDN
        raise HTTPException(404)
    target = (WEB_DIST / path).resolve()
    if path and target.is_file() and WEB_DIST.resolve() in target.parents:
        cache = "public, max-age=31536000, immutable" if "/assets/" in f"/{path}" else "no-cache"
        return FileResponse(target, headers={"Cache-Control": cache})
    index = WEB_DIST / "index.html"
    if not index.exists():
        return JSONResponse({"title": "Web app not built yet. Run npm run build in web/."}, status_code=503)
    return FileResponse(index, headers={"Cache-Control": "no-cache"})
