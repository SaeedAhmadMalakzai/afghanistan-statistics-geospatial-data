"""Ingestion framework.

A connector fetches one dataset into the raw cache and loads it into the
database inside one transaction. The framework handles everything that must
be the same for every source:

* a meta.ingestion_run row for every attempt (success, no change, failure);
* content hashing and one meta.dataset_version per distinct payload;
* the publication gate: first loads from the CLI and datasets marked
  auto_publish publish directly; changed payloads of other datasets, and any
  load whose checks raise a critical finding, are held for review
  (meta.review_item) and nothing reaches the public tables;
* observation history: a changed value inserts a new row and marks the old row
  superseded; unchanged values only get last_verified_at refreshed;
* an audit-log entry for every publication.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import ssl
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Iterable
from urllib.parse import urlsplit

import certifi
import httpx
import psycopg

from ..core.config import RAW, USER_AGENT
from ..core.db import connect
from .registry import DATASETS, SOURCES

log = logging.getLogger("naqsha.ingest")

CONNECTORS: dict[str, Callable[["Ctx"], None]] = {}
FETCHERS: dict[str, Callable[["Ctx"], list["Fetched"]]] = {}

# Indicators whose large changes always need a human decision.
HIGH_IMPACT = {"pop.total"}
HIGH_IMPACT_CHANGE = 0.10


def connector(name: str, fetch: Callable[["Ctx"], list["Fetched"]]):
    """Register a loader function under a connector name with its fetcher."""
    def wrap(fn: Callable[["Ctx"], None]):
        CONNECTORS[name] = fn
        FETCHERS[name] = fetch
        return fn
    return wrap


@dataclass(frozen=True)
class Fetched:
    path: Path
    sha256: str
    url: str | None = None
    etag: str | None = None
    modified: datetime | None = None


@dataclass
class Ctx:
    conn: psycopg.Connection
    dataset: dict
    run_id: int
    files: list[Fetched] = field(default_factory=list)
    version_id: int | None = None
    publish: bool = True
    stats: dict[str, Any] = field(default_factory=dict)
    findings: list[dict] = field(default_factory=list)
    # Feature and area ids the sensitive-site rule excludes. If this version is held for review, the load is rolled
    # back, and these rows are then deleted on their own: a held file must not keep such a site public.
    never_public: set[str] = field(default_factory=set)
    # Unchanged values whose note or method this load words differently: one row per old and new wording.
    reworded: list[dict] = field(default_factory=list)
    # Unchanged values whose labels this load corrects (period dates, kind of estimate, confidence, boundary basis).
    relabelled: list[dict] = field(default_factory=list)
    _obs: list[dict] = field(default_factory=list)

    @property
    def dataset_id(self) -> str:
        return self.dataset["dataset_id"]

    def file(self, suffix: str = "") -> Path:
        for f in self.files:
            if f.path.name.endswith(suffix):
                return f.path
        raise FileNotFoundError(f"{self.dataset_id}: no fetched file ending in {suffix!r}")

    def stat(self, key: str, n: int = 1) -> None:
        self.stats[key] = self.stats.get(key, 0) + n

    def finding(self, kind: str, severity: str, title: str, **payload: Any) -> None:
        self.findings.append(dict(kind=kind, severity=severity, title=title, payload=payload))

    # -------------------------------------------------------- observations
    def obs(self, indicator_id: str, entity_id: str, value: float | int | None, period_label: str,
            period_start: date, period_end: date, estimate_type: str, confidence: str,
            verification_status: str, disagg: str = "total", value_low: float | None = None,
            value_high: float | None = None, methodology: str | None = None,
            boundary_basis: str | None = None, notes: str | None = None,
            source_url: str | None = None) -> None:
        if value is None:
            self.stat("obs_skipped_null")
            return
        self._obs.append(dict(
            indicator_id=indicator_id, entity_id=entity_id, disagg=disagg, value=value,
            value_low=value_low, value_high=value_high, period_label=period_label,
            period_start=period_start, period_end=period_end, estimate_type=estimate_type,
            confidence=confidence, verification_status=verification_status,
            methodology=methodology or self.dataset.get("methodology"),
            boundary_basis=boundary_basis, notes=notes,
            source_url=source_url or self.dataset.get("url"),
            publication_date=self.dataset.get("publication_date")))


# ------------------------------------------------------------------ helpers

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# Hosts that send their certificate without the intermediate one that signed it. Browsers fetch the missing
# certificate from the address in the server's certificate; Python does not, and the download fails. The file in
# ingest/certs/ (see its README: origin, fingerprint, check) is added to the trust store for that host only.
# Verification stays on.
CERTS = Path(__file__).resolve().parent / "certs"
MISSING_INTERMEDIATE = {"gsia.gov.af": "certum-dv-tls-g2-r39-ca.pem"}


def _verify(url: str | None) -> ssl.SSLContext | bool:
    name = MISSING_INTERMEDIATE.get((urlsplit(url).hostname or "").lower()) if url else None
    if not name:
        return True
    context = ssl.create_default_context(cafile=certifi.where())
    context.load_verify_locations(cafile=str(CERTS / name))
    return context


def http(url: str | None = None) -> httpx.Client:
    """An HTTP client. Pass the URL when it is known, so a host listed in MISSING_INTERMEDIATE can be verified."""
    return httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=httpx.Timeout(120, connect=30),
                        follow_redirects=True, verify=_verify(url))


def download(url: str, dest: Path, *, refresh: bool = False, params: dict | None = None) -> Fetched:
    """Download url to dest unless a cached copy exists (refresh forces a new copy).

    dest is a working copy that the next download replaces. The permanent copy of each version's
    bytes is made by run_dataset (see _archive), and dataset_version.local_path points there.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    etag = modified = None
    if refresh or not dest.exists() or dest.stat().st_size == 0:
        tmp = dest.with_suffix(f"{dest.suffix}.{os.getpid()}.{threading.get_ident()}.part")
        with http(url) as client, client.stream("GET", url, params=params) as resp:
            resp.raise_for_status()
            etag = resp.headers.get("etag")
            lm = resp.headers.get("last-modified")
            if lm:
                try:
                    modified = datetime.strptime(lm, "%a, %d %b %Y %H:%M:%S %Z").replace(tzinfo=timezone.utc)
                except ValueError:
                    modified = None
            with tmp.open("wb") as fh:
                for chunk in resp.iter_bytes(1 << 20):
                    fh.write(chunk)
        tmp.replace(dest)
    return Fetched(path=dest, sha256=sha256_file(dest), url=url, etag=etag, modified=modified)


def get_json(url: str, params: dict | None = None, retries: int = 3) -> Any:
    last: Exception | None = None
    for attempt in range(retries):
        try:
            with http(url) as client:
                resp = client.get(url, params=params)
                resp.raise_for_status()
                return resp.json()
        except (httpx.HTTPError, json.JSONDecodeError) as exc:
            last = exc
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"GET {url} failed after {retries} attempts: {last}")


