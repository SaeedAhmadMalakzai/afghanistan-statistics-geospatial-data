// Latin names inside Dari or Pashto text ("WorldCover", "OCHA 3W", "PM2.5"). ui/English.tsx marks each run as English
// and isolates it, so its letters and digits keep their order in a right-to-left line.

/** The rest of a word. A full stop belongs to the run only inside it, so a sentence's own full stop stays with the sentence. */
const PIECE = "(?:[A-Za-z0-9&'’-]|\\.(?=[A-Za-z0-9]))*";
/** The first word may open with digits ("3W", "2.5G") but must hold a letter: a plain number is not English. */
const FIRST = `(?:[0-9]+\\.)*[0-9]*[A-Za-z]${PIECE}`;
const LATIN_RUN = new RegExp(`(${FIRST}(?: [A-Za-z0-9]${PIECE})*)`);

/** The text cut at its Latin runs. The pieces alternate: text, Latin run, text, ... so every odd index is a Latin run,
 *  and joined again they are the text unchanged. */
export function latinParts(text: string): string[] {
  return text.split(LATIN_RUN);
}
