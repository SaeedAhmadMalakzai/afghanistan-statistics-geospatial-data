import { useMemo, useState } from "react";
import type { Choropleth, LabelProps, Lang } from "../api";
import { compactList, listFormat, num } from "../format";
import { nameOf, t } from "../i18n";
import { highlightStore, unitLabel, type Classes } from "../lib";
import { isolate, useFontsLoaded, useWidth } from "./charts";
import { fitLabels, labelWidth } from "./labelFit";

type Props = {
  ch: Choropleth; cls: Classes; lang: Lang;
  /** The small key over the map (MapLegend): no mark per place, no live readout, as wide as its box (200px, less on a
   *  narrow phone). */
  compact?: boolean;
  names?: Record<string, LabelProps>; selected?: string | null; onPick?: (id: string) => void;
};

/** The compact key's width before it is measured (its box on desktop), and the least it is drawn at. */
const COMPACT_W = 200;
const COMPACT_MIN = 100;
const LABEL_PX = 11;
const LABEL_GAP = 8;
const BAR_H = 8;
/** The marks above the bar: each place a small square, places with nearly the same value stacked this far apart, up to
 *  this many high. The drawing is only as tall as its highest stack, so there is no empty band above the bar. */
const MARK_STEP = 4;
const MARK_MAX = 6;
/** The most decimals the labels take beyond the statistic's own, to tell neighbouring values apart. */
const MORE_DECIMALS = 3;

/** The colour classes as equal steps, drawn left to right in every language, with the value at each join between two
 *  colours, the lowest at the start and the highest at the end. The full legend adds one mark per place above the bar. */
