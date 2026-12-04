import { format, precisionFixed, precisionPrefix } from "d3-format";
import type { Lang } from "./api";

/** A number written for the reader: one function per list, so every figure in it reads the same way. */
export type NumFormat = (v: number) => string;

/** Lists whose largest figure is under this are written in full ("6,387,702"); from it up, in millions or billions. */
export const FULL_BELOW = 1e7;
/** Axes are round numbers, so they take a scale word sooner: "200k", not "200,000". */
const AXIS_FULL_BELOW = 1e5;
/** The scales a prefixed list or axis can take, the largest first, with their words in Dari and Pashto (drafts). */
const SCALES: { at: number; en: string; prs: string; ps: string }[] = [
  { at: 1e9, en: "B", prs: "میلیارد", ps: "میلیارده" }, { at: 1e6, en: "M", prs: "میلیون", ps: "میلیونه" },
  { at: 1e3, en: "k", prs: "هزار", ps: "زره" },
];
/** After a scale word a list keeps this many decimals ("44.86M"), and one more when its smallest figure would read 0. */
const PREFIX_DECIMALS = 2;

const cache = new Map<string, NumFormat>();
const cached = (key: string, make: () => NumFormat): NumFormat => {
  let f = cache.get(key);
  if (!f) cache.set(key, (f = make()));
  return f;
};

/** Above this a double has no decimals left to round. */
const ROUND_LIMIT = 1e15;

/** `v` rounded to `d` decimals the way it is written (half away from zero), as Intl rounds the Dari and Pashto figures:
 *  26.45 gives 26.5. d3, like toFixed, rounds the binary double (26.4499...) and would give 26.4, so the same figure
 *  would read differently by language. */
export function roundDecimal(v: number, d: number): number {
  if (!Number.isFinite(v) || Math.abs(v) >= ROUND_LIMIT) return v;
  const [digits, exp] = String(Math.abs(v)).split("e");
  const r = Math.round(Number(`${digits}e${Number(exp || 0) + d}`));
  return Math.sign(v) * Number(`${r}e${-d}`);
}

/** Grouped digits with exactly `decimals` decimals, in the reader's digits. The same in every language: Dari and Pashto
 *  keep trailing zeros too, so "۱۲٫۵۰" stands next to "۱۲٫۳۴" as "12.50" does next to "12.34". */
function fixed(decimals: number, lang: Lang): NumFormat {
  const d = Math.max(0, Math.min(20, Math.round(decimals)));
  return cached(`f${d}${lang === "en" ? "en" : "fa"}`, () => {
    if (lang === "en") {
      const f = format(`,.${d}f`);
      return (v) => f(roundDecimal(v, d));
    }
    const f = new Intl.NumberFormat("fa-AF", { minimumFractionDigits: d, maximumFractionDigits: d });
    return (v) => f.format(v);
  });
}

/** Every figure divided by one scale and written with its word: "44.86M", "۴۴٫۸۶ میلیون". */
function scaled(at: number, decimals: number, lang: Lang): NumFormat {
  const s = SCALES.find((x) => x.at === at)!;
  return cached(`s${at}_${decimals}${lang}`, () => {
    // The same division and rounding in every language; English writes the scale as a letter ("44.86M").
    const n = fixed(decimals, lang);
    if (lang === "en") return (v) => `${n(v / at)}${s.en}`;
    const word = s[lang];
    return (v) => `${n(v / at)} ${word}`;
  });
}

const finite = (values: readonly number[]) => values.filter((v) => Number.isFinite(v)).map(Math.abs);

/** One format for a whole list of figures of one statistic (a ranking, a tooltip, a place's values, a chart's labels).
 *  Under ten million at its largest, every figure is written in full with the statistic's own decimals; from ten million
 *  up, every figure takes the same scale (millions or billions) and two decimals, so a list never mixes "706,226" with
 *  "6.39M". A list of one is a figure on its own. */
export function listFormat(values: readonly number[], ind: { decimals: number }, lang: Lang): NumFormat {
  const abs = finite(values);
  const top = abs.length ? Math.max(...abs) : 0;
  if (top < FULL_BELOW) return fixed(ind.decimals, lang);
  const at = top >= 1e9 ? 1e9 : 1e6;
  const small = Math.min(...abs.filter((v) => v > 0));
  // A figure that would read as zero ("0.00M" for 3,000) gets one more decimal, the whole list with it.
  const more = small / at < 0.5 * 10 ** -PREFIX_DECIMALS ? 1 : 0;
  return scaled(at, PREFIX_DECIMALS + more, lang);
}

/** A figure standing alone: the list rule for a list of one. "–" when there is none. */
export function value(v: number | null | undefined, ind: { decimals: number }, lang: Lang = "en"): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "–";
  return listFormat([v], ind, lang)(v);
}

/** One format for the ticks of a chart's axis: as many decimals as the step between ticks needs, and from a hundred
 *  thousand up one scale word for every tick ("0", "2M", "4M"; never "0", "2,000,000", "4M"). */
