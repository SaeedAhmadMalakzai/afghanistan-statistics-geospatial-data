import { useId, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, type Choropleth, type Indicator, type LabelProps, type Lang, type Meta } from "../api";
import { listFormat, value as fmtValue } from "../format";
import { nameOf, t } from "../i18n";
import { hasMap, highlightStore, mappable, partLabel, shortSource, unitLabel, type Classes } from "../lib";
import { Bars } from "./charts";
import { Legend, labelOf } from "./Legend";
import { Latest, NationalFigure, SeriesSources, seriesFormat, useNationalSeries } from "./NationalFigure";
import { ProjectList } from "./ProjectList";
import { SourceChip } from "./SourceChip";
import { PICKER_ID, StatName } from "./StatPicker";
import { segKeys } from "./segKeys";
import { TimeSlider } from "./TimeSlider";
import { TradeTable } from "./TradeTable";

type Props = {
  lang: Lang; meta: Meta | null; indicator: Indicator | null; ch: Choropleth | null; cls: Classes | null;
  loading: boolean; error: string | null; level: 1 | 2; setLevel: (l: 1 | 2) => void;
  ds: { ds?: string; per?: string }; setDs: (d: { ds?: string; per?: string }) => void;
  disagg: string; setDisagg: (d: string) => void; names: Record<string, LabelProps>; selected: string | null;
  onSelect: (id: string) => void;
  /** Opens the statistic picker; App holds whether it is open, because it is one of the panel's views. */
  onOpenPicker: () => void; pickerOpen: boolean;
  /** Phones keep a national figure in the panel; on desktop it is drawn over the map unless the reader hid it. */
  mobile: boolean; figureShown: boolean; onShowFigure: () => void;
};

/** English text (descriptions, formulas, source notes) keeps its own language and direction on a Dari or Pashto page. */
const enAttrs = (lang: Lang) => (lang === "en" ? {} : { lang: "en", dir: "ltr" as const });

export function StatPanel(p: Props) {
  const { lang, indicator: ind, ch, cls } = p;
  if (!ind) return <div className="stat-panel"><div className="skeleton" style={{ height: 120 }} /></div>;
  const can2 = mappable(ind, 2), can1 = mappable(ind, 1);
  const unit = unitLabel(ind.unit, lang);
  return (
    <section className="stat-panel" aria-labelledby="stat-name">
      <StatHead ind={ind} lang={lang} open={p.pickerOpen} onOpen={p.onOpenPicker} />
      {ind.description && <Description key={ind.indicator_id} text={ind.description} lang={lang} />}

      {hasMap(ind) ? (
        <>
          {/* One block for what frames the map (level, source, period, key), so a wide panel stands the ranking beside it. */}
          <div className="stat-main">
            <div className="row gap stat-controls">
              {can1 && can2 ? (
                <div className="seg" role="radiogroup" onKeyDown={segKeys} aria-label={t(lang, "mapLevel")}>
                  <button type="button" role="radio" aria-checked={p.level === 1} onClick={() => p.setLevel(1)}>{t(lang, "provinces")}</button>
                  <button type="button" role="radio" aria-checked={p.level === 2} onClick={() => p.setLevel(2)}>{t(lang, "districts")}</button>
                </div>
              ) : <span className="level-note">{t(lang, can1 ? "provOnly" : "distOnly")}</span>}
              {ch && ch.national !== null && (
                <span className="national">{t(lang, "national")} <b>{fmtValue(ch.national, ind, lang)}</b> <span className="unit">{unit}</span></span>
              )}
            </div>
            {p.error && <p className="error" role="alert">{p.error}</p>}
            {ch && cls && (
              <>
                <SourceLine ch={ch} lang={lang} disagg={p.disagg} setDs={p.setDs} setDisagg={p.setDisagg} />
                {ch.provenance && (
                  <TimeSlider lang={lang} current={ch.provenance.period} loading={p.loading}
                    periods={ch.alternatives.filter((a) => a.dataset_id === ch.provenance?.dataset_id)}
                    onPick={(per) => p.setDs({ ds: ch.provenance?.dataset_id, per })} />
                )}
                <div className={p.loading ? "fading" : undefined}>
                  <Legend ch={ch} cls={cls} names={p.names} lang={lang} selected={p.selected} onPick={p.onSelect} />
                </div>
                <HowToRead ind={ind} ch={ch} cls={cls} lang={lang} can1={can1} can2={can2} />
                <div className="tools">
                  <a className="link-btn" href={api.exportUrl(ind.indicator_id, ch.level, ch.provenance?.dataset_id, ch.provenance?.period, ch.disagg)}
                    download>{t(lang, "exportCsv")}</a>
                </div>
              </>
            )}
          </div>
          {ch && cls && <Ranking ch={ch} cls={cls} names={p.names} lang={lang} selected={p.selected} onSelect={p.onSelect} />}
        </>
      ) : (
        <NationalPart ind={ind} lang={lang} mobile={p.mobile} figureShown={p.figureShown} onShowFigure={p.onShowFigure} />
      )}
    </section>
  );
}