def snapshot_json(obj: Any, dest: Path) -> Fetched:
    """Persist an API response so the version hash covers exactly what was loaded."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(f"{dest.suffix}.{os.getpid()}.{threading.get_ident()}.part")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, sort_keys=True))
    tmp.replace(dest)
    return Fetched(path=dest, sha256=sha256_file(dest))


VERSIONS = RAW / "_versions"


def _archive(dataset_id: str, digest: str, files: list["Fetched"]) -> tuple[str, str | None]:
    """Copy this version's files to raw/_versions/<dataset>/<digest>/ (once).

    Returns (archived paths, working paths), each ";"-joined and relative to RAW. Working copies under
    raw/ are replaced by later downloads; the archived copies never are, so every version can be audited
    and, after review, loaded again from its own bytes."""
    folder = VERSIONS / dataset_id / digest[:24]
    kept: list[str] = []
    work: list[str] | None = []
    for i, f in enumerate(files):
        target = folder / str(i) / f.path.name          # original file names: loaders look files up by name
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            tmp = target.with_suffix(f"{target.suffix}.{os.getpid()}.part")
            shutil.copyfile(f.path, tmp)
            tmp.replace(target)
        kept.append(str(target.relative_to(RAW)))
        try:
            if work is not None:
                work.append(str(f.path.resolve().relative_to(RAW.resolve())))
        except ValueError:                               # a file outside raw/: cannot be put back later
            work = None
    return ";".join(kept), (";".join(work) if work else None)


def _restore_reviewed(conn: psycopg.Connection, version_id: int) -> list["Fetched"] | None:
    """Put a reviewed version's archived files back as the working copies and return them.

    Most loaders read their working copy at a fixed path, and a later download may have replaced it
    since the review. None means this version has no archive (it predates archiving): the caller then
    fetches and relies on the hash comparison alone."""
    v = conn.execute("SELECT local_path, work_paths, source_url FROM meta.dataset_version WHERE version_id=%s",
                     (version_id,)).fetchone()
    if not v or not v["work_paths"] or not (v["local_path"] or "").startswith("_versions/"):
        return None
    kept = [RAW / p for p in v["local_path"].split(";")]
    work = [RAW / p for p in v["work_paths"].split(";")]
    root = RAW.resolve()
    if len(kept) != len(work) or not all(k.is_file() for k in kept) \
            or not all(w.resolve().is_relative_to(root) for w in work):
        return None
    out = []
    for k, w in zip(kept, work):
        digest = sha256_file(k)
        if not w.exists() or sha256_file(w) != digest:
            w.parent.mkdir(parents=True, exist_ok=True)
            tmp = w.with_suffix(f"{w.suffix}.{os.getpid()}.{threading.get_ident()}.part")
            shutil.copyfile(k, tmp)
            tmp.replace(w)
        out.append(Fetched(path=w, sha256=digest, url=v["source_url"]))
    return out


def _working_copies(conn: psycopg.Connection, version_id: int) -> list["Fetched"] | None:
    """The working copies of a version that predates archiving, if every one of them is still on disk.

    Nothing is fetched and nothing is trusted: the caller compares their hash with the version's own, so a
    working copy that a later download has replaced is refused and only the published bytes can be loaded again."""
    v = conn.execute("SELECT local_path, source_url FROM meta.dataset_version WHERE version_id=%s",
                     (version_id,)).fetchone()
    if not v or not v["local_path"] or v["local_path"].startswith("_versions/"):
        return None
    root = RAW.resolve()
    paths = [RAW / p for p in v["local_path"].split(";")]
    if not all(p.resolve().is_relative_to(root) and p.is_file() for p in paths):
        return None
    return [Fetched(path=p, sha256=sha256_file(p), url=v["source_url"]) for p in paths]


def raw_path(*parts: str) -> Path:
    return RAW.joinpath(*parts)


def parse_number(v: Any) -> float | None:
    """Parse numbers as published in spreadsheets: ' 1,660,781 ', '-', '', '9999'."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", "").replace("٬", "")
    if s in {"", "-", "–", "—", "..", "...", "…", "n/a", "NA", "nan"}:
        return None
    s = s.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    try:
        return float(s)
    except ValueError:
        return None


def year_period(year: int) -> tuple[str, date, date]:
    return str(year), date(year, 1, 1), date(year, 12, 31)


def solar_year_period(label: str) -> tuple[str, date, date]:
    """'2024-25' (Afghan solar year 1403, 21 March to 20 March)."""
    m = re.match(r"(\d{4})\s*-\s*(\d{2,4})$", label.strip())
    if not m:
        raise ValueError(f"not a solar-year label: {label!r}")
    y = int(m.group(1))
    return f"{y}-{str(y + 1)[2:]}", date(y, 3, 21), date(y + 1, 3, 20)


# ------------------------------------------------------------ name matching

def fold(s: str) -> str:
    """Python twin of geo.norm for matching names from source files."""
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.lower().translate(str.maketrans("يىكةأإآۀؤئ", "ییکهاااهوی", "ـ‌‍"))
    s = re.sub(r"[ً-ٰٟ]", "", s)
    s = re.sub(r"[^\w]+", " ", s, flags=re.UNICODE).replace("_", " ")
    return " ".join(s.split())


def squash(s: str) -> str:
    return fold(s).replace(" ", "")


class Matcher:
    """Resolve place names from any source to entity ids using every known name variant."""

    def __init__(self, conn: psycopg.Connection):
        self.by_level: dict[int, dict[str, set[str]]] = {1: {}, 2: {}}
        self.parent: dict[str, str] = {}
        self.ids: set[str] = set()
        self.primary: dict[str, str] = {r["entity_id"]: fold(r["name_en"]) for r in conn.execute(
            "SELECT entity_id, name_en FROM geo.entity WHERE level IN (1,2)")}
        rows = conn.execute(
            "SELECT e.entity_id, e.level, e.parent_id, n.name FROM geo.entity e "
            "JOIN geo.entity_name n USING (entity_id) WHERE e.level IN (1,2)").fetchall()
        for r in rows:
            self.parent[r["entity_id"]] = r["parent_id"]
            self.ids.add(r["entity_id"])
            for key in {fold(r["name"]), squash(r["name"])}:
                if key:
                    self.by_level[r["level"]].setdefault(key, set()).add(r["entity_id"])

    def province(self, name: str | None) -> str | None:
        if not name:
            return None
        s = fold(name)
        s = re.sub(r"\b(province|wilayat|velayat|ولایت)\b", "", s).strip()
        hit = self.by_level[1].get(s) or self.by_level[1].get(s.replace(" ", ""))
        if hit and len(hit) == 1:
            return next(iter(hit))
        alias = PROVINCE_ALIASES.get(s) or PROVINCE_ALIASES.get(s.replace(" ", ""))
        if alias:
            hit = self.by_level[1].get(fold(alias))
            if hit and len(hit) == 1:
                return next(iter(hit))
        return None

    def district(self, name: str | None, province_id: str | None = None) -> str | None:
        if not name:
            return None
        cands = self.by_level[2].get(fold(name), set()) | self.by_level[2].get(squash(name), set())
        if province_id:
            cands = {c for c in cands if self.parent.get(c) == province_id}
        if len(cands) == 1:
            return next(iter(cands))
        if len(cands) > 1:
            # Several districts share this alternate name: take the one whose official name it is.
            exact = {c for c in cands if self.primary.get(c) == fold(name)}
            return next(iter(exact)) if len(exact) == 1 else None
        if not province_id:
            return None
        # Fallback inside one province: transliteration key, then close spelling.
        import difflib
        target_k, target_s = translit_key(name), squash(name)
        pool = [(key, eid) for key, ids in self.by_level[2].items() for eid in ids
                if self.parent.get(eid) == province_id]
        hits = {eid for key, eid in pool if target_k and translit_key(key) == target_k}
        if len(hits) == 1:
            return next(iter(hits))
        scored = sorted(((difflib.SequenceMatcher(None, target_s, key.replace(" ", "")).ratio(), eid)
                         for key, eid in pool), reverse=True)
        if scored and scored[0][0] >= 0.84 and (len(scored) == 1 or scored[0][1] == scored[1][1]
                                                 or scored[0][0] - scored[1][0] >= 0.08):
            return scored[0][1]
        return None


