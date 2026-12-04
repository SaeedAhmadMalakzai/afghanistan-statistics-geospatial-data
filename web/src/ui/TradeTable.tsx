import { useEffect, useState } from "react";
import { api, type Lang, type TradeFlow, type TradePage, type TradeRow } from "../api";
import { num } from "../format";
import { t } from "../i18n";
import { Bars } from "./charts";

const PAGE = 20;
const MOST = 200;                 // the API gives no more than this in one answer; the search box narrows the rest
const WAIT_MS = 250;

type Place = "sector" | "commodity_group" | "partner" | "origin" | "post_in" | "post_out";
type Filters = Partial<Record<Place, string>>;
type Step = { kind: string; filters: Filters; title: string };

/** The tables a reader can start from, in the order they are offered. The others open by picking a row. */
const START = ["sector", "commodity", "partner", "origin", "post_pair", "post_in", "post_out", "origin_partner"];
/** Picking a row opens the rows under it: the first of these tables the flow has, filtered by the row's own fields. */
const UNDER: Record<string, { kinds: string[]; keep: Place[] }> = {
  sector: { kinds: ["group"], keep: ["sector"] },
  group: { kinds: ["commodity"], keep: ["sector", "commodity_group"] },
  partner: { kinds: ["partner_commodity", "origin_partner"], keep: ["partner"] },
  origin: { kinds: ["origin_partner"], keep: ["origin"] },
  origin_partner: { kinds: ["origin_partner_commodity"], keep: ["origin", "partner"] },
  post_in: { kinds: ["post_pair"], keep: ["post_in"] },
  post_out: { kinds: ["post_pair"], keep: ["post_out"] },
  post_pair: { kinds: ["post_pair_commodity"], keep: ["post_in", "post_out"] },
};

/** What a table is called. Re-exports name a producing country where transit names a country of origin. */
function viewName(lang: Lang, flow: string, kind: string): string {
  if (kind === "partner") return t(lang, flow === "reexport" || flow === "transit" ? "tv_destination" : "tv_country");
  if (kind === "origin") return t(lang, flow === "reexport" ? "tv_producer" : "tv_origin");
  if (kind === "origin_partner") return t(lang, flow === "reexport" ? "tv_producer_destination" : "tv_origin_destination");
  return t(lang, `tv_${kind}`);
}

/** The words of one row. A field the reader already picked is not repeated in the rows under it. */
function words(kind: string, r: TradeRow, picked: Filters): string {
  if (kind.endsWith("commodity")) return r.commodity ?? "";
  if (kind === "sector") return r.sector ?? "";
  if (kind === "group") return r.commodity_group ?? "";
  if (kind === "post_pair") return picked.post_in ? r.post_out ?? "" : picked.post_out ? r.post_in ?? "" : `${r.post_in} → ${r.post_out}`;
  if (kind === "origin_partner") return picked.origin ? r.partner ?? "" : picked.partner ? r.origin ?? "" : `${r.origin} → ${r.partner}`;
  return r[kind as Place] ?? "";
}

/** "Table 13" as the publisher numbers it, with the number in the reader's digits. */
function tableNo(table: string, lang: Lang): string {
  const n = /^Table (\d+)$/.exec(table);
  return n ? num(Number(n[1]), 0, lang) : table;
}

function below(lang: Lang, kind: string, r: TradeRow, byValue: boolean): string | undefined {
  if (!kind.endsWith("commodity")) return undefined;
  const parts = [r.hs_code ? `HS ${r.hs_code}` : "",
    byValue && r.quantity !== null && r.unit ? `${num(r.quantity, r.quantity % 1 ? 1 : 0, lang)} ${r.unit}` : ""];
  return parts.filter(Boolean).join(", ") || undefined;
}

