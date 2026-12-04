// The split between the data panel and the map on desktop. The panel takes just under half the window by default; the
// reader can drag the divider (ui/PanelDivider.tsx) and that width is kept. styles.css holds the same numbers in its
// --side rule, which is what lays the page out: change both together.

/** The panel is never narrower than this (its width before the split layout). */
export const PANEL_MIN = 372;
/** The map keeps at least this much, whatever the reader drags. */
export const MAP_MIN = 400;
/** The default share of the window, and where it stops growing on a very wide screen. */
const DEFAULT_SHARE = 0.48;
const DEFAULT_MAX = 800;
/** One press of an arrow key on the divider. */
export const PANEL_STEP = 32;
/** localStorage key of the reader's own width. */
export const PANEL_KEY = "panel-width";
/** Nothing wider than this is believed when read back from storage. */
const STORED_MAX = 4000;

/** The widest the panel may be in a window this wide. */
export const panelMax = (viewport: number): number => Math.max(PANEL_MIN, viewport - MAP_MIN);

/** Held between the two limits, in whole pixels. */
export const clampPanel = (px: number, viewport: number): number =>
  Math.round(Math.min(Math.max(px, PANEL_MIN), panelMax(viewport)));

/** The width the panel has until the reader chooses one. */
export const panelDefault = (viewport: number): number =>
  clampPanel(Math.min(viewport * DEFAULT_SHARE, DEFAULT_MAX), viewport);

/** The panel's width for a pointer at clientX. The panel sits at the inline start, which is the right in Dari and Pashto. */
export const widthFromPointer = (clientX: number, viewport: number, rtl: boolean): number =>
  rtl ? viewport - clientX : clientX;

/** One arrow-key step wider (1) or narrower (-1). */
export const stepPanel = (px: number, dir: 1 | -1, viewport: number): number =>
  clampPanel(px + dir * PANEL_STEP, viewport);

/** A width read back from storage, or null when there is none or it is not a believable number. */
export function readStored(raw: string | null): number | null {
  if (!raw) return null;
  const n = Number(raw);
  if (!Number.isFinite(n) || n < PANEL_MIN || n > STORED_MAX) return null;
  return Math.round(n);
}
