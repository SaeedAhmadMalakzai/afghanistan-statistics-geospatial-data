import { useEffect, useMemo, useState, type ReactNode } from "react";
import { api, type Choropleth, type Indicator, type Lang, type Profile, type Series } from "../api";
import { dateShort, listFormat, num, value as fmtValue } from "../format";
import { comma, nameOf, t } from "../i18n";
import { hasMap, highlightStore, ranksPlaces, shortSource, unitLabel } from "../lib";
import type { Overlay } from "../map/MapView";
import { isSummaryFact, publishedAt, rankAmong, rankWords } from "../placeFacts";
import { periodMiddle, SeriesChart } from "./charts";
import { PlaceSummary } from "./PlaceSummary";
import { PlaceTopics } from "./PlaceTopics";
import { English, Mixed } from "./English";
import { HTML_LANG } from "./SiteHeader";
import { SourceChip } from "./SourceChip";
import { StatName } from "./StatPicker";

type Props = {
  lang: Lang; profile: Profile | null; loading: boolean; error: string | null; indicator: Indicator | null; ch: Choropleth | null;
  /** The site's statistics, for the names and levels of the summary's facts where the place has no figure. */
  indicators: readonly Indicator[];
  level: 1 | 2; overlays: Set<Overlay>; onSelect: (id: string | null) => void; onIndicator: (id: string) => void;
  onShowDistricts: () => void; onToggle: (o: Overlay) => void;
  /** Opens the finder for a second place; `finder` is that finder while it is open. */
  onCompare: () => void; finder: ReactNode | null;
};

/** A place: who it is, six facts at a glance, the statistic on the map for this place, then every other figure and
 *  record by topic. The Back bar above (App) leaves the place; there is no second way out here. */
