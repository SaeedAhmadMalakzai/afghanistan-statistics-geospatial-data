"""Admin: sign-in, review queue (approve / reject held versions and findings), runs and audit log."""
from __future__ import annotations

import json
import logging
import threading
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from . import db
from .security import COOKIE, SESSION_SECONDS, make_session, require_admin, revoke_session, verify_password

router = APIRouter(prefix="/api/admin")
log = logging.getLogger(__name__)


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(min_length=1, max_length=200)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approved", "rejected", "acknowledged"]
    note: str = Field(min_length=3, max_length=2000)


def _iso(r: dict) -> dict:
    return {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in r.items()}


def _audit(c, actor: str, action: str, otype: str, oid: str, before=None, after=None, reason: str | None = None) -> None:
    c.execute("INSERT INTO meta.audit_log (actor, action, object_type, object_id, before, after, reason) "
              "VALUES (%s,%s,%s,%s,%s,%s,%s)",
              (actor, action, otype, oid, json.dumps(before, default=str) if before is not None else None,
               json.dumps(after, default=str) if after is not None else None, reason))


@router.post("/login")
def login(body: Login, response: Response) -> dict:
    if not verify_password(body.password):
        raise HTTPException(401, "Wrong password")
    response.set_cookie(COOKIE, make_session(), max_age=SESSION_SECONDS, httponly=True, samesite="strict",
                        secure=False, path="/")
    with db.conn() as c:
        _audit(c, "admin", "login", "session", "admin")
    return {"ok": True}


@router.post("/logout")
def logout(request: Request, response: Response, actor: str = Depends(require_admin)) -> dict:
    # End the session on the server, not only in this browser: a copied cookie stops working too.
    revoke_session(request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path="/")
    with db.conn() as c:
        _audit(c, actor, "logout", "session", actor)
    return {"ok": True}


@router.get("/me")
def me(request: Request) -> dict:
    from .security import read_session
    return {"actor": read_session(request.cookies.get(COOKIE))}


@router.get("/reviews")
def reviews(status: str = "open", actor: str = Depends(require_admin)) -> list[dict]:
    if status not in ("open", "approved", "rejected", "acknowledged", "all"):
        raise HTTPException(400)
    rs = db.rows("""SELECT r.*, v.status version_status, d.title dataset_title FROM meta.review_item r
                    LEFT JOIN meta.dataset_version v ON v.version_id = r.version_id
                    LEFT JOIN meta.dataset d ON d.dataset_id = r.dataset_id
                    WHERE (%s = 'all' OR r.status = %s) ORDER BY r.created_at DESC LIMIT 300""", (status, status))
    for r in rs:
        # The ids of the values in question can run to thousands; the screen shows the count and a sample.
        r["payload"] = {k: v for k, v in (r["payload"] or {}).items() if k != "obs_ids"}
    return [_iso(r) for r in rs]


def _after_decision(publish: bool, rederive: bool) -> None:
    """Work that follows a committed decision. The decision itself is already durable: an approved version
    has status 'approved', and the scheduler publishes it if this thread never gets to."""
    from ..ingest.framework import publish_approved
    from ..stats.derive import derive_all

    def work():
        try:
            done = publish_approved() if publish else {}
            if rederive or "published" in done.values():
                derive_all()
        except Exception:  # each run records its own failure in meta.ingestion_run
            log.exception("work after a review decision failed")
    threading.Thread(target=work, daemon=True).start()


