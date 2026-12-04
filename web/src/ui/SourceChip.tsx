import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import type { Lang, Provenance } from "../api";
import { dateShort } from "../format";
import { t } from "../i18n";
import { shortSource } from "../lib";
import { chipPeriod, confidenceWord, estimateWord, tierWord } from "../sourceWords";

type Props = {
  p: Provenance | null | undefined; lang: Lang;
  /** Leave the period out of the chip (a row that states the period in its own words). */
  compact?: boolean;
  /** Add the short tier word after the chip ("GSIA 2026-27 Government"), where the chip stands alone in a source line.
   *  Dense lists leave it out; the record the chip opens always states the tier in full. */
  tierWord?: boolean;
  /** Told when the record opens and closes, so a floating holder (the map's key) can lift itself above what covers it. */
  onOpenChange?: (open: boolean) => void;
};

/** Every number carries this chip: publisher, period, status. It opens the full record as a small dialog, which takes
 *  focus when it opens and hands it back to the chip when it closes with Escape. */
export function SourceChip({ p, lang, compact, tierWord: withTier, onOpenChange }: Props) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const wrap = useRef<HTMLSpanElement>(null);
  const chip = useRef<HTMLButtonElement>(null);
  const pop = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      e.preventDefault();
      setOpen(false);
      chip.current?.focus();
    };
    // A press outside closes the record and leaves focus where the reader pressed. Focus that was in the record and
    // lands nowhere (a press on plain text, or a button the browser does not focus on click) goes back to the chip.
    // A press on the map only closes the record: the click it ends in does not also pick the place under it, and focus
    // goes back to the chip, as after Escape.
    const onDown = (e: MouseEvent) => {
      if (!wrap.current || wrap.current.contains(e.target as Node)) return;
      const hadFocus = wrap.current.contains(document.activeElement);
      const onMap = e.target instanceof Element && e.target.closest(MAP_CANVAS) !== null;
      setOpen(false);
      if (onMap) swallowNextClick();
      if (hadFocus) {
        setTimeout(() => {
          if (onMap || !document.activeElement || document.activeElement === document.body) chip.current?.focus({ preventScroll: true });
        }, 0);
      }
    };
    // A window that changes size (a phone turned) measures the record again.
    const onResize = () => { if (pop.current) keepInside(pop.current); };
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onDown);
    window.addEventListener("resize", onResize);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onDown);
      window.removeEventListener("resize", onResize);
    };
  }, [open]);

  useEffect(() => {
    if (!open || !onOpenChange) return undefined;
    onOpenChange(true);
    return () => onOpenChange(false);
  }, [open, onOpenChange]);

  // The record is kept inside what would clip it (see keepInside), and focus moves into it as it opens, so a keyboard
  // or screen-reader user lands on what was opened.
  useLayoutEffect(() => {
    const el = pop.current;
    if (!open || !el) return;
    keepInside(el);
    el.focus({ preventScroll: true });
  }, [open]);

  if (!p) return null;
  const tier = p.tier ?? 0;
  const label = shortSource(p.dataset_id);
  const period = compact ? null : chipPeriod(label, p.period);
  return (
    <>
      <span className="chip-wrap" ref={wrap}
        onBlur={(e) => {
          if (!open) return;
          const to = e.relatedTarget as Node | null;
          if (to) { if (!wrap.current?.contains(to)) setOpen(false); return; }
          // Focus with no new target has either left the page (Tab past the record's last link) or gone with the
          // window (another app). Close in the first case only: then it no longer rests inside the chip.
          setTimeout(() => { if (wrap.current && !wrap.current.contains(document.activeElement)) setOpen(false); }, 0);
        }}>
        <button type="button" ref={chip} className={`chip st-${p.status}`} aria-expanded={open} aria-controls={id}
          // With the record open, the press keeps focus where it is: a browser that does not focus a button on a click
          // (Safari, Firefox on macOS) would otherwise blur the record shut, and the click would open it again.
          onMouseDown={(e) => { if (open) e.preventDefault(); }}
          onClick={(e) => {
            e.stopPropagation();
            if (open) chip.current?.focus({ preventScroll: true });   // closing: focus goes back to the chip in every browser
            setOpen(!open);
          }}
          title={`${p.dataset ?? p.dataset_id}, ${tierWord(tier, lang)}`}>
          <span className="chip-src" lang={lang === "en" ? undefined : "en"}>{label}</span>
          {period && <bdi className="chip-per" dir="ltr" lang={lang === "en" ? undefined : "en"}>{period}</bdi>}
          {p.status !== "verified" && <span className="chip-st">{t(lang, p.status)}</span>}
        </button>
        {open && (
          <span className="pop" id={id} role="dialog" aria-label={t(lang, "source")} tabIndex={-1} ref={pop}>
            {/* The records are in English only: each run is marked so, and isolated so it keeps its order in a Dari or Pashto line. */}
            <strong className="pop-title"><bdi lang="en">{p.dataset ?? p.dataset_id}</bdi></strong>
            <span className="pop-org"><bdi lang="en">{p.source}{p.organization && p.organization !== p.source ? `, ${p.organization}` : ""}</bdi></span>
            <dl className="pop-dl">
              {tier > 0 && <><dt>{t(lang, "tier")}</dt><dd>{tierWord(tier, lang)}</dd></>}
              {p.period && <><dt>{t(lang, "period")}</dt><dd><bdi dir="ltr">{p.period}</bdi>{p.period_start && <> <bdi className="muted" dir="ltr">(<span className="nowrap">{p.period_start}</span> → <span className="nowrap">{p.period_end}</span>)</bdi></>}</dd></>}
              <dt>{t(lang, "status")}</dt><dd>{t(lang, p.status)}</dd>
              <dt>{t(lang, "estimate")}</dt><dd>{estimateWord(p.estimate_type, lang)}</dd>
              {p.confidence && <><dt>{t(lang, "confidence")}</dt><dd>{confidenceWord(p.confidence, lang)}</dd></>}
              {p.published && <><dt>{t(lang, "published")}</dt><dd>{dateShort(p.published)}</dd></>}
              {p.ingested && <><dt>{t(lang, "ingested")}</dt><dd>{dateShort(p.ingested)}</dd></>}
              {p.verified && <><dt>{t(lang, "verifiedOn")}</dt><dd>{dateShort(p.verified)}</dd></>}
            </dl>
            {p.methodology && <span className="pop-p"><b>{t(lang, "method")}.</b> <bdi lang="en">{p.methodology}</bdi></span>}
            {p.notes && <span className="pop-p"><bdi lang="en">{p.notes}</bdi></span>}
            {p.caveats && <span className="pop-p"><b>{t(lang, "caveats")}.</b> <bdi lang="en">{p.caveats}</bdi></span>}
            {p.boundary_basis && <span className="pop-p muted"><bdi lang="en">{p.boundary_basis}</bdi></span>}
            {p.url && safeUrl(p.url) && (
              <a className="pop-link" href={safeUrl(p.url)} target="_blank" rel="noopener noreferrer">{t(lang, "openSource")}</a>
            )}
          </span>
        )}
      </span>
      {withTier && tier > 0 && <>{" "}<span className="chip-tier">{tierWord(tier, lang, true)}</span></>}
    </>
  );
}

