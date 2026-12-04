import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { PaddingOptions } from "maplibre-gl";
import { api, askOnce, type AskAnswer, type Choropleth, type LabelProps, type Lang, type Meta, type Profile, type SearchResult } from "./api";
import { PUBLIC_SITE } from "./config";
import { isRtl, nameOf, t } from "./i18n";
import { afterBack, backStep, classify, hasMap, mappable, panelView, PHONE_QUERY, quantileBreaks, readUrl, usefulBreaks, useMedia, VIEW_DEPTH, writeUrl,
  type BBox, type Page, type PanelView, type ViewState } from "./lib";
import MapView, { AF_BOUNDS, SCALE_MAX_PX, type Fit, type MineralFilter, type Overlay, type Terrain } from "./map/MapView";
import { FULL_OPACITY, type Opacity, type Trace } from "./map/style";
import { levelOnPlace } from "./placeFacts";
import { About } from "./pages/About";
import { Admin } from "./pages/Admin";
import { Coverage } from "./pages/Coverage";
import { Sources } from "./pages/Sources";
import { AnswerView } from "./ui/Answer";
import { BackBar } from "./ui/BackBar";
import { ComparePanel, PlaceFinder } from "./ui/ComparePanel";
import { FeaturePanel, type PointPick, type TraceDir } from "./ui/FeaturePanel";
import { Intro } from "./ui/Intro";
import { LayersPanel } from "./ui/LayersPanel";
import { labelOf } from "./ui/Legend";
import { MapLegend } from "./ui/MapLegend";
import { MapTools } from "./ui/MapTools";
import { NationalFigure } from "./ui/NationalFigure";
import { PanelDivider, usePanelWidth } from "./ui/PanelDivider";
import { PhoneTopBar } from "./ui/PhoneTopBar";
import { PlacePanel } from "./ui/PlacePanel";
import { Search } from "./ui/Search";
import { SheetHandle, sheetPx, useSheet } from "./ui/Sheet";
import { SiteFooter } from "./ui/SiteFooter";
import { HTML_LANG, SiteHeader } from "./ui/SiteHeader";
import { StatPanel } from "./ui/StatPanel";
import { StatPicker } from "./ui/StatPicker";
import { Tooltip, hoverStore } from "./ui/Tooltip";

const LAYER_OF: Record<string, string> = { place: "places-dots", admin_center: "pt-admin", mineral: "minerals",
  landform: "landform-summits", waterbody: "waterbody-dots" };
const ALL_MINERALS: MineralFilter = { group: null, depositsOnly: false };
const BOTH_WAYS: TraceDir = { up: true, down: true };
const NO_INDICATORS: Meta["indicators"] = [];
const PAGE_KEY: Record<Exclude<Page, "map">, string> = { sources: "navSources", coverage: "navCoverage", about: "navAbout", admin: "admin" };
const VIEW_LABEL: Record<PanelView, string> = { stat: "statistic", picker: "statistic", place: "place", compare: "viewCompare",
  feature: "viewFeature", layers: "layers", answer: "viewAnswer" };
/** The point layers an answer may turn on with "Show on the map" (the earthquakes of a province). */
const ANSWER_OVERLAYS = new Set<string>(["earthquakes"]);
/** The least map MapLibre is left to frame into, so a crowded layout never makes it refuse to move. */
const MIN_FRAME_PX = 80;
/** How far below the top of the map the floating legend reaches once complete (offset, title, bar, source line).
 *  The map can frame a place before the legend has filled in, for example while the statistic still loads. */
const LEGEND_REACH_PX = 120;
/** MapLibre's controls in the bottom-right corner, which the map keeps clear of when it frames a place. */
const CTRL_SEL = [".maplibregl-ctrl-group", ".maplibregl-ctrl-scale", ".maplibregl-ctrl-attrib-button"]
  .map((c) => `.maplibregl-ctrl-bottom-right ${c}`).join(", ");

/** A picked reach or basin is traced from its depth-first number and count (connectors/hydro.py). */
function traceOf(pick: PointPick | null, dir: TraceDir): Trace | null {
  if (!pick || (pick.layer !== "rivers-lines" && pick.layer !== "basin-fill")) return null;
  const p = pick.props, o = Number(p.o), n = Number(p.n);
  if (!Number.isInteger(o) || !Number.isInteger(n)) return null;
  return pick.layer === "rivers-lines" ? { kind: "reach", id: Number(p.id), o, n, ...dir }
    : { kind: "basin", id: Number(p.id), o, n, level: Number(p.lvl), ...dir };
}

/** Which point is open, as a short key: a new point is a new view, so the panel starts at its top. */
const pickKey = (p: PointPick | null) => (p ? `${p.layer}:${String(p.props.fid ?? p.props.aid ?? p.props.id ?? p.props.name ?? "")}` : "");

