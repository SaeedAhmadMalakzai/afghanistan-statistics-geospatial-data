// Latin names inside Dari and Pashto text: which part is marked as English. Run with `npm test`.
import { test } from "node:test";
import assert from "node:assert/strict";

const { latinParts } = await import("../src/latin.ts");

/** The Latin runs only (the odd pieces). */
const runs = (text: string): string[] => latinParts(text).filter((_, i) => i % 2 === 1);

test("the pieces joined again are the text unchanged", () => {
  for (const text of ["شرکای بشردوستانه (3W)", "مساحت ساخته‌شده (WorldCover)", "PM2.5 در هوا.", "بدون لاتین", ""]) {
    assert.equal(latinParts(text).join(""), text);
  }
});

test("a name that opens with a digit is one run, so 3W is not shown as W3", () => {
  assert.deepEqual(runs("شرکای بشردوستانه (3W)"), ["3W"]);
  assert.deepEqual(runs("بشردوستانه شریکان (3W)"), ["3W"]);
  assert.deepEqual(runs("شبکهٔ 2.5G"), ["2.5G"]);
});

test("several Latin words in a row stay one run", () => {
  assert.deepEqual(runs("منبع: OCHA 3W"), ["OCHA 3W"]);
  assert.deepEqual(runs("په OpenStreetMap کې ثبت شوي"), ["OpenStreetMap"]);
  assert.deepEqual(runs("فاز (FEWS NET) و (WorldCover)"), ["FEWS NET", "WorldCover"]);
});

test("a full stop inside a name belongs to it; the sentence's own full stop does not", () => {
  assert.deepEqual(runs("PM2.5 در هوا."), ["PM2.5"]);
  assert.deepEqual(runs("منبع WFP."), ["WFP"]);
});

test("a plain number is not taken for English", () => {
  assert.deepEqual(runs("سال 2024"), []);
  assert.deepEqual(runs("سال 2024 از WFP"), ["WFP"]);
  assert.deepEqual(runs("۱۰٬۰۰۰ نفر"), []);
});
