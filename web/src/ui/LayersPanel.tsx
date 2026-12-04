import type { ReactElement } from "react";
import type { Lang, Meta } from "../api";
import { num } from "../format";
import { t } from "../i18n";
import type { MineralFilter, Overlay, Terrain } from "../map/MapView";
import { BASIN_INK, IPC_COLORS, LANDFORM_INK, MINERAL_COLORS, MINERAL_FAMILIES, MINERAL_GROUPS, POINT_STYLE, RIVER_INK, WATER_INK,
  type Opacity } from "../map/style";
import { segKeys } from "./segKeys";

type Item = { key: Overlay; label: string; layer?: string; swatch: ReactElement };

const shape = (k: string) => {
  const s = POINT_STYLE[k];
  const d: Record<string, string> = {
    cross: "M5.5 2h3v3.5H12v3H8.5V12h-3V8.5H2v-3h3.5z", square: "M3 3h8v8H3z", diamond: "M7 1.5 12.5 7 7 12.5 1.5 7z",
    triangle: "M7 2 12.5 11.5h-11z", hexagon: "M7 1.5 11.8 4.25v5.5L7 12.5 2.2 9.75v-5.5z", down: "M7 12 1.5 2.5h11z",
    pass: "M1.2 3.2 6.2 7l-5 3.8zM12.8 3.2 7.8 7l5 3.8z",
  };
  return <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><path d={d[s.shape]} fill={s.color} stroke="#12171c" strokeWidth="1" strokeLinejoin="round" /></svg>;
};

type Props = {
  lang: Lang; meta: Meta | null; overlays: Set<Overlay>; onToggle: (o: Overlay) => void;
  terrain: Terrain; setTerrain: (t: Terrain) => void; minMag: number; setMinMag: (m: number) => void;
  minerals: MineralFilter; setMinerals: (f: MineralFilter) => void;
  opacity: Opacity; setOpacity: (o: Opacity) => void;
};

/** How strongly a layer that covers the map is drawn; 100 percent is the design. */
function OpacitySlider({ lang, name, value, onChange }: { lang: Lang; name: string; value: number; onChange: (v: number) => void }) {
  return (
    <label className="slider">
      <span>{t(lang, "opacity")}: <b>{t(lang, "pctValue", { n: num(Math.round(value * 100), 0, lang) })}</b></span>
      <input type="range" min={0.1} max={1} step={0.05} value={value} aria-label={`${name}: ${t(lang, "opacity")}`}
        onChange={(e) => onChange(Number(e.target.value))} />
    </label>
  );
}

/** Three dots in three of the family colours: the layer is coloured by kind of mineral. */
const mineralSwatch = (
  <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true" stroke="#12171c" strokeWidth="0.8">
    <circle cx="4" cy="9.6" r="2.7" fill={MINERAL_COLORS.energy} /><circle cx="10" cy="9.6" r="2.7" fill={MINERAL_COLORS.precious} />
    <circle cx="7" cy="4.4" r="2.7" fill={MINERAL_COLORS.metal} />
  </svg>
);

/** A summit triangle and a ring: the marks the map draws for named landforms and water bodies. */
const summitSwatch = <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><path d="M7 2.2 12.2 11H1.8z" fill={LANDFORM_INK} /></svg>;
const ringSwatch = <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><circle cx="7" cy="7" r="3.6" fill="#fff" stroke={WATER_INK} strokeWidth="1.8" /></svg>;
/** Two streams joining into a wider river: the modelled network, drawn wider where more land drains to it. */
const riverSwatch = (
  <svg width="16" height="14" viewBox="0 0 16 14" aria-hidden="true" fill="none" stroke={RIVER_INK} strokeLinecap="round">
    <path d="M1.5 2.5 7 7.5" strokeWidth="1" /><path d="M1.5 12 7 7.5" strokeWidth="1.4" /><path d="M7 7.5h7.5" strokeWidth="2.6" />
  </svg>
);
/** A basin outline with one divide inside it: a basin and its sub-basins. */
const basinSwatch = (
  <svg width="16" height="14" viewBox="0 0 16 14" aria-hidden="true" fill="none" stroke={BASIN_INK} strokeLinejoin="round">
    <path d="M1.5 4 6 1.5l7.5 1.5.8 8L6 12.5 1.2 9z" strokeWidth="1.5" /><path d="M6 1.5 8 7l-2 5.5" strokeWidth="0.8" />
  </svg>
);

