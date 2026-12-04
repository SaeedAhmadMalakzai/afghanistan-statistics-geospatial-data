import type { KeyboardEvent } from "react";

const STEP: Record<string, number> = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };

/** Arrow keys, Home and End for a tab list or radio group: move to the next option and choose it, which is
 *  what those roles tell a screen reader to expect. Left and right swap where the page runs right to left.
 *  Every option also stays reachable with Tab. */
export function segKeys(e: KeyboardEvent<HTMLElement>): void {
  const options = Array.from(e.currentTarget.querySelectorAll<HTMLButtonElement>('[role="tab"], [role="radio"]'))
    .filter((b) => !b.disabled);
  const at = options.indexOf(e.target as HTMLButtonElement);
  if (at < 0) return;
  let to: number;
  if (e.key === "Home") to = 0;
  else if (e.key === "End") to = options.length - 1;
  else if (e.key in STEP) {
    const sideways = e.key === "ArrowLeft" || e.key === "ArrowRight";
    const flip = sideways && getComputedStyle(e.currentTarget).direction === "rtl" ? -1 : 1;
    to = (at + flip * STEP[e.key] + options.length) % options.length;
  } else return;
  e.preventDefault();
  options[to].focus();
  if (to !== at) options[to].click();
}
