// Small shared helpers: colour classes, source labels, a hover store and URL state.
import { PUBLIC_SITE } from "./config";
import { useEffect, useState, useSyncExternalStore } from "react";
import type { Choropleth, Indicator, Lang } from "./api";
import { IPC_COLORS, RAMP_RED, RAMP_TEAL } from "./map/style";

export type BBox = [number, number, number, number];

// ---------------------------------------------------------------- colour classes

export interface Classes { colors: Record<string, string>; ramp: string[]; breaks: number[]; classOf: (v: number) => number; ipc: boolean }

function pickRamp(base: string[], n: number): string[] {
  if (n >= base.length) return base;
  if (n <= 1) return [base[Math.floor(base.length / 2)]];
  return Array.from({ length: n }, (_, i) => base[Math.round((i * (base.length - 1)) / (n - 1))]);
}

/** Six classes of equal count, as the API draws them for one period (api/public.py, choropleth). */
export function quantileBreaks(values: number[], k = 6): number[] {
  const v = values.filter((x) => Number.isFinite(x)).sort((a, b) => a - b);
  if (!v.length) return [];
  return Array.from({ length: k - 1 }, (_, q) => v[Math.min(v.length - 1, Math.floor((v.length * (q + 1)) / k))]);
}

/** The class breaks that divide something. Many places sharing the lowest value make the quantiles repeat it, and a
 *  break at or below the lowest value would open a first colour class that holds no place, so it is left out. */
export const usefulBreaks = (breaks: number[], lowest: number | null) =>
  [...new Set(breaks)].filter((b) => lowest === null || b > lowest).sort((a, b) => a - b);

/** The map's classes. `scale` replaces the period's own breaks: the time slider keeps one scale for all the periods it
 *  shows, already trimmed against the lowest value of all of them (App), so a period's own lowest does not trim it. */
export function classify(ch: Choropleth | null, scale?: number[] | null): Classes | null {
  if (!ch) return null;
  const ipc = ch.indicator.indicator_id === "food.ipc_phase";
  if (ipc) {
    const classOf = (v: number) => Math.min(4, Math.max(0, Math.round(v) - 1));
    const colors: Record<string, string> = {};
    for (const [id, v] of Object.entries(ch.values)) colors[id] = IPC_COLORS[classOf(v)];
    return { colors, ramp: IPC_COLORS, breaks: [1.5, 2.5, 3.5, 4.5], classOf, ipc };
  }
  const breaks = scale ? usefulBreaks(scale, null) : usefulBreaks(ch.stats.breaks, ch.stats.min);
  const ramp = pickRamp(ch.indicator.higher_is === "worse" ? RAMP_RED : RAMP_TEAL, breaks.length + 1);
  const classOf = (v: number) => { let k = 0; while (k < breaks.length && v >= breaks[k]) k++; return k; };
  const colors: Record<string, string> = {};
  for (const [id, v] of Object.entries(ch.values)) colors[id] = ramp[classOf(v)];
  return { colors, ramp, breaks, classOf, ipc };
}

// ---------------------------------------------------------------- source labels

const SHORT: Record<string, string> = {
  gsia: "GSIA", codps: "COD-PS", codab: "COD-AB", wb: "World Bank", dhs: "DHS", hot: "OSM (HOT)", osm: "OSM",
  ocha: "OCHA", iom: "IOM DTM", unhcr: "UNHCR", usgs: "USGS", fews: "FEWS NET", wfp: "WFP", worldpop: "WorldPop", gb: "geoBoundaries",
};
export function shortSource(datasetId: string | undefined | null): string {
  if (!datasetId) return "–";
  const [pre, rest] = datasetId.split(".");
  if (datasetId === "ocha.3w") return "OCHA 3W";
  if (pre === "dhs" && rest?.startsWith("af")) return `DHS ${rest.slice(2)}`;
  return SHORT[pre] ?? pre.toUpperCase();
}

export const mappable = (ind: Indicator, level: 1 | 2) => (ind.coverage[String(level)] || []).some((c) => c.units > 0);
export const hasMap = (ind: Indicator) => mappable(ind, 1) || mappable(ind, 2);

