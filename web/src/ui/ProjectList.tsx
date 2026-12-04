import { Fragment, useEffect, useState } from "react";
import { api, type Lang, type ProjectList as List, type ProjectPage, type ProjectRow } from "../api";
import { compact, dateShort, num } from "../format";
import { t } from "../i18n";

const PAGE = 20;
const MOST = 200;                 // the API gives no more than this in one answer; the search box narrows the rest
const WAIT_MS = 250;
/** The dates a record can carry, in the order they are shown. */
const DATES = ["approved_on", "start_planned", "start_actual", "end_planned", "end_actual", "closing_on"] as const;

const usd = (lang: Lang, v: number, short = false) => t(lang, "projUsd", { v: short ? compact(v, lang) : num(v, v % 1 ? 2 : 0, lang) });

/** The amount with what it is. A proposed amount is never shown as a bare number. */
function amount(lang: Lang, r: ProjectRow, short = false): string | null {
  if (r.amount_usd === null || !r.amount_basis) return null;
  return `${t(lang, `pa_${r.amount_basis}`)}: ${usd(lang, r.amount_usd, short)}`;
}

/** The first date the funder gives, as a year in the reader's digits: it is what the list is ordered by. */
function year(lang: Lang, r: ProjectRow): string | null {
  const y = Number((r.approved_on ?? r.start_actual ?? r.start_planned)?.slice(0, 4));
  return y ? new Intl.NumberFormat(lang === "en" ? "en" : "fa-AF", { useGrouping: false }).format(y) : null;
}

function Record({ lang, r }: { lang: Lang; r: ProjectRow }) {
  const y = year(lang, r), a = amount(lang, r, true);
  const page = r.url?.startsWith("https://") ? r.url : null;
  return (
    <details className="proj">
      <summary>
        <span className="proj-head">
          <span className="proj-title"><bdi>{r.title}</bdi></span>
          <span className={`proj-status ps-${r.status}`}>{t(lang, `ps_${r.status}`)}</span>
          {(y || a) && <span className="proj-sub">{y && <bdi>{y}</bdi>}{y && a ? (lang === "en" ? ", " : "، ") : ""}{a}</span>}
        </span>
      </summary>
      <dl className="proj-dl">
        <dt>{t(lang, "projInWords")}</dt><dd><bdi>{r.status_source}</bdi></dd>
        {DATES.filter((d) => r[d]).map((d) => <Fragment key={d}><dt>{t(lang, `pd_${d}`)}</dt><dd><bdi>{dateShort(r[d])}</bdi></dd></Fragment>)}
        {amount(lang, r) && <><dt>{t(lang, "projAmount")}</dt><dd>{amount(lang, r)}</dd></>}
        {r.disbursed_usd !== null && (
          <>
            <dt>{t(lang, "projDisbursed")}</dt>
            <dd>{r.disbursed_usd === 0 ? t(lang, "projNoDisbursed") : usd(lang, r.disbursed_usd)}
              {r.last_disbursed_on && <span className="muted"> {t(lang, "projLastPaid", { d: dateShort(r.last_disbursed_on) })}</span>}</dd>
          </>
        )}
        {r.instrument && <><dt>{t(lang, "projInstrument")}</dt><dd><bdi>{r.instrument}</bdi></dd></>}
        {r.sectors.length > 0 && <><dt>{t(lang, "projSectors")}</dt><dd><bdi>{r.sectors.join("; ")}</bdi></dd></>}
        {r.agency && <><dt>{t(lang, "projAgency")}</dt><dd><bdi>{r.agency}</bdi></dd></>}
        <dt>{t(lang, "projRef")}</dt><dd><bdi>{r.source_ref}</bdi></dd>
      </dl>
      {page && <p className="proj-link"><a href={page} target="_blank" rel="noopener noreferrer">{t(lang, "projPage")}</a></p>}
    </details>
  );
}

export function ProjectList({ lang, indicatorId }: { lang: Lang; indicatorId: string }) {
  const [list, setList] = useState<List | null>(null);
  const [status, setStatus] = useState("");
  const [typed, setTyped] = useState("");
  const [find, setFind] = useState("");
  const [shown, setShown] = useState(PAGE);
  const [page, setPage] = useState<ProjectPage | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    setList(null); setStatus(""); setTyped(""); setFind(""); setShown(PAGE); setPage(null); setErr(null);
    api.projects().then((r) => live && setList(r.lists.find((x) => x.indicator_id === indicatorId) ?? null))
      .catch((e) => live && setErr(String(e.message || e)));
    return () => { live = false; };
  }, [indicatorId]);

  useEffect(() => {
    const id = setTimeout(() => { setFind(typed.trim()); setShown(PAGE); }, WAIT_MS);
    return () => clearTimeout(id);
  }, [typed]);

  const datasetId = list?.dataset_id;
  useEffect(() => {
    if (!datasetId) return;
    let live = true;
    setErr(null);
    api.projectRows(datasetId, { status, q: find, limit: shown })
      .then((r) => live && setPage(r)).catch((e) => live && setErr(String(e.message || e)));
    return () => { live = false; };
  }, [datasetId, status, find, shown]);

  if (!list) return err ? <p className="error" role="alert">{err}</p> : null;
  const rows = page?.rows ?? [];
  const more = page ? Math.min(PAGE, MOST - rows.length, page.total_rows - rows.length) : 0;

  return (
    <section className="sect projects" aria-label={t(lang, "projRecords")}>
      <h3 className="h3">{t(lang, "projRecords")}</h3>
      <p className="note">{t(lang, "projNote")}</p>
      <label className="select">
        <span className="sr-only">{t(lang, "projStatus")}</span>
        <select value={status} onChange={(e) => { setStatus(e.target.value); setShown(PAGE); }}>
          <option value="">{t(lang, "projAll", { n: num(list.records, 0, lang) })}</option>
          {list.statuses.map((s) => <option key={s.status} value={s.status}>{t(lang, `ps_${s.status}`)} ({num(s.records, 0, lang)})</option>)}
        </select>
      </label>
      <input className="input" type="search" value={typed} onChange={(e) => setTyped(e.target.value)} maxLength={60}
        placeholder={t(lang, "projFind")} aria-label={t(lang, "projFind")} />
      {err && <p className="error" role="alert">{err}</p>}
      {page && (
        <>
          <p className="note" role="status">{page.total_rows ? t(lang, "projCount", { n: num(page.total_rows, 0, lang) }) : t(lang, "projNone")}</p>
          <div className="proj-rows">{rows.map((r) => <Record key={r.source_ref} lang={lang} r={r} />)}</div>
          {more > 0 && <button type="button" className="btn" onClick={() => setShown(shown + more)}>{t(lang, "tradeMore", { n: num(more, 0, lang) })}</button>}
          {more <= 0 && rows.length < page.total_rows && <p className="note">{t(lang, "tradeNarrow", { n: num(rows.length, 0, lang) })}</p>}
        </>
      )}
    </section>
  );
}
