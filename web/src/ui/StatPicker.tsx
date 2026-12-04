import { useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import type { Indicator, Lang, Meta } from "../api";
import { num } from "../format";
import { nameOf, t } from "../i18n";
import { coverageKind, domainRank, hasMap } from "../lib";
import { findStats, nameOrder } from "../statFind";
import { Mixed } from "./English";
import { HTML_LANG } from "./SiteHeader";

export const PICKER_ID = "stat-picker";

/** A statistic's name (from the catalogue or from a place's figures). One with no Dari or Pashto name yet shows in
 *  English and is marked so (read out in English, its brackets in order), isolated inside the right-to-left line; a
 *  Dari or Pashto name keeps the Latin names inside it ("(WorldCover)") marked and isolated the same way. */
export function StatName({ ind, lang }: { ind: Pick<Indicator, "name_en" | "name_prs" | "name_ps">; lang: Lang }) {
  const name = nameOf(ind, lang);
  const english = lang === "prs" ? !ind.name_prs : lang === "ps" ? !ind.name_ps && !ind.name_prs : false;
  return english ? <bdi lang="en" dir="ltr">{name}</bdi> : <Mixed lang={lang} text={name} />;
}

type Props = { lang: Lang; meta: Meta; current: string; onPick: (id: string) => void; onClose: () => void };

/** What a statistic can be mapped at, in words: "Map: provinces (18 of 34)", "National figure only". */
export function coverageLabel(ind: Indicator, counts: Meta["counts"] | undefined, lang: Lang): string {
  const c = coverageKind(ind, counts);
  const partial = (l: { n: number; of: number | null }) => l.of !== null && l.n > 0 && l.n < l.of;
  const of = (l: { n: number; of: number | null }) => t(lang, "covOf", { n: num(l.n, 0, lang), of: num(l.of ?? 0, 0, lang) });
  if (c.kind === "national") return t(lang, "covNational");
  if (c.kind === "provinces") return `${t(lang, "covProv")}${partial(c.provinces) ? ` (${of(c.provinces)})` : ""}`;
  if (c.kind === "districts") return `${t(lang, "covDist")}${partial(c.districts) ? ` (${of(c.districts)})` : ""}`;
  // Both levels: name the level that falls short, since "(31 of 34)" alone would not say which.
  const short = [
    ...(partial(c.provinces) ? [t(lang, "heldProvinces", { n: num(c.provinces.n, 0, lang), of: num(c.provinces.of ?? 0, 0, lang) })] : []),
    ...(partial(c.districts) ? [t(lang, "heldDistricts", { n: num(c.districts.n, 0, lang), of: num(c.districts.of ?? 0, 0, lang) })] : []),
  ];
  return `${t(lang, "covBoth")}${short.length ? ` (${short.join(lang === "en" ? ", " : "، ")})` : ""}`;
}

/** "16 statistics, 12 with a map". */
function topicCount(n: number, m: number, lang: Lang): string {
  const stats = n === 1 ? t(lang, "oneStat") : t(lang, "nStats", { n: num(n, 0, lang) });
  const maps = m === 0 ? t(lang, "noMaps") : m === n ? t(lang, n === 1 ? "oneMap" : "allMaps") : t(lang, "someMaps", { m: num(m, 0, lang) });
  return `${stats}${lang === "en" ? ", " : "، "}${maps}`;
}

/** The statistic picker: the topics first, then one topic's statistics; typed text searches every topic. Each statistic
 *  says what it can be mapped at. The arrow keys move through the list without choosing; Escape closes. */
export function StatPicker({ lang, meta, current, onPick, onClose }: Props) {
  const [q, setQ] = useState("");
  const [topic, setTopic] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const body = useRef<HTMLDivElement>(null);
  /** Set by a step between the topics and one topic, so focus follows it; not by typing. */
  const moved = useRef<{ to: "topic" | "topics"; from?: string } | null>(null);

  useEffect(() => {
    input.current?.focus();
    const onKey = (e: globalThis.KeyboardEvent) => { if (e.key === "Escape" && !e.defaultPrevented) { e.preventDefault(); onClose(); } };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  const byName = useMemo(() => nameOrder(lang, new Intl.Collator(HTML_LANG[lang])), [lang]);
  const sorted = useMemo(() => (list: Indicator[]) => [...list].sort((a, b) =>
    Number(hasMap(b)) - Number(hasMap(a)) || byName(nameOf(a, lang), nameOf(b, lang))), [byName, lang]);

  const byTopic = useMemo(() => {
    const m = new Map<string, Indicator[]>();
    for (const i of meta.indicators) m.set(i.domain, [...(m.get(i.domain) || []), i]);
    return [...m.entries()].sort((a, b) => domainRank(a[0]) - domainRank(b[0]));
  }, [meta]);
  const currentTopic = meta.indicators.find((i) => i.indicator_id === current)?.domain;

  const typed = q.trim();
  const found = useMemo(() => {
    if (!typed) return null;
    const hits = new Set(findStats(meta.indicators, typed, lang, (d) => ({ en: t("en", d), here: t(lang, d) })));
    return byTopic.map(([d, list]) => [d, sorted(list.filter((i) => hits.has(i)))] as const).filter(([, list]) => list.length);
  }, [typed, meta, lang, byTopic, sorted]);
  const foundN = found?.reduce((s, [, l]) => s + l.length, 0) ?? 0;
  const topicList = topic ? sorted(byTopic.find(([d]) => d === topic)?.[1] ?? []) : null;

  // Each view starts at its top; a step into a topic or back out of it moves focus with it.
  useLayoutEffect(() => {
    if (body.current) body.current.scrollTop = 0;
    const m = moved.current;
    moved.current = null;
    if (m?.to === "topic") body.current?.querySelector<HTMLElement>(".picker-topic")?.focus();
    if (m?.to === "topics" && m.from) body.current?.querySelector<HTMLElement>(`[data-topic="${m.from}"]`)?.focus();
  }, [topic, typed]);

  const openTopic = (d: string) => { moved.current = { to: "topic" }; setTopic(d); };
  const allTopics = () => { moved.current = { to: "topics", from: topic ?? undefined }; setTopic(null); };

  // Up and down move through the list, Home and End jump to its ends; up from the first item returns to the field.
  const listKeys = (e: KeyboardEvent<HTMLDivElement>) => {
    const items = [...(body.current?.querySelectorAll<HTMLElement>("[data-item]") ?? [])];
    const at = items.indexOf(document.activeElement as HTMLElement);
    let to: number | null = null;
    if (e.key === "ArrowDown") to = Math.min(items.length - 1, at + 1);
    else if (e.key === "ArrowUp") {
      if (at === 0) { e.preventDefault(); input.current?.focus(); return; }
      if (at > 0) to = at - 1;
    } else if (at >= 0 && (e.key === "Home" || e.key === "End")) to = e.key === "Home" ? 0 : items.length - 1;
    if (to === null || to < 0 || !items[to]) return;
    e.preventDefault();
    items[to].focus();
  };

  const row = (i: Indicator) => {
    const on = i.indicator_id === current;
    return (
      <li key={i.indicator_id}>
        <button type="button" data-item className={`pick${on ? " on" : ""}`} aria-current={on ? "true" : undefined} onClick={() => onPick(i.indicator_id)}>
          <span className="pick-name"><StatName ind={i} lang={lang} /></span>
          <span className="cov">{coverageLabel(i, meta.counts, lang)}</span>
        </button>
      </li>
    );
  };

  return (
    <div id={PICKER_ID} className="picker" role="dialog" aria-modal="true" aria-label={t(lang, "pickStat")} ref={box}
      onKeyDown={(e) => {
        if (e.key !== "Tab" || !box.current) return;
        const f = box.current.querySelectorAll<HTMLElement>("input,button,summary");
        if (!f.length) return;
        if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
        else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
      }}>
      <div className="picker-head">
        <input ref={input} className="input" value={q} dir="auto" onChange={(e) => setQ(e.target.value)}
          placeholder={t(lang, "findStat")} aria-label={t(lang, "findStat")}
          onKeyDown={(e) => {
            if (e.key !== "ArrowDown") return;
            const first = body.current?.querySelector<HTMLElement>("[data-item]");
            if (first) { e.preventDefault(); first.focus(); }
          }} />
        <button type="button" className="icon-btn picker-close" onClick={onClose} aria-label={t(lang, "close")}>
          <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
            <path d="M3.5 3.5l9 9M12.5 3.5l-9 9" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
          </svg>
        </button>
      </div>
      <p className="sr-only" role="status">{found ? (foundN === 1 ? t(lang, "foundOne") : foundN ? t(lang, "foundN", { n: num(foundN, 0, lang) }) : t(lang, "noneShown")) : ""}</p>
      <div className="picker-body" ref={body} onKeyDown={listKeys}>
        {found ? (
          found.length ? found.map(([d, list]) => (
            <div key={d} className="picker-group">
              <h3 className="h3">{t(lang, d)}</h3>
              <ul>{list.map(row)}</ul>
            </div>
          )) : <p className="muted pad">{t(lang, "noneShown")}</p>
        ) : topicList ? (
          <div className="picker-group">
            <button type="button" className="back-btn picker-back" onClick={allTopics}>
              <svg className="chev" width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
                <path d="M10 3.5 5.5 8l4.5 4.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
              {t(lang, "allTopics")}
            </button>
            <h3 className="picker-topic" tabIndex={-1}>{t(lang, topic!)}</h3>
            <ul>{topicList.map(row)}</ul>
          </div>
        ) : (
          <div className="picker-group">
            <h3 className="h3 picker-h">{t(lang, "topics")}</h3>
            <ul>
              {byTopic.map(([d, list]) => (
                <li key={d}>
                  <button type="button" data-item data-topic={d} className={`pick topic${d === currentTopic ? " on" : ""}`}
                    aria-current={d === currentTopic ? "true" : undefined} onClick={() => openTopic(d)}>
                    <span className="pick-name">{t(lang, d)}</span>
                    <span className="cov">{topicCount(list.length, list.filter(hasMap).length, lang)}</span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </div>
  );
}
