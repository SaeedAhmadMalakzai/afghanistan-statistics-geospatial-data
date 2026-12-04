// The words for a source's record: its tier, how its data is taken, the state of a dataset, a review item's kind and a
// value's estimate type. Every stored value has its words here, so no raw key ("no_change", "reachable_no_data") reaches
// the page. Pure, so it can be tested under Node (tests/sources.test.ts).
import type { Lang } from "./api";
import { t } from "./i18n";

/** The values the database allows (db/migrations/001_core.sql and 007_history_review_sessions.sql). */
export const VERSION_STATUSES = ["fetched", "validated", "published", "pending_review", "approved", "rejected", "superseded", "failed"] as const;
export const RUN_STATUSES = ["running", "succeeded", "no_change", "pending_review", "failed"] as const;
export const ACCESS_METHODS = ["api", "download", "manual", "unavailable"] as const;
export const CHECK_STATUSES = ["accessed", "reachable_no_data", "unreachable", "not_checked", "manual_only"] as const;
export const REVIEW_KINDS = ["conflict", "anomaly", "changed_dataset", "high_impact", "low_confidence", "boundary_discrepancy", "missing_value"] as const;
export const ESTIMATE_TYPES = ["census", "survey", "official_estimate", "international_estimate", "modeled", "projection", "administrative",
  "crowdsourced", "derived", "assessment"] as const;

/** A key's words, or the stored value with its underscores as spaces if a new value ever arrives without words. */
function word(lang: Lang, prefix: string, value: string): string {
  const key = `${prefix}${value.trim().replace(/\s+/g, "_")}`;
  const s = t(lang, key);
  return s === key ? value.replace(/_/g, " ") : s;
}

/** The period a source chip writes after the source's short name, or null for none. A survey's short name already
 *  carries its year ("DHS 2015"), so that year is not written a second time; another period still is. */
export function chipPeriod(label: string, period: string | null | undefined): string | null {
  return period && !label.endsWith(` ${period}`) ? period : null;
}

/** The tier as a word: "Government statistics", or in short "Government" (tier 1 to 4; 5 is not used). */
export function tierWord(tier: number | null | undefined, lang: Lang, short = false): string {
  if (!tier) return "";
  return t(lang, `${short ? "tierShort" : "tier"}${tier}`);
}

/** The state of a dataset in one or two sentences: its published version, then what the last check did. A failed
 *  update over a published version says that the last good figures are the ones shown. */
export function statusText(version: string | null | undefined, run: string | null | undefined, lang: Lang): string {
  const first = version ? word(lang, "vs_", version) : t(lang, "vs_none");
  const published = version === "published";
  const second = !run || run === "succeeded" ? ""
    : run === "no_change" ? t(lang, "run_no_change")
    : run === "failed" ? t(lang, published ? "run_failed_kept" : "run_failed")
    : run === "running" ? t(lang, "run_running")
    : run === "pending_review" ? t(lang, published ? "run_pending_kept" : "run_pending")
    : run.replace(/_/g, " ");
  return second ? `${first} ${second}` : first;
}

/** How a publisher's data is taken, and what the last probe of its site found. */
export function accessText(method: string | null | undefined, checked: string | null | undefined, lang: Lang): string {
  return [method ? word(lang, "acc_", method) : "", checked ? word(lang, "chk_", checked) : ""].filter(Boolean).join(" ");
}

export const reviewKind = (kind: string, lang: Lang) => word(lang, "rk_", kind);
export const severityWord = (sev: string, lang: Lang) => word(lang, "sev_", sev);
/** "official_estimate" as "Official estimate"; the records of mapped features pass "mapped feature" and the like. */
export const estimateWord = (type: string, lang: Lang) => (type ? word(lang, "est_", type) : "–");
export const confidenceWord = (c: string, lang: Lang) => (c ? word(lang, "conf_", c) : "–");