/** Two paddings that together leave at least MIN_FRAME_PX of the length between them. */
function fitIn(a: number, b: number, total: number): [number, number] {
  const max = Math.max(0, total - MIN_FRAME_PX);
  if (a + b <= max) return [a, b];
  const k = max / (a + b);
  return [Math.floor(a * k), Math.floor(b * k)];
}

/** Visible: still in the page and not inside a hidden view. */
const shown = (el: Element | null | undefined): el is HTMLElement => !!el && el.isConnected && el.getClientRects().length > 0;
/** The search box is never handed focus back when a view closes: focusing it opens its list over the panel. */
const opener = (el: Element | null): Element | null => (el?.closest(".search") ? null : el);

export default function App() {
  const init = useMemo(readUrl, []);
  const [lang, setLang] = useState<Lang>(init.lang);
  const [page, setPage] = useState<Page>(init.page);
  const [indId, setIndId] = useState(init.i);
  const [level, setLevel] = useState<1 | 2>(init.l);
  const [ds, setDs] = useState<{ ds?: string; per?: string }>({ ds: init.ds, per: init.per });
  const [disagg, setDisagg] = useState(init.dis || "total");
  const [selected, setSelected] = useState<string | null>(init.p);
  const [vs, setVs] = useState<string | null>(init.vs ?? null);      // the place the selection is compared with
  const [finding, setFinding] = useState(false);                     // the finder for that place is open
  const [overlays, setOverlays] = useState<Set<Overlay>>(() => new Set());
  const [terrain, setTerrain] = useState<Terrain>("shade");
  const [minMag, setMinMag] = useState(4.5);
  const [minerals, setMinerals] = useState<MineralFilter>(ALL_MINERALS);
  const [opacity, setOpacity] = useState<Opacity>(FULL_OPACITY);
  const [fit, setFit] = useState<Fit | null>(null);
  const [pin, setPin] = useState<[number, number] | null>(null);
  const [pick, setPick] = useState<PointPick | null>(null);
  const [traceDir, setTraceDir] = useState<TraceDir>(BOTH_WAYS);
  const trace = useMemo(() => traceOf(pick, traceDir), [pick, traceDir]);
  const [meta, setMeta] = useState<Meta | null>(null);
  const [metaErr, setMetaErr] = useState<string | null>(null);
  const [names, setNames] = useState<Record<string, LabelProps>>({});
  const [ch, setCh] = useState<Choropleth | null>(null);
  const [chLoading, setChLoading] = useState(false);
  const [chErr, setChErr] = useState<string | null>(null);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [profLoading, setProfLoading] = useState(false);
  const [profErr, setProfErr] = useState<string | null>(null);
  const [profileB, setProfileB] = useState<Profile | null>(null);
  const [profBErr, setProfBErr] = useState<string | null>(null);
  const [picking, setPicking] = useState(false);                     // the statistic picker is open
  // The front door: the intro and start maps head the statistic view until the reader chooses a statistic, a place or a
  // search result. A first load with no statistic, place or page in the address starts there; the wordmark returns to it.
  const [home, setHome] = useState(Boolean(init.home));
  // The statistic whose national figure the reader hid from over the map. Choosing another statistic clears it (during
  // render, so no frame shows the old state), so coming back to the hidden one shows its figure again.
  const [figHiddenFor, setFigHiddenFor] = useState<string | null>(null);
  if (figHiddenFor !== null && figHiddenFor !== indId) setFigHiddenFor(null);
  const [layersOpen, setLayersOpen] = useState(false);               // the layer list: a popover on desktop, a view on phones
  // An answer the reader showed on the map: it heads the panel over the statistic view, under any place it opened.
  const [answer, setAnswer] = useState<{ q: string; a: AskAnswer } | null>(null);
  const fitNext = useRef(Boolean(init.p));
  const fitBoth = useRef(Boolean(init.vs));
  const mobile = useMedia(PHONE_QUERY);
  const [panelWidth, setPanelWidth] = usePanelWidth();
  const sideRef = useRef<HTMLElement>(null);
  const bodyRef = useRef<HTMLDivElement>(null);
  const backRef = useRef<HTMLButtonElement>(null);
  const stageRef = useRef<HTMLElement>(null);
  const pageRef = useRef<HTMLDivElement>(null);
  /** What opened each view, so that leaving it hands focus back. */
  const openers = useRef<Partial<Record<PanelView, Element | null>>>({});
  /** Set by an action that changes the view's place but leaves the reader's control in place (Swap). */
  const keepFocus = useRef(false);
  const sheet = useSheet(sideRef, mobile);
  const { raise } = sheet;

  /** Frame the map on a box. The counter makes a second request for the same box move the map again. */
  const fitTo = useCallback((box: BBox) => setFit((f) => ({ box, n: (f?.n ?? 0) + 1 })), []);

  // Document language and direction.
  useEffect(() => {
    document.documentElement.lang = HTML_LANG[lang];
    document.documentElement.dir = isRtl(lang) ? "rtl" : "ltr";
  }, [lang]);

  useEffect(() => {
    writeUrl({ i: indId, l: level, p: selected, vs, lang, page, ds: ds.ds, per: ds.per, dis: disagg });
  }, [indId, level, selected, vs, lang, page, ds, disagg]);

  useEffect(() => {
    api.meta().then(setMeta).catch((e) => setMetaErr(String(e.message || e)));
    api.labels().then((fc) => {
      const m: Record<string, LabelProps> = {};
      for (const f of fc.features) m[f.properties.id] = f.properties;
      setNames(m);
    }).catch(() => setNames({}));
  }, []);

  const indicator = useMemo(() => meta?.indicators.find((i) => i.indicator_id === indId) ?? null, [meta, indId]);

  // Unknown indicator in the URL: fall back to population. Unavailable level: use the one that exists.
  useEffect(() => {
    if (!meta) return;
    if (!indicator) { setIndId("pop.total"); return; }
    if (hasMap(indicator) && !mappable(indicator, level)) setLevel(mappable(indicator, 1) ? 1 : 2);
  }, [meta, indicator, level]);

  useEffect(() => {
    if (!indicator || !hasMap(indicator) || !mappable(indicator, level)) { setCh(null); return; }
    let live = true;
    setChLoading(true); setChErr(null);
    api.choropleth(indicator.indicator_id, level, ds.ds, ds.per, disagg)
      .then((r) => { if (live) setCh(r); })
      .catch((e) => {
        if (!live) return;
        if (ds.ds || disagg !== "total") { setDs({}); setDisagg("total"); return; }
        setChErr(String(e.message || e)); setCh(null);
      })
      .finally(() => live && setChLoading(false));
    return () => { live = false; };
  }, [indicator, level, ds, disagg]);

  useEffect(() => {
    if (!selected) { setProfile(null); return; }
    let live = true;
    setProfLoading(true); setProfErr(null);
    api.entity(selected).then((pr) => {
      if (!live) return;
      setProfile(pr);
      if (fitNext.current) { fitNext.current = false; fitTo([pr.entity.x0, pr.entity.y0, pr.entity.x1, pr.entity.y1]); }
    }).catch((e) => { if (live) { setProfErr(String(e.message || e)); setProfile(null); } })
      .finally(() => live && setProfLoading(false));
    return () => { live = false; };
  }, [selected, fitTo]);

  useEffect(() => {
    if (!vs) { setProfileB(null); return; }
    let live = true;
    setProfBErr(null);
    api.entity(vs).then((pr) => { if (live) setProfileB(pr); })
      .catch((e) => { if (live) { setProfBErr(String(e.message || e)); setProfileB(null); } });
    return () => { live = false; };
  }, [vs]);

  // A comparison just begun shows both places.
  useEffect(() => {
    if (!fitBoth.current || !profile || !profileB || profileB.entity.entity_id !== vs) return;
    fitBoth.current = false;
    const a = profile.entity, b = profileB.entity;
    fitTo([Math.min(a.x0, b.x0), Math.min(a.y0, b.y0), Math.max(a.x1, b.x1), Math.max(a.y1, b.y1)]);
  }, [profile, profileB, vs, fitTo]);

  // One colour scale for every period of the source on the map, so that the time slider changes a place's colour
  // only where its value changes. A single period keeps its own classes.
  const scaleReq = useMemo(() => {
    const dsid = ch?.provenance?.dataset_id;
    const periods = ch && dsid ? ch.alternatives.filter((a) => a.dataset_id === dsid).map((a) => a.period_label) : [];
    if (!ch || !dsid || periods.length < 2) return null;
    const iid = ch.indicator.indicator_id, lv = ch.level as 1 | 2, dis = ch.disagg;
    return { key: [iid, lv, dsid, dis, ...periods].join("\u0001"), iid, lv, dsid, dis, periods };
  }, [ch]);
  const [scale, setScale] = useState<{ key: string; breaks: number[] } | null>(null);
  const scaleKey = scaleReq?.key ?? "";
  useEffect(() => {
    if (!scaleReq) return;
    let live = true;
    const { key, iid, lv, dsid, dis, periods } = scaleReq;
    Promise.all(periods.map((per) => api.choropleth(iid, lv, dsid, per, dis)))
      .then((rs) => {
        if (!live) return;
        const vals = rs.flatMap((r) => Object.values(r.values));
        setScale({ key, breaks: usefulBreaks(quantileBreaks(vals), vals.length ? vals.reduce((m, v) => Math.min(m, v)) : null) });
      })
      .catch(() => { if (live) setScale(null); });
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scaleKey]);
  const cls = useMemo(() => classify(ch, scale && scale.key === scaleKey ? scale.breaks : null), [ch, scale, scaleKey]);
  const colors = useMemo(() => (ch && cls && ch.level === level ? cls.colors : {}), [ch, cls, level]);
  const status = useMemo(() => (ch && ch.level === level ? ch.status : {}), [ch, level]);
  const dimOutside = level === 2 && selected && !vs ? selected.slice(0, 4) : null;

  // ---------------------------------------------------------------- the panel's one view

  const vstate: ViewState = { picking, layers: mobile && layersOpen, pick: !!pick, finding: finding && !!selected,
    compare: !!(selected && vs), place: !!selected, answer: !!answer };
  const view = panelView(vstate);
  const base = view === "picker" ? panelView({ ...vstate, picking: false }) : view;   // what lies under the picker

  /** One step back: the point, the comparison finder, the compared place, the place, the layer list, the picker.
   *  Leaving a place keeps the map where it is; the wordmark and the "Afghanistan" crumb zoom out instead.
   *  The Back button passes `skipFinder`: the finder has its own close button (and Escape inside it), and a Back bar that
   *  named the place already on screen would read as going nowhere. Escape from anywhere else still closes it first. */
  const back = useCallback((skipFinder = false): boolean => {
    const step = backStep({ picking, layers: mobile && layersOpen, pick: !!pick, finding: finding && !!selected && !skipFinder,
      compare: !!(selected && vs), place: !!selected, answer: !!answer });
    if (step === "picking") setPicking(false);
    else if (step === "layers") setLayersOpen(false);
    else if (step === "pick") { setPick(null); setPin(null); }
    else if (step === "finding") setFinding(false);
    else if (step === "compare") setVs(null);
    else if (step === "place") { setSelected(null); setVs(null); setFinding(false); }
    else if (step === "answer") setAnswer(null);
    return step !== null;
  }, [picking, mobile, layersOpen, pick, finding, selected, vs, answer]);

  /** Everything that opens a place, a point or a comparison closes the layer list and lifts a low sheet. */
  const opening = useCallback(() => { setLayersOpen(false); raise(); }, [raise]);

  const onSelect = useCallback((id: string | null) => {
    setPick(null); setPin(null); setFinding(false);
    if (!id) { setSelected(null); setVs(null); fitTo(AF_BOUNDS); return; }
    setVs((v) => (v === id ? null : v));
    setHome(false);
    if (id.length === 6 && indicator && mappable(indicator, 2)) setLevel(2);
    fitNext.current = true;
    setSelected(id);
    opening();
  }, [indicator, fitTo, opening]);

  /** Puts a statistic on the map. Choosing the statistic already on the map (its pressed "Show on map" switch, its name
   *  in a list) keeps the source and breakdown chosen for it. */
  const setStat = useCallback((id: string) => {
    setHome(false);
    if (id === indId) return;
    setIndId(id); setDs({}); setDisagg("total");
  }, [indId]);
  /** A statistic chosen anywhere keeps the current view: from a place page, the place stays open. On a district's page a
   *  statistic the map can draw by district goes on the map by district (as opening a district does), so the map shades
   *  the district's own figure and not its province's. */
  const onIndicator = useCallback((id: string) => {
    if (levelOnPlace(selected, meta?.indicators.find((i) => i.indicator_id === id)) === 2) setLevel(2);
    setStat(id);
  }, [meta, selected, setStat]);
  /** A start map: its statistic by province, in the statistic view. */
  const onStart = useCallback((id: string) => { setStat(id); setLevel(1); }, [setStat]);
  const closePicker = useCallback(() => setPicking(false), []);
  const closeLayers = useCallback(() => setLayersOpen(false), []);
  const onPickStat = useCallback((id: string) => { setPicking(false); onIndicator(id); }, [onIndicator]);

  const toggle = useCallback((o: Overlay) => {
    setOverlays((s) => { const n = new Set(s); if (n.has(o)) n.delete(o); else n.add(o); return n; });
  }, []);

  const onFeature = useCallback((f: SearchResult["features"][number]) => {
    const layer = f.layer;
    if (["health", "education", "market", "airport", "infrastructure", "mineral", "terrain", "landform", "waterbody"].includes(layer)) setOverlays((s) => new Set(s).add(layer as Overlay));
    if (layer === "mineral") setMinerals(ALL_MINERALS);   // a filter must not hide the record that was asked for
    if (layer === "place") setOverlays((s) => new Set(s).add("place"));
    setPin([f.lon, f.lat]);
    fitTo([f.lon - 0.04, f.lat - 0.04, f.lon + 0.04, f.lat + 0.04]);
    setPick({ props: { fid: f.feature_id, name: f.name }, layer: LAYER_OF[layer] || `pt-${layer}` });
    setHome(false);
    opening();
  }, [fitTo, opening]);

  const onPoint = useCallback((props: Record<string, unknown>, layer: string) => {
    setPick({ props, layer }); setTraceDir(BOTH_WAYS); opening();
  }, [opening]);

  /** The statistic view, from wherever the panel is (the floating legend's title, a statistic chosen in search or in What
   *  data exists). Focus goes to the statistic's title, not back to whatever opened the place. */
  const showStat = useCallback(() => {
    openers.current = {};
    setPicking(false); setLayersOpen(false); setPick(null); setPin(null); setFinding(false); setVs(null); setSelected(null);
    setAnswer(null);
    raise();
  }, [raise]);

  /** "Show on the map" under an answer. A place answer opens the place, a comparison the two places; a ranking (or a figure
   *  for the whole country) puts its statistic on the map at its level and keeps the statistic view, its list in reach,
   *  without opening the top place. In each case the answer heads the panel under what opened, so Back returns to it.
   *  Only statistics the site lists are put on the map, and "AF" (the whole country) is never opened as a place. */
  const onAnswer = useCallback((q: string, a: AskAnswer) => {
    const act = a.action;
    if (!act) return;
    setAnswer({ q, a });
    setHome(false); setPicking(false); setPick(null); setPin(null); setFinding(false);
    const overlay = act.overlay;
    if (overlay && ANSWER_OVERLAYS.has(overlay)) setOverlays((s) => new Set(s).add(overlay as Overlay));
    const ind = meta?.indicators.find((i) => i.indicator_id === act.indicator);
    if (ind) setStat(ind.indicator_id);
    const ids = (act.type === "compare" ? act.ids ?? [] : act.type === "focus" && act.entity_id ? [act.entity_id] : [])
      .filter((id) => id.length > 2);
    const onMap = ind ?? indicator;
    if (ids.length) {
      if (ids[0].length === 6 && onMap && mappable(onMap, 2)) setLevel(2);
      setSelected(ids[0]);
      if (ids.length > 1) { setVs(ids[1]); fitBoth.current = true; }
      else { setVs(null); fitNext.current = true; }
      opening();
      return;
    }
    setSelected(null); setVs(null);
    if (act.level === 1 || act.level === 2) setLevel(act.level);
    if (act.focus) {
      api.entity(act.focus).then((pr) => fitTo([pr.entity.x0, pr.entity.y0, pr.entity.x1, pr.entity.y1]))
        .catch(() => fitTo(AF_BOUNDS));   // the ranking still stands; the map shows the whole country instead
    } else fitTo(AF_BOUNDS);
    raise();
  }, [meta, indicator, setStat, opening, fitTo, raise]);

  // The answer in the panel follows the page's language: the same question is asked again in it (once; answers are kept).
  // If that fails, the answer stays in the language it came in, marked as such (ui/Answer.tsx).
  useEffect(() => {
    if (!answer || answer.a.lang === lang) return undefined;
    let live = true;
    const { q } = answer;
    askOnce(q, lang)
      .then((a) => { if (live) setAnswer((cur) => (cur && cur.q === q ? { q, a } : cur)); })
      .catch(() => { /* kept in its first language: see above */ });
    return () => { live = false; };
  }, [lang, answer]);

  const goto = useCallback((p: Page) => { setPage(p); setLayersOpen(false); }, []);
  /** The wordmark: the map, the statistic view and the whole country. */
  const goHome = useCallback(() => { goto("map"); showStat(); setHome(true); fitTo(AF_BOUNDS); }, [goto, showStat, fitTo]);

  // A statistic with only a national figure: on desktop its chart stands over the map in the statistic view, until the
  // reader hides it (Hide, or Escape).
  const figureShown = !mobile && page === "map" && (base === "stat" || base === "answer") && !!indicator && !hasMap(indicator) && figHiddenFor !== indicator.indicator_id;
  const hideFigure = useCallback(() => setFigHiddenFor(indId), [indId]);

  // Escape steps back one level. Anything that handles Escape itself (a popup, the picker, a menu) calls preventDefault;
  // this listens on window, after the document-level listeners of those components.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented || page !== "map") return;
      if (back()) e.preventDefault();
      else if (figureShown) { e.preventDefault(); hideFigure(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [back, page, figureShown, hideFigure]);

  // ---------------------------------------------------------------- focus, scroll and title when the view changes

  const lastFocus = useRef<Element | null>(null);
  useEffect(() => {
    const f = (e: FocusEvent) => { lastFocus.current = e.target as Element; };
    document.addEventListener("focusin", f);
    return () => document.removeEventListener("focusin", f);
  }, []);
  const viewKey = `${view}|${selected ?? ""}|${vs ?? ""}|${pickKey(pick)}|${answer?.q ?? ""}`;
  const prevView = useRef<{ view: PanelView; key: string } | null>(null);

  /** The start of the current view: its Back button, or the statistic's title. */
  const focusViewStart = useCallback(() => {
    const el = backRef.current ?? document.getElementById("stat-title");
    el?.focus({ preventScroll: true });
  }, []);

  // Each view starts at its top.
  useLayoutEffect(() => {
    if (bodyRef.current) bodyRef.current.scrollTop = 0;
  }, [base, selected, vs, pick]);

  // Opening a view moves focus to its start; leaving it hands focus back to what opened it. The first render leaves
  // focus alone, and so does a new place opened from outside the panel (a click on the map keeps focus on the map).
  useLayoutEffect(() => {
    const prev = prevView.current, keep = keepFocus.current;
    prevView.current = { view, key: viewKey };
    keepFocus.current = false;
    if (!prev || page !== "map" || prev.key === viewKey) return;
    if (view === "picker") { openers.current.picker = opener(lastFocus.current); return; }   // the picker focuses its own field
    const dv = VIEW_DEPTH[view] - VIEW_DEPTH[prev.view];
    if (dv > 0) { openers.current[view] = opener(lastFocus.current); focusViewStart(); return; }
    if (dv < 0) {
      const from = openers.current[prev.view];
      openers.current[prev.view] = null;
      if (shown(from)) { from.focus(); return; }
      focusViewStart();
      return;
    }
    const active = document.activeElement;
    if (keep && active && active !== document.body && active.isConnected) return;   // Swap: the button stays under the finger
    if (!active || active === document.body || !active.isConnected || bodyRef.current?.contains(active)) focusViewStart();
  }, [view, viewKey, page, focusViewStart]);

  // The comparison finder replaces "Compare with another place". Closing it (its x, Escape) without picking a place hands
  // focus back to that button, unless focus had already gone somewhere else (the map, for instance).
  const findingIn = useRef<string | null>(null);   // the place whose finder is open
  useLayoutEffect(() => {
    const was = findingIn.current;
    findingIn.current = finding && selected ? selected : null;
    if (!was || findingIn.current || view !== "place" || selected !== was) return;
    const active = document.activeElement;
    if (active && active !== document.body && active.isConnected) return;
    bodyRef.current?.querySelector<HTMLElement>(".compare-btn")?.focus();
  }, [finding, selected, view]);

  // A start map, or a choice made while the intro was showing, removes the intro; if focus was in it, it goes to the
  // statistic's title. (A place or a search result opens its own view, which has already taken focus.)
  const wasHome = useRef(home);
  useLayoutEffect(() => {
    const was = wasHome.current;
    wasHome.current = home;
    if (!was || home || view !== "stat") return;
    const a = document.activeElement;
    if (!a || a === document.body || !a.isConnected) focusViewStart();
  }, [home, view, focusViewStart]);

  // Hiding the national figure hands focus to the panel's button that shows it again, if focus was in the figure (it went
  // with the figure); Escape pressed on the map or the map tools leaves focus there. Showing it moves focus to the
  // figure's title, since the button that did so has gone.
  // When choosing another statistic clears the hidden state, focus is left alone: that choice has its own focus rules.
  const prevHidden = useRef({ hidden: figHiddenFor, ind: indId });
  useLayoutEffect(() => {
    const prev = prevHidden.current;
    prevHidden.current = { hidden: figHiddenFor, ind: indId };
    if (prev.hidden === figHiddenFor || prev.ind !== indId) return;
    const a = document.activeElement;
    const lost = !a || a === document.body || !a.isConnected;
    if (!lost) return;
    document.getElementById(figHiddenFor === indId ? "nf-show" : "nf-title")?.focus();
  }, [figHiddenFor, indId]);

  // A page starts at its top with focus on its title; back on the map, focus goes to the start of the panel.
  const prevPage = useRef(page);
  useLayoutEffect(() => {
    if (prevPage.current === page) return;
    prevPage.current = page;
    if (page === "map") { focusViewStart(); return; }
    if (pageRef.current) pageRef.current.scrollTop = 0;
    document.querySelector<HTMLElement>(".page-title")?.focus({ preventScroll: true });
  }, [page, focusViewStart]);

  const placeName = useCallback((id: string | null): string => {
    if (!id) return "";
    if (profile?.entity.entity_id === id) return nameOf(profile.entity, lang);
    if (profileB?.entity.entity_id === id) return nameOf(profileB.entity, lang);
    return labelOf(names[id], lang) || id;
  }, [profile, profileB, names, lang]);
  const viewName = (v: PanelView): string => {
    if (v === "place") return placeName(selected);
    if (v === "compare") return t(lang, "compareTitle", { a: placeName(selected), b: placeName(vs) });
    if (v === "layers") return t(lang, "layers");
    if (v === "feature") return typeof pick?.props.name === "string" && pick.props.name ? pick.props.name : t(lang, "viewFeature");
    if (v === "answer") return answer?.q ?? t(lang, "viewAnswer");
    return indicator ? nameOf(indicator, lang) : "";
  };
  const backName = viewName(panelView(afterBack({ ...vstate, picking: false, finding: false })));   // as the Back button steps
  const title = page === "map" ? viewName(base) : t(lang, PAGE_KEY[page]);
  useEffect(() => {
    const site = t(lang, "siteName");
    document.title = title ? `${title} - ${site}` : site;
  }, [title, lang]);

  // ---------------------------------------------------------------- map framing

  const ipcOn = overlays.has("ipc");
  // The floating legend shows whenever the full legend in the panel is not in sight (the answer view keeps the statistic's).
  const statShown = view === "stat" || view === "answer";
  const legendShown = view !== "picker" && (mobile
    ? sheet.height !== "full" && (!statShown || sheet.height === "peek" || ipcOn)
    : !statShown || ipcOn);

  /** The room the map keeps free when it frames a place: the map tools and the floating legend at the top, on phones
   *  the top bar and the sheet (at most half the screen, so a full sheet does not squeeze the map to a strip). */
  const framePadding = useCallback((clearControls = true): PaddingOptions => {
    const stage = stageRef.current?.getBoundingClientRect();
    if (!stage || !stage.width) return { top: 40, bottom: 40, left: 40, right: 40 };
    const bottomOf = (sel: string) => document.querySelector(sel)?.getBoundingClientRect().bottom ?? 0;
    const barBottom = mobile ? bottomOf(".topbar") : stage.top;
    // A legend that is due gets its full room even while it is still empty or one line tall (the statistic loading),
    // so the place does not land under it when the bar arrives.
    const legendBottom = legendShown ? Math.max(bottomOf(".map-legend"), barBottom + LEGEND_REACH_PX) : 0;
    const covered = Math.max(barBottom, bottomOf(".map-tools"), legendBottom) - stage.top;
    const [top, bottom] = fitIn(Math.max(0, covered) + 16, mobile ? Math.min(sheetPx(sheet.height), stage.height / 2) + 12 : 40, stage.height);
    // MapLibre's compass, scale bar and credits button stay in the physical bottom-right corner. When they reach above the
    // bottom margin, the right margin clears them (a side strip costs less of a phone's short map than a strip across the
    // bottom). The credits are measured by their button: until the map has loaded they are spelt out across the map. The
    // scale bar is taken at its widest, since it grows or shrinks as the map zooms to the place. The whole-country frame
    // leaves them out (clearControls false; the reason is at isWholeCountry in MapView.tsx).
    const side = mobile ? 16 : 48;
    const ctrls = [...(stageRef.current?.querySelectorAll(CTRL_SEL) ?? [])].map((e) => {
      const r = e.getBoundingClientRect();
      return { left: e.classList.contains("maplibregl-ctrl-scale") ? Math.min(r.left, r.right - SCALE_MAX_PX) : r.left, top: r.top, width: r.width };
    }).filter((r) => r.width);
    const ctrlLeft = Math.min(...ctrls.map((r) => r.left)), ctrlTop = Math.min(...ctrls.map((r) => r.top));
    const ctrlW = clearControls && ctrls.length && ctrlTop < stage.bottom - bottom ? stage.right - ctrlLeft + 8 : 0;
    const [left, right] = fitIn(side, Math.max(side, ctrlW), stage.width);
    return { top, bottom, left, right };
  }, [mobile, sheet.height, legendShown]);

  // ---------------------------------------------------------------- the pieces

  const startCompare = (id: string) => { setFinding(false); setVs(id); fitBoth.current = true; opening(); };
  // While the finder is open, a click on the map picks the place to compare with.
  const onMapSelect = (id: string) => {
    if (finding && selected && id !== selected) startCompare(id);
    else onSelect(id);
  };
  const finder = finding && selected
    ? <PlaceFinder lang={lang} exclude={selected} onPick={startCompare} onClose={() => setFinding(false)} /> : null;

  const layers = <LayersPanel lang={lang} meta={meta} overlays={overlays} onToggle={toggle} terrain={terrain} setTerrain={setTerrain} minMag={minMag} setMinMag={setMinMag}
    minerals={minerals} setMinerals={setMinerals} opacity={opacity} setOpacity={setOpacity} />;

  const search = (toMap: boolean) => (
    <Search lang={lang} short={mobile}
      onPlace={(id) => { if (toMap) goto("map"); setAnswer(null); onSelect(id); }}
      onFeature={(f) => { if (toMap) goto("map"); setAnswer(null); onFeature(f); }}
      onIndicator={(id) => { if (toMap) goto("map"); showStat(); setStat(id); }}
      onAnswer={(q, a) => { if (toMap) goto("map"); onAnswer(q, a); }} />
  );
  // The About page carries the draft-translation note itself, so its footer leaves it out.
  const footer = <SiteFooter lang={lang} meta={meta} translationNote={page !== "about"} onAbout={() => goto("about")} onAdmin={() => goto("admin")} />;
  const mapLegend = legendShown
    ? <MapLegend lang={lang} indicator={indicator} ch={ch} cls={cls} level={level} ipc={ipcOn} onStat={showStat} /> : null;
  const top = mobile
    ? <PhoneTopBar lang={lang} setLang={setLang} page={page} goto={goto} onHome={goHome} search={search(page !== "map")} />
    : null;

  if (page !== "map") {
    const pageBody = page === "coverage"
      ? <Coverage lang={lang} onBack={() => goto("map")} onPlace={(id) => { goto("map"); onSelect(id); }}
          onIndicator={(id, lv) => { goto("map"); showStat(); setStat(id); setLevel(lv); }} />
      : page === "about" ? <About lang={lang} meta={meta} metaFailed={!!metaErr} onBack={() => goto("map")} onSources={() => goto("sources")} />
      : page === "admin" && !PUBLIC_SITE ? <Admin lang={lang} onBack={() => goto("map")} />   // the public copy leaves Admin out of its bundle
      : <Sources lang={lang} onBack={() => goto("map")} />;
    return (
      <div className="app page-mode" ref={pageRef}>
        <a href="#main" className="skip">{t(lang, "skipMain")}</a>
        {top ?? <div className="page-bar"><SiteHeader lang={lang} setLang={setLang} page={page} goto={goto} onHome={goHome} /></div>}
        {pageBody}
        <div className="page-foot">{footer}</div>
      </div>
    );
  }

  return (
    <div className="app" data-sheet={sheet.height}>
      <a href="#map" className="skip">{t(lang, "skip")}</a>
      {top}
      <aside className="side" ref={sideRef} aria-label={t(lang, VIEW_LABEL[base])}>
        {mobile
          ? <SheetHandle lang={lang} height={sheet.height} set={sheet.set} sheet={sideRef} controls="panel-body" />
          : <><SiteHeader lang={lang} setLang={setLang} page={page} goto={goto} onHome={goHome} />{search(false)}</>}
        <div className="side-body" id="panel-body" ref={bodyRef}>
          {base !== "stat" && <BackBar ref={backRef} lang={lang} name={backName} onBack={() => back(true)} />}
          {metaErr && <p className="error pad" role="alert">{metaErr}</p>}
          {base === "answer" && answer && <AnswerView lang={lang} q={answer.q} a={answer.a} />}
          {/* The statistic view stays mounted under the others, so its ranking and choices are there on the way back. The
              answer view keeps it in sight under the answer. */}
          <div hidden={base !== "stat" && base !== "answer"}>
            {home && meta && <Intro lang={lang} meta={meta} mobile={mobile} onStart={onStart} />}
            <StatPanel lang={lang} meta={meta} indicator={indicator} ch={ch} cls={cls} loading={chLoading} error={chErr}
              level={level} setLevel={setLevel} ds={ds} setDs={setDs} disagg={disagg} setDisagg={setDisagg} names={names}
              selected={selected} onSelect={onSelect} onOpenPicker={() => setPicking(true)} pickerOpen={picking}
              mobile={mobile} figureShown={figureShown} onShowFigure={() => setFigHiddenFor(null)} />
          </div>
          {base === "layers" && layers}
          {base === "feature" && pick && (
            <FeaturePanel lang={lang} pick={pick} trace={trace} onTrace={setTraceDir} onPick={setPick} />
          )}
          {base === "compare" && (
            <ComparePanel lang={lang} a={profile} b={profileB} error={profErr || profBErr} current={indicator?.indicator_id}
              onIndicator={onIndicator} onSwap={() => { keepFocus.current = true; setSelected(vs); setVs(selected); }} />
          )}
          {base === "place" && (
            <PlacePanel lang={lang} profile={profile} loading={profLoading} error={profErr} indicator={indicator} ch={ch} level={level}
              indicators={meta?.indicators ?? NO_INDICATORS}
              overlays={overlays} onSelect={onSelect} onIndicator={onIndicator} onShowDistricts={() => setLevel(2)} onToggle={toggle}
              onCompare={() => setFinding(true)} finder={finder} />
          )}
          {footer}
        </div>
        {/* Not under the statistic picker: that is a dialog over the panel, and the grip would show at its edge. */}
        {!mobile && !picking && <PanelDivider lang={lang} width={panelWidth} setWidth={setPanelWidth} />}
      </aside>

      <main className="stage" id="map" tabIndex={-1} ref={stageRef}>
        <MapView lang={lang} level={level} colors={colors} status={status} selected={selected} compare={selected ? vs : null}
          dimOutside={dimOutside} opacity={opacity}
          overlays={overlays} terrain={terrain} minMag={minMag} minerals={minerals} trace={trace} fit={fit} framePadding={framePadding} pin={pin}
          onHover={hoverStore.set} onSelect={onMapSelect} onPoint={onPoint} />
        <Tooltip lang={lang} ch={ch} names={names} />
        {/* The figure stands in a column with the floating key above it (when one is due), so neither covers the other. */}
        {figureShown && indicator && (
          <div className={`nat-over${mapLegend ? " with-legend" : ""}`}>
            {mapLegend}
            <NationalFigure overlay ind={indicator} lang={lang} onHide={hideFigure} />
          </div>
        )}
        <MapTools lang={lang} mobile={mobile} count={overlays.size} open={mobile ? view === "layers" : layersOpen}
          onToggle={() => {
            if (!mobile) setLayersOpen((o) => !o);
            else if (view === "layers") back();
            else { setLayersOpen(true); raise(); }
          }}
          onClose={closeLayers} onWholeCountry={() => fitTo(AF_BOUNDS)} layers={layers} />
        {!figureShown && mapLegend}
      </main>

      {picking && meta && indicator && createPortal(
        <StatPicker lang={lang} meta={meta} current={indicator.indicator_id} onClose={closePicker} onPick={onPickStat} />,
        document.body,
      )}
    </div>
  );
}
