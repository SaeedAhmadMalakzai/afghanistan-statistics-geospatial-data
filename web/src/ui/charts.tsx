import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { scaleLinear, scaleTime } from "d3-scale";
import { area, line } from "d3-shape";
import { extent } from "d3-array";
import type { Lang } from "../api";
import { axisFormat, num, yearText, type NumFormat } from "../format";
import { isRtl, t } from "../i18n";
import { fitLabels, labelWidth } from "./labelFit";

/** The site's series colours, always in this order: teal, orange, wine, blue. Each is at least 3:1 on white and the set
 *  passes the dataviz palette check (validate_palette.js, light mode: lightness band, chroma floor, colour-blind and
 *  normal-vision separation). The build spec's teal, grey and blue were stepped to pass it: the teal is lighter and
 *  more saturated than #186b67, the grey became wine and the blue gained chroma. Mirrored as --series-1..4 in
 *  styles.css for HTML marks (the age and sex bars). Series 2 to 4 are dashed, so colour is not the only cue. */
export const SERIES = ["#038777", "#b8642f", "#7b354d", "#1b6190"];
export const seriesColor = (i: number) => SERIES[i % SERIES.length];
export const seriesDash = (i: number) => (i % SERIES.length === 0 ? undefined : "5 3");

/** The width of an element's content box, followed as it changes. `initial` is drawn until the first measure; the width
 *  never goes below `min`. A callback ref, so an element that appears after the first render (a legend that turns from
 *  the food insecurity key into a colour bar) is measured too. */
