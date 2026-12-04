import { useEffect, useMemo, useState } from "react";
import { api, type Indicator, type Lang } from "../api";
import { dateShort, listFormat, num } from "../format";
import { t } from "../i18n";
import { shortSource } from "../lib";
import { accessText, reviewKind, severityWord, statusText, tierWord } from "../sourceWords";
import { ScrollRegion } from "../ui/ScrollRegion";
import { safeUrl } from "../ui/SourceChip";
import { segKeys } from "../ui/segKeys";

type Row = Record<string, string | number | boolean | null>;
type Conflict = Awaited<ReturnType<typeof api.conflicts>>[number];

export function Sources({ lang, onBack }: { lang: Lang; onBack: () => void }) {
  // Publisher notes, dataset titles and review titles are the registry's own English text.
  const en = lang === "en" ? {} : { lang: "en", dir: "ltr" as const };
  const [data, setData] = useState<{ sources: Row[]; datasets: Row[] } | null>(null);
  const [conf, setConf] = useState<Conflict[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [tier, setTier] = useState<number | null>(null);
  const [inds, setInds] = useState<Indicator[]>([]);
  useEffect(() => {
    api.sources().then(setData).catch((e) => setErr(String(e.message || e)));
    api.conflicts().then(setConf).catch(() => setConf([]));
    // The statistics' decimals, for the values of a disagreement (the request is shared with the map, and cached).
    api.meta().then((m) => setInds(m.indicators)).catch(() => setInds([]));
  }, []);
  const titles = useMemo(() => new Map((data?.datasets || []).map((d) => [String(d.dataset_id), String(d.title)])), [data]);
  const byDs = useMemo(() => {
    const m = new Map<string, Row[]>();
    for (const d of data?.datasets || []) m.set(String(d.source_id), [...(m.get(String(d.source_id)) || []), d]);
    return m;
  }, [data]);
  const sources = (data?.sources || []).filter((s) => tier === null || s.tier === tier)
    .sort((a, b) => Number(a.tier) - Number(b.tier) || (byDs.get(String(b.source_id))?.length || 0) - (byDs.get(String(a.source_id))?.length || 0));

  return (
    <main className="page" id="main" tabIndex={-1}>
      <div className="page-inner">
        <button type="button" className="crumb" onClick={onBack}>{t(lang, "backToMap")}</button>
        <h1 className="page-title" tabIndex={-1}>{t(lang, "navSources")}</h1>
        <p className="lede">{t(lang, "sourcesIntro")}</p>
        {err && <p className="error" role="alert">{err}</p>}

        <div className="seg" role="radiogroup" onKeyDown={segKeys} aria-label={t(lang, "tier")}>
          <button type="button" role="radio" aria-checked={tier === null} onClick={() => setTier(null)}>{t(lang, "all")}</button>
          {[1, 2, 3, 4].map((k) => (
            <button key={k} type="button" role="radio" aria-checked={tier === k} onClick={() => setTier(k)}>{tierWord(k, lang)}</button>
          ))}
        </div>

        <ol className="src-list">
          {sources.map((s) => {
            const ds = byDs.get(String(s.source_id)) || [];
            const home = safeUrl(String(s.homepage_url || ""));
            return (
              <li key={String(s.source_id)} className="src">
                <h2 className="src-name">{home
                  ? <a href={home} target="_blank" rel="noopener noreferrer"><bdi {...en}>{String(s.name)}</bdi></a>
                  : <bdi {...en}>{String(s.name)}</bdi>}</h2>
                <p className="src-tier"><span className="sr-only">{t(lang, "tier")}: </span>{tierWord(Number(s.tier), lang, true)}</p>
                <p className="src-access">{t(lang, "access")}: {accessText(String(s.access_method || ""), String(s.accessed_status || ""), lang)}</p>
                {s.tier_rationale && <p className="src-note" {...en}>{String(s.tier_rationale)}</p>}
                {s.reliability_notes && <p className="src-note muted" {...en}>{String(s.reliability_notes)}</p>}
                {!ds.length && <p className="src-idle">{t(lang, "noDataYet")}</p>}
                {ds.length > 0 && (
                  <ScrollRegion label={`${String(s.name)}: ${t(lang, "dataset")}`}>
                  <table className="tbl">
                    <thead><tr><th>{t(lang, "dataset")}</th><th>{t(lang, "period")}</th><th className="num">{t(lang, "rows")}</th>
                      <th>{t(lang, "lastChecked")}</th><th>{t(lang, "updated")}</th><th>{t(lang, "status")}</th></tr></thead>
                    <tbody>
                      {ds.map((d) => (
                        <tr key={String(d.dataset_id)}>
                          <td><b {...en}>{String(d.title)}</b><br /><span className="muted small">{String(d.dataset_id)}{d.license ? <><br />{String(d.license)}</> : null}</span></td>
                          <td className="src-per"><bdi lang="en" dir="ltr">{String(d.temporal_coverage || "–")}</bdi></td>
                          <td className="num">{num(Number(d.obs || 0) + Number(d.trade_rows || 0) + Number(d.project_rows || 0) || Number(d.row_count || 0), 0, lang)}</td>
                          <td className="small src-date">{dateShort(String(d.last_checked_at || ""))}</td>
                          <td className="small src-date">{dateShort(String(d.last_changed_at || ""))}</td>
                          <td className="small">{statusText(d.version_status as string | null, d.last_run as string | null, lang)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  </ScrollRegion>
                )}
              </li>
            );
          })}
        </ol>

        {conf.length > 0 && (
          <section className="sect">
            <div className="row gap baseline">
              <h2 className="h2">{t(lang, "openItems")}</h2>
              <span className="count">{num(conf.length, 0, lang)}</span>
            </div>
            <ul className="conflicts">
              {conf.map((c) => (
                <li key={c.review_id}>
                  <span className={`sev ${c.severity}`}><span className="sr-only">{severityWord(c.severity, lang)}: </span>{reviewKind(c.kind, lang)}</span>
                  <b {...en}>{c.title}</b>
                  <span className="muted small">{dateShort(c.created_at)}</span>
                  {c.kind === "conflict" && (
                    <ConflictValues payload={c.payload} lang={lang} titles={titles} decimals={inds.find((i) => i.indicator_id === c.indicator_id)?.decimals ?? 0} />
                  )}
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </main>
  );
}

/** The values that disagree, one per dataset, each named by its publisher and title rather than its key. */
function ConflictValues({ payload, lang, titles, decimals }: {
  payload: Record<string, unknown>; lang: Lang; titles: Map<string, string>; decimals: number;
}) {
  const rows = Object.entries(payload).filter(([, v]) => v && typeof v === "object" && "value" in (v as object)) as [string, { value: number; period: string }][];
  if (!rows.length) return null;
  const fmt = listFormat(rows.map(([, v]) => v.value), { decimals }, lang);
  // The publisher's short name and the dataset's title are the registry's English text.
  const en = lang === "en" ? {} : { lang: "en", dir: "ltr" as const };
  return (
    <ul className="cv">
      {rows.map(([k, v]) => (
        <li key={k}>
          <span className="muted"><bdi {...en}>{shortSource(k)}</bdi>{titles.has(k) ? <>: <bdi {...en}>{titles.get(k)}</bdi></> : ""}</span>{" "}
          <b>{fmt(v.value)}</b> <bdi className="muted small" dir="ltr">{v.period}</bdi>
        </li>
      ))}
    </ul>
  );
}
