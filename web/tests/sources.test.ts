// The words for sources and datasets: every value the database allows has words in all three languages, so no raw key
// ("no_change", "reachable_no_data") reaches the Data sources page. Run with `npm test`.
import { test } from "node:test";
import assert from "node:assert/strict";
import { registerHooks } from "node:module";

// The app's modules import each other without a file extension (Vite's way); Node needs one, so this file adds ".ts" to
// a relative import that has none. Registered before the module under test is loaded, hence the dynamic import.
registerHooks({
  resolve(specifier, context, next) {
    const bare = specifier.startsWith(".") && !/\.[cm]?[jt]sx?$/.test(specifier);
    return next(bare ? `${specifier}.ts` : specifier, context);
  },
});
const {
  ACCESS_METHODS, CHECK_STATUSES, ESTIMATE_TYPES, REVIEW_KINDS, RUN_STATUSES, VERSION_STATUSES,
  accessText, chipPeriod, estimateWord, reviewKind, statusText, tierWord,
} = await import("../src/sourceWords.ts");

const LANGS = ["en", "prs", "ps"] as const;
const RAW = /[a-z]+_[a-z]+/;           // a stored key such as "pending_review" left on the page
const LATIN = /[A-Za-z]/;

function assertWords(s: string, lang: (typeof LANGS)[number], what: string) {
  assert.ok(s.trim().length > 0, `${what} is empty in ${lang}`);
  assert.ok(!RAW.test(s), `${what} shows a raw key in ${lang}: ${s}`);
  // "API" and "PDF" are the Latin words the Dari and Pashto sentences keep.
  if (lang !== "en") assert.ok(!LATIN.test(s.replace(/\b(API|PDF)\b/g, "")), `${what} is not translated in ${lang}: ${s}`);
}

test("every dataset state has a sentence in every language", () => {
  for (const lang of LANGS) {
    for (const version of [...VERSION_STATUSES, null]) {
      for (const run of [...RUN_STATUSES, null]) assertWords(statusText(version, run, lang), lang, `status ${version}/${run}`);
    }
  }
});

test("a failed update over a published version says the last good figures are shown", () => {
  const s = statusText("published", "failed", "en");
  assert.notEqual(s, statusText("published", null, "en"));
  assert.notEqual(s, statusText("fetched", "failed", "en"));
  assert.equal(statusText("published", "succeeded", "en"), statusText("published", null, "en"));
});

test("every access method and check result has words in every language", () => {
  for (const lang of LANGS) {
    for (const method of ACCESS_METHODS) {
      for (const checked of [...CHECK_STATUSES, null]) assertWords(accessText(method, checked, lang), lang, `access ${method}/${checked}`);
    }
  }
});

test("every review kind and estimate type has words in every language", () => {
  for (const lang of LANGS) {
    for (const kind of REVIEW_KINDS) assertWords(reviewKind(kind, lang), lang, `review ${kind}`);
    for (const type of ESTIMATE_TYPES) assertWords(estimateWord(type, lang), lang, `estimate ${type}`);
  }
});

test("a value without words falls back to its text with spaces, never the raw key", () => {
  assert.equal(reviewKind("new_kind_of_item", "en"), "new kind of item");
  assert.equal(estimateWord("", "en"), "–");
});

test("tiers have full and short words, and tier 2 is international agencies", () => {
  assert.equal(tierWord(1, "en"), "Government statistics");
  assert.equal(tierWord(2, "en"), "International agencies");
  assert.equal(tierWord(3, "en"), "Research and modelled data");
  assert.equal(tierWord(4, "en"), "Open and volunteer data");
  assert.deepEqual([1, 2, 3, 4].map((n) => tierWord(n, "en", true)), ["Government", "International", "Research", "Volunteer"]);
  for (const lang of LANGS) for (const n of [1, 2, 3, 4]) {
    assertWords(tierWord(n, lang), lang, `tier ${n}`);
    assertWords(tierWord(n, lang, true), lang, `short tier ${n}`);
  }
  assert.equal(tierWord(null, "en"), "");
});

test("a chip writes the period once: not again after a survey name that ends with it", () => {
  assert.equal(chipPeriod("DHS 2015", "2015"), null);
  assert.equal(chipPeriod("DHS 2015", "2015-16"), "2015-16");
  assert.equal(chipPeriod("GSIA", "2025-26"), "2025-26");
  assert.equal(chipPeriod("GSIA", ""), null);
  assert.equal(chipPeriod("GSIA", null), null);
});
