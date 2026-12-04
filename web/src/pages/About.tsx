import { Fragment, useEffect, useState, type ReactNode } from "react";
import { api, type Lang, type Meta } from "../api";
import { dateShort, num } from "../format";
import { t } from "../i18n";
import { DEVELOPER } from "../ui/SiteFooter";
import { ABOUT, SITE_URL } from "./aboutText";

/** Fills every {key} in a sentence with a node. t() fills one placeholder per key, and these sentences carry several. */
function fill(tpl: string, vars: Record<string, ReactNode>): ReactNode[] {
  return tpl.split(/(\{\w+\})/).map((part, i) => {
    const m = /^\{(\w+)\}$/.exec(part);
    return <Fragment key={i}>{m && m[1] in vars ? vars[m[1]] : part}</Fragment>;
  });
}

type Props = { lang: Lang; meta: Meta | null; metaFailed: boolean; onBack: () => void; onSources: () => void };

/** What the site is, what it holds (counted live), where the data comes from, and how to cite it. */
export function About({ lang, meta, metaFailed, onBack, onSources }: Props) {
  const tx = ABOUT[lang];
  const [publishers, setPublishers] = useState<string[] | null>(null);
  useEffect(() => {
    let live = true;
    // The publishers with at least one dataset loaded, in the order the Data sources page lists them.
    api.sources().then((r) => {
      if (!live) return;
      const used = new Set(r.datasets.map((d) => String(d.source_id)));
      setPublishers(r.sources.filter((s) => used.has(String(s.source_id)))
        .sort((a, b) => Number(a.tier) - Number(b.tier) || String(a.name).localeCompare(String(b.name)))
        .map((s) => String(s.name)));
    }).catch(() => live && setPublishers([]));
    return () => { live = false; };
  }, []);

  const c = meta?.counts;
  const n = (v: unknown) => <bdi>{num(Number(v), 0, lang)}</bdi>;
  const latin = (s: string) => <bdi lang="en" dir="ltr">{s}</bdi>;
  const sep = lang === "en" ? ", " : "، ";
  const section = (id: string, title: string, body: ReactNode) => (
    <section className="ab-sect" aria-labelledby={`ab-${id}`}>
      <h2 id={`ab-${id}`} className="ab-h">{title}</h2>
      {body}
    </section>
  );
  const list = (items: string[]) => <ul className="ab-list">{items.map((s) => <li key={s}>{s}</li>)}</ul>;

  return (
    <main className="page about-page" id="main" tabIndex={-1}>
      <div className="page-inner">
        <button type="button" className="crumb" onClick={onBack}>{t(lang, "backToMap")}</button>
        <h1 className="page-title" tabIndex={-1}>{tx.title}</h1>
        {section("what", tx.whatTitle, tx.what.map((p) => <p key={p} className="ab-p">{p}</p>))}
        {section("holds", tx.holdsTitle, c && meta ? (
          <>
            <p className="ab-p">{fill(tx.holds, {
              provinces: n(c.provinces), districts: n(c.districts), stats: n(meta.indicators.length), values: n(c.observations),
              datasets: n(c.datasets), publishers: n(c.sources_used ?? c.sources), points: n(c.features),
            })}</p>
            <p className="ab-p muted">{tx.holdsNote}</p>
          </>
        ) : <p className="ab-p muted">{meta || metaFailed ? tx.holdsMissing : <span className="skeleton ab-skel" />}</p>)}
        {section("do", tx.doTitle, list(tx.does))}
        {section("from", tx.fromTitle, (
          <>
            {publishers === null && <p className="ab-p"><span className="skeleton ab-skel" /></p>}
            {publishers && publishers.length > 0 && (
              <>
                <p className="ab-p">{tx.fromIntro}</p>
                <p className="ab-p ab-pubs">{publishers.map((p, i) => <Fragment key={p}>{i > 0 && sep}{latin(p)}</Fragment>)}</p>
              </>
            )}
            <p className="ab-p">{tx.fromMore}</p>
            <p className="ab-p"><button type="button" className="link-btn" onClick={onSources}>{t(lang, "navSources")}</button></p>
          </>
        ))}
        {section("labels", tx.labelTitle, list(tx.labels))}
        {section("honest", tx.honestTitle, list(tx.honest))}
        {section("notyet", tx.notYetTitle, list(tx.notYet))}
        {section("cite", tx.citeTitle, (
          <>
            <p className="ab-p ab-cite">{fill(tx.cite, { site: t(lang, "siteName"), name: latin(DEVELOPER), url: <bdi lang="en" dir="ltr" className="ab-url">{SITE_URL}</bdi>, date: <bdi>{dateShort(new Date().toISOString())}</bdi> })}</p>
            <p className="ab-p">{tx.citeNote}</p>
          </>
        ))}
        {tx.draft && <p className="ab-p muted ab-draft">{tx.draft}</p>}
      </div>
    </main>
  );
}