/** Space kept between the record and the edge of the panel or window it opens in. */
const EDGE = 8;
/** Space between the chip and its record (`.pop` sits 28px from the 24px chip's top, or its bottom when it opens up). */
const GAP = 4;
/** The least height a held record keeps, so it stays readable on a short screen. */
const MIN_BLOCK = 120;
/** The map's drawing surface: a press there that closes a record does nothing else. */
const MAP_CANVAS = ".maplibregl-canvas";

/** Stop the click that ends the current press, so the press only closes the record. The guard goes once the button
 *  is released (the click, if any, comes in the same task as the release). */
function swallowNextClick() {
  const stop = (e: MouseEvent) => { e.stopPropagation(); e.preventDefault(); };
  const done = () => setTimeout(() => window.removeEventListener("click", stop, true), 0);
  window.addEventListener("click", stop, { capture: true, once: true });
  window.addEventListener("mouseup", done, { capture: true, once: true });
}

/** Keep a record inside what would clip it: its scrolling panel, the national figure, or the window.
 *  Sideways, it is shifted back inside. Downwards, in this order:
 *  1. it opens below the chip when it fits there;
 *  2. above the chip when it fits there;
 *  3. in a panel that scrolls, the panel is scrolled to show as much of it as keeps the chip in sight, and the record
 *     stays at full length: the rest is reached by scrolling the panel, from on top of the record as well;
 *  4. otherwise (over the map, or a panel that cannot scroll that far, such as part of a phone sheet below the screen)
 *     it ends at the bottom of what it opens in and scrolls on its own (`pop-held`). */
