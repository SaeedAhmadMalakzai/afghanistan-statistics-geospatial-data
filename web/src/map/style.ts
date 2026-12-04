import type { ExpressionSpecification, FilterSpecification, StyleSpecification, LayerSpecification, Map as MLMap } from "maplibre-gl";
import { layers as pmLayers, namedFlavor, type Flavor } from "@protomaps/basemaps";
import { basemapUrl, layerSource } from "../config";
import type { Lang } from "../api";

// Basemap: Protomaps (OSM) in a cool, quiet grey so data reads first.
const flavor: Flavor = {
  ...namedFlavor("light"),
  background: "#dfe4e6", earth: "#eef0ed", water: "#bcd4de", glacier: "#f7f9fa", sand: "#ebe8df",
  park_a: "#e3e9df", park_b: "#e3e9df", wood_a: "#e1e8dc", wood_b: "#e1e8dc", scrub_a: "#e6eae1", scrub_b: "#e6eae1",
  landcover: { farmland: "#e9ece4", barren: "#eceae4", grassland: "#e6eadf", forest: "#dfe7da", urban_area: "#e4e6e6", scrub: "#e6eae1", glacier: "#f7f9fa" },
  boundaries: "#8d979e", city_label: "#2c343b", city_label_halo: "#ffffff", state_label: "#6c757c",
  country_label: "#59636b", roads_label_major: "#6c757c", roads_label_minor: "#808990", subplace_label: "#6c757c",
};

const BASE_LANG: Record<Lang, string> = { en: "en", prs: "fa", ps: "fa" }; // Protomaps has no Pashto labels; Persian script is closest.
// Basemap content the atlas does not draw (docs/ARCHITECTURE.md, ADR-18): region labels (ours replace
// them), points of interest, and airfield areas and runways, because the tiles do not say which airfields
// are military. Civil airports are points in the airports layer. The served archive no longer holds the
// points of interest, the military and airfield areas or the labels of security sites at all
// (backend/naqsha/ingest/basemap.py); these lines keep them off the map with any other archive too.
const NOT_DRAWN = new Set(["places_region", "pois", "landuse_aerodrome", "landuse_runway", "roads_runway", "roads_taxiway"]);
// The basemap paints these area kinds like parks. Left out, they look like the land around them.
const MILITARY_AREAS = new Set(["military", "naval_base", "airfield"]);
// The basemap package writes filters in the legacy array syntax. The MapLibre types describe that syntax
// as a closed union of tuples, so an edited filter is put back with one cast, here.
const withFilter = (l: LayerSpecification, filter: unknown[]): LayerSpecification => ({ ...l, filter } as unknown as LayerSpecification);
export const FIRST_ROAD = "roads_tunnels_other_casing";
export const FIRST_LABEL = "address_label";

// Fixed categorical order (validated: dataviz reference palette, adjacent pairs pass CVD).
export const POINT_STYLE: Record<string, { color: string; shape: Shape }> = {
  health: { color: "#257de0", shape: "cross" },
  education: { color: "#f47230", shape: "square" },
  market: { color: "#00b894", shape: "diamond" },
  airport: { color: "#f2a600", shape: "triangle" },
  infrastructure: { color: "#ee7fac", shape: "hexagon" },
  disasters: { color: "#6a4ce2", shape: "down" },
  // Mountain passes are a reference mark, not a seventh category: neutral ink, told apart by its shape.
  terrain: { color: "#5f6b73", shape: "pass" },
};
// Mineral records (USGS, 2007). Colour says the family, in the same six colours and the same fixed order;
// the circle says "mineral record", and its size and outline say the class the source gives it.
export const MINERAL_FAMILIES = ["energy", "metal", "industrial", "precious", "stone", "rare"] as const;
export type MineralFamily = typeof MINERAL_FAMILIES[number];
export const MINERAL_COLORS: Record<MineralFamily, string> = {
  energy: "#257de0", metal: "#f47230", industrial: "#00b894", precious: "#f2a600", stone: "#ee7fac", rare: "#6a4ce2",
};
// Commodity group to family, as the loader files them (backend/naqsha/ingest/connectors/minerals.py, GROUPS).
export const MINERAL_GROUPS: Record<string, MineralFamily> = {
  coal: "energy", oil_gas: "energy", peat: "energy",
  copper: "metal", iron: "metal", lead_zinc: "metal", tin_tungsten: "metal", chromium: "metal", mercury: "metal",
  aluminium: "metal", other_metals: "metal",
  industrial: "industrial", gold: "precious", gemstones: "precious", construction: "stone", rare_metals: "rare",
};
export const DEPOSIT_CLASSES = ["deposit_small", "deposit_medium", "deposit_large"];
const NO_FAMILY = "#8b8f8f";
export const IPC_COLORS = ["#cdfacd", "#fae61e", "#e67800", "#c80000", "#640000"]; // official IPC phase colours 1-5
// Named landforms and water bodies are reference labels: brown ink for the land, blue for water, as on a printed atlas.
export const LANDFORM_INK = "#5c4733";
export const WATER_INK = "#24618c";
const CANAL_INK = "#174f63";
/** The modelled river network: one blue, wider where more land drains to the reach. */
export const RIVER_INK = "#2a6f9e";
/** Basin divides: a quiet slate, so they read as lines of the land and not as borders. */
export const BASIN_INK = "#4a6272";
/** A traced river or basin is drawn in the selection ink, over a white casing, like a selected province. */
export const TRACE_INK = "#12171c";
/** No feature has this number: a trace filter that matches nothing. */
const NONE = -1;

