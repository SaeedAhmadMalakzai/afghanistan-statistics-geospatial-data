import { useMemo } from "react";
import type { Choropleth, LabelProps, Lang } from "../api";
import { dateShort, listFormat, num, ordinal } from "../format";
import { t } from "../i18n";
import { createStore, rankOf, ranksPlaces, unitLabel, useStore } from "../lib";
import type { HoverInfo } from "../map/MapView";
import { labelOf } from "./Legend";

export const hoverStore = createStore<HoverInfo | null>(null);

const LAYER_KEY: Record<string, string> = {
  "pt-health": "l_health", "pt-education": "l_education", "pt-market": "l_market", "pt-airport": "l_airport",
  "pt-infrastructure": "l_infrastructure", "pt-disasters": "l_disasters", "places-dots": "l_place", quakes: "l_earthquakes",
  minerals: "l_mineral", "pt-terrain": "l_terrain", "pegmatite-fill": "l_pegmatite",
  "landform-summits": "l_landform", "landform-areas": "l_landform", "waterbody-dots": "l_waterbody", "waterbody-labels": "l_waterbody",
  "rivers-lines": "l_rivers", "basin-fill": "l_basin",
};

type Props = { lang: Lang; ch: Choropleth | null; names: Record<string, LabelProps> };

/** Follows the pointer over the map; reads hover from a store so the rest of the app does not re-render. */
export function Tooltip({ lang, ch, names }: Props) {
  const h = useStore(hoverStore);
  // The same format as the ranking under the legend, so a place reads the same in both.
  const fmt = useMemo(() => (ch ? listFormat(Object.values(ch.values), ch.indicator, lang) : null), [ch, lang]);
  const all = useMemo(() => (ch ? Object.values(ch.values) : []), [ch]);
  if (!h) return null;
  const style = { transform: `translate(${Math.round(h.x + 14)}px, ${Math.round(h.y + 14)}px)` };
  if (h.kind === "point") {
    const pp = h.props;
    const layer = String(pp._layer);
    let title = String(pp.name || pp.local || pp.sub || "");
    let sub = String(pp.sub || "").replace(/_/g, " ");
    if (layer === "quakes") {
      // The magnitude in the reader's digits, kept as one left-to-right run inside a Dari or Pashto line.
      const mag = `M${num(Number(pp.m), 1, lang)}`;
      title = `${lang === "en" ? mag : `⁦${mag}⁩`}${lang === "en" ? "," : "،"} ${dateShort(new Date(Number(pp.t) * 1000).toISOString())}`;
      sub = String(pp.title);
    }
    if (layer === "minerals") sub = `${t(lang, `mg_${pp.sub}`)}, ${t(lang, `mc_${pp.cls || "not_stated"}`)}`;
    if (layer === "pt-terrain") sub = t(lang, "pass");
    if (layer.startsWith("landform-")) {
      if (lang !== "en" && pp.local) title = String(pp.local);
      sub = t(lang, `lf_${pp.sub}`) + (pp.elev ? `, ${t(lang, "metres", { v: num(Number(pp.elev), 0, lang) })}` : "");
    }
    if (layer.startsWith("waterbody-")) { if (lang !== "en" && pp.local) title = String(pp.local); sub = t(lang, `wb_${pp.sub}`); }
    if (layer === "pegmatite-fill") sub = String(pp.com || "");
    // A modelled river or basin: its name in the reader's script where OpenStreetMap gives one.
    const local = lang !== "en" && pp.local ? String(pp.local) : String(pp.name || pp.local || "");
    if (layer === "rivers-lines") { title = local || t(lang, "reachUnnamed"); sub = t(lang, "upKm2", { v: num(Number(pp.up || 0), 0, lang) }); }
    if (layer === "basin-fill") { title = local ? t(lang, "basinOf", { name: local }) : t(lang, "basinUnnamed"); sub = t(lang, `basinLevel${pp.lvl}`); }
    if (layer === "pt-disasters") { title = String(pp.type); sub = `${pp.district || ""}, ${dateShort(new Date(Number(pp.t) * 1000).toISOString())}`; }
    return (
      <div className="tip" style={style} role="tooltip">
        <b dir="auto">{title}</b>
        <span dir="auto">{sub}</span>
        <span className="muted small">{t(lang, LAYER_KEY[layer] || "place")}{pp.st && pp.st !== "verified" ? `, ${t(lang, String(pp.st))}` : ""}</span>
      </div>
    );
  }
  const id = h.id;
  const lbl = names[id];
  const parent = id.length === 6 ? labelOf(names[id.slice(0, 4)], lang) : "";
  const ind = ch?.indicator;
  const v = ch && ch.level === (id.length === 4 ? 1 : 2) ? ch.values[id] : undefined;
  const st = ch?.status[id];
  // A phase is a category, not a quantity: no rank for it. Places with the same value share a rank.
  const rank = ind && v !== undefined && ranksPlaces(ind.indicator_id) ? rankOf(v, all) : null;
  return (
    <div className="tip" style={style} role="tooltip">
      <b>{labelOf(lbl, lang) || String(h.props.name_en || id)}</b>
      {parent && <span className="muted">{parent}</span>}
      {ind && (v !== undefined ? (
        <span className="tip-val">
          <em>{fmt!(v)}</em> {unitLabel(ind.unit, lang)}
        </span>
      ) : <span className="muted">{t(lang, "noData")}</span>)}
      {rank && <span className="muted small">{t(lang, "rankOf", { r: ordinal(rank, lang), n: num(all.length, 0, lang) })}</span>}
      {st && st !== "verified" && <span className="tip-st">{t(lang, st)}</span>}
    </div>
  );
}