# Spellings seen in source files that differ from every COD/gazetteer variant,
# mapped to the COD-AB v04 English name (resolved to a pcode at run time).
PROVINCE_ALIASES = {
    "maidan wardag": "Maidan Wardak", "wardak": "Maidan Wardak", "wardag": "Maidan Wardak",
    "hilmand": "Helmand", "sar e pul": "Sar-e-Pul", "sar i pul": "Sar-e-Pul", "sari pul": "Sar-e-Pul",
    "sar e pol": "Sar-e-Pul", "saripul": "Sar-e-Pul", "sarepul": "Sar-e-Pul", "panjshir": "Panjsher",
    "nooristan": "Nuristan", "urozgan": "Uruzgan", "oruzgan": "Uruzgan", "daikundi": "Daykundi",
    "dykundi": "Daykundi", "paktia": "Paktya", "hirat": "Herat", "nimruz": "Nimroz", "konar": "Kunar",
    "khowst": "Khost", "bamiyan": "Bamyan", "kondoz": "Kunduz", "jowzjan": "Jawzjan", "jauzjan": "Jawzjan",
    "badghes": "Badghis", "kapesa": "Kapisa", "laghaman": "Laghman", "ningarhar": "Nangarhar",
    "zabol": "Zabul", "ghowr": "Ghor", "farah": "Farah", "takhar": "Takhar",
    "maydanwardag": "Maidan Wardak", "maydan wardag": "Maidan Wardak", "kundoz": "Kunduz",
    "kunarha": "Kunar", "daykundy": "Daykundi", "nemroz": "Nimroz", "nimrooz": "Nimroz", "paktika": "Paktika",
    "smangan": "Samangan",
    "khsot": "Khost",           # as the 2025-26 NGO tables of GSIA spell it
}


def translit_key(s: str) -> str:
    """Python twin of geo.translit_key (loose Latin key for spelling variants)."""
    v = squash(s).replace("q", "k")
    if not v or not v[0].isascii() or not v[0].isalpha():
        return ""
    rest = re.sub(r"[aeiouhyw]", "", v[1:])
    rest = re.sub(r"(.)\1+", r"\1", rest)
    return v[0] + rest


# ----------------------------------------------------------------- registry

def _caveats(conn: psycopg.Connection, d: dict) -> str | None:
    """The dataset's caveats, led by a caveat that is true only while a given version is the published one
    (registry key caveats_while_version). It drops out by itself at the first sync after another version is published."""
    extra = d.get("caveats_while_version")
    if not extra:
        return d.get("caveats")
    row = conn.execute("SELECT current_version_id FROM meta.dataset WHERE dataset_id=%s", (d["dataset_id"],)).fetchone()
    if not row or row["current_version_id"] not in extra["versions"]:
        return d.get("caveats")
    return " ".join(t for t in (extra["text"], d.get("caveats")) if t)


def sync_registry(conn: psycopg.Connection) -> None:
    """Upsert SOURCES and DATASETS from registry.py (registry.py is the source of truth)."""
    for s in SOURCES:
        cols = ["source_id", "name", "organization", "tier", "tier_rationale", "homepage_url", "api_url",
                "access_method", "license", "license_url", "update_frequency", "terms_notes",
                "reliability_notes", "accessed_status"]
        vals = [s.get(c) for c in cols]
        conn.execute(
            f"INSERT INTO meta.source ({', '.join(cols)}, accessed_at) VALUES ({', '.join(['%s'] * len(cols))}, "
            f"CASE WHEN %s IN ('accessed','reachable_no_data','unreachable') THEN %s::timestamptz END) "
            f"ON CONFLICT (source_id) DO UPDATE SET " + ", ".join(f"{c} = EXCLUDED.{c}" for c in cols[1:])
            + ", accessed_at = EXCLUDED.accessed_at",
            [*vals, s.get("accessed_status"), "2026-11-28T12:00:00Z"])
    for d in DATASETS:
        cols = ["dataset_id", "source_id", "title", "description", "domain", "url", "format", "license",
                "geographic_resolution", "temporal_coverage", "publication_date", "update_frequency",
                "methodology", "caveats", "connector", "schedule_minutes", "auto_publish"]
        vals = [d.get(c, False if c == "auto_publish" else None) for c in cols]
        vals[cols.index("caveats")] = _caveats(conn, d)
        conn.execute(
            f"INSERT INTO meta.dataset ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))}) "
            f"ON CONFLICT (dataset_id) DO UPDATE SET " + ", ".join(f"{c} = EXCLUDED.{c}" for c in cols[1:]),
            vals)


# ------------------------------------------------------------------- runner

def run_dataset(dataset_id: str, trigger: str = "cli", *, force_publish: bool = False,
                refresh: bool = False, actor: str = "pipeline", expect_version_id: int | None = None,
                reload_current: bool = False) -> dict:
    """Fetch, version, load and (if allowed) publish one dataset. Returns the run summary.

    expect_version_id: set when an admin approves a held version. The run then publishes only if the
    fetched bytes are exactly that version; otherwise it publishes nothing.

    reload_current: load the published version again from its own archived files, without fetching.
    Used when the rule for what may be stored has changed (ingest/reapply.py), and when a loader has
    learned to read more of a file that is already public (`cli reload`). Bytes nobody has seen are
    never published this way, open review notices are left for the reviewer, and a finding this
    version has not had before is filed for the reviewer.
    """
    from . import connectors  # noqa: F401  (registers connectors)

    with connect(autocommit=True) as conn:
        # One run per dataset at a time, whoever starts it (scheduler, admin, CLI).
        if not conn.execute("SELECT pg_try_advisory_lock(hashtext(%s)) AS ok", (f"naqsha:{dataset_id}",)).fetchone()["ok"]:
            return dict(dataset_id=dataset_id, status="busy")
        try:
            return _run_locked(conn, dataset_id, trigger, force_publish or reload_current, refresh, actor,
                               expect_version_id, reload_current)
        finally:
            conn.execute("SELECT pg_advisory_unlock(hashtext(%s))", (f"naqsha:{dataset_id}",))


