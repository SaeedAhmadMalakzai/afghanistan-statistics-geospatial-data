import { useEffect, useRef } from "react";
import maplibregl, { type FilterSpecification, type Map as MLMap, type MapGeoJSONFeature, type PointLike } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { Protocol } from "pmtiles";
import type { Feature, FeatureCollection } from "geojson";
import { layers as pmLayers, namedFlavor } from "@protomaps/basemaps";
import type { Lang, Status } from "../api";
import { addImages, basinTrace, buildStyle, DEPOSIT_CLASSES, featureName, IPC_FILL, peakLabel, PEGMATITE_FILL, PEGMATITE_LINE, POINT_STYLE,
  riverTrace, statFill, statPattern, type Opacity, type Trace } from "./style";
import { highlightStore, prefersReducedMotion } from "../lib";
import { t } from "../i18n";

export type Terrain = "flat" | "shade" | "3d";
export type Overlay = "health" | "education" | "market" | "airport" | "infrastructure" | "disasters" | "place" | "earthquakes"
  | "ipc" | "roads" | "water" | "canal" | "alt" | "mineral" | "pegmatite" | "terrain" | "landform" | "waterbody" | "rivers" | "basin";
/** Which mineral records are drawn: one commodity group or all, and whether occurrences and showings are left out. */
export interface MineralFilter { group: string | null; depositsOnly: boolean }

export interface HoverInfo { kind: "unit" | "point"; id: string; x: number; y: number; props: Record<string, unknown> }

interface Props {
  lang: Lang;
  level: 1 | 2;
  colors: Record<string, string>;
  status: Record<string, Status>;
  selected: string | null;
  compare: string | null;    // a second place, outlined while the two are compared
  dimOutside: string | null; // province id: dim districts outside it
  opacity: Opacity;
  overlays: Set<Overlay>;
  terrain: Terrain;
  minMag: number;
  minerals: MineralFilter;
  trace: Trace | null;
  /** Where to frame the map. `n` counts requests, so asking for the same box twice still moves the map. */
  fit: Fit | null;
  /** The room the map must keep free, in physical pixels, read only when it frames (a layout change never re-zooms).
   *  `clearControls: false` leaves MapLibre's own controls out of the margins (the whole-country frame). */
  framePadding: (clearControls?: boolean) => maplibregl.PaddingOptions;
  pin: [number, number] | null;
  onHover: (h: HoverInfo | null) => void;
  onSelect: (id: string) => void;
  onPoint: (props: Record<string, unknown>, layer: string) => void;
}

export const AF_BOUNDS: [number, number, number, number] = [60.4, 29.3, 75.0, 38.6];
/** The scale bar's widest (MapLibre's own default). App keeps a framed place clear of it. */
export const SCALE_MAX_PX = 100;
export interface Fit { box: [number, number, number, number]; n: number }
/** In the whole-country frame MapLibre's controls (physical bottom-right) sit over Pakistan, a corner of the box that
 *  Afghanistan does not reach, so that frame does not make room for them; a phone keeps the country at full width. The
 *  first load uses the same frame, so it matches "Whole country". */
const isWholeCountry = (box: Fit["box"]) => box.every((v, i) => v === AF_BOUNDS[i]);
const POINT_LAYERS = [...Object.keys(POINT_STYLE).map((k) => `pt-${k}`), "minerals", "quakes", "places-dots",
  "landform-summits", "landform-areas", "waterbody-dots", "waterbody-labels"];
const LANDFORM_LAYERS = ["landform-areas", "landform-summits"];
const WATERBODY_LAYERS = ["waterbody-dots", "waterbody-labels"];
// Areas that say what they are on hover and open their panel on a click. A pegmatite field lies inside a
// basin, so it is asked first; with neither layer on, a click goes to the province or district underneath.
const AREA_LAYERS = ["pegmatite-fill", "basin-fill"];
const PEGMATITE_LAYERS = ["pegmatite-fill", "pegmatite-line", "pegmatite-label"];
const RIVER_TRACE_LAYERS = ["rivers-trace-case", "rivers-up", "rivers-down", "rivers-sel"];
const BASIN_LAYERS = ["basin-fill", "basin-line", "basin-labels"];
const BASIN_TRACE_LAYERS = ["basin-up", "basin-down", "basin-sel"];
/** A river line is a pixel or two wide: the pointer is first looked for on it, then this far around it. */
const RIVER_HIT_PX = [2, 6];
const BASE_LANG: Record<Lang, string> = { en: "en", prs: "fa", ps: "fa" }; // Protomaps has no Pashto labels; Persian script is closest.
/** One label point per named basin, worded "Helmand basin" in each language, so a basin's name is not read as
 *  the river's or a town's. An unnamed basin gets no label. */
