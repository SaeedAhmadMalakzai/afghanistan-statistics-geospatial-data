"""The publication gate end to end, in a scratch database (see conftest.py).

A fixture source publishes small files; each test changes what it serves and follows the file through
fetch, hold, the reviewer's decision in the admin API, and publication.
"""
from __future__ import annotations

import time

import pytest
from conftest import serve

NOTE = "checked against the printed yearbook"


@pytest.fixture(autouse=True)
def _scratch(scratch):
    """Every test in this module runs against the scratch database."""


def run(dataset_id: str, trigger: str = "schedule", **kw) -> str:
    from naqsha.ingest.framework import run_dataset
    return run_dataset(dataset_id, trigger, refresh=True, **kw)["status"]


def publish_like_the_scheduler() -> dict[str, str]:
    from naqsha.ingest.framework import publish_approved
    return publish_approved()


def public_values(db, dataset_id: str) -> dict[tuple[str, str], float]:
    return {(r["entity_id"], r["period_label"]): float(r["value"]) for r in db.execute(
        "SELECT entity_id, period_label, value FROM stat.observation WHERE dataset_id=%s AND is_current", (dataset_id,))}


def findings(db, dataset_id: str, status: str = "open") -> list[dict]:
    return db.execute("SELECT r.*, v.status AS version_status FROM meta.review_item r "
                      "JOIN meta.dataset_version v USING (version_id) WHERE r.dataset_id=%s AND r.status=%s "
                      "ORDER BY r.review_id", (dataset_id, status)).fetchall()


def version(db, version_id: int) -> dict:
    return db.execute("SELECT status, notes FROM meta.dataset_version WHERE version_id=%s", (version_id,)).fetchone()


def decide(reviewer, item: dict, decision: str) -> dict:
    r = reviewer.post(f"/api/admin/reviews/{item['review_id']}", json={"decision": decision, "note": NOTE})
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ the gate

def test_first_load_publishes_and_a_changed_file_waits_for_review(db, dataset):
    ds = dataset("hold")
    serve(ds, ("AF01", 2025, 100), ("AF02", 2025, 200))
    assert run(ds, "cli") == "published"

    serve(ds, ("AF01", 2025, 110), ("AF02", 2025, 200))
    assert run(ds) == "pending_review"

    assert public_values(db, ds) == {("AF01", "2025"): 100, ("AF02", "2025"): 200}
    assert [f["kind"] for f in findings(db, ds)] == ["changed_dataset"]
    # The same file fetched again is the same question, not a second one.
    assert run(ds) == "no_change"
    assert len(findings(db, ds)) == 1


def test_approval_publishes_the_reviewed_file_not_what_the_source_serves_now(db, dataset, reviewer, no_background):
    # Arrange: version 2 is held; then the source moves on and the working copy is overwritten by version 3.
    ds = dataset("reviewed")
    serve(ds, ("AF01", 2025, 100))
    assert run(ds, "cli") == "published"
    serve(ds, ("AF01", 2025, 110))
    assert run(ds) == "pending_review"
    second = findings(db, ds)[0]
    serve(ds, ("AF01", 2025, 999))
    assert run(ds) == "pending_review"
    third = findings(db, ds)[1]

    # Act: the reviewer accepts version 2; the load happens later, in another worker.
    res = decide(reviewer, second, "approved")
    assert res["publishing"] is True and no_background == [(True, False)]
    assert version(db, second["version_id"])["status"] == "approved"
    assert public_values(db, ds) == {("AF01", "2025"): 100}          # a decision alone publishes nothing
    assert publish_like_the_scheduler() == {ds: "published"}

    # Assert: exactly the reviewed figure is public, and the newer file still waits for its own review.
    assert public_values(db, ds) == {("AF01", "2025"): 110}
    assert version(db, third["version_id"])["status"] == "pending_review"
    assert [f["review_id"] for f in findings(db, ds)] == [third["review_id"]]
    assert publish_like_the_scheduler() == {}                        # nothing left to publish

    # Accepting the newer one afterwards replaces 110 and keeps the whole chain.
    decide(reviewer, third, "approved")
    assert publish_like_the_scheduler() == {ds: "published"}
    chain = db.execute("SELECT value::int AS value, is_current, superseded_by IS NOT NULL AS replaced "
                       "FROM stat.observation WHERE dataset_id=%s ORDER BY obs_id", (ds,)).fetchall()
    assert [(c["value"], c["is_current"], c["replaced"]) for c in chain] == [
        (100, False, True), (110, False, True), (999, True, False)]
    assert version(db, second["version_id"])["status"] == "superseded"