def _run_locked(conn: psycopg.Connection, dataset_id: str, trigger: str, force_publish: bool, refresh: bool,
                actor: str, expect_version_id: int | None, reload_current: bool = False) -> dict:
    sync_registry(conn)
    ds = conn.execute("SELECT * FROM meta.dataset WHERE dataset_id = %s", (dataset_id,)).fetchone()
    if not ds:
        raise KeyError(f"unknown dataset {dataset_id}")
    # This process holds the dataset's lock, so a run still marked 'running' belongs to a process that died.
    conn.execute("UPDATE meta.ingestion_run SET status='failed', finished_at=now(), "
                 "error='interrupted: the process stopped before this run finished' "
                 "WHERE dataset_id=%s AND status='running'", (dataset_id,))
    run_id = conn.execute(
        "INSERT INTO meta.ingestion_run (dataset_id, trigger) VALUES (%s, %s) RETURNING run_id",
        (dataset_id, trigger)).fetchone()["run_id"]
    ds = dict(ds)
    ds["refresh"] = refresh
    ctx = Ctx(conn=conn, dataset=ds, run_id=run_id)
    try:
        want = None
        restored = False
        if expect_version_id is not None:
            # An approval: publish exactly the reviewed version or nothing.
            want = conn.execute("SELECT content_sha256, status FROM meta.dataset_version "
                                "WHERE version_id=%s AND dataset_id=%s", (expect_version_id, dataset_id)).fetchone()
            if want and want["status"] == "published":
                conn.execute("UPDATE meta.ingestion_run SET status='no_change', finished_at=now(), version_id=%s "
                             "WHERE run_id=%s", (expect_version_id, run_id))
                return dict(dataset_id=dataset_id, status="no_change", run_id=run_id)
            if not want or want["status"] not in ("approved", "pending_review"):
                return _refuse(conn, run_id, dataset_id, expect_version_id if want else None,
                               f"version is {want['status'] if want else 'unknown'}; nothing published")
            # Its archived files are put back as the working copies (most loaders read those at fixed
            # paths). Versions without an archive are fetched instead; the hash check below then decides.
            ctx.files = _restore_reviewed(conn, expect_version_id) or []
            restored = bool(ctx.files)
        elif reload_current:
            # The published version again, from its archive. A version from before archiving has only its
            # working copy, which a later download may have replaced: it is used only if its hash is the
            # published version's (checked below), and it is archived from then on. Nothing is fetched.
            published = ds["current_version_id"]
            ctx.files = (_restore_reviewed(conn, published) or _working_copies(conn, published) or []) if published else []
            if not ctx.files:
                return _refuse(conn, run_id, dataset_id, None,
                               "the published version has no archived files and its working copy is gone; "
                               "it cannot be loaded again", status="not_reloaded")
            restored = True
        if not ctx.files:
            ctx.files = FETCHERS[ds["connector"]](ctx)
        digest = hashlib.sha256("".join(f.sha256 for f in ctx.files).encode()).hexdigest()
        current = None
        if ds["current_version_id"]:
            current = conn.execute("SELECT content_sha256 FROM meta.dataset_version WHERE version_id = %s",
                                   (ds["current_version_id"],)).fetchone()
        conn.execute("UPDATE meta.dataset SET last_checked_at = now() WHERE dataset_id = %s", (dataset_id,))
        if want and want["content_sha256"] != digest:
            # The source changed after the review and no archive exists: never publish bytes nobody approved.
            return _refuse(conn, run_id, dataset_id, expect_version_id,
                           "source changed since review; nothing published (the new file will be held for review)")
        if reload_current and (not current or current["content_sha256"] != digest):
            return _refuse(conn, run_id, dataset_id, None,
                           "the files on disk are not the published version; nothing loaded",
                           status="not_reloaded")
        if current and current["content_sha256"] == digest and not force_publish:
            conn.execute("UPDATE meta.ingestion_run SET status='no_change', finished_at=now(), version_id=%s "
                         "WHERE run_id=%s", (ds["current_version_id"], run_id))
            return dict(dataset_id=dataset_id, status="no_change", run_id=run_id)

        # Same bytes as a version a reviewer already rejected, or one still waiting: do not reopen it.
        seen = conn.execute(
            "SELECT version_id, status, EXISTS (SELECT 1 FROM meta.review_item r WHERE r.version_id = v.version_id "
            "AND r.status = 'open') AS open_items FROM meta.dataset_version v "
            "WHERE dataset_id=%s AND content_sha256=%s", (dataset_id, digest)).fetchone()
        if seen and not force_publish and (seen["status"] in ("rejected", "approved")
                                           or (seen["status"] == "pending_review" and seen["open_items"])):
            conn.execute("UPDATE meta.ingestion_run SET status='no_change', finished_at=now(), version_id=%s, "
                         "stats=%s WHERE run_id=%s",
                         (seen["version_id"], json.dumps({"note": f"same file as version {seen['version_id']} "
                                                          f"({seen['status'].replace('_', ' ')})"}), run_id))
            return dict(dataset_id=dataset_id, status="no_change", run_id=run_id)

        first = f0 = ctx.files[0]
        row = conn.execute(
            "INSERT INTO meta.dataset_version (dataset_id, source_modified_at, source_url, etag, content_sha256,"
            " byte_size, local_path, work_paths) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT (dataset_id, content_sha256) DO UPDATE SET "
            "fetched_at = CASE WHEN %s THEN meta.dataset_version.fetched_at ELSE now() END, "
            "local_path = EXCLUDED.local_path, work_paths = EXCLUDED.work_paths RETURNING version_id",
            (dataset_id, f0.modified, first.url or ds["url"], f0.etag, digest,
             sum(f.path.stat().st_size for f in ctx.files), *_archive(dataset_id, digest, ctx.files),
             restored)).fetchone()
        ctx.version_id = row["version_id"]
        gate_open = force_publish or ds["auto_publish"] or (ds["current_version_id"] is None and trigger == "cli")
        ctx.publish = gate_open

        with conn.transaction():
            # The history triggers record this load as the one that changed a row (migration 008).
            conn.execute("SELECT set_config('naqsha.dataset_id', %s, true), set_config('naqsha.version_id', %s, true)",
                         (dataset_id, str(ctx.version_id)))
            CONNECTORS[ds["connector"]](ctx)
            # Lock order, here and in the review endpoint: a dataset's versions first, then review items,
            # then values. A decision made while this load finishes waits here instead of deadlocking.
            conn.execute("SELECT version_id FROM meta.dataset_version WHERE dataset_id=%s ORDER BY version_id FOR UPDATE",
                         (dataset_id,))
            _check_high_impact(ctx)
            _check_rewording(ctx)
            _check_relabelling(ctx)
            missing = _check_missing(ctx)
            critical = [f for f in ctx.findings if f["severity"] == "critical"]
            if critical and not force_publish:
                ctx.publish = False
            if expect_version_id is not None:
                unseen = _unseen_in_review(ctx, missing)
                if unseen:
                    # Another version was published after this one was reviewed, so the comparison has
                    # a new baseline. What the reviewer never saw goes back to the reviewer.
                    ctx.findings = unseen
                    ctx.stats["held_again"] = "the published data changed after the review"
                    ctx.publish = False
            if ctx.publish:
                _flush_observations(ctx)
                if force_publish and not reload_current:
                    _settle_review(ctx, missing, actor, f"published by {actor} ({trigger} run {run_id})")
                conn.execute("UPDATE meta.dataset_version SET status='superseded' "
                             "WHERE dataset_id=%s AND status='published' AND version_id<>%s",
                             (dataset_id, ctx.version_id))
                conn.execute("UPDATE meta.dataset_version SET status='published', row_count=%s, validation=%s "
                             "WHERE version_id=%s",
                             (ctx.stats.get("rows", len(ctx._obs)), json.dumps(ctx.stats), ctx.version_id))
                _close_older_waiting(ctx)
                conn.execute("UPDATE meta.dataset SET current_version_id=%s, last_changed_at=now() "
                             "WHERE dataset_id=%s", (ctx.version_id, dataset_id))
                conn.execute("INSERT INTO meta.audit_log (actor, action, object_type, object_id, after, reason) "
                             "VALUES (%s,'publish','dataset_version',%s,%s,%s)",
                             (actor, str(ctx.version_id), json.dumps(ctx.stats),
                              f"{trigger} run {run_id}" + (" (approved in review)" if expect_version_id is not None
                                                          else " (published version loaded again)" if reload_current
                                                          else " (forced by the operator)" if force_publish else "")))
                log_rewording(ctx, actor, f"{trigger} run {run_id}")
                log_relabelling(ctx, actor, f"{trigger} run {run_id}")
            else:
                # Roll back everything the loader wrote; keep only the review record.
                raise _HoldForReview()
    except _HoldForReview:
        if ctx.never_public:
            with conn.transaction():
                conn.execute("SELECT set_config('naqsha.dataset_id', %s, true), set_config('naqsha.version_id', %s, true)",
                             (dataset_id, str(ctx.version_id)))
                ids = sorted(ctx.never_public)
                ctx.stats["removed_sensitive_while_held"] = conn.execute(
                    "DELETE FROM geo.feature WHERE dataset_id=%s AND feature_id = ANY(%s)", (dataset_id, ids)).rowcount \
                    + conn.execute("DELETE FROM geo.area WHERE dataset_id=%s AND area_id = ANY(%s)", (dataset_id, ids)).rowcount
        conn.execute("UPDATE meta.dataset_version SET status='pending_review', validation=%s WHERE version_id=%s",
                     (json.dumps(ctx.stats), ctx.version_id))
        if not ctx.findings:
            ctx.finding("changed_dataset", "warning", f"New version of {dataset_id} waits for review",
                        observations=len(ctx._obs))
        _write_findings(ctx)
        conn.execute("UPDATE meta.ingestion_run SET status='pending_review', finished_at=now(), version_id=%s, "
                     "stats=%s WHERE run_id=%s", (ctx.version_id, json.dumps(ctx.stats), run_id))
        return dict(dataset_id=dataset_id, status="pending_review", run_id=run_id, stats=ctx.stats)
    except Exception as exc:  # recorded, then re-raised for the caller
        conn.execute("UPDATE meta.ingestion_run SET status='failed', finished_at=now(), error=%s, stats=%s "
                     "WHERE run_id=%s", (f"{type(exc).__name__}: {exc}"[:4000], json.dumps(ctx.stats), run_id))
        failed_version = ctx.version_id or expect_version_id
        if failed_version:
            # An approved version that fails is closed too, so no worker retries it forever. That
            # includes a failure before the load starts (the archive cannot be read, the fetch fails).
            conn.execute("UPDATE meta.dataset_version SET status='failed', notes=%s "
                         "WHERE version_id=%s AND status IN ('fetched','approved')",
                         (f"{type(exc).__name__}: {exc}"[:500], failed_version))
        raise
    if force_publish:
        # A reviewer already decided on this version; keep its findings in the run record, not as new items.
        # The exception is a missing-value question nobody has been asked yet (_check_missing files only those).
        ctx.stats["findings_at_publish"] = [f["title"] for f in ctx.findings][:50]
        shown: set[tuple] = set()
        if reload_current:
            # Nobody decided on what a reload finds. A loader that reads more of a published file than before can
            # meet something no reviewer was shown: that goes to the reviewer, once. What this version was
            # already asked about is not asked again.
            shown = {(r["kind"], r["title"]) for r in conn.execute(
                "SELECT kind, title FROM meta.review_item WHERE version_id=%s", (ctx.version_id,)).fetchall()}
        ctx.findings = [f for f in ctx.findings if f["kind"] == "missing_value"
                        or (reload_current and (f["kind"], f["title"]) not in shown)]
    _write_findings(ctx)
    conn.execute("UPDATE meta.ingestion_run SET status='succeeded', finished_at=now(), version_id=%s, stats=%s "
                 "WHERE run_id=%s", (ctx.version_id, json.dumps(ctx.stats), run_id))
    return dict(dataset_id=dataset_id, status="published", run_id=run_id, stats=ctx.stats)


