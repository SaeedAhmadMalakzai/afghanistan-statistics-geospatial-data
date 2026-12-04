import type { Lang, Meta } from "../api";
import { num } from "../format";
import { t } from "../i18n";
import { START_MAPS, startName } from "../startMaps";
import { Credit } from "./SiteFooter";

type Props = { lang: Lang; meta: Meta; mobile: boolean; onStart: (id: string) => void };

/** The front door, at the top of the statistic view until the reader chooses something: on phones the site's name and
 *  credit (the header is not there), one sentence from the live counts, and the start maps. */
export function Intro({ lang, meta, mobile, onStart }: Props) {
  const c = meta.counts;
  const byId = new Map(meta.indicators.map((i) => [i.indicator_id, i]));
  const maps = START_MAPS.flatMap((m) => { const ind = byId.get(m.id); return ind ? [{ ...m, ind }] : []; });
  const counted = [c.provinces, c.districts, c.sources_used].every((v) => Number(v) > 0);
  return (
    <section className="intro" aria-labelledby="intro-start">
      {mobile && (
        <div className="intro-name">
          <p className="intro-site">{t(lang, "siteName")}</p>
          <p className="intro-credit"><Credit lang={lang} /></p>
        </div>
      )}
      {counted && (
        <p className="intro-line">
          {t(lang, "introLine", { p: num(Number(c.provinces), 0, lang), d: num(Number(c.districts), 0, lang), s: num(Number(c.sources_used), 0, lang) })}
        </p>
      )}
      <h2 id="intro-start" className="intro-h">{t(lang, "startWith")}</h2>
      <ul className="start-maps">
        {maps.map((m) => (
          <li key={m.id}><button type="button" className="start-map" onClick={() => onStart(m.id)}>{startName(m.ind, m.key, lang)}</button></li>
        ))}
      </ul>
    </section>
  );
}

