"""The scrub that turns a copy of the database into the public copy (db/public/scrub.sql).

Run in the scratch database (see conftest.py), inside a transaction that is rolled back, so the other test
modules that share that database find it as they left it.
"""
from __future__ import annotations

from pathlib import Path

import psycopg
import pytest

SCRUB = Path(__file__).resolve().parents[2] / "db" / "public" / "scrub.sql"


@pytest.fixture(autouse=True)
def _scratch(scratch):
    """Every test in this module runs against the scratch database."""


def scrub_statements() -> str:
    """What scrub.sql runs inside its own transaction, without the BEGIN and COMMIT around it."""
    text = SCRUB.read_text(encoding="utf-8")
    return text[text.index("BEGIN;") + len("BEGIN;"):text.index("COMMIT;")]


def test_the_scrub_refuses_a_copy_that_still_holds_row_history(db):
    name = "SELECT name_en FROM geo.entity WHERE entity_id = 'AF0101'"
    before = db.execute(name).fetchone()["name_en"]   # other modules rename this row in the shared scratch database
    with pytest.raises(psycopg.errors.RaiseException, match="reached the staging copy"):
        with db.transaction():
            db.execute("UPDATE geo.entity SET name_en = name_en || ' (edited)' WHERE entity_id = 'AF0101'")   # leaves a history row
            assert db.execute("SELECT count(*) n FROM meta.row_history").fetchone()["n"] > 0
            db.execute(scrub_statements())
    assert db.execute(name).fetchone()["name_en"] == before   # the refusal undid everything


