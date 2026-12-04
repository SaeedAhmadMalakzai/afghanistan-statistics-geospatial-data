// Which labels of a scale fit side by side. Pure, so it can be tested under Node (tests/statistic.test.ts).

/** A label at `x`: the first is drawn from x onwards, the last ends at x, the others are centred on x. */
export interface Slot { x: number; width: number }

/** Whether the labels at these indices (ascending, both ends included) clear one another by `gap` pixels. */
function clears(slots: Slot[], kept: number[], gap: number): boolean {
  const last = slots.length - 1;
  const left = (i: number) => (i === 0 ? slots[0].x : i === last ? slots[i].x - slots[i].width : slots[i].x - slots[i].width / 2);
  const right = (i: number) => (i === 0 ? slots[0].x + slots[0].width : i === last ? slots[i].x : slots[i].x + slots[i].width / 2);
  return kept.every((k, j) => j === 0 || left(k) >= right(kept[j - 1]) + gap);
}

/** The indices of the labels to draw, left to right. Both ends are always kept. Between them the labels are thinned
 *  evenly, every second or every third one and so on, so the kept ones spread along the scale instead of bunching at the
 *  start: of the even choices that clear one another by `gap` pixels, the one that keeps the most. */
export function fitLabels(slots: Slot[], gap: number): number[] {
  if (slots.length <= 2) return slots.map((_, i) => i);
  const last = slots.length - 1;
  let best = [0, last];
  for (let step = 1; step < last; step++) {
    for (let from = 1; from <= step; from++) {
      const kept = [0];
      for (let i = from; i < last; i += step) kept.push(i);
      kept.push(last);
      if (kept.length > best.length && clears(slots, kept, gap)) best = kept;
    }
    // A wider step keeps no more than this one could: stop once nothing wider can beat what is kept.
    if (Math.ceil((last - 1) / (step + 1)) + 2 <= best.length) break;
  }
  return best;
}

let probe: SVGTextElement | null = null;
/** The drawn width of an SVG label of the given class, measured in a hidden drawing inside a `.chart`, so the page's
 *  own rules for that class (font, size, weight, numerals, the Dari and Pashto font) apply. A canvas would miss the
 *  page's tabular numerals and read a Dari label several pixels short. */
export function labelWidth(text: string, className: string): number {
  if (!probe?.isConnected) {
    const host = document.createElement("div");
    host.className = "chart";
    host.setAttribute("aria-hidden", "true");
    host.style.cssText = "position:absolute;inline-size:0;block-size:0;overflow:hidden;visibility:hidden;pointer-events:none";
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    probe = document.createElementNS("http://www.w3.org/2000/svg", "text");
    svg.appendChild(probe);
    host.appendChild(svg);
    document.body.appendChild(host);
  }
  probe.setAttribute("class", className);
  probe.textContent = text;
  return probe.getComputedTextLength();
}
