import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import type { Lang } from "../api";
import { isRtl, t } from "../i18n";
import { PANEL_KEY, PANEL_MIN, clampPanel, panelDefault, panelMax, readStored, stepPanel, widthFromPointer } from "../panelWidth";

const ROOT_VAR = "--side-user";

function stored(): number | null {
  try {
    return readStored(window.localStorage.getItem(PANEL_KEY));
  } catch {
    return null;   // storage is blocked (private mode): the default split is used
  }
}

/** The reader's own panel width, kept across visits; null is the default split. It is written to the root as
 *  --side-user, which styles.css holds within the window, so the statistic picker (a portal on the body) follows too.
 *  A layout effect, so a kept width is in place before the first paint and before the map is made (map/MapView.tsx
 *  makes it in a passive effect): the map library ignores the first size change it is told of, and a width applied
 *  just after the map was made would leave the map drawn at the default split's size. */
export function usePanelWidth(): [number | null, (w: number | null) => void] {
  const [width, setWidth] = useState<number | null>(stored);
  useLayoutEffect(() => {
    const root = document.documentElement;
    if (width === null) root.style.removeProperty(ROOT_VAR);
    else root.style.setProperty(ROOT_VAR, `${width}px`);
    try {
      if (width === null) window.localStorage.removeItem(PANEL_KEY);
      else window.localStorage.setItem(PANEL_KEY, String(width));
    } catch {
      // storage is blocked: the width still holds for this visit
    }
  }, [width]);
  return [width, setWidth];
}

type Props = { lang: Lang; width: number | null; setWidth: (w: number | null) => void };

/** The line between the data panel and the map. Drag it, or use the arrow keys, to give the figures or the map more
 *  room; a double click or Enter returns to the default split. While it is dragged only the root's custom property
 *  changes, so the page follows the pointer without a render per move. */
export function PanelDivider({ lang, width, setWidth }: Props) {
  const [viewport, setViewport] = useState(() => window.innerWidth);
  useEffect(() => {
    const onResize = () => setViewport(window.innerWidth);
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);
  const rtl = isRtl(lang);
  const now = clampPanel(width ?? panelDefault(viewport), viewport);
  const drag = useRef<{ live: number; moved: boolean } | null>(null);

  const handlePointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    drag.current = { live: now, moved: false };
    document.documentElement.classList.add("resizing");
  };
  const handlePointerMove = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (!d) return;
    const next = clampPanel(widthFromPointer(e.clientX, window.innerWidth, rtl), window.innerWidth);
    if (next === d.live) return;
    d.live = next;
    d.moved = true;
    document.documentElement.style.setProperty(ROOT_VAR, `${next}px`);
  };
  const handlePointerEnd = () => {
    const d = drag.current;
    if (!d) return;
    drag.current = null;
    document.documentElement.classList.remove("resizing");
    if (d.moved) setWidth(d.live);   // a plain click keeps the default split, which follows the window
  };
  const handleKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    // The arrow that points at the map widens the panel: right in English, left in Dari and Pashto.
    const wider = rtl ? "ArrowLeft" : "ArrowRight", narrower = rtl ? "ArrowRight" : "ArrowLeft";
    if (e.key === wider) setWidth(stepPanel(now, 1, viewport));
    else if (e.key === narrower) setWidth(stepPanel(now, -1, viewport));
    else if (e.key === "Home") setWidth(PANEL_MIN);
    else if (e.key === "End") setWidth(panelMax(viewport));
    else if (e.key === "Enter") setWidth(null);
    else return;
    e.preventDefault();
  };

  return (
    <div className="panel-divider" role="separator" tabIndex={0} aria-orientation="vertical" aria-controls="panel-body"
      aria-label={t(lang, "resizePanel")} aria-valuemin={PANEL_MIN} aria-valuemax={panelMax(viewport)} aria-valuenow={now}
      title={t(lang, "resizePanelHint")}
      onPointerDown={handlePointerDown} onPointerMove={handlePointerMove} onPointerUp={handlePointerEnd}
      onPointerCancel={handlePointerEnd} onLostPointerCapture={handlePointerEnd}
      onDoubleClick={() => setWidth(null)} onKeyDown={handleKeyDown}>
      <span className="grip" aria-hidden="true" />
    </div>
  );
}