function keepInside(el: HTMLElement) {
  el.style.translate = "";
  el.style.maxBlockSize = "";
  el.classList.remove("pop-up", "pop-held");
  let box: DOMRect = new DOMRect(0, 0, window.innerWidth, window.innerHeight);
  let scroller: HTMLElement | null = null;
  for (let a = el.parentElement; a; a = a.parentElement) {
    const cs = getComputedStyle(a);
    if (cs.overflowX !== "visible") {
      box = a.getBoundingClientRect();
      if (cs.overflowY === "auto" || cs.overflowY === "scroll") scroller = a;
      break;
    }
  }
  const r = el.getBoundingClientRect();
  let dx = 0;
  if (r.right > box.right - EDGE) dx = box.right - EDGE - r.right;
  if (r.left + dx < box.left + EDGE) dx = box.left + EDGE - r.left;
  if (dx) el.style.translate = `${Math.round(dx)}px 0`;

  // The opening animation starts the record a few pixels up: measure where it comes to rest.
  const moved = getComputedStyle(el).transform;
  let top = r.top - (moved && moved !== "none" ? new DOMMatrixReadOnly(moved).m42 : 0);
  const height = r.height;
  const limit = Math.min(box.bottom, window.innerHeight);
  // A bar held at the top of the panel (the place view's Back) covers what scrolls under it.
  let viewTop = Math.max(box.top, 0) + EDGE;
  for (const k of scroller ? Array.from(scroller.children) : []) {
    if (getComputedStyle(k).position !== "sticky") continue;
    const kr = k.getBoundingClientRect();
    if (kr.top <= box.top + 1) viewTop = Math.max(viewTop, kr.bottom + EDGE);
  }
  const viewBottom = limit - EDGE;
  if (top + height <= viewBottom) return;

  const anchor = el.parentElement;
  const chipTop = anchor ? anchor.getBoundingClientRect().top : top;
  if (chipTop - GAP - height >= viewTop) { el.classList.add("pop-up"); return; }

  if (scroller) {
    const want = Math.min(top + height - viewBottom, chipTop - viewTop);
    if (want > 0) {
      const before = scroller.scrollTop;
      scroller.scrollTop = before + want;
      const by = scroller.scrollTop - before;
      top -= by;
    }
    const rest = scroller.scrollHeight - scroller.clientHeight - scroller.scrollTop;
    if (top + height - limit <= rest + 1) return;
  }
  el.style.maxBlockSize = `${Math.max(MIN_BLOCK, Math.floor(viewBottom - top))}px`;
  el.classList.add("pop-held");
}

export function safeUrl(u: string): string | undefined {
  try {
    const x = new URL(u);
    return x.protocol === "https:" || x.protocol === "http:" ? u : undefined;
  } catch { return undefined; }
}
