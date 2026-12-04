import { Fragment, useEffect, useState } from "react";
import { api, type AreaInfo, type Lang, type Reach as ReachInfo } from "../api";
import { dateShort, listFormat, num } from "../format";
import { comma, t } from "../i18n";
import { MINERAL_COLORS, type MineralFamily, type Trace } from "../map/style";
import { SeriesChart } from "./charts";
import { English, Mixed } from "./English";
import { segKeys } from "./segKeys";
import { tierWord } from "../sourceWords";
import { SourceChip, safeUrl } from "./SourceChip";

export interface PointPick { props: Record<string, unknown>; layer: string }
/** Which way a traced reach or basin is followed. */
export interface TraceDir { up: boolean; down: boolean }

type Price = { commodity: string; unit: string; pricetype: string; currency: string; price: number; obs_date: string };

const str = (v: unknown) => (v === null || v === undefined ? "" : String(v));
/** The 2007 tables write a dash as an underscore ("60_200 m"). Shown as a dash; the stored text is not changed. */
const sourceText = (v: unknown) => str(v).replace(/(\d)_(\d)/g, "$1–$2").replace(/ _ /g, " – ");
type Row = Record<string, unknown>;

function Where({ lang, f }: { lang: Lang; f: Row }) {
  // The record carries its district and province in English only.
  const where = [f.adm2_name, f.adm1_name].filter(Boolean).join(", ");
  return <><dt>{t(lang, "where")}</dt><dd>{where ? <English lang={lang}>{where}</English> : "–"}</dd></>;
}

/** `year`: the source gives a year, not a day; the stored date is the first day of that year. */
function Source({ lang, f, kind = "mapped feature", year = false }: { lang: Lang; f: Row; kind?: string; year?: boolean }) {
  const period = str(f.observed_on) || "–";
  return (
    <>
      <dt>{t(lang, "source")}</dt><dd>
        <SourceChip lang={lang} tierWord p={{ dataset_id: str(f.dataset_id), dataset: str(f.dataset), source: str(f.source), tier: Number(f.tier),
          period: year ? period.slice(0, 4) : period, period_start: "", period_end: "", estimate_type: kind, confidence: "",
          status: (str(f.verification_status) || "provisional") as "verified" }} />
      </dd>
      {str(f.license) && <><dt>{t(lang, "license")}</dt><dd><English lang={lang}>{str(f.license)}</English></dd></>}
    </>
  );
}

/** A record of the USGS mineral database: its class is the one the source gives, and nothing here is a reserve. */
function Mineral({ lang, f, attrs }: { lang: Lang; f: Row; attrs: Row }) {
  const group = str(f.subtype), cls = str(attrs.status) || "not_stated";
  const color = MINERAL_COLORS[str(attrs.family) as MineralFamily];
  const type = [attrs.deposit_type, attrs.deposit_subtype].map(str).filter(Boolean).join(", ");
  const rows: [string, string][] = [
    ["depositType", type], ["extent", sourceText(attrs.extent)], ["oreAge", sourceText(attrs.ore_age)],
    ["hostRock", sourceText(attrs.host_rock)], ["sourceProvince", str(attrs.source_province)],
    ["sourceRef", [attrs.source_id, attrs.source_reference].map(str).filter(Boolean).join(" ")],
  ];
  return (
    <>
      <h2 id="feat-title" className="place-title">{str(f.name) ? <English lang={lang}>{str(f.name)}</English> : t(lang, `mg_${group}`)}</h2>
      <p className="place-sub">
        <span className="fam">{color && <i style={{ background: color }} aria-hidden="true" />}{t(lang, `mg_${group}`)}</span>
        <span>{t(lang, `mc_${cls}`)}</span>
      </p>
      <dl className="dl">
        <Where lang={lang} f={f} />
        <dt>{t(lang, "mineralClass")}</dt><dd>{t(lang, `mc_${cls}`)}</dd>
        <dt>{t(lang, "commodities")}</dt>
        <dd><English lang={lang}>{str(attrs.commodities)}</English>{str(attrs.minor_commodities)
          && <span className="muted">{t(lang, "minorCommodities")} <English lang={lang}>{str(attrs.minor_commodities)}</English></span>}</dd>
        {str(attrs.quoted_resource) && <QuotedResource lang={lang} attrs={attrs} />}
        {rows.filter(([, v]) => v).map(([k, v]) => <Fragment key={k}><dt>{t(lang, k)}</dt><dd><English lang={lang}>{v}</English></dd></Fragment>)}
        <Source lang={lang} f={f} kind="published record" year />
      </dl>
      <p className="note">{t(lang, "mineralNote")}</p>
    </>
  );
}