@router.post("/reviews/{review_id}")
def decide(review_id: int, body: Decision, actor: str = Depends(require_admin)) -> dict:
    """Decide one finding.

    On a version that is held for review, a decision is about the version: rejecting any finding rejects
    the version (and closes its other findings); accepting the last open finding approves the version,
    which then publishes exactly the reviewed file. On published data, approving a missing-value finding
    withdraws those values; every other decision only records the reviewer's answer."""
    from ..ingest.framework import withdraw_observations, withdrawal_reason

    publishing, remaining, withdrawn = False, 0, None
    with db.conn() as c:
        with c.transaction():
            r = c.execute("SELECT version_id FROM meta.review_item WHERE review_id=%s", (review_id,)).fetchone()
            if not r:
                raise HTTPException(404)
            version = None
            if r["version_id"]:
                # Lock order, here and in the publishing run: the version first, then its findings, then
                # values. Two decisions on one version, or a decision and a publish, then wait for each
                # other instead of deadlocking. (A finding never moves to another version.)
                version = c.execute("SELECT status FROM meta.dataset_version WHERE version_id=%s FOR UPDATE",
                                    (r["version_id"],)).fetchone()
            r = c.execute("SELECT * FROM meta.review_item WHERE review_id=%s FOR UPDATE", (review_id,)).fetchone()
            if r["status"] != "open":
                raise HTTPException(409, "Already decided")
            held = bool(version and version["status"] == "pending_review")
            c.execute("UPDATE meta.review_item SET status=%s, decided_at=now(), decided_by=%s, decision_note=%s "
                      "WHERE review_id=%s", (body.decision, actor, body.note, review_id))
            after: dict = {"status": body.decision}
            if held and body.decision == "rejected":
                c.execute("UPDATE meta.dataset_version SET status='rejected' WHERE version_id=%s", (r["version_id"],))
                closed = c.execute(
                    "UPDATE meta.review_item SET status='rejected', decided_at=now(), decided_by=%s, decision_note=%s "
                    "WHERE version_id=%s AND status='open'",
                    (actor, f"version rejected in review {review_id}", r["version_id"])).rowcount
                after.update(version="rejected", other_findings_closed=closed)
            elif held:
                remaining = c.execute("SELECT count(*) AS n FROM meta.review_item WHERE version_id=%s AND status='open'",
                                      (r["version_id"],)).fetchone()["n"]
                if remaining == 0:
                    c.execute("UPDATE meta.dataset_version SET status='approved' WHERE version_id=%s", (r["version_id"],))
                    publishing = True
                    after.update(version="approved")
            elif r["kind"] == "missing_value" and body.decision == "approved":
                # The reviewer's note stays in the review record and the audit log; the reason on the value
                # is public. A value a load has confirmed since the question was asked is left alone.
                withdrawn = withdraw_observations(c, list((r["payload"] or {}).get("obs_ids", [])), r["dataset_id"],
                                                  withdrawal_reason(r["payload"], review_id),
                                                  asked_at=r["created_at"])
                after.update(withdrawn=withdrawn)
            _audit(c, actor, f"review_{body.decision}", "review_item", str(review_id), before=_iso(r), after=after,
                   reason=body.note)
    if publishing or withdrawn:
        _after_decision(publishing, bool(withdrawn))
    return {"ok": True, "publishing": publishing, "remaining": remaining, "withdrawn": withdrawn}


@router.post("/ingest/{dataset_id}")
def ingest(dataset_id: str, actor: str = Depends(require_admin)) -> dict:
    if not db.one("SELECT 1 FROM meta.dataset WHERE dataset_id=%s", (dataset_id,)):
        raise HTTPException(404)
    from ..ingest.framework import run_dataset

    def work():
        try:
            run_dataset(dataset_id, "admin", refresh=True, actor=actor)
        except Exception:
            log.exception("manual ingest failed for %s", dataset_id)
    threading.Thread(target=work, daemon=True).start()
    with db.conn() as c:
        _audit(c, actor, "ingest_requested", "dataset", dataset_id)
    return {"ok": True, "started": dataset_id}


@router.get("/runs")
def runs(actor: str = Depends(require_admin)) -> list[dict]:
    return [_iso(r) for r in db.rows("SELECT run_id, dataset_id, trigger, status, started_at, finished_at, version_id, "
                                     "stats, left(error, 400) error FROM meta.ingestion_run ORDER BY run_id DESC LIMIT 150")]


@router.get("/audit")
def audit(actor: str = Depends(require_admin)) -> list[dict]:
    return [_iso(r) for r in db.rows("SELECT * FROM meta.audit_log ORDER BY audit_id DESC LIMIT 200")]


@router.get("/history")
def history(actor: str = Depends(require_admin)) -> list[dict]:
    """Rows that a load changed or removed in tables without their own versioning (latest 200).
    The stored row is summarised here; its geometry stays in meta.row_history."""
    rs = db.rows("""SELECT h.history_id, h.changed_at, h.table_name, h.row_key, h.op, h.dataset_id, h.version_id,
                           h.replaced_by_version_id,
                           left((h.old_row - 'geom' - 'names' - 'attrs')::text, 300) AS was
                    FROM meta.row_history h ORDER BY h.history_id DESC LIMIT 200""")
    return [_iso(r) for r in rs]
