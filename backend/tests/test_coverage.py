"""The coverage page's counts: what is held where, and which statistics are old, provisional, partial or disputed.

Runs in the scratch database (see conftest.py). The rows are written straight into it, so each case is exact."""
from __future__ import annotations

from datetime import date

import pytest

from naqsha.api import public

INDICATORS = ("test.cov_a", "test.cov_b")
DATASETS = ("test.cov1", "test.cov2")


@pytest.fixture()
def held(db):
    db.execute("""INSERT INTO stat.indicator (indicator_id, domain, name_en, unit, unit_type)
                  VALUES ('test.cov_a', 'health', 'Coverage A', 'people', 'count'),
                         ('test.cov_b', 'water', 'Coverage B', '%', 'percent')""")
    versions = {}
    for ds, status in (("test.cov1", "published"), ("test.cov2", "published"), ("test.cov3", "pending_review")):
        db.execute("""INSERT INTO meta.dataset (dataset_id, source_id, title, domain, geographic_resolution, connector)
                      VALUES (%s, 'test.src', %s, 'test', 'province', 'none')""", (ds, ds))
        versions[ds] = db.execute("""INSERT INTO meta.dataset_version (dataset_id, content_sha256, status)
                                     VALUES (%s, repeat('a', 64), %s) RETURNING version_id""", (ds, status)).fetchone()["version_id"]

    def obs(ind, eid, value, year, ds, status="verified", disagg="total", current=True):
        db.execute("""INSERT INTO stat.observation (indicator_id, entity_id, disagg, value, period_label, period_start,
                        period_end, estimate_type, dataset_id, version_id, confidence, verification_status, is_current,
                        withdrawn_at, withdrawn_reason)
                      VALUES (%s, %s, %s, %s, %s, %s, %s, 'official_estimate', %s, %s, 'high', %s, %s, %s, %s)""",
                   (ind, eid, disagg, value, str(year), date(year, 1, 1), date(year, 12, 31), ds, versions[ds], status,
                    current, None if current else date.today(), None if current else "replaced in a test"))

    # A: both provinces from one source this year; Kabul again from a second, older source; one district, provisional.
    obs("test.cov_a", "AF01", 10, 2025, "test.cov1")
    obs("test.cov_a", "AF02", 20, 2025, "test.cov1")
    obs("test.cov_a", "AF01", 9, 2010, "test.cov2")
    obs("test.cov_a", "AF0101", 5, 2010, "test.cov2", status="provisional")
    obs("test.cov_a", "AF0201", 3, 2025, "test.cov1", disagg="female")   # a part of a place is not a figure for it
    # B: the country and Kapisa, both from 2008; Kabul's figure was withdrawn, so Kabul holds none.
    obs("test.cov_b", "AF", 40, 2008, "test.cov1")
    obs("test.cov_b", "AF02", 50, 2008, "test.cov1")
    obs("test.cov_b", "AF01", 1, 2008, "test.cov1", current=False)
    # One open disagreement on A. Neither a decided one on B nor one on a version still waiting for review counts.
    db.execute("""INSERT INTO meta.review_item (dataset_id, version_id, kind, severity, indicator_id, title)
                  VALUES ('test.cov1', %s, 'conflict', 'warning', 'test.cov_a', 'A disagrees')""", (versions["test.cov1"],))
    db.execute("""INSERT INTO meta.review_item (dataset_id, version_id, kind, severity, indicator_id, title, status, decided_at)
                  VALUES ('test.cov1', %s, 'conflict', 'warning', 'test.cov_b', 'B settled', 'acknowledged', now())""",
               (versions["test.cov1"],))
    db.execute("""INSERT INTO meta.review_item (dataset_id, version_id, kind, severity, indicator_id, title)
                  VALUES ('test.cov3', %s, 'conflict', 'warning', 'test.cov_b', 'B unseen')""", (versions["test.cov3"],))
    public._cache.clear()
    yield public._coverage()
    public._cache.clear()
    db.execute("DELETE FROM meta.review_item WHERE indicator_id = ANY(%s)", (list(INDICATORS),))
    db.execute("DELETE FROM stat.observation WHERE indicator_id = ANY(%s)", (list(INDICATORS),))
    db.execute("DELETE FROM stat.indicator WHERE indicator_id = ANY(%s)", (list(INDICATORS),))
    for ds in (*DATASETS, "test.cov3"):
        db.execute("DELETE FROM meta.dataset_version WHERE dataset_id = %s", (ds,))
        db.execute("DELETE FROM meta.dataset WHERE dataset_id = %s", (ds,))


def _ind(cov: dict, iid: str) -> dict:
    return next(i for i in cov["indicators"] if i["indicator_id"] == iid)


def test_a_statistic_counts_where_a_place_has_a_current_figure_for_the_whole_place(held):
    a = _ind(held, "test.cov_a")
    assert set(a["levels"]) == {"1", "2"}                      # no figure for the country, so no country level
    p = a["levels"]["1"]
    assert (p["units"], p["of"], p["sources"], p["periods"], p["latest"]) == (2, 2, 2, 2, "2025")
    assert p["missing"] == []
    d = a["levels"]["2"]
    assert (d["units"], d["of"], d["missing"]) == (1, 2, ["AF0201"])   # the breakdown for AF0201 does not count


def test_a_withdrawn_figure_leaves_its_place_without_one(held):
    b = _ind(held, "test.cov_b")
    assert b["levels"]["1"]["units"] == 1 and b["levels"]["1"]["missing"] == ["AF01"]
    assert b["levels"]["0"]["units"] == 1


def test_old_provisional_and_disputed_statistics_are_marked(held):
    a, b = _ind(held, "test.cov_a"), _ind(held, "test.cov_b")
    assert not a["levels"]["1"]["old"] and a["levels"]["2"]["old"]    # each level by its own newest period
    assert b["levels"]["0"]["old"] and b["levels"]["1"]["old"]
    assert held["old_before"] < date.today().isoformat()
    assert (a["levels"]["2"]["unverified"], a["levels"]["2"]["observations"]) == (1, 1)
    assert a["levels"]["1"]["unverified"] == 0
    assert a["conflicts"] == 1 and b["conflicts"] == 0


def test_each_place_counts_its_statistics_by_subject_and_its_sources(held):
    places = {p["entity_id"]: p for p in held["places"]}
    assert "AF" not in places                                   # the country is not a row of the place table
    assert places["AF01"]["domains"] == {"health": 1} and places["AF01"]["sources"] == 2
    assert places["AF02"]["domains"] == {"health": 1, "water": 1} and places["AF02"]["sources"] == 1
    assert places["AF0201"]["domains"] == {} and places["AF0201"]["sources"] == 0
    assert held["totals"] == {"0": 1, "1": 2, "2": 2}


def test_the_cutoff_for_old_survives_a_leap_day():
    assert public._years_before(date(2028, 2, 29), 5) == date(2023, 2, 28)
    assert public._years_before(date(2026, 11, 29), 5) == date(2021, 11, 29)
