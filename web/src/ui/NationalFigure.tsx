import { useEffect, useState } from "react";
import { scaleLinear } from "d3-scale";
import { line } from "d3-shape";
import { api, type Indicator, type Lang, type Series, type SeriesPoint } from "../api";
import { axisFormat, listFormat, type NumFormat } from "../format";
import { nameOf, t } from "../i18n";
import { spanLabel, unitLabel } from "../lib";
import { isolate, LineKey, seriesColor, seriesDash, useFontsLoaded, useWidth } from "./charts";
import { fitLabels, labelWidth } from "./labelFit";
import { SourceChip } from "./SourceChip";
import { StatName } from "./StatPicker";

export type Parts = { period: string | null; parts: { disagg: string; value: number }[] };
export interface NationalSeries { series: Series | null; parts: Parts | null; error: string | null }

/** The national series of a statistic and its parts (a breakdown of the latest total). The API caches by address, so
 *  the panel and the figure over the map share one request. */
export function useNationalSeries(id: string): NationalSeries {
  const [st, setSt] = useState<NationalSeries & { id: string }>({ id, series: null, parts: null, error: null });
  useEffect(() => {
    let live = true;
    setSt({ id, series: null, parts: null, error: null });
    api.series("AF", id).then((r) => { if (live) setSt((s) => ({ ...s, series: r })); })
      .catch((e) => { if (live) setSt((s) => ({ ...s, error: String(e.message || e) })); });
    // The parts are an extra: the figure and its series stand without them.
    api.breakdown("AF", id).then((r) => { if (live) setSt((s) => ({ ...s, parts: r })); }).catch(() => undefined);
    return () => { live = false; };
  }, [id]);
  return st.id === id ? st : { series: null, parts: null, error: null };
}

/** One format for every value of a national series: the big number, the chart's labels and the table read alike. */
export const seriesFormat = (s: Series, ind: Indicator, lang: Lang): NumFormat =>
  listFormat(s.series.flatMap((x) => x.points.map((p) => p.value)), ind, lang);

/** The latest value, its unit and its period, in the series' format. */
export function Latest({ ind, lang, point, fmt }: { ind: Indicator; lang: Lang; point: SeriesPoint; fmt: NumFormat }) {
  return (
    <p className="big-num">{fmt(point.value)} <span className="unit">{unitLabel(ind.unit, lang)}</span>{" "}
      <bdi className="muted small" dir="ltr">{point.period}</bdi></p>
  );
}

/** "Source:" and a chip for each series, spanning its first to its last period. */
export function SeriesSources({ s, lang }: { s: Series; lang: Lang }) {
  if (!s.series.length) return null;
  return (
    <p className="src-line">
      <span className="src-label">{t(lang, "source")}:</span>
      {s.series.map((x) => <SourceChip key={x.dataset_id} lang={lang} tierWord
        p={{ dataset_id: x.dataset_id, dataset: x.dataset, source: x.source, tier: x.tier, period: spanLabel(x.points[0]?.period, x.points.at(-1)?.period),
          period_start: x.points[0]?.start, period_end: x.points.at(-1)?.end ?? "", estimate_type: x.points.at(-1)?.estimate_type ?? "",
          confidence: "", status: x.points.at(-1)?.status ?? "verified" }} />)}
    </p>
  );
}

type FigureProps = {
  ind: Indicator; lang: Lang;
  /** Over the map on desktop, with its own title and a Hide button; in the bottom sheet on phones, under the panel's title. */
  overlay?: boolean; onHide?: () => void;
};

/** A national-only statistic as a figure: the latest value, a large chart, the source and the table of figures. The map
 *  has nothing to shade, so this takes its place. Nothing is drawn for a period the source does not give. */
export function NationalFigure({ ind, lang, overlay = false, onHide }: FigureProps) {
  const { series: s, error } = useNationalSeries(ind.indicator_id);
  const first = s?.series[0];
  const last = first?.points.at(-1);
  const fmt = s ? seriesFormat(s, ind, lang) : listFormat([], ind, lang);
  const name = nameOf(ind, lang);
  const many = (first?.points.length ?? 0) > 1;
  const body = (
    <>
      {error && <p className="error" role="alert">{error}</p>}
      {!s && !error && <div className="skeleton nf-skel" />}
      {last && <Latest ind={ind} lang={lang} point={last} fmt={fmt} />}
      {s && many && <FigureChart series={s.series} fmt={fmt} lang={lang} height={overlay ? 240 : 180}
        label={t(lang, "figLabel", { name, from: first!.points[0].period, to: last!.period })} />}
      {s && <SeriesSources s={s} lang={lang} />}
      <p className="note">{t(lang, "nationalOnly")}</p>
      {s && many && <FiguresTable s={s} ind={ind} lang={lang} fmt={fmt} />}
    </>
  );
  if (!overlay) return <div className="nat-inline">{body}</div>;
  return (
    <section className="nat-fig" aria-labelledby="nf-title">
      <div className="nf-head">
        <h2 id="nf-title" className="nf-title" tabIndex={-1}><StatName ind={ind} lang={lang} /></h2>
        <button type="button" className="btn" onClick={onHide}>{t(lang, "hideFig")}</button>
      </div>
      {body}
    </section>
  );
}

