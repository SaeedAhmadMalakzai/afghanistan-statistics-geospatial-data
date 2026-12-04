// Typed client for the site's API. Every value carries its provenance.
import { askKey } from "./askRules";

export type Lang = "en" | "prs" | "ps";
export type Status = "verified" | "provisional" | "unverified";

export interface Provenance {
  dataset_id: string; dataset?: string; source?: string; organization?: string; tier?: number;
  period: string; period_start: string; period_end: string; estimate_type: string; confidence: string;
  status: Status; published?: string | null; ingested?: string | null; verified?: string | null;
  methodology?: string | null; boundary_basis?: string | null; notes?: string | null; url?: string | null;
  caveats?: string | null;
}
export interface Coverage { dataset_id: string; units: number; latest: string; periods: number }
export interface Indicator {
  indicator_id: string; domain: string; name_en: string; name_prs?: string | null; name_ps?: string | null;
  unit: string; unit_type: string; decimals: number; higher_is: "better" | "worse" | "neutral";
  description?: string | null; derivation?: string | null; is_derived?: boolean; coverage: Record<string, Coverage[]>;
}
export interface Meta {
  counts: Record<string, number | string | null>;
  layers: { layer: string; subtype: string; n: number }[];
  areas?: { layer: string; n: number }[];
  networks?: { dataset_id: string; n: number }[];
  indicators: Indicator[];
}
export interface Choropleth {
  indicator: Indicator; level: number; disagg: string; disaggs: string[];
  values: Record<string, number>; ci: Record<string, [number, number]>; status: Record<string, Status>;
  stats: { min: number | null; max: number | null; median: number | null; count: number; breaks: number[] };
  national: number | null; provenance: Provenance | null;
  alternatives: { dataset_id: string; title: string; period_label: string; period_start?: string; period_end?: string; n: number }[];
}
export interface Stat extends Provenance {
  indicator_id: string; domain: string; name_en: string; name_prs?: string; name_ps?: string; unit: string;
  unit_type: string; decimals: number; higher_is: string; value: number; low?: number | null; high?: number | null;
  rank?: number | null; of?: number | null;
  /** How many other places share this value, so share its rank (absent from an older API). */
  tied?: number | null; sources: number;
}
export interface EntityRef { entity_id: string; name_en: string; name_prs?: string | null; name_ps?: string | null; level?: number; adm_type?: string }
export interface Profile {
  entity: EntityRef & { level: number; kind: string; parent_id: string | null; adm_type: string | null; area_km2: number | null;
    lon: number; lat: number; x0: number; y0: number; x1: number; y1: number; ps_missing: boolean; ps_source: string | null; dataset_id: string };
  chain: EntityRef[]; children: EntityRef[]; names: { name: string; lang: string }[]; stats: Stat[];
  population: (Provenance & { value: number })[];
  /** The record behind `entity.area_km2`: the boundary file it is measured from (absent from an older API). */
  area_source?: Provenance | null;
  layers: { layer: string; subtype: string; n: number }[];
  mineral_classes?: { cls: string; n: number }[];
  quakes: { event_id: string; occurred_at: string; mag: number; depth: number; title: string; source_url: string }[];
  disasters: { type: string; n: number; people: number; killed: number; last: string }[];
  sectors: { sector: string; orgs: number }[];
  organizations: { org_id: string; name: string; acronym: string | null; org_type: string | null; sectors: number; districts: number }[];
  /** How many organisations work here in all; `organizations` lists only those in the most districts and sectors
   *  (absent from an older API). */
  organizations_total?: number;
}
export interface SeriesPoint { period: string; start: string; end: string; value: number; low?: number | null; high?: number | null; status: Status; estimate_type: string; notes?: string | null }
export interface Series { indicator: Indicator; series: { dataset_id: string; dataset: string; source: string; tier: number; points: SeriesPoint[] }[];
  superseded: { value: number; period_label: string; dataset_id: string; ingested_at: string; withdrawn_at: string | null; withdrawn_reason: string | null }[] }