/** The sixteen topics in the order every list shows them (the picker, a place page, a comparison, What data exists). */
export const DOMAINS = ["population", "health", "education", "food_security", "displacement", "hazards", "organizations",
  "agriculture", "land", "industry", "transport", "economy", "energy", "water", "telecom", "environment"];
/** A topic's place in DOMAINS; a topic missing from the list goes last. */
export const domainRank = (d: string) => (DOMAINS.indexOf(d) + 99) % 99;

/** What a statistic can be mapped at, and for how many places. `of` is null when the totals did not load. */
export interface CoverageKind {
  kind: "both" | "provinces" | "districts" | "national";
  provinces: { n: number; of: number | null }; districts: { n: number; of: number | null };
}

/** The most places one source covers at each level (the map shows one source at a time), against the country's totals. */
export function coverageKind(ind: Indicator, counts?: Record<string, number | string | null> | null): CoverageKind {
  const most = (lv: "1" | "2") => Math.max(0, ...(ind.coverage[lv] || []).map((c) => c.units));
  const total = (k: string) => { const v = Number(counts?.[k]); return Number.isFinite(v) && v > 0 ? v : null; };
  const n1 = most("1"), n2 = most("2");
  return {
    kind: n1 && n2 ? "both" : n1 ? "provinces" : n2 ? "districts" : "national",
    provinces: { n: n1, of: total("provinces") }, districts: { n: n2, of: total("districts") },
  };
}

/** Whether places are ranked by a statistic. A phase is a category, not a quantity: no rank for it, anywhere. */
export const ranksPlaces = (indicatorId: string): boolean => indicatorId !== "food.ipc_phase";

/** A value's place among others, highest first, with ties sharing a place (competition ranking: 1, 2, 2, 4). */
export const rankOf = (v: number, all: readonly number[]): number => 1 + all.reduce((n, x) => n + (x > v ? 1 : 0), 0);

// ---------------------------------------------------------------- units (draft translations)

const UNITS: Record<string, [string, string]> = {
  people: ["نفر", "تنه"], "%": ["٪", "٪"], years: ["سال", "کاله"], km: ["کیلومتر", "کیلومتره"], tonnes: ["تن", "ټنه"],
  hectares: ["هکتار", "هکتاره"], "thousand hectares": ["هزار هکتار", "زره هکتاره"], facilities: ["مرکز", "مرکزونه"], beds: ["بستر", "بسترې"], doctors: ["داکتر", "ډاکټران"],
  schools: ["مکتب", "ښوونځي"], students: ["شاگرد", "زده کوونکي"], teachers: ["معلم", "ښوونکي"], events: ["رویداد", "پېښې"],
  incidents: ["حادثه", "پېښې"], organisations: ["موسسه", "موسسې"], features: ["مورد", "توکي"], pharmacies: ["دواخانه", "درملتونونه"],
  "people per km²": ["نفر در کیلومتر مربع", "تنه په هر کیلومتر مربع"], "per 10,000": ["در ۱۰٬۰۰۰", "په ۱۰٬۰۰۰ کې"],
  "per 100,000": ["در ۱۰۰٬۰۰۰", "په ۱۰۰٬۰۰۰ کې"], "per 1,000 live births": ["در ۱۰۰۰ تولد زنده", "په ۱۰۰۰ ژوندیو زیږونونو کې"],
  "km per 100 km²": ["کیلومتر در ۱۰۰ کیلومتر مربع", "کیلومتره په ۱۰۰ کیلومتر مربع کې"], "children per woman": ["طفل برای هر زن", "ماشومان په هره ښځه"],
  "million AFN": ["میلیون افغانی", "میلیون افغانۍ"], "thousand tonnes": ["هزار تن", "زره ټنه"], "million m³": ["میلیون متر مکعب", "میلیون متر مکعب"],
  "thousand m³": ["هزار متر مکعب", "زره متر مکعب"], carats: ["قیراط", "قیراطه"], companies: ["شرکت", "شرکتونه"],
  projects: ["پروژه", "پروژې"], records: ["ثبت", "ثبتونه"], m: ["متر", "متره"], "km²": ["کیلومتر مربع", "کیلومتر مربع"],
  "kg per hectare": ["کیلوگرام فی هکتار", "کیلوګرامه په هکتار کې"], animals: ["حیوان", "حیوانات"],
  "post offices": ["دفتر پستی", "پوستي دفترونه"], lines: ["خط", "لینونه"], "thousand AFN": ["هزار افغانی", "زره افغانۍ"],
  "US$": ["دالر امریکایی", "امریکايي ډالر"], AFN: ["افغانی", "افغانۍ"], kg: ["کیلوگرام", "کیلوګرامه"],
  "per 1,000 people": ["در ۱۰۰۰ نفر", "په ۱۰۰۰ تنو کې"], "per 100 people": ["در ۱۰۰ نفر", "په ۱۰۰ تنو کې"],
  "per 100,000 live births": ["در ۱۰۰٬۰۰۰ تولد زنده", "په ۱۰۰٬۰۰۰ ژوندیو زیږونونو کې"],
  "% of population": ["٪ نفوس", "٪ نفوس"], "% of total": ["٪ مجموع", "٪ ټولټال"],
  households: ["خانوار", "کورنۍ"], cooperatives: ["کوپراتیف", "کوپراتیفونه"], index: ["شاخص", "شاخص"],
  "IPC phase": ["مرحله", "پړاو"], ratio: ["نسبت", "نسبت"],
};
/** The periods a series covers. One year is written once, not as a range from itself to itself. */
export const spanLabel = (first?: string, last?: string) => (!first || first === last ? last ?? "" : `${first}–${last}`);