/** Every value of every series, newest first, for keyboard and screen-reader users (the chart is a picture). */
function FiguresTable({ s, ind, lang, fmt }: { s: Series; ind: Indicator; lang: Lang; fmt: NumFormat }) {
  const unit = unitLabel(ind.unit, lang);
  return (
    <details className="nf-table">
      <summary>{t(lang, "showFigures")}</summary>
      {s.series.map((x) => (
        <table key={x.dataset_id} className="tbl">
          {s.series.length > 1 && <caption>{x.source}</caption>}
          <thead><tr><th scope="col">{t(lang, "period")}</th><th scope="col" className="num">{t(lang, "value")} <span className="unit">({unit})</span></th></tr></thead>
          <tbody>
            {[...x.points].reverse().map((p) => (
              <tr key={p.period}>
                <th scope="row"><bdi dir="ltr">{p.period}</bdi></th>
                <td className="num">{fmt(p.value)}{p.status !== "verified" && <span className="chip-st"> {t(lang, p.status)}</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ))}
    </details>
  );
}

const TICK_PX = 11;
const VALUE_PX = 12;
const GAP_PX = 10;
/** Up to this many points, every point carries its value and its period; a longer series is thinned. */
const LABEL_ALL = 5;

/** A large line chart of one statistic's national series. Each point sits at the middle of its period and the axis
 *  reads the periods' own labels ("2023-24"), thinned evenly to fit and always keeping the first and the last. The y
 *  axis has one number format; the values on the points share the series' format. Drawn left to right. */
function FigureChart({ series, fmt, lang, height, label }: {
  series: Series["series"]; fmt: NumFormat; lang: Lang; height: number; label: string;
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  useFontsLoaded();
  const iso = isolate(lang);
  const tickW = (s: string) => labelWidth(s, "tick");
  const valueW = (s: string) => labelWidth(s, "nf-val");
  const mid = (p: SeriesPoint) => (Date.parse(p.start) + Date.parse(p.end)) / 2;
  const main = series[0].points;
  const few = main.length <= LABEL_ALL;
  const all = series.flatMap((x) => x.points);
  const lo = Math.min(...all.map((p) => p.value)), hi = Math.max(...all.map((p) => p.value));
  const span = hi - lo || Math.abs(hi) || 1;
  const ys0 = scaleLinear().domain([lo - span * 0.1, hi + span * 0.1]);
  if (!few) ys0.nice(4);
  const yTicks = few ? [] : ys0.ticks(4);
  const tickFmt = axisFormat(yTicks, lang);
  const half = (p: SeriesPoint) => Math.max(tickW(p.period), few ? valueW(iso(fmt(p.value))) : 0) / 2;
  const m = {
    t: VALUE_PX + 12, b: TICK_PX + 12,
    l: few ? half(main[0]) + 2 : Math.max(...yTicks.map((v) => tickW(iso(tickFmt(v))))) + 10,
    r: Math.max(half(main[main.length - 1]), few ? 0 : valueW(iso(fmt(main[main.length - 1].value))) / 2) + 2,
  };
  const x0 = Math.min(...all.map(mid)), x1 = Math.max(...all.map(mid));
  const xs = scaleLinear().domain([x0, x1 > x0 ? x1 : x0 + 1]).range([m.l, width - m.r]);
  const ys = ys0.range([height - m.b, m.t]);
  const path = line<SeriesPoint>().x((p) => xs(mid(p))).y((p) => ys(p.value));

  // The period labels: each centred under its point but kept inside the drawing. The first and the last always stay
  // (fitLabels takes the first slot by its start edge and the last by its end edge).
  const boxes = main.map((p) => {
    const w = tickW(p.period), x = Math.min(Math.max(xs(mid(p)), w / 2), width - w / 2);
    return { x, w };
  });
  const keep = new Set(fitLabels(boxes.map((b, i) => ({ x: i === 0 ? b.x - b.w / 2 : i === boxes.length - 1 ? b.x + b.w / 2 : b.x, width: b.w })), GAP_PX));
  return (
    <div className="chart nf-chart" ref={ref}>
      <svg width={width} height={height} style={{ direction: "ltr" }} role="img" aria-label={label}>
        {yTicks.map((v) => (
          <g key={v}>
            <line x1={m.l} x2={width - m.r} y1={ys(v)} y2={ys(v)} className={v === 0 ? "grid zero" : "grid"} />
            <text x={m.l - 6} y={ys(v)} dy="0.32em" textAnchor="end" className="tick">{iso(tickFmt(v))}</text>
          </g>
        ))}
        {few && <line x1={m.l} x2={width - m.r} y1={height - m.b} y2={height - m.b} className="grid" />}
        {main.map((p, i) => keep.has(i) && (
          <text key={p.period} x={boxes[i].x} y={height - 6} textAnchor="middle" className="tick">{p.period}</text>
        ))}
        {series.map((x, i) => x.points.length > 1 && (
          <path key={x.dataset_id} d={path(x.points) || ""} fill="none" stroke={seriesColor(i)} strokeWidth={2}
            strokeDasharray={seriesDash(i)} strokeLinejoin="round" />
        ))}
        {series.map((x, i) => x.points.map((p, k) => (few || k === x.points.length - 1) && (
          <circle key={`${x.dataset_id}${p.period}`} cx={xs(mid(p))} cy={ys(p.value)} r={4}
            fill={p.status === "verified" ? seriesColor(i) : "#fff"} stroke={p.status === "verified" ? "#fff" : seriesColor(i)} strokeWidth={2} />
        )))}
        {main.map((p, k) => (few || k === main.length - 1) && (
          <text key={`v${p.period}`} x={few ? boxes[k].x : xs(mid(p))} y={ys(p.value) - 9} className="nf-val"
            textAnchor={few ? "middle" : "end"}>{iso(fmt(p.value))}</text>
        ))}
      </svg>
      {series.length > 1 && (
        <ul className="clegend">{series.map((x, i) => <li key={x.dataset_id}><LineKey i={i} />{x.source}</li>)}</ul>
      )}
    </div>
  );
}