export function Legend({ ch, cls, lang, compact = false, names = {}, selected = null, onPick }: Props) {
  const [ref, width] = useWidth<HTMLDivElement>(compact ? { initial: COMPACT_W, min: COMPACT_MIN } : undefined);
  useFontsLoaded();
  const [hot, setHot] = useState<string | null>(null);
  // The readout of a hovered place reads as the ranking and the tooltip do.
  const listFmt = useMemo(() => listFormat(Object.values(ch.values), ch.indicator, lang), [ch, lang]);
  const ind = ch.indicator;
  const anyProv = Object.values(ch.status).some((s) => s === "provisional");
  const anyUnv = Object.values(ch.status).some((s) => s === "unverified");
  const n = cls.ramp.length, seg = (width - 2) / n;

  const { marks, top } = useMemo(() => {
    if (cls.ipc || compact) return { marks: [], top: 0 };
    const lo = ch.stats.min ?? 0, hi = ch.stats.max ?? 1;
    const bounds = [lo, ...cls.breaks, hi];
    const stack = new Map<number, number>();
    const placed = Object.entries(ch.values).sort((a, b) => a[1] - b[1]).map(([id, v]) => {
      const k = cls.classOf(v);
      const a = bounds[k], b = bounds[k + 1];
      const f = b > a ? (v - a) / (b - a) : 0.5;
      const x = 1 + k * seg + Math.min(1, Math.max(0, f)) * seg;
      const bin = Math.round(x / 4);
      const h = Math.min(stack.get(bin) ?? 0, MARK_MAX);
      stack.set(bin, (stack.get(bin) ?? 0) + 1);
      return { id, v, x, h };
    });
    const high = placed.reduce((m, p) => Math.max(m, p.h), 0);
    // The lowest row sits just above the bar; the highest at the top of the drawing.
    const base = 2 + high * MARK_STEP;
    return { marks: placed.map((p) => ({ ...p, y: base - p.h * MARK_STEP })), top: placed.length ? base + 6 : 0 };
  }, [ch, cls, seg, compact]);

  if (cls.ipc) {
    return (
      <div className={`legend${compact ? " compact" : ""}`}>
        <ul className="ipc-keys">
          {cls.ramp.map((c, i) => <li key={c}><i style={{ background: c }} />{num(i + 1, 0, lang)} {t(lang, `ipc${i + 1}`)}</li>)}
        </ul>
        <StatusNote prov={anyProv} unv={anyUnv} lang={lang} />
      </div>
    );
  }

  // The value at each join, and the period's lowest and highest at the ends. With one colour scale for several periods
  // (the time slider) a period can lie inside the scale's first or last step; its end value would then read out of
  // order with the join beside it, so that end goes unlabelled.
  const lo = ch.stats.min, hi = ch.stats.max;
  const joins = cls.breaks.map((v, i) => ({ v, x: 1 + (i + 1) * seg - 1, anchor: "middle" as const }));
  const ticks = [
    ...(lo !== null && (!joins.length || lo <= joins[0].v) ? [{ v: lo, x: 1, anchor: "start" as const }] : []),
    ...joins,
    ...(hi !== null && (!joins.length || hi >= joins[joins.length - 1].v) ? [{ v: hi, x: 1 + n * seg - 2, anchor: "end" as const }] : []),
  ];
  // The legend's labels take the compact variant of the list format (format.ts, compactList): a few short labels on a
  // narrow bar, every one with the same significant digits. Where two neighbouring values that differ would read the same ("0.0" and "0.0" for a share whose colours split at
  // 0.001 and 0.002), the whole list takes more decimals, up to MORE_DECIMALS more, so the key shows where each colour
  // starts and every label keeps one format.
  const values = ticks.map((k) => k.v);
  const collides = (f: (v: number) => string) => ticks.some((k, j) => j > 0 && k.v !== ticks[j - 1].v && f(k.v) === f(ticks[j - 1].v));
  let fmt = compactList(values, ind.decimals, ind.unit_type, lang);
  for (let extra = 1; extra <= MORE_DECIMALS && collides(fmt); extra++) fmt = compactList(values, ind.decimals + extra, ind.unit_type, lang);
  const labels = ticks.map((k) => fmt(k.v));
  // A label that reads the same as the one beside it would say nothing new, so it goes unlabelled: an end equal to the
  // join next to it ("1" and "1" when the first step holds only the lowest value), or a join equal to the join before it
  // (values closer together than even the extra decimals can tell apart).
  const repeats = (i: number) => {
    if (ticks[i].anchor === "middle") return ticks[i - 1]?.anchor === "middle" && labels[i] === labels[i - 1];
    const j = ticks[i].anchor === "start" ? i + 1 : i - 1;
    return ticks[j]?.anchor === "middle" && labels[i] === labels[j];
  };
  const shown = ticks.map((_, i) => i).filter((i) => !repeats(i));
  const iso = isolate(lang);
  const kept = fitLabels(shown.map((i) => ({ x: ticks[i].x, width: labelWidth(iso(labels[i]), "ltick") })), LABEL_GAP).map((k) => shown[k]);

  const barY = compact ? 0 : Math.max(top, 4);
  const labelY = barY + BAR_H + LABEL_PX + 3;
  const hotMark = marks.find((m) => m.id === (hot ?? selected));
  const name = nameOf(ind, lang);
  const words = endWords(ind.unit, ind.unit_type, lang);
  return (
    <div className={`legend${compact ? " compact" : ""}`} ref={ref}>
      {!compact && (
        <div className="legend-readout" aria-live="polite">
          {hotMark && <><b>{labelOf(names[hotMark.id], lang)}</b> {listFmt(hotMark.v)}</>}
        </div>
      )}
      <svg width={width} height={labelY + 4} style={{ direction: "ltr" }} role="img"
        aria-label={t(lang, "legendLabel", { name, lo: lo === null ? "" : fmt(lo), hi: hi === null ? "" : fmt(hi) })}
        onPointerLeave={compact ? undefined : () => { setHot(null); highlightStore.set(null); }}>
        {marks.map((m) => (
          <rect key={m.id} x={m.x - 1.5} y={m.y} width={3} height={3} rx={1}
            className={`lmark${m.id === selected ? " sel" : ""}${m.id === hot ? " hot" : ""}`}
            onPointerEnter={() => { setHot(m.id); highlightStore.set(m.id); }}
            onClick={() => onPick?.(m.id)} />
        ))}
        {cls.ramp.map((c, i) => <rect key={c + i} x={1 + i * seg} y={barY} width={seg - 2} height={BAR_H} rx={i === 0 || i === n - 1 ? 3 : 0} fill={c} />)}
        {hotMark && <line x1={hotMark.x} x2={hotMark.x} y1={barY - 3} y2={barY + BAR_H + 3} className="lcursor" />}
        {kept.map((i) => <text key={i} x={ticks[i].x} y={labelY} className="ltick" textAnchor={ticks[i].anchor}>{iso(labels[i])}</text>)}
      </svg>
      {words && (
        <div className="legend-ends" style={{ inlineSize: width }}>
          <span dir="auto">{words[0]}</span><span dir="auto">{words[1]}</span>
        </div>
      )}
      <StatusNote prov={anyProv} unv={anyUnv} lang={lang} />
    </div>
  );
}

/** The plain words under the two ends: "Fewer people" and "More people" for a count, "Lower" and "Higher" otherwise. A
 *  count whose unit has no Dari or Pashto word yet takes "Lower" and "Higher" too, so the line stays in one language. */
function endWords(unit: string, unitType: string, lang: Lang): [string, string] {
  const u = unitLabel(unit, lang);
  if (unitType === "count" && (lang === "en" || u !== unit)) return [t(lang, "fewerOf", { u }), t(lang, "moreOf", { u })];
  return [t(lang, "lower"), t(lang, "higher")];
}

function StatusNote({ prov, unv, lang }: { prov: boolean; unv: boolean; lang: Lang }) {
  if (!prov && !unv) return null;
  return (
    <p className="note status-note">
      {prov && <span><i className="sw hatch" />{t(lang, "provisional")}</span>}
      {unv && <span><i className="sw dots" />{t(lang, "unverified")}</span>}
    </p>
  );
}

export function labelOf(l: LabelProps | undefined, lang: Lang): string {
  if (!l) return "";
  if (lang === "prs") return l.prs || l.en;
  if (lang === "ps") return l.ps || l.prs || l.en;
  return l.en;
}