/** The topic, and the statistic's name as the button that opens the picker. */
function StatHead({ ind, lang, open, onOpen }: { ind: Indicator; lang: Lang; open: boolean; onOpen: () => void }) {
  const name = nameOf(ind, lang);
  // "Change statistic: {name}": the words around the name are read out but not shown, so the name is the visible label.
  const [before, after = ""] = t(lang, "changeStat").split("{name}");
  return (
    <div className="stat-head">
      {t(lang, ind.domain) !== name && <span className="domain">{t(lang, ind.domain)}</span>}
      <h2 id="stat-title" className="stat-title" tabIndex={-1}>
        <button type="button" className="stat-pick" aria-haspopup="dialog" aria-expanded={open}
          aria-controls={open ? PICKER_ID : undefined} onClick={onOpen}>
          {before && <span className="sr-only">{before}</span>}
          <span id="stat-name"><StatName ind={ind} lang={lang} /></span>
          {after && <span className="sr-only">{after}</span>}
          <svg className="stat-chev" width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
            <path d="M3 5.25 7 9.25l4-4" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
      </h2>
    </div>
  );
}

/** The description in at most three lines, with "More" when it runs longer. */
function Description({ text, lang }: { text: string; lang: Lang }) {
  const [open, setOpen] = useState(false);
  const [long, setLong] = useState(false);
  const ref = useRef<HTMLParagraphElement>(null);
  const id = useId();
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const check = () => { if (!el.classList.contains("open")) setLong(el.scrollHeight > el.clientHeight + 1); };
    check();
    const ro = new ResizeObserver(check);
    ro.observe(el);
    return () => ro.disconnect();
  }, [text]);
  return (
    <div className="stat-desc-wrap">
      <p ref={ref} id={id} className={`stat-desc${open ? " open" : ""}`} {...enAttrs(lang)}>{text}</p>
      {long && (
        <button type="button" className="link-btn more-btn" aria-expanded={open} aria-controls={id} onClick={() => setOpen((o) => !o)}>
          {t(lang, open ? "less" : "more")}
        </button>
      )}
    </div>
  );
}

/** "Source:" and the chip that opens the record; another source and a part of the total when there are any. Periods are
 *  chosen on the time slider, never here. */
