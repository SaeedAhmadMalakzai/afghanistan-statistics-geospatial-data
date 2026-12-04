import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import type { Lang } from "../api";
import { t } from "../i18n";
import type { Page } from "../lib";
import { Credit } from "./SiteFooter";
import { LangSwitch, SiteNav, Wordmark } from "./SiteHeader";

type Props = { lang: Lang; setLang: (l: Lang) => void; page: Page; goto: (p: Page) => void; onHome: () => void; search: ReactNode };

/** Phones: one fixed row above the map and the sheet. The mark links home, the search box sits in the middle, and the
 *  Menu button discloses the languages, the pages and the credit. */
export function PhoneTopBar({ lang, setLang, page, goto, onHome, search }: Props) {
  const [open, setOpen] = useState(false);
  const btn = useRef<HTMLButtonElement>(null);
  const id = useId();

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      e.preventDefault();
      setOpen(false);
      btn.current?.focus();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <header className="topbar">
      <Wordmark lang={lang} onHome={() => { setOpen(false); onHome(); }} full={false} />
      <div className="topbar-search">{search}</div>
      <button ref={btn} type="button" className="menu-btn" aria-expanded={open} aria-controls={id} aria-label={t(lang, "menu")}
        onClick={() => setOpen((o) => !o)}>
        <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
          <path d="M3 5.5h14M3 10h14M3 14.5h14" />
        </svg>
      </button>
      {/* A clear layer over the map and the sheet while the menu is open: a tap outside only closes the menu, so it does
          not also open the place under the finger. It closes on click, after the whole tap, so nothing below sees it. */}
      {open && <div className="menu-scrim" aria-hidden="true" onClick={() => setOpen(false)} />}
      <div id={id} className="phone-menu" hidden={!open}>
        <LangSwitch lang={lang} setLang={setLang} />
        <SiteNav lang={lang} page={page} goto={(p) => { setOpen(false); if (p === page) btn.current?.focus(); goto(p); }} />
        <p className="phone-credit"><Credit lang={lang} /></p>
      </div>
    </header>
  );
}