/** The resource figure as the 2007 table writes it. The table's field holds 26 characters, and a text that fills it may
 *  have lost its end (the loader flags those, `quoted_resource_cut`; the stored text is never changed). Such a text ends
 *  in an ellipsis and says so; nothing is guessed in its place. */
function QuotedResource({ lang, attrs }: { lang: Lang; attrs: Row }) {
  const cut = attrs.quoted_resource_cut === true;
  return (
    <>
      <dt>{t(lang, "quotedResource")}</dt>
      <dd className="quoted">
        <span dir="ltr" lang="en">{sourceText(attrs.quoted_resource)}{cut && "\u2026"}</span>
        {cut && <span className="muted small">{t(lang, "quotedCut")}</span>}
        <span className="muted small">{t(lang, "quotedNote")}</span>
      </dd>
    </>
  );
}

function Pass({ lang, f, attrs }: { lang: Lang; f: Row; attrs: Row }) {
  return (
    <>
      <h2 id="feat-title" className="place-title" dir="auto"><Mixed lang={lang} text={str(f.name)} /></h2>
      <p className="place-sub"><span>{t(lang, "pass")}</span></p>
      <dl className="dl">
        <Where lang={lang} f={f} />
        {str(attrs.map_sheet) && <><dt>{t(lang, "mapSheet")}</dt><dd><English lang={lang}>{str(attrs.map_sheet)}</English></dd></>}
        {str(attrs.gazetteer_page) && <><dt>{t(lang, "gazetteer")}</dt><dd><English lang={lang}>{str(attrs.gazetteer_page)}</English></dd></>}
        <Source lang={lang} f={f} kind="published record" year />
      </dl>
      <p className="note">{t(lang, "passNote")}</p>
    </>
  );
}

/** A gazetteer record: a name with one position. Its own elevation and the terrain model's value are kept apart. */
function Named({ lang, f, attrs }: { lang: Lang; f: Row; attrs: Row }) {
  const kind = t(lang, `${f.layer === "landform" ? "lf" : "wb"}_${str(f.subtype)}`);
  const id = Number(attrs.geonames_id);
  const page = Number.isInteger(id) && id > 0 ? `https://www.geonames.org/${id}` : null;
  const elev = attrs.elevation_m, dem = attrs.dem_m;
  // The title is in the reader's script when the gazetteer has the name in it; the other spelling sits under it.
  // Neither carries a language tag: the gazetteer does not say whether a name is Dari or Pashto.
  const local = str(f.name_local), title = lang !== "en" && local ? local : str(f.name);
  const other = title === local ? str(f.name) : local;
  return (
    <>
      <h2 id="feat-title" className="place-title" dir="auto"><Mixed lang={lang} text={title} /></h2>
      <p className="place-sub">
        {other && (other === local ? <span className="alt-name" dir="rtl">{other}</span> : <span dir="ltr"><English lang={lang}>{other}</English></span>)}
        <span>{kind}</span>
      </p>
      <dl className="dl">
        <Where lang={lang} f={f} />
        {elev !== undefined && elev !== null && <><dt>{t(lang, "elevGazetteer")}</dt><dd>{t(lang, "metres", { v: num(Number(elev), 0, lang) })}</dd></>}
        {dem !== undefined && dem !== null && (
          <><dt>{t(lang, "elevModel")}</dt><dd>{t(lang, "metres", { v: num(Number(dem), 0, lang) })}<span className="muted small"><Mixed lang={lang} text={t(lang, "elevModelNote")} /></span></dd></>
        )}
        {str(attrs.romanised_name) && <><dt>{t(lang, "gnRomanised")}</dt><dd><English lang={lang}>{str(attrs.romanised_name)}</English></dd></>}
        {str(attrs.modified) && <><dt>{t(lang, "gnChanged")}</dt><dd>{dateShort(str(attrs.modified))}</dd></>}
        <Source lang={lang} f={f} kind="gazetteer record" />
      </dl>
      {page && <a className="pop-link" href={page} target="_blank" rel="noopener noreferrer"><Mixed lang={lang} text={t(lang, "gnRecord")} /></a>}
      <p className="note">{t(lang, "landformNote")}{local && ` ${t(lang, "localNameNote")}`}</p>
    </>
  );
}