function labelPoints(fc: FeatureCollection): FeatureCollection {
  return { type: "FeatureCollection", features: fc.features.flatMap((f): Feature[] => {
    const pp = f.properties || {};
    const name = typeof pp.name === "string" && pp.name ? pp.name : null;
    if (!name || typeof pp.lx !== "number" || typeof pp.ly !== "number") return [];
    const local: string = typeof pp.local === "string" && pp.local ? pp.local : name;
    return [{ type: "Feature", geometry: { type: "Point", coordinates: [pp.lx, pp.ly] },
      properties: { en: t("en", "basinOf", { name }), prs: t("prs", "basinOf", { name: local }), ps: t("ps", "basinOf", { name: local }), lvl: pp.lvl } }];
  }) };
}
/** MapLibre's own words: the canvas's name and its buttons. Its `locale` option is read once, when the map is made, so a
 *  change of language relabels what is already on the page (relabel below). */
const ML_WORDS: [selector: string, mlKey: string, ourKey: string][] = [
  [".maplibregl-ctrl-zoom-in", "NavigationControl.ZoomIn", "mlZoomIn"],
  [".maplibregl-ctrl-zoom-out", "NavigationControl.ZoomOut", "mlZoomOut"],
  [".maplibregl-ctrl-compass", "NavigationControl.ResetBearing", "mlNorth"],
  [".maplibregl-ctrl-attrib-button", "AttributionControl.ToggleAttribution", "mlAttrib"],
  [".maplibregl-marker", "Marker.Title", "mlMarker"],
];
const mlLocale = (lang: Lang): Record<string, string> =>
  Object.fromEntries([["Map.Title", t(lang, "map")], ...ML_WORDS.map(([, k, ours]) => [k, t(lang, ours)])]);
function relabel(map: MLMap, root: HTMLElement, lang: Lang) {
  map.getCanvas().setAttribute("aria-label", t(lang, "map"));
  for (const [sel, , key] of ML_WORDS) {
    root.querySelectorAll(sel).forEach((b) => {
      b.setAttribute("aria-label", t(lang, key));
      if (b.hasAttribute("title")) b.setAttribute("title", t(lang, key));
    });
  }
}
let rtlRequested = false;
let protocolAdded = false;