def _refuse(conn: psycopg.Connection, run_id: int, dataset_id: str, version_id: int | None, msg: str,
            status: str = "source_changed") -> dict:
    """An approval (or a reload) that cannot be honoured: record why, close the approved version, publish nothing."""
    conn.execute("UPDATE meta.ingestion_run SET status='failed', finished_at=now(), error=%s, version_id=%s "
                 "WHERE run_id=%s", (msg, version_id, run_id))
    conn.execute("UPDATE meta.dataset_version SET status='failed', notes=%s WHERE version_id=%s AND status='approved'",
                 (msg, version_id))
    return dict(dataset_id=dataset_id, status=status, run_id=run_id, reason=msg)


class _HoldForReview(Exception):
    pass


def _write_findings(ctx: Ctx) -> None:
    for f in ctx.findings:
        p = f["payload"]
        ctx.conn.execute(
            "INSERT INTO meta.review_item (dataset_id, version_id, kind, severity, entity_id, indicator_id, title, payload) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
            (ctx.dataset_id, ctx.version_id, f["kind"], f["severity"], p.get("entity_id"), p.get("indicator_id"),
             f["title"], json.dumps(p, default=str)))


def _check_high_impact(ctx: Ctx) -> None:
    """Flag >10% changes in high-impact indicators against the current published value."""
    for o in ctx._obs:
        if o["indicator_id"] not in HIGH_IMPACT or o["disagg"] != "total":
            continue
        prev = ctx.conn.execute(
            "SELECT value FROM stat.observation WHERE is_current AND indicator_id=%s AND entity_id=%s AND disagg=%s "
            "AND period_label=%s AND dataset_id=%s",
            (o["indicator_id"], o["entity_id"], o["disagg"], o["period_label"], ctx.dataset_id)).fetchone()
        if prev and prev["value"] and abs(float(o["value"]) - float(prev["value"])) / float(prev["value"]) > HIGH_IMPACT_CHANGE:
            ctx.finding("high_impact", "critical",
                        f"{o['indicator_id']} for {o['entity_id']} changes by more than 10%",
                        entity_id=o["entity_id"], indicator_id=o["indicator_id"],
                        previous=float(prev["value"]), new=float(o["value"]), period=o["period_label"])


REWORDING_SHOWN = 8      # distinct old and new wordings listed in a finding; the count covers all of them
# Labels of a figure that a load may correct in place: the row keeps its value, id and history, and the labels
# it had go to the audit log (log_relabelling). verification_status, source_url and publication_date are not here.
RELABEL_FIELDS = ("period_start", "period_end", "estimate_type", "confidence", "boundary_basis")
RELABEL_WORDS = {"period_start": "period dates", "period_end": "period dates", "estimate_type": "kind of estimate",
                 "confidence": "confidence", "boundary_basis": "boundary"}


def _num(x: Any) -> Decimal | None:
    return None if x is None else Decimal(str(x))


def _same_figure(old: dict, new: dict) -> bool:
    """The value and its bounds are unchanged. Any change in them makes a new row; the old one stays as history."""
    return all(_num(old[c]) == _num(new[c]) for c in ("value", "value_low", "value_high"))


def _current_by_key(ctx: Ctx, columns: str) -> dict[tuple, dict]:
    return {(r["indicator_id"], r["entity_id"], r["disagg"], r["period_label"]): r for r in ctx.conn.execute(
        f"SELECT indicator_id, entity_id, disagg, period_label, value, value_low, value_high, {columns} "
        "FROM stat.observation WHERE dataset_id=%s AND is_current", (ctx.dataset_id,)).fetchall()}


def _check_rewording(ctx: Ctx) -> None:
    """Tell the reviewer when this load words the note or the method of unchanged values differently.

    The figures do not move, so nothing else would show it: a held version would look like "no change", and a
    dataset that publishes by itself would replace the text unseen. The finding gives the count and the wordings,
    old beside new. It never holds a version by itself. The audit log gets the full record at publish (log_rewording)."""
    if not ctx._obs:
        return
    current = _current_by_key(ctx, "methodology, notes")
    changed: dict[tuple, int] = {}
    for o in ctx._obs:
        old = current.get((o["indicator_id"], o["entity_id"], o["disagg"], o["period_label"]))
        if old is None or not _same_figure(old, o):
            continue
        wording = (old["methodology"], old["notes"], o["methodology"], o["notes"])
        if wording[:2] != wording[2:]:
            changed[wording] = changed.get(wording, 0) + 1
    if not changed:
        return
    total = sum(changed.values())
    listed = sorted(changed.items(), key=lambda kv: (-kv[1], str(kv[0])))[:REWORDING_SHOWN]
    ctx.finding("changed_dataset", "info",
                f"{total} unchanged value(s) of {ctx.dataset_id} get a new note or method text",
                check="reworded", values=total, wordings=len(changed),
                changes=[dict(values=n, methodology_before=w[0], notes_before=w[1], methodology_after=w[2], notes_after=w[3])
                         for w, n in listed])


def _label(x: Any) -> str | None:
    return None if x is None else str(x)