def test_the_scrub_removes_what_the_public_api_never_serves(db):
    with db.transaction() as tx:
        # The copy arrives without history, audit log and sessions (pg_dump leaves their rows out).
        db.execute("SET LOCAL session_replication_role = replica")
        db.execute("DELETE FROM meta.row_history; DELETE FROM meta.audit_log; DELETE FROM meta.admin_session")
        version = db.execute("""INSERT INTO meta.dataset_version (dataset_id, content_sha256, local_path, work_paths)
                                VALUES ('test.geo', repeat('a', 64), '_versions/test.geo/aaaa/0/places.json', 'fixture/places.json')
                                RETURNING version_id""").fetchone()["version_id"]
        db.execute("""INSERT INTO meta.ingestion_run (dataset_id, trigger, status, error)
                      VALUES ('test.geo', 'cli', 'failed', 'FileNotFoundError: /Users/someone/data/raw/places.json')""")
        db.execute("""INSERT INTO meta.review_item (kind, severity, title, status, decided_at, decided_by)
                      VALUES ('changed_dataset', 'info', 'Decided item', 'approved', now(), 'admin'),
                             ('conflict', 'warning', 'Open item', 'open', NULL, NULL)""")
        # Open findings on three versions: one still waiting for review, one since replaced, and the published one.
        shown = db.execute("SELECT version_id FROM meta.dataset_version WHERE dataset_id = 'test.geo' AND status = 'published'").fetchone()
        if shown is None:
            db.execute("UPDATE meta.dataset_version SET status = 'published' WHERE version_id = %s", (version,))
        published = shown["version_id"] if shown else version
        for title, status, sha in (("Held item", "pending_review", "b"), ("Replaced item", "superseded", "c")):
            other = db.execute("""INSERT INTO meta.dataset_version (dataset_id, content_sha256, status)
                                  VALUES ('test.geo', repeat(%s, 64), %s) RETURNING version_id""", (sha, status)).fetchone()["version_id"]
            db.execute("""INSERT INTO meta.review_item (dataset_id, version_id, kind, severity, title, payload)
                          VALUES ('test.geo', %s, 'high_impact', 'critical', %s, '{"previous": 100, "new": 123456}')""", (other, title))
        db.execute("""INSERT INTO meta.review_item (dataset_id, version_id, kind, severity, title)
                      VALUES ('test.geo', %s, 'anomaly', 'info', 'Published item')""", (published,))
        for feature_id, current in (("test/current", True), ("test/retired", False)):
            db.execute("""INSERT INTO geo.feature (feature_id, layer, name, geom, dataset_id, version_id, verification_status, is_current)
                          VALUES (%s, 'health', 'Fixture clinic', ST_SetSRID(ST_MakePoint(69.2, 34.5), 4326), 'test.geo', %s,
                                  'unverified', %s)""", (feature_id, version, current))
            db.execute("""INSERT INTO stat.price (market_id, obs_date, commodity, unit, pricetype, currency, price, dataset_id, version_id)
                          VALUES (%s, '2026-10-15', 'Wheat flour', 'KG', 'Retail', 'AFN', 40, 'test.geo', %s)""", (feature_id, version))
        db.execute("""INSERT INTO geo.network (segment_id, layer, class, name, geom, length_km, dataset_id, version_id)
                      VALUES ('test/road', 'road', 'primary', 'Fixture road',
                              ST_Multi(ST_SetSRID(ST_MakeLine(ST_MakePoint(69.1, 34.5), ST_MakePoint(69.2, 34.5)), 4326)), 9.2,
                              'test.geo', %s)""", (version,))
        db.execute("""UPDATE meta.dataset_version SET notes = 'kept by the operator',
                             validation = '{"sensitive_rule": "abc123", "rows": 4, "findings_at_publish": ["a title"]}'
                      WHERE version_id = %s""", (version,))
        for status in ("succeeded", "failed", "no_change"):
            db.execute("""INSERT INTO meta.ingestion_run (dataset_id, trigger, status, stats)
                          VALUES ('test.geo', 'cli', %s, '{"rows": 4, "files": ["places.json"]}')""", (status,))

        db.execute(scrub_statements())

        assert db.execute("SELECT count(*) n FROM meta.ingestion_run WHERE error IS NOT NULL").fetchone()["n"] == 0
        assert db.execute("""SELECT count(*) n FROM meta.dataset_version
                             WHERE local_path IS NOT NULL OR work_paths IS NOT NULL""").fetchone()["n"] == 0
        # Decided items stay behind, and so does a finding about a version that is not the one on show.
        assert sorted(r["title"] for r in db.execute("SELECT title FROM meta.review_item WHERE title LIKE '%% item'")) == [
            "Open item", "Published item"]
        assert [r["feature_id"] for r in db.execute("SELECT feature_id FROM geo.feature WHERE feature_id LIKE 'test/%%'")] == ["test/current"]
        # Of the run log, each dataset's newest run and nothing it counted; of a version, only the rule it was loaded under.
        assert [(r["status"], r["stats"]) for r in db.execute(
            "SELECT status, stats FROM meta.ingestion_run WHERE dataset_id = 'test.geo'")] == [("no_change", {})]
        assert db.execute("SELECT notes, validation FROM meta.dataset_version WHERE version_id = %s", (version,)).fetchone() == {
            "notes": None, "validation": {"sensitive_rule": "abc123"}}
        assert db.execute("SELECT count(*) n FROM meta.dataset_version WHERE validation - 'sensitive_rule' <> '{}'").fetchone()["n"] == 0
        # The retired market's prices went with it; the road is still counted, its line stayed behind.
        assert [r["market_id"] for r in db.execute("SELECT market_id FROM stat.price WHERE market_id LIKE 'test/%%'")] == ["test/current"]
        assert db.execute("SELECT name, length_km::float8 km, geom FROM geo.network WHERE segment_id = 'test/road'").fetchone() == {
            "name": "Fixture road", "km": 9.2, "geom": None}
        # Scrubbing is not a data change: it leaves no history of its own behind.
        assert db.execute("SELECT count(*) n FROM meta.row_history").fetchone()["n"] == 0
        raise psycopg.Rollback(tx)


def closing_guards() -> list[str]:
    """The DO blocks scrub.sql runs after its transaction: the checks that refuse a copy."""
    text = SCRUB.read_text(encoding="utf-8")
    return ["DO $$" + block.split("END $$;")[0] + "END $$;" for block in text[text.index("COMMIT;"):].split("DO $$")[1:]]


def run_guards(db) -> None:
    for block in closing_guards():
        db.execute(block)


def test_the_scrub_has_three_closing_guards_and_a_clean_copy_passes_them(db):
    assert len(closing_guards()) == 2          # one for foreign keys, one that reads the texts for two things
    with db.transaction() as tx:
        db.execute("SET LOCAL session_replication_role = replica")
        db.execute("DELETE FROM meta.row_history; DELETE FROM meta.audit_log; DELETE FROM meta.admin_session")
        db.execute(scrub_statements())
        run_guards(db)
        raise psycopg.Rollback(tx)