function SourceLine({ ch, lang, disagg, setDs, setDisagg }: {
  ch: Choropleth; lang: Lang; disagg: string; setDs: (d: { ds?: string; per?: string }) => void; setDisagg: (d: string) => void;
}) {
  const datasets = useMemo(() => [...new Map(ch.alternatives.map((a) => [a.dataset_id, a])).values()], [ch]);
  // Dataset titles and breakdown names are still in English (the data's own labels), and are marked so on other pages.
  const en = lang === "en" ? undefined : "en";
  return (
    <>
      <p className="src-line">
        <span className="src-label">{t(lang, "source")}:</span>
        <SourceChip p={ch.provenance} lang={lang} tierWord />
      </p>
      {(datasets.length > 1 || ch.disaggs.length > 1) && (
        <div className="row gap wrap src-opts">
          {datasets.length > 1 && (
            <label className="select">
              <span className="select-label">{t(lang, "otherSrc")}</span>
              <select dir="auto" value={ch.provenance?.dataset_id ?? ""} onChange={(e) => setDs({ ds: e.target.value })}>
                {datasets.map((a) => <option key={a.dataset_id} value={a.dataset_id} lang={en}>{shortSource(a.dataset_id)}: {a.title}</option>)}
              </select>
            </label>
          )}
          {ch.disaggs.length > 1 && (
            <label className="select">
              <span className="select-label">{t(lang, "partOf")}</span>
              <select value={disagg} onChange={(e) => setDisagg(e.target.value)}>
                {ch.disaggs.map((d) => <option key={d} value={d} lang={d === "total" ? undefined : en}>{d === "total" ? t(lang, "all") : partLabel(d)}</option>)}
              </select>
            </label>
          )}
        </div>
      )}
    </>
  );
}

/** The method notes behind one disclosure: how the figure is made, what the colours and marks mean. */
function HowToRead({ ind, ch, cls, lang, can1, can2 }: {
  ind: Indicator; ch: Choropleth; cls: Classes; lang: Lang; can1: boolean; can2: boolean;
}) {
  const district = ch.level === 2;
  const periods = ch.alternatives.filter((a) => a.dataset_id === ch.provenance?.dataset_id).length;
  const items: [string, ReactNode][] = [];
  if (ind.derivation) items.push(["d", <>{t(lang, "computedAs")} <span className="en-run" {...enAttrs(lang)}>{ind.derivation}</span></>]);
  if (can1 && !can2) items.push(["p", t(lang, "provincesOnly")]);
  if (can2 && !can1) items.push(["q", t(lang, "districtsOnly")]);
  if (ind.higher_is !== "neutral") items.push(["h", t(lang, ind.higher_is === "better" ? "higherBetter" : "higherWorse")]);
  if (cls.ipc) items.push(["i", `${t(lang, "ipcScale")} ${t(lang, "ipcNote")}`]);
  else items.push(["c", t(lang, district ? "quantDist" : "quantProv")]);
  if (periods > 1) items.push(["s", t(lang, "sameScale")]);
  if (!cls.ipc) items.push(["m", t(lang, district ? "marksDist" : "marksProv")]);
  return (
    <details className="howto">
      <summary>{t(lang, "howToRead")}</summary>
      <ul className="howto-list">{items.map(([k, v]) => <li key={k}>{v}</li>)}</ul>
    </details>
  );
}

/** A statistic with only a national figure. Desktop draws its chart over the map (App), so the panel keeps the latest
 *  value and the source; phones show the whole figure here. Tables of trade and of a funder's records stay in the panel. */
