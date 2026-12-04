"""How a load treats an unchanged figure whose labels change, a figure whose interval changes, and a
breakdown that disappears from the file, in a scratch database (see conftest.py)."""
from __future__ import annotations

from datetime import date

import pytest


@pytest.fixture(autouse=True)
def _scratch(scratch):
    """Every test in this module runs against the scratch database."""


BASE: dict = dict(edition=1, years=(2024,), breakdowns=("total",), value=40, low=None, high=None,
                  kind="official_estimate", confidence="high", basis=None, start=None)
SHAPE: dict = dict(BASE)


def _register_shape_fixture() -> None:
    """A loader whose rows SHAPE sets: which years and breakdowns, the figure and its labels."""
    from naqsha.ingest import framework as fw

    def fetch(ctx: fw.Ctx) -> list[fw.Fetched]:
        return [fw.snapshot_json({"edition": SHAPE["edition"]}, fw.RAW / "fixture" / "shape.json")]

    def load(ctx: fw.Ctx) -> None:
        for year in SHAPE["years"]:
            label, start, end = fw.year_period(year)
            for place in ("AF01", "AF02"):
                for disagg in SHAPE["breakdowns"]:
                    ctx.obs("test.count", place, SHAPE["value"], label, SHAPE["start"] or start, end, SHAPE["kind"],
                            SHAPE["confidence"], "verified", disagg=disagg, value_low=SHAPE["low"],
                            value_high=SHAPE["high"], boundary_basis=SHAPE["basis"], notes="Read from the table.")

    fw.connector("test_shape", fetch)(load)


@pytest.fixture()
def shaped(dataset):
    """(publish, reload): publish(name, **shape) loads a new fixture dataset and returns its id;
    reload(ds, **changes) loads its published file again with the changed loader. SHAPE is reset afterwards."""
    from naqsha.ingest import framework as fw
    _register_shape_fixture()

    def publish(name: str, **shape) -> str:
        SHAPE.clear()
        SHAPE.update(BASE, **shape)
        ds = dataset(name, connector="test_shape")
        assert fw.run_dataset(ds, "cli")["status"] == "published"
        return ds

    def reload(ds: str, **changes) -> dict:
        SHAPE.update(changes)
        return fw.run_dataset(ds, "cli", reload_current=True, actor="cli")

    yield publish, reload
    SHAPE.clear()
    SHAPE.update(BASE)


def rows(db, ds: str) -> list[dict]:
    return db.execute("""SELECT obs_id, entity_id, disagg, period_label, value, value_low, value_high,
                                period_start::text ps, estimate_type, confidence, boundary_basis, is_current, superseded_by
                         FROM stat.observation WHERE dataset_id=%s ORDER BY obs_id""", (ds,)).fetchall()


def current_version(db, ds: str) -> int:
    return db.execute("SELECT current_version_id v FROM meta.dataset WHERE dataset_id=%s", (ds,)).fetchone()["v"]


def test_a_reload_corrects_the_labels_of_an_unchanged_figure_in_place_and_keeps_the_old_ones(db, shaped):
    """Same figure, corrected kind of estimate and boundary: the row keeps its id and history, the old labels
    go to the audit log, and the reviewer is told once."""
    publish, reload = shaped
    ds = publish("relabel_figure")
    before = rows(db, ds)

    first = reload(ds, kind="modeled", basis="COD-AB v04")
    second = reload(ds)

    assert first["status"] == "published" and first["stats"]["obs_relabelled"] == 2
    assert "obs_relabelled" not in second["stats"]                # nothing left to correct the second time
    after = rows(db, ds)
    assert [r["obs_id"] for r in after] == [r["obs_id"] for r in before]          # nothing superseded
    assert {(r["estimate_type"], r["boundary_basis"], r["is_current"]) for r in after} == {("modeled", "COD-AB v04", True)}
    version = current_version(db, ds)
    logged = db.execute("SELECT before, after, reason FROM meta.audit_log WHERE action='relabel' AND object_id=%s",
                        (str(version),)).fetchall()
    assert len(logged) == 1
    assert logged[0]["before"] == [{"period_start": "2024-01-01", "period_end": "2024-12-31",
                                    "estimate_type": "official_estimate", "confidence": "high", "boundary_basis": None,
                                    "values": 2, "obs_ids": [r["obs_id"] for r in before]}]
    assert (logged[0]["after"][0]["estimate_type"], logged[0]["after"][0]["boundary_basis"]) == ("modeled", "COD-AB v04")
    assert "2 unchanged value(s)" in logged[0]["reason"]
    asked = db.execute("""SELECT kind, severity, status, title, payload FROM meta.review_item
                          WHERE version_id=%s AND payload->>'check' = 'relabelled'""", (version,)).fetchall()
    assert [(r["kind"], r["severity"], r["status"], r["title"]) for r in asked] == [
        ("changed_dataset", "info", "open", f"2 unchanged value(s) of {ds} get corrected labels (kind of estimate, boundary)")]
    assert asked[0]["payload"]["changes"] == [{
        "values": 2, "estimate_type": {"before": "official_estimate", "after": "modeled"},
        "boundary_basis": {"before": None, "after": "COD-AB v04"}}]


