import { useEffect, useState, type ReactNode } from "react";
import { api, type Lang, type Profile, type Stat } from "../api";
import { dateShort, listFormat, num, value as fmtValue } from "../format";
import { comma, t } from "../i18n";
import { DOMAINS, ranksPlaces, shortSource, unitLabel } from "../lib";
import type { Overlay } from "../map/MapView";
import { DEPOSIT_CLASSES, MINERAL_COLORS, MINERAL_GROUPS } from "../map/style";
import { rankWords, topicsOf } from "../placeFacts";
import { Bars, PairBars } from "./charts";
import { English, Mixed } from "./English";
import { SourceChip, safeUrl } from "./SourceChip";
import { StatName } from "./StatPicker";

const AGE_ORDER = ["0-2", "3-5", "6-12", "13-17", "18-59", "60+"];
const OSM_LAYERS: { layer: string; overlay: Overlay; key: string }[] = [
  { layer: "health", overlay: "health", key: "l_health" }, { layer: "education", overlay: "education", key: "l_education" },
  { layer: "airport", overlay: "airport", key: "l_airport" }, { layer: "place", overlay: "place", key: "l_place" },
  { layer: "market", overlay: "market", key: "l_market" },
];
const DEPOSITS = new Set(DEPOSIT_CLASSES);
/** The two record sections kept apart from the topics: their sources and caveats differ (volunteer mapping; a 2007 survey). */
const OSM = "osm", GEOLOGY = "geology";

type Props = {
  lang: Lang; pr: Profile; current?: string; overlays: Set<Overlay>;
  onIndicator: (id: string) => void; onToggle: (o: Overlay) => void;
};

/** Everything else about the place, one collapsible section per topic: its figures, and the records that belong to the
 *  topic (population sources and age groups, earthquakes and disasters, humanitarian partners). Only the current
 *  statistic's topic starts open, and a section's content is built only while it is open, so nothing is fetched for a
 *  section nobody opened. Remount (key) per place, so each place starts the same way. */
export function PlaceTopics({ lang, pr, current, overlays, onIndicator, onToggle }: Props) {
  const extra = [
    ...(pr.population.filter((x) => x.value > 0).length > 1 ? ["population"] : []),
    ...(pr.quakes.length || pr.disasters.length ? ["hazards"] : []),
    ...(pr.sectors.length ? ["organizations"] : []),
  ];
  const topics = topicsOf(pr.stats, DOMAINS, extra);
  const currentDomain = pr.stats.find((s) => s.indicator_id === current)?.domain;
  const [open, setOpen] = useState<ReadonlySet<string>>(() => new Set(currentDomain ? [currentDomain] : []));
  const setOne = (id: string, isOpen: boolean) => setOpen((prev) => {
    if (prev.has(id) === isOpen) return prev;
    const next = new Set(prev);
    if (isOpen) next.add(id); else next.delete(id);
    return next;
  });
  // The current statistic's topic opens when that statistic becomes known (the list of statistics can arrive after the
  // place) or changes; the reader's own choices for the other topics stay. Set during render, so no frame shows it shut.
  const [openedFor, setOpenedFor] = useState(currentDomain);
  if (currentDomain && currentDomain !== openedFor) {
    setOpenedFor(currentDomain);
    setOne(currentDomain, true);
  }
  const osm = osmCounts(pr), mapped = osm.reduce((n, r) => n + r.n, 0);
  const geo = geologyCounts(pr);
  if (!topics.length && !mapped && !geo) return null;
  return (
    <section className="sect topics" aria-labelledby="topics-title">
      <h3 id="topics-title" className="h3">{t(lang, "topicsTitle")}</h3>
      {topics.map(({ domain, stats }) => (
        <Topic key={domain} lang={lang} id={domain} title={t(lang, domain)} count={figures(stats.length, lang)} open={open.has(domain)} onToggle={setOne}>
          {stats.length > 0 && <FigureList lang={lang} stats={stats} current={current} onIndicator={onIndicator} />}
          {domain === "population" && <><PopulationSources lang={lang} pr={pr} /><AgeSex lang={lang} id={pr.entity.entity_id} /></>}
          {domain === "hazards" && <Hazards lang={lang} pr={pr} />}
          {domain === "organizations" && <Partners lang={lang} pr={pr} />}
        </Topic>
      ))}
      {mapped > 0 && (
        <Topic lang={lang} id={OSM} title={t(lang, "mapped")} count={records(mapped, lang)} open={open.has(OSM)} onToggle={setOne}>
          <Mapped lang={lang} rows={osm} overlays={overlays} onToggle={onToggle} />
        </Topic>
      )}
      {geo > 0 && (
        <Topic lang={lang} id={GEOLOGY} title={t(lang, "geoRecords")} count={records(geo, lang)} open={open.has(GEOLOGY)} onToggle={setOne}>
          <Geology lang={lang} pr={pr} overlays={overlays} onToggle={onToggle} />
        </Topic>
      )}
    </section>
  );
}