def _check_relabelling(ctx: Ctx) -> None:
    """Tell the reviewer when this load corrects the labels of unchanged values (RELABEL_FIELDS).

    Like a new wording, the row is corrected in place (_flush_observations) and nothing else would show it.
    The finding gives the count and the changes, old beside new, listing only the fields that change. It never
    holds a version by itself. The audit log gets the full record at publish (log_relabelling)."""
    if not ctx._obs:
        return
    current = _current_by_key(ctx, ", ".join(RELABEL_FIELDS))
    changed: dict[tuple, int] = {}
    for o in ctx._obs:
        old = current.get((o["indicator_id"], o["entity_id"], o["disagg"], o["period_label"]))
        if old is None or not _same_figure(old, o):
            continue
        change = (tuple(_label(old[f]) for f in RELABEL_FIELDS), tuple(_label(o[f]) for f in RELABEL_FIELDS))
        if change[0] != change[1]:
            changed[change] = changed.get(change, 0) + 1
    if not changed:
        return
    total = sum(changed.values())
    moved = {f for before, after in changed for f, x, y in zip(RELABEL_FIELDS, before, after) if x != y}
    words = ", ".join(dict.fromkeys(RELABEL_WORDS[f] for f in RELABEL_FIELDS if f in moved))
    listed = sorted(changed.items(), key=lambda kv: (-kv[1], str(kv[0])))[:REWORDING_SHOWN]
    ctx.finding("changed_dataset", "info",
                f"{total} unchanged value(s) of {ctx.dataset_id} get corrected labels ({words})",
                check="relabelled", values=total, distinct_changes=len(changed),
                changes=[dict(values=n, **{f: dict(before=x, after=y)
                                           for f, x, y in zip(RELABEL_FIELDS, before, after) if x != y})
                         for (before, after), n in listed])


def _check_missing(ctx: Ctx) -> list[int]:
    """Values this dataset published before that the new file no longer has. Returns their ids.

    Two kinds count. (1) A slice the new file still covers: if it has some value for an indicator, breakdown
    and period, an entity that used to have one and now has none was dropped. A whole period that is gone is
    a rolling window (yearbooks keep five years), and those values stay valid. (2) A statistic and breakdown
    the file no longer has in any period: the loader renamed, merged or dropped it, nothing new replaces those
    rows, and they would stay current with nobody asked. Derived values are not loaded (derive withdraws them
    when their inputs go), so they never count. Nothing is retired here: a finding goes to a reviewer, who may
    withdraw the values. The finding lists only values nobody has been asked about yet."""
    if not ctx._obs:
        return []
    loaded = {(o["indicator_id"], o["entity_id"], o["disagg"], o["period_label"]) for o in ctx._obs}
    covered = {(i, d, p) for i, _, d, p in loaded}
    produced = {(i, d) for i, _, d, _ in loaded}
    current = ctx.conn.execute(
        "SELECT obs_id, indicator_id, entity_id, disagg, period_label, estimate_type, value::float8 AS value "
        "FROM stat.observation WHERE dataset_id=%s AND is_current ORDER BY indicator_id, period_label, entity_id",
        (ctx.dataset_id,)).fetchall()

    def key(r: dict) -> tuple:
        return r["indicator_id"], r["entity_id"], r["disagg"], r["period_label"]

    def dropped(r: dict) -> bool:
        if key(r) in loaded:
            return False
        if (r["indicator_id"], r["disagg"], r["period_label"]) in covered:
            return True
        return (r["indicator_id"], r["disagg"]) not in produced and r["estimate_type"] != "derived"

    gone = [r for r in current if dropped(r)]
    _close_answered_questions(ctx, {r["obs_id"] for r in current if key(r) in loaded})
    # The same gap is asked about once, not on every new version. A value needs no new question if a
    # reviewer chose to keep it, if the question is open on a version that went public, or if it was put
    # to the reviewer of this very version. An item the pipeline closed is nobody's decision.
    known = {i for r in ctx.conn.execute(
        "SELECT r.payload FROM meta.review_item r LEFT JOIN meta.dataset_version v USING (version_id) "
        "WHERE r.dataset_id=%s AND r.kind='missing_value' AND r.decided_by IS DISTINCT FROM 'pipeline' AND ("
        "r.status='acknowledged' OR (r.status='open' AND v.status IN ('published','superseded')) "
        "OR r.version_id=%s)", (ctx.dataset_id, ctx.version_id)).fetchall()
        for i in (r["payload"] or {}).get("obs_ids", [])}
    if gone:
        ctx.stats["obs_missing"] = len(gone)
    unasked = [r for r in gone if r["obs_id"] not in known]
    if unasked:
        n = len(unasked)
        ctx.finding("missing_value", "warning",
                    f"{n} value{'s' if n != 1 else ''} published before {'are' if n != 1 else 'is'} "
                    f"no longer in {ctx.dataset_id}",
                    count=n, obs_ids=[r["obs_id"] for r in unasked],
                    sample=[dict(indicator_id=r["indicator_id"], entity_id=r["entity_id"], disagg=r["disagg"],
                                 period=r["period_label"], value=r["value"]) for r in unasked[:25]])
    return [r["obs_id"] for r in gone]


def _close_answered_questions(ctx: Ctx, back: set[int]) -> None:
    """Close open missing-value questions that the source has answered itself: at least one of the
    values they list is in the file again. Withdrawing through such an item would retire a value the
    source publishes. What is still missing is asked about afresh (a pipeline-closed item counts as
    no decision). This runs inside the load transaction, so it only takes effect if the file is published."""
    for r in ctx.conn.execute(
            "SELECT r.review_id, r.payload FROM meta.review_item r JOIN meta.dataset_version v USING (version_id) "
            "WHERE r.dataset_id=%s AND r.kind='missing_value' AND r.status='open' "
            "AND v.status IN ('published','superseded') ORDER BY r.review_id", (ctx.dataset_id,)).fetchall():
        returned = len(back.intersection((r["payload"] or {}).get("obs_ids", [])))
        if returned:
            ctx.conn.execute(
                "UPDATE meta.review_item SET status='acknowledged', decided_at=now(), decided_by='pipeline', "
                "decision_note=%s WHERE review_id=%s",
                (f"closed: {returned} of these values {'is' if returned == 1 else 'are'} in the source again "
                 f"(version {ctx.version_id})", r["review_id"]))
            ctx.stat("missing_questions_closed")


def _unseen_in_review(ctx: Ctx, missing: list[int]) -> list[dict]:
    """Findings of an approval run that the reviewer of this version never saw.

    A version is reviewed against the data published at that time. If another version was published
    in between, this run compares against a new baseline: a critical change from a different starting
    value is new, and so is a dropped value nobody was asked about (_check_missing files only those)."""
    def shown(kind: str, entity_id: str | None, indicator_id: str | None, payload: dict) -> tuple:
        return kind, entity_id, indicator_id, payload.get("period"), payload.get("previous")

    seen = {shown(r["kind"], r["entity_id"], r["indicator_id"], r["payload"] or {})
            for r in ctx.conn.execute("SELECT kind, entity_id, indicator_id, payload FROM meta.review_item "
                                      "WHERE version_id=%s AND severity='critical'", (ctx.version_id,)).fetchall()}

    def unseen(f: dict) -> bool:
        p = f["payload"]
        if f["kind"] == "missing_value":
            return bool(missing)
        return f["severity"] == "critical" and shown(f["kind"], p.get("entity_id"), p.get("indicator_id"), p) not in seen
    return [f for f in ctx.findings if unseen(f)]


def withdraw_observations(conn: psycopg.Connection, obs_ids: list[int], dataset_id: str, reason: str,
                          asked_at: datetime | None = None) -> int:
    """Retire values a reviewer agreed are gone from the source. The rows stay, marked withdrawn.

    asked_at: when the question was put. A value that a load has confirmed since then is in the source
    again and is left alone, whatever the (older) question says."""
    if not obs_ids:
        return 0
    return conn.execute(
        "UPDATE stat.observation SET is_current=false, withdrawn_at=now(), withdrawn_reason=%s "
        "WHERE obs_id = ANY(%s) AND dataset_id=%s AND is_current "
        "AND (%s::timestamptz IS NULL OR last_verified_at < %s::timestamptz)",
        (reason[:500], obs_ids, dataset_id, asked_at, asked_at)).rowcount