def test_publishing_a_newer_version_closes_older_ones_still_waiting(db, dataset, reviewer, no_background):
    ds = dataset("outdated")
    serve(ds, ("AF01", 2025, 100))
    run(ds, "cli")
    serve(ds, ("AF01", 2025, 110))
    run(ds)
    serve(ds, ("AF01", 2025, 120))
    run(ds)
    older, newer = findings(db, ds)

    decide(reviewer, newer, "approved")
    assert publish_like_the_scheduler() == {ds: "published"}

    assert public_values(db, ds) == {("AF01", "2025"): 120}
    assert version(db, older["version_id"])["status"] == "superseded"
    closed = findings(db, ds, "acknowledged")
    assert [(c["review_id"], c["decided_by"]) for c in closed] == [(older["review_id"], "pipeline")]
    assert findings(db, ds) == []


def test_rejecting_closes_the_version_and_the_same_file_is_not_filed_again(db, dataset, reviewer, no_background):
    ds = dataset("rejected")
    serve(ds, ("AF01", 2025, 100))
    run(ds, "cli")
    serve(ds, ("AF01", 2025, 5))
    run(ds)
    item = findings(db, ds)[0]

    res = decide(reviewer, item, "rejected")

    assert res["publishing"] is False and no_background == []
    assert version(db, item["version_id"])["status"] == "rejected"
    assert run(ds) == "no_change"                                     # the source still serves the rejected file
    assert findings(db, ds) == []
    assert public_values(db, ds) == {("AF01", "2025"): 100}
    assert reviewer.post(f"/api/admin/reviews/{item['review_id']}",
                         json={"decision": "approved", "note": NOTE}).status_code == 409


def test_a_version_publishes_only_when_every_finding_is_accepted(db, dataset, reviewer, no_background):
    # A held version with two findings: a second one is filed by hand, as a loader check would.
    ds = dataset("twofindings")
    serve(ds, ("AF01", 2025, 100))
    run(ds, "cli")
    serve(ds, ("AF01", 2025, 110))
    run(ds)
    first = findings(db, ds)[0]
    db.execute("INSERT INTO meta.review_item (dataset_id, version_id, kind, severity, title) "
               "VALUES (%s,%s,'anomaly','warning','fixture anomaly')", (ds, first["version_id"]))
    second = findings(db, ds)[1]

    res = decide(reviewer, first, "approved")
    assert (res["publishing"], res["remaining"]) == (False, 1)
    assert version(db, first["version_id"])["status"] == "pending_review"

    res = decide(reviewer, second, "approved")
    assert (res["publishing"], res["remaining"]) == (True, 0)
    assert publish_like_the_scheduler() == {ds: "published"}
    assert public_values(db, ds) == {("AF01", "2025"): 110}


def test_the_api_publishes_an_accepted_version_in_the_background(db, dataset, reviewer):
    ds = dataset("background")
    serve(ds, ("AF01", 2025, 100))
    run(ds, "cli")
    serve(ds, ("AF01", 2025, 110))
    run(ds)

    assert decide(reviewer, findings(db, ds)[0], "approved")["publishing"] is True

    deadline = time.monotonic() + 20
    while public_values(db, ds) != {("AF01", "2025"): 110} and time.monotonic() < deadline:
        time.sleep(0.1)
    assert public_values(db, ds) == {("AF01", "2025"): 110}


def test_the_scheduler_publishes_an_approval_the_api_never_got_to(db, dataset, reviewer, no_background, monkeypatch):
    from naqsha.ingest import scheduler
    monkeypatch.setattr(scheduler, "due_datasets", lambda: [])        # no network: only the approved version runs
    ds = dataset("restart")
    serve(ds, ("AF01", 2025, 100))
    run(ds, "cli")
    serve(ds, ("AF01", 2025, 110))
    run(ds)
    decide(reviewer, findings(db, ds)[0], "approved")

    assert scheduler.run_once() == {ds: "published"}

    assert public_values(db, ds) == {("AF01", "2025"): 110}
    audit = db.execute("SELECT actor, reason FROM meta.audit_log WHERE action='publish' ORDER BY audit_id DESC LIMIT 1").fetchone()
    assert audit["actor"] == "admin" and "approved in review" in audit["reason"]