export function TradeTable({ lang, indicatorId }: { lang: Lang; indicatorId: string }) {
  const [flow, setFlow] = useState<TradeFlow | null>(null);
  const [first, setFirst] = useState<string | null>(null);
  const [path, setPath] = useState<Step[]>([]);
  const [typed, setTyped] = useState("");
  const [find, setFind] = useState("");
  const [shown, setShown] = useState(PAGE);
  const [loaded, setLoaded] = useState<{ step: string; page: TradePage } | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    setFlow(null); setFirst(null); setPath([]); setTyped(""); setFind(""); setShown(PAGE); setLoaded(null); setErr(null);
    api.trade().then((r) => {
      const f = r.flows.find((x) => x.indicator_id === indicatorId) ?? null;
      if (!live || !f) return;
      setFlow(f);
      setFirst(START.find((k) => f.views.some((v) => v.kind === k)) ?? null);
    }).catch((e) => live && setErr(String(e.message || e)));
    return () => { live = false; };
  }, [indicatorId]);

  useEffect(() => {
    const id = setTimeout(() => { setFind(typed.trim()); setShown(PAGE); }, WAIT_MS);
    return () => clearTimeout(id);
  }, [typed]);

  const step: Step | null = path.at(-1) ?? (first ? { kind: first, filters: {}, title: "" } : null);
  const filterKey = JSON.stringify(step?.filters ?? {});
  const stepKey = `${step?.kind}|${filterKey}`;
  useEffect(() => {
    if (!flow || !step) return;
    let live = true;
    setErr(null);
    api.tradeRows(flow.flow, step.kind, { ...step.filters, q: find, limit: shown })
      .then((r) => live && setLoaded({ step: stepKey, page: r })).catch((e) => live && setErr(String(e.message || e)));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [flow?.flow, step?.kind, filterKey, find, shown]);
  // Rows fetched for another step are never shown or opened: until the new step's rows come, there are none.
  const page = loaded?.step === stepKey ? loaded.page : null;

  if (!flow || !step) return err ? <p className="error" role="alert">{err}</p> : null;
  const byValue = flow.flow !== "transit";
  const has = (kind: string) => flow.views.some((v) => v.kind === kind);
  const next = UNDER[step.kind]?.kinds.find(has);
  const open = (i: number) => {
    const r = page?.rows[i];
    if (!r || !next) return;
    const filters: Filters = { ...step.filters };
    for (const f of UNDER[step.kind].keep) if (r[f]) filters[f] = r[f];
    setPath([...path, { kind: next, filters, title: words(step.kind, r, step.filters) }]);
    setTyped(""); setFind(""); setShown(PAGE);
  };
  const go = (to: Step[]) => { setPath(to); setTyped(""); setFind(""); setShown(PAGE); };
  const rows = page?.rows ?? [];
  // One format for the list: full numbers (trade tables are exact), with a decimal on every row when any tonnage has one.
  const decimals = !byValue && rows.some((r) => (r.quantity ?? 0) % 1) ? 1 : 0;
  const more = page ? Math.min(PAGE, MOST - rows.length, page.total_rows - rows.length) : 0;
  const starts = START.filter(has);

  return (
    <section className="sect trade" aria-label={t(lang, "tradeTables")}>
      <h3 className="h3">{t(lang, "tradeTables")}</h3>
      <p className="note">{t(lang, "tradeNational")}</p>
      {path.length === 0 ? (
        <label className="select">
          <span className="sr-only">{t(lang, "tradeView")}</span>
          <select value={step.kind} onChange={(e) => { setFirst(e.target.value); go([]); }}>
            {starts.map((k) => <option key={k} value={k}>{viewName(lang, flow.flow, k)}</option>)}
          </select>
        </label>
      ) : (
        <nav className="crumbs" aria-label={t(lang, "tradeView")}>
          <button type="button" className="crumb" onClick={() => go([])}>{viewName(lang, flow.flow, first ?? "")}</button>
          {path.map((s, i) => (i === path.length - 1
            ? <span key={i} className="crumb here" aria-current="true"><bdi>{s.title}</bdi></span>
            : <button type="button" key={i} className="crumb" onClick={() => go(path.slice(0, i + 1))}><bdi>{s.title}</bdi></button>))}
        </nav>
      )}
      <input className="input" type="search" value={typed} onChange={(e) => setTyped(e.target.value)} maxLength={60}
        placeholder={t(lang, byValue ? "tradeFind" : "tradeFindTransit")} aria-label={t(lang, byValue ? "tradeFind" : "tradeFindTransit")} />
      {err && <p className="error" role="alert">{err}</p>}
      {page && (
        <>
          <p className="note">
            {page.table ? t(lang, "tradeRows", { table: tableNo(page.table, lang), n: num(page.total_rows, 0, lang) }) : t(lang, "tradeNoRows")}
            {page.table && ` ${t(lang, byValue ? "tradeInUsd" : "tradeInTonnes")}`}
          </p>
          <Bars ariaLabel={`${t(lang, "tradeTables")}: ${viewName(lang, flow.flow, step.kind)}`} max={page.top ?? undefined}
            fmt={(v) => num(v, decimals, lang)} onPick={next ? (key) => open(Number(key)) : undefined}
            rows={rows.map((r, i) => ({ key: String(i), value: (byValue ? r.value_usd : r.quantity) ?? 0,
              label: <bdi>{words(step.kind, r, step.filters)}</bdi>, sub: below(lang, step.kind, r, byValue) }))} />
          {more > 0 && <button type="button" className="btn" onClick={() => setShown(shown + more)}>{t(lang, "tradeMore", { n: num(more, 0, lang) })}</button>}
          {more <= 0 && rows.length < page.total_rows && <p className="note">{t(lang, "tradeNarrow", { n: num(rows.length, 0, lang) })}</p>}
        </>
      )}
    </section>
  );
}