export interface SearchResult {
  q: string; script: string;
  places: (EntityRef & { parent_id: string; parent_en: string; parent_prs: string; score: number; matched: string })[];
  features: { feature_id: string; layer: string; subtype: string; name: string | null; name_local: string | null; lon: number; lat: number; adm1_id: string | null;
    cls?: string | null; com?: string | null; score?: number }[];
  indicators: { indicator_id: string; domain: string; name_en: string; name_prs?: string; name_ps?: string; unit: string }[];
  organizations: { org_id: string; name: string; acronym: string | null; org_type: string | null }[];
}
/** What "Show on the map" does with an answer. `overlay` turns a point layer on (the earthquakes of a province). */
export interface AskAction { type: "focus" | "choropleth" | "compare"; entity_id?: string; indicator?: string; level?: number; focus?: string | null; highlight?: string[]; ids?: string[];
  overlay?: string }
/** What an answer is: a figure, a ranking, a place's profile, two places side by side, a place name with several matches,
 *  nothing published, a place the site does not hold, or a question it does not understand. */
export type AskKind = "value" | "rank" | "profile" | "compare" | "which" | "none" | "noplace" | "unknown";
export interface AskAnswer { lang: Lang; answer: string; facts: Record<string, unknown>[]; citations: { dataset_id: string; dataset: string; source: string; tier: number; url: string }[]; action: AskAction | null;
  kind?: AskKind }

const cache = new Map<string, Promise<unknown>>();

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, { ...init, headers: { "x-naqsha": "1", ...(init?.headers || {}) }, credentials: "same-origin" });
  if (!res.ok) {
    let title = res.statusText;
    try { title = (await res.json()).title || title; } catch { /* body was not JSON */ }
    throw new ApiError(res.status, title);
  }
  return res.json() as Promise<T>;
}

export function get<T>(url: string, fresh = false): Promise<T> {
  if (!fresh && cache.has(url)) return cache.get(url) as Promise<T>;
  const p = request<T>(url);
  cache.set(url, p);
  p.catch(() => cache.delete(url));
  return p;
}

const answers = new Map<string, Promise<AskAnswer>>();

/** A question asked once per language and text: the same question again (the reader going back and forth, the answer view
 *  after the search box) costs no request, since the service takes 40 questions a minute from one address. A failure is
 *  not kept, so asking again tries again. */
export function askOnce(text: string, lang: Lang): Promise<AskAnswer> {
  const key = askKey(lang, text);
  const kept = answers.get(key);
  if (kept) return kept;
  const p = api.ask(text.trim(), lang);
  answers.set(key, p);
  p.catch(() => answers.delete(key));
  return p;
}

export function post<T>(url: string, body: unknown): Promise<T> {
  return request<T>(url, { method: "POST", body: JSON.stringify(body), headers: { "content-type": "application/json" } });
}

const q = (o: Record<string, string | number | null | undefined>) =>
  Object.entries(o).filter(([, v]) => v !== undefined && v !== null && v !== "").map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join("&");

/** One row of a GSIA trade or transit table. Every row is for the whole country. */
export interface TradeRow {
  sector?: string; commodity_group?: string; commodity?: string; hs_code?: string; partner?: string; partner_code?: string;
  origin?: string; origin_code?: string; post_in?: string; post_out?: string; unit?: string;
  quantity: number | null; value_usd: number | null;
}
export interface TradeFlow extends Provenance {
  flow: string; indicator_id: string; unit: string; value: number; views: { kind: string; table: string; rows: number }[];
}
export interface TradePage {
  flow: string; kind: string; period: string | null; measure: "quantity" | "value_usd"; total_rows: number; top: number | null;
  table: string | null; dataset: { dataset_id: string; title: string; source: string } | null; rows: TradeRow[];
}