function NationalPart({ ind, lang, mobile, figureShown, onShowFigure }: {
  ind: Indicator; lang: Lang; mobile: boolean; figureShown: boolean; onShowFigure: () => void;
}) {
  const { series: s, parts: b, error } = useNationalSeries(ind.indicator_id);
  const last = s?.series[0]?.points.at(-1);
  const parts = (b?.parts ?? []).filter((x) => x.disagg !== "total").sort((x, y) => y.value - x.value);
  const fmt = listFormat(parts.map((x) => x.value), ind, lang);
  return (
    <div className="national-only">
      {mobile ? <NationalFigure ind={ind} lang={lang} /> : (
        <>
          {error && <p className="error" role="alert">{error}</p>}
          {!s && !error && <div className="skeleton nf-skel" />}
          {last && s && <Latest ind={ind} lang={lang} point={last} fmt={seriesFormat(s, ind, lang)} />}
          {s && <SeriesSources s={s} lang={lang} />}
          <p className="note">{t(lang, "nationalOnly")}</p>
          {!figureShown && s && <button type="button" id="nf-show" className="btn nf-show" onClick={onShowFigure}>{t(lang, "showFig")}</button>}
        </>
      )}
      {last?.notes && <p className="note" {...enAttrs(lang)}>{last.notes}</p>}
      {ind.derivation && <p className="note">{t(lang, "computedAs")} <span className="en-run" {...enAttrs(lang)}>{ind.derivation}</span></p>}
      {parts.length > 1 && (
        <section className="sect">
          <h3 className="h3">{t(lang, "disagg")} <bdi className="muted small" dir="ltr">{b?.period}</bdi></h3>
          <Bars ariaLabel={`${nameOf(ind, lang)}: ${t(lang, "disagg")}`} fmt={fmt}
            rows={parts.map((x) => ({ key: x.disagg, value: x.value,
              label: ind.indicator_id.startsWith("dev.") ? t(lang, `ps_${x.disagg}`) : partLabel(x.disagg) }))} />
        </section>
      )}
      {ind.indicator_id.startsWith("trade.") && <TradeTable lang={lang} indicatorId={ind.indicator_id} />}
      {ind.indicator_id.startsWith("dev.") && <ProjectList lang={lang} indicatorId={ind.indicator_id} />}
    </div>
  );
}

type RankProps = { ch: Choropleth; cls: Classes; names: Record<string, LabelProps>; lang: Lang; selected: string | null; onSelect: (id: string) => void };

/** Every place by its value, in one number format for the whole list (the tooltip and the legend's readout share it). */
function Ranking({ ch, cls, names, lang, selected, onSelect }: RankProps) {
  const [desc, setDesc] = useState(true);
  const [scoped, setScoped] = useState(true);
  const prov = ch.level === 2 && selected ? selected.slice(0, 4) : null;
  const rows = useMemo(() => {
    let r = Object.entries(ch.values);
    if (prov && scoped) r = r.filter(([id]) => id.startsWith(prov));
    r.sort((a, b) => (desc ? b[1] - a[1] : a[1] - b[1]));
    return r;
  }, [ch, desc, prov, scoped]);
  const max = Math.max(...Object.values(ch.values));
  const fmt = useMemo(() => listFormat(Object.values(ch.values), ch.indicator, lang), [ch, lang]);
  return (
    <div className="ranking">
      <div className="row gap between">
        <h3 className="h3">{t(lang, "ranking")}</h3>
        <div className="seg small" role="radiogroup" onKeyDown={segKeys} aria-label={t(lang, "ranking")}>
          <button type="button" role="radio" aria-checked={desc} onClick={() => setDesc(true)}>{t(lang, "highestFirst")}</button>
          <button type="button" role="radio" aria-checked={!desc} onClick={() => setDesc(false)}>{t(lang, "lowestFirst")}</button>
        </div>
      </div>
      {prov && (
        <div className="seg small scope" role="radiogroup" onKeyDown={segKeys} aria-label={t(lang, "districts")}>
          <button type="button" role="radio" aria-checked={scoped} onClick={() => setScoped(true)}>{t(lang, "inUnit", { p: labelOf(names[prov], lang) })}</button>
          <button type="button" role="radio" aria-checked={!scoped} onClick={() => setScoped(false)}>{t(lang, "all")}</button>
        </div>
      )}
      <Bars numbered outlined lang={lang} ariaLabel={t(lang, "ranking")} fmt={fmt} max={max}
        rows={rows.map(([id, v]) => ({
          key: id, value: v, active: id === selected, color: cls.colors[id],
          label: labelOf(names[id], lang) || id,
          sub: ch.level === 2 && !(prov && scoped) ? labelOf(names[id.slice(0, 4)], lang) : undefined,
        }))}
        onHover={(k) => highlightStore.set(k)} onPick={onSelect} />
    </div>
  );
}
