// The rules of a place page: which facts head it, how a rank reads, when a second population source is shown, how the
// food insecurity phase is written and how the rest falls into topics. Pure, so `npm test` covers it.
import type { Lang } from "./api";
import { num, ordinal } from "./format";
import { t } from "./i18n";

/** The area fact has no statistic behind it: it is the place's own outline, measured. */
export const AREA = "area";
export const IPC = "food.ipc_phase";

/** The facts "At a glance" shows, in this order. `key` is a drafted name, used only where the site's records have no
 *  name for the statistic in the reader's language (the records' own name always comes first). */
export const SUMMARY_FACTS: readonly { id: string; key: string }[] = [
  { id: "pop.total", key: "fact_pop" }, { id: AREA, key: "area" }, { id: "pop.density", key: "fact_density" },
  { id: "edu.schools", key: "fact_schools" }, { id: "health.public_facilities", key: "fact_facilities" },
  { id: IPC, key: "fact_food" },
];
export const isSummaryFact = (id: string | undefined): boolean => !!id && SUMMARY_FACTS.some((f) => f.id === id);

type Named = { name_en: string; name_prs?: string | null; name_ps?: string | null };

/** A fact's name: the statistic's own name in the reader's language, else the drafted one in that language (never the
 *  English name inside a Dari or Pashto page while a drafted one exists). */
export function factName(ind: Named | null | undefined, key: string, lang: Lang): string {
  const own = !ind ? null : lang === "en" ? ind.name_en : lang === "prs" ? ind.name_prs : ind.name_ps;
  return own || t(lang, key);
}

/** "5th of 34", or for a shared value "joint 1st of 457, with 91 others" (competition ranking: tied places share the
 *  better rank). `tied` is how many other places hold the same value; unknown reads as none. */
export function rankWords(lang: Lang, rank: number, of: number, tied?: number | null): string {
  const r = ordinal(rank, lang), n = num(of, 0, lang);
  if (!tied || tied < 1) return t(lang, "rankOf", { r, n });
  return tied === 1 ? t(lang, "rankJointOne", { r, n }) : t(lang, "rankJoint", { r, n, k: num(tied, 0, lang) });
}

/** A rank from a list of values on the map: its place and how many others share the value. */
export function rankAmong(v: number, all: readonly number[]): { rank: number; of: number; tied: number } {
  let above = 0, same = 0;
  for (const x of all) { if (x > v) above++; else if (x === v) same++; }
  return { rank: 1 + above, of: all.length, tied: Math.max(0, same - 1) };
}

/** How far apart two population figures may be before the second is shown too: 5 % of the smaller. */
export const POP_SPREAD = 0.05;

/** The other sources' population figures that differ from the main one by more than POP_SPREAD. Each stays a figure of
 *  its own with its own source; nothing is averaged. */
export function otherPopulations<T extends { value: number; dataset_id: string }>(main: { value: number; dataset_id: string }, rows: readonly T[]): T[] {
  return rows.filter((r) => r.dataset_id !== main.dataset_id && r.value > 0 && main.value > 0
    && Math.abs(r.value - main.value) / Math.min(r.value, main.value) > POP_SPREAD);
}

/** The IPC phase an area-weighted mean is drawn as on the map: the nearest whole phase, 1 to 5. */
export const ipcPhase = (v: number): number => Math.min(5, Math.max(1, Math.round(v)));

/** "Phase 2, Stressed" and "(area-weighted 2.07)": the phase the map shows with its name, and the mean it is rounded
 *  from, written with the two decimals the source's overlay gives. */
export function ipcParts(v: number, lang: Lang): [string, string] {
  const p = ipcPhase(v);
  return [t(lang, "ipcFact", { n: num(p, 0, lang), name: t(lang, `ipc${p}`) }), t(lang, "ipcWeighted", { v: num(v, 2, lang) })];
}
export const ipcWords = (v: number, lang: Lang): string => ipcParts(v, lang).join(" ");

/** Whether a statistic is published at a level at all (any source covering any place there). */
export const publishedAt = (ind: { coverage: Record<string, { units: number }[]> }, level: 1 | 2): boolean =>
  (ind.coverage[String(level)] || []).some((c) => c.units > 0);

/** District ids have six characters ("AF2711"), province ids four. */
const DISTRICT_ID_LENGTH = 6;

/** The map level for a statistic chosen while a place is open: on a district's page, districts, wherever the statistic
 *  is published for them, so the map shades the district's own figure and not its province's. Otherwise null: the
 *  level is left as it is (and a statistic missing at that level moves the map to the level it has). */
export const levelOnPlace = (placeId: string | null, ind: { coverage: Record<string, { units: number }[]> } | null | undefined): 2 | null =>
  placeId?.length === DISTRICT_ID_LENGTH && ind && publishedAt(ind, 2) ? 2 : null;

/** Topics present for a place, in the site's topic order: those with figures, and those that hold a place's other
 *  records (earthquakes under hazards, partners under organisations). A topic missing from `order` goes last. */
export function topicsOf<T extends { domain: string }>(stats: readonly T[], order: readonly string[], extra: readonly string[] = []): { domain: string; stats: T[] }[] {
  const by = new Map<string, T[]>();
  for (const s of stats) by.set(s.domain, [...(by.get(s.domain) || []), s]);
  for (const d of extra) if (!by.has(d)) by.set(d, []);
  const rank = (d: string) => { const i = order.indexOf(d); return i < 0 ? order.length : i; };
  return [...by.entries()].sort((a, b) => rank(a[0]) - rank(b[0])).map(([domain, list]) => ({ domain, stats: list }));
}
