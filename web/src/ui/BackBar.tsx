import type { Ref } from "react";
import type { Lang } from "../api";
import { t } from "../i18n";

type Props = { lang: Lang; name: string; onBack: () => void; ref?: Ref<HTMLButtonElement> };

/** The top of every view but the statistic: one step back, named after where it leads. Escape does the same, except that
 *  it first closes an open comparison finder, which this button steps over (App.tsx, back). */
export function BackBar({ lang, name, onBack, ref }: Props) {
  return (
    <div className="back-bar">
      <button ref={ref} type="button" className="back-btn" onClick={onBack}>
        {/* points to the inline start; styles.css mirrors it in right-to-left pages */}
        <svg className="chev" width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
          <path d="M10 3.5 5.5 8l4.5 4.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        <span className="back-label">{name ? <Named lang={lang} name={name} /> : t(lang, "back")}</span>
      </button>
    </div>
  );
}

/** "Back to {name}", with the name isolated: a place or statistic name may be in another script than the sentence. A
 *  statistic with no Dari or Pashto name yet comes in English, and is marked so. */
function Named({ lang, name }: { lang: Lang; name: string }) {
  const [before, after = ""] = t(lang, "backTo").split("{name}");
  const english = lang !== "en" && !ARABIC_SCRIPT.test(name);
  return <>{before}<bdi lang={english ? "en" : undefined}>{name}</bdi>{after}</>;
}

const ARABIC_SCRIPT = /[\u0600-\u06FF]/;