/** The key and the filter of the mineral layer, shown under its switch while it is on. */
function MineralKey({ lang, groups, filter, setFilter }: { lang: Lang; groups: Map<string, number>; filter: MineralFilter; setFilter: (f: MineralFilter) => void }) {
  const families = MINERAL_FAMILIES.map((family) => {
    const list = Object.keys(MINERAL_GROUPS).filter((g) => MINERAL_GROUPS[g] === family && groups.get(g));
    return { family, list, n: list.reduce((sum, g) => sum + (groups.get(g) || 0), 0) };
  }).filter((f) => f.n > 0);
  return (
    <div className="min-key">
      <ul className="min-fams">
        {families.map(({ family, n }) => (
          <li key={family}><i style={{ background: MINERAL_COLORS[family] }} /><span>{t(lang, `mf_${family}`)}</span><b>{num(n, 0, lang)}</b></li>
        ))}
      </ul>
      <ul className="min-classes">
        <li><span className="mk"><i className="mk-occ" /></span>{t(lang, "keyOccurrence")}</li>
        <li><span className="mk"><i className="mk-dep s" /><i className="mk-dep m" /><i className="mk-dep l" /></span>{t(lang, "keyDeposit")}</li>
      </ul>
      <label className="select">
        <span className="sr-only">{t(lang, "commodity")}</span>
        <select value={filter.group ?? ""} onChange={(e) => setFilter({ ...filter, group: e.target.value || null })}>
          <option value="">{t(lang, "allCommodities")}</option>
          {families.flatMap(({ list }) => list).map((g) => <option key={g} value={g}>{t(lang, `mg_${g}`)} ({num(groups.get(g) || 0, 0, lang)})</option>)}
        </select>
      </label>
      <label className="check">
        <input type="checkbox" checked={filter.depositsOnly} onChange={(e) => setFilter({ ...filter, depositsOnly: e.target.checked })} />
        <span>{t(lang, "depositsOnly")}</span>
      </label>
      <p className="note">{t(lang, "mineralNote")}</p>
    </div>
  );
}

