import { useEffect, useMemo, useState, type ReactNode } from "react";
import { api, type Coverage as Cov, type CoverageIndicator, type CoverageLevel, type CoveragePlace, type Lang } from "../api";
import { dateShort, num } from "../format";
import { nameOf, t } from "../i18n";
import { DOMAINS, quantileBreaks, unitLabel } from "../lib";
import { segKeys } from "../ui/segKeys";

type Lv = "0" | "1" | "2";
const LEVELS: Lv[] = ["0", "1", "2"];
/** Mapped layers counted per place. District seats are left out: every district has one. */
const RECORDS = ["health", "education", "market", "infrastructure", "mineral", "terrain", "waterbody", "airport", "place", "landform"];
const SHADES = 5;
const domRank = (d: string) => (DOMAINS.indexOf(d) + 99) % 99;
const levelsOf = (i: CoverageIndicator) => Object.values(i.levels) as CoverageLevel[];

type Props = { lang: Lang; onBack: () => void; onPlace: (id: string) => void; onIndicator: (id: string, level: 1 | 2) => void };

/** What the site holds, by subject, by place and by statistic. It only counts what is stored: a place without a
 *  figure is shown as holding none, never given one from a neighbour or from the national total. */
export function Coverage({ lang, onBack, onPlace, onIndicator }: Props) {
  const [data, setData] = useState<Cov | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api.coverage().then(setData).catch((e) => setErr(String(e.message || e))); }, []);
  const places = useMemo(() => new Map((data?.places || []).map((p) => [p.entity_id, p])), [data]);
  return (
    <main className="page" id="main" tabIndex={-1}>
      <div className="page-inner">
        <button type="button" className="crumb" onClick={onBack}>{t(lang, "backToMap")}</button>
        <h1 className="page-title" tabIndex={-1}>{t(lang, "navCoverage")}</h1>
        <p className="lede">{t(lang, "coverageIntro")}</p>
        {err && <p className="error" role="alert">{err}</p>}
        {!data && !err && <div className="skeleton" style={{ height: 320, marginInline: 0 }} />}
        {data && (
          <>
            <BySubject lang={lang} data={data} />
            <ByPlace lang={lang} data={data} places={places} onPlace={onPlace} />
            <ByStatistic lang={lang} data={data} places={places} onIndicator={onIndicator} />
          </>
        )}
      </div>
    </main>
  );
}