def test_an_approved_version_without_its_file_is_refused_when_the_source_changed(db, dataset, reviewer, no_background):
    # Arrange: a version from before files were archived (no working path recorded), then the source moves on.
    ds = dataset("noarchive")
    serve(ds, ("AF01", 2025, 100))
    run(ds, "cli")
    serve(ds, ("AF01", 2025, 110))
    run(ds)
    item = findings(db, ds)[0]
    db.execute("UPDATE meta.dataset_version SET work_paths=NULL WHERE version_id=%s", (item["version_id"],))
    serve(ds, ("AF01", 2025, 999))

    decide(reviewer, item, "approved")
    assert publish_like_the_scheduler() == {ds: "source_changed"}

    # Assert: nothing nobody reviewed is public; the approval is closed with the reason; the new file is held.
    assert public_values(db, ds) == {("AF01", "2025"): 100}
    closed = version(db, item["version_id"])
    assert closed["status"] == "failed" and "source changed since review" in closed["notes"]
    assert publish_like_the_scheduler() == {}
    assert run(ds) == "pending_review"
    assert [f["kind"] for f in findings(db, ds)] == ["changed_dataset"]


def test_an_approved_version_that_fails_to_load_is_closed_not_retried(db, dataset, reviewer, no_background, monkeypatch):
    from naqsha.ingest import framework as fw
    ds = dataset("loadfails")
    serve(ds, ("AF01", 2025, 100))
    run(ds, "cli")
    serve(ds, ("AF01", 2025, 110))
    run(ds)
    item = findings(db, ds)[0]
    decide(reviewer, item, "approved")

    def broken(ctx):
        raise ValueError("the file cannot be parsed")
    monkeypatch.setitem(fw.CONNECTORS, "test_fixture", broken)

    assert publish_like_the_scheduler() == {ds: "failed"}

    closed = version(db, item["version_id"])
    assert closed["status"] == "failed" and "cannot be parsed" in closed["notes"]
    assert publish_like_the_scheduler() == {}
    assert public_values(db, ds) == {("AF01", "2025"): 100}


def test_only_one_run_per_dataset_at_a_time(db, dataset):
    from naqsha.core import db as core_db
    ds = dataset("busy")
    serve(ds, ("AF01", 2025, 100))
    with core_db.connect(autocommit=True) as other:
        other.execute("SELECT pg_advisory_lock(hashtext(%s))", (f"naqsha:{ds}",))
        assert run(ds, "cli") == "busy"
    assert run(ds, "cli") == "published"


def test_a_run_left_running_by_a_dead_process_is_closed_by_the_next_run(db, dataset):
    ds = dataset("interrupted")
    serve(ds, ("AF01", 2025, 100))
    dead = db.execute("INSERT INTO meta.ingestion_run (dataset_id, trigger) VALUES (%s, 'schedule') RETURNING run_id",
                      (ds,)).fetchone()["run_id"]

    assert run(ds, "cli") == "published"

    left = db.execute("SELECT status, error, finished_at FROM meta.ingestion_run WHERE run_id=%s", (dead,)).fetchone()
    assert left["status"] == "failed" and left["error"].startswith("interrupted") and left["finished_at"]


# ------------------------------------------------- values the source dropped

def test_values_missing_from_a_new_file_are_withdrawn_only_when_a_reviewer_agrees(db, dataset, reviewer, no_background):
    ds = dataset("dropped")
    serve(ds, ("AF01", 2025, 100), ("AF02", 2025, 200))
    run(ds, "cli")
    serve(ds, ("AF01", 2025, 100))                                    # Kapisa is no longer in the file
    assert run(ds) == "pending_review"
    item, = findings(db, ds)
    assert item["kind"] == "missing_value" and item["payload"]["count"] == 1
    assert item["payload"]["sample"][0]["entity_id"] == "AF02"
    assert public_values(db, ds) == {("AF01", "2025"): 100, ("AF02", "2025"): 200}

    decide(reviewer, item, "approved")                                # "Withdraw values"
    assert publish_like_the_scheduler() == {ds: "published"}

    assert public_values(db, ds) == {("AF01", "2025"): 100}
    gone = db.execute("SELECT is_current, withdrawn_at, withdrawn_reason, superseded_by FROM stat.observation "
                      "WHERE dataset_id=%s AND entity_id='AF02'", (ds,)).fetchone()
    assert gone["is_current"] is False and gone["withdrawn_at"] and gone["superseded_by"] is None
    assert f"review {item['review_id']}" in gone["withdrawn_reason"]
    # The public history of the place says it was withdrawn; it does not vanish.
    hist = reviewer.get("/api/entity/AF02/series", params={"indicator": "test.count"}).json()["superseded"]
    assert [(h["value"], bool(h["withdrawn_at"])) for h in hist if h["dataset_id"] == ds] == [(200.0, True)]


