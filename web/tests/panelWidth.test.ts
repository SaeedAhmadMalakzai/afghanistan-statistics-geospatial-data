// The split between the data panel and the map: the default share, the reader's own width, and the limits that keep
// both in sight. Run with `npm test`.
import { test } from "node:test";
import assert from "node:assert/strict";

const { PANEL_MIN, MAP_MIN, PANEL_STEP, panelMax, panelDefault, clampPanel, widthFromPointer, readStored, stepPanel } =
  await import("../src/panelWidth.ts");

test("by default the panel takes just under half the window, up to 800 px", () => {
  assert.equal(panelDefault(1440), 691);
  assert.equal(panelDefault(1366), 656);
  assert.equal(panelDefault(1280), 614);
  assert.equal(panelDefault(1920), 800);
  assert.equal(panelDefault(2560), 800);
});

test("a narrow window never squeezes the panel under its smallest width", () => {
  assert.equal(panelDefault(800), 384);
  assert.equal(panelDefault(761), PANEL_MIN);
  assert.equal(panelMax(761), PANEL_MIN);
  assert.equal(clampPanel(900, 761), PANEL_MIN);
});

test("the map always keeps its minimum width while the window has room for both", () => {
  for (const vw of [1024, 1280, 1366, 1440, 1920]) {
    assert.equal(panelMax(vw), vw - MAP_MIN);
    assert.ok(vw - clampPanel(5000, vw) >= MAP_MIN, `map squeezed at ${vw}`);
    assert.ok(vw - panelDefault(vw) >= MAP_MIN, `default squeezes the map at ${vw}`);
  }
});

test("a dragged width is held between the two limits and rounded to whole pixels", () => {
  assert.equal(clampPanel(100, 1440), PANEL_MIN);
  assert.equal(clampPanel(700.4, 1440), 700);
  assert.equal(clampPanel(5000, 1440), 1440 - MAP_MIN);
});

test("the panel is at the inline start: the pointer's distance from the left, or from the right in Dari and Pashto", () => {
  assert.equal(widthFromPointer(600, 1440, false), 600);
  assert.equal(widthFromPointer(600, 1440, true), 840);
});

test("only a sane stored width is used; anything else falls back to the default split", () => {
  assert.equal(readStored("640"), 640);
  assert.equal(readStored("640.6"), 641);
  assert.equal(readStored(null), null);
  assert.equal(readStored(""), null);
  assert.equal(readStored("wide"), null);
  assert.equal(readStored("-40"), null);
  assert.equal(readStored("NaN"), null);
  assert.equal(readStored("999999"), null);
});

test("the arrow keys move the divider one step, towards the map or back, within the limits", () => {
  assert.equal(stepPanel(600, 1, 1440), 600 + PANEL_STEP);
  assert.equal(stepPanel(600, -1, 1440), 600 - PANEL_STEP);
  assert.equal(stepPanel(PANEL_MIN, -1, 1440), PANEL_MIN);
  assert.equal(stepPanel(1440 - MAP_MIN, 1, 1440), 1440 - MAP_MIN);
});
