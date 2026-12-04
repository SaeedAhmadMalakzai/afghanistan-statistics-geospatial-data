#!/usr/bin/env python3
"""Checks of the live public copy. Run by: scripts/publish.sh check

    check_public.py https://afghanistan-statistics.vercel.app
    check_public.py --database

Reads only. With READER_URL in the environment (publish.sh sets it from the Keychain) it also logs in to the
hosted database as the site does and checks that this login can read the atlas and nothing else, and cannot write.
With --database it does only that: publish.sh runs it against a freshly loaded copy before the copy goes live.
Exits 1 when any check fails.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from naqsha.ingest.sensitive import names_a_site  # noqa: E402  the rule the loaders apply, read as the gate test reads it

MANIFEST = ROOT / "data" / "build" / "public" / "tiles.json"
SECURITY_WORDS = ["police", "prison", "embassy", "military", "checkpoint", "پولیس", "قوماندانی", "سفارت"]   # tests/test_api.py
NEVER_SHOWN = {"substation", "power_line", "tower", "mast", "antenna", "military", "police", "intelligence", "embassy",
               "consulate", "prison"}
POINT_LAYERS = ["health", "education", "airport", "place", "infrastructure", "market"]
LATER_LAYERS = ["mineral", "terrain", "waterbody"]   # checked once the copy holds them: added after the first publish
HEADERS = ["content-security-policy", "x-content-type-options", "referrer-policy", "x-frame-options", "permissions-policy"]

failed: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("ok    " if ok else "FAIL  ") + name + (f"  ({detail})" if detail and not ok else ""))
    if not ok:
        failed.append(name)


def note(text: str) -> None:
    """Something worth knowing that is not a failure: the server decides it, not this project."""
    print("note  " + text)


def sites_found(word: str, features: list[dict]) -> list[str]:
    """The search is fuzzy, so a word can find an unrelated name ("پولی", a mountain, for "پولیس"), as the gate
    test knows (backend/tests/test_api.py). What must never come back is a feature that carries the word, or a
    name the sensitive-site rule would leave out."""
    return [f["feature_id"] for f in features
            if word in f"{f.get('name') or ''} {f.get('name_local') or ''}".lower()
            or names_a_site(f.get("name"), f.get("layer")) or names_a_site(f.get("name_local"), f.get("layer"))]


def http_checks(site: str) -> None:
    with httpx.Client(base_url=site, timeout=40, follow_redirects=False) as c:
        r = c.get("/api/health")
        check("the API answers", r.status_code == 200 and r.json().get("ok") is True, f"{r.status_code} {r.text[:120]}")
        check("health says nothing about files on the server", "basemap" not in r.text)

        meta = c.get("/api/meta").json()
        counts = meta["counts"]
        check("34 provinces and the districts are there", counts["provinces"] == 34 and counts["districts"] > 300, str(counts))
        check("statistics, places and roads are there",
              counts["observations"] > 1000 and counts["features"] > 1000 and counts["segments"] > 1000, str(counts))

        for path in ("/api/admin/reviews", "/api/admin/runs", "/api/admin/audit", "/api/docs", "/api/openapi.json",
                     "/tiles/adm1/5/22/12.mvt", "/basemap.pmtiles"):
            check(f"{path} does not exist here", c.get(path).status_code == 404)
        r = c.post("/api/admin/login", json={"password": "x"}, headers={"x-naqsha": "1"})
        check("there is no admin sign-in", r.status_code in (404, 405), str(r.status_code))

        for word in SECURITY_WORDS:
            r = c.get("/api/search", params={"q": word})
            sites = sites_found(word, r.json()["features"]) if r.status_code == 200 else []
            check(f"search for {word!r} finds no site", r.status_code == 200 and not sites,
                  ", ".join(sites) if r.status_code == 200 else f"{r.status_code} {r.text[:120]}")
        held = {row["layer"] for row in meta["layers"]}
        for layer in POINT_LAYERS + [name for name in LATER_LAYERS if name in held]:
            feats = c.get(f"/api/layer/{layer}.geojson").json()["features"]
            shown = sorted({f["properties"]["sub"] for f in feats} & NEVER_SHOWN)
            check(f"layer {layer}: {len(feats)} points, none of a kind the atlas never shows", bool(feats) and not shown, str(shown))

        # A caller cannot make the function fail or fetch the planet's relief through it, and answers may be kept by the CDN.
        r = c.get("/api/search?q=kab%00ul")
        check("a control character in a request is a bad request, not a server error", r.status_code == 400, str(r.status_code))
        check("terrain deeper than the page asks for is not served", c.get("/terrain/13/5670/3260.png").status_code == 404)
        check("terrain far from the country is not served", c.get("/terrain/10/511/340.png").status_code == 404)
        r = c.get("/terrain/9/354/203.png")
        check("terrain of the country is served", r.status_code == 200 and r.content[:8] == b"\x89PNG\r\n\x1a\n", str(r.status_code))
        # The CDN keeps one answer per address. An address written another way, or with a question mark and
        # anything after it, would be a new answer each time: fetched again upstream, asked again of the database.
        odd = {path: c.get(path).status_code for path in (
            "/terrain/09/354/203.png", "/terrain/9/354/203.png?again=1", "/glyphs/Noto%20Sans%20Regular/0-255.pbf?again=1",
            "/glyphs/Some%20Other%20Font/0-255.pbf", "/glyphs/Noto%20Sans%20Regular/1-256.pbf", "/sprites/light.json?again=1",
            "/api/entities?again=1", "/api/meta?again=1")}
        check("an address written another way than the page writes it is refused",
              all(status in (400, 404) for status in odd.values()), str({p: s for p, s in odd.items() if s not in (400, 404)}))
        r = c.get("/glyphs/Noto%20Sans%20Regular/0-255.pbf")
        check("the map's letters are served", r.status_code == 200 and len(r.content) > 1000, str(r.status_code))
        r = c.get("/sprites/light.json")
        check("the map's symbols are served", r.status_code == 200 and r.headers.get("content-type", "").startswith("application/json"),
              str(r.status_code))
        # Vercel's CDN consumes s-maxage and never passes it on (vercel.com/docs/caching/cache-control-headers), so
        # whether it keeps an answer shows in x-vercel-cache: asked again, the answer comes from the CDN.
        for path in ("/api/layer/health.geojson", "/api/mask.geojson", "/api/entities"):
            seen = []
            for _ in range(3):
                r = c.get(path)
                seen.append(f"{r.status_code} {r.headers.get('x-vercel-cache')}")
                if len(seen) > 1 and r.status_code == 200 and r.headers.get("x-vercel-cache") in ("HIT", "STALE"):
                    break
            check(f"the CDN keeps {path}", seen[-1] in ("200 HIT", "200 STALE") and len(seen) > 1, ", ".join(seen))
        cache = c.get("/api/entities").headers.get("cache-control", "")
        check("a browser asks again for an API answer: only the CDN keeps it", "max-age=0" in cache, cache)
        check("the health check is never kept", c.get("/api/health").headers.get("cache-control") == "no-store")
        # An answer that failed carries no name either, so each one has to be an answer first.
        answers = {path: c.get(path) for path in ("/api/sources", "/api/meta", "/api/entity/AF0101",
                                                  "/api/entity/AF0101/series?indicator=pop.modeled")}
        unanswered = [f"{path}: {r.status_code}" for path, r in answers.items() if r.status_code != 200]
        check("the answers searched for the working name are answers", not unanswered, ", ".join(unanswered))
        named = [path for path, r in answers.items() if "naqsha" in r.text.lower()]
        check("no API answer carries the working name", not named, ", ".join(named))

        r = c.post("/api/ask", json={"q": "population of Herat", "lang": "en"}, headers={"x-naqsha": "1"})
        check("the assistant answers", r.status_code == 200, f"{r.status_code} {r.text[:120]}")
        r = c.get("/api/export", params={"indicator": "pop.total", "level": 1, "fmt": "csv"})
        check("the CSV export works", r.status_code == 200 and r.headers.get("content-type", "").startswith("text/csv")
              and "\n" in r.text, f"{r.status_code} {r.headers.get('content-type')}")

        page = c.get("/")
        check("the page loads", page.status_code == 200 and "Afghanistan Statistics and Geospatial Data" in page.text)
        check("the page credits its developer", "Saeed Malakzai" in page.text)
        check("the page carries a share preview", 'property="og:image"' in page.text and 'property="og:title"' in page.text)
        check("the old name is gone from the page", "naqsha" not in page.text.lower().replace("x-naqsha", ""))
        for response, what in ((page, "the page"), (c.get("/api/meta"), "the API")):
            missing = [h for h in HEADERS if h not in response.headers]
            check(f"{what} sends the security headers", not missing, ", ".join(missing))
        image = c.get("/og.png")
        check("the share image is served", image.status_code == 200 and image.headers.get("content-type", "").startswith("image/png")
              and image.content[:8] == b"\x89PNG\r\n\x1a\n", f"{image.status_code} {image.headers.get('content-type')}")

        # Three different ranges of each archive, compared with the file as built. A cache between the page and
        # the file store once answered every range with the first one it had seen; only a second range shows that.
        archives = json.loads(MANIFEST.read_text())["archives"]
        for layer, a in archives.items():
            built = (ROOT / "data" / "build" / a["source"]) if "source" in a else MANIFEST.parent / a["file"]
            if not built.is_file() or built.stat().st_size != a["bytes"]:
                # Not the same as passed: the file on this machine is no longer the one the manifest describes.
                check(f"map archive {layer}: the built file is the one the manifest names", False,
                      "built again since; run scripts/publish.sh tiles and publish before comparing")
                continue
            wrong = []
            with built.open("rb") as f:
                for start, end in ((0, 126), (16384, 17383), (a["bytes"] - 500, a["bytes"] - 1)):
                    r = c.get(f"/tiles/{a['file']}", headers={"Range": f"bytes={start}-{end}"})
                    f.seek(start)
                    if (r.status_code != 206 or r.headers.get("content-range") != f"bytes {start}-{end}/{a['bytes']}"
                            or r.content != f.read(end - start + 1)):
                        wrong.append(f"{start}-{end}: {r.status_code} {r.headers.get('content-range')}")
            check(f"map archive {layer}: byte ranges return the bytes that were built", not wrong, "; ".join(wrong))
        check("an archive that was never built is not found", c.get("/tiles/nothing-000000000000.pmtiles").status_code in (403, 404))


def database_checks(url: str) -> None:
    import psycopg

    with psycopg.connect(url, autocommit=True, connect_timeout=30) as db:
        check("the site's login reads the atlas", db.execute("SELECT count(*) FROM geo.entity").fetchone()[0] > 300)
        for table in ("meta.row_history", "meta.audit_log", "meta.admin_session"):
            try:
                db.execute(f"SELECT count(*) FROM {table}")
                check(f"the site's login cannot read {table}", False, "it could")
            except psycopg.errors.InsufficientPrivilege:
                check(f"the site's login cannot read {table}", True)
        for name, sql in (("change a row", "UPDATE geo.entity SET name_en = name_en WHERE false"),
                          ("make a table", "CREATE TABLE public.probe (n int)"),
                          ("write even after asking for a writing transaction",
                           "BEGIN READ WRITE; UPDATE geo.entity SET name_en = name_en WHERE false; ROLLBACK"),
                          ("make a table in a writing transaction", "BEGIN READ WRITE; CREATE TABLE public.probe (n int); ROLLBACK"),
                          ("make a table in another schema", "BEGIN READ WRITE; CREATE TABLE geo.probe (n int); ROLLBACK"),
                          ("make a temporary table", "BEGIN READ WRITE; CREATE TEMP TABLE probe (n int); ROLLBACK"),
                          ("read the list of migrations", "SELECT count(*) FROM public.schema_migration")):
            try:
                db.execute(sql)
                check(f"the site's login cannot {name}", False, "it could")
            except (psycopg.errors.InsufficientPrivilege, psycopg.errors.ReadOnlySqlTransaction):
                check(f"the site's login cannot {name}", True)
                if db.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
                    db.execute("ROLLBACK")
        # A large object needs no table. Taking the right to store one from everyone needs a superuser
        # (db/public/reader.sql), which a hosted server's administrator may not be: reported, not failed.
        try:
            db.execute("BEGIN READ WRITE; SELECT lo_create(0); ROLLBACK")
            note("the site's login can store a large object in a writing transaction: this server's administrator "
                 "could not take that right away")
        except (psycopg.errors.InsufficientPrivilege, psycopg.errors.ReadOnlySqlTransaction):
            check("the site's login cannot store a large object", True)
            if db.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
                db.execute("ROLLBACK")
        role = db.execute("SELECT rolsuper, rolcreatedb, rolcreaterole, rolbypassrls FROM pg_roles WHERE rolname = current_user").fetchone()
        check("the site's login has no special rights", not any(role), str(role))
        limits = (db.execute("SHOW statement_timeout").fetchone()[0], db.execute("SHOW default_transaction_read_only").fetchone()[0])
        check("the site's login starts read-only with a 20 second limit per statement", limits == ("20s", "on"), str(limits))
        # What the scrub leaves behind (db/public/scrub.sql), seen as the site sees it.
        left = db.execute("""SELECT (SELECT count(*) FROM meta.dataset_version WHERE notes IS NOT NULL OR local_path IS NOT NULL
                                       OR work_paths IS NOT NULL OR validation - 'sensitive_rule' <> '{}'),
                                    (SELECT count(*) FROM meta.ingestion_run WHERE error IS NOT NULL OR stats <> '{}'),
                                    (SELECT count(*) FROM (SELECT dataset_id FROM meta.ingestion_run GROUP BY 1 HAVING count(*) > 1) x),
                                    (SELECT count(*) FROM geo.network WHERE geom IS NOT NULL),
                                    (SELECT count(*) FROM geo.network),
                                    (SELECT count(*) FROM stat.price p WHERE NOT EXISTS
                                       (SELECT 1 FROM geo.feature f WHERE f.feature_id = p.market_id))""").fetchone()
        check("the copy holds no version notes, local paths or load statistics", left[0] == 0 and left[1] == 0, str(left[:2]))
        check("the copy holds one run per dataset, the newest", left[2] == 0, str(left[2]))
        check("roads and rivers are counted in the copy and their lines are not in it", left[3] == 0 and left[4] > 1000, str(left[3:5]))
        check("every price in the copy belongs to a market that is in it", left[5] == 0, str(left[5]))


def main() -> int:
    if sys.argv[1:] == ["--database"]:
        if not os.environ.get("READER_URL"):
            print("READER_URL is not set")
            return 2
        database_checks(os.environ["READER_URL"])
    elif len(sys.argv) != 2 or not sys.argv[1].startswith("https://"):
        print(__doc__)
        return 2
    else:
        http_checks(sys.argv[1].rstrip("/"))
        if os.environ.get("READER_URL"):
            database_checks(os.environ["READER_URL"])
        elif os.environ.get("REQUIRE_DATABASE_CHECKS") == "1":
            # publish.sh asks for the login checks. Without the address they did not run, and that is a failure.
            check("the database login checks ran", False, "READER_URL is not set")
        else:
            print("skipped the database login checks: READER_URL is not set")
    print(f"\n{len(failed)} failed" if failed else "\nall checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