def test_keeping_missing_values_leaves_them_public_and_is_not_asked_again(db, dataset, reviewer, no_background):
    ds = dataset("kept")
    serve(ds, ("AF01", 2025, 100), ("AF02", 2025, 200))
    run(ds, "cli")
    serve(ds, ("AF01", 2025, 100))
    run(ds)

    decide(reviewer, findings(db, ds)[0], "acknowledged")             # "Keep values"
    assert publish_like_the_scheduler() == {ds: "published"}
    assert public_values(db, ds) == {("AF01", "2025"): 100, ("AF02", "2025"): 200}

    serve(ds, ("AF01", 2025, 101))                                    # next file, Kapisa still absent
    assert run(ds) == "pending_review"
    assert [f["kind"] for f in findings(db, ds)] == ["changed_dataset"]


def test_a_period_that_rolls_out_of_the_file_is_not_a_missing_value(db, dataset, reviewer, no_background):
    ds = dataset("rolling")
    serve(ds, ("AF01", 2024, 90), ("AF01", 2025, 100))
    run(ds, "cli")
    serve(ds, ("AF01", 2025, 100), ("AF01", 2026, 110))               # the yearbook dropped its oldest year
    assert run(ds) == "pending_review"
    item, = findings(db, ds)
    assert item["kind"] == "changed_dataset"

    decide(reviewer, item, "approved")
    publish_like_the_scheduler()
    assert public_values(db, ds) == {("AF01", "2024"): 90, ("AF01", "2025"): 100, ("AF01", "2026"): 110}


def test_an_auto_published_dataset_asks_once_and_withdraws_on_agreement(db, dataset, reviewer, no_background):
    ds = dataset("autopub", auto_publish=True)
    serve(ds, ("AF01", 2025, 100), ("AF02", 2025, 200))
    assert run(ds) == "published"
    serve(ds, ("AF01", 2025, 100))
    assert run(ds) == "published"
    for value in (101, 102, 103):                                     # three more files, Kapisa still absent
        serve(ds, ("AF01", 2025, value))
        assert run(ds) == "published"

    # Published, the dropped value still public, and one question (not one per version).
    assert public_values(db, ds) == {("AF01", "2025"): 103, ("AF02", "2025"): 200}
    item, = findings(db, ds)
    assert item["kind"] == "missing_value"

    res = decide(reviewer, item, "approved")
    assert res["withdrawn"] == 1 and no_background == [(False, True)]
    assert public_values(db, ds) == {("AF01", "2025"): 103}


def test_a_question_closed_with_an_outdated_version_is_asked_again(db, dataset, reviewer, no_background):
    # Arrange: version 2 drops Kapisa and waits; version 3 has it back and is published instead, which
    # closes version 2 and its question without anyone deciding to keep or withdraw the value.
    ds = dataset("reasked")
    serve(ds, ("AF01", 2025, 100), ("AF02", 2025, 200))
    run(ds, "cli")
    serve(ds, ("AF01", 2025, 100))
    run(ds)
    serve(ds, ("AF01", 2025, 105), ("AF02", 2025, 200))
    run(ds)
    dropped, newer = findings(db, ds)
    assert (dropped["kind"], newer["kind"]) == ("missing_value", "changed_dataset")
    decide(reviewer, newer, "approved")
    assert publish_like_the_scheduler() == {ds: "published"}
    assert findings(db, ds) == []

    # Act: a later file drops Kapisa again.
    serve(ds, ("AF01", 2025, 105))
    assert run(ds) == "pending_review"

    # Assert: the reviewer is asked; the pipeline's housekeeping was nobody's decision.
    assert [f["kind"] for f in findings(db, ds)] == ["missing_value"]


def test_a_forced_cli_publish_leaves_the_missing_value_question_open(db, dataset, reviewer, no_background):
    ds = dataset("forced")
    serve(ds, ("AF01", 2025, 100), ("AF02", 2025, 200))
    run(ds, "cli")
    serve(ds, ("AF01", 2025, 105))
    assert run(ds) == "pending_review"

    assert run(ds, "cli", force_publish=True, actor="cli") == "published"

    # The operator published the file; that is not a decision to withdraw Kapisa's value.
    assert public_values(db, ds) == {("AF01", "2025"): 105, ("AF02", "2025"): 200}
    item, = findings(db, ds)
    assert item["kind"] == "missing_value" and item["version_status"] == "published"
    assert decide(reviewer, item, "approved")["withdrawn"] == 1