def test_a_version_held_for_review_shows_corrected_labels_and_changes_nothing_while_it_waits(db, shaped):
    from naqsha.ingest import framework as fw
    publish, _ = shaped
    ds = publish("relabel_held")
    SHAPE.update(edition=2, start=date(2024, 3, 21))      # a new file: the same figures, the period starts in March

    held = fw.run_dataset(ds, "schedule")

    assert held["status"] == "pending_review"
    items = db.execute("""SELECT r.title, r.payload FROM meta.review_item r JOIN meta.dataset_version v USING (version_id)
                          WHERE r.dataset_id=%s AND v.status='pending_review'""", (ds,)).fetchall()
    assert [r["title"] for r in items] == [f"2 unchanged value(s) of {ds} get corrected labels (period dates)"]
    assert items[0]["payload"]["changes"] == [{"values": 2, "period_start": {"before": "2024-01-01", "after": "2024-03-21"}}]
    assert {r["ps"] for r in rows(db, ds)} == {"2024-01-01"}     # the published rows are untouched while it waits
    assert db.execute("SELECT count(*) n FROM meta.audit_log WHERE action='relabel' AND reason LIKE %s",
                      (f"%{ds}%",)).fetchone()["n"] == 0


def test_a_new_interval_around_the_same_value_is_a_new_row_and_the_old_interval_stays_in_history(db, shaped):
    publish, reload = shaped
    ds = publish("relabel_interval", low=30, high=50)
    before = rows(db, ds)

    res = reload(ds, low=35, high=45)

    assert res["status"] == "published" and res["stats"]["obs_superseded"] == 2
    assert "obs_relabelled" not in res["stats"] and "obs_reworded" not in res["stats"]
    by_id = {r["obs_id"]: r for r in rows(db, ds)}
    for old in before:
        kept = by_id[old["obs_id"]]
        assert not kept["is_current"] and (float(kept["value_low"]), float(kept["value_high"])) == (30, 50)
        new = by_id[kept["superseded_by"]]
        assert new["is_current"] and (float(new["value"]), float(new["value_low"]), float(new["value_high"])) == (40, 35, 45)


def test_a_breakdown_the_loader_no_longer_produces_is_asked_about_once_and_stays_current(db, shaped):
    """A breakdown gone from every period is asked about; a period that left a rolling window is not, and
    neither is a derived value (derive withdraws those itself). Nothing is retired without the reviewer."""
    publish, reload = shaped
    ds = publish("relabel_dropped", years=(2023, 2024), breakdowns=("total", "female"))
    derived = db.execute(
        """INSERT INTO stat.observation (indicator_id, entity_id, disagg, value, period_label, period_start, period_end,
             estimate_type, dataset_id, version_id, confidence, verification_status, is_current)
           VALUES ('test.count', 'AF01', 'share', 0.5, '2024', '2024-01-01', '2024-12-31', 'derived', %s, %s,
             'medium', 'verified', true) RETURNING obs_id""", (ds, current_version(db, ds))).fetchone()["obs_id"]
    female = sorted(r["obs_id"] for r in rows(db, ds) if r["disagg"] == "female")
    total_2023 = {r["obs_id"] for r in rows(db, ds) if (r["disagg"], r["period_label"]) == ("total", "2023")}
    assert len(female) == 4 and len(total_2023) == 2

    first = reload(ds, years=(2024,), breakdowns=("total",))     # 2023 leaves the window; 'female' is gone everywhere
    second = reload(ds)

    assert (first["status"], second["status"]) == ("published", "published")
    assert first["stats"]["obs_missing"] == 4
    asked = db.execute("SELECT payload FROM meta.review_item WHERE dataset_id=%s AND kind='missing_value'",
                       (ds,)).fetchall()
    assert len(asked) == 1                                       # once, not on every reload
    assert sorted(asked[0]["payload"]["obs_ids"]) == female
    current = {r["obs_id"] for r in rows(db, ds) if r["is_current"]}
    assert set(female) | total_2023 | {derived} <= current


def test_a_caveat_true_of_one_version_is_shown_only_while_that_version_is_published(db, dataset):
    from naqsha.ingest import framework as fw
    ds = dataset("caveat_while")
    first = new_version_row(db, ds)
    d = {"dataset_id": ds, "caveats": "The general caveat.",
         "caveats_while_version": {"versions": (first,), "text": "True of the first file only."}}
    assert fw._caveats(db, d) == "The general caveat."                  # nothing published yet
    db.execute("UPDATE meta.dataset SET current_version_id=%s WHERE dataset_id=%s", (first, ds))
    assert fw._caveats(db, d) == "True of the first file only. The general caveat."
    second = new_version_row(db, ds)
    db.execute("UPDATE meta.dataset SET current_version_id=%s WHERE dataset_id=%s", (second, ds))
    assert fw._caveats(db, d) == "The general caveat."
    assert fw._caveats(db, {"dataset_id": ds, "caveats": None}) is None


def new_version_row(db, ds: str) -> int:
    # Only current_version_id matters here; the version row keeps its default status.
    return db.execute("INSERT INTO meta.dataset_version (dataset_id, content_sha256) VALUES (%s, md5(random()::text) || "
                      "md5(random()::text)) RETURNING version_id", (ds,)).fetchone()["version_id"]
