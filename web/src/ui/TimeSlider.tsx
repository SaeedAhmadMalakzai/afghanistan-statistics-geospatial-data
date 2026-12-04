import { useEffect, useMemo, useRef, useState } from "react";
import type { Choropleth, Lang } from "../api";
import { num } from "../format";
import { t } from "../i18n";

type Period = Choropleth["alternatives"][number];
const STEP_MS = 1400;

/** The periods of one source on a line spaced by their dates, so uneven gaps show as uneven. It moves within one
 *  source only: another source's figures are picked in the list of sources, never mixed into the same run. Playing
 *  steps once the map shows the period before, and stops at the last one. That every period shares one colour scale is
 *  said under "How to read this map" (StatPanel). */
export function TimeSlider({ lang, periods, current, loading, onPick }: {
  lang: Lang; periods: Period[]; current: string; loading: boolean; onPick: (period: string) => void;
}) {
  const list = useMemo(() => periods.map((p) => ({ label: p.period_label, at: Date.parse(p.period_start || "") }))
    .filter((p) => Number.isFinite(p.at)).sort((a, b) => a.at - b.at), [periods]);
  const [playing, setPlaying] = useState(false);
  const pick = useRef(onPick);   // the parent passes a new function each render; the timer must not restart for it
  pick.current = onPick;
  // Play on the last period starts again from the first. The parent loads that period after this render, so until the
  // map shows it the run waits rather than stopping at the last period; if the load ends on another period, it stops.
  const restart = useRef<{ from: string; to: string; loaded: boolean } | null>(null);
  const i = list.findIndex((p) => p.label === current);
  const next = i >= 0 && i < list.length - 1 ? list[i + 1].label : null;
  useEffect(() => {
    const r = restart.current;
    if (!playing) { restart.current = null; return; }
    if (r) {
      if (loading) { r.loaded = true; return; }
      if (current !== r.to) {
        if (r.loaded || current !== r.from) { restart.current = null; setPlaying(false); }
        return;
      }
      restart.current = null;
    }
    if (loading) return;
    if (!next) { setPlaying(false); return; }
    const id = window.setTimeout(() => pick.current(next), STEP_MS);
    return () => window.clearTimeout(id);
  }, [playing, loading, next, current]);
  if (list.length < 2 || i < 0) return null;
  const t0 = list[0].at, t1 = list[list.length - 1].at;
  const pos = (x: number) => `${t1 > t0 ? ((x - t0) / (t1 - t0)) * 100 : 0}%`;
  const go = (k: number) => { setPlaying(false); const j = Math.max(0, Math.min(list.length - 1, k)); if (j !== i) onPick(list[j].label); };
  const nearest = (x: number) => list.reduce((best, p, j) => (Math.abs(p.at - x) < Math.abs(list[best].at - x) ? j : best), 0);
  return (
    <div className="timeline">
      <div className="row gap between baseline">
        <span className="tl-now"><bdi className="tl-per">{list[i].label}</bdi> <span className="muted small">{t(lang, "periodOf", { i: num(i + 1, 0, lang), n: num(list.length, 0, lang) })}</span></span>
        <button type="button" className="btn" aria-pressed={playing}
          onClick={() => {
            if (playing) { setPlaying(false); return; }
            if (i === list.length - 1) { restart.current = { from: current, to: list[0].label, loaded: false }; onPick(list[0].label); }
            setPlaying(true);
          }}>
          {t(lang, playing ? "pause" : "play")}
        </button>
      </div>
      <div className="tl-track">
        <input type="range" min={t0} max={t1} step="any" value={list[i].at} aria-label={t(lang, "period")} aria-valuetext={list[i].label}
          onChange={(e) => go(nearest(Number(e.target.value)))}
          onKeyDown={(e) => {
            // Each arrow moves one period, not one millisecond; in right-to-left pages the line runs from the right.
            const back = document.documentElement.dir === "rtl" ? "ArrowRight" : "ArrowLeft";
            const fwd = back === "ArrowLeft" ? "ArrowRight" : "ArrowLeft";
            const d = { [fwd]: 1, ArrowUp: 1, [back]: -1, ArrowDown: -1 }[e.key];
            if (e.key === "Home" || e.key === "End") { e.preventDefault(); go(e.key === "Home" ? 0 : list.length - 1); }
            else if (d) { e.preventDefault(); go(i + d); }
          }} />
        <div className="tl-ticks" aria-hidden="true">
          {list.map((p) => <i key={p.label} className={p.label === current ? "on" : undefined} style={{ insetInlineStart: pos(p.at) }} />)}
        </div>
        {/* The first and last periods, each only where it is not the one shown above: the period is written once. */}
        <div className="tl-ends" aria-hidden="true">
          <bdi>{i > 0 ? list[0].label : ""}</bdi><bdi>{i < list.length - 1 ? list[list.length - 1].label : ""}</bdi>
        </div>
      </div>
    </div>
  );
}
