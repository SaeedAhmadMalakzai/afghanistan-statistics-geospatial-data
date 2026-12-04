import type { Lang } from "../api";
import { PUBLIC_SITE } from "../config";
import { t } from "../i18n";
import type { Page } from "../lib";
import { segKeys } from "./segKeys";

export const HTML_LANG: Record<Lang, string> = { en: "en", prs: "fa-AF", ps: "ps-AF" };
const LANG_NAME: Record<Lang, string> = { en: "EN", prs: "دری", ps: "پښتو" };

/** The pages in the order the nav lists them; Admin exists only in the local build. */
const NAV: { page: Page; key: string }[] = [
  { page: "map", key: "map" }, { page: "sources", key: "navSources" }, { page: "coverage", key: "navCoverage" }, { page: "about", key: "navAbout" },
  ...(PUBLIC_SITE ? [] : [{ page: "admin" as Page, key: "admin" }]),
];

/** Contour rings: the name means "map". Drawn once on load. */
export function Mark() {
  return (
    <svg className="mark" width="26" height="26" viewBox="0 0 26 26" aria-hidden="true">
      <path d="M13 2.5c5.6 0 10.6 3.7 10.3 9.6-.3 6.3-5.2 11.5-10.8 11.4C6.9 23.4 2.6 19 2.8 13 3 7 7.4 2.5 13 2.5Z" />
      <path d="M13.2 6.6c3.6 0 6.4 2.4 6.1 5.9-.3 3.9-3.3 6.8-6.7 6.7-3.5-.1-5.9-2.8-5.7-6.3.2-3.6 2.7-6.3 6.3-6.3Z" />
      <path d="M13.4 10.4c1.7 0 2.7 1 2.6 2.4-.1 1.6-1.4 2.8-2.9 2.7-1.5 0-2.4-1.2-2.3-2.6.1-1.5 1.1-2.5 2.6-2.5Z" />
    </svg>
  );
}

/** The site's mark, linking home. `full` adds the two-line name beside it. */
export function Wordmark({ lang, onHome, full = true }: { lang: Lang; onHome: () => void; full?: boolean }) {
  return (
    // The name starts with the words on screen (WCAG 2.5.3), which in English read "&" where siteName says "and".
    <a className="wordmark" href="/" onClick={(e) => { e.preventDefault(); onHome(); }}
      aria-label={`${full ? `${t(lang, "siteName1")} ${t(lang, "siteName2")}` : t(lang, "siteName")}, ${t(lang, "home")}`}>
      <Mark />
      {full && <span className="wm-name"><span>{t(lang, "siteName1")}</span><span>{t(lang, "siteName2")}</span></span>}
    </a>
  );
}

export function LangSwitch({ lang, setLang }: { lang: Lang; setLang: (l: Lang) => void }) {
  return (
    <div className="seg tiny langs" role="radiogroup" onKeyDown={segKeys} aria-label={t(lang, "lang")}>
      {(["en", "prs", "ps"] as Lang[]).map((l) => (
        <button key={l} type="button" role="radio" aria-checked={lang === l} onClick={() => setLang(l)} lang={HTML_LANG[l]}>{LANG_NAME[l]}</button>
      ))}
    </div>
  );
}

export function SiteNav({ lang, page, goto }: { lang: Lang; page: Page; goto: (p: Page) => void }) {
  return (
    <nav className="nav" aria-label={t(lang, "navLabel")}>
      {NAV.map((n) => (
        <button key={n.page} type="button" aria-current={page === n.page ? "page" : undefined} onClick={() => goto(n.page)}>{t(lang, n.key)}</button>
      ))}
    </nav>
  );
}

/** The desktop header: the wordmark and the languages on one row, the pages under them. */
export function SiteHeader({ lang, setLang, page, goto, onHome }: { lang: Lang; setLang: (l: Lang) => void; page: Page; goto: (p: Page) => void; onHome: () => void }) {
  return (
    <header className="brand">
      <div className="brand-row">
        <Wordmark lang={lang} onHome={onHome} />
        <LangSwitch lang={lang} setLang={setLang} />
      </div>
      <SiteNav lang={lang} page={page} goto={goto} />
    </header>
  );
}