def test_a_forced_cli_publish_closes_the_notice_it_overrides(db, dataset):
    ds = dataset("forcednotice")
    serve(ds, ("AF01", 2025, 100))
    run(ds, "cli")
    serve(ds, ("AF01", 2025, 110))
    run(ds)

    assert run(ds, "cli", force_publish=True, actor="cli") == "published"

    assert findings(db, ds) == []
    closed, = findings(db, ds, "approved")
    assert closed["decided_by"] == "cli" and "published by cli" in closed["decision_note"]
    audit = db.execute("SELECT actor, reason FROM meta.audit_log WHERE action='publish' ORDER BY audit_id DESC LIMIT 1").fetchone()
    assert audit["actor"] == "cli" and "forced by the operator" in audit["reason"]


def test_a_question_about_a_value_that_is_back_in_the_source_is_closed(db, dataset, reviewer, no_background):
    # Arrange: two values drop out (one question), then one of them is in the next file again.
    ds = dataset("cameback", auto_publish=True)
    serve(ds, ("AF01", 2025, 100), ("AF02", 2025, 200), ("AF0101", 2025, 50))
    run(ds)
    serve(ds, ("AF01", 2025, 100))
    run(ds)
    old, = findings(db, ds)
    assert old["payload"]["count"] == 2

    # Act
    serve(ds, ("AF01", 2025, 100), ("AF02", 2025, 200))
    assert run(ds) == "published"

    # Assert: the old question can no longer withdraw Kapisa's value; only the district is asked about.
    closed = db.execute("SELECT status, decided_by, decision_note FROM meta.review_item WHERE review_id=%s",
                        (old["review_id"],)).fetchone()
    assert (closed["status"], closed["decided_by"]) == ("acknowledged", "pipeline")
    assert "in the source again" in closed["decision_note"]
    late = reviewer.post(f"/api/admin/reviews/{old['review_id']}", json={"decision": "approved", "note": NOTE})
    assert late.status_code == 409
    new, = findings(db, ds)
    assert [v["entity_id"] for v in new["payload"]["sample"]] == ["AF0101"]
    assert decide(reviewer, new, "approved")["withdrawn"] == 1
    assert public_values(db, ds) == {("AF01", "2025"): 100, ("AF02", "2025"): 200}


def test_withdrawing_leaves_a_value_that_a_load_confirmed_after_the_question(db, dataset, reviewer, no_background):
    # Arrange: as above, but the old question is still open when it is answered (the answer and the
    # load crossed). The value was confirmed by a load after the question was asked.
    ds = dataset("crossed", auto_publish=True)
    serve(ds, ("AF01", 2025, 100), ("AF02", 2025, 200))
    run(ds)
    serve(ds, ("AF01", 2025, 100))
    run(ds)
    old, = findings(db, ds)
    serve(ds, ("AF01", 2025, 100), ("AF02", 2025, 200))
    run(ds)
    db.execute("UPDATE meta.review_item SET status='open', decided_at=NULL, decided_by=NULL, decision_note=NULL "
               "WHERE review_id=%s", (old["review_id"],))

    assert decide(reviewer, old, "approved")["withdrawn"] == 0

    assert public_values(db, ds) == {("AF01", "2025"): 100, ("AF02", "2025"): 200}


def test_the_reviewers_note_stays_out_of_the_public_reason(db, dataset, reviewer, no_background):
    ds = dataset("privatenote", auto_publish=True)
    serve(ds, ("AF01", 2025, 100), ("AF02", 2025, 200))
    run(ds)
    serve(ds, ("AF01", 2025, 100))
    run(ds)
    item, = findings(db, ds)

    decide(reviewer, item, "approved")

    public = reviewer.get("/api/entity/AF02/series", params={"indicator": "test.count"}).text
    assert f"review {item['review_id']}" in public and NOTE not in public
    kept = db.execute("SELECT reason FROM meta.audit_log WHERE object_type='review_item' AND object_id=%s",
                      (str(item["review_id"]),)).fetchone()
    assert kept["reason"] == NOTE


def test_a_large_gap_is_listed_in_full_asked_once_and_withdrawn_in_full(db, dataset, reviewer, no_background):
    ds = dataset("biggap", auto_publish=True)
    years = range(1000, 6001)                                         # 5,001 periods
    kabul = [("AF01", y, 1) for y in years]
    serve(ds, *kabul, *[("AF02", y, 2) for y in years])
    run(ds)
    serve(ds, *kabul)                                                 # every Kapisa value is gone
    assert run(ds) == "published"
    serve(ds, *kabul[:-1], ("AF01", 6000, 3))                         # a later file, Kapisa still absent
    assert run(ds) == "published"

    item, = findings(db, ds)
    assert item["payload"]["count"] == len(item["payload"]["obs_ids"]) == 5001
    listed = next(r for r in reviewer.get("/api/admin/reviews").json() if r["review_id"] == item["review_id"])
    assert listed["payload"]["count"] == 5001 and "obs_ids" not in listed["payload"]   # the screen gets no id list
    assert decide(reviewer, item, "approved")["withdrawn"] == 5001
    assert len(public_values(db, ds)) == 5001