export default function MapView(p: Props) {
  const el = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MLMap | null>(null);
  const ready = useRef(false);
  const hovered = useRef<{ src: string; id: string } | null>(null);
  const loadedLayers = useRef<Set<string>>(new Set());
  const props = useRef(p);
  props.current = p;
  const marker = useRef<maplibregl.Marker | null>(null);

  // Create the map once.
  useEffect(() => {
    if (!el.current) return;
    if (!protocolAdded) { maplibregl.addProtocol("pmtiles", new Protocol().tile); protocolAdded = true; }
    if (!rtlRequested) {
      rtlRequested = true;
      maplibregl.setRTLTextPlugin("/vendor/mapbox-gl-rtl-text.js", true).catch(() => { /* labels fall back to unshaped text */ });
    }
    const map = new maplibregl.Map({
      container: el.current, style: buildStyle(p.lang), bounds: AF_BOUNDS, fitBoundsOptions: { padding: p.framePadding(false) },
      minZoom: 3.5, maxZoom: 15, maxPitch: 70, attributionControl: { compact: true }, hash: false, dragRotate: true,
      cooperativeGestures: false, fadeDuration: 150, locale: mlLocale(p.lang),
    });
    map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "bottom-right");
    map.addControl(new maplibregl.ScaleControl({ unit: "metric", maxWidth: SCALE_MAX_PX }), "bottom-right");
    map.on("styleimagemissing", () => addImages(map));
    map.on("load", () => {
      el.current?.querySelector(".maplibregl-ctrl-attrib")?.classList.remove("maplibregl-compact-show");
    });
    // The style is ready long before every tile is. The colours and layers must not wait for the relief tiles,
    // which on a first visit to the public copy are the slowest thing on the page.
    map.once("style.load", () => {
      addImages(map);
      map.addSource("dem3d", { type: "raster-dem", tiles: [`${window.location.origin}/terrain/{z}/{x}/{y}.png`], encoding: "terrarium", tileSize: 256, maxzoom: 12 });
      ready.current = true;
      applyAll();
    });
    const fills = ["adm1-fill", "adm2-fill"];
    const visible = (ls: string[]) => ls.filter((l) => map.getLayer(l) && map.getLayoutProperty(l, "visibility") !== "none");
    /** The reach under the pointer; near a confluence, the one with more land upstream. */
    function riverAt(pt: maplibregl.Point): MapGeoJSONFeature | undefined {
      const ls = visible(["rivers-lines"]);
      if (!ls.length) return undefined;
      for (const r of RIVER_HIT_PX) {
        const box: [PointLike, PointLike] = [[pt.x - r, pt.y - r], [pt.x + r, pt.y + r]];
        const found = map.queryRenderedFeatures(box, { layers: ls });
        if (found.length) return found.sort((a, b) => Number(b.properties.up ?? 0) - Number(a.properties.up ?? 0))[0];
      }
      return undefined;
    }
    /** The area under the pointer: a pegmatite field, else the smallest basin, which carries the larger ones. */
    function areaAt(pt: maplibregl.Point): { props: Record<string, unknown>; layer: string } | undefined {
      const found = map.queryRenderedFeatures(pt, { layers: visible(AREA_LAYERS) });
      const peg = found.find((f) => f.layer.id === "pegmatite-fill");
      if (peg) return { props: { ...peg.properties }, layer: "pegmatite-fill" };
      const seen = new Set<unknown>();
      const basins = found.filter((f) => f.layer.id === "basin-fill" && !seen.has(f.properties.aid) && seen.add(f.properties.aid))
        .map((f) => ({ ...f.properties })).sort((a, b) => Number(b.lvl) - Number(a.lvl));
      return basins.length ? { props: { ...basins[0], _all: basins }, layer: "basin-fill" } : undefined;
    }
    map.on("mousemove", (e) => {
      const pts = map.queryRenderedFeatures(e.point, { layers: visible(POINT_LAYERS) });
      if (pts.length) {
        setHover(null);
        map.getCanvas().style.cursor = "pointer";
        props.current.onHover({ kind: "point", id: String(pts[0].id ?? ""), x: e.point.x, y: e.point.y, props: { ...pts[0].properties, _layer: pts[0].layer.id } });
        return;
      }
      const reach = riverAt(e.point);
      if (reach) {
        setHover(null);
        map.getCanvas().style.cursor = "pointer";
        props.current.onHover({ kind: "point", id: String(reach.properties.id ?? ""), x: e.point.x, y: e.point.y, props: { ...reach.properties, _layer: "rivers-lines" } });
        return;
      }
      const area = areaAt(e.point);
      if (area) {
        setHover(null);
        map.getCanvas().style.cursor = "pointer";
        props.current.onHover({ kind: "point", id: String(area.props.aid ?? ""), x: e.point.x, y: e.point.y, props: { ...area.props, _layer: area.layer } });
        return;
      }
      const f = map.queryRenderedFeatures(e.point, { layers: fills.filter((l) => map.getLayoutProperty(l, "visibility") !== "none") })[0] as MapGeoJSONFeature | undefined;
      if (!f) { setHover(null); map.getCanvas().style.cursor = ""; props.current.onHover(null); return; }
      const src = f.source as string, id = String(f.id);
      setHover({ src, id });
      map.getCanvas().style.cursor = "pointer";
      props.current.onHover({ kind: "unit", id, x: e.point.x, y: e.point.y, props: f.properties as Record<string, unknown> });
    });
    map.on("mouseout", () => { setHover(null); props.current.onHover(null); });
    map.on("click", (e) => {
      const pts = map.queryRenderedFeatures(e.point, { layers: visible(POINT_LAYERS) });
      if (pts.length) { props.current.onPoint(pts[0].properties as Record<string, unknown>, pts[0].layer.id); return; }
      const reach = riverAt(e.point);
      if (reach) { props.current.onPoint({ ...reach.properties }, "rivers-lines"); return; }
      const area = areaAt(e.point);
      if (area) { props.current.onPoint(area.props, area.layer); return; }
      const f = map.queryRenderedFeatures(e.point, { layers: fills.filter((l) => map.getLayoutProperty(l, "visibility") !== "none") })[0];
      if (f?.id) props.current.onSelect(String(f.id));
    });
    function setHover(h: { src: string; id: string } | null) {
      const prev = hovered.current;
      if (prev && (!h || prev.id !== h.id)) map.setFeatureState({ source: prev.src, sourceLayer: prev.src, id: prev.id }, { hover: false });
      if (h) map.setFeatureState({ source: h.src, sourceLayer: h.src, id: h.id }, { hover: true });
      hovered.current = h;
    }
    mapRef.current = map;
    // Test hook: `?debug` exposes the map so scripted checks can wait for tiles.
    if (new URLSearchParams(window.location.search).has("debug")) (window as unknown as { __map: MLMap }).__map = map;
    return () => { map.remove(); mapRef.current = null; ready.current = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function applyAll() { applyChoropleth(); applyLevel(); applySelection(); applyOverlays(); applyTerrain(); applyMag(); applyMinerals(); applyTrace(); applyOpacity(); }

  function applyChoropleth() {
    const map = mapRef.current;
    if (!map || !ready.current) return;
    const src = `adm${props.current.level}`;
    for (const s of ["adm1", "adm2"]) map.removeFeatureState({ source: s, sourceLayer: s });
    const { colors, status, dimOutside } = props.current;
    for (const [id, c] of Object.entries(colors)) {
      map.setFeatureState({ source: src, sourceLayer: src, id }, { c, st: status[id] || "verified", dim: !!dimOutside && !id.startsWith(dimOutside) });
    }
  }

  function applyLevel() {
    const map = mapRef.current;
    if (!map || !ready.current) return;
    const lv = props.current.level;
    // The IPC overlay is its own area fill; drawing both would mix two colour scales into new colours.
    const ipc = props.current.overlays.has("ipc");
    for (const l of [1, 2]) for (const k of ["fill", "hatch", "dots"]) map.setLayoutProperty(`adm${l}-${k}`, "visibility", l === lv && !ipc ? "visible" : "none");
  }

  function applySelection() {
    const map = mapRef.current;
    if (!map || !ready.current) return;
    const id = props.current.selected || "";
    const isDistrict = id.length === 6;
    map.setFilter("sel-line", ["==", ["get", "entity_id"], isDistrict ? "" : id]);
    map.setFilter("sel-casing", ["==", ["get", "entity_id"], isDistrict ? "" : id]);
    map.setFilter("sel-line2", ["==", ["get", "entity_id"], isDistrict ? id : ""]);
    map.setFilter("sel-casing2", ["==", ["get", "entity_id"], isDistrict ? id : ""]);
    const other = props.current.compare || "";
    for (const lv of ["adm1", "adm2"]) {
      const f: FilterSpecification = ["==", ["get", "entity_id"], (other.length === 6) === (lv === "adm2") ? other : ""];
      map.setFilter(`cmp-casing-${lv}`, f);
      map.setFilter(`cmp-line-${lv}`, f);
    }
  }

  function applyOpacity() {
    const map = mapRef.current;
    if (!map || !ready.current) return;
    const { stat, ipc, pegmatite } = props.current.opacity;
    for (const lv of ["adm1", "adm2"]) {
      map.setPaintProperty(`${lv}-fill`, "fill-opacity", statFill(stat));
      map.setPaintProperty(`${lv}-hatch`, "fill-opacity", statPattern("provisional", stat));
      map.setPaintProperty(`${lv}-dots`, "fill-opacity", statPattern("unverified", stat));
    }
    map.setPaintProperty("ipc-fill", "fill-opacity", IPC_FILL * ipc);
    map.setPaintProperty("pegmatite-fill", "fill-opacity", PEGMATITE_FILL * pegmatite);
    map.setPaintProperty("pegmatite-line", "line-opacity", PEGMATITE_LINE * pegmatite);
  }

  function applyOverlays() {
    const map = mapRef.current;
    if (!map || !ready.current) return;
    const on = props.current.overlays;
    const vis = (layer: string, v: boolean) => map.getLayer(layer) && map.setLayoutProperty(layer, "visibility", v ? "visible" : "none");
    for (const k of Object.keys(POINT_STYLE)) { vis(`pt-${k}`, on.has(k as Overlay)); if (on.has(k as Overlay)) ensureData(k); }
    vis("places-dots", on.has("place")); if (on.has("place")) ensureData("place");
    vis("quakes", on.has("earthquakes")); if (on.has("earthquakes")) ensureData("earthquakes");
    vis("minerals", on.has("mineral")); if (on.has("mineral")) ensureData("mineral");
    for (const l of PEGMATITE_LAYERS) vis(l, on.has("pegmatite"));
    if (on.has("pegmatite")) ensureData("pegmatite");
    vis("ipc-fill", on.has("ipc"));
    applyLevel();
    vis("road-lines", on.has("roads"));
    vis("water-lines", on.has("water"));
    vis("canal-case", on.has("canal"));
    vis("canal-lines", on.has("canal"));
    for (const l of LANDFORM_LAYERS) vis(l, on.has("landform"));
    for (const l of WATERBODY_LAYERS) vis(l, on.has("waterbody"));
    if (on.has("waterbody")) ensureData("waterbody");
    vis("alt-lines", on.has("alt"));
    vis("rivers-lines", on.has("rivers"));
    for (const l of BASIN_LAYERS) vis(l, on.has("basin"));
    if (on.has("basin")) ensureData("basin");
    const tr = props.current.trace;
    for (const l of RIVER_TRACE_LAYERS) vis(l, on.has("rivers") && tr?.kind === "reach");
    for (const l of BASIN_TRACE_LAYERS) vis(l, on.has("basin") && tr?.kind === "basin");
  }

  function applyTrace() {
    const map = mapRef.current;
    if (!map || !ready.current) return;
    const tr = props.current.trace;
    map.setFilter("rivers-trace-case", riverTrace(tr, "any"));
    map.setFilter("rivers-up", riverTrace(tr, "up"));
    map.setFilter("rivers-down", riverTrace(tr, "down"));
    map.setFilter("rivers-sel", riverTrace(tr, "self"));
    map.setFilter("basin-up", basinTrace(tr, "up"));
    map.setFilter("basin-down", basinTrace(tr, "down"));
    map.setFilter("basin-sel", basinTrace(tr, "self"));
    applyOverlays();
  }

  function ensureData(name: string) {
    const map = mapRef.current;
    if (!map || loadedLayers.current.has(name)) return;
    loadedLayers.current.add(name);
    fetch(`/api/layer/${name}.geojson`).then((r) => r.json()).then((fc: FeatureCollection) => {
      (map.getSource(name) as maplibregl.GeoJSONSource | undefined)?.setData(fc);
      if (name === "basin") (map.getSource("basin-label") as maplibregl.GeoJSONSource | undefined)?.setData(labelPoints(fc));
    }).catch(() => loadedLayers.current.delete(name));
  }

  function applyTerrain() {
    const map = mapRef.current;
    if (!map || !ready.current) return;
    const t = props.current.terrain;
    for (const id of ["hillshade", "relief-over"]) map.setLayoutProperty(id, "visibility", t === "flat" ? "none" : "visible");
    if (t === "3d") {
      // At national scale real relief looks flat; 2x makes the Hindu Kush read without distorting valleys.
      map.setTerrain({ source: "dem3d", exaggeration: 2 });
      map.setSky({ "sky-color": "#d9e3e8", "horizon-color": "#f1f4f5", "fog-color": "#eef1f2", "sky-horizon-blend": 0.6, "horizon-fog-blend": 0.7, "fog-ground-blend": 0.35 });
      // From the national view, swing toward the Hindu Kush so the relief reads; deeper views keep their centre.
      const national = map.getZoom() < 6;
      if (map.getPitch() < 30) map.easeTo({
        pitch: 62, bearing: -18, duration: prefersReducedMotion() ? 0 : 1600,
        ...(national ? { center: [68.6, 34.9] as [number, number], zoom: 6.3 } : {}),
      });
    } else {
      map.setTerrain(null);
      if (map.getPitch() > 0) map.easeTo({ pitch: 0, bearing: 0, duration: prefersReducedMotion() ? 0 : 800 });
    }
  }

  function applyMag() {
    const map = mapRef.current;
    if (!map || !ready.current) return;
    map.setFilter("quakes", [">=", ["get", "m"], props.current.minMag]);
  }

  function applyMinerals() {
    const map = mapRef.current;
    if (!map || !ready.current) return;
    const { group, depositsOnly } = props.current.minerals;
    const parts: unknown[] = [];
    if (group) parts.push(["==", ["get", "sub"], group]);
    if (depositsOnly) parts.push(["in", ["get", "cls"], ["literal", DEPOSIT_CLASSES]]);
    map.setFilter("minerals", parts.length ? (["all", ...parts] as FilterSpecification) : null);
  }

  // List and chart rows highlight their unit on the map through a shared store.
  useEffect(() => highlightStore.subscribe(() => {
    const map = mapRef.current;
    if (!map || !ready.current) return;
    const prev = hovered.current;
    if (prev) map.setFeatureState({ source: prev.src, sourceLayer: prev.src, id: prev.id }, { hover: false });
    const id = highlightStore.get();
    if (!id) { hovered.current = null; return; }
    const src = id.length === 4 ? "adm1" : "adm2";
    map.setFeatureState({ source: src, sourceLayer: src, id }, { hover: true });
    hovered.current = { src, id };
  }), []);

  useEffect(() => {
    const map = mapRef.current;
    marker.current?.remove();
    marker.current = null;
    if (!map || !p.pin) return;
    const dot = document.createElement("div");
    dot.className = "pin";
    dot.setAttribute("aria-label", t(props.current.lang, "mlMarker"));
    marker.current = new maplibregl.Marker({ element: dot }).setLngLat(p.pin).addTo(map);
  }, [p.pin]);

  useEffect(() => {
    const map = mapRef.current;
    if (map && el.current) relabel(map, el.current, p.lang);
  }, [p.lang]);

  useEffect(applyChoropleth, [p.colors, p.status, p.level, p.dimOutside]);
  useEffect(applyLevel, [p.level]);
  useEffect(applySelection, [p.selected, p.compare]);
  useEffect(applyOpacity, [p.opacity]);
  useEffect(applyOverlays, [p.overlays]);
  useEffect(applyTerrain, [p.terrain]);
  useEffect(applyMag, [p.minMag]);
  useEffect(applyMinerals, [p.minerals]);
  useEffect(applyTrace, [p.trace]);

  // Language: swap label fields in place (no style reload, so data and state survive).
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready.current) return;
    const base = pmLayers("protomaps", namedFlavor("light"), { lang: BASE_LANG[p.lang] });
    for (const l of base) {
      const tf = (l as { layout?: Record<string, unknown> }).layout?.["text-field"];
      if (tf && map.getLayer(l.id)) map.setLayoutProperty(l.id, "text-field", tf);
    }
    const expr = p.lang === "en" ? ["get", "en"] : p.lang === "prs" ? ["coalesce", ["get", "prs"], ["get", "en"]] : ["coalesce", ["get", "ps"], ["get", "prs"], ["get", "en"]];
    map.setLayoutProperty("labels-adm1", "text-field", expr);
    map.setLayoutProperty("labels-adm2", "text-field", expr);
    map.setLayoutProperty("landform-areas", "text-field", featureName(p.lang));
    map.setLayoutProperty("landform-summits", "text-field", peakLabel(p.lang));
    map.setLayoutProperty("waterbody-labels", "text-field", featureName(p.lang));
    map.setLayoutProperty("basin-labels", "text-field", ["get", p.lang]);
    map.setLayoutProperty("landform-areas", "text-letter-spacing", p.lang === "en" ? ["match", ["get", "sub"], "range", 0.18, 0.08] : 0);
  }, [p.lang]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !p.fit) return;
    const [x0, y0, x1, y1] = p.fit.box;
    map.fitBounds([[x0, y0], [x1, y1]], {
      padding: props.current.framePadding(!isWholeCountry(p.fit.box)),
      duration: prefersReducedMotion() ? 0 : 1100, maxZoom: 10.5, pitch: props.current.terrain === "3d" ? 55 : 0,
    });
  }, [p.fit]);

  return <div ref={el} className="map" role="region" aria-label={t(p.lang, "mapLabel")} />;
}
