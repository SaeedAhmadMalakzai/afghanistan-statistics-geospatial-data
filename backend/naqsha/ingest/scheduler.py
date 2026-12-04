"""Update engine: runs each dataset whose schedule is due, forever.

A dataset is due when its last *attempt* (any trigger, any outcome) is older than schedule_minutes; after
a failure the wait is at most RETRY_MINUTES, so a source that was down is retried within hours but never
every loop. Datasets without schedule_minutes
(one-off files such as DHS 2015) are never run here. One scheduler at a time: a Postgres advisory lock
guards the loop, so a second copy waits instead of fetching the same files twice.

Every run goes through run_dataset, which keeps history (new versions, never overwrites), holds changed
files for human review unless the dataset is set to auto-publish, and records the run in meta.ingestion_run.
Each tick also publishes versions a reviewer has approved, so an approval survives a restart of the API.
On start, OpenStreetMap data loaded under an earlier sensitive-site rule is loaded again (reapply.py).
"""
from __future__ import annotations

import logging
import signal
import time

from ..core.db import connect
from .framework import publish_approved, run_dataset

log = logging.getLogger("naqsha.scheduler")

LOCK_KEY = 0x4E51_5348  # "NQSH": arbitrary, fixed advisory-lock id for this loop
TICK_SECONDS = 60        # how often to look for due datasets
PAUSE_BETWEEN = 5        # seconds between two datasets, to stay polite to publishers
RETRY_MINUTES = 360      # a failed source is tried again after 6 hours (or its own schedule, if shorter)

DUE_SQL = """
SELECT d.dataset_id
FROM meta.dataset d
LEFT JOIN LATERAL (SELECT r.started_at AS at, r.status FROM meta.ingestion_run r
                   WHERE r.dataset_id = d.dataset_id ORDER BY r.started_at DESC LIMIT 1) last ON true
WHERE d.schedule_minutes IS NOT NULL
  AND coalesce(last.at, '-infinity'::timestamptz)
      + make_interval(mins => CASE WHEN last.status = 'failed' THEN least(d.schedule_minutes, %(retry)s)
                                   ELSE d.schedule_minutes END) <= now()
ORDER BY last.at NULLS FIRST, d.dataset_id
"""

_stop = False


def _on_signal(signum, _frame) -> None:
    global _stop
    _stop = True
    log.info("signal %s: finishing the current dataset, then stopping", signum)


def due_datasets() -> list[str]:
    with connect(autocommit=True) as conn:
        return [r["dataset_id"] for r in conn.execute(DUE_SQL, {"retry": RETRY_MINUTES}).fetchall()]


def run_once() -> dict:
    """Publish approved versions, then run every due dataset once. Rebuild derived statistics if anything
    was published."""
    published, results = 0, {}
    # A reviewer's approval is a version state. The API publishes it at once; this catches the case where
    # that process stopped (or the dataset was busy) between the decision and the load.
    for ds, status in publish_approved().items():
        results[ds] = status
        published += status == "published"
        log.info("%s: approved version %s", ds, status)
    for ds in due_datasets():
        if _stop:
            break
        try:
            res = run_dataset(ds, "schedule", refresh=True)
            results[ds] = res["status"]
            published += res["status"] == "published"
            log.info("%s: %s", ds, res["status"])
        except Exception as exc:  # the run row already records the error; keep the loop alive
            results[ds] = "failed"
            log.warning("%s failed: %s", ds, str(exc)[:300])
        time.sleep(PAUSE_BETWEEN)
    if published:
        from ..stats.derive import derive_all
        log.info("derived: %s", derive_all())
    return results


def run_forever() -> None:
    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)
    with connect(autocommit=True) as lock_conn:
        while not lock_conn.execute("SELECT pg_try_advisory_lock(%s) AS ok", (LOCK_KEY,)).fetchone()["ok"]:
            if _stop:
                return
            log.info("another scheduler holds the lock; waiting")
            time.sleep(TICK_SECONDS)
        log.info("scheduler started")
        try:
            # A restart is how a changed sensitive-site rule comes into force: stored data is judged again first.
            from .reapply import reapply
            reapply()
        except Exception:
            log.exception("the sensitive-site rule could not be applied again to stored data")
        while not _stop:
            try:
                run_once()
            except Exception:  # database restart or similar; try again next tick
                log.exception("scheduler tick failed")
            for _ in range(TICK_SECONDS):
                if _stop:
                    break
                time.sleep(1)
        log.info("scheduler stopped")
