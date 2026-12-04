// The statistic view's pure logic: the picker's matching, the legend's labels and their number format.
// Run with `npm test` (Node runs TypeScript directly; no test library).
import { test } from "node:test";
import assert from "node:assert/strict";
import { findStats, foldText, nameOrder } from "../src/statFind.ts";
import { fitLabels } from "../src/ui/labelFit.ts";
import { compactList } from "../src/format.ts";

const ind = (indicator_id: string, domain: string, name_en: string, name_prs: string | null = null, name_ps: string | null = null) =>
  ({ indicator_id, domain, name_en, name_prs, name_ps });
const TOPICS: Record<string, { en: string; here: string }> = {
  population: { en: "Population", here: "نفوس" }, health: { en: "Health", here: "صحت" }, education: { en: "Education", here: "معارف" },
};
const topic = (d: string) => TOPICS[d] ?? { en: d, here: d };
const LIST = [
  ind("pop.total", "population", "Population", "نفوس", "نفوس"),
  ind("health.facilities_per_100k", "health", "Public health facilities per 100,000 people"),
  ind("edu.students_female_share", "education", "Girls' share of school students", "سهم دختران از شاگردان"),
  ind("health.doctors", "health", "Doctors", "داکتران", "ډاکټران"),
];
const ids = (q: string, lang: "en" | "prs" | "ps" = "en") => findStats(LIST, q, lang, topic).map((i) => i.indicator_id);

test("foldText folds Arabic and Persian letter forms and drops the zero-width non-joiner", () => {
  assert.equal(foldText("كابل"), foldText("کابل"));
  assert.equal(foldText("علي"), foldText("علی"));
  assert.equal(foldText("ګرد"), foldText("گرد"));
  assert.equal(foldText("می‌شود"), "میشود");
  assert.equal(foldText("Population"), "population");
});

test("findStats with no text returns nothing to filter by: every statistic", () => {
  assert.equal(findStats(LIST, "  ", "en", topic).length, LIST.length);
});

test("findStats needs every word, in any order", () => {
  assert.deepEqual(ids("school girls"), ["edu.students_female_share"]);
  assert.deepEqual(ids("girls hospital"), []);
});

test("findStats matches the English name from a Dari page, and the name in the page's language", () => {
  assert.deepEqual(ids("doctors", "prs"), ["health.doctors"]);
  assert.deepEqual(ids("داکتران", "prs"), ["health.doctors"]);
  assert.deepEqual(ids("ډاکټران", "ps"), ["health.doctors"]);
});

test("findStats matches the id and the translated topic name", () => {
  assert.deepEqual(ids("per_100k"), ["health.facilities_per_100k"]);
  assert.deepEqual(ids("صحت", "prs").sort(), ["health.doctors", "health.facilities_per_100k"]);
  assert.deepEqual(ids("health").sort(), ["health.doctors", "health.facilities_per_100k"]);
});

test("findStats treats ي and ی, ك and ک as one letter", () => {
  assert.deepEqual(ids("داكتران", "prs"), ["health.doctors"]);
});

test("fitLabels keeps both ends and drops a middle label that would touch its neighbour", () => {
  // Four labels 30 px wide on a 100 px bar: the ends sit at 0 (start-aligned) and 100 (end-aligned).
  const kept = fitLabels([{ x: 0, width: 30 }, { x: 33, width: 30 }, { x: 66, width: 30 }, { x: 100, width: 30 }], 4);
  assert.deepEqual(kept, [0, 3]);
});

test("fitLabels keeps every label when there is room", () => {
  const kept = fitLabels([{ x: 0, width: 20 }, { x: 100, width: 20 }, { x: 200, width: 20 }, { x: 300, width: 20 }], 4);
  assert.deepEqual(kept, [0, 1, 2, 3]);
});

test("fitLabels gives way to the last label rather than overlap it", () => {
  // The third label fits after the second but would touch the end label, so it goes.
  const kept = fitLabels([{ x: 0, width: 20 }, { x: 60, width: 20 }, { x: 85, width: 20 }, { x: 110, width: 20 }], 4);
  assert.deepEqual(kept, [0, 1, 3]);
});

test("compactList writes small lists in full with the statistic's own decimals", () => {
  const f = compactList([4.5, 12.25, 87], 1, "percent", "en");
  assert.deepEqual([4.5, 12.25, 87].map(f), ["4.5", "12.3", "87.0"]);
});

test("compactList gives every large label three significant digits", () => {
  const f = compactList([181602, 1133168, 6387702], 0, "count", "en");
  assert.deepEqual([181602, 1133168, 6387702].map(f), ["182k", "1.13M", "6.39M"]);
});

test("compactList keeps whole counts whole below a thousand", () => {
  const f = compactList([25, 1196, 5532865], 0, "count", "en");
  assert.deepEqual([25, 1196, 5532865].map(f), ["25", "1.20k", "5.53M"]);
});

test("compactList writes thousands and millions as words in Dari and Pashto", () => {
  const prs = compactList([181602, 6387702], 0, "count", "prs");
  assert.equal(prs(181602), "۱۸۲ هزار");
  assert.equal(prs(6387702), "۶٫۳۹ میلیون");
  const ps = compactList([181602, 6387702], 0, "count", "ps");
  assert.equal(ps(181602), "۱۸۲ زره");
  assert.equal(ps(6387702), "۶٫۳۹ میلیونه");
});

test("compactList shows the same decimals for every label in Dari", () => {
  const f = compactList([12.5, 12.34], 2, "percent", "prs");
  assert.equal(f(12.5), "۱۲٫۵۰");
  assert.equal(f(12.34), "۱۲٫۳۴");
});

// A collator that puts Latin letters first, as a browser without Pashto collation does.
const LATIN_FIRST = new Intl.Collator("en");
const NAMES = ["Doctors", "نفوس", "Area of wheat", "ډاکټران"];

test("nameOrder puts the names still in English after the Pashto ones, even where the collator puts Latin first", () => {
  const sorted = [...NAMES].sort(nameOrder("ps", LATIN_FIRST));
  assert.deepEqual(sorted.slice(2), ["Area of wheat", "Doctors"]);
  assert.deepEqual(new Set(sorted.slice(0, 2)), new Set(["نفوس", "ډاکټران"]));
});

test("nameOrder gives Dari and Pashto the same grouping", () => {
  const ps = [...NAMES].sort(nameOrder("ps", LATIN_FIRST)).map((n) => /[a-z]/i.test(n));
  const prs = [...NAMES].sort(nameOrder("prs", new Intl.Collator("fa-AF"))).map((n) => /[a-z]/i.test(n));
  assert.deepEqual(ps, prs);
});

test("nameOrder on an English page is the collator's own order", () => {
  assert.deepEqual(["Doctors", "Area of wheat"].sort(nameOrder("en", LATIN_FIRST)), ["Area of wheat", "Doctors"]);
});
