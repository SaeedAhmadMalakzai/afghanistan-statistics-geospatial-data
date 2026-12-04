import { useCallback, useEffect, useId, useRef, useState, type KeyboardEvent as KeyEvent } from "react";
import { api, ApiError, askOnce, type AskAnswer, type Lang, type SearchResult } from "../api";
import { ASK_AFTER_MS, ASK_MAX, ASK_MIN, askKey, groupOrder, searchable, SEARCH_AFTER_MS, shouldAsk, type Group } from "../askRules";
import EXAMPLES from "../examples.json";
import { nameOf, t } from "../i18n";
import { useDebounced } from "../lib";
import { AnswerBody } from "./Answer";

type Feature = SearchResult["features"][number];
type Kind = Group | "map" | "example";
type Option = { key: string; kind: Kind; title: string; sub?: string; run: () => void };
/** An answer, or the message that took its place, for one language and text (askKey). */
type Asked = { key: string; answer?: AskAnswer; error?: string };
const GEOLOGY = new Set(["mineral", "terrain", "landform", "waterbody"]);
const EXAMPLE_QUESTIONS: Record<Lang, string[]> = EXAMPLES;

/** The second line of a mapped result: what it is, in the reader's language where the page has the words. */
function featureSub(f: Feature, lang: Lang): string {
  if (f.layer === "mineral") return `${t(lang, `mg_${f.subtype}`)}, ${t(lang, `mc_${f.cls || "not_stated"}`)}${f.com ? `, ${f.com}` : ""}`;
  if (f.layer === "terrain") return t(lang, "pass");
  if (f.layer === "landform" || f.layer === "waterbody") {
    const kind = t(lang, `${f.layer === "landform" ? "lf" : "wb"}_${f.subtype}`);
    return f.name_local && f.name ? `${kind}, ${f.name_local}` : kind;
  }
  return `${f.subtype.replace(/_/g, " ")}${f.name_local && f.name ? `, ${f.name_local}` : ""}`;
}

type Props = {
  lang: Lang; onPlace: (id: string) => void; onFeature: (f: Feature) => void; onIndicator: (id: string) => void;
  /** "Show on the map" under an answer: the question as typed and its answer, whose action App applies. */
  onAnswer: (q: string, a: AskAnswer) => void;
  /** The phone top bar's narrow box: a shorter placeholder that fits, used as the name too so the two match. */
  short?: boolean;
};

/** One box for search and questions. It searches as the reader types; a text that reads as a question (askRules.ts) is
 *  also asked, once search has answered and the reader has paused, or at once on Enter. The answer stands above the
 *  results in a live region, and "Show on the map" is the first option: nothing on the map changes until it is chosen. */
