"""Fixtures for tests that write.

They run in a scratch database (naqsha_test) created in the same PostgreSQL server and dropped afterwards,
with the raw-file folder pointed at a temporary directory. The real database and data/raw are never touched.
"""
from __future__ import annotations

import json

import pytest

SCRATCH_DB = "naqsha_test"
FIXTURE_CONNECTOR = "test_fixture"

# What each fixture "publisher" serves right now: dataset_id -> rows.
SOURCE: dict[str, list[dict]] = {}


def serve(dataset_id: str, *rows: tuple[str, int, float]) -> None:
    """Change what the fixture source of a dataset publishes: (entity_id, year, value) rows."""
    SOURCE[dataset_id] = [dict(entity=e, year=y, value=v) for e, y, v in rows]


def _register_fixture_connector() -> None:
    from naqsha.ingest import framework as fw

    def working_copy(dataset_id: str):
        return fw.RAW / "fixture" / f"{dataset_id}.json"

    def fetch(ctx: fw.Ctx) -> list[fw.Fetched]:
        # A download: the working copy is replaced with whatever the source serves now.
        return [fw.snapshot_json(SOURCE[ctx.dataset_id], working_copy(ctx.dataset_id))]

    def load(ctx: fw.Ctx) -> None:
        # Like most real loaders, this reads the working copy at its fixed path, not ctx.files.
        for r in json.loads(working_copy(ctx.dataset_id).read_text()):
            label, start, end = fw.year_period(r["year"])
            ctx.obs("test.count", r["entity"], r["value"], label, start, end, "official_estimate", "high", "verified")

    fw.connector(FIXTURE_CONNECTOR, fetch)(load)


def seed_places() -> None:
    """A source, a few places and one indicator: enough for fixture datasets to load against."""
    from naqsha.core import db as core_db
    with core_db.connect(autocommit=True) as c, c.transaction():
        c.execute("""INSERT INTO meta.source (source_id, name, organization, tier, tier_rationale, access_method)
                     VALUES ('test.src', 'Fixture source', 'Tests', 3, 'fixture', 'download') ON CONFLICT DO NOTHING""")
        c.execute("""INSERT INTO meta.dataset (dataset_id, source_id, title, domain, geographic_resolution, connector)
                     VALUES ('test.geo', 'test.src', 'Fixture places', 'admin', 'district', 'none')
                     ON CONFLICT DO NOTHING""")
        v = c.execute("""INSERT INTO meta.dataset_version (dataset_id, content_sha256, status)
                         VALUES ('test.geo', repeat('0', 64), 'published')
                         ON CONFLICT (dataset_id, content_sha256) DO UPDATE SET status = 'published'
                         RETURNING version_id""").fetchone()["version_id"]
        places = [("AF", 0, "country", None, "Afghanistan", "افغانستان"),
                  ("AF01", 1, "province", "AF", "Kabul", "کابل"), ("AF02", 1, "province", "AF", "Kapisa", "کاپیسا"),
                  ("AF0101", 2, "district", "AF01", "Kabul", "کابل"), ("AF0201", 2, "district", "AF02", "Mahmud-e-Raqi", None)]
        for eid, level, kind, parent, en, prs in places:
            c.execute("""INSERT INTO geo.entity (entity_id, level, kind, parent_id, pcode, name_en, name_prs, dataset_id,
                           version_id, confidence, verification_status)
                         VALUES (%s,%s,%s,%s,%s,%s,%s,'test.geo',%s,'high','verified') ON CONFLICT DO NOTHING""",
                      (eid, level, kind, parent, eid, en, prs, v))
            c.execute("""INSERT INTO geo.entity_name (entity_id, name, lang, name_type, dataset_id)
                         VALUES (%s,%s,'en','official','test.geo') ON CONFLICT DO NOTHING""", (eid, en))
        c.execute("""INSERT INTO stat.indicator (indicator_id, domain, name_en, unit, unit_type)
                     VALUES ('test.count', 'test', 'Fixture count', 'people', 'count') ON CONFLICT DO NOTHING""")


@pytest.fixture(scope="session")
def scratch_url():
    from naqsha.core.config import DB_URL
    if not DB_URL:
        pytest.skip("needs the local database server")
    import psycopg
    from psycopg import conninfo, sql

    base = conninfo.conninfo_to_dict(DB_URL)
    assert base.get("dbname") != SCRATCH_DB, "the scratch database must not be the real one"
    server = conninfo.make_conninfo(**{**base, "dbname": "postgres"})
    drop = sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(SCRATCH_DB))
    with psycopg.connect(server, autocommit=True) as c:
        c.execute(drop)
        c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(SCRATCH_DB)))
    yield conninfo.make_conninfo(**{**base, "dbname": SCRATCH_DB})
    with psycopg.connect(server, autocommit=True) as c:
        c.execute(drop)


@pytest.fixture(scope="module")
def scratch(scratch_url, tmp_path_factory):
    """Point the pipeline and the API at the scratch database, migrated and seeded with a few places."""
    from naqsha.api import db as api_db
    from naqsha.core import db as core_db
    from naqsha.core.migrate import migrate
    from naqsha.ingest import framework as fw

    mp = pytest.MonkeyPatch()
    api_db.close()
    raw = tmp_path_factory.mktemp("raw")
    mp.setattr(core_db, "DB_URL", scratch_url)
    mp.setattr(api_db, "DB_URL", scratch_url)
    mp.setattr(fw, "RAW", raw)
    mp.setattr(fw, "VERSIONS", raw / "_versions")
    mp.setattr("naqsha.stats.derive.derive_all", lambda: {})   # derived statistics are not under test here
    migrate()
    _register_fixture_connector()
    seed_places()
    yield raw
    api_db.close()
    mp.undo()


@pytest.fixture()
def db(scratch):
    from naqsha.core import db as core_db
    with core_db.connect(autocommit=True) as c:
        yield c


@pytest.fixture()
def dataset(db):
    """Create a fixture dataset and return its id: dataset("name", auto_publish=False)."""
    def make(name: str, auto_publish: bool = False, connector: str = FIXTURE_CONNECTOR) -> str:
        dataset_id = f"test.{name}"
        db.execute("""INSERT INTO meta.dataset (dataset_id, source_id, title, domain, geographic_resolution, connector,
                        auto_publish) VALUES (%s, 'test.src', %s, 'test', 'province', %s, %s)""",
                   (dataset_id, f"Fixture {name}", connector, auto_publish))
        return dataset_id
    return make


@pytest.fixture(scope="module")
def reviewer(scratch):
    """An API client signed in as a reviewer, with the header every admin write needs."""
    from fastapi.testclient import TestClient

    from naqsha.api.app import app
    from naqsha.api.security import COOKIE, make_session
    with TestClient(app) as c:
        c.cookies.set(COOKIE, make_session("reviewer"))
        c.headers["x-naqsha"] = "1"
        yield c


@pytest.fixture()
def no_background(monkeypatch):
    """Stop the API from publishing in a background thread, as if it stopped right after the decision.
    Tests then publish the way the scheduler does: framework.publish_approved()."""
    from naqsha.api import admin
    calls: list[tuple[bool, bool]] = []
    monkeypatch.setattr(admin, "_after_decision", lambda publish, rederive: calls.append((publish, rederive)))
    return calls
