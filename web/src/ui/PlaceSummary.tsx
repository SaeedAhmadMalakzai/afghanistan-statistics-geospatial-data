import type { EntityRef, Indicator, Lang, Profile, Provenance, Stat } from "../api";
import { listFormat, num } from "../format";
import { nameOf, t } from "../i18n";
import { ranksPlaces, unitLabel } from "../lib";
import { AREA, IPC, SUMMARY_FACTS, factName, ipcParts, otherPopulations, publishedAt, rankWords } from "../placeFacts";
import { Mixed } from "./English";
import { SourceChip } from "./SourceChip";

type Props = {
  lang: Lang; pr: Profile; indicators: readonly Indicator[]; current?: string;
  onIndicator: (id: string) => void; onSelect: (id: string) => void;
};

/** "At a glance": six facts about the place from its profile (no request of its own). Each keeps its source chip and,
 *  where the map can show it, a switch that puts it on the map while the place stays open. A figure the place lacks is
 *  said in words; nothing stands in for it (no OpenStreetMap count, no national value). */
export function PlaceSummary({ lang, pr, indicators, current, onIndicator, onSelect }: Props) {
  const stats = new Map(pr.stats.map((s) => [s.indicator_id, s]));
  const catalogue = new Map(indicators.map((i) => [i.indicator_id, i]));
  const province = pr.entity.level === 2 ? pr.chain.find((c) => c.level === 1) : undefined;
  return (
    <section className="sect glance" aria-labelledby="glance-title">
      <h3 id="glance-title" className="h3">{t(lang, "glance")}</h3>
      <dl className="facts">
        {SUMMARY_FACTS.map((f) => f.id === AREA
          ? <AreaFact key={f.id} lang={lang} area={pr.entity.area_km2} source={pr.area_source} />
          : <StatFact key={f.id} lang={lang} id={f.id} s={stats.get(f.id)} ind={catalogue.get(f.id)} on={current === f.id}
              name={factName(catalogue.get(f.id) ?? stats.get(f.id), f.key, lang)} level={pr.entity.level as 1 | 2}
              others={f.id === "pop.total" ? pr.population : []} province={province}
              onShow={() => onIndicator(f.id)} onProvince={onSelect} />)}
      </dl>
    </section>
  );
}

function AreaFact({ lang, area, source }: { lang: Lang; area: number | null; source?: Provenance | null }) {
  return (
    <div className="fact">
      <dt>{t(lang, "area")}</dt>
      <dd>
        {area ? (
          <>
            <p className="fact-val">{num(area, 0, lang)} <span className="unit">{unitLabel("km²", lang)}</span></p>
            {source && <p className="fact-meta"><SourceChip p={source} lang={lang} compact /></p>}
          </>
        ) : <p className="fact-none">{t(lang, "noFigure")}</p>}
      </dd>
    </div>
  );
}

type StatFactProps = {
  lang: Lang; id: string; name: string; s?: Stat; ind?: Indicator; on: boolean; level: 1 | 2;
  others: readonly (Provenance & { value: number })[]; province?: EntityRef;
  onShow: () => void; onProvince: (id: string) => void;
};

function StatFact({ lang, id, name, s, ind, on, level, others, province, onShow, onProvince }: StatFactProps) {
  return (
    <div className={`fact${on ? " on" : ""}`}>
      <dt><Mixed lang={lang} text={name} /></dt>
      <dd>
        {s ? <Figure lang={lang} id={id} s={s} others={others} /> : <Missing lang={lang} ind={ind} level={level} province={province} onProvince={onProvince} />}
        {s && ind && publishedAt(ind, level) && (
          <button type="button" className="btn fact-map" aria-pressed={on} onClick={onShow}
            aria-label={`${t(lang, "showOnMap")}: ${name}`}>{t(lang, "showOnMap")}</button>
        )}
      </dd>
    </div>
  );
}

/** The value, any other population source that differs by more than 5 % (each with its own chip), the source and the
 *  rank. A phase is a category: written as its phase and name, with no rank. */
function Figure({ lang, id, s, others }: { lang: Lang; id: string; s: Stat; others: readonly (Provenance & { value: number })[] }) {
  const alt = id === "pop.total" ? otherPopulations(s, others) : [];
  const fmt = listFormat([s.value, ...alt.map((r) => r.value)], s, lang);
  const rank = ranksPlaces(id) && s.rank && s.of ? rankWords(lang, s.rank, s.of, s.tied) : null;
  const [phase, weighted] = ipcParts(s.value, lang);
  return (
    <>
      {id === IPC
        ? <p className="fact-val fact-phase">{phase} <span className="unit">{weighted}</span></p>
        : <p className="fact-val">{fmt(s.value)} <span className="unit">{unitLabel(s.unit, lang)}</span></p>}
      <p className="fact-meta">
        <SourceChip p={s} lang={lang} />
        {rank && <span className="rank">{rank}</span>}
      </p>
      {alt.map((r) => (
        <p key={`${r.dataset_id}${r.period}`} className="fact-alt">
          <span>{t(lang, "popOther", { v: fmt(r.value) })}</span>
          <SourceChip p={r} lang={lang} />
        </p>
      ))}
    </>
  );
}

/** No figure for this place: published only for the other level (the province is a link), or not at all. */
function Missing({ lang, ind, level, province, onProvince }: { lang: Lang; ind?: Indicator; level: 1 | 2; province?: EntityRef; onProvince: (id: string) => void }) {
  if (ind && level === 2 && !publishedAt(ind, 2) && publishedAt(ind, 1)) {
    return (
      <p className="fact-none">
        {t(lang, "forProvinces")}
        {province && <>{" "}<button type="button" className="link-btn" onClick={() => onProvince(province.entity_id)}>
          {t(lang, "seeProvince", { p: nameOf(province, lang) })}</button></>}
      </p>
    );
  }
  if (ind && level === 1 && !publishedAt(ind, 1) && publishedAt(ind, 2)) return <p className="fact-none">{t(lang, "forDistricts")}</p>;
  return <p className="fact-none">{t(lang, "noFigure")}</p>;
}
