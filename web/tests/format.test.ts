// Number formats: one format per list, the statistic's decimals in every language, axes and the legend's compact labels.
// Run with `npm test` (Node runs TypeScript directly; no test library).
import { test } from "node:test";
import assert from "node:assert/strict";
import { axisFormat, compactList, listFormat, num, roundDecimal, value } from "../src/format.ts";

const COUNT = { decimals: 0 };
const RATE = { decimals: 2 };

test("a list under ten million is written in full, every figure the same way", () => {
  const values = [706226, 6387702];
  const f = listFormat(values, COUNT, "en");
  assert.deepEqual(values.map(f), ["706,226", "6,387,702"]);
});

test("a list from ten million up takes one scale for every figure, never a mix of full and scaled", () => {
  const values = [44859129, 2681448];
  const f = listFormat(values, COUNT, "en");
  assert.deepEqual(values.map(f), ["44.86M", "2.68M"]);
});

test("a scaled list gets one more decimal when its smallest figure would read as zero", () => {
  const values = [44859129, 2681448, 3000];
  const f = listFormat(values, COUNT, "en");
  assert.deepEqual(values.map(f), ["44.859M", "2.681M", "0.003M"]);
});

test("billions are written B, not G", () => {
  assert.equal(value(1.5e9, COUNT, "en"), "1.50B");
});

test("the statistic's decimals are the minimum and the maximum in every language", () => {
  const values = [12.5, 12.34, 7];
  assert.deepEqual(values.map(listFormat(values, RATE, "en")), ["12.50", "12.34", "7.00"]);
  assert.deepEqual(values.map(listFormat(values, RATE, "prs")), ["۱۲٫۵۰", "۱۲٫۳۴", "۷٫۰۰"]);
  assert.deepEqual(values.map(listFormat(values, RATE, "ps")), ["۱۲٫۵۰", "۱۲٫۳۴", "۷٫۰۰"]);
});

test("Dari and Pashto group digits and write the scale as a word", () => {
  assert.deepEqual([706226, 6387702].map(listFormat([706226, 6387702], COUNT, "prs")), ["۷۰۶٬۲۲۶", "۶٬۳۸۷٬۷۰۲"]);
  assert.equal(value(37190867, COUNT, "prs"), "۳۷٫۱۹ میلیون");
  assert.equal(value(37190867, COUNT, "ps"), "۳۷٫۱۹ میلیونه");
});

test("a figure on its own follows the rule for a list of one, and a missing figure is a dash", () => {
  assert.equal(value(706226, COUNT, "en"), "706,226");
  assert.equal(value(37190867, COUNT, "en"), "37.19M");
  assert.equal(value(null, COUNT, "en"), "–");
  assert.equal(value(Number.NaN, COUNT, "en"), "–");
});

test("the same list and language give the same formatter (formatters are cached)", () => {
  assert.equal(listFormat([1, 2], RATE, "prs"), listFormat([3, 4], RATE, "prs"));
});

test("num keeps trailing zeros in Dari and Pashto as in English", () => {
  assert.equal(num(12.5, 2, "en"), "12.50");
  assert.equal(num(12.5, 2, "prs"), "۱۲٫۵۰");
  assert.equal(num(12.5, 2, "ps"), "۱۲٫۵۰");
});

test("an axis has one format for all its ticks, with a plain zero", () => {
  const ticks = [0, 2e6, 4e6, 6e6];
  assert.deepEqual(ticks.map(axisFormat(ticks, "en")), ["0", "2M", "4M", "6M"]);
  assert.deepEqual(ticks.map(axisFormat(ticks, "prs")), ["۰", "۲ میلیون", "۴ میلیون", "۶ میلیون"]);
});

test("axis ticks take a scale word from a hundred thousand up", () => {
  const ticks = [100000, 150000, 200000];
  assert.deepEqual(ticks.map(axisFormat(ticks, "en")), ["100k", "150k", "200k"]);
  const small = [0, 20000, 40000];
  assert.deepEqual(small.map(axisFormat(small, "en")), ["0", "20,000", "40,000"]);
});

test("axis decimals follow the step between ticks", () => {
  const ticks = [0, 0.5, 1, 1.5];
  assert.deepEqual(ticks.map(axisFormat(ticks, "en")), ["0.0", "0.5", "1.0", "1.5"]);
});

test("compact legend labels share three significant digits and the statistic's decimals below a thousand", () => {
  const values = [181602, 1133168, 6387702];
  assert.deepEqual(values.map(compactList(values, 0, "count", "en")), ["182k", "1.13M", "6.39M"]);
  const rates = [4.5, 12.25, 87];
  assert.deepEqual(rates.map(compactList(rates, 1, "percent", "prs")), ["۴٫۵", "۱۲٫۳", "۸۷٫۰"]);
});

test("a figure rounds the same way in every language, as it is written, not as the binary double holds it", () => {
  // 26.45 is held as 26.4499...; toFixed would give 26.4 while Intl (Dari and Pashto) gives 26.5.
  assert.equal(num(26.45, 1, "en"), "26.5");
  assert.equal(num(26.45, 1, "prs"), "۲۶٫۵");
  assert.equal(num(1.005, 2, "en"), "1.01");
  assert.equal(num(-26.45, 1, "en"), "−26.5");
  assert.equal(value(26.45, { decimals: 1 }, "en"), "26.5");
  assert.equal(value(44855000, COUNT, "en"), "44.86M");
  assert.equal(value(44855000, COUNT, "prs"), "۴۴٫۸۶ میلیون");
});

test("rounding leaves whole numbers, tiny figures and huge ones alone", () => {
  assert.equal(num(6387702, 0, "en"), "6,387,702");
  assert.equal(num(0.0000001, 2, "en"), "0.00");
  assert.equal(num(-0.04, 1, "en"), "0.0");
  assert.equal(num(123456789012345.6, 0, "en"), "123,456,789,012,346");
  assert.equal(roundDecimal(2e21, 2), 2e21);
  assert.equal(roundDecimal(Number.NaN, 1), Number.NaN);
});
