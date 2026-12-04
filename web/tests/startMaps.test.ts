// The front door's start links: each reads as the statistic it opens, by the name the site's records give it.
// Run with `npm test`.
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
const { START_MAPS, startName } = await import("../src/startMaps.ts");

const LATIN = /[A-Za-z]/;
const named = { name_en: "Girls' share of students, government schools", name_prs: "سهم دختران از شاگردان مکاتب دولتی", name_ps: "په دولتي ښوونځیو کې د نجونو برخه" };
const englishOnly = { name_en: "Earthquakes M4+ since 1990", name_prs: null, name_ps: null };

test("a start link shows the statistic's own name in each language", () => {
  assert.equal(startName(named, "start_girls", "en"), named.name_en);
  assert.equal(startName(named, "start_girls", "prs"), named.name_prs);
  assert.equal(startName(named, "start_girls", "ps"), named.name_ps);
});

test("with no Dari or Pashto name, the drafted label in that language stands in, not the English name", () => {
  assert.equal(startName(englishOnly, "start_quakes", "en"), "Earthquakes M4+ since 1990");
  for (const lang of ["prs", "ps"] as const) {
    const s = startName(englishOnly, "start_quakes", lang);
    assert.ok(s.length > 0 && !LATIN.test(s), `${lang}: ${s}`);
    // The statistic holds earthquakes of magnitude 4 or more; the label says so.
    assert.ok(s.includes("۴"), `${lang} label leaves out the magnitude: ${s}`);
  }
});

test("every start map has a drafted label in all three languages", () => {
  for (const m of START_MAPS) {
    for (const lang of ["en", "prs", "ps"] as const) {
      const s = startName({ name_en: "" }, m.key, lang);
      assert.ok(s.length > 0 && s !== m.key, `${m.id} has no label in ${lang}`);
      if (lang !== "en") assert.ok(!LATIN.test(s), `${m.id} label is not translated in ${lang}: ${s}`);
    }
  }
});
