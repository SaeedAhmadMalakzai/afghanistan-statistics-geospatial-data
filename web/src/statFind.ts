// Finding a statistic by what the reader types: pure, so it can be tested under Node (tests/statistic.test.ts).
import type { Lang } from "./api";

/** The fields of a statistic that the search looks at. */
export interface Findable { indicator_id: string; domain: string; name_en: string; name_prs?: string | null; name_ps?: string | null }

/** One spelling for the letters keyboards type differently: Arabic and Persian yeh and kaf, Pashto and Persian gaf.
 *  The zero-width non-joiner is dropped, so "می‌شود" and "میشود" match. */
export function foldText(s: string): string {
  return s.normalize("NFC").toLocaleLowerCase().replace(/‌/g, "")
    .replace(/[يى]/g, "ی").replace(/ك/g, "ک").replace(/ګ/g, "گ");
}

/** Any letter of the Arabic script (Dari and Pashto, with the presentation forms). */
const ARABIC_SCRIPT = /[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]/;

/** The order of statistic names in a list. On a Dari or Pashto page the names already in that language come first and
 *  the names still in English after them, each group in the page's alphabetical order. Browsers without Pashto collation
 *  fall back to an order that puts Latin letters first, which Dari does not, so the grouping does not rely on it. */
export function nameOrder(lang: Lang, collator: Intl.Collator): (a: string, b: string) => number {
  const inEnglish = (s: string) => (lang !== "en" && !ARABIC_SCRIPT.test(s) ? 1 : 0);
  return (a, b) => inEnglish(a) - inEnglish(b) || collator.compare(a, b);
}

const nameIn = (i: Findable, lang: Lang) => (lang === "prs" ? i.name_prs : lang === "ps" ? i.name_ps || i.name_prs : null) ?? "";

/** The statistics whose name (in the page's language or in English), id or topic name holds every word typed. */
export function findStats<T extends Findable>(list: T[], query: string, lang: Lang, topic: (domain: string) => { en: string; here: string }): T[] {
  const words = foldText(query).split(/\s+/).filter(Boolean);
  if (!words.length) return list;
  return list.filter((i) => {
    const tp = topic(i.domain);
    const text = foldText([nameIn(i, lang), i.name_en, i.indicator_id, tp.here, tp.en].join(" "));
    return words.every((w) => text.includes(w));
  });
}