/** One record of a funder's own list: a World Bank project, an ADB grant or loan. It is national and has no place. */
export interface ProjectRow {
  source_ref: string; title: string; status: string; status_source: string;
  approved_on: string | null; closing_on: string | null; start_planned: string | null; start_actual: string | null;
  end_planned: string | null; end_actual: string | null;
  amount_usd: number | null; amount_basis: "commitment" | "proposed" | null;
  disbursed_usd: number | null; last_disbursed_on: string | null;
  instrument: string | null; sectors: string[]; sector_codes: string[]; agency: string | null; url: string | null;
}
export interface ProjectList extends Provenance {
  indicator_id: string; funder: string; records: number; statuses: { status: string; records: number }[];
}
export interface ProjectPage { dataset_id: string; status: string | null; total_rows: number; rows: ProjectRow[] }

/** Where a record sits and who published it: the common part of a reach and an area. */
interface Published {
  dataset_id: string; dataset: string; source: string; tier: number; license: string | null; period: string | null;
}
/** A modelled river reach (HydroATLAS). Every number is the model's; none is a gauged measurement. */
export interface Reach extends Published {
  id: number; name: string | null; name_local: string | null; length_km: number | null;
  adm1_id: string | null; adm1_en: string | null; adm1_prs: string | null; adm1_ps: string | null;
  adm2_id: string | null; adm2_en: string | null; adm2_prs: string | null; adm2_ps: string | null;
  o: number; n: number; upland_km2: number | null; catch_km2: number | null;
  dis_avg_m3s: number | null; dis_min_m3s: number | null; dis_max_m3s: number | null;
  ord_stra: number | null; ord_clas: number | null; ord_flow: number | null;
  glacier_pct_up: number | null; irrigated_pct_up: number | null; endorheic: boolean | null;
  dist_dn_km: number | null; dist_up_km: number | null; up_km_area: number | null; dn_km_area: number | null;
  leaves_area: boolean | null; outside: boolean | null; lon: number | null; lat: number | null;
  name_from: string | null; name_share: number | null; main_riv: number | null; upstream_reaches: number;
  downstream: { name: string | null; name_local: string | null; from_km: number }[];
  end: "leaves" | "sink" | "outlet" | null; end_km: number | null; cut: boolean;
  basins: { level: number; id: number; name: string | null; area_km2: number | null; share: number | null }[];
  estimate_type: string; status: Status;
}
/** A mapped area (a pegmatite field or a river basin) and the provinces it lies in. */
export interface AreaInfo extends Published {
  area_id: string; layer: string; name: string | null; attrs: Record<string, unknown>; area_km2: number;
  provinces: { id: string; en: string; prs: string | null; ps: string | null; km2: number | null }[]; status: Status;
}