/** Layers whose strength the layer list can lower: the statistic's fill and its status patterns, the IPC areas and
 *  the pegmatite fields. 1 draws them as designed. */
export interface Opacity { stat: number; ipc: number; pegmatite: number }
export const FULL_OPACITY: Opacity = { stat: 1, ipc: 1, pegmatite: 1 };
export const statFill = (f = 1): ExpressionSpecification => ["case", ["boolean", ["feature-state", "dim"], false], 0.18 * f,
  ["boolean", ["feature-state", "hover"], false], 0.92 * f, 0.8 * f];
/** Hatching marks a provisional value and dots an unverified one; they fade with the fill they lie on. */
export const statPattern = (st: "provisional" | "unverified", f = 1): ExpressionSpecification =>
  ["case", ["==", ["feature-state", "st"], st], (st === "provisional" ? 0.85 : 0.9) * f, 0];
export const IPC_FILL = 0.62, PEGMATITE_FILL = 0.16, PEGMATITE_LINE = 0.9;
/** Kinds of landform named like a place in an area (italic, spaced) rather than a point on a summit. */
export const LANDFORM_AREAS = ["range", "plain", "plateau", "valley", "desert", "gorge", "depression"];

/** A gazetteer name in the reader's script: the Arabic-script name where the gazetteer has one. */
export function featureName(lang: Lang): unknown[] {
  return lang === "en" ? ["get", "name"] : ["coalesce", ["get", "local"], ["get", "name"]];
}

/** Peak labels carry the gazetteer's elevation under the name, in the reader's digits. */
export function peakLabel(lang: Lang): unknown[] {
  const name = featureName(lang);
  const metres = ["concat", ["number-format", ["to-number", ["get", "elev"]], { locale: lang === "en" ? "en" : "fa-AF" }], lang === "en" ? " m" : " متر"];
  return ["case", ["all", ["==", ["get", "sub"], "peak"], ["has", "elev"]], ["format", name, {}, "\n", {}, metres, { "font-scale": 0.85 }],
    ["format", name, {}]];
}

type Shape = "cross" | "square" | "diamond" | "triangle" | "hexagon" | "down" | "pass" | "dot";

function draw(shape: Shape, fill: string, size = 22): ImageData {
  const px = size * 2;
  const c = document.createElement("canvas");
  c.width = c.height = px;
  const g = c.getContext("2d")!;
  g.scale(2, 2);
  const m = size / 2, r = size * 0.36;
  g.beginPath();
  switch (shape) {
    case "square": g.rect(m - r * 0.85, m - r * 0.85, r * 1.7, r * 1.7); break;
    case "diamond": g.moveTo(m, m - r * 1.1); g.lineTo(m + r * 1.1, m); g.lineTo(m, m + r * 1.1); g.lineTo(m - r * 1.1, m); g.closePath(); break;
    case "triangle": g.moveTo(m, m - r * 1.1); g.lineTo(m + r * 1.05, m + r * 0.8); g.lineTo(m - r * 1.05, m + r * 0.8); g.closePath(); break;
    case "down": g.moveTo(m, m + r * 1.1); g.lineTo(m + r * 1.05, m - r * 0.8); g.lineTo(m - r * 1.05, m - r * 0.8); g.closePath(); break;
    case "hexagon": for (let i = 0; i < 6; i++) { const a = Math.PI / 3 * i + Math.PI / 6; g.lineTo(m + r * Math.cos(a), m + r * Math.sin(a)); } g.closePath(); break;
    // Two wedges that meet: the gap between two heights.
    case "pass": g.moveTo(m - r * 1.15, m - r * 0.9); g.lineTo(m - r * 0.1, m); g.lineTo(m - r * 1.15, m + r * 0.9); g.closePath();
      g.moveTo(m + r * 1.15, m - r * 0.9); g.lineTo(m + r * 0.1, m); g.lineTo(m + r * 1.15, m + r * 0.9); g.closePath(); break;
    case "cross": { const w = r * 0.62; g.rect(m - w / 2, m - r, w, r * 2); g.rect(m - r, m - w / 2, r * 2, w); break; }
    default: g.arc(m, m, r * 0.7, 0, Math.PI * 2);
  }
  g.fillStyle = fill;
  g.strokeStyle = "#12171c";
  g.lineWidth = 1.4;
  g.lineJoin = "round";
  g.fill("nonzero");
  g.stroke();
  return g.getImageData(0, 0, px, px);
}