WITHDRAWN_REASON = "no longer in the source"


def withdrawal_reason(payload: dict | None, review_id: int) -> str:
    """The public reason stored on values a reviewer agreed to withdraw. A loader that asks about values it moved
    to a new period or breakdown gives its own reason ('reason', or else the longer 'why'): 'no longer in the
    source' would not be true of them. The review number always survives the 500-character limit."""
    p = payload or {}
    text = str(p.get("reason") or p.get("why") or WITHDRAWN_REASON).strip()
    return f"{text[:470]} (review {review_id})"


def _settle_review(ctx: Ctx, missing: list[int], actor: str, note: str) -> None:
    """A held version is being published: apply the reviewer's decisions and close what is still open."""
    items = ctx.conn.execute(
        "SELECT review_id, status, payload FROM meta.review_item WHERE version_id=%s AND kind='missing_value' "
        "ORDER BY review_id", (ctx.version_id,)).fetchall()
    approved = [r for r in items if r["status"] == "approved"]
    agreed = {i for r in approved for i in (r["payload"] or {}).get("obs_ids", [])}
    if agreed and missing:
        gone = set(missing)
        # Each approved question withdraws its own values, with its own reason.
        ctx.stats["obs_withdrawn"] = sum(
            withdraw_observations(ctx.conn, [i for i in (r["payload"] or {}).get("obs_ids", []) if i in gone],
                                  ctx.dataset_id, withdrawal_reason(r["payload"], r["review_id"]))
            for r in approved)
    # Published with --force from the command line: the operator's decision covers the open notices.
    # A missing-value question stays open: closing it would look like agreeing to withdraw the values.
    ctx.conn.execute(
        "UPDATE meta.review_item SET status='approved', decided_at=now(), decided_by=%s, decision_note=%s "
        "WHERE version_id=%s AND status='open' AND kind <> 'missing_value'", (actor, note, ctx.version_id))


def _close_older_waiting(ctx: Ctx) -> None:
    """Versions fetched before the one being published, and still waiting for review, are out of date:
    approving one later would put an older file on top of a newer one. Close them and their findings."""
    older = [r["version_id"] for r in ctx.conn.execute(
        "UPDATE meta.dataset_version SET status='superseded', "
        "notes='a newer version was published before this one was decided' "
        "WHERE dataset_id=%s AND status IN ('pending_review','approved') AND version_id<>%s "
        "AND fetched_at < (SELECT fetched_at FROM meta.dataset_version WHERE version_id=%s) RETURNING version_id",
        (ctx.dataset_id, ctx.version_id, ctx.version_id)).fetchall()]
    if older:
        ctx.conn.execute(
            "UPDATE meta.review_item SET status='acknowledged', decided_at=now(), decided_by='pipeline', "
            "decision_note=%s WHERE version_id = ANY(%s) AND status='open'",
            (f"closed: version {ctx.version_id} of this dataset was published instead", older))
        ctx.stats["older_versions_closed"] = older


def publish_approved(limit: int = 20) -> dict[str, str]:
    """Publish every version a reviewer approved. Safe to call from any worker, any number of times:
    the per-dataset lock and the version state make a second call a no-op."""
    with connect(autocommit=True) as conn:
        waiting = conn.execute(
            "SELECT version_id, dataset_id FROM meta.dataset_version WHERE status='approved' "
            "ORDER BY version_id LIMIT %s", (limit,)).fetchall()
    out: dict[str, str] = {}
    for v in waiting:
        try:
            res = run_dataset(v["dataset_id"], "admin", force_publish=True, actor="admin",
                              expect_version_id=v["version_id"])
            out[v["dataset_id"]] = res["status"]
        except Exception as exc:  # recorded on the run and the version by run_dataset
            log.warning("publishing approved version %s of %s failed: %s", v["version_id"], v["dataset_id"],
                        str(exc)[:300])
            out[v["dataset_id"]] = "failed"
    return out


def log_rewording(ctx: Ctx, actor: str, how: str) -> None:
    """Keep, in the audit log, the note and method texts that _flush_observations replaced on unchanged values."""
    if not ctx.reworded:
        return
    # The earlier wording is listed with the rows that carried it, so one value's text can be traced back.
    before = [{"methodology": r["methodology"], "notes": r["notes"], "values": r["n"], "obs_ids": r["ids"]} for r in ctx.reworded]
    after = [{"methodology": r["new_methodology"], "notes": r["new_notes"], "values": r["n"]} for r in ctx.reworded]
    total = sum(r["n"] for r in ctx.reworded)
    ctx.conn.execute(
        "INSERT INTO meta.audit_log (actor, action, object_type, object_id, before, after, reason) "
        "VALUES (%s,'reword','dataset_version',%s,%s,%s,%s)",
        (actor, str(ctx.version_id), json.dumps(before), json.dumps(after),
         f"{total} unchanged value(s) of {ctx.dataset_id} carry a new note or method text ({how})"))


def log_relabelling(ctx: Ctx, actor: str, how: str) -> None:
    """Keep, in the audit log, the labels (RELABEL_FIELDS) that _flush_observations corrected on unchanged values."""
    if not ctx.relabelled:
        return
    before = [{**{f: r[f] for f in RELABEL_FIELDS}, "values": r["n"], "obs_ids": r["ids"]} for r in ctx.relabelled]
    after = [{**{f: r[f"new_{f}"] for f in RELABEL_FIELDS}, "values": r["n"]} for r in ctx.relabelled]
    total = sum(r["n"] for r in ctx.relabelled)
    ctx.conn.execute(
        "INSERT INTO meta.audit_log (actor, action, object_type, object_id, before, after, reason) "
        "VALUES (%s,'relabel','dataset_version',%s,%s,%s,%s)",
        (actor, str(ctx.version_id), json.dumps(before), json.dumps(after),
         f"{total} unchanged value(s) of {ctx.dataset_id} carry corrected labels ({how})"))