export function LayersPanel({ lang, meta, overlays, onToggle, terrain, setTerrain, minMag, setMinMag, minerals, setMinerals, opacity, setOpacity }: Props) {
  const counts = new Map<string, number>();
  for (const l of meta?.layers || []) counts.set(l.layer, (counts.get(l.layer) || 0) + l.n);
  for (const a of meta?.areas || []) counts.set(a.layer, a.n);
  for (const nw of meta?.networks || []) if (nw.dataset_id === "hydroatlas.rivers") counts.set("rivers", nw.n);
  const mineralGroups = new Map((meta?.layers || []).filter((l) => l.layer === "mineral").map((l) => [l.subtype, l.n]));
  const items: { group: string; list: Item[] }[] = [
    { group: t(lang, "facilities"), list: [
      { key: "health", label: t(lang, "l_health"), layer: "health", swatch: shape("health") },
      { key: "education", label: t(lang, "l_education"), layer: "education", swatch: shape("education") },
      { key: "market", label: t(lang, "l_market"), layer: "market", swatch: shape("market") },
      { key: "airport", label: t(lang, "l_airport"), layer: "airport", swatch: shape("airport") },
      { key: "infrastructure", label: t(lang, "l_infrastructure"), layer: "infrastructure", swatch: shape("infrastructure") },
      { key: "place", label: t(lang, "l_place"), layer: "place", swatch: <i className="sw-dot" /> },
    ] },
    { group: t(lang, "hazards"), list: [
      { key: "earthquakes", label: t(lang, "l_earthquakes"), swatch: <i className="sw-quake" /> },
      { key: "disasters", label: t(lang, "l_disasters"), swatch: shape("disasters") },
      { key: "ipc", label: t(lang, "l_ipc"), swatch: <span className="sw-ipc">{IPC_COLORS.map((c) => <i key={c} style={{ background: c }} />)}</span> },
    ] },
    { group: t(lang, "geology"), list: [
      { key: "mineral", label: t(lang, "l_mineral"), layer: "mineral", swatch: mineralSwatch },
      { key: "pegmatite", label: t(lang, "l_pegmatite"), layer: "pegmatite", swatch: <i className="sw-area" /> },
    ] },
    { group: t(lang, "landWater"), list: [
      { key: "landform", label: t(lang, "l_landform"), layer: "landform", swatch: summitSwatch },
      { key: "terrain", label: t(lang, "l_terrain"), layer: "terrain", swatch: shape("terrain") },
      { key: "waterbody", label: t(lang, "l_waterbody"), layer: "waterbody", swatch: ringSwatch },
      { key: "water", label: t(lang, "l_water"), swatch: <i className="sw-line water" /> },
      { key: "canal", label: t(lang, "l_canal"), swatch: <i className="sw-line canal" /> },
      { key: "rivers", label: t(lang, "l_rivers"), layer: "rivers", swatch: riverSwatch },
      { key: "basin", label: t(lang, "l_basin"), layer: "basin", swatch: basinSwatch },
    ] },
    { group: t(lang, "transport"), list: [
      { key: "roads", label: t(lang, "l_roads"), swatch: <i className="sw-line road" /> },
      { key: "alt", label: t(lang, "l_alt"), swatch: <i className="sw-line alt" /> },
    ] },
  ];
  return (
    <div className="layers-panel">
      <div className="lp-block">
        <h3 className="h3">{t(lang, "mapStyle")}</h3>
        <div className="seg" role="radiogroup" onKeyDown={segKeys} aria-label={t(lang, "mapStyle")}>
          {(["flat", "shade", "3d"] as Terrain[]).map((k) => (
            <button key={k} type="button" role="radio" aria-checked={terrain === k} onClick={() => setTerrain(k)}>
              {t(lang, k === "flat" ? "flat" : k === "shade" ? "hillshade" : "threeD")}
            </button>
          ))}
        </div>
      </div>
      <div className="lp-block">
        <h3 className="h3">{t(lang, "statistic")}</h3>
        <OpacitySlider lang={lang} name={t(lang, "statistic")} value={opacity.stat} onChange={(v) => setOpacity({ ...opacity, stat: v })} />
      </div>
      {items.map((g) => (
        <div key={g.group} className="lp-block">
          <h3 className="h3">{g.group}</h3>
          <ul className="lp-list">
            {g.list.map((it) => {
              const n = it.layer ? counts.get(it.layer) ?? 0 : null;
              const missing = it.layer !== undefined && n === 0;
              return (
                <li key={it.key}>
                  <button type="button" className={`toggle${overlays.has(it.key) ? " on" : ""}`} aria-pressed={overlays.has(it.key)}
                    disabled={missing} onClick={() => onToggle(it.key)} title={missing ? t(lang, "notLoaded") : undefined}>
                    <span className="sw">{it.swatch}</span>
                    <span className="lp-label">{it.label}{missing && <span className="muted small">, {t(lang, "notLoaded")}</span>}</span>
                    {n ? <b>{num(n, 0, lang)}</b> : null}
                  </button>
                  {it.key === "earthquakes" && overlays.has("earthquakes") && (
                    <label className="slider">
                      <span>{t(lang, "minMag")}: <b>{t(lang, "minMagValue", { m: num(minMag, 1, lang) })}</b></span>
                      {/* The layer holds earthquakes of magnitude 4.0 or more, so the filter starts there. */}
                      <input type="range" min={4} max={7} step={0.5} value={minMag} onChange={(e) => setMinMag(Number(e.target.value))} />
                      <span className="quake-key" aria-hidden="true"><i className="q-shallow" />{t(lang, "shallow")}<i className="q-deep" />{t(lang, "deep")}</span>
                    </label>
                  )}
                  {it.key === "mineral" && overlays.has("mineral") && (
                    <MineralKey lang={lang} groups={mineralGroups} filter={minerals} setFilter={setMinerals} />
                  )}
                  {it.key === "rivers" && overlays.has("rivers") && <p className="lp-key">{t(lang, "riverKey")} {t(lang, "traceKey")}</p>}
                  {it.key === "basin" && overlays.has("basin") && <p className="lp-key">{t(lang, "basinKey")}</p>}
                  {it.key === "ipc" && overlays.has("ipc") && (
                    <>
                      <ul className="ipc-keys small">{IPC_COLORS.map((c, i) => <li key={c}><i style={{ background: c }} />{num(i + 1, 0, lang)}</li>)}</ul>
                      <OpacitySlider lang={lang} name={it.label} value={opacity.ipc} onChange={(v) => setOpacity({ ...opacity, ipc: v })} />
                    </>
                  )}
                  {it.key === "pegmatite" && overlays.has("pegmatite") && (
                    <OpacitySlider lang={lang} name={it.label} value={opacity.pegmatite} onChange={(v) => setOpacity({ ...opacity, pegmatite: v })} />
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      ))}
      <p className="note">{t(lang, "mappedNote")}</p>
      <p className="note">{t(lang, "layerOrder")}</p>
    </div>
  );
}