type PanelProps = { lang: Lang; pick: PointPick; trace: Trace | null; onTrace: (d: TraceDir) => void; onPick: (p: PointPick) => void };

/** A point, line or area picked on the map or found in search. The Back bar above (App) leaves it. */
export function FeaturePanel({ lang, pick, trace, onTrace, onPick }: PanelProps) {
  const { props: pp, layer } = pick;
  const body = layer === "quakes" ? <Quake lang={lang} pp={pp} />
    : layer === "pt-disasters" ? <Disaster lang={lang} pp={pp} />
    : layer === "rivers-lines" ? <Reach lang={lang} id={Number(pp.id)} trace={trace} onTrace={onTrace} />
    : layer === "basin-fill" ? <Basin lang={lang} pick={pick} trace={trace} onTrace={onTrace} onPick={onPick} />
    : layer === "pegmatite-fill" ? <Pegmatite lang={lang} aid={str(pp.aid)} />
    : <Feature lang={lang} fid={str(pp.fid)} />;
  return (
    <article className="place-panel feature-panel" aria-labelledby="feat-title">
      <header className="place-head">
        {body}
      </header>
    </article>
  );
}

/** A name in the reader's language, falling back to Dari and then English as the place lists do. */
const named = (lang: Lang, en?: string | null, prs?: string | null, ps?: string | null) =>
  (lang === "en" ? en : lang === "prs" ? prs || en : ps || prs || en) || "";
/** A river's name in the reader's script: the Arabic-script name OpenStreetMap gives, where it gives one. */
const riverName = (lang: Lang, name?: string | null, local?: string | null) => (lang !== "en" && local ? local : name || local || "");
const pct = (v: number, lang: Lang) => t(lang, "pct", { v: num(v, v > 0 && v < 1 ? 1 : 0, lang) });
const flow = (v: number, lang: Lang) => t(lang, "m3s", { v: num(v, v < 10 ? 1 : 0, lang) });

