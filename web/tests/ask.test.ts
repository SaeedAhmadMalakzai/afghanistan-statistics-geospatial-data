// The one box for search and questions: when a text is a question, when it is a name, and the order of the result groups.
// Run with `npm test`.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";

// The app's modules import each other without a file extension (Vite's way); Node needs one.
registerHooks({
  resolve(specifier, context, next) {
    const bare = specifier.startsWith(".") && !/\.[cm]?[jt]sx?$/.test(specifier);
    return next(bare ? `${specifier}.ts` : specifier, context);
  },
});
const { hasQuestionSignal, wordCount, isName, shouldAsk, groupOrder, askKey, searchable, SEARCH_MAX, ASK_MAX } =
  await import("../src/askRules.ts");

type Res = Parameters<typeof isName>[0];
const res = (place: number | null, facility: number | null = null): Res => ({
  q: "", script: "latin", indicators: [], organizations: [],
  places: place === null ? [] : [{ entity_id: "AF32", level: 1, name_en: "Herat", parent_id: "AF", parent_en: "", parent_prs: "", score: place, matched: "" }],
  features: facility === null ? [] : [{ feature_id: "f1", layer: "health", subtype: "hospital", name: "x", name_local: null, lon: 0, lat: 0, adm1_id: null, score: facility }],
} as Res);

test("a question mark or a question word in any of the three languages makes the text a question", () => {
  for (const q of ["herat?", "هرات؟", "Which province", "how many schools", "WHAT is", "compare", "most doctors", "least",
    "highest", "lowest", "کدام ولایت", "چند مکتب", "مقایسه", "بیشترین", "کمترین", "کوم ولایت", "څومره", "پرتله",
    "تر ټولو لوی", "ډېر ډاکټران", "ډیر ډاکټران"]) {
    assert.ok(hasQuestionSignal(q), q);
  }
});

test("a question word counts only as a whole word", () => {
  for (const q of ["Herat", "Whichford", "Mostafa", "Kabul", "کندهار", "ټولو", "ترکمن", "ډېرسر"]) assert.ok(!hasQuestionSignal(q), q);
});

test("words are counted across spaces and the zero-width non-joiner stays inside a word", () => {
  assert.equal(wordCount("  Population   of Herat "), 3);
  assert.equal(wordCount("ولسوالی‌ها"), 1);
  assert.equal(wordCount(""), 0);
});

test("a place scored 0.9 or more, or a facility scored 0.6 or more, is a name", () => {
  assert.ok(isName(res(0.9)));
  assert.ok(isName(res(1.2)));
  assert.ok(isName(res(0.3, 0.6)));
  assert.ok(!isName(res(0.89, 0.59)));
  assert.ok(!isName(res(null)));
  assert.ok(!isName(null));
});

test("two words that are not a name are asked; one word, or a name, is only searched", () => {
  assert.ok(shouldAsk("Population of Herat", res(0.4)));
  assert.ok(!shouldAsk("Mazar i Sharif", res(1.2)));
  assert.ok(!shouldAsk("Herat", res(1.2)));
  assert.ok(!shouldAsk("population", null));
  // A name with a question signal is still a question.
  assert.ok(shouldAsk("Herat?", res(1.2)));
  // Before search has answered, two words are a question.
  assert.ok(shouldAsk("نفوس هرات", null));
});

test("a question longer than search takes is still asked, up to the box's limit", () => {
  const long = "Which province has the most hospital beds per 10,000 people compared with the national average figure?";
  assert.ok(long.length > SEARCH_MAX && long.length <= ASK_MAX);
  assert.ok(!searchable(long) && searchable("Herat") && !searchable(""));
  assert.ok(shouldAsk(long, null));
  assert.ok(!shouldAsk("x".repeat(ASK_MAX + 1) + "?", null));
  assert.ok(!shouldAsk("?", null), "too short for the server, which needs two characters");
});

test("places come first, unless the best place is a weak match; then statistics lead", () => {
  assert.deepEqual(groupOrder(res(0.9)), ["place", "indicator", "feature", "geology", "org"]);
  assert.deepEqual(groupOrder(res(0.49)), ["indicator", "place", "feature", "geology", "org"]);
  assert.deepEqual(groupOrder(res(null)), ["indicator", "place", "feature", "geology", "org"]);
});

test("an answer is kept by language and the text as typed, without its outer spaces", () => {
  assert.equal(askKey("en", " Population of Herat "), askKey("en", "Population of Herat"));
  assert.notEqual(askKey("en", "Population of Herat"), askKey("prs", "Population of Herat"));
});

test("every example question is a question by these rules, three in each language", () => {
  const examples = JSON.parse(readFileSync(new URL("../src/examples.json", import.meta.url), "utf8")) as Record<string, string[]>;
  assert.deepEqual(Object.keys(examples).sort(), ["en", "prs", "ps"]);
  for (const [lang, qs] of Object.entries(examples)) {
    assert.equal(qs.length, 3, lang);
    for (const q of qs) assert.ok(shouldAsk(q, null) && q.length <= ASK_MAX, q);
  }
});