/** A small filled triangle in the landform ink: a summit, as on a topographic map. */
function summit(size = 12): ImageData {
  const px = size * 2, c = document.createElement("canvas");
  c.width = c.height = px;
  const g = c.getContext("2d")!;
  g.scale(2, 2);
  g.beginPath(); g.moveTo(size / 2, 1.5); g.lineTo(size - 1.5, size - 2); g.lineTo(1.5, size - 2); g.closePath();
  g.fillStyle = LANDFORM_INK; g.strokeStyle = "#ffffff"; g.lineWidth = 1; g.lineJoin = "round";
  g.stroke(); g.fill();
  return g.getImageData(0, 0, px, px);
}

function pattern(kind: "hatch" | "dots"): ImageData {
  const s = 16, c = document.createElement("canvas");
  c.width = c.height = s;
  const g = c.getContext("2d")!;
  g.strokeStyle = "rgba(18,23,28,0.55)";
  g.fillStyle = "rgba(18,23,28,0.55)";
  if (kind === "hatch") {
    g.lineWidth = 1.6;
    g.beginPath(); g.moveTo(-2, s + 2); g.lineTo(s + 2, -2); g.moveTo(-2, 6); g.lineTo(6, -2); g.moveTo(s - 6, s + 2); g.lineTo(s + 2, s - 6); g.stroke();
  } else {
    for (const [x, y] of [[4, 4], [12, 12]]) { g.beginPath(); g.arc(x, y, 1.6, 0, Math.PI * 2); g.fill(); }
  }
  return g.getImageData(0, 0, s, s);
}

export function addImages(map: MLMap): void {
  for (const [k, v] of Object.entries(POINT_STYLE)) {
    if (!map.hasImage(`pt-${k}`)) map.addImage(`pt-${k}`, draw(v.shape, v.color), { pixelRatio: 2 });
  }
  if (!map.hasImage("lf-peak")) map.addImage("lf-peak", summit(), { pixelRatio: 2 });
  if (!map.hasImage("hatch")) map.addImage("hatch", pattern("hatch"));
  if (!map.hasImage("dots")) map.addImage("dots", pattern("dots"));
}

/** A traced reach or basin: its depth-first number and the count of what lies upstream of it (itself included). */
export interface Trace { kind: "reach" | "basin"; id: number; o: number; n: number; level?: number; up: boolean; down: boolean }

/** Line width for the land upstream of a reach: `small` px for 10 km2, `large` px for 300,000 km2. */
function riverWidth(small: number, large: number): ExpressionSpecification {
  return ["interpolate", ["linear"], ["ln", ["max", ["to-number", ["get", "up"], 10], 10]], Math.log(10), small, Math.log(300000), large];
}

/** Filters for a traced reach (connectors/hydro.py numbers each system depth first): the reaches upstream of it
 *  are those numbered from its number up to its number plus its count; those downstream are the ones whose own
 *  range holds its number. With no trace they match nothing. */
export function riverTrace(tr: Trace | null, part: "up" | "down" | "self" | "any"): FilterSpecification {
  const o = tr && tr.kind === "reach" ? tr.o : NONE, n = tr && tr.kind === "reach" ? tr.n : 0;
  const up = ["all", [">=", ["get", "o"], o], ["<", ["get", "o"], o + n]];
  const down = ["all", ["<=", ["get", "o"], o], [">", ["+", ["get", "o"], ["get", "n"]], o]];
  const self = ["==", ["get", "o"], o];
  const show = { up: !!tr?.up, down: !!tr?.down };
  const f = part === "self" ? self : part === "up" ? (show.up ? up : self) : part === "down" ? (show.down ? down : self)
    : ["any", show.up ? up : self, show.down ? down : self];
  return f as FilterSpecification;
}

/** The same for basins, which are numbered within their level. */
export function basinTrace(tr: Trace | null, part: "up" | "down" | "self"): FilterSpecification {
  const on = tr && tr.kind === "basin";
  const o = on ? tr.o : NONE, n = on ? tr.n : 0, level = on ? tr.level ?? 0 : 0;
  const same = ["==", ["get", "lvl"], level];
  const f = part === "self" ? ["all", same, ["==", ["get", "o"], o]]
    : part === "up" ? (on && tr.up ? ["all", same, [">", ["get", "o"], o], ["<", ["get", "o"], o + n]] : ["==", ["get", "o"], NONE])
    : (on && tr.down ? ["all", same, ["<", ["get", "o"], o], [">", ["+", ["get", "o"], ["get", "n"]], o]] : ["==", ["get", "o"], NONE]);
  return f as unknown as FilterSpecification;
}

const origin = () => window.location.origin;

