import { useCallback, useEffect, useRef, useState } from "react";
import { admin, api, ApiError, type Lang, type Row } from "../api";
import { dateShort } from "../format";
import { t } from "../i18n";
import { segKeys } from "../ui/segKeys";

type Tab = "reviews" | "runs" | "audit" | "changes" | "ingest";
const STATUSES = ["open", "acknowledged", "approved", "rejected", "all"];
const s = (v: unknown) => (v === null || v === undefined ? "" : typeof v === "object" ? JSON.stringify(v) : String(v));

/** Admin console. The API enforces the session on every call; this page only reflects it. */
export function Admin({ lang, onBack }: { lang: Lang; onBack: () => void }) {
  const [actor, setActor] = useState<string | null | undefined>(undefined);
  const [tab, setTab] = useState<Tab>("reviews");
  useEffect(() => { admin.me().then((r) => setActor(r.actor)).catch(() => setActor(null)); }, []);

  return (
    <main className="page admin" id="main" tabIndex={-1}>
      <div className="page-inner">
        <button type="button" className="crumb" onClick={onBack}>{t(lang, "backToMap")}</button>
        <h1 className="page-title" tabIndex={-1}>Review and ingestion</h1>
        {actor === undefined && <div className="skeleton" style={{ height: 80 }} />}
        {actor === null && <Login onDone={(a) => setActor(a)} />}
        {actor && (
          <>
            <div className="row between">
              <div className="seg" role="tablist" onKeyDown={segKeys} aria-label="Admin sections">
                {(["reviews", "runs", "audit", "changes", "ingest"] as Tab[]).map((k) => (
                  <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{k[0].toUpperCase() + k.slice(1)}</button>
                ))}
              </div>
              <span className="muted small">Signed in as {actor},{" "}
                <button type="button" className="link-btn" onClick={() => admin.logout().finally(() => setActor(null))}>Sign out</button>
              </span>
            </div>
            {tab === "reviews" && <Reviews />}
            {tab === "runs" && <Table load={admin.runs} cols={["run_id", "dataset_id", "trigger", "status", "started_at", "finished_at", "version_id", "error"]} />}
            {tab === "audit" && <Table load={admin.audit} cols={["audit_id", "at", "actor", "action", "object_type", "object_id", "reason"]} />}
            {tab === "changes" && (
              <>
                <p className="muted">Rows a load changed or removed in boundaries, names, places, events, partners and prices. The earlier row is kept in full; statistics keep their own history on each place.</p>
                <Table load={admin.history} cols={["history_id", "changed_at", "table_name", "row_key", "op", "dataset_id", "version_id", "replaced_by_version_id", "was"]} />
              </>
            )}
            {tab === "ingest" && <Ingest />}
          </>
        )}
      </div>
    </main>
  );
}

function Login({ onDone }: { onDone: (actor: string) => void }) {
  const [pw, setPw] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <form className="login" onSubmit={async (e) => {
      e.preventDefault();
      setBusy(true); setErr(null);
      try {
        await admin.login(pw);
        const me = await admin.me();
        setPw("");
        onDone(me.actor || "admin");
      } catch (x) {
        setErr(x instanceof ApiError && x.status === 429 ? "Too many attempts. Wait a few minutes." : "That password did not work.");
      } finally { setBusy(false); }
    }}>
      <label htmlFor="pw">Admin password</label>
      <input id="pw" className="input" type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)}
        aria-describedby={err ? "pw-err" : undefined} aria-invalid={!!err} required />
      {err && <p id="pw-err" className="error" role="alert">{err}</p>}
      <button type="submit" className="btn primary" disabled={busy || !pw}>Sign in</button>
    </form>
  );
}