function BySubject({ lang, data }: { lang: Lang; data: Cov }) {
  const rows = useMemo(() => {
    const m = new Map<string, Record<Lv, { n: number; full: number }>>();
    for (const i of data.indicators) {
      const r = m.get(i.domain) ?? { 0: { n: 0, full: 0 }, 1: { n: 0, full: 0 }, 2: { n: 0, full: 0 } };
      for (const lv of LEVELS) {
        const c = i.levels[lv];
        if (!c) continue;
        r[lv].n += 1;
        if (c.units >= c.of) r[lv].full += 1;
      }
      m.set(i.domain, r);
    }
    return [...m.entries()].sort((a, b) => domRank(a[0]) - domRank(b[0]));
  }, [data]);
  return (
    <section className="sect cov-sect" aria-labelledby="cov-subj">
      <h2 className="h2" id="cov-subj">{t(lang, "bySubject")}</h2>
      <p className="note">{t(lang, "bySubjectNote")}</p>
      <div className="tbl-wrap">
        <table className="tbl cov-subj">
          <thead>
            <tr>
              <th scope="col">{t(lang, "subject")}</th>
              <th scope="col" className="num">{t(lang, "national")}</th>
              <th scope="col" className="num">{t(lang, "provinces")} <span className="of">{num(data.totals["1"], 0, lang)}</span></th>
              <th scope="col" className="num">{t(lang, "districts")} <span className="of">{num(data.totals["2"], 0, lang)}</span></th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([dom, r]) => (
              <tr key={dom}>
                <th scope="row">{t(lang, dom)}</th>
                {LEVELS.map((lv) => (
                  <td key={lv} className={`num${r[lv].n ? "" : " none"}`}>
                    {r[lv].n ? <b>{num(r[lv].n, 0, lang)}</b> : t(lang, "noneHeld")}
                    {r[lv].n > 0 && lv !== "0" && (
                      <span className="cov-sub">{t(lang, "forAll", { n: num(r[lv].full, 0, lang), of: num(data.totals[lv], 0, lang) })}</span>
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

type View = "stats" | "records";
type Sort = { key: string; dir: 1 | -1 };
const FIXED_KEYS = ["name", "total", "sources"];

function ByPlace({ lang, data, places, onPlace }: { lang: Lang; data: Cov; places: Map<string, CoveragePlace>; onPlace: (id: string) => void }) {
  const [lv, setLv] = useState<"1" | "2">("1");
  const [prov, setProv] = useState("");
  const [view, setView] = useState<View>("stats");
  const [sort, setSort] = useState<Sort>({ key: "total", dir: -1 });
  const coll = useMemo(() => new Intl.Collator(lang === "en" ? "en" : "fa"), [lang]);
  const provinces = useMemo(() => data.places.filter((p) => p.level === 1)
    .sort((a, b) => coll.compare(nameOf(a, lang), nameOf(b, lang))), [data, lang, coll]);
  // How many statistics each subject has at this level: the most a place can hold.
  const held = useMemo(() => {
    const m = new Map<string, number>();
    for (const i of data.indicators) if (i.levels[lv]) m.set(i.domain, (m.get(i.domain) || 0) + 1);
    return m;
  }, [data, lv]);
  const rows = data.places.filter((p) => p.level === Number(lv) && (lv === "1" || !prov || p.parent_id === prov));
  const cols = view === "stats" ? [...held.keys()].sort((a, b) => domRank(a) - domRank(b))
    : RECORDS.filter((l) => rows.some((p) => p.layers[l]));
  const value = (p: CoveragePlace, c: string) => (view === "stats" ? p.domains[c] : p.layers[c]) || 0;
  const total = (p: CoveragePlace) => cols.reduce((n, c) => n + value(p, c), 0);
  const most = [...held.values()].reduce((a, b) => a + b, 0);
  // A statistic's shade is the share of its subject held, and only a complete set gets the darkest step, so one
  // missing statistic still shows. Records have no ceiling, so theirs is by fifths of the places shown, which says
  // how a place stands among these, not how complete its records are.
  const breaks = view === "records"
    ? new Map([...cols, "total"].map((c) => [c, quantileBreaks(rows.map((p) => (c === "total" ? total(p) : value(p, c))).filter((v) => v > 0), SHADES)]))
    : null;
  const shade = (c: string, v: number) => {
    if (!v) return 0;
    if (breaks) return 1 + (breaks.get(c) || []).filter((x) => v > x).length;
    const of = c === "total" ? most : held.get(c) || 1;
    return v >= of ? SHADES : 1 + Math.floor((v / of) * (SHADES - 1));
  };
  const sortValue = (p: CoveragePlace) => (sort.key === "total" ? total(p) : sort.key === "sources" ? p.sources : value(p, sort.key));
  const byName = (a: CoveragePlace, b: CoveragePlace) => coll.compare(nameOf(a, lang), nameOf(b, lang));
  const sorted = [...rows].sort((a, b) => (sort.key === "name" ? byName(a, b) * sort.dir : (sortValue(a) - sortValue(b)) * sort.dir || byName(a, b)));
  const pickView = (v: View) => { setView(v); if (!FIXED_KEYS.includes(sort.key)) setSort({ key: "total", dir: -1 }); };
  const head = (k: string, label: ReactNode, of?: number) => {
    const on = sort.key === k;
    return (
      <th key={k} scope="col" className={k === "name" ? undefined : "num"} aria-sort={on ? (sort.dir === 1 ? "ascending" : "descending") : undefined}>
        <button type="button" className="sort" onClick={() => setSort(on ? { key: k, dir: sort.dir === 1 ? -1 : 1 } : { key: k, dir: k === "name" ? 1 : -1 })}>
          <span className="sort-label">{label}</span>
          <span className="sort-mark" aria-hidden="true">{on ? (sort.dir === 1 ? "↑" : "↓") : ""}</span>
          {of !== undefined && <span className="of">{t(lang, "ofN", { n: num(of, 0, lang) })}</span>}
        </button>
      </th>
    );
  };
  return (
    <section className="sect cov-sect" aria-labelledby="cov-place">
      <h2 className="h2" id="cov-place">{t(lang, "byPlace")}</h2>
      <p className="note">{t(lang, "byPlaceNote")}</p>
      <div className="row gap wrap cov-ctl">
        <div className="seg small" role="radiogroup" aria-label={t(lang, "level")} onKeyDown={segKeys}>
          <button type="button" role="radio" aria-checked={lv === "1"} onClick={() => setLv("1")}>{t(lang, "provinces")}</button>
          <button type="button" role="radio" aria-checked={lv === "2"} onClick={() => setLv("2")}>{t(lang, "districts")}</button>
        </div>
        {lv === "2" && (
          <label className="select cov-prov">
            <span className="sr-only">{t(lang, "provinceOf")}</span>
            <select value={prov} onChange={(e) => setProv(e.target.value)}>
              <option value="">{t(lang, "allProvinces")}</option>
              {provinces.map((p) => <option key={p.entity_id} value={p.entity_id}>{nameOf(p, lang)}</option>)}
            </select>
          </label>
        )}
        <div className="seg small" role="radiogroup" aria-label={t(lang, "show")} onKeyDown={segKeys}>
          <button type="button" role="radio" aria-checked={view === "stats"} onClick={() => pickView("stats")}>{t(lang, "indicators")}</button>
          <button type="button" role="radio" aria-checked={view === "records"} onClick={() => pickView("records")}>{t(lang, "recordsView")}</button>
        </div>
      </div>
      <p className="note">{t(lang, view === "stats" ? "shadeStats" : "shadeRecords")}</p>
      <div className="tbl-wrap cov-wrap">
        <table className="tbl cov-tbl">
          <caption className="sr-only">{t(lang, "byPlace")}: {t(lang, view === "stats" ? "indicators" : "recordsView")}</caption>
          <thead>
            <tr>
              {head("name", t(lang, lv === "1" ? "provinceOf" : "district"))}
              {head("total", t(lang, view === "stats" ? "allSubjects" : "allRecords"), view === "stats" ? most : undefined)}
              {cols.map((c) => head(c, t(lang, view === "stats" ? c : `l_${c}`), view === "stats" ? held.get(c) : undefined))}
              {view === "stats" && head("sources", t(lang, "sources"))}
            </tr>
          </thead>
          <tbody>
            {sorted.map((p) => {
              const sum = total(p);
              const parent = lv === "2" && !prov ? places.get(p.parent_id) : undefined;
              return (
                <tr key={p.entity_id}>
                  <th scope="row">
                    <button type="button" className="kf-name" onClick={() => onPlace(p.entity_id)}>{nameOf(p, lang)}</button>
                    {parent && <span className="cov-sub">{nameOf(parent, lang)}</span>}
                  </th>
                  <td className={`num sh sh-${shade("total", sum)}`}>{num(sum, 0, lang)}</td>
                  {cols.map((c) => {
                    const v = value(p, c);
                    return <td key={c} className={`num sh sh-${shade(c, v)}`}>{num(v, 0, lang)}</td>;
                  })}
                  {view === "stats" && <td className="num">{num(p.sources, 0, lang)}</td>}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

type Flag = "incomplete" | "old" | "provisional" | "several" | "disagree";
const FLAGS: Flag[] = ["incomplete", "old", "provisional", "several", "disagree"];

function flagsOf(i: CoverageIndicator): Set<Flag> {
  const ls = levelsOf(i);
  const f = new Set<Flag>();
  if ((["1", "2"] as const).some((lv) => { const c = i.levels[lv]; return !!c && c.units < c.of; })) f.add("incomplete");
  if (ls.length && ls.every((c) => c.old)) f.add("old");
  if (ls.some((c) => c.unverified > 0)) f.add("provisional");
  if (ls.some((c) => c.sources > 1)) f.add("several");
  if (i.conflicts > 0) f.add("disagree");
  return f;
}

function ByStatistic({ lang, data, places, onIndicator }: {
  lang: Lang; data: Cov; places: Map<string, CoveragePlace>; onIndicator: (id: string, level: 1 | 2) => void;
}) {
  const [flag, setFlag] = useState<Flag | null>(null);
  const flagged = useMemo(() => new Map(data.indicators.map((i) => [i.indicator_id, flagsOf(i)])), [data]);
  const shown = data.indicators.filter((i) => !flag || flagged.get(i.indicator_id)?.has(flag));
  const coll = new Intl.Collator(lang === "en" ? "en" : "fa");
  const groups = new Map<string, CoverageIndicator[]>();
  for (const i of shown) groups.set(i.domain, [...(groups.get(i.domain) || []), i]);
  const ordered = [...groups.entries()].sort((a, b) => domRank(a[0]) - domRank(b[0]));
  for (const [, list] of ordered) list.sort((a, b) => coll.compare(nameOf(a, lang), nameOf(b, lang)));
  const count = (f: Flag) => data.indicators.filter((i) => flagged.get(i.indicator_id)?.has(f)).length;
  return (
    <section className="sect cov-sect" aria-labelledby="cov-stat">
      <h2 className="h2" id="cov-stat">{t(lang, "byStatistic")}</h2>
      <p className="note">{t(lang, "byStatisticNote", { date: dateShort(data.old_before) })}</p>
      <div className="seg small cov-ctl" role="radiogroup" aria-label={t(lang, "show")} onKeyDown={segKeys}>
        <button type="button" role="radio" aria-checked={flag === null} onClick={() => setFlag(null)}>
          {t(lang, "all")} <span className="n">{num(data.indicators.length, 0, lang)}</span>
        </button>
        {FLAGS.map((f) => (
          <button key={f} type="button" role="radio" aria-checked={flag === f} onClick={() => setFlag(f)}>
            {t(lang, `f_${f}`)} <span className="n">{num(count(f), 0, lang)}</span>
          </button>
        ))}
      </div>
      {!shown.length && <p className="muted">{t(lang, "noneShown")}</p>}
      {ordered.map(([dom, list]) => (
        <details key={dom} className="cov-dom" open={flag !== null}>
          <summary>
            <b>{t(lang, dom)}</b>
            <span className="muted small">{list.length === 1 ? t(lang, "oneStat") : t(lang, "nStats", { n: num(list.length, 0, lang) })}</span>
          </summary>
          {/* The roles are spelled out because phones lay these rows out as stacked blocks, and some browsers drop
              table semantics when a table's display changes. */}
          <div className="cov-stats-wrap">
          <table className="tbl cov-stats" role="table">
            <thead role="rowgroup">
              <tr role="row">
                <th scope="col" role="columnheader">{t(lang, "statistic")}</th><th scope="col" role="columnheader">{t(lang, "heldFor")}</th>
                <th scope="col" role="columnheader">{t(lang, "newest")}</th><th scope="col" role="columnheader">{t(lang, "notes")}</th>
              </tr>
            </thead>
            <tbody role="rowgroup">
              {list.map((i) => (
                <StatRow key={i.indicator_id} lang={lang} i={i} flags={flagged.get(i.indicator_id) || new Set()} places={places} onIndicator={onIndicator} />
              ))}
            </tbody>
          </table>
          </div>
        </details>
      ))}
    </section>
  );
}

function StatRow({ lang, i, flags, places, onIndicator }: {
  lang: Lang; i: CoverageIndicator; flags: Set<Flag>; places: Map<string, CoveragePlace>; onIndicator: (id: string, level: 1 | 2) => void;
}) {
  const ls = levelsOf(i);
  const newest = ls.reduce((a, c) => (c.last_end > a.last_end ? c : a));
  const periods = Math.max(...ls.map((c) => c.periods));
  const sources = Math.max(...ls.map((c) => c.sources));
  const total = (k: "observations" | "unverified") => ls.reduce((n, c) => n + c[k], 0);
  const mapLevel = i.levels["1"] ? 1 : i.levels["2"] ? 2 : null;
  const sep = lang === "en" ? ", " : "، ";
  return (
    <tr role="row">
      <th scope="row" role="rowheader">
        {mapLevel
          ? <button type="button" className="kf-name" onClick={() => onIndicator(i.indicator_id, mapLevel)}>{nameOf(i, lang)}</button>
          : <span className="kf-plain">{nameOf(i, lang)}</span>}
        {" "}<span className="unit">{unitLabel(i.unit, lang)}</span>
      </th>
      <td role="cell">
        <ul className="cov-where">
          {i.levels["0"] && <li>{t(lang, "national")}</li>}
          {(["1", "2"] as const).map((lv) => {
            const c = i.levels[lv];
            if (!c) return null;
            const missing = c.missing.map((id) => places.get(id)).filter((p): p is CoveragePlace => !!p).map((p) => nameOf(p, lang));
            return (
              <li key={lv} className={c.units < c.of ? "part" : undefined}>
                {t(lang, lv === "1" ? "heldProvinces" : "heldDistricts", { n: num(c.units, 0, lang), of: num(c.of, 0, lang) })}
                {missing.length > 0 && <span className="cov-sub">{t(lang, "noFigureFor", { names: missing.join(sep) })}</span>}
              </li>
            );
          })}
        </ul>
      </td>
      <td role="cell" className="cov-new">
        <span className="cov-lab">{t(lang, "newest")}: </span><bdi dir="ltr">{newest.latest}</bdi>
        <span className="cov-sub">{periods === 1 ? t(lang, "onePeriod") : t(lang, "nPeriods", { n: num(periods, 0, lang) })}</span>
      </td>
      <td role="cell">
        <ul className="cov-flags">
          {flags.has("old") && <li className="warn">{t(lang, "oldNote", { date: dateShort(newest.last_end) })}</li>}
          {flags.has("provisional") && <li>{t(lang, "provNote", { n: num(total("unverified"), 0, lang), m: num(total("observations"), 0, lang) })}</li>}
          {flags.has("several") && <li>{t(lang, "severalNote", { n: num(sources, 0, lang) })}</li>}
          {flags.has("disagree") && <li className="warn">{t(lang, "disagreeNote")}</li>}
        </ul>
      </td>
    </tr>
  );
}