def test_a_derived_value_is_withdrawn_when_its_input_is(db, dataset, reviewer, no_background):
    from naqsha.core import db as core_db
    from naqsha.stats import derive
    ds = dataset("derivedfrom", auto_publish=True)
    db.execute("INSERT INTO stat.indicator (indicator_id, domain, name_en, unit, unit_type, is_derived) "
               "VALUES ('test.share', 'test', 'Fixture share', '%', 'percent', true) ON CONFLICT DO NOTHING")

    def derive_share(period: str) -> None:
        with core_db.connect() as conn:
            derive._ratio(conn, ds, "test.share", ("test.count", "total", period), ("test.count", "total", period),
                          100, "value / value x 100")
            conn.commit()

    def shares(current_only: bool = True) -> list[tuple[str, str]]:
        return [(r["entity_id"], r["period_label"]) for r in db.execute(
            "SELECT entity_id, period_label FROM stat.observation WHERE dataset_id=%s AND indicator_id='test.share' "
            "AND (is_current OR NOT %s) ORDER BY period_label, entity_id", (ds, current_only))]

    serve(ds, ("AF01", 2024, 90), ("AF02", 2024, 180), ("AF01", 2025, 100), ("AF02", 2025, 200))
    run(ds)
    derive_share("2024")
    derive_share("2025")
    assert shares() == [("AF01", "2024"), ("AF02", "2024"), ("AF01", "2025"), ("AF02", "2025")]

    # Act: the source drops Kapisa's 2025 value, a reviewer withdraws it, the statistics are derived again.
    serve(ds, ("AF01", 2024, 90), ("AF02", 2024, 180), ("AF01", 2025, 100))
    run(ds)
    decide(reviewer, findings(db, ds)[0], "approved")
    derive_share("2025")
    derive_share("2025")                                              # and once more: nothing further happens

    # Assert: the share computed from it is withdrawn too; the 2024 shares, outside this run's scope, stay.
    assert shares() == [("AF01", "2024"), ("AF02", "2024"), ("AF01", "2025")]
    assert len(shares(current_only=False)) == 4
    gone = db.execute("SELECT withdrawn_reason FROM stat.observation WHERE dataset_id=%s AND indicator_id='test.share' "
                      "AND entity_id='AF02' AND period_label='2025'", (ds,)).fetchone()
    assert gone["withdrawn_reason"] == derive.INPUT_GONE


# ------------------------------------------- an approval and what was reviewed

def test_an_approval_is_held_again_when_the_published_data_changed_after_the_review(db, dataset, reviewer,
                                                                                   no_background, monkeypatch):
    from naqsha.ingest import framework as fw
    monkeypatch.setattr(fw, "HIGH_IMPACT", {"test.count"})
    # Arrange: two files wait, both reviewed against the published 100. The first is a 30% rise, the
    # second a 1% rise.
    ds = dataset("baseline")
    serve(ds, ("AF01", 2025, 100))
    run(ds, "cli")
    serve(ds, ("AF01", 2025, 130))
    assert run(ds) == "pending_review"
    serve(ds, ("AF01", 2025, 101))
    assert run(ds) == "pending_review"
    rise, small = findings(db, ds)
    assert (rise["kind"], small["kind"]) == ("high_impact", "changed_dataset")
    decide(reviewer, rise, "approved")
    assert publish_like_the_scheduler() == {ds: "published"}

    # Act: the reviewer accepts the second file, which was shown as a 1% change.
    decide(reviewer, small, "approved")
    assert publish_like_the_scheduler() == {ds: "pending_review"}

    # Assert: against the 130 now public it is a 22% fall nobody was shown. It waits with that finding.
    assert public_values(db, ds) == {("AF01", "2025"): 130}
    fall, = findings(db, ds)
    assert (fall["kind"], fall["payload"]["previous"], fall["version_status"]) == ("high_impact", 130, "pending_review")
    decide(reviewer, fall, "approved")
    assert publish_like_the_scheduler() == {ds: "published"}
    assert public_values(db, ds) == {("AF01", "2025"): 101}


