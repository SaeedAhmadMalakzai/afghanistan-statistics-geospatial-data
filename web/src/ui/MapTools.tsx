import { useEffect, useRef, type ReactNode } from "react";
import type { Lang } from "../api";
import { num } from "../format";
import { t } from "../i18n";

type Props = {
  lang: Lang; mobile: boolean; count: number; open: boolean; onToggle: () => void; onClose: () => void; onWholeCountry: () => void;
  /** The layer list. On desktop it opens in a popover; on phones the button opens it in the sheet instead. */
  layers: ReactNode;
};

/** The two buttons on the map: the layer list and a reset to the whole country. The map style lives in the layer list. */
export function MapTools({ lang, mobile, count, open, onToggle, onClose, onWholeCountry, layers }: Props) {
  const wrap = useRef<HTMLDivElement>(null);
  const btn = useRef<HTMLButtonElement>(null);
  const popover = open && !mobile;

  // Escape and a click outside close the popover. Focus goes back to the button unless the reader clicked elsewhere.
  useEffect(() => {
    if (!popover) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      e.preventDefault();
      onClose();
      btn.current?.focus();
    };
    const onDown = (e: PointerEvent) => {
      if (wrap.current?.contains(e.target as Node)) return;
      const hadFocus = wrap.current?.contains(document.activeElement);
      onClose();
      if (hadFocus) btn.current?.focus({ preventScroll: true });
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onDown);
    return () => { document.removeEventListener("keydown", onKey); document.removeEventListener("pointerdown", onDown); };
  }, [popover, onClose]);

  return (
    <div className="map-tools" ref={wrap}>
      <button ref={btn} type="button" className={`btn on-map${open ? " on" : ""}`} aria-expanded={open}
        aria-controls={mobile ? "panel-body" : "layers-pop"} onClick={onToggle}>
        {t(lang, "layers")}
        {/* The badge is only a number; the name says what it counts ("Layers (1 on)"). */}
        {count > 0 && <><span className="badge" aria-hidden="true">{num(count, 0, lang)}</span><span className="sr-only">{t(lang, "layersOn", { n: num(count, 0, lang) })}</span></>}
      </button>
      {/* Right after its button, so Tab goes from Layers into the list before it reaches Whole country. It is positioned
          absolutely (styles.css), so its place here does not move the buttons. */}
      {popover && <div id="layers-pop" className="layers-pop">{layers}</div>}
      <button type="button" className="btn on-map" onClick={onWholeCountry}>
        <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round">
          <path d="M1.5 5V1.5H5M9 1.5h3.5V5M12.5 9v3.5H9M5 12.5H1.5V9" />
        </svg>
        {t(lang, "wholeCountry")}
      </button>
    </div>
  );
}