export const api = {
  meta: () => get<Meta>("/api/meta"),
  choropleth: (indicator: string, level: number, dataset?: string, period?: string, disagg = "total") =>
    get<Choropleth>(`/api/choropleth?${q({ indicator, level, dataset, period, disagg })}`),
  entity: (id: string) => get<Profile>(`/api/entity/${id}`),
  series: (id: string, indicator: string) => get<Series>(`/api/entity/${id}/series?${q({ indicator })}`),
  breakdown: (id: string, indicator: string) => get<{ dataset_id: string | null; period: string | null; parts: { disagg: string; value: number }[] }>(`/api/entity/${id}/breakdown?${q({ indicator })}`),
  search: (s: string) => get<SearchResult>(`/api/search?${q({ q: s })}`),
  rank: (indicator: string, level: number, dataset?: string, period?: string, parent?: string) =>
    get<{ items: (EntityRef & { value: number; parent_id: string })[]; provenance: Provenance; national: number | null }>(`/api/rank?${q({ indicator, level, dataset, period, parent })}`),
  ask: (s: string, lang?: Lang) => post<AskAnswer>("/api/ask", { q: s, lang }),
  sources: () => get<{ sources: Record<string, string | number | boolean | null>[]; datasets: Record<string, string | number | boolean | null>[] }>("/api/sources"),
  conflicts: () => get<{ review_id: number; kind: string; severity: string; entity_id: string; indicator_id: string; title: string; payload: Record<string, unknown>; created_at: string; dataset_id: string | null }[]>("/api/conflicts"),
  feature: (fid: string) => get<Record<string, unknown>>(`/api/feature/${encodeURIComponent(fid)}`),
  reach: (id: number) => get<Reach>(`/api/reach/${id}`),
  area: (aid: string) => get<AreaInfo>(`/api/area/${encodeURIComponent(aid)}`),
  commodities: () => get<{ commodity: string; unit: string; markets: number; latest: string; n: number }[]>("/api/prices/commodities"),
  priceSeries: (commodity: string, unit: string, market?: string) =>
    get<{ points: { obs_date: string; p: number; markets?: number }[]; source: string; currency: string }>(`/api/prices/series?${q({ commodity, unit, market })}`),
  exportUrl: (indicator: string, level: number, dataset?: string, period?: string, disagg?: string) =>
    `/api/export?${q({ indicator, level, dataset, period, disagg: disagg === "total" ? undefined : disagg })}`,
  trade: () => get<{ flows: TradeFlow[] }>("/api/trade"),
  tradeRows: (flow: string, kind: string, params: Record<string, string | number | undefined>) =>
    get<TradePage>(`/api/trade/${encodeURIComponent(flow)}?${q({ kind, ...params })}`),
  projects: () => get<{ lists: ProjectList[] }>("/api/projects"),
  projectRows: (datasetId: string, params: Record<string, string | number | undefined>) =>
    get<ProjectPage>(`/api/projects/${encodeURIComponent(datasetId)}?${q(params)}`),
  labels: () => get<{ features: { geometry: { coordinates: [number, number] }; properties: LabelProps }[] }>("/api/labels.geojson"),
  coverage: () => get<Coverage>("/api/coverage"),
};

/** What the site holds for one statistic at one level (0 country, 1 provinces, 2 districts). */
export interface CoverageLevel {
  units: number; of: number; sources: number; periods: number; first_start: string; last_end: string; latest: string;
  old: boolean; observations: number; unverified: number; missing: string[];
}
export interface CoverageIndicator {
  indicator_id: string; domain: string; name_en: string; name_prs: string | null; name_ps: string | null; unit: string;
  conflicts: number; levels: Partial<Record<"0" | "1" | "2", CoverageLevel>>;
}
export interface CoveragePlace {
  entity_id: string; level: number; parent_id: string; name_en: string; name_prs: string | null; name_ps: string | null;
  domains: Record<string, number>; layers: Record<string, number>; sources: number;
}
export interface Coverage {
  totals: Record<string, number>; old_before: string; missing_listed: number;
  indicators: CoverageIndicator[]; places: CoveragePlace[];
}

export interface LabelProps { id: string; level: number; en: string; prs?: string | null; ps?: string | null; a?: number }
export type Row = Record<string, unknown>;

// Admin calls always bypass the cache: the review queue changes under the user's hands.
export const admin = {
  me: () => get<{ actor: string | null }>("/api/admin/me", true),
  login: (password: string) => post<{ ok: boolean }>("/api/admin/login", { password }),
  logout: () => post<{ ok: boolean }>("/api/admin/logout", {}),
  reviews: (status: string) => get<Row[]>(`/api/admin/reviews?${q({ status })}`, true),
  decide: (id: number, decision: "approved" | "rejected" | "acknowledged", note: string) =>
    post<{ ok: boolean; publishing: boolean; remaining: number; withdrawn: number | null }>(`/api/admin/reviews/${id}`, { decision, note }),
  ingest: (datasetId: string) => post<{ ok: boolean; started: string }>(`/api/admin/ingest/${encodeURIComponent(datasetId)}`, {}),
  runs: () => get<Row[]>("/api/admin/runs", true),
  audit: () => get<Row[]>("/api/admin/audit", true),
  history: () => get<Row[]>("/api/admin/history", true),
};
