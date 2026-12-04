import type { ReactNode } from "react";
import type { Lang, Meta } from "../api";
import { PUBLIC_SITE } from "../config";
import { dateShort, num } from "../format";
import { t } from "../i18n";

/** The developer's name is written in Latin letters in every language. */
export const DEVELOPER = "Saeed Malakzai";

/** "Developed by {name}" with the Latin name isolated, so it keeps its own direction inside Dari and Pashto text. */
export function Credit({ lang }: { lang: Lang }): ReactNode {
  const [before, after = ""] = t(lang, "creditBy").split("{name}");
  return <>{before}<bdi lang="en">{DEVELOPER}</bdi>{after}</>;
}

type Props = {
  lang: Lang; meta: Meta | null; onAbout: () => void; onAdmin: () => void;
  /** The draft-translation note in Dari and Pashto. The About page says it in its own text, so it leaves it out here. */
  translationNote?: boolean;
};

/** One footer for the end of the map panel and of every page. It renders without the counts when they did not load. */
export function SiteFooter({ lang, meta, onAbout, onAdmin, translationNote = true }: Props) {
  const c = meta?.counts;
  const reviews = Number(c?.open_reviews ?? 0);
  const aboutHref = `?page=about${lang === "en" ? "" : `&lang=${lang}`}`;
  return (
    <footer className="site-foot">
      {c && (
        <p>
          {t(lang, "footCounts", { n: num(Number(c.observations), 0, lang), s: num(Number(c.sources_used ?? c.sources), 0, lang) })}{" "}
          {t(lang, "footChanged", { date: dateShort(String(c.last_changed)) })}
        </p>
      )}
      <p>{t(lang, "footIndependent")}</p>
      <p>
        <Credit lang={lang} />{lang === "en" ? ". " : "، "}
        <a href={aboutHref} onClick={(e) => { e.preventDefault(); onAbout(); }}>{t(lang, "aboutLink")}</a>
      </p>
      {!PUBLIC_SITE && reviews > 0 && (
        <p><button type="button" className="link-btn" onClick={onAdmin}>{t(lang, "reviewQueue")}: {num(reviews, 0, lang)}</button></p>
      )}
      {translationNote && lang !== "en" && <p>{t(lang, "translationNote")}</p>}
    </footer>
  );
}