/** A breakdown key as words: "sector:food_security" and "basic_metals" read "food security" and "basic metals". */
export const partLabel = (key: string) => key.replace(/^sector:|^coa:/, "").replace(/_/g, " ");

export function unitLabel(unit: string, lang: Lang): string {
  if (lang === "en") return unit;
  const u = UNITS[unit];
  return u ? u[lang === "prs" ? 0 : 1] : unit;
}

// ---------------------------------------------------------------- tiny external stores

export function createStore<T>(initial: T) {
  let value = initial;
  const subs = new Set<() => void>();
  return {
    get: () => value,
    set: (v: T) => { if (v === value) return; value = v; subs.forEach((f) => f()); },
    subscribe: (f: () => void) => { subs.add(f); return () => { subs.delete(f); }; },
  };
}
export function useStore<T>(s: ReturnType<typeof createStore<T>>): T {
  return useSyncExternalStore(s.subscribe, s.get, s.get);
}

/** The unit highlighted from a list or chart (not the map), drawn on the map as a hover outline. */
export const highlightStore = createStore<string | null>(null);

export function useMedia(query: string): boolean {
  const [m, setM] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const mq = window.matchMedia(query);
    const f = () => setM(mq.matches);
    mq.addEventListener("change", f);
    return () => mq.removeEventListener("change", f);
  }, [query]);
  return m;
}

export function useDebounced<T>(v: T, ms: number): T {
  const [d, setD] = useState(v);
  useEffect(() => { const id = setTimeout(() => setD(v), ms); return () => clearTimeout(id); }, [v, ms]);
  return d;
}

// ---------------------------------------------------------------- URL state

export type Page = "map" | "sources" | "coverage" | "about" | "admin";
export interface UrlState {
  i: string; l: 1 | 2; p: string | null; vs?: string | null; lang: Lang; page: Page; ds?: string; per?: string; dis?: string;
  /** The address named no statistic, place or page: the reader arrived at the front door, so the map opens on the intro. */
  home?: boolean;
}

const ID_RE = /^AF(\d{2}(\d{2})?)?$/;
const IND_RE = /^[a-z_]+\.[a-z0-9_]+$/;
const DS_RE = /^[a-z0-9_]+\.[a-z0-9_]+$/;

