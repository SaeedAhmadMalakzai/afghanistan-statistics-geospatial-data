import { useEffect, useId, useMemo, useRef, useState } from "react";
import { api, type Lang, type Profile, type SearchResult, type Stat } from "../api";
import { listFormat, num, type NumFormat } from "../format";
import { comma, nameOf, t } from "../i18n";
import { DOMAINS, highlightStore, shortSource, unitLabel, useDebounced } from "../lib";
import { chipPeriod } from "../sourceWords";
import { English, Mixed } from "./English";
import { StatName } from "./StatPicker";

/** Counts of mapped things that two places can be set side by side on, by the profile's layer names. */
const COUNTED: { layer: string; key: string; note: "mappedNote" | "mineralNote" }[] = [
  { layer: "health", key: "l_health", note: "mappedNote" }, { layer: "education", key: "l_education", note: "mappedNote" },
  { layer: "airport", key: "l_airport", note: "mappedNote" }, { layer: "place", key: "l_place", note: "mappedNote" },
  { layer: "market", key: "l_market", note: "mappedNote" }, { layer: "mineral", key: "l_mineral", note: "mineralNote" },
  { layer: "terrain", key: "l_terrain", note: "mineralNote" },
];

type Row = { id: string; a?: Stat; b?: Stat };

/** What keeps two values from being read against each other: another source, or another period of the same one. */
function mismatch(r: Row): "diffSources" | "diffYears" | null {
  if (!r.a || !r.b) return null;
  if (r.a.dataset_id !== r.b.dataset_id) return "diffSources";
  return r.a.period !== r.b.period ? "diffYears" : null;
}

/** One place's value in a row. Both values of a row share one format, so they read alike. */
function Cell({ lang, s, fmt }: { lang: Lang; s?: Stat; fmt: NumFormat }) {
  if (!s) return <td className="cmp-v none">{t(lang, "noFigure")}</td>;
  const src = shortSource(s.dataset_id), period = chipPeriod(src, s.period);   // "DHS 2015" already says its year
  return (
    <td className="cmp-v">
      <b>{fmt(s.value)}</b>
      <span className="cmp-src">{period && <><bdi dir="ltr" lang={lang === "en" ? undefined : "en"}>{period}</bdi>{comma(lang)}</>}<English lang={lang}>{src}</English>{s.status !== "verified" ? `${comma(lang)}${t(lang, s.status)}` : ""}</span>
    </td>
  );
}

type Props = {
  lang: Lang; a: Profile | null; b: Profile | null; error: string | null; current?: string;
  onIndicator: (id: string) => void; onSwap: () => void;
};

/** Two places side by side: every statistic either of them has, each value with its own period and source. A
 *  figure one place lacks is shown as missing, never as zero, and two values from different sources or years say so.
 *  The Back bar above (App) ends the comparison; Swap stays, as it keeps the comparison and changes its order. */
export function ComparePanel({ lang, a, b, error, current, onIndicator, onSwap }: Props) {
  const groups = useMemo(() => {
    if (!a || !b) return [];
    const rows = new Map<string, Row & { dom: string; name: Stat }>();
    for (const [side, pr] of [["a", a], ["b", b]] as const) {
      for (const s of pr.stats) {
        const r = rows.get(s.indicator_id) ?? { id: s.indicator_id, dom: s.domain, name: s };
        r[side] = s;
        rows.set(s.indicator_id, r);
      }
    }
    const by = new Map<string, (Row & { dom: string; name: Stat })[]>();
    for (const r of rows.values()) by.set(r.dom, [...(by.get(r.dom) || []), r]);
    for (const list of by.values()) list.sort((x, y) => Number(!x.a || !x.b) - Number(!y.a || !y.b) || x.name.name_en.localeCompare(y.name.name_en));
    return [...by.entries()].sort((x, y) => (DOMAINS.indexOf(x[0]) + 99) % 99 - (DOMAINS.indexOf(y[0]) + 99) % 99);
  }, [a, b]);
  if (error) return <div className="place-panel"><p className="error" role="alert">{error}</p></div>;
  if (!a || !b) return <div className="place-panel"><div className="skeleton" style={{ height: 120 }} /><div className="skeleton" style={{ height: 320 }} /></div>;
  const na = nameOf(a.entity, lang), nb = nameOf(b.entity, lang);
  const levelOf = (pr: Profile) => (pr.entity.level === 1 ? t(lang, "provinceOf") : t(lang, "district"));
  const count = (pr: Profile, layer: string) => pr.layers.filter((l) => l.layer === layer).reduce((n, l) => n + l.n, 0);
  const counted = COUNTED.filter((c) => count(a, c.layer) || count(b, c.layer));
  const head = (
    <thead>
      <tr>
        <th scope="col"><span className="sr-only">{t(lang, "statistic")}</span></th>
        <th scope="col" onMouseEnter={() => highlightStore.set(a.entity.entity_id)} onMouseLeave={() => highlightStore.set(null)}>{na}</th>
        <th scope="col" className="cmp-b" onMouseEnter={() => highlightStore.set(b.entity.entity_id)} onMouseLeave={() => highlightStore.set(null)}>{nb}</th>
      </tr>
    </thead>
  );
  return (
    <article className="place-panel compare" aria-labelledby="cmp-title">
      <header className="place-head">
        <h2 id="cmp-title" className="place-title">{t(lang, "compareTitle", { a: na, b: nb })}</h2>
        <p className="place-sub">
          <span>{na}: {levelOf(a)}</span><span>{nb}: {levelOf(b)}</span>
          {a.entity.level !== b.entity.level && <span className="muted">{t(lang, "levelsDiffer")}</span>}
        </p>
        <p className="cmp-key"><i className="k-a" aria-hidden="true" />{na}<i className="k-b" aria-hidden="true" />{nb}</p>
        <div className="row gap">
          <button type="button" className="btn" onClick={onSwap}>{t(lang, "swapBoth")}</button>
        </div>
      </header>
      <p className="note">{t(lang, "compareNote")}</p>
      <table className="tbl cmp">
        {head}
        <tbody>
          <tr>
            <th scope="row">{t(lang, "areaRow")} <span className="unit">{unitLabel("km²", lang)}</span></th>
            {[a, b].map((pr) => (
              <td key={pr.entity.entity_id} className={`cmp-v${pr.entity.area_km2 ? "" : " none"}`}>
                {pr.entity.area_km2 ? <b>{num(pr.entity.area_km2, 0, lang)}</b> : t(lang, "noFigure")}
              </td>
            ))}
          </tr>
        </tbody>
        {groups.map(([dom, list]) => (
          <tbody key={dom}>
            <tr className="cmp-dom"><th colSpan={3} scope="colgroup">{t(lang, dom)}</th></tr>
            {list.map((r) => {
              const why = mismatch(r);
              const fmt = listFormat([r.a?.value, r.b?.value].filter((v): v is number => v !== undefined), r.name, lang);
              return (
                <tr key={r.id} className={r.id === current ? "on" : undefined}>
                  <th scope="row">
                    <button type="button" className="kf-name" onClick={() => onIndicator(r.id)}><StatName ind={r.name} lang={lang} /></button>
                    {" "}<span className="unit">{unitLabel(r.name.unit, lang)}</span>
                    {why && <span className="cmp-flag">{t(lang, why)}</span>}
                  </th>
                  <Cell lang={lang} s={r.a} fmt={fmt} /><Cell lang={lang} s={r.b} fmt={fmt} />
                </tr>
              );
            })}
          </tbody>
        ))}
        {counted.length > 0 && (
          <tbody>
            <tr className="cmp-dom"><th colSpan={3} scope="colgroup">{t(lang, "mappedRecords")}</th></tr>
            {counted.map((c) => (
              <tr key={c.layer}>
                <th scope="row"><Mixed lang={lang} text={t(lang, c.key)} /></th>
                {[a, b].map((pr) => <td key={pr.entity.entity_id} className="cmp-v"><b>{num(count(pr, c.layer), 0, lang)}</b></td>)}
              </tr>
            ))}
          </tbody>
        )}
      </table>
      {counted.length > 0 && <p className="note"><Mixed lang={lang} text={t(lang, "mappedNote")} />{" "}
        {counted.some((c) => c.note === "mineralNote") && <Mixed lang={lang} text={t(lang, "mineralNote")} />}</p>}
    </article>
  );
}