@pytest.mark.parametrize("statement, complaint", [
    ("UPDATE meta.dataset SET caveats = 'copied from /Users/someone/data/raw/file.xlsx' WHERE dataset_id = 'test.geo'", "a local path in meta.dataset.caveats"),
    ("UPDATE meta.dataset SET description = '/private/tmp/work/file.csv' WHERE dataset_id = 'test.geo'", "a local path in meta.dataset.description"),
    ("UPDATE meta.source SET terms_notes = 'see \"/home/builder/notes.txt\"' WHERE source_id = 'test.src'", "a local path in meta.source.terms_notes"),
    ("UPDATE meta.dataset SET caveats = 'read from file:///Users/someone/data/raw/file.xlsx' WHERE dataset_id = 'test.geo'", "a local path in meta.dataset.caveats"),
    ("UPDATE meta.dataset SET caveats = 'kept in ~/Projects/atlas/data/raw' WHERE dataset_id = 'test.geo'", "a local path in meta.dataset.caveats"),
    ("UPDATE meta.dataset SET caveats = 'cd raw;/tmp/work/file.csv' WHERE dataset_id = 'test.geo'", "a local path in meta.dataset.caveats"),
    ("UPDATE meta.dataset SET caveats = 'sort in.csv >/var/folders/ab/out.csv' WHERE dataset_id = 'test.geo'", "a local path in meta.dataset.caveats"),
    ("UPDATE meta.dataset SET caveats = 'run `/opt/tool/bin/convert`' WHERE dataset_id = 'test.geo'", "a local path in meta.dataset.caveats"),
    ("UPDATE meta.dataset SET caveats = 'files {/Volumes/disk/a.csv}' WHERE dataset_id = 'test.geo'", "a local path in meta.dataset.caveats"),
    ("UPDATE meta.dataset SET methodology = 'District sums computed by Naqsha.' WHERE dataset_id = 'test.geo'", "the working name in meta.dataset.methodology"),
    ("UPDATE stat.indicator SET description = 'Counted by NAQSHA from the table.' WHERE indicator_id = 'test.count'", "the working name in stat.indicator.description"),
])
def test_the_scrub_refuses_a_copy_with_a_local_path_or_the_working_name(db, statement, complaint):
    with pytest.raises(psycopg.errors.RaiseException, match=complaint):
        with db.transaction():
            db.execute(statement)
            run_guards(db)


def test_the_text_guard_lets_web_addresses_and_real_place_names_through(db):
    with db.transaction() as tx:
        db.execute("SET LOCAL session_replication_role = replica")
        db.execute("DELETE FROM meta.row_history; DELETE FROM meta.audit_log; DELETE FROM meta.admin_session")
        db.execute(scrub_statements())
        db.execute("""UPDATE meta.dataset SET url = 'https://example.org/home/data/var/tmp/file.csv',
                             caveats = 'Published at https://example.org/Users/guide and https://example.org/tmp/x. About 5~/10 of rows; see profile:/users/guide.'
                      WHERE dataset_id = 'test.geo'""")
        version = db.execute("SELECT current_version_id v FROM meta.dataset WHERE dataset_id = 'test.geo'").fetchone()["v"] or \
            db.execute("SELECT max(version_id) v FROM meta.dataset_version WHERE dataset_id = 'test.geo'").fetchone()["v"]
        # OpenStreetMap has a village of this name; a name is spelled as its source spells it.
        db.execute("""INSERT INTO geo.feature (feature_id, layer, subtype, name, geom, dataset_id, version_id, verification_status)
                      VALUES ('test/village', 'place', 'village', 'Naqsha', ST_SetSRID(ST_MakePoint(70.9, 35.3), 4326), 'test.geo', %s,
                              'provisional')""", (version,))
        run_guards(db)
        raise psycopg.Rollback(tx)


def test_the_scrub_refuses_a_copy_where_a_row_points_at_a_removed_row(db):
    with pytest.raises(psycopg.errors.RaiseException, match="rows point at rows the scrub removed: stat.price.price_market_id_fkey"):
        with db.transaction():
            db.execute("SET LOCAL session_replication_role = replica")     # as inside the scrub: foreign keys are silent
            version = db.execute("SELECT max(version_id) v FROM meta.dataset_version WHERE dataset_id = 'test.geo'").fetchone()["v"]
            db.execute("""INSERT INTO stat.price (market_id, obs_date, commodity, unit, pricetype, currency, price, dataset_id, version_id)
                          VALUES ('test/no-such-market', '2026-10-15', 'Wheat flour', 'KG', 'Retail', 'AFN', 40, 'test.geo', %s)""", (version,))
            run_guards(db)
