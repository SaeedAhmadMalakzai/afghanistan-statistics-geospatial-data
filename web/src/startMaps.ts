// The six maps the front door offers, and the name each start link shows.
import type { Lang } from "./api";
import { t } from "./i18n";

/** Six maps to start from, picked so a first visit sees several subjects. Each is shown only if the site holds it. */
export const START_MAPS: { id: string; key: string }[] = [
  { id: "pop.total", key: "start_pop" }, { id: "food.ipc_phase", key: "start_food" }, { id: "disp.idps", key: "start_idps" },
  { id: "edu.students_female_share", key: "start_girls" }, { id: "health.facilities_per_100k", key: "start_health" },
  { id: "hazard.quakes_m4", key: "start_quakes" },
];

type Named = { name_en: string; name_prs?: string | null; name_ps?: string | null };

/** A start link reads as the statistic it opens: its name from the site's records, in the reader's language. Where the
 *  records have no Dari or Pashto name yet, a drafted label in that language stands in for the English one. */
export function startName(ind: Named, key: string, lang: Lang): string {
  const own = lang === "en" ? ind.name_en : lang === "prs" ? ind.name_prs : ind.name_ps;
  return own || t(lang, key);
}
