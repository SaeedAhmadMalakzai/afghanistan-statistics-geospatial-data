// A place page's rules: the summary facts, ranks with ties, the second population source, the IPC phase in words and
// the topics. Run with `npm test`.
import { test } from "node:test";
import assert from "node:assert/strict";
import { registerHooks } from "node:module";

// The app's modules import each other without a file extension (Vite's way); Node needs one.
registerHooks({
  resolve(specifier, context, next) {
    const bare = specifier.startsWith(".") && !/\.[cm]?[jt]sx?$/.test(specifier);
    return next(bare ? `${specifier}.ts` : specifier, context);
  },
});
const { SUMMARY_FACTS, AREA, factName, rankWords, rankAmong, otherPopulations, ipcPhase, ipcWords, publishedAt, topicsOf, isSummaryFact,
  levelOnPlace } =
  await import("../src/placeFacts.ts");
const { t } = await import("../src/i18n.ts");

const LATIN = /[A-Za-z]/;
const LANGS = ["en", "prs", "ps"] as const;

test("the summary holds the six facts in order, the area among them", () => {
  assert.deepEqual(SUMMARY_FACTS.map((f) => f.id),
    ["pop.total", AREA, "pop.density", "edu.schools", "health.public_facilities", "food.ipc_phase"]);
  assert.ok(isSummaryFact("edu.schools") && !isSummaryFact("pop.female") && !isSummaryFact(undefined));
});

test("a fact is named by the site's records, and a drafted name stands in only where they have none", () => {
  const ind = { name_en: "Schools (government and private)", name_prs: "مکاتب (دولتی و خصوصی)", name_ps: null };
  assert.equal(factName(ind, "fact_schools", "en"), ind.name_en);
  assert.equal(factName(ind, "fact_schools", "prs"), ind.name_prs);
  const ps = factName(ind, "fact_schools", "ps");
  assert.ok(ps.length > 0 && !LATIN.test(ps), ps);
  for (const lang of LANGS) for (const f of SUMMARY_FACTS) {
    const s = factName(null, f.key, lang);
    assert.ok(s && s !== f.key, `${lang} ${f.key}`);
    if (lang !== "en") assert.ok(!LATIN.test(s), `${lang} ${f.key}: ${s}`);
  }
});

test("a rank says when other places share it", () => {
  assert.equal(rankWords("en", 5, 34, 0), "5th of 34");
  assert.equal(rankWords("en", 5, 34, null), "5th of 34");
  assert.equal(rankWords("en", 1, 457, 91), "joint 1st of 457, with 91 others");
  assert.equal(rankWords("en", 2, 34, 1), "joint 2nd of 34, with 1 other");
  for (const lang of ["prs", "ps"] as const) {
    const s = rankWords(lang, 1, 457, 91);
    assert.ok(s.includes("۹۱") && s.includes("۴۵۷") && !LATIN.test(s), `${lang}: ${s}`);
  }
});

test("ranks from the map's values follow competition ranking and count the ties", () => {
  const all = [9, 7, 7, 7, 3, 0];
  assert.deepEqual(rankAmong(9, all), { rank: 1, of: 6, tied: 0 });
  assert.deepEqual(rankAmong(7, all), { rank: 2, of: 6, tied: 2 });
  assert.deepEqual(rankAmong(3, all), { rank: 5, of: 6, tied: 0 });
});

test("a second population source shows only when it differs by more than 5 %, and nothing is averaged", () => {
  const main = { value: 1_608_253, dataset_id: "gsia.pop1405" };
  const rows = [main, { value: 2_925_138, dataset_id: "codps.pop2027" }, { value: 1_650_000, dataset_id: "worldpop.pop" }];
  assert.deepEqual(otherPopulations(main, rows).map((r) => r.value), [2_925_138]);
  assert.deepEqual(otherPopulations(main, [main]), []);
  // 5 % of the smaller figure, whichever source has it
  assert.equal(otherPopulations({ value: 100, dataset_id: "a" }, [{ value: 106, dataset_id: "b" }]).length, 1);
  assert.equal(otherPopulations({ value: 106, dataset_id: "a" }, [{ value: 101, dataset_id: "b" }]).length, 0);
});

test("the food insecurity phase is the phase the map draws, written with the mean it comes from", () => {
  assert.equal(ipcPhase(2.07), 2);
  assert.equal(ipcPhase(2.5), 3);
  assert.equal(ipcPhase(0.2), 1);
  assert.equal(ipcWords(2.07, "en"), "Phase 2, Stressed (area-weighted 2.07)");
  assert.equal(ipcWords(3, "en"), "Phase 3, Crisis (area-weighted 3.00)");
  for (const lang of ["prs", "ps"] as const) {
    const s = ipcWords(2.07, lang);
    assert.ok(s.includes("۲٫۰۷") && s.includes(t(lang, "ipc2")) && !LATIN.test(s), `${lang}: ${s}`);
  }
});

test("a statistic counts as published at a level only where a source covers a place there", () => {
  const ind = { coverage: { "1": [{ units: 34 }], "2": [{ units: 0 }] } };
  assert.equal(publishedAt(ind, 1), true);
  assert.equal(publishedAt(ind, 2), false);
  assert.equal(publishedAt({ coverage: {} }, 1), false);
});

test("topics come in the site's order, with record-only topics kept and unknown ones last", () => {
  const stats = [{ domain: "land" }, { domain: "population" }, { domain: "zzz" }, { domain: "population" }];
  const got = topicsOf(stats, ["population", "hazards", "organizations", "land"], ["hazards"]);
  assert.deepEqual(got.map((g) => [g.domain, g.stats.length]), [["population", 2], ["hazards", 0], ["land", 1], ["zzz", 1]]);
});

test("a statistic chosen on a district's page goes on the map by district wherever districts have it", () => {
  const both = { coverage: { "1": [{ units: 34 }], "2": [{ units: 401 }] } };
  const provinces = { coverage: { "1": [{ units: 34 }], "2": [{ units: 0 }] } };
  // Spin Boldak (a district) with population density: the map moves to districts, so it shades the district itself.
  assert.equal(levelOnPlace("AF2711", both), 2);
  // A statistic published for provinces only leaves the level to the map (it stays on provinces).
  assert.equal(levelOnPlace("AF2711", provinces), null);
  // A province's page, no place, or a statistic not yet known: the level is not touched.
  assert.equal(levelOnPlace("AF27", both), null);
  assert.equal(levelOnPlace(null, both), null);
  assert.equal(levelOnPlace("AF2711", undefined), null);
});
