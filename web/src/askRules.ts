import type { Lang, SearchResult } from "./api";
import { foldText } from "./statFind";

/** The one box for search and questions: what it searches, when it asks, and in what order it lists what search found.
 *  Pure, so tests/ask.test.ts can check it without a browser. */

/** Search takes up to this many characters (the API's limit); a longer text is only asked. */
export const SEARCH_MAX = 80;
/** The box, and the question service, take up to this many. */
export const ASK_MAX = 300;
/** The question service needs at least this many characters. */
export const ASK_MIN = 2;
/** Wait this long after search has answered before asking, so a reader still typing is not asked for (the service allows
 *  40 questions a minute from one address). Enter asks at once. */
export const ASK_AFTER_MS = 400;
/** Search waits this long after the last key. */
export const SEARCH_AFTER_MS = 140;

/** A place found with at least this score, or a facility with at least FACILITY_NAME, is what the reader typed: a name. */
const PLACE_NAME = 0.9;
const FACILITY_NAME = 0.6;
/** Below this, the best place is a weak match, and statistics are listed before places. */
const WEAK_PLACE = 0.5;

/** Words that make a text a question, whole words only, in English, Dari and Pashto (folded as foldText folds). */
const QUESTION_WORDS = new Set(["which", "how", "what", "compare", "most", "least", "highest", "lowest",
  "کدام", "چند", "مقایسه", "بیشترین", "کمترین",
  "کوم", "څومره", "پرتله", "ډېر", "ډیر"].map(foldText));
/** Two-word signals, matched as a pair of whole words. */
const QUESTION_PAIRS = [["تر", "ټولو"]].map((p) => p.map(foldText));

/** The words of a text: split at spaces and punctuation; a zero-width non-joiner joins the parts of one word. */
function words(text: string): string[] {
  return foldText(text).split(/[\s.,;:!?؟،؛()«»"“”'’-]+/u).filter(Boolean);
}

export const wordCount = (text: string): number => words(text).length;

export function hasQuestionSignal(text: string): boolean {
  if (/[?؟]/.test(text)) return true;
  const w = words(text);
  if (w.some((x) => QUESTION_WORDS.has(x))) return true;
  return QUESTION_PAIRS.some(([a, b]) => w.some((x, i) => x === a && w[i + 1] === b));
}

/** Search found what was typed: a place or a facility by its name. */
export function isName(res: SearchResult | null): boolean {
  if (!res) return false;
  const best = (xs: { score?: number }[]) => Math.max(0, ...xs.map((x) => x.score ?? 0));
  return best(res.places) >= PLACE_NAME || best(res.features) >= FACILITY_NAME;
}

/** Search runs on a text of 1 to SEARCH_MAX characters. */
export const searchable = (text: string): boolean => text.length > 0 && text.length <= SEARCH_MAX;

/** Ask when the text carries a question signal, or has at least two words and is not a name. `res` is search's answer for
 *  this same text, or null while there is none (then two words are enough). */
export function shouldAsk(text: string, res: SearchResult | null): boolean {
  const s = text.trim();
  if (s.length < ASK_MIN || s.length > ASK_MAX) return false;
  if (hasQuestionSignal(s)) return true;
  return wordCount(s) >= 2 && !isName(res);
}

export type Group = "place" | "indicator" | "feature" | "geology" | "org";

/** Places, statistics, facilities, geology, organisations; statistics first when no place is a good match. */
export function groupOrder(res: SearchResult | null): Group[] {
  const best = Math.max(0, ...(res?.places ?? []).map((p) => p.score));
  return best < WEAK_PLACE ? ["indicator", "place", "feature", "geology", "org"] : ["place", "indicator", "feature", "geology", "org"];
}

/** Answers are kept by language and text. */
export const askKey = (lang: Lang, text: string): string => `${lang}\u0001${text.trim()}`;