def _flush_observations(ctx: Ctx) -> None:
    """Insert new/changed observations, supersede old ones, touch unchanged ones."""
    if not ctx._obs:
        return
    conn = ctx.conn
    conn.execute("CREATE TEMP TABLE IF NOT EXISTS _obs_in (LIKE stat.observation INCLUDING DEFAULTS) ON COMMIT DROP")
    conn.execute("TRUNCATE _obs_in")
    cols = ["indicator_id", "entity_id", "disagg", "value", "value_low", "value_high", "period_label",
            "period_start", "period_end", "estimate_type", "confidence", "verification_status", "methodology",
            "boundary_basis", "notes", "source_url", "publication_date"]
    with conn.cursor().copy(f"COPY _obs_in ({', '.join(cols)}, dataset_id, version_id) FROM STDIN") as cp:
        for o in ctx._obs:
            cp.write_row([o[c] for c in cols] + [ctx.dataset_id, ctx.version_id])
    dup = conn.execute(
        "SELECT indicator_id, entity_id, disagg, period_label, count(*) n FROM _obs_in "
        "GROUP BY 1,2,3,4 HAVING count(*) > 1 LIMIT 5").fetchall()
    if dup:
        raise ValueError(f"duplicate observations in one load: {dup}")
    key = ("o.indicator_id=i.indicator_id AND o.entity_id=i.entity_id AND o.disagg=i.disagg "
           "AND o.period_label=i.period_label AND o.dataset_id=i.dataset_id AND o.is_current")
    # The same figure: value and bounds. A new interval around the same value is a new row, so the old one is kept.
    same = ("o.value = i.value AND o.value_low IS NOT DISTINCT FROM i.value_low "
            "AND o.value_high IS NOT DISTINCT FROM i.value_high")
    touched = conn.execute(
        f"UPDATE stat.observation o SET last_verified_at=now() FROM _obs_in i WHERE {key} AND {same}").rowcount
    # A loader may word a note or a method better while the figure stays the same. The row keeps its value,
    # its id and its dates; the wording it had goes into the audit log beside the publish entry (run_dataset).
    ctx.reworded = conn.execute(
        f"""WITH old AS (SELECT o.obs_id, o.methodology, o.notes, i.methodology new_methodology, i.notes new_notes
                         FROM stat.observation o JOIN _obs_in i ON {key} AND {same}
                         WHERE (o.methodology, o.notes) IS DISTINCT FROM (i.methodology, i.notes)),
                 put AS (UPDATE stat.observation o SET methodology = old.new_methodology, notes = old.new_notes
                         FROM old WHERE o.obs_id = old.obs_id)
            SELECT methodology, notes, new_methodology, new_notes, count(*) n, array_agg(obs_id ORDER BY obs_id) ids
            FROM old GROUP BY 1,2,3,4 ORDER BY n DESC, methodology, notes""").fetchall()
    # The same for the labels of a figure (RELABEL_FIELDS): corrected in place, the old labels go to the
    # audit log (log_relabelling). Without this, a corrected period or kind of estimate never reached a row
    # whose figure did not move.
    ctx.relabelled = conn.execute(
        f"""WITH old AS (SELECT o.obs_id, o.period_start::text period_start, o.period_end::text period_end,
                                o.estimate_type, o.confidence, o.boundary_basis,
                                i.period_start new_period_start, i.period_end new_period_end,
                                i.estimate_type new_estimate_type, i.confidence new_confidence,
                                i.boundary_basis new_boundary_basis
                         FROM stat.observation o JOIN _obs_in i ON {key} AND {same}
                         WHERE (o.period_start, o.period_end, o.estimate_type, o.confidence, o.boundary_basis)
                               IS DISTINCT FROM
                               (i.period_start, i.period_end, i.estimate_type, i.confidence, i.boundary_basis)),
                 put AS (UPDATE stat.observation o SET period_start = old.new_period_start,
                                period_end = old.new_period_end, estimate_type = old.new_estimate_type,
                                confidence = old.new_confidence, boundary_basis = old.new_boundary_basis
                         FROM old WHERE o.obs_id = old.obs_id)
            SELECT period_start, period_end, estimate_type, confidence, boundary_basis,
                   new_period_start::text new_period_start, new_period_end::text new_period_end,
                   new_estimate_type, new_confidence, new_boundary_basis,
                   count(*) n, array_agg(obs_id ORDER BY obs_id) ids
            FROM old GROUP BY 1,2,3,4,5,6,7,8,9,10 ORDER BY n DESC""").fetchall()
    conn.execute(f"DELETE FROM _obs_in i USING stat.observation o WHERE {key} AND {same}")
    # _obs_in.obs_id already holds fresh sequence values (column default).
    inserted = conn.execute(
        f"UPDATE stat.observation o SET is_current=false, superseded_by=i.obs_id FROM _obs_in i WHERE {key}").rowcount
    new_rows = conn.execute(
        """INSERT INTO stat.observation (obs_id, indicator_id, entity_id, disagg, value, value_low, value_high,
             period_label, period_start, period_end, estimate_type, dataset_id, version_id, source_url,
             publication_date, methodology, boundary_basis, confidence, verification_status, notes,
             last_verified_at, is_current)
           SELECT obs_id, indicator_id, entity_id, disagg, value, value_low, value_high, period_label, period_start,
             period_end, estimate_type, dataset_id, version_id, source_url, publication_date, methodology,
             boundary_basis, confidence, verification_status, notes, now(), true FROM _obs_in""").rowcount
    ctx.stats.update(obs_unchanged=touched, obs_superseded=inserted, obs_new=new_rows, rows=len(ctx._obs))
    if ctx.reworded:
        ctx.stats["obs_reworded"] = sum(r["n"] for r in ctx.reworded)
    if ctx.relabelled:
        ctx.stats["obs_relabelled"] = sum(r["n"] for r in ctx.relabelled)


SHRINK_FLOOR, SHRINK_KEEP = 20, 0.7


def check_shrink(ctx: Ctx, what: str, before: int, now: int) -> None:
    """Hold a reload that brings much less than is published.

    Losing more than 30% of a layer in one go is far more likely a cut-short answer from the source
    than a real change, and loading it would retire everything the answer left out. The critical
    finding sends the version to a reviewer, who can still accept it."""
    if before >= SHRINK_FLOOR and now < before * SHRINK_KEEP:
        ctx.finding("anomaly", "critical", f"{ctx.dataset_id}: the new file has {now:,} {what}, {before:,} are published",
                    previous=before, new=now, what=what)


def ensure_indicators(conn: psycopg.Connection, rows: Iterable[dict]) -> None:
    cols = ["indicator_id", "domain", "name_en", "name_prs", "name_ps", "unit", "unit_type", "decimals",
            "description", "higher_is", "aggregation", "is_derived", "derivation"]
    for r in rows:
        vals = [r.get(c, {"decimals": 0, "higher_is": "neutral", "aggregation": "none", "is_derived": False}.get(c))
                for c in cols]
        conn.execute(
            f"INSERT INTO stat.indicator ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))}) "
            "ON CONFLICT (indicator_id) DO UPDATE SET " + ", ".join(f"{c}=EXCLUDED.{c}" for c in cols[1:]), vals)
        if r.get("preferred"):
            conn.execute("UPDATE stat.indicator SET preferred_datasets=%s WHERE indicator_id=%s",
                         (list(r["preferred"]), r["indicator_id"]))


def assign_admin(conn: psycopg.Connection, table: str, version_id: int) -> int:
    """Point-in-polygon join of features/events to the primary COD-AB districts."""
    if table not in {"geo.feature", "geo.event"}:
        raise ValueError(table)
    return conn.execute(
        f"""UPDATE {table} f SET adm2_id = b.entity_id, adm1_id = e.parent_id
            FROM geo.boundary b JOIN geo.entity e ON e.entity_id = b.entity_id
            WHERE b.is_primary AND b.level = 2 AND f.version_id = %s AND f.geom IS NOT NULL
              AND ST_Intersects(b.geom, f.geom)""", (version_id,)).rowcount


def assign_nearest_district(cur, dataset_id: str, metres: float, *, layer: str | None = None,
                            subtype: str | None = None) -> int:
    """Give a current point that lies just outside every district the nearest one, when it is within `metres`.

    For points that stand on the boundary line itself (a border post, a pass on the frontier ridge): the
    boundary file and the point's source draw that line a little apart. Returns how many were placed."""
    return cur.execute(
        """UPDATE geo.feature f SET adm2_id = n.entity_id, adm1_id = n.parent_id
           FROM (SELECT DISTINCT ON (g.feature_id) g.feature_id, b.entity_id, e.parent_id
                 FROM geo.feature g
                 JOIN geo.boundary b ON b.is_primary AND b.level = 2 AND b.geom && ST_Expand(g.geom, %(deg)s)
                      AND ST_DWithin(b.geom::geography, g.geom::geography, %(m)s)
                 JOIN geo.entity e ON e.entity_id = b.entity_id
                 WHERE g.dataset_id = %(d)s AND g.is_current AND g.adm2_id IS NULL
                   AND (%(layer)s::text IS NULL OR g.layer = %(layer)s) AND (%(sub)s::text IS NULL OR g.subtype = %(sub)s)
                 ORDER BY g.feature_id, ST_Distance(b.geom::geography, g.geom::geography), b.entity_id) n
           WHERE f.feature_id = n.feature_id""",
        {"d": dataset_id, "m": metres, "deg": max(0.01, metres / 50_000), "layer": layer, "sub": subtype}).rowcount