/** Loads one record for a panel; the panel shows a skeleton until it comes, and the error if it does not. */
function useRecord<T>(key: string, load: () => Promise<T>): { rec: T | null; err: string | null } {
  const [state, setState] = useState<{ key: string; rec: T | null; err: string | null }>({ key, rec: null, err: null });
  useEffect(() => {
    let live = true;
    load().then((rec) => live && setState({ key, rec, err: null }))
      .catch((e) => live && setState({ key, rec: null, err: String(e?.message || e) }));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return state.key === key ? state : { rec: null, err: null };
}

/** Two switches: follow the reach or basin upstream (solid), downstream (dashed). Pattern, not colour, tells them apart. */
function TraceButtons({ lang, kind, trace, onTrace }: { lang: Lang; kind: "reach" | "basin"; trace: Trace | null; onTrace: (d: TraceDir) => void }) {
  const up = !!trace?.up, down = !!trace?.down;
  return (
    <div className="trace" role="group" aria-label={t(lang, "traceLabel")}>
      <button type="button" className={`toggle${up ? " on" : ""}`} aria-pressed={up} onClick={() => onTrace({ up: !up, down })}>
        <span className="sw"><i className={`sw-trace up ${kind}`} /></span><span>{t(lang, kind === "reach" ? "traceUp" : "traceUpBasins")}</span>
      </button>
      <button type="button" className={`toggle${down ? " on" : ""}`} aria-pressed={down} onClick={() => onTrace({ up, down: !down })}>
        <span className="sw"><i className={`sw-trace down ${kind}`} /></span><span>{t(lang, kind === "reach" ? "traceDown" : "traceDownBasins")}</span>
      </button>
    </div>
  );
}

/** The chip for a modelled record: the model's own period, and provisional, as every HydroATLAS record is here. */
function ModelSource({ lang, r }: { lang: Lang; r: ReachInfo | AreaInfo }) {
  return (
    <>
      {/* The model's period is a sentence (when the network was surveyed, what years the flows average), too long for the
          chip: it gets a row of its own. */}
      <dt>{t(lang, "source")}</dt><dd>
        <SourceChip lang={lang} compact tierWord p={{ dataset_id: r.dataset_id, dataset: r.dataset, source: r.source, tier: r.tier,
          period: r.period || "–", period_start: "", period_end: "", estimate_type: "modeled", confidence: "", status: r.status }} />
      </dd>
      {r.period && <><dt>{t(lang, "period")}</dt><dd><English lang={lang}>{r.period}</English></dd></>}
      {r.license && <><dt>{t(lang, "license")}</dt><dd><English lang={lang}>{r.license}</English></dd></>}
    </>
  );
}

/** A modelled river reach: where it is, what drains to it, and the river it becomes downstream. */
function Reach({ lang, id, trace, onTrace }: { lang: Lang; id: number; trace: Trace | null; onTrace: (d: TraceDir) => void }) {
  const { rec: r, err } = useRecord(`reach:${id}`, () => api.reach(id));
  if (err) return <p className="error" role="alert">{err}</p>;
  if (!r) return <div className="skeleton" style={{ height: 160 }} />;
  const title = riverName(lang, r.name, r.name_local);
  const other = title === r.name_local ? r.name : r.name_local;
  const where = [named(lang, r.adm2_en, r.adm2_prs, r.adm2_ps), named(lang, r.adm1_en, r.adm1_prs, r.adm1_ps)].filter(Boolean).join(comma(lang));
  const km = (v: number) => num(v, v < 10 ? 1 : 0, lang);
  const end = r.cut ? t(lang, "endCut") : r.end ? t(lang, `end_${r.end}`, { km: km(r.end_km ?? 0) }) : "";
  const nameNote = r.name_from === "osm" ? t(lang, "nameFromOsm", { p: pct((r.name_share ?? 0) * 100, lang) })
    : (r.upland_km2 ?? 0) < 100 ? t(lang, "nameSmall") : t(lang, "nameNone");
  return (
    <>
      <h2 id="feat-title" className="place-title" dir="auto">{title ? <Mixed lang={lang} text={title} /> : t(lang, "reachUnnamed")}</h2>
      <p className="place-sub">
        {other && other !== title && <span className={other === r.name_local ? "alt-name" : undefined} dir="auto"><Mixed lang={lang} text={other} /></span>}
        <span>{t(lang, "reachKind")}</span>
      </p>
      <dl className="dl">
        <dt>{t(lang, "where")}</dt><dd>{where ? <Mixed lang={lang} text={where} /> : t(lang, "reachOutside")}</dd>
        {r.upland_km2 !== null && <><dt>{t(lang, "upArea")}</dt><dd>{t(lang, "km2", { v: num(r.upland_km2, 0, lang) })}</dd></>}
        {r.dis_avg_m3s !== null && (
          <><dt>{t(lang, "flowModel")}</dt><dd>{flow(r.dis_avg_m3s, lang)}
            {r.dis_min_m3s !== null && r.dis_max_m3s !== null && (
              <span className="muted small">{t(lang, "flowRange", { lo: flow(r.dis_min_m3s, lang), hi: flow(r.dis_max_m3s, lang) })}</span>
            )}</dd></>
        )}
        {r.ord_stra !== null && <><dt><Mixed lang={lang} text={t(lang, "strahler")} /></dt><dd>{num(r.ord_stra, 0, lang)}</dd></>}
        {r.glacier_pct_up !== null && <><dt>{t(lang, "glacierUp")}</dt><dd>{pct(r.glacier_pct_up, lang)}</dd></>}
        {r.irrigated_pct_up !== null && <><dt>{t(lang, "irrigatedUp")}</dt><dd>{pct(r.irrigated_pct_up, lang)}</dd></>}
        <dt>{t(lang, "upNetwork")}</dt>
        <dd>{r.upstream_reaches > 0
          ? t(lang, "upNetworkValue", { n: num(r.upstream_reaches, 0, lang), km: km(Math.max((r.up_km_area ?? 0) - (r.length_km ?? 0), 0)) })
          : t(lang, "upNone")}</dd>
        <dt>{t(lang, "downNetwork")}</dt>
        <dd>
          <ol className="dn-list">
            {r.downstream.map((d, i) => (
              <li key={`${i}-${d.name ?? d.name_local}`}><span dir="auto"><Mixed lang={lang} text={riverName(lang, d.name, d.name_local)} /></span>
                <span className="muted small">{d.from_km > 0 ? t(lang, "afterKm", { km: km(d.from_km) }) : t(lang, "nextReach")}</span></li>
            ))}
            {end && <li className="dn-end">{end}</li>}
          </ol>
        </dd>
        {r.basins.length > 0 && (
          <><dt>{t(lang, "inBasins")}</dt>
            <dd><ul className="dn-list">{r.basins.map((b) => (
              <li key={b.id}><span dir="auto">{b.name ? <Mixed lang={lang} text={b.name} /> : t(lang, "basinUnnamed")}</span><span className="muted small">{t(lang, `basinLevel${b.level}`)}</span></li>
            ))}</ul></dd></>
        )}
        <ModelSource lang={lang} r={r} />
      </dl>
      <TraceButtons lang={lang} kind="reach" trace={trace} onTrace={onTrace} />
      <p className="note"><Mixed lang={lang} text={nameNote} /></p>
      {r.outside && <p className="note">{t(lang, "reachOutsideNote")}</p>}
      <p className="note"><Mixed lang={lang} text={t(lang, "riverModelNote")} /></p>
    </>
  );
}

/** A modelled basin. The point clicked lies in a sub-basin (level 6) and a basin (level 4): the reader can switch. */
function Basin({ lang, pick, trace, onTrace, onPick }: { lang: Lang; pick: PointPick; trace: Trace | null; onTrace: (d: TraceDir) => void; onPick: (p: PointPick) => void }) {
  const pp = pick.props;
  const stack = (Array.isArray(pp._all) ? pp._all : [pp]) as Record<string, unknown>[];
  const aid = str(pp.aid);
  const { rec: r, err } = useRecord(`area:${aid}`, () => api.area(aid));
  const levels = stack.length > 1 && (
    <div className="seg small" role="radiogroup" onKeyDown={segKeys} aria-label={t(lang, "basinScale")}>
      {stack.map((b) => (
        <button key={str(b.aid)} type="button" role="radio" aria-checked={b.aid === pp.aid}
          onClick={() => b.aid !== pp.aid && onPick({ layer: pick.layer, props: { ...b, _all: stack } })}>
          {t(lang, `basinLevel${str(b.lvl)}`)}
        </button>
      ))}
    </div>
  );
  if (err) return <>{levels}<p className="error" role="alert">{err}</p></>;
  if (!r) return <>{levels}<div className="skeleton" style={{ height: 160 }} /></>;
  const a = r.attrs as Record<string, number | boolean | string | null | undefined>;
  const n = (k: string) => (typeof a[k] === "number" ? (a[k] as number) : null);
  const title = riverName(lang, r.name, str(a.name_local) || null);
  const share = n("share_in_country");
  // Two facts the source gives apart: where the water goes next, and whether its system ever reaches the sea.
  const drains = t(lang, "drainsLine", { where: t(lang, a.leaves_area ? "drainsOut" : a.next_down ? "drainsNext" : "drainsOwn"),
    endo: t(lang, a.endorheic ? "endoYes" : "endoNo") });
  return (
    <>
      <h2 id="feat-title" className="place-title" dir="auto">{title ? <Mixed lang={lang} text={t(lang, "basinOf", { name: title })} /> : t(lang, "basinUnnamed")}</h2>
      <p className="place-sub"><span>{t(lang, `basinLevel${str(a.level)}`)}</span><span dir="ltr"><English lang={lang}>HYBAS {str(a.hybas_id)}</English></span></p>
      {levels}
      <dl className="dl">
        <dt>{t(lang, "areaIn")}</dt>
        <dd>{t(lang, "km2", { v: num(r.area_km2, 0, lang) })}
          {share !== null && n("sub_area_km2") !== null && share < 0.995 && (
            <span className="muted small">{t(lang, "areaShare", { p: pct(share * 100, lang), all: t(lang, "km2", { v: num(n("sub_area_km2"), 0, lang) }) })}</span>
          )}</dd>
        {r.provinces.length > 0 && (
          <><dt>{t(lang, "provinces")}</dt>
            <dd><ul className="dn-list">{r.provinces.map((p) => (
              <li key={p.id}><span>{named(lang, p.en, p.prs, p.ps)}</span>
                {p.km2 !== null && <span className="muted small">{t(lang, "km2", { v: num(p.km2, 0, lang) })}</span>}</li>
            ))}</ul></dd></>
        )}
        {n("up_area_km2") !== null && <><dt>{t(lang, "upArea")}</dt><dd>{t(lang, "km2", { v: num(n("up_area_km2"), 0, lang) })}</dd></>}
        {n("dis_avg_m3s") !== null && (
          <><dt>{t(lang, "flowOutlet")}</dt><dd>{flow(n("dis_avg_m3s")!, lang)}
            {n("dis_min_m3s") !== null && n("dis_max_m3s") !== null && (
              <span className="muted small">{t(lang, "flowRange", { lo: flow(n("dis_min_m3s")!, lang), hi: flow(n("dis_max_m3s")!, lang) })}</span>
            )}</dd></>
        )}
        {n("runoff_mm") !== null && <><dt>{t(lang, "runoff")}</dt><dd>{t(lang, "mmYear", { v: num(n("runoff_mm"), 0, lang) })}</dd></>}
        {n("elevation_m") !== null && <><dt>{t(lang, "meanElevation")}</dt><dd>{t(lang, "metres", { v: num(n("elevation_m"), 0, lang) })}</dd></>}
        {n("glacier_pct_up") !== null && <><dt>{t(lang, "glacierUp")}</dt><dd>{pct(n("glacier_pct_up")!, lang)}</dd></>}
        {n("irrigated_pct_up") !== null && <><dt>{t(lang, "irrigatedUp")}</dt><dd>{pct(n("irrigated_pct_up")!, lang)}</dd></>}
        <dt>{t(lang, "drains")}</dt><dd>{drains}</dd>
        <ModelSource lang={lang} r={r} />
      </dl>
      <TraceButtons lang={lang} kind="basin" trace={trace} onTrace={onTrace} />
      <p className="note"><Mixed lang={lang} text={t(lang, title ? "basinNamedNote" : "basinUnnamedNote")} /></p>
      <p className="note"><Mixed lang={lang} text={t(lang, "basinModelNote")} /></p>
    </>
  );
}

/** A pegmatite field as the 2007 USGS assessment drew it: a mapped outline, not a measured resource. */
function Pegmatite({ lang, aid }: { lang: Lang; aid: string }) {
  const { rec: r, err } = useRecord(`area:${aid}`, () => api.area(aid));
  if (err) return <p className="error" role="alert">{err}</p>;
  if (!r) return <div className="skeleton" style={{ height: 120 }} />;
  const a = r.attrs;
  const rows: [string, string][] = [
    ["commodities", str(a.commodities)], ["minorCommoditiesRow", str(a.minor_commodities)], ["depositType", str(a.deposit_type)],
    ["sourceProvince", str(a.source_province)], ["sourceRef", str(a.source_id)],
  ];
  return (
    <>
      <h2 id="feat-title" className="place-title" dir="auto">{r.name ? <Mixed lang={lang} text={r.name} /> : t(lang, "pegmatite")}</h2>
      <p className="place-sub"><span>{t(lang, "pegmatite")}</span></p>
      <dl className="dl">
        <dt>{t(lang, "where")}</dt><dd>{r.provinces.map((p) => named(lang, p.en, p.prs, p.ps)).join(comma(lang)) || "–"}</dd>
        <dt>{t(lang, "areaMapped")}</dt><dd>{t(lang, "km2", { v: num(r.area_km2, 0, lang) })}</dd>
        {rows.filter(([, v]) => v).map(([k, v]) => <Fragment key={k}><dt>{t(lang, k)}</dt><dd><English lang={lang}>{v}</English></dd></Fragment>)}
        <dt>{t(lang, "source")}</dt><dd>
          <SourceChip lang={lang} tierWord p={{ dataset_id: r.dataset_id, dataset: r.dataset, source: r.source, tier: r.tier, period: r.period || "–",
            period_start: "", period_end: "", estimate_type: "published record", confidence: "", status: r.status }} />
        </dd>
        {r.license && <><dt>{t(lang, "license")}</dt><dd><English lang={lang}>{r.license}</English></dd></>}
      </dl>
      <p className="note"><Mixed lang={lang} text={t(lang, "pegmatiteNote")} /></p>
    </>
  );
}

function Quake({ lang, pp }: { lang: Lang; pp: Record<string, unknown> }) {
  const id = str(pp.id).replace(/^usgs:/, "");
  const url = safeUrl(`https://earthquake.usgs.gov/earthquakes/eventpage/${encodeURIComponent(id)}`);
  return (
    <>
      <h2 id="feat-title" className="place-title"><bdi dir="ltr">M{num(Number(pp.m), 1, lang)}</bdi></h2>
      <p className="place-sub"><span><English lang={lang}>{str(pp.title)}</English></span></p>
      <dl className="dl">
        <dt>{t(lang, "when")}</dt><dd>{dateShort(new Date(Number(pp.t) * 1000).toISOString())}</dd>
        <dt>{t(lang, "depth")}</dt><dd>{t(lang, "depthKm", { v: num(Number(pp.d), 0, lang) })}</dd>
        <dt>{t(lang, "source")}</dt><dd><English lang={lang}>USGS ComCat</English>{comma(lang)}{t(lang, "verified")} <span className="chip-tier">{tierWord(2, lang, true)}</span></dd>
      </dl>
      {url && <a className="pop-link" href={url} target="_blank" rel="noopener noreferrer"><Mixed lang={lang} text={t(lang, "eventPage")} /></a>}
    </>
  );
}

function Disaster({ lang, pp }: { lang: Lang; pp: Record<string, unknown> }) {
  return (
    <>
      <h2 id="feat-title" className="place-title"><English lang={lang}>{str(pp.type)}</English></h2>
      <p className="place-sub">
        {str(pp.district) && <span><English lang={lang}>{str(pp.district)}</English></span>}
        {str(pp.province) && <span><English lang={lang}>{str(pp.province)}</English></span>}
      </p>
      <dl className="dl">
        <dt>{t(lang, "when")}</dt><dd>{dateShort(new Date(Number(pp.t) * 1000).toISOString())}</dd>
        <dt>{t(lang, "affected")}</dt><dd>{num(Number(pp.people || 0), 0, lang)}</dd>
        <dt>{t(lang, "killed")}</dt><dd>{num(Number(pp.killed || 0), 0, lang)}</dd>
        <dt>{t(lang, "source")}</dt><dd><English lang={lang}>OCHA</English>{comma(lang)}{t(lang, "provisional")} <span className="chip-tier">{tierWord(2, lang, true)}</span></dd>
      </dl>
      <p className="note"><Mixed lang={lang} text={t(lang, "disasterPlaced")} /></p>
    </>
  );
}

function Feature({ lang, fid }: { lang: Lang; fid: string }) {
  const [f, setF] = useState<Record<string, unknown> | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [sel, setSel] = useState<Price | null>(null);
  const [series, setSeries] = useState<{ obs_date: string; p: number }[] | null>(null);
  useEffect(() => {
    let live = true;
    setF(null); setErr(null); setSel(null);
    api.feature(fid).then((r) => live && setF(r)).catch((e) => live && setErr(String(e.message || e)));
    return () => { live = false; };
  }, [fid]);
  useEffect(() => {
    if (!sel) { setSeries(null); return; }
    let live = true;
    api.priceSeries(sel.commodity, sel.unit, fid).then((r) => live && setSeries(r.points)).catch(() => live && setSeries(null));
    return () => { live = false; };
  }, [sel, fid]);
  if (err) return <p className="error" role="alert">{err}</p>;
  if (!f) return <div className="skeleton" style={{ height: 120 }} />;
  const attrs = (f.attrs || {}) as Record<string, unknown>;
  if (f.layer === "mineral") return <Mineral lang={lang} f={f} attrs={attrs} />;
  if (f.layer === "terrain") return <Pass lang={lang} f={f} attrs={attrs} />;
  if (f.layer === "landform" || f.layer === "waterbody") return <Named lang={lang} f={f} attrs={attrs} />;
  const prices = ((f.prices || []) as Price[]).filter((p) => p.pricetype === "Retail" && p.currency === "AFN");
  // One format for the column: a decimal for every row when any price is under 100 afghanis.
  const priceFmt = listFormat(prices.map((p) => p.price), { decimals: prices.some((p) => p.price < 100) ? 1 : 0 }, lang);
  return (
    <>
      <h2 id="feat-title" className="place-title" dir="auto">{str(f.name)
        ? <Mixed lang={lang} text={str(f.name)} /> : <English lang={lang}>{str(f.subtype).replace(/_/g, " ")}</English>}</h2>
      <p className="place-sub">
        {str(f.name_local) && <span className="alt-name" dir="auto">{str(f.name_local)}</span>}
        <span><English lang={lang}>{str(f.subtype).replace(/_/g, " ")}</English></span>
      </p>
      <dl className="dl">
        <Where lang={lang} f={f} />
        {str(attrs.operator_type) && <><dt>{t(lang, "operator")}</dt><dd><English lang={lang}>{str(attrs.operator_type)}</English></dd></>}
        {str(attrs.population) && <><dt>{t(lang, "population")}</dt><dd>{num(Number(attrs.population), 0, lang)}</dd></>}
        <Source lang={lang} f={f} />
      </dl>
      {f.layer !== "market" && <p className="note">{t(lang, "mappedNote")}</p>}
      {prices.length > 0 && (
        <section className="sect">
          <h3 className="h3">{t(lang, "prices")}</h3>
          <table className="tbl">
            <thead><tr><th>{t(lang, "type")}</th><th className="num"><English lang={lang}>AFN</English></th><th>{t(lang, "when")}</th></tr></thead>
            <tbody>
              {prices.map((p) => (
                <tr key={`${p.commodity}${p.unit}`} className={sel === p ? "on" : undefined}>
                  <td><button type="button" className="link-btn" onClick={() => setSel(p)}><bdi lang="en">{p.commodity}</bdi></button> <span className="muted small" lang="en" dir="ltr">/{p.unit}</span></td>
                  <td className="num">{priceFmt(p.price)}</td>
                  <td className="muted small nowrap">{dateShort(p.obs_date)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {sel && series && series.length > 1 && (
            <>
              <h4 className="h4">{t(lang, "priceHistory")}: <bdi lang="en">{sel.commodity} (AFN/{sel.unit})</bdi></h4>
              {/* A name carries no language: in Dari and Pashto the chart is named in the reader's words, and the heading
                  above, marked English, says which commodity. */}
              <SeriesChart lang={lang} axis="years" ariaLabel={lang === "en" ? t(lang, "priceOf", { name: sel.commodity }) : t(lang, "priceHistory")}
                unit={<English lang={lang}>AFN/{sel.unit}</English>}
                fmt={listFormat(series.map((x) => x.p), { decimals: series.some((x) => x.p < 100) ? 1 : 0 }, lang)}
                series={[{ key: "p", label: sel.commodity, points: series.map((x) => ({ x: new Date(x.obs_date), y: x.p, label: dateShort(x.obs_date) })) }]} />
            </>
          )}
          <p className="note" lang="en" dir="ltr">WFP Food Prices via HDX, CC BY-IGO</p>
        </section>
      )}
    </>
  );
}