export function useWidth<T extends HTMLElement>({ initial = 320, min = 160 }: { initial?: number; min?: number } = {}): [(el: T | null) => (() => void) | undefined, number] {
  const [w, setW] = useState(initial);
  const ref = useCallback((el: T | null) => {
    if (!el) return undefined;
    const ro = new ResizeObserver((es) => setW(Math.max(min, Math.floor(es[0].contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, [min]);
  return [ref, w];
}

/** Draws again when a web font finishes loading. Labels are fitted by their measured width (labelFit.ts); measured with
 *  the fallback font while Archivo or Vazirmatn was still on its way, they could end up touching once it arrived. */
export function useFontsLoaded(): number {
  const [n, setN] = useState(0);
  useEffect(() => {
    const fonts = document.fonts;
    if (!fonts) return undefined;
    let live = true;
    const bump = () => { if (live) setN((x) => x + 1); };
    fonts.addEventListener("loadingdone", bump);
    if (fonts.status === "loading") fonts.ready.then(bump).catch(() => undefined);
    return () => { live = false; fonts.removeEventListener("loadingdone", bump); };
  }, []);
  return n;
}

/** A Dari or Pashto label ("۱۸۲ هزار") runs right to left inside a left-to-right drawing, as one isolated piece. */
export const isolate = (lang: Lang) => (s: string) => (isRtl(lang) ? `\u2067${s}\u2069` : s);

/** Where to draw the labels of an axis: each centred on its x but kept inside the drawing, thinned evenly to fit, the
 *  first and the last always kept. Returns the kept labels with the x of their centres. */
export function axisLabels(items: { x: number; label: string }[], width: number, gap: number): { x: number; label: string; i: number }[] {
  const boxes = items.map((it) => {
    const w = labelWidth(it.label, "tick");
    return { x: Math.min(Math.max(it.x, w / 2), width - w / 2), w };
  });
  // fitLabels takes the first label by its start edge and the last by its end edge.
  const slots = boxes.map((b, i) => ({ x: i === 0 ? b.x - b.w / 2 : i === boxes.length - 1 ? b.x + b.w / 2 : b.x, width: b.w }));
  return fitLabels(slots, gap).map((i) => ({ x: boxes[i].x, label: items[i].label, i }));
}

// ---------------------------------------------------------------- time series

/** The middle of a period, where a chart draws its value ("2024-25" between 21 March 2024 and 20 March 2025). */
export const periodMiddle = (start: string, end: string): Date => new Date((Date.parse(start) + Date.parse(end)) / 2);

/** One point: `x` is the middle of its period (axis "periods") or its date (axis "years"); `label` names its period. */
export interface SPoint { x: Date; y: number; lo?: number | null; hi?: number | null; label: string; note?: string }
/** `en`: the label is English-only (a dataset's title), marked so on a Dari or Pashto page. */
export interface SSeries { key: string; label: string; points: SPoint[]; en?: boolean }

type SeriesProps = {
  series: SSeries[]; lang: Lang;
  /** The format of the values (the tooltip and the figures table): one for the whole chart, from listFormat. */
  fmt: NumFormat;
  /** "periods": the axis reads the points' own period labels ("2024-25"). "years": 1 January of each year, for dated
   *  points such as market prices. */
  axis?: "periods" | "years";
  height?: number; ariaLabel: string;
  /** The unit, for the heading of the figures table (marked English by the caller where it is English-only). */
  unit?: ReactNode;
};

const TICK_GAP = 10;
/** A series longer than this is drawn as a line without a dot on every point. */
const DOTS_UP_TO = 24;

/** A small line chart over time. The y axis has one number format; the x axis reads the periods, thinned to fit and
 *  always keeping the first and the last. The values are also listed in a "Show the figures" table for keyboard and
 *  screen-reader users, since the chart is a picture and its hover readout needs a pointer. Drawn left to right. */
export function SeriesChart({ series, lang, fmt, axis = "periods", height = 156, ariaLabel, unit }: SeriesProps) {
  const [ref, width] = useWidth<HTMLDivElement>();
  useFontsLoaded();
  const [hx, setHx] = useState<number | null>(null);
  const all = useMemo(() => series.flatMap((s) => s.points), [series]);
  const ys = useMemo(() => {
    const lo = Math.min(...all.map((p) => p.lo ?? p.y)), hi = Math.max(...all.map((p) => p.hi ?? p.y));
    const span = hi - lo || Math.abs(hi) || 1;
    return scaleLinear().domain([lo - span * 0.08, hi + span * 0.08]).nice(4);
  }, [all]);
  if (!all.length) return null;
  const iso = isolate(lang);
  const yt = ys.ticks(3);
  const tickFmt = axisFormat(yt, lang);
  const m = { t: 10, r: 14, b: 22, l: Math.max(24, ...yt.map((v) => labelWidth(iso(tickFmt(v)), "tick"))) + 10 };
  ys.range([height - m.b, m.t]);
  const [a, b] = extent(all, (p) => p.x) as [Date, Date];
  const pad = +a === +b ? 365 * 864e5 : 0;
  const xs = scaleTime().domain([new Date(+a - pad), new Date(+b + pad)]).range([m.l, width - m.r]);
  const ln = line<SPoint>().x((p) => xs(p.x)).y((p) => ys(p.y));
  const band = area<SPoint>().x((p) => xs(p.x)).y0((p) => ys(p.lo ?? p.y)).y1((p) => ys(p.hi ?? p.y));

  // The points in time, each once, oldest first, with the period label of the first series that has it.
  const times = [...new Map(all.slice().sort((p, q) => +p.x - +q.x).map((p) => [+p.x, p.label] as const)).entries()];
  const xLabels = axis === "periods"
    ? axisLabels(times.map(([x, label]) => ({ x: xs(x), label })), width, TICK_GAP)
    : axisLabels(yearTicks(xs.domain(), times).map((d) => ({ x: xs(d), label: yearText(d.getFullYear(), lang) })), width, TICK_GAP);

  const near = hx === null ? null : times.reduce((best, [x]) => (Math.abs(xs(x) - hx) < Math.abs(xs(best) - hx) ? x : best), times[0][0]);
  const at = near === null ? [] : series.map((s, i) => ({ s, i, p: s.points.find((p) => +p.x === near) })).filter((r) => r.p);
  const tipLeft = near === null ? 0 : Math.min(Math.max(xs(near) + 10, 0), width - 170);

  return (
    <div className="chart" ref={ref}>
      <svg width={width} height={height} style={{ direction: "ltr" }} role="img" aria-label={ariaLabel}
        onPointerMove={(e) => setHx(e.clientX - e.currentTarget.getBoundingClientRect().left)} onPointerLeave={() => setHx(null)}>
        {yt.map((v) => (
          <g key={v}>
            <line x1={m.l} x2={width - m.r} y1={ys(v)} y2={ys(v)} className={v === 0 ? "grid zero" : "grid"} />
            <text x={m.l - 6} y={ys(v)} dy="0.32em" textAnchor="end" className="tick">{iso(tickFmt(v))}</text>
          </g>
        ))}
        {xLabels.map((l) => <text key={l.i} x={l.x} y={height - 6} textAnchor="middle" className="tick">{l.label}</text>)}
        {series.map((s, i) => s.points.some((p) => p.lo != null) && (
          <path key={`b${s.key}`} d={band(s.points) || ""} fill={seriesColor(i)} opacity={0.14} />
        ))}
        {series.map((s, i) => s.points.length > 1 && (
          <path key={`l${s.key}`} d={ln(s.points) || ""} fill="none" stroke={seriesColor(i)} strokeWidth={2} strokeDasharray={seriesDash(i)} strokeLinejoin="round" />
        ))}
        {series.map((s, i) => s.points.map((p) => (
          <circle key={`${s.key}${+p.x}`} cx={xs(p.x)} cy={ys(p.y)} r={s.points.length > DOTS_UP_TO ? 0 : 4} fill={seriesColor(i)} stroke="#fff" strokeWidth={2} />
        )))}
        {near !== null && (
          <g>
            <line x1={xs(near)} x2={xs(near)} y1={m.t} y2={height - m.b} className="cross" />
            {at.map(({ p, i }) => <circle key={i} cx={xs(near)} cy={ys(p!.y)} r={5} fill={seriesColor(i)} stroke="#fff" strokeWidth={2} />)}
          </g>
        )}
      </svg>
      {near !== null && at.length > 0 && (
        <div className="ctip" style={{ left: tipLeft }} aria-hidden="true">
          <b>{at[0].p!.label}</b>
          {at.map(({ s, p, i }) => (
            <span key={s.key}><i style={{ background: seriesColor(i) }} />{series.length > 1 && <em><SeriesLabel s={s} lang={lang} /></em>}{fmt(p!.y)}{p!.note ? ` ${p!.note}` : ""}</span>
          ))}
        </div>
      )}
      {series.length > 1 && (
        <ul className="clegend">
          {series.map((s, i) => <li key={s.key}><LineKey i={i} /><SeriesLabel s={s} lang={lang} /></li>)}
        </ul>
      )}
      <FiguresTable series={series} times={times} fmt={fmt} lang={lang} caption={ariaLabel} unit={unit} />
    </div>
  );
}

/** A series' name, isolated in the line; an English-only one is marked English on a Dari or Pashto page. */
function SeriesLabel({ s, lang }: { s: SSeries; lang: Lang }) {
  return s.en && lang !== "en" ? <bdi lang="en" dir="ltr">{s.label}</bdi> : <bdi>{s.label}</bdi>;
}

/** A short stretch of a series' line, with its colour and dash, for the key under a chart. */
export function LineKey({ i }: { i: number }) {
  return (
    <svg className="line-key" width="18" height="8" viewBox="0 0 18 8" aria-hidden="true">
      <line x1="1" x2="17" y1="4" y2="4" stroke={seriesColor(i)} strokeWidth="2" strokeDasharray={seriesDash(i)} />
    </svg>
  );
}

/** Every value of the chart, newest first, one column per series. */
function FiguresTable({ series, times, fmt, lang, caption, unit }: {
  series: SSeries[]; times: [number, string][]; fmt: NumFormat; lang: Lang; caption: string; unit?: ReactNode;
}) {
  return (
    <details className="nf-table">
      <summary>{t(lang, "showFigures")}</summary>
      <table className="tbl">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            <th scope="col">{t(lang, "period")}</th>
            {series.map((s) => (
              <th key={s.key} scope="col" className="num">{series.length > 1 ? <SeriesLabel s={s} lang={lang} /> : t(lang, "value")}
                {series.length === 1 && unit && <span className="unit"> ({unit})</span>}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {[...times].reverse().map(([x, label]) => (
            <tr key={x}>
              <th scope="row"><bdi dir="ltr">{label}</bdi></th>
              {series.map((s) => {
                const p = s.points.find((q) => +q.x === x);
                return (
                  <td key={s.key} className="num">
                    {p ? <>{fmt(p.y)}{p.note && <span className="chip-st"> {p.note}</span>}
                      {p.lo != null && p.hi != null && <span className="muted small"> {t(lang, "ci95", { lo: fmt(p.lo), hi: fmt(p.hi) })}</span>}</> : "–"}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

// ---------------------------------------------------------------- horizontal bars

export interface BarRow { key: string; label: ReactNode; value: number; text?: string; sub?: ReactNode; color?: string; active?: boolean }

type BarsProps = {
  rows: BarRow[]; fmt: (v: number) => string; max?: number;
  onHover?: (key: string | null) => void; onPick?: (key: string) => void; numbered?: boolean; ariaLabel: string;
  /** A hairline around each bar, for bars in the map's colours: the lightest class is near white. */
  outlined?: boolean;
  /** The language the positions of a numbered list are written in. */
  lang?: Lang;
};

/** A value below zero gets no bar: its number carries the sign, and a sliver would read as a small amount above zero. */
export function Bars({ rows, fmt, max, onHover, onPick, numbered, ariaLabel, outlined, lang = "en" }: BarsProps) {
  const top = max ?? Math.max(...rows.map((r) => r.value), 0);
  const Row = onPick ? "button" : "div";
  return (
    <ol className={`bars${numbered ? " numbered" : ""}${outlined ? " outlined" : ""}`} aria-label={ariaLabel}>
      {rows.map((r, i) => (
        <li key={r.key}>
          <Row className={`bar-row${r.active ? " active" : ""}`} {...(onPick ? { type: "button" as const, onClick: () => onPick(r.key) } : {})}
            onMouseEnter={() => onHover?.(r.key)} onMouseLeave={() => onHover?.(null)} onFocus={() => onHover?.(r.key)} onBlur={() => onHover?.(null)}>
            {numbered && <span className="bar-n">{num(i + 1, 0, lang)}</span>}
            <span className="bar-label">{r.label}{r.sub && <span className="bar-sub">{r.sub}</span>}</span>
            <span className="bar-val">{r.text ?? fmt(r.value)}</span>
            <span className="bar-track" aria-hidden="true">
              <span className="bar-fill" style={{ inlineSize: `${top > 0 && r.value >= 0 ? Math.max(0.6, (r.value / top) * 100) : 0}%`, background: r.color }} />
            </span>
          </Row>
        </li>
      ))}
    </ol>
  );
}

// ---------------------------------------------------------------- two-sided bars (age and sex)

type PairProps = { groups: { label: string; a: number; b: number }[]; aLabel: string; bLabel: string; fmt: (v: number) => string; ariaLabel: string };

export function PairBars({ groups, aLabel, bLabel, fmt, ariaLabel }: PairProps) {
  const top = Math.max(...groups.flatMap((g) => [g.a, g.b]));
  return (
    <div className="pair" role="table" aria-label={ariaLabel}>
      <div className="pair-head" role="row">
        <span role="columnheader" className="pair-a">{aLabel}</span><span role="columnheader" /><span role="columnheader" className="pair-b">{bLabel}</span>
      </div>
      {groups.map((g) => (
        <div key={g.label} className="pair-row" role="row">
          <span role="cell" className="pair-side a" title={`${aLabel} ${g.label}: ${fmt(g.a)}`}>
            <em>{fmt(g.a)}</em><i style={{ inlineSize: `${(g.a / top) * 100}%` }} />
          </span>
          <span role="rowheader" className="pair-label">{g.label}</span>
          <span role="cell" className="pair-side b" title={`${bLabel} ${g.label}: ${fmt(g.b)}`}>
            <i style={{ inlineSize: `${(g.b / top) * 100}%` }} /><em>{fmt(g.b)}</em>
          </span>
        </div>
      ))}
    </div>
  );
}

/** One tick per whole year (1 January) inside the domain. A span that holds fewer than two of them labels the points'
 *  own years instead, one per year. axisLabels thins them to fit. */
function yearTicks([d0, d1]: Date[], times: [number, string][]): Date[] {
  const first = d0.getMonth() === 0 && d0.getDate() === 1 ? d0.getFullYear() : d0.getFullYear() + 1;
  const years: Date[] = [];
  for (let y = first; y <= d1.getFullYear(); y++) years.push(new Date(y, 0, 1));
  if (years.length >= 2) return years;
  return times.map(([x]) => new Date(x)).filter((d, i, a) => i === 0 || d.getFullYear() !== a[i - 1].getFullYear());
}
