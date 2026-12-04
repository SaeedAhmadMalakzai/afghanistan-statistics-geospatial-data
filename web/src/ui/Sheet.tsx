import { useCallback, useLayoutEffect, useRef, useState, type RefObject } from "react";
import type { Lang } from "../api";
import { t } from "../i18n";
import { prefersReducedMotion } from "../lib";

/** The bottom sheet's three heights on phones: the title row, half the screen, and all of it under the top bar. */
export type SheetHeight = "peek" | "half" | "full";
const STEPS: SheetHeight[] = ["peek", "half", "full"];
export const PEEK_PX = 140;
const GAP_PX = 8;            // the strip of map left between the top bar and a full sheet
const TAP_PX = 6;            // a pointer that moves less than this is a tap
const FLICK_PX_PER_MS = 0.5; // a release faster than this goes one step in its direction

const topBarBottom = () => document.querySelector(".topbar")?.getBoundingClientRect().bottom ?? 56;

/** A height in pixels, as styles.css draws it from `data-sheet`. */
export function sheetPx(h: SheetHeight): number {
  const vh = window.innerHeight;
  return h === "peek" ? PEEK_PX : h === "half" ? vh / 2 : vh - topBarBottom() - GAP_PX;
}

/** The sheet's height, and a setter that animates the change by its transform only (the height itself jumps). */
export function useSheet(ref: RefObject<HTMLElement | null>, enabled: boolean) {
  const [height, setHeight] = useState<SheetHeight>("half");
  const current = useRef(height);
  const from = useRef<number | null>(null);

  /** `fromVisible`: how tall the sheet looked when the change began (after a drag, where the finger left it). */
  const set = useCallback((next: SheetHeight, fromVisible?: number) => {
    const el = ref.current;
    if (next === current.current) {
      if (el) { el.style.transition = prefersReducedMotion() ? "none" : "transform 0.2s var(--ease)"; el.style.transform = ""; }
      return;
    }
    from.current = enabled && el ? fromVisible ?? el.getBoundingClientRect().height : null;
    current.current = next;
    setHeight(next);
  }, [ref, enabled]);

  useLayoutEffect(() => {
    const el = ref.current, f = from.current;
    from.current = null;
    if (!el || f === null) return;
    el.style.transition = "none";
    const to = el.getBoundingClientRect().height;
    if (prefersReducedMotion() || Math.abs(to - f) < 1) { el.style.transform = ""; return; }
    el.style.transform = `translateY(${to - f}px)`;
    void el.getBoundingClientRect();   // apply the start position before the transition begins
    el.style.transition = "transform 0.24s var(--ease)";
    el.style.transform = "";
  }, [height, ref]);

  /** Opening a place, a result or a view lifts a sheet at its lowest height to half. Nothing lowers it on its own. */
  const raise = useCallback(() => { if (enabled && current.current === "peek") set("half"); }, [enabled, set]);
  return { height, set, raise };
}

type HandleProps = { lang: Lang; height: SheetHeight; set: (h: SheetHeight, fromVisible?: number) => void; sheet: RefObject<HTMLElement | null>; controls: string };

/** The grip at the top of the sheet. A tap cycles the heights (the single-pointer alternative to dragging), a drag moves
 *  the sheet while the pointer is down and then snaps it, and the arrow keys, Home and End step through the heights. */
export function SheetHandle({ lang, height, set, sheet, controls }: HandleProps) {
  const drag = useRef<{ y: number; t: number; h: number; moved: boolean } | null>(null);
  const dragged = useRef(false);
  const i = STEPS.indexOf(height);
  const visibleAt = (startH: number, dy: number) => Math.min(sheetPx("full"), Math.max(PEEK_PX, startH - dy));

  return (
    <button type="button" className="sheet-handle" aria-expanded={height === "full"} aria-controls={controls}
      aria-label={t(lang, height === "full" ? "collapsePanel" : "expandPanel")}
      onClick={(e) => {
        // A mouse drag ends in a click, which must not also cycle the height. A finger drag ends without one, so the flag
        // is cleared again on the next press; Enter and Space (detail 0) always act.
        const afterDrag = dragged.current && e.detail > 0;
        dragged.current = false;
        if (afterDrag) return;
        set(STEPS[(i + 1) % STEPS.length]);
      }}
      onKeyDown={(e) => {
        const to = e.key === "ArrowUp" ? Math.min(2, i + 1) : e.key === "ArrowDown" ? Math.max(0, i - 1)
          : e.key === "Home" ? 0 : e.key === "End" ? 2 : null;
        if (to === null) return;
        e.preventDefault();
        set(STEPS[to]);
      }}
      onPointerDown={(e) => {
        dragged.current = false;
        if (e.button !== 0 || !sheet.current) return;
        e.currentTarget.setPointerCapture(e.pointerId);
        drag.current = { y: e.clientY, t: performance.now(), h: sheet.current.getBoundingClientRect().height, moved: false };
      }}
      onPointerMove={(e) => {
        const d = drag.current, el = sheet.current;
        if (!d || !el) return;
        const dy = e.clientY - d.y;
        if (!d.moved && Math.abs(dy) < TAP_PX) return;
        d.moved = true;
        el.style.transition = "none";
        el.style.transform = `translateY(${d.h - visibleAt(d.h, dy)}px)`;
      }}
      onPointerUp={(e) => {
        const d = drag.current;
        drag.current = null;
        if (!d?.moved) return;
        dragged.current = true;
        const dy = e.clientY - d.y, v = dy / Math.max(1, performance.now() - d.t);
        const seen = visibleAt(d.h, dy);
        let to: number;
        if (Math.abs(v) > FLICK_PX_PER_MS) to = v < 0 ? Math.min(2, i + 1) : Math.max(0, i - 1);
        else to = STEPS.map((s, k) => [k, Math.abs(sheetPx(s) - seen)] as const).sort((a, b) => a[1] - b[1])[0][0];
        set(STEPS[to], seen);
      }}
      onPointerCancel={() => {
        drag.current = null;
        set(height);   // the same height: just settle back
      }}>
      <span className="grip" aria-hidden="true" />
    </button>
  );
}