export function PlacePanel(p: Props) {
  const { lang, profile: pr, indicator: ind } = p;
  if (p.error) return <div className="place-panel"><p className="error" role="alert">{p.error}</p></div>;
  if (!pr) return <div className="place-panel"><div className="skeleton" style={{ height: 160 }} /><div className="skeleton" style={{ height: 240 }} /></div>;
  const e = pr.entity;
  const isProv = e.level === 1;
  // The place's other names, each marked with its language (the English one read out in English on a Dari page).
  const other = ([[e.name_en, "en"], [e.name_prs, "prs"], [e.name_ps, "ps"]] as const)
    .filter(([n], i, a) => n && n !== nameOf(e, lang) && a.findIndex(([m]) => m === n) === i) as (readonly [string, Lang])[];
  return (
    <article className={`place-panel${p.loading ? " fading" : ""}`} aria-labelledby="place-title">
      <header className="place-head">
        <nav className="crumbs" aria-label={t(lang, "breadcrumb")}>
          {pr.chain.map((c) => (
            <button type="button" key={c.entity_id} className="crumb" onClick={() => p.onSelect(c.entity_id === "AF" ? null : c.entity_id)}>
              {nameOf(c, lang)}
            </button>
          ))}
        </nav>
        <h2 id="place-title" className="place-title" tabIndex={-1}>{nameOf(e, lang)}</h2>
        <p className="place-sub">
          <span>{isProv ? t(lang, "provinceOf") : t(lang, "district")}</span>
          {other.map(([n, l]) => <span key={n} className="alt-name" lang={HTML_LANG[l]} dir={l === "en" ? "ltr" : "rtl"}>{n}</span>)}
          {e.area_km2 && <span>{t(lang, "km2", { v: num(e.area_km2, 0, lang) })}</span>}
          <span className="muted"><English lang={lang}>{e.entity_id}</English></span>
        </p>
        {lang === "ps" && e.ps_missing && <p className="note">{t(lang, "psMissing")}</p>}
        {lang === "ps" && !e.ps_missing && e.ps_source && <p className="note"><Mixed lang={lang} text={t(lang, "psFromOsm")} /></p>}
        {!p.finder && <button type="button" className="btn compare-btn" onClick={p.onCompare}>{t(lang, "compareWith")}</button>}
      </header>
      {p.finder}

      <PlaceSummary lang={lang} pr={pr} indicators={p.indicators} current={ind?.indicator_id} onIndicator={p.onIndicator} onSelect={p.onSelect} />
      {ind && <ThisStat lang={lang} pr={pr} ind={ind} ch={p.ch} onSelect={p.onSelect} />}
      <PlaceTopics key={e.entity_id} lang={lang} pr={pr} current={ind?.indicator_id} overlays={p.overlays}
        onIndicator={p.onIndicator} onToggle={p.onToggle} />

      {pr.children.length > 0 && (
        <section className="sect">
          <div className="row between">
            <span className="row gap baseline">
              <h3 className="h3">{t(lang, "districtsOf", { p: nameOf(e, lang) })}</h3>
              <span className="count">{num(pr.children.length, 0, lang)}</span>
            </span>
            {p.level === 1 && <button type="button" className="btn" onClick={p.onShowDistricts}>{t(lang, "showDistricts")}</button>}
          </div>
          <ul className="kids">
            {[...pr.children].sort((a, b) => nameOf(a, lang).localeCompare(nameOf(b, lang))).map((c) => (
              <li key={c.entity_id}>
                <button type="button" className="kid" onClick={() => p.onSelect(c.entity_id)}
                  onMouseEnter={() => highlightStore.set(p.level === 2 ? c.entity_id : null)} onMouseLeave={() => highlightStore.set(null)}>
                  {nameOf(c, lang)}
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </article>
  );
}

/** The statistic on the map, for this place: its value, rank and source, and how it changed over time. When it is one
 *  of the summary's facts, the summary marks that fact as current and already gives its value (from the same source
 *  and period) or says why the place has none, so only the chart follows here. */
function ThisStat({ lang, pr, ind, ch, onSelect }: { lang: Lang; pr: Profile; ind: Indicator; ch: Choropleth | null; onSelect: (id: string) => void }) {
  const id = pr.entity.entity_id;
  const [s, setS] = useState<Series | null>(null);
  useEffect(() => {
    let live = true;
    setS(null);
    api.series(id, ind.indicator_id).then((r) => live && setS(r)).catch(() => live && setS(null));
    return () => { live = false; };
  }, [id, ind.indicator_id]);
  const onMap = ch && ch.level === pr.entity.level && ch.indicator.indicator_id === ind.indicator_id ? ch.values[id] : undefined;
  // A value from the map reads as it does in the ranking and the tooltip; a value from the profile stands alone.
  const fmt = listFormat(onMap !== undefined ? Object.values(ch!.values) : [], ind, lang);
  const stat = pr.stats.find((x) => x.indicator_id === ind.indicator_id);
  const v = onMap ?? stat?.value;
  // A phase is a category, not a quantity: no rank for it, as in the tooltip. Places with the same value share a rank.
  const rank = useMemo(() => {
    if (!ch || onMap === undefined || !ranksPlaces(ch.indicator.indicator_id)) return null;
    return rankAmong(onMap, Object.values(ch.values));
  }, [ch, onMap]);
  const src = onMap !== undefined ? ch!.provenance : stat;
  // The summary shows this very figure (same source and period), or says in words why the place has none (with the
  // province's link): it is marked there, not repeated here.
  const inSummary = isSummaryFact(ind.indicator_id)
    && (v === undefined || (!!stat && (!src || (src.dataset_id === stat.dataset_id && src.period === stat.period))));
  const points = s?.series.reduce((n, x) => n + x.points.length, 0) ?? 0;
  const chartFmt = listFormat(s?.series.flatMap((x) => x.points.map((pt) => pt.value)) ?? [], ind, lang);
  const chart = s && points > 1;
  const revisions = s && s.superseded.length > 0;
  if (inSummary && !chart && !revisions) return null;
  return (
    <section className="sect this-stat" aria-labelledby="this-stat-title">
      <h3 id="this-stat-title" className="h3"><StatName ind={ind} lang={lang} /></h3>
      {!inSummary && (v === undefined ? <NoValue lang={lang} pr={pr} ind={ind} onSelect={onSelect} /> : (
        <>
          <div className="row gap wrap baseline">
            <span className="big-num">{onMap !== undefined ? fmt(v) : fmtValue(v, ind, lang)}</span>
            <span className="unit">{unitLabel(ind.unit, lang)}</span>
            {rank && rank.of > 1 && <span className="rank">{rankWords(lang, rank.rank, rank.of, rank.tied)}</span>}
            {onMap !== undefined && ch?.ci[id] && <span className="muted small">{t(lang, "ci95", { lo: fmt(ch.ci[id][0]), hi: fmt(ch.ci[id][1]) })}</span>}
          </div>
          <SourceChip p={src} lang={lang} tierWord />
        </>
      ))}
      {chart && (
        <>
          <h4 className="h4">{t(lang, "overTime")}</h4>
          <SeriesChart lang={lang} ariaLabel={`${nameOf(ind, lang)}${comma(lang)}${nameOf(pr.entity, lang)}`} fmt={chartFmt} unit={unitLabel(ind.unit, lang)}
            series={s.series.filter((x) => x.points.length).map((x) => ({ key: x.dataset_id, label: `${shortSource(x.dataset_id)}, ${x.dataset}`, en: true,
              points: x.points.map((pt) => ({ x: periodMiddle(pt.start, pt.end), y: pt.value, lo: pt.low, hi: pt.high, label: pt.period,
                note: pt.status !== "verified" ? `(${t(lang, pt.status)})` : undefined })) }))} />
        </>
      )}
      {revisions && (
        <details className="revisions">
          <summary>{t(lang, "superseded")} ({num(s.superseded.length, 0, lang)})</summary>
          <ul>{s.superseded.map((r, i) => (
            <li key={i}>{fmtValue(r.value, ind, lang)}{comma(lang)}<bdi dir="ltr">{r.period_label}</bdi>{comma(lang)}<English lang={lang}>{shortSource(r.dataset_id)}</English>{comma(lang)}{dateShort(r.ingested_at)}
              {r.withdrawn_at && <>{comma(lang)}{t(lang, "withdrawn")} {dateShort(r.withdrawn_at)}</>}</li>
          ))}</ul>
        </details>
      )}
    </section>
  );
}

/** Why the statistic on the map has no figure here, in words: it exists only nationally, or only for the other level
 *  (a district's province is a link), or this place simply has none. */
function NoValue({ lang, pr, ind, onSelect }: { lang: Lang; pr: Profile; ind: Indicator; onSelect: (id: string) => void }) {
  if (!hasMap(ind)) return <p className="muted">{t(lang, "nationalOnlyHere")}</p>;
  const level = pr.entity.level;
  const province = level === 2 ? pr.chain.find((c) => c.level === 1) : undefined;
  if (level === 2 && !publishedAt(ind, 2)) {
    return (
      <p className="muted">
        {t(lang, "forProvinces")}
        {province && <>{" "}<button type="button" className="link-btn" onClick={() => onSelect(province.entity_id)}>
          {t(lang, "seeProvince", { p: nameOf(province, lang) })}</button></>}
      </p>
    );
  }
  if (level === 1 && !publishedAt(ind, 1)) return <p className="muted">{t(lang, "forDistricts")}</p>;
  return <p className="muted">{t(lang, "noValue")}</p>;
}