export function axisFormat(ticks: readonly number[], lang: Lang): NumFormat {
  const abs = finite(ticks);
  const top = abs.length ? Math.max(...abs) : 0;
  const sorted = [...ticks].filter(Number.isFinite).sort((a, b) => a - b);
  const step = sorted.length > 1 ? sorted[1] - sorted[0] : top || 1;
  if (top < AXIS_FULL_BELOW) return fixed(precisionFixed(step), lang);
  const at = SCALES.find((x) => top >= x.at)!.at;
  const f = scaled(at, precisionPrefix(step, at), lang), zero = fixed(0, lang);
  // The zero line reads "0", not "0M".
  return (v) => (v === 0 ? zero(0) : f(v));
}

export function num(v: number | null | undefined, decimals = 0, lang: Lang = "en"): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "–";
  return fixed(decimals, lang)(v);
}

const fa = new Intl.NumberFormat("fa-AF", { maximumFractionDigits: 2 });
const grp0 = format(",.0f");

/** Thousands as "k", millions and billions with two decimals, each figure on its own. Kept for the funders' records
 *  (ProjectList); statistics use listFormat, so a list never mixes scales. */
export function compact(v: number | null | undefined, lang: Lang = "en"): string {
  if (v === null || v === undefined) return "–";
  const a = Math.abs(v);
  if (lang !== "en") {
    if (a >= 1e9) return `${fa.format(+(v / 1e9).toFixed(2))} ${lang === "ps" ? "میلیارده" : "میلیارد"}`;
    if (a >= 1e6) return `${fa.format(+(v / 1e6).toFixed(2))} ${lang === "ps" ? "میلیونه" : "میلیون"}`;
    return fa.format(Math.round(v));
  }
  if (a >= 1e9) return `${(v / 1e9).toFixed(2)}B`;
  if (a >= 1e6) return `${(v / 1e6).toFixed(2)}M`;
  if (a >= 1e4) return `${(v / 1e3).toFixed(0)}k`;
  return grp0(v);
}

const SIG3 = new Intl.NumberFormat("fa-AF", { minimumSignificantDigits: 3, maximumSignificantDigits: 3 });
const enSig3 = format(".3s");

/** The compact variant of listFormat, for the labels of a legend, where a few short labels share a narrow bar. A list
 *  whose largest value is under 10,000 is written in full with the statistic's own decimals, the same number of them on
 *  every label and in every language. Otherwise every label from a thousand up gets three significant digits and a
 *  scale (k, M, B in English, words in Dari and Pashto); a whole count under a thousand stays whole. */
export function compactList(values: number[], decimals: number, unitType: string, lang: Lang): NumFormat {
  const top = Math.max(0, ...finite(values));
  const full = fixed(decimals, lang);
  if (top < 1e4) return full;
  return (v: number) => {
    const a = Math.abs(v);
    if (a < 1e3) return unitType === "count" ? full(Math.round(v)) : full(v);
    if (lang === "en") return enSig3(v).replace("G", "B").replace("−", "-");
    const w = SCALES.find((x) => a >= x.at)!;
    return `${SIG3.format(v / w.at)} ${w[lang]}`;
  };
}

export function ordinal(n: number, lang: Lang = "en"): string {
  if (lang !== "en") return `${fa.format(n)}${lang === "ps" ? "م" : "م"}`;
  const s = ["th", "st", "nd", "rd"], v = n % 100;
  return n + (s[(v - 20) % 10] || s[v] || s[0]);
}

/** Gregorian month names in Pashto (CLDR), for browsers that ship without Pashto date data (Chrome among them). */
const PS_MONTHS = ["جنوري", "فبروري", "مارچ", "اپریل", "مۍ", "جون", "جولای", "اګست", "سپتمبر", "اکتوبر", "نومبر", "دسمبر"];
/** Gregorian month names in Dari (CLDR fa-AF). Chrome's day-month-year pattern for fa-AF comes out in English order with
 *  a Latin comma ("نومبر ۲۹, ۲۰۲۶"), so Dari dates are written by hand in CLDR's own order: "۲۹ نومبر ۲۰۲۶". */
const PRS_MONTHS = ["جنوری", "فبروری", "مارچ", "اپریل", "می", "جون", "جولای", "اگست", "سپتمبر", "اکتوبر", "نومبر", "دسمبر"];
const faDigits = new Intl.NumberFormat("fa-AF", { useGrouping: false });

/** A calendar year in the reader's digits, ungrouped ("2026", "۲۰۲۶"), as the dates write it. */
export const yearText = (y: number, lang: Lang): string => (lang === "en" ? String(y) : faDigits.format(y));

export function dateShort(iso: string | null | undefined): string {
  if (!iso) return "–";
  const d = new Date(iso);
  if (Number.isNaN(+d)) return "–";
  // Gregorian in every language, so dates line up with the sources' own period labels.
  const lang = document.documentElement.lang;
  if (lang.startsWith("fa")) return `${faDigits.format(d.getDate())} ${PRS_MONTHS[d.getMonth()]} ${faDigits.format(d.getFullYear())}`;
  const loc = lang.startsWith("ps") ? `${lang}-u-ca-gregory` : "en-GB";
  // Without Pashto data the browser would fall back to English; write it in CLDR's Pashto order (year, month, day).
  if (lang.startsWith("ps") && !Intl.DateTimeFormat.supportedLocalesOf([loc]).length) {
    return `${faDigits.format(d.getFullYear())} ${PS_MONTHS[d.getMonth()]} ${faDigits.format(d.getDate())}`;
  }
  return d.toLocaleDateString(loc, { day: "numeric", month: "short", year: "numeric" });
}
