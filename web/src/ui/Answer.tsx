import type { AskAnswer, Lang } from "../api";
import { t } from "../i18n";
import { shortSource } from "../lib";
import { tierWord } from "../sourceWords";
import { English } from "./English";
import { HTML_LANG } from "./SiteHeader";
import { safeUrl } from "./SourceChip";

/** In a Dari or Pashto answer, the runs that must keep their left-to-right order: Latin names, with a bracketed Latin part
 *  ("General Statistics and Information Authority (formerly NSIA)") or the number a letter labels ("M۷٫۵", a magnitude),
 *  and periods and dates in Latin digits ("2024-25", "2023-10-07"), which an Arabic-script sentence would otherwise turn
 *  round ("25-2024") and which do not break across lines. Mixed in ui/English.tsx does the first for other text. */
const PIECE = "(?:[A-Za-z0-9&'’-]|\\.(?=[A-Za-z0-9]))*";
const WORD = `[A-Za-z0-9]${PIECE}`;
const LTR_RUN = new RegExp(`([A-Za-z]${PIECE}[۰-۹٫٬]*(?: (?:\\([A-Za-z]${PIECE}(?: ${WORD})*\\)|${WORD}))*|\\d+(?:[-–/]\\d+)+)`);

function AnswerText({ lang, text }: { lang: Lang; text: string }) {
  if (lang === "en") return <>{text}</>;
  // split() with a capture group alternates: text, run, text, ... The pieces never reorder, so their place is a key.
  return <>{text.split(LTR_RUN).map((part, i) => (i % 2
    ? /[A-Za-z]/.test(part) ? <bdi key={i} dir="ltr" lang={/[۰-۹]/.test(part) ? undefined : "en"}>{part}</bdi>
      : <bdi key={i} dir="ltr" className="nowrap">{part}</bdi>
    : part))}</>;
}

/** An answer from the question service: its text, then the datasets every figure in it comes from. The service answers
 *  only from the site's database; no model writes the numbers. Used above the search results and in the answer view. */
export function AnswerBody({ lang, a }: { lang: Lang; a: AskAnswer }) {
  // An answer still in the language it was asked in (the page's language changed and asking again failed) says so.
  const other = a.lang !== lang ? HTML_LANG[a.lang] : undefined;
  return (
    <>
      <p className="ans-text" dir="auto" lang={other}><AnswerText lang={a.lang} text={a.answer} /></p>
      {a.citations.length > 0 && (
        <ul className="ans-cites" aria-label={t(lang, "citations")}>
          {a.citations.map((c) => {
            const url = safeUrl(c.url);
            return (
              <li key={c.dataset_id}>
                {/* The publisher as the source chips name it, then the dataset (its record's own English title). */}
                <span className="cite-src" lang={lang === "en" ? undefined : "en"}>{shortSource(c.dataset_id)}</span>
                <span className="cite-body">
                  {url
                    ? <a className="cite-ds" href={url} target="_blank" rel="noopener noreferrer"><English lang={lang}>{c.dataset}</English></a>
                    : <English lang={lang}>{c.dataset}</English>}
                  {c.tier > 0 && <>{" "}<span className="chip-tier">{tierWord(c.tier, lang, true)}</span></>}
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </>
  );
}

type ViewProps = { lang: Lang; q: string; a: AskAnswer };

/** The answer view: the question as the reader typed it and the answer, at the head of the panel, after "Show on the map".
 *  The statistic view stays under it (App.tsx), so a ranking's list is right below. */
export function AnswerView({ lang, q, a }: ViewProps) {
  return (
    <section className="answer-view" aria-labelledby="answer-q">
      <h2 id="answer-q" className="answer-q" dir="auto">{q}</h2>
      <AnswerBody lang={lang} a={a} />
    </section>
  );
}