const figures = (n: number, lang: Lang) => (n === 0 ? "" : n === 1 ? t(lang, "oneFigure") : t(lang, "nFigures", { n: num(n, 0, lang) }));
const records = (n: number, lang: Lang) => (n === 1 ? t(lang, "oneRecord") : t(lang, "nRecords", { n: num(n, 0, lang) }));

/** A native disclosure. Its summary holds only words (no buttons); the content exists only while it is open. */
function Topic({ lang, id, title, count, open, onToggle, children }: { lang: Lang; id: string; title: string; count: string; open: boolean;
  onToggle: (id: string, open: boolean) => void; children: ReactNode }) {
  return (
    <details className="cov-dom topic" open={open} onToggle={(e) => onToggle(id, e.currentTarget.open)}>
      <summary>
        {/* The comma is read, not drawn. It sits in line inside the title: a hidden element of its own (or the next flex
            item) makes Chrome read a space before it ("Population , 14 figures"). */}
        <b><Mixed lang={lang} text={title} />{count && <span className="sep-read">{comma(lang).trim()}</span>}</b>
        {count && <span className="muted small">{count}</span>}
      </summary>
      {open && <div className="topic-body">{children}</div>}
    </details>
  );
}

/** A topic's figures for this place: name (puts it on the map), value, rank and source. */
function FigureList({ lang, stats, current, onIndicator }: { lang: Lang; stats: Stat[]; current?: string; onIndicator: (id: string) => void }) {
  return (
    <ul className="kf">
      {stats.map((s) => {
        // No rank for a phase; places that share a value share its rank, and the words say so.
        const rank = s.rank && s.of && ranksPlaces(s.indicator_id) ? { r: s.rank, n: s.of } : null;
        const rankText = rank ? rankWords(lang, rank.r, rank.n, s.tied) : "";
        return (
          <li key={s.indicator_id} className={s.indicator_id === current ? "on" : undefined}>
            <button type="button" className="kf-name" onClick={() => onIndicator(s.indicator_id)}><StatName ind={s} lang={lang} /></button>
            <span className="kf-val">{fmtValue(s.value, s, lang)} <span className="unit">{unitLabel(s.unit, lang)}</span></span>
            <span className="kf-meta">
              {rank ? (
                <span className="kf-rank">
                  <span className="kf-track" aria-hidden="true"><i style={{ insetInlineStart: `${((rank.r - 1) / Math.max(1, rank.n - 1)) * 100}%` }} /></span>
                  <em>{rankText}</em>
                </span>
              ) : <span />}
              <SourceChip p={s} lang={lang} compact />
              {s.sources > 1 && <span className="muted small">{t(lang, "sourcesCount", { n: num(s.sources, 0, lang) })}</span>}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

function PopulationSources({ lang, pr }: { lang: Lang; pr: Profile }) {
  const rows = pr.population.filter((x) => x.value > 0);
  if (rows.length < 2) return null;
  const vals = rows.map((r) => r.value);
  const spread = (Math.max(...vals) - Math.min(...vals)) / Math.min(...vals);
  return (
    <div className="topic-part">
      <h4 className="h4">{spread > 0.05 ? t(lang, "popSources") : t(lang, "population")}</h4>
      <Bars ariaLabel={t(lang, "popSources")} fmt={listFormat(vals, { decimals: 0 }, lang)}
        rows={rows.map((r) => ({ key: `${r.dataset_id}${r.period}`, value: r.value,
          label: <English lang={lang}>{r.source || shortSource(r.dataset_id)}</English>, sub: <SourceChip p={r} lang={lang} /> }))} />
      <p className="note">{t(lang, "popNote")}</p>
    </div>
  );
}

function AgeSex({ lang, id }: { lang: Lang; id: string }) {
  const [b, setB] = useState<{ dataset_id: string | null; period: string | null; parts: { disagg: string; value: number }[] } | null>(null);
  useEffect(() => {
    let live = true;
    setB(null);
    api.breakdown(id, "pop.by_age_sex").then((r) => live && setB(r)).catch(() => live && setB(null));
    return () => { live = false; };
  }, [id]);
  if (!b || b.parts.length < 4) return null;
  const get = (sex: string, age: string) => b.parts.find((x) => x.disagg === `${sex}:${age}`)?.value ?? 0;
  const groups = AGE_ORDER.map((a) => ({ label: a, a: get("f", a), b: get("m", a) }));
  const fmt = listFormat(groups.flatMap((g) => [g.a, g.b]), { decimals: 0 }, lang);
  return (
    <div className="topic-part">
      <h4 className="h4">{t(lang, "byAge")}</h4>
      <PairBars groups={groups} aLabel={t(lang, "female")} bLabel={t(lang, "male")} fmt={fmt} ariaLabel={t(lang, "byAge")} />
      <p className="note">{t(lang, "perYear")} <English lang={lang}>{shortSource(b.dataset_id ?? "")}</English>{comma(lang)}<bdi dir="ltr">{b.period}</bdi></p>
    </div>
  );
}

function Hazards({ lang, pr }: { lang: Lang; pr: Profile }) {
  return (
    <>
      {pr.disasters.length > 0 && (
        <div className="topic-part">
          <h4 className="h4">{t(lang, "disasters")}</h4>
          <table className="tbl">
            <thead><tr><th>{t(lang, "type")}</th><th className="num">{t(lang, "incidents")}</th><th className="num">{t(lang, "affected")}</th><th className="num">{t(lang, "killed")}</th></tr></thead>
            <tbody>{pr.disasters.map((d) => (
              <tr key={d.type}><td><English lang={lang}>{d.type}</English></td><td className="num">{num(d.n, 0, lang)}</td><td className="num">{num(d.people, 0, lang)}</td><td className="num">{num(d.killed, 0, lang)}</td></tr>
            ))}</tbody>
          </table>
          <p className="note"><English lang={lang}>OCHA</English>{comma(lang)}{t(lang, "provisional")}</p>
        </div>
      )}
      {pr.quakes.length > 0 && (
        <div className="topic-part">
          <h4 className="h4">{t(lang, "quakes")}</h4>
          <ul className="quakes">
            {pr.quakes.map((q) => (
              <li key={q.event_id}>
                <span className="mag" style={{ inlineSize: `${10 + (q.mag - 4) * 9}px`, blockSize: `${10 + (q.mag - 4) * 9}px` }} aria-hidden="true" />
                <b><bdi dir="ltr">M{num(q.mag, 1, lang)}</bdi></b>
                <span>{dateShort(q.occurred_at)}</span>
                <span className="muted">{t(lang, "depthKm", { v: num(q.depth, 0, lang) })}</span>
                {safeUrl(q.source_url) && <a href={safeUrl(q.source_url)} target="_blank" rel="noopener noreferrer"><English lang={lang}>USGS</English></a>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}

/** The humanitarian partners of the 3W: organisations per sector, and some of them by name. The API lists only the
 *  organisations working in the most districts and sectors, so the note gives the place's own total (from the API)
 *  and says how many are listed; a list's length is never written as the total. */
function Partners({ lang, pr }: { lang: Lang; pr: Profile }) {
  if (!pr.sectors.length) return null;
  const listed = pr.organizations.length, total = pr.organizations_total;
  return (
    <div className="topic-part">
      <h4 className="h4"><Mixed lang={lang} text={t(lang, "partners")} /></h4>
      <Bars ariaLabel={t(lang, "partners")} fmt={(v) => num(v, 0, lang)} rows={pr.sectors.map((s) => ({
        key: s.sector, value: s.orgs, label: <English lang={lang}>{s.sector.replace(/^Operatioanl Presence: /, "")}</English> }))} />
      <ul className="orgs">
        {pr.organizations.map((o) => (
          <li key={o.org_id}>
            <b><English lang={lang}>{o.acronym || o.name}</English></b>
            {o.acronym && <span className="muted"> <English lang={lang}>{o.name}</English></span>}
            {o.org_type && <span className="muted small">{comma(lang)}<English lang={lang}>{o.org_type}</English></span>}
          </li>
        ))}
      </ul>
      <p className="note">
        <English lang={lang}>OCHA 3W</English>
        {total != null && <>{comma(lang)}{t(lang, "orgsTotal", { n: num(total, 0, lang) })}</>}
        {total != null && listed < total && <>. {t(lang, "orgsListed", { k: num(listed, 0, lang) })}</>}
      </p>
    </div>
  );
}

/** How many features of each OpenStreetMap layer the place holds. */
function osmCounts(pr: Profile): { layer: string; overlay: Overlay; key: string; n: number }[] {
  const counts = new Map<string, number>();
  for (const l of pr.layers) counts.set(l.layer, (counts.get(l.layer) || 0) + l.n);
  return OSM_LAYERS.map((l) => ({ ...l, n: counts.get(l.layer) || 0 })).filter((l) => l.n > 0);
}

const sumOf = (pr: Profile, layer: string) => pr.layers.filter((l) => l.layer === layer).reduce((n, l) => n + l.n, 0);
const geologyCounts = (pr: Profile) => sumOf(pr, "mineral") + sumOf(pr, "terrain");

function Mapped({ lang, rows, overlays, onToggle }: { lang: Lang; rows: ReturnType<typeof osmCounts>; overlays: Set<Overlay>; onToggle: (o: Overlay) => void }) {
  return (
    <>
      <ul className="mapped">
        {rows.map((l) => (
          <li key={l.layer}>
            <button type="button" className={`toggle${overlays.has(l.overlay) ? " on" : ""}`} aria-pressed={overlays.has(l.overlay)} onClick={() => onToggle(l.overlay)}>
              <span><Mixed lang={lang} text={t(lang, l.key)} /></span><b>{num(l.n, 0, lang)}</b>
            </button>
          </li>
        ))}
      </ul>
      <p className="note"><Mixed lang={lang} text={t(lang, "mappedNote")} /></p>
    </>
  );
}

/** Mineral records and passes of the USGS compilation in this place. Kept apart from the OpenStreetMap counts:
 *  a different source, and a record of what surveys found by 2007, not of what is worked today. */
function Geology({ lang, pr, overlays, onToggle }: { lang: Lang; pr: Profile; overlays: Set<Overlay>; onToggle: (o: Overlay) => void }) {
  const groups = pr.layers.filter((l) => l.layer === "mineral");
  const records = sumOf(pr, "mineral"), passes = sumOf(pr, "terrain");
  const classes = pr.mineral_classes || [];
  const count = (pick: (cls: string) => boolean) => classes.filter((c) => pick(c.cls)).reduce((sum, c) => sum + c.n, 0);
  const mix: [string, number][] = [
    ["depositsLabel", count((c) => DEPOSITS.has(c))], ["occurrencesLabel", count((c) => c === "occurrence" || c === "showing")],
    ["noClassLabel", count((c) => c === "not_stated")],
  ];
  const rows: { overlay: Overlay; key: string; n: number }[] = [
    { overlay: "mineral", key: "l_mineral", n: records }, { overlay: "terrain", key: "l_terrain", n: passes },
  ];
  return (
    <>
      <ul className="mapped">
        {rows.filter((r) => r.n).map((r) => (
          <li key={r.overlay}>
            <button type="button" className={`toggle${overlays.has(r.overlay) ? " on" : ""}`} aria-pressed={overlays.has(r.overlay)} onClick={() => onToggle(r.overlay)}>
              <span><Mixed lang={lang} text={t(lang, r.key)} /></span><b>{num(r.n, 0, lang)}</b>
            </button>
          </li>
        ))}
      </ul>
      {records > 0 && (
        <>
          {classes.length > 0 && (
            <ul className="min-mix">
              {mix.filter(([, n]) => n).map(([k, n]) => <li key={k}><span>{t(lang, k)}</span><b>{num(n, 0, lang)}</b></li>)}
            </ul>
          )}
          <ul className="min-groups">
            {groups.map((g) => (
              <li key={g.subtype}><i style={{ background: MINERAL_COLORS[MINERAL_GROUPS[g.subtype]] }} aria-hidden="true" /><span>{t(lang, `mg_${g.subtype}`)}</span><b>{num(g.n, 0, lang)}</b></li>
            ))}
          </ul>
          <p className="note"><Mixed lang={lang} text={t(lang, "mineralNote")} /></p>
        </>
      )}
    </>
  );
}