function Reviews() {
  const [status, setStatus] = useState("open");
  const [rows, setRows] = useState<Row[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const load = useCallback(() => { setRows(null); admin.reviews(status).then(setRows).catch((e) => setErr(String(e.message || e))); }, [status]);
  useEffect(load, [load]);
  // A decided finding leaves the list, and the button that had the focus goes with it. The outcome line
  // takes the focus instead, so a keyboard or screen-reader user stays where the work is.
  const [decided, setDecided] = useState(0);
  const outcome = useRef<HTMLParagraphElement>(null);
  useEffect(() => { if (decided) outcome.current?.focus(); }, [decided]);
  const done = (m: string) => { setMsg(m); setDecided((n) => n + 1); load(); };
  return (
    <section className="sect">
      <div className="seg small" role="radiogroup" onKeyDown={segKeys} aria-label="Review status">
        {STATUSES.map((k) => <button key={k} type="button" role="radio" aria-checked={status === k} onClick={() => setStatus(k)}>{k}</button>)}
      </div>
      {err && <p className="error" role="alert">{err}</p>}
      {msg && <p className="note" role="status" tabIndex={-1} ref={outcome}>{msg}</p>}
      {!rows && !err && <div className="skeleton" style={{ height: 120 }} />}
      {rows && rows.length === 0 && <p className="muted">Nothing here.</p>}
      <ol className="reviews">
        {rows?.map((r) => <ReviewItem key={s(r.review_id)} r={r} onDone={done} />)}
      </ol>
    </section>
  );
}

interface MissingPayload { count?: number; sample?: { indicator_id: string; entity_id: string; disagg: string; period: string; value: number }[] }

/** What a decision means depends on the finding: a held version publishes only when every finding on it is
 *  accepted, and a missing-value finding asks whether to withdraw values the source no longer has. */
function ReviewItem({ r, onDone }: { r: Row; onDone: (msg: string) => void }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const noteBox = useRef<HTMLInputElement>(null);
  const id = Number(r.review_id);
  const held = r.version_status === "pending_review";
  const missing = r.kind === "missing_value";
  const decide = async (d: "approved" | "rejected" | "acknowledged") => {
    setBusy(true); setErr(null);
    try {
      const res = await admin.decide(id, d, note.trim());
      onDone(res.publishing ? "Accepted. The reviewed file is being published; see Runs."
        : res.withdrawn ? (res.withdrawn === 1 ? "Withdrew 1 value. It stays in the history of its place." : `Withdrew ${res.withdrawn} values. They stay in the history of each place.`)
        : res.remaining ? `Recorded. ${res.remaining} more finding${res.remaining === 1 ? "" : "s"} on this version need${res.remaining === 1 ? "s" : ""} a decision before it publishes.`
        : d === "rejected" && held ? "Rejected. Nothing from this version is published." : `Recorded: finding ${id} ${d}.`);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
      noteBox.current?.focus();        // the pressed button was switched off while the request ran
    } finally { setBusy(false); }
  };
  const off = busy || note.trim().length < 3;
  return (
    <li className="review">
      <div className="row gap wrap baseline">
        <span className={`sev ${s(r.severity)}`}>{s(r.kind).replace(/_/g, " ")}</span>
        <b>{s(r.title)}</b>
        <span className="muted small">#{id}, {s(r.dataset_title || r.dataset_id)}, {dateShort(s(r.created_at))}{r.version_status ? `, version ${s(r.version_status).replace(/_/g, " ")}` : ""}</span>
      </div>
      {missing ? <Missing p={(r.payload ?? {}) as MissingPayload} /> : <pre className="payload">{JSON.stringify(r.payload, null, 1)}</pre>}
      {r.status === "open" ? (
        <>
          {held && <p className="muted small">This version is held: nothing from it is public. It publishes when every finding on it is {missing ? "settled (withdraw or keep both settle this one)" : "accepted"}. Rejecting one rejects the whole version.</p>}
          <div className="decide">
            <label className="sr-only" htmlFor={`n${id}`}>Decision note</label>
            <input id={`n${id}`} ref={noteBox} className="input" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Why (required, kept in the audit log)" maxLength={2000} />
            {missing ? (
              <>
                <button type="button" className="btn primary" disabled={off} onClick={() => decide("approved")}>Withdraw values</button>
                <button type="button" className="btn" disabled={off} onClick={() => decide("acknowledged")}>Keep values</button>
              </>
            ) : held ? (
              <button type="button" className="btn primary" disabled={off} onClick={() => decide("approved")}>Accept</button>
            ) : (
              <>
                <button type="button" className="btn primary" disabled={off} onClick={() => decide("approved")}>Approve</button>
                <button type="button" className="btn" disabled={off} onClick={() => decide("acknowledged")}>Acknowledge</button>
              </>
            )}
            {(held || !missing) && <button type="button" className="btn danger" disabled={off} onClick={() => decide("rejected")}>{held ? "Reject version" : "Reject"}</button>}
          </div>
        </>
      ) : (
        <p className="muted small">{s(r.status)} by {s(r.decided_by)}, {s(r.decision_note)}</p>
      )}
      {err && <p className="error" role="alert">{err}</p>}
    </li>
  );
}

function Missing({ p }: { p: MissingPayload }) {
  const sample = p.sample ?? [];
  const n = p.count ?? sample.length;
  return (
    <div className="payload">
      <p>{n === 1 ? "1 value that this dataset published before is" : `${n} values that this dataset published before are`} not in the new file, although the file still covers the same indicator and period. {n === 1 ? "It stays" : "They stay"} public until someone withdraws {n === 1 ? "it" : "them"}.</p>
      <table className="tbl">
        <thead><tr><th>indicator</th><th>place</th><th>breakdown</th><th>period</th><th>value</th></tr></thead>
        <tbody>{sample.map((x, i) => <tr key={i}><td>{x.indicator_id}</td><td>{x.entity_id}</td><td>{x.disagg}</td><td>{x.period}</td><td>{x.value}</td></tr>)}</tbody>
      </table>
      {(p.count ?? 0) > sample.length && <p className="muted small">First {sample.length} shown.</p>}
    </div>
  );
}

function Table({ load, cols }: { load: () => Promise<Row[]>; cols: string[] }) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { load().then(setRows).catch((e) => setErr(String(e.message || e))); }, [load]);
  if (err) return <p className="error" role="alert">{err}</p>;
  if (!rows) return <div className="skeleton" style={{ height: 160 }} />;
  return (
    <div className="tbl-wrap">
      <table className="tbl">
        <thead><tr>{cols.map((c) => <th key={c}>{c.replace(/_/g, " ")}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}>{cols.map((c) => <td key={c} className="small">{c.endsWith("_at") || c === "at" ? dateShort(s(r[c])) + " " + s(r[c]).slice(11, 16) : s(r[c])}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

function Ingest() {
  const [ds, setDs] = useState<Row[]>([]);
  const [msg, setMsg] = useState<string | null>(null);
  const [started, setStarted] = useState<Set<string>>(new Set());
  useEffect(() => { api.sources().then((r) => setDs(r.datasets)).catch(() => setDs([])); }, []);
  const run = (id: string) => {
    // One click per dataset: the server also refuses a second concurrent run, this just avoids asking.
    setStarted((s) => new Set(s).add(id));
    admin.ingest(id).then((r) => setMsg(`Started ${r.started}. See Runs.`))
      .catch((e) => { setMsg(String(e.message || e)); setStarted((s) => { const n = new Set(s); n.delete(id); return n; }); });
  };
  return (
    <section className="sect">
      <p className="muted">Runs one connector now. A changed file is staged for review unless the dataset is set to publish directly.</p>
      {msg && <p className="note" role="status">{msg}</p>}
      <table className="tbl">
        <thead><tr><th>dataset</th><th>last checked</th><th>last run</th><th /></tr></thead>
        <tbody>
          {ds.map((d) => (
            <tr key={s(d.dataset_id)}>
              <td><b>{s(d.dataset_id)}</b> <span className="muted small">{s(d.title)}</span></td>
              <td className="small">{dateShort(s(d.last_checked_at))}</td>
              <td className="small">{s(d.last_run)}</td>
              <td><button type="button" className="btn" disabled={started.has(s(d.dataset_id))} onClick={() => run(s(d.dataset_id))}>
                {started.has(s(d.dataset_id)) ? "Started" : "Run now"}</button></td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