def test_an_approval_asks_first_about_values_it_would_leave_behind(db, dataset, reviewer, no_background):
    # Arrange: the second waiting file was reviewed before Kapisa's value existed in the public data.
    ds = dataset("baselinegap")
    serve(ds, ("AF01", 2025, 100))
    run(ds, "cli")
    serve(ds, ("AF01", 2025, 100), ("AF02", 2025, 200))
    run(ds)
    serve(ds, ("AF01", 2025, 101))
    run(ds)
    adds, newer = findings(db, ds)
    decide(reviewer, adds, "approved")
    assert publish_like_the_scheduler() == {ds: "published"}

    # Act
    decide(reviewer, newer, "approved")
    assert publish_like_the_scheduler() == {ds: "pending_review"}

    # Assert: the file has no Kapisa value; the reviewer is asked before it is published.
    question, = findings(db, ds)
    assert question["kind"] == "missing_value" and question["payload"]["sample"][0]["entity_id"] == "AF02"
    assert public_values(db, ds) == {("AF01", "2025"): 100, ("AF02", "2025"): 200}
    decide(reviewer, question, "acknowledged")                        # "Keep values"
    assert publish_like_the_scheduler() == {ds: "published"}
    assert public_values(db, ds) == {("AF01", "2025"): 101, ("AF02", "2025"): 200}


def test_an_approval_that_fails_before_the_load_is_closed_not_retried(db, dataset, reviewer, no_background, monkeypatch):
    from naqsha.ingest import framework as fw
    ds = dataset("unreadable")
    serve(ds, ("AF01", 2025, 100))
    run(ds, "cli")
    serve(ds, ("AF01", 2025, 110))
    run(ds)
    item, = findings(db, ds)
    decide(reviewer, item, "approved")

    def unreadable(conn, version_id):
        raise OSError("the archive cannot be read")
    monkeypatch.setattr(fw, "_restore_reviewed", unreadable)

    assert publish_like_the_scheduler() == {ds: "failed"}

    assert version(db, item["version_id"])["status"] == "failed"
    assert publish_like_the_scheduler() == {}                         # no worker picks it up again
    assert public_values(db, ds) == {("AF01", "2025"): 100}


def test_a_much_smaller_answer_waits_for_review_instead_of_retiring_most_of_a_layer(db, dataset, reviewer, no_background):
    from naqsha.ingest import framework as fw
    from naqsha.ingest.connectors.osm import load_infra
    served = {"n": 25}

    def fetch(ctx):
        offices = [{"type": "node", "id": 1000 + i, "lat": 34.5, "lon": 69.1,
                    "tags": {"amenity": "townhall", "name": f"Office {i}"}} for i in range(served["n"])]
        return [fw.snapshot_json({"elements": offices}, fw.RAW / "fixture" / "shrink" / "infra.json")]

    fw.connector("test_infra_feed", fetch)(load_infra)
    ds = dataset("shrink", auto_publish=True, connector="test_infra_feed")

    def mapped() -> int:
        return db.execute("SELECT count(*) AS n FROM geo.feature WHERE dataset_id=%s AND is_current", (ds,)).fetchone()["n"]

    assert run(ds) == "published" and mapped() == 25
    served["n"] = 20                                                  # a fifth fewer: plausible, loads as usual
    assert run(ds) == "published" and mapped() == 20

    served["n"] = 5                                                   # a cut-short answer
    assert run(ds) == "pending_review"

    assert mapped() == 20
    item, = findings(db, ds)
    assert (item["kind"], item["severity"]) == ("anomaly", "critical")
    assert (item["payload"]["previous"], item["payload"]["new"]) == (20, 5)
    decide(reviewer, item, "approved")                                # the reviewer can still accept it
    assert publish_like_the_scheduler() == {ds: "published"} and mapped() == 5


# ------------------------------------------------------------------ lock order

def _wait_for_one_blocked_session(db) -> int:
    deadline = time.time() + 5
    blocked = 0
    while time.time() < deadline and not blocked:
        time.sleep(0.02)
        blocked = db.execute("SELECT count(*) AS n FROM pg_stat_activity WHERE datname=current_database() "
                             "AND wait_event_type='Lock'").fetchone()["n"]
    return blocked


def test_a_decision_takes_the_version_before_the_finding(db, dataset, reviewer, no_background):
    """Versions are locked before findings, by decisions and by publishing runs alike, so two of them
    wait for each other instead of deadlocking."""
    import threading

    from naqsha.core import db as core_db
    ds = dataset("lockorder")
    serve(ds, ("AF01", 2025, 100))
    run(ds, "cli")
    serve(ds, ("AF01", 2025, 110))
    run(ds)
    item, = findings(db, ds)
    result: dict = {}

    with core_db.connect() as holder:
        holder.execute("SELECT 1 FROM meta.dataset_version WHERE version_id=%s FOR UPDATE", (item["version_id"],))
        worker = threading.Thread(target=lambda: result.update(decide(reviewer, item, "approved")))
        worker.start()
        assert _wait_for_one_blocked_session(db) == 1
        # The decision waits for the version and has not locked its finding yet.
        db.execute("SELECT 1 FROM meta.review_item WHERE review_id=%s FOR UPDATE NOWAIT", (item["review_id"],))
        holder.rollback()
    worker.join(10)

    assert result["publishing"] is True