type Place = SearchResult["places"][number];

/** Finds the second place by name. A click on the map picks one too while this is open (App.tsx). */
export function PlaceFinder({ lang, exclude, onPick, onClose }: { lang: Lang; exclude: string; onPick: (id: string) => void; onClose: () => void }) {
  const [q, setQ] = useState("");
  const [list, setList] = useState<Place[]>([]);
  const [active, setActive] = useState(0);
  const dq = useDebounced(q.trim(), 140);
  const input = useRef<HTMLInputElement>(null);
  const listId = useId();
  useEffect(() => { input.current?.focus(); }, []);
  useEffect(() => {
    if (!dq) { setList([]); return; }
    let live = true;
    api.search(dq).then((r) => { if (live) { setList(r.places.filter((p) => p.entity_id !== exclude).slice(0, 8)); setActive(0); } })
      .catch(() => live && setList([]));
    return () => { live = false; };
  }, [dq, exclude]);
  return (
    <div className="finder">
      <label className="finder-label" htmlFor={`${listId}-q`}>{t(lang, "compareWith")}</label>
      <div className="row gap">
        <input id={`${listId}-q`} ref={input} className="input" type="text" value={q} dir="auto" placeholder={t(lang, "comparePick")} autoComplete="off"
          role="combobox" aria-expanded={list.length > 0} aria-controls={listId} aria-autocomplete="list"
          aria-activedescendant={list[active] ? `${listId}-${active}` : undefined}
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") { e.preventDefault(); setActive((x) => Math.min(list.length - 1, x + 1)); }
            else if (e.key === "ArrowUp") { e.preventDefault(); setActive((x) => Math.max(0, x - 1)); }
            else if (e.key === "Enter" && list[active]) { e.preventDefault(); onPick(list[active].entity_id); }
            else if (e.key === "Escape") { e.preventDefault(); onClose(); }
          }} />
        <button type="button" className="icon-btn finder-close" onClick={onClose} aria-label={t(lang, "cancelFind")}>
          <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
            <path d="M3.5 3.5l9 9M12.5 3.5l-9 9" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
          </svg>
        </button>
      </div>
      <p className="muted small">{t(lang, "compareMapHint")}</p>
      {list.length > 0 && (
        <ul className="finder-list" role="listbox" id={listId} aria-label={t(lang, "places")}>
          {list.map((p, i) => (
            <li key={p.entity_id} id={`${listId}-${i}`} role="option" aria-selected={i === active}>
              <button type="button" className={`pick${i === active ? " on" : ""}`} tabIndex={-1} onMouseDown={(e) => e.preventDefault()}
                onClick={() => onPick(p.entity_id)}>
                <span>{nameOf(p, lang)}</span>
                <span className="muted small">{p.level === 1 ? t(lang, "provinceOf")
                  : <>{t(lang, "district")}{comma(lang)}<Mixed lang={lang} text={lang === "en" ? p.parent_en : p.parent_prs || p.parent_en} /></>}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