export function buildStyle(lang: Lang): StyleSpecification {
  const base = pmLayers("protomaps", flavor, { lang: BASE_LANG[lang] }) as LayerSpecification[];
  // Our own province/district labels replace the basemap's region labels.
  // Afghanistan's own country label would sit on top of the data; neighbours keep theirs for orientation.
  const baseLayers = base.filter((l) => !NOT_DRAWN.has(l.id)).map((l) => {
    const filter = (l as { filter?: unknown[] }).filter ?? [];
    if (l.id === "places_country") return { ...l, filter: ["all", ["==", ["get", "kind"], "country"], ["!=", ["get", "name:en"], "Afghanistan"], ["!=", ["get", "name"], "افغانستان"]] } as LayerSpecification;
    if (l.id === "landuse_park") return withFilter(l, filter.filter((kind) => !MILITARY_AREAS.has(kind as string)));
    return l;
  });
  const idx = baseLayers.findIndex((l) => l.id === FIRST_ROAD);
  const lblIdx = baseLayers.findIndex((l) => l.id === FIRST_LABEL);
  const below = baseLayers.slice(0, idx), roads = baseLayers.slice(idx, lblIdx), labels = baseLayers.slice(lblIdx);

  const ours: LayerSpecification[] = [
    { id: "hillshade", type: "hillshade", source: "dem",
      paint: { "hillshade-exaggeration": 0.42, "hillshade-shadow-color": "#4d5961", "hillshade-highlight-color": "#ffffff",
               "hillshade-accent-color": "#6b767d", "hillshade-illumination-direction": 315 } },
    { id: "mask", type: "fill", source: "mask", paint: { "fill-color": "#f4f6f6", "fill-opacity": 0.62 } },
    { id: "ipc-fill", type: "fill", source: "ipc", "source-layer": "ipc", layout: { visibility: "none" },
      paint: { "fill-color": ["match", ["to-number", ["get", "phase"]], 1, IPC_COLORS[0], 2, IPC_COLORS[1], 3, IPC_COLORS[2], 4, IPC_COLORS[3], 5, IPC_COLORS[4], "#cccccc"],
               "fill-opacity": IPC_FILL } },
    ...(["adm1", "adm2"] as const).flatMap((lv): LayerSpecification[] => [
      { id: `${lv}-fill`, type: "fill", source: lv, "source-layer": lv, layout: { visibility: lv === "adm1" ? "visible" : "none" },
        paint: { "fill-color": ["to-color", ["coalesce", ["feature-state", "c"], "rgba(0,0,0,0)"]], "fill-opacity": statFill() } },
      { id: `${lv}-hatch`, type: "fill", source: lv, "source-layer": lv, layout: { visibility: lv === "adm1" ? "visible" : "none" },
        paint: { "fill-pattern": "hatch", "fill-opacity": statPattern("provisional") } },
      { id: `${lv}-dots`, type: "fill", source: lv, "source-layer": lv, layout: { visibility: lv === "adm1" ? "visible" : "none" },
        paint: { "fill-pattern": "dots", "fill-opacity": statPattern("unverified") } },
    ]),
    // Relief over the choropleth: faint shadows only, so class colours stay readable and the mountains still show.
    // "Flat" turns it off for exact colours.
    { id: "relief-over", type: "hillshade", source: "dem",
      paint: { "hillshade-exaggeration": 0.38, "hillshade-shadow-color": "rgba(14,26,32,0.32)", "hillshade-highlight-color": "rgba(255,255,255,0.16)",
               "hillshade-accent-color": "rgba(0,0,0,0)", "hillshade-illumination-direction": 315 } },
    { id: "pegmatite-fill", type: "fill", source: "pegmatite", layout: { visibility: "none" },
      paint: { "fill-color": MINERAL_COLORS.rare, "fill-opacity": PEGMATITE_FILL } },
    { id: "pegmatite-line", type: "line", source: "pegmatite", layout: { visibility: "none" },
      paint: { "line-color": MINERAL_COLORS.rare, "line-width": ["interpolate", ["linear"], ["zoom"], 5, 0.8, 10, 1.6], "line-opacity": PEGMATITE_LINE } },
    // Basins: an invisible fill takes the pointer; the lines are the divides. A traced basin's upstream basins
    // are tinted, the basins its water flows on to are outlined with a dash, and the basin itself is outlined in ink.
    { id: "basin-fill", type: "fill", source: "basin", layout: { visibility: "none" }, paint: { "fill-color": "#000000", "fill-opacity": 0 } },
    { id: "basin-up", type: "fill", source: "basin", filter: basinTrace(null, "up"), layout: { visibility: "none" },
      paint: { "fill-color": WATER_INK, "fill-opacity": 0.2 } },
    { id: "basin-line", type: "line", source: "basin", layout: { visibility: "none", "line-join": "round" },
      paint: { "line-color": BASIN_INK, "line-opacity": ["match", ["get", "lvl"], 4, 0.9, 0.55],
               "line-width": ["interpolate", ["linear"], ["zoom"], 5, ["match", ["get", "lvl"], 4, 1.6, 0.5], 10, ["match", ["get", "lvl"], 4, 2.6, 1.1]] } },
    { id: "basin-down", type: "line", source: "basin", filter: basinTrace(null, "down"), layout: { visibility: "none", "line-join": "round" },
      paint: { "line-color": TRACE_INK, "line-width": 1.6, "line-dasharray": [3, 2] } },
    { id: "basin-sel", type: "line", source: "basin", filter: basinTrace(null, "self"), layout: { visibility: "none", "line-join": "round" },
      paint: { "line-color": TRACE_INK, "line-width": 2.6 } },
  ];
  const lines: LayerSpecification[] = [
    // A canal is a light channel between two dark banks: it reads on a dark class colour and a light one alike.
    { id: "canal-case", type: "line", source: "water", "source-layer": "water", filter: ["==", ["get", "class"], "canal"],
      layout: { visibility: "none" },
      paint: { "line-color": "rgba(255,255,255,0.88)", "line-width": ["interpolate", ["linear"], ["zoom"], 7, 1.7, 13, 3.8] } },
    { id: "canal-lines", type: "line", source: "water", "source-layer": "water", filter: ["==", ["get", "class"], "canal"],
      layout: { visibility: "none" },
      paint: { "line-color": CANAL_INK, "line-width": ["interpolate", ["linear"], ["zoom"], 7, 0.5, 13, 1],
               "line-gap-width": ["interpolate", ["linear"], ["zoom"], 7, 0.7, 13, 1.8] } },
    // The modelled network. Width follows the land upstream, on a log scale: a stream of 10 km2 is a hairline,
    // the Amu Darya the widest line. The trace layers draw over it; a reach is easier to hit than it is wide.
    { id: "rivers-lines", type: "line", source: "rivers", "source-layer": "rivers", layout: { visibility: "none", "line-cap": "round", "line-join": "round" },
      paint: { "line-color": RIVER_INK, "line-opacity": 0.9, "line-width": ["interpolate", ["linear"], ["zoom"],
        4, riverWidth(0.25, 2.2), 8, riverWidth(0.35, 3.4), 12, riverWidth(0.6, 5)] } },
    { id: "water-lines", type: "line", source: "water", "source-layer": "water", filter: ["!=", ["get", "class"], "canal"],
      layout: { visibility: "none", "line-cap": "round" },
      paint: { "line-color": "#2f78a8", "line-width": ["interpolate", ["linear"], ["zoom"],
        5, ["match", ["get", "class"], "river", 0.8, 0.15], 8, ["match", ["get", "class"], "river", 1.5, 0.4],
        10, ["match", ["get", "class"], "river", 2.2, 0.8], 13, ["match", ["get", "class"], "river", 3.2, 1.4]], "line-opacity": 0.85 } },
    { id: "road-lines", type: "line", source: "roads", "source-layer": "roads", layout: { visibility: "none", "line-cap": "round", "line-join": "round" },
      paint: { "line-color": ["match", ["get", "class"], ["trunk", "motorway", "trunk_link"], "#9c3d1b", ["primary", "primary_link"], "#b8642f", ["secondary", "secondary_link"], "#c98a4f", "#8b8f8f"],
               "line-width": ["interpolate", ["linear"], ["zoom"], 5, ["match", ["get", "class"], ["trunk", "motorway"], 1.2, ["primary"], 0.6, ["secondary"], 0.3, 0.1], 8, ["match", ["get", "class"], ["trunk", "motorway"], 2.2, ["primary"], 1.4, ["secondary"], 0.8, 0.3],
                 10, ["match", ["get", "class"], ["trunk", "motorway"], 3.2, ["primary"], 2.4, ["secondary"], 1.5, 0.7], 13, ["match", ["get", "class"], ["trunk", "motorway"], 4.6, ["primary"], 3.4, ["secondary"], 2.4, 1.2]] } },
    { id: "alt-lines", type: "line", source: "alt", "source-layer": "alt_gb2", layout: { visibility: "none" },
      paint: { "line-color": "#c2185b", "line-width": 1.2, "line-dasharray": [2, 2], "line-opacity": 0.9 } },
    { id: "adm2-line", type: "line", source: "adm2", "source-layer": "adm2", minzoom: 5,
      paint: { "line-color": "#3b454c", "line-opacity": ["interpolate", ["linear"], ["zoom"], 5, 0.18, 8, 0.42], "line-width": ["interpolate", ["linear"], ["zoom"], 5, 0.3, 10, 0.9] } },
    { id: "adm1-line", type: "line", source: "adm1", "source-layer": "adm1",
      paint: { "line-color": "#12171c", "line-opacity": 0.72, "line-width": ["interpolate", ["linear"], ["zoom"], 4, 0.6, 9, 1.6] } },
    { id: "hover-line", type: "line", source: "adm1", "source-layer": "adm1",
      paint: { "line-color": "#12171c", "line-width": ["case", ["boolean", ["feature-state", "hover"], false], 2.2, 0] } },
    { id: "hover-line2", type: "line", source: "adm2", "source-layer": "adm2",
      paint: { "line-color": "#12171c", "line-width": ["case", ["boolean", ["feature-state", "hover"], false], 2, 0] } },
    { id: "sel-casing", type: "line", source: "adm1", "source-layer": "adm1", filter: ["==", ["get", "entity_id"], ""],
      paint: { "line-color": "#ffffff", "line-width": 6, "line-opacity": 0.9 } },
    { id: "sel-line", type: "line", source: "adm1", "source-layer": "adm1", filter: ["==", ["get", "entity_id"], ""],
      paint: { "line-color": "#12171c", "line-width": 2.6 } },
    { id: "sel-casing2", type: "line", source: "adm2", "source-layer": "adm2", filter: ["==", ["get", "entity_id"], ""],
      paint: { "line-color": "#ffffff", "line-width": 5, "line-opacity": 0.9 } },
    { id: "sel-line2", type: "line", source: "adm2", "source-layer": "adm2", filter: ["==", ["get", "entity_id"], ""],
      paint: { "line-color": "#12171c", "line-width": 2.2 } },
    // The place a selection is compared with: the same ink, dashed, so the two are told apart without colour.
    ...(["adm1", "adm2"] as const).flatMap((lv): LayerSpecification[] => [
      { id: `cmp-casing-${lv}`, type: "line", source: lv, "source-layer": lv, filter: ["==", ["get", "entity_id"], ""],
        paint: { "line-color": "#ffffff", "line-width": lv === "adm1" ? 6 : 5, "line-opacity": 0.9 } },
      { id: `cmp-line-${lv}`, type: "line", source: lv, "source-layer": lv, filter: ["==", ["get", "entity_id"], ""],
        paint: { "line-color": "#12171c", "line-width": lv === "adm1" ? 2.6 : 2.2, "line-dasharray": [2, 1.5] } },
    ]),
    // A traced river goes over every other line, so it can be followed across roads and boundaries.
    { id: "rivers-trace-case", type: "line", source: "rivers", "source-layer": "rivers", filter: riverTrace(null, "any"),
      layout: { visibility: "none", "line-cap": "round", "line-join": "round" },
      paint: { "line-color": "#ffffff", "line-opacity": 0.92, "line-width": ["interpolate", ["linear"], ["zoom"], 4, riverWidth(3, 5), 12, riverWidth(4, 8)] } },
    { id: "rivers-up", type: "line", source: "rivers", "source-layer": "rivers", filter: riverTrace(null, "up"),
      layout: { visibility: "none", "line-cap": "round", "line-join": "round" },
      paint: { "line-color": TRACE_INK, "line-width": ["interpolate", ["linear"], ["zoom"], 4, riverWidth(0.9, 2.6), 12, riverWidth(1.4, 5)] } },
    { id: "rivers-down", type: "line", source: "rivers", "source-layer": "rivers", filter: riverTrace(null, "down"),
      layout: { visibility: "none", "line-join": "round" },
      paint: { "line-color": TRACE_INK, "line-width": ["interpolate", ["linear"], ["zoom"], 4, riverWidth(1.2, 2.6), 12, riverWidth(1.8, 5)],
               "line-dasharray": [2, 1.2] } },
    { id: "rivers-sel", type: "line", source: "rivers", "source-layer": "rivers", filter: riverTrace(null, "self"),
      layout: { visibility: "none", "line-cap": "round", "line-join": "round" },
      paint: { "line-color": TRACE_INK, "line-width": ["interpolate", ["linear"], ["zoom"], 4, 3, 12, 6] } },
  ];
  const nameExpr = lang === "en" ? ["get", "en"] : lang === "prs" ? ["coalesce", ["get", "prs"], ["get", "en"]] : ["coalesce", ["get", "ps"], ["get", "prs"], ["get", "en"]];
  const font = ["Noto Sans Medium"];
  const pointsAndLabels: LayerSpecification[] = [
    { id: "quakes", type: "circle", source: "earthquakes", layout: { visibility: "none" },
      paint: { "circle-radius": ["interpolate", ["exponential", 1.6], ["get", "m"], 2.5, 1.5, 4, 2.6, 5, 5, 6, 10, 7.5, 22],
               "circle-color": ["interpolate", ["linear"], ["coalesce", ["get", "d"], 10], 0, "#a8361f", 70, "#e8794a", 200, "#f3a674", 300, "#f9cba8"],
               "circle-opacity": 0.62, "circle-stroke-color": "#ffffff", "circle-stroke-width": 0.6 } },
    // Water bodies: a blue ring at the point, the name beside it. A lake's outline is not in the gazetteer.
    { id: "waterbody-dots", type: "circle", source: "waterbody", layout: { visibility: "none" },
      paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 5, 2.4, 10, 4.2], "circle-color": "#ffffff",
               "circle-stroke-color": WATER_INK, "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], 5, 1.2, 10, 1.8] } },
    { id: "waterbody-labels", type: "symbol", source: "waterbody", minzoom: 6.5,
      layout: { visibility: "none", "text-field": featureName(lang) as never, "text-font": ["Noto Sans Italic"], "text-size": 10.5,
                "text-variable-anchor": ["left", "right", "top", "bottom"], "text-radial-offset": 0.7, "text-justify": "auto",
                "text-max-width": 8 },
      paint: { "text-color": WATER_INK, "text-halo-color": "rgba(255,255,255,0.92)", "text-halo-width": 1.4 } },
    // Ranges, plains and valleys are named across the ground they cover; summits get a triangle and, for peaks, a height.
    { id: "landform-areas", type: "symbol", source: "landform", "source-layer": "landform",
      filter: ["in", ["get", "sub"], ["literal", LANDFORM_AREAS]],
      layout: { visibility: "none", "text-field": featureName(lang) as never, "text-font": ["Noto Sans Italic"],
                "text-size": ["interpolate", ["linear"], ["zoom"], 5, ["match", ["get", "sub"], "range", 11, 9.5], 10, ["match", ["get", "sub"], "range", 13.5, 11.5]],
                "text-letter-spacing": lang === "en" ? ["match", ["get", "sub"], "range", 0.18, 0.08] : 0, "text-max-width": 9,
                "symbol-sort-key": ["match", ["get", "sub"], "range", 0, "desert", 1, "plain", 2, "plateau", 2, 3], "text-padding": 6 },
      paint: { "text-color": LANDFORM_INK, "text-halo-color": "rgba(255,255,255,0.88)", "text-halo-width": 1.4 } },
    { id: "landform-summits", type: "symbol", source: "landform", "source-layer": "landform",
      filter: ["!", ["in", ["get", "sub"], ["literal", LANDFORM_AREAS]]],
      layout: { visibility: "none", "icon-image": "lf-peak", "icon-size": ["match", ["get", "sub"], "peak", 0.95, "mountain", 0.8, 0.6],
                "text-field": peakLabel(lang) as never, "text-font": ["Noto Sans Regular"], "text-size": ["match", ["get", "sub"], "peak", 11, 10],
                "text-anchor": "top", "text-offset": [0, 0.55], "text-max-width": 8, "text-optional": true,
                "symbol-sort-key": ["match", ["get", "sub"], "peak", 0, "mountain", ["case", ["has", "elev"], 1, 2], 3], "text-padding": 4 },
      paint: { "text-color": LANDFORM_INK, "text-halo-color": "rgba(255,255,255,0.9)", "text-halo-width": 1.3 } },
    // Basin names sit at a point inside each basin (one per basin, not one per tile): river basins from the
    // national view, sub-basins closer in.
    { id: "basin-labels", type: "symbol", source: "basin-label",
      filter: ["any", ["==", ["get", "lvl"], 4], [">=", ["zoom"], 7.5]],
      layout: { visibility: "none", "text-field": ["get", lang], "text-font": ["Noto Sans Italic"],
                "text-size": ["match", ["get", "lvl"], 4, 12, 10], "text-max-width": 8, "text-padding": 6,
                "symbol-sort-key": ["get", "lvl"], "text-letter-spacing": lang === "en" ? ["match", ["get", "lvl"], 4, 0.12, 0.04] : 0 },
      paint: { "text-color": BASIN_INK, "text-halo-color": "rgba(255,255,255,0.9)", "text-halo-width": 1.4 } },
    { id: "places-dots", type: "circle", source: "place", layout: { visibility: "none" }, minzoom: 6,
      filter: ["in", ["get", "sub"], ["literal", ["city", "town", "village"]]],
      paint: { "circle-radius": ["match", ["get", "sub"], "city", 4, "town", 2.6, 1.4], "circle-color": "#12171c", "circle-opacity": 0.7,
               "circle-stroke-color": "#ffffff", "circle-stroke-width": 0.8 } },
    { id: "pegmatite-label", type: "symbol", source: "pegmatite", minzoom: 6.5,
      layout: { visibility: "none", "text-field": ["get", "name"], "text-font": ["Noto Sans Regular"], "text-size": 10.5, "text-max-width": 7 },
      paint: { "text-color": "#3a2a86", "text-halo-color": "rgba(255,255,255,0.9)", "text-halo-width": 1.4 } },
    // Deposits are larger, with a dark outline, and drawn last. Occurrences, showings and records with no class
    // stay small with a white outline, so the eye is not told that every dot is a deposit.
    { id: "minerals", type: "circle", source: "mineral",
      layout: { visibility: "none", "circle-sort-key": ["match", ["get", "cls"], "deposit_large", 3, "deposit_medium", 2, "deposit_small", 1, 0] },
      paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"],
                 4, ["match", ["get", "cls"], "deposit_large", 5.5, "deposit_medium", 4.4, "deposit_small", 3.4, 2.1],
                 9, ["match", ["get", "cls"], "deposit_large", 10, "deposit_medium", 8, "deposit_small", 6.2, 4]],
               "circle-color": ["match", ["get", "fam"], ...MINERAL_FAMILIES.flatMap((f) => [f, MINERAL_COLORS[f]]), NO_FAMILY] as never,
               "circle-stroke-color": ["match", ["get", "cls"], DEPOSIT_CLASSES, "#12171c", "#ffffff"],
               "circle-stroke-width": ["match", ["get", "cls"], DEPOSIT_CLASSES, 1.3, 0.8] } },
    ...(Object.keys(POINT_STYLE) as (keyof typeof POINT_STYLE)[]).map((k): LayerSpecification => ({
      id: `pt-${k}`, type: "symbol", source: k, layout: { visibility: "none", "icon-image": `pt-${k}`, "icon-allow-overlap": true,
        "icon-size": ["interpolate", ["linear"], ["zoom"], 4, 0.45, 8, 0.75, 12, 1] } })),
    { id: "labels-adm1", type: "symbol", source: "labels", filter: ["==", ["get", "level"], 1], maxzoom: 8.5,
      layout: { "text-field": nameExpr as never, "text-font": font, "text-size": ["interpolate", ["linear"], ["zoom"], 4, 10, 8, 14],
                "text-max-width": 7, "text-padding": 4, "text-letter-spacing": lang === "en" ? 0.02 : 0 },
      paint: { "text-color": "#12171c", "text-halo-color": "rgba(255,255,255,0.92)", "text-halo-width": 1.6 } },
    { id: "labels-adm2", type: "symbol", source: "labels", filter: ["==", ["get", "level"], 2], minzoom: 7.2,
      layout: { "text-field": nameExpr as never, "text-font": ["Noto Sans Regular"], "text-size": ["interpolate", ["linear"], ["zoom"], 7, 9.5, 11, 13],
                "text-max-width": 7, "text-padding": 3 },
      paint: { "text-color": "#2c343b", "text-halo-color": "rgba(255,255,255,0.9)", "text-halo-width": 1.4 } },
  ];
  return {
    version: 8,
    glyphs: `${origin()}/glyphs/{fontstack}/{range}.pbf`,
    sprite: `${origin()}/sprites/light`,
    sources: {
      protomaps: { type: "vector", url: basemapUrl(), attribution: "© OpenStreetMap contributors, Protomaps" },
      dem: { type: "raster-dem", tiles: [`${origin()}/terrain/{z}/{x}/{y}.png`], encoding: "terrarium", tileSize: 256, maxzoom: 12,
             attribution: "Terrain: Mapzen terrarium (AWS Open Data)" },
      mask: { type: "geojson", data: "/api/mask.geojson" },
      // Zoom ranges here are the ones the public copy's archives are drawn for (backend/naqsha/publish/tile_archives.py).
      adm1: layerSource("adm1", 0, 12, { promoteId: "entity_id", attribution: "Boundaries: OCHA COD-AB v04 (CC BY-IGO)" }),
      // Districts from zoom 3: a phone opens the whole country at about 3.7, where MapLibre asks for zoom-3 tiles.
      adm2: layerSource("adm2", 3, 12, { promoteId: "entity_id" }),
      alt: layerSource("alt_gb2", 5, 12),
      roads: layerSource("roads", 5, 13),
      water: layerSource("water", 5, 13),
      ipc: layerSource("ipc", 0, 10, { attribution: "FEWS NET" }),
      landform: layerSource("landform", 5, 12, { attribution: "Names: GeoNames (CC BY 4.0)" }),
      rivers: layerSource("rivers", 4, 11, { attribution: "Rivers and basins: HydroATLAS (CC BY 4.0)" }),
      basin: { type: "geojson", data: { type: "FeatureCollection", features: [] }, attribution: "Rivers and basins: HydroATLAS (CC BY 4.0)" },
      "basin-label": { type: "geojson", data: { type: "FeatureCollection", features: [] } },
      waterbody: { type: "geojson", data: { type: "FeatureCollection", features: [] }, attribution: "Names: GeoNames (CC BY 4.0)" },
      labels: { type: "geojson", data: "/api/labels.geojson" },
      earthquakes: { type: "geojson", data: { type: "FeatureCollection", features: [] } },
      place: { type: "geojson", data: { type: "FeatureCollection", features: [] } },
      mineral: { type: "geojson", data: { type: "FeatureCollection", features: [] }, attribution: "Minerals: USGS OFR 2007-1214" },
      pegmatite: { type: "geojson", data: { type: "FeatureCollection", features: [] } },
      ...Object.fromEntries(Object.keys(POINT_STYLE).map((k) => [k, { type: "geojson", data: { type: "FeatureCollection", features: [] } }])),
    } as StyleSpecification["sources"],
    // Province and district names go last so they win label placement over basemap towns.
    layers: [...below, ...ours, ...roads, ...lines, ...pointsAndLabels.filter((l) => !l.id.startsWith("labels-")), ...labels,
      ...pointsAndLabels.filter((l) => l.id.startsWith("labels-"))],
  };
}

// Sequential ramps (one hue, light to dark). Teal for neutral/better, orange-red when higher is worse.
export const RAMP_TEAL = ["#e3f1ee", "#bfe0da", "#8cc7be", "#57a9a0", "#2f8a83", "#186b67", "#0b4b4a"];
export const RAMP_RED = ["#fdebdd", "#f9cba8", "#f3a674", "#e8794a", "#cf5230", "#a8361f", "#7a2414"];