export function Search({ lang, onPlace, onFeature, onIndicator, onAnswer, short = false }: Props) {
  const [q, setQ] = useState("");
  const [found, setFound] = useState<{ q: string; res: SearchResult | null } | null>(null);
  const [open, setOpen] = useState(false);
  const [activeKey, setActiveKey] = useState<string | null>(null);   // an option the reader moved to with the arrow keys
  const [asked, setAsked] = useState<Asked | null>(null);
  const [asking, setAsking] = useState<string | null>(null);         // the key of the question in flight
  const text = q.trim();
  const dq = useDebounced(text, SEARCH_AFTER_MS);
  const wanted = useRef("");   // the question last asked: a reply to any earlier one arrives late and is dropped
  const wrap = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const listId = useId();
  const label = t(lang, short ? "searchShort" : "search");

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (e.key === "/" && tag !== "INPUT" && tag !== "TEXTAREA" && tag !== "SELECT") { e.preventDefault(); input.current?.focus(); }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  // A press outside closes the list. (Leaving by keyboard is handled on blur; a press on the answer's text, which takes no
  // focus, must not close it.)
  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e: PointerEvent) => { if (!wrap.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("pointerdown", onDown);
    return () => document.removeEventListener("pointerdown", onDown);
  }, [open]);

  useEffect(() => {
    if (!searchable(dq)) { setFound(null); return undefined; }
    let live = true;
    api.search(dq).then((r) => { if (live) setFound({ q: dq, res: r }); })
      .catch(() => { if (live) setFound({ q: dq, res: null }); });
    return () => { live = false; };
  }, [dq]);

  const key = askKey(lang, text);
  const ask = useCallback((s: string) => {
    const k = askKey(lang, s);
    wanted.current = k;
    setAsking(k);
    askOnce(s, lang)
      .then((a) => { if (wanted.current === k) setAsked({ key: k, answer: a }); })
      .catch((e: unknown) => {
        if (wanted.current !== k) return;
        setAsked({ key: k, error: t(lang, e instanceof ApiError && e.status === 429 ? "askTooMany" : "askFailed") });
      })
      .finally(() => setAsking((cur) => (cur === k ? null : cur)));
  }, [lang]);

  // Search has answered for this very text (or the text is too long to search and the pause has passed).
  const settled = searchable(text) ? found?.q === text : dq === text;
  const resNow = found && found.q === text ? found.res : null;
  const askNow = settled && shouldAsk(text, resNow);
  const done = asked?.key === key;
  useEffect(() => {
    if (!askNow || done) return undefined;
    const id = setTimeout(() => ask(text), ASK_AFTER_MS);
    return () => clearTimeout(id);
    // `text` belongs to `key`; listing both would only restart the wait for the same question.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [askNow, done, key, ask]);

  const shown = done ? asked : null;
  const thinking = asking === key && !shown;
  const res = found && text ? found.res : null;   // what search last found: kept on screen while the next search runs
  const failed = !!found && found.q === text && !found.res;

  const pick = () => { setOpen(false); setQ(""); setActiveKey(null); input.current?.blur(); };
  const opts: Option[] = [];
  if (!text) {
    for (const ex of EXAMPLE_QUESTIONS[lang]) {
      opts.push({ key: `x${ex}`, kind: "example", title: ex, run: () => { setQ(ex); setActiveKey(null); ask(ex); } });
    }
  } else {
    const a = shown?.answer;
    if (a?.action) {
      opts.push({ key: "map", kind: "map", title: t(lang, "showOnMap"), run: () => { setOpen(false); onAnswer(text, a); } });
    }
    if (res) {
      const byKind: Record<Group, Option[]> = {
        place: res.places.map((p) => ({ key: `p${p.entity_id}`, kind: "place" as const, title: nameOf(p, lang),
          sub: `${p.level === 1 ? t(lang, "provinceOf") : t(lang, "district")}${p.level === 2 ? `, ${lang === "en" ? p.parent_en : p.parent_prs || p.parent_en}` : ""}${p.matched && p.matched !== p.name_en && p.matched !== p.name_prs ? `, “${p.matched}”` : ""}`,
          run: () => { onPlace(p.entity_id); pick(); } })),
        indicator: res.indicators.map((i) => ({ key: `i${i.indicator_id}`, kind: "indicator" as const, title: nameOf(i, lang), sub: t(lang, i.domain),
          run: () => { onIndicator(i.indicator_id); pick(); } })),
        feature: [], geology: [],
        org: res.organizations.map((o) => ({ key: `o${o.org_id}`, kind: "org" as const, title: o.acronym ? `${o.name} (${o.acronym})` : o.name,
          sub: `${t(lang, "organisations")}${o.org_type ? `, ${o.org_type}` : ""}`, run: () => { onIndicator("org.partners"); pick(); } })),
      };
      for (const f of res.features) {
        const geology = GEOLOGY.has(f.layer);
        byKind[geology ? "geology" : "feature"].push({ key: `f${f.feature_id}`, kind: geology ? "geology" : "feature",
          title: f.name || f.name_local || f.subtype, sub: featureSub(f, lang), run: () => { onFeature(f); pick(); } });
      }
      // In the order the groups are shown, so the arrow keys move down the list as it is seen.
      for (const g of groupOrder(res)) opts.push(...byKind[g]);
    }
  }
  const GROUP_NAME: Record<Kind, string> = { place: t(lang, "places"), indicator: t(lang, "indicators"), feature: t(lang, "facilities"),
    geology: t(lang, "geology"), org: t(lang, "organisations"), example: t(lang, "examples"), map: "" };
  const groups = [...new Set(opts.map((o) => o.kind))];

  // Enter takes the option the reader moved to; with none, "Show on the map" once an answer has come, or the first result
  // of a search that is not a question.
  const explicit = activeKey === null ? -1 : opts.findIndex((o) => o.key === activeKey);
  const fallback = opts[0]?.kind === "map" || (text && !shouldAsk(text, resNow ?? res) && opts[0]?.kind !== "example") ? 0 : -1;
  const active = explicit >= 0 ? explicit : fallback;
  const popShown = open && (!!text || opts.length > 0);
  const listShown = popShown && opts.length > 0;

  const onKeyDown = (e: KeyEvent<HTMLInputElement>) => {
    const move = (to: number) => { e.preventDefault(); setOpen(true); if (opts[to]) setActiveKey(opts[to].key); };
    if (e.key === "ArrowDown") move(Math.min(opts.length - 1, active + 1));
    else if (e.key === "ArrowUp") move(Math.max(0, active - 1));
    else if (e.key === "Home" && listShown && explicit >= 0) move(0);
    else if (e.key === "End" && listShown && explicit >= 0) move(opts.length - 1);
    else if (e.key === "Enter") {
      const o = popShown ? opts[active] : undefined;
      if (o) { e.preventDefault(); o.run(); return; }
      // Enter asks at once; after a failure (the service busy, the network down) it asks again.
      if (text.length >= ASK_MIN) { e.preventDefault(); setOpen(true); if (!shown?.answer && asking !== key) ask(text); }
    }
  };

  return (
    <div className="search" role="search" ref={wrap}
      onBlur={(e) => { const to = e.relatedTarget as Node | null; if (to && !wrap.current?.contains(to)) setOpen(false); }}
      onKeyDown={(e) => {
        // Escape closes the list first; with the list closed it steps the panel back (App.tsx).
        if (e.key !== "Escape" || !popShown) return;
        e.preventDefault();
        // Focus leaves a citation for the box before the list closes (focusing the box opens it; the last word wins).
        if (document.activeElement !== input.current) input.current?.focus();
        setOpen(false);
        setActiveKey(null);
      }}>
      <input ref={input} className="input search-input" type="search" value={q} placeholder={label} aria-label={label}
        maxLength={ASK_MAX} role="combobox" aria-expanded={listShown} aria-controls={listId} aria-autocomplete="list"
        aria-activedescendant={listShown && active >= 0 ? `${listId}-${active}` : undefined} dir="auto"
        onChange={(e) => { setQ(e.target.value); setOpen(true); setActiveKey(null); }} onFocus={() => setOpen(true)} onClick={() => setOpen(true)}
        onKeyDown={onKeyDown} />
      <kbd className="kbd" aria-hidden="true">/</kbd>
      {popShown && (
        <div className="search-pop">
          {/* The answer, above the results and outside them, read out when it arrives. */}
          {text && (
            <div className="sp-answer" aria-live="polite">
              {thinking && <p className="muted sp-note">{t(lang, "thinking")}</p>}
              {shown?.error && <p className="error sp-note">{shown.error}</p>}
              {shown?.answer && <AnswerBody lang={lang} a={shown.answer} />}
              {failed && !shown?.answer && <p className="error sp-note">{t(lang, "searchFailed")}</p>}
            </div>
          )}
          {!res && !failed && !thinking && !shown && searchable(text) && <p className="muted sp-note">{t(lang, "thinking")}</p>}
          {res && opts.length === 0 && !shown && !thinking && <p className="muted sp-note">{t(lang, "nothingFound")}</p>}
          <ul id={listId} role="listbox" aria-label={t(lang, text ? "searchResults" : "examples")} hidden={!listShown}>
            {groups.map((kind) => (
              <li key={kind} role="presentation" className={kind === "map" ? "sp-map-row" : undefined}>
                {GROUP_NAME[kind] && <span className="sp-group" aria-hidden="true">{GROUP_NAME[kind]}</span>}
                <ul role="presentation">
                  {opts.map((o, i) => (o.kind !== kind ? null : (
                    <li key={o.key} id={`${listId}-${i}`} role="option" aria-selected={i === active}
                      className={`sp-opt${o.kind === "map" ? " sp-map" : ""}${i === active ? " on" : ""}`}
                      onMouseDown={(e) => { e.preventDefault(); o.run(); }} onMouseEnter={() => setActiveKey(o.key)}>
                      <span className="sp-title" dir="auto">{o.title}</span>
                      {o.sub && <span className="sp-sub" dir="auto">{o.sub}</span>}
                    </li>
                  )))}
                </ul>
              </li>
            ))}
          </ul>
          {!text && <p className="muted small sp-hint">{t(lang, "askHint")}</p>}
        </div>
      )}
    </div>
  );
}