def test_a_publishing_run_takes_the_versions_before_it_touches_findings(db, dataset):
    import threading

    from naqsha.core import db as core_db
    ds = dataset("runorder", auto_publish=True)
    serve(ds, ("AF01", 2025, 100), ("AF02", 2025, 200))
    run(ds)
    serve(ds, ("AF01", 2025, 100))
    run(ds)
    question, = findings(db, ds)
    serve(ds, ("AF01", 2025, 100), ("AF02", 2025, 200))               # the next load will close the question
    result: dict = {}

    with core_db.connect() as holder:
        holder.execute("SELECT 1 FROM meta.dataset_version WHERE version_id=%s FOR UPDATE", (question["version_id"],))
        worker = threading.Thread(target=lambda: result.update(status=run(ds)))
        worker.start()
        assert _wait_for_one_blocked_session(db) == 1
        db.execute("SELECT 1 FROM meta.review_item WHERE review_id=%s FOR UPDATE NOWAIT", (question["review_id"],))
        holder.rollback()
    worker.join(10)

    assert result == {"status": "published"} and findings(db, ds) == []


# ------------------------------------------------------------------ sessions

def test_sign_out_ends_the_session_on_the_server(scratch):
    from fastapi.testclient import TestClient

    from naqsha.api.app import app
    from naqsha.api.security import COOKIE, make_session
    token = make_session("reviewer")
    with TestClient(app) as c:
        c.cookies.set(COOKIE, token)
        assert c.get("/api/admin/reviews").status_code == 200

        assert c.post("/api/admin/logout", headers={"x-naqsha": "1"}).status_code == 200

        # A copy of the cookie taken before sign-out no longer works.
        c.cookies.set(COOKIE, token)
        assert c.get("/api/admin/reviews").status_code == 401
        assert c.get("/api/admin/me").json()["actor"] is None


def test_the_session_table_holds_a_hash_not_the_cookie_value(db):
    from naqsha.api.security import _session_id, make_session
    token = make_session("reviewer")
    sid = _session_id(token)
    stored = [r["sid_hash"] for r in db.execute("SELECT sid_hash FROM meta.admin_session")]
    assert sid and sid not in stored and all(len(h) == 64 for h in stored)


def test_signed_in_writes_need_the_csrf_header(scratch):
    # A valid session cookie alone is not enough for a write: the custom header (which a cross-site form
    # cannot send) is also required. The request is refused before any change is made.
    from fastapi.testclient import TestClient

    from naqsha.api.app import app
    from naqsha.api.security import COOKIE, make_session
    with TestClient(app) as c:
        c.cookies.set(COOKIE, make_session("test"))
        assert c.get("/api/admin/me").json()["actor"] == "test"
        assert c.post("/api/admin/reviews/1", json={"decision": "approved", "note": "test"}).status_code == 403
        assert c.post("/api/admin/ingest/usgs.quakes").status_code == 403


def test_forged_and_unknown_session_cookies_are_refused(scratch):
    from fastapi.testclient import TestClient

    from naqsha.api import security
    from naqsha.api.app import app
    token = security.make_session("test")
    body, sig = token.rsplit(".", 1)
    forged = body + "." + ("0" * len(sig))
    with TestClient(app) as c:
        c.cookies.set(security.COOKIE, forged)
        assert c.get("/api/admin/reviews").status_code == 401
        # A correctly signed cookie whose session the server does not know is refused too.
        import base64
        import json
        import time as _t
        unknown = base64.urlsafe_b64encode(json.dumps({"a": "admin", "e": int(_t.time()) + 600, "s": "x" * 43}).encode())
        c.cookies.set(security.COOKIE, unknown.decode() + "." + security._sign(unknown))
        assert c.get("/api/admin/reviews").status_code == 401


def test_a_cookie_that_is_not_ascii_is_refused_without_an_error(scratch):
    from fastapi.testclient import TestClient

    from naqsha.api import security
    from naqsha.api.app import app
    cookie = {"cookie": f"{security.COOKIE}=abc.d\u00e9f".encode("latin-1")}
    with TestClient(app) as c:
        who = c.get("/api/admin/me", headers=cookie)
        assert (who.status_code, who.json()) == (200, {"actor": None})
        assert c.get("/api/admin/reviews", headers=cookie).status_code == 401