export function readUrl(): UrlState {
  const u = new URLSearchParams(window.location.search);
  const lang = (["en", "prs", "ps"].includes(u.get("lang") || "") ? u.get("lang") : "en") as Lang;
  const pages = PUBLIC_SITE ? ["map", "sources", "coverage", "about"] : ["map", "sources", "coverage", "about", "admin"];   // the public copy has no admin page
  const page = (pages.includes(u.get("page") || "") ? u.get("page") : "map") as UrlState["page"];
  const i = IND_RE.test(u.get("i") || "") ? u.get("i")! : "pop.total";
  const p = ID_RE.test(u.get("p") || "") && u.get("p") !== "AF" ? u.get("p") : null;
  const ds = DS_RE.test(u.get("ds") || "") ? u.get("ds")! : undefined;
  const per = (u.get("per") || "").length <= 20 && u.get("per") ? u.get("per")! : undefined;
  const dis = (u.get("dis") || "").length <= 80 && u.get("dis") ? u.get("dis")! : undefined;
  const vs = p && ID_RE.test(u.get("vs") || "") && u.get("vs") !== "AF" && u.get("vs") !== p ? u.get("vs") : null;
  // A link that names any choice (writeUrl leaves out i for population, so ?l=2 or ?ds=...&per=... is population by
  // district or from another source) opens on that choice, not on the intro.
  const home = !["i", "p", "page", "l", "ds", "per", "dis", "vs"].some((k) => u.get(k));
  return { i, l: u.get("l") === "2" ? 2 : 1, p, vs, lang, page, ds, per, dis, home };
}

export function writeUrl(s: UrlState): void {
  const u = new URLSearchParams();
  if (s.page !== "map") u.set("page", s.page);
  if (s.i !== "pop.total") u.set("i", s.i);
  if (s.l === 2) u.set("l", "2");
  if (s.p) u.set("p", s.p);
  if (s.p && s.vs) u.set("vs", s.vs);
  if (s.ds) u.set("ds", s.ds);
  if (s.per) u.set("per", s.per);
  if (s.dis && s.dis !== "total") u.set("dis", s.dis);
  if (s.lang !== "en") u.set("lang", s.lang);
  const qs = u.toString();
  const next = `${window.location.pathname}${qs ? `?${qs}` : ""}`;
  if (next !== `${window.location.pathname}${window.location.search}`) window.history.replaceState(null, "", next);
}

export const prefersReducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** The one breakpoint: under it the side panel becomes a bottom sheet under a top bar (styles.css uses the same). */
export const PHONE_QUERY = "(max-width: 760px)";

// ---------------------------------------------------------------- the panel's view

/** What the side panel (the bottom sheet on phones) shows. One view at a time, derived from state, never stored. */
export type PanelView = "picker" | "feature" | "compare" | "place" | "answer" | "layers" | "stat";

/** The state the view is derived from. `pick` is a point or line on the map; `place` and `compare` come from `p` and `vs`. */
export interface ViewState { picking: boolean; pick: boolean; finding: boolean; compare: boolean; place: boolean; answer: boolean; layers: boolean }

// The layer list is a view on phones only (desktop opens it in a popover). It sits above the place views so that it can
// be opened from a place and Back returns there; opening a place, a point or a comparison closes it (App.tsx).
export function panelView(s: ViewState): PanelView {
  if (s.picking) return "picker";
  if (s.layers) return "layers";
  if (s.pick) return "feature";
  if (s.place && s.compare) return "compare";
  if (s.place) return "place";
  if (s.answer) return "answer";
  return "stat";
}

// The picker covers every other view, so Back and Escape close it first (the build spec listed it last); the layer list
// comes next because it opens over a place or a point. Kept on purpose: later slices should not reorder these.
const BACK_ORDER: (keyof ViewState)[] = ["picking", "layers", "pick", "finding", "compare", "place", "answer"];

/** The one flag that Back (and Escape) clears: one level at a time, the comparison finder before the place it belongs to. */
export function backStep(s: ViewState): keyof ViewState | null {
  return BACK_ORDER.find((k) => s[k] && (k === "picking" || k === "layers" || k === "pick" || k === "answer" || s.place)) ?? null;
}

/** The state after one step back: leaving a place also leaves its comparison and finder. */
export function afterBack(s: ViewState): ViewState {
  const k = backStep(s);
  if (!k) return s;
  return k === "place" ? { ...s, place: false, compare: false, finding: false } : { ...s, [k]: false };
}

/** How deep a view sits: a deeper view was opened from a shallower one, so leaving it hands focus back to its opener. */
export const VIEW_DEPTH: Record<PanelView, number> = { stat: 0, answer: 1, place: 2, compare: 3, feature: 4, layers: 5, picker: 6 };
