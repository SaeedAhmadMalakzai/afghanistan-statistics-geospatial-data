import type { ReactNode } from "react";
import type { Lang } from "../api";
import { latinParts } from "../latin";

/** Text the site holds only in English (a source's or organisation's name, a record's own words) on a Dari or Pashto
 *  page: marked as English, so a screen reader reads it in English, and isolated left to right inside the line. On an
 *  English page it is plain text. */
export function English({ lang, children }: { lang: Lang; children: ReactNode }) {
  return lang === "en" ? <>{children}</> : <bdi lang="en" dir="ltr">{children}</bdi>;
}

/** Dari or Pashto text with Latin names in it ("مساحت ساخته‌شده (WorldCover)"): each Latin run is marked English and
 *  isolated, the rest stays as written. An English page, or a text with no Latin letters, is left unchanged. */
export function Mixed({ lang, text }: { lang: Lang; text: string }) {
  if (lang === "en" || !/[A-Za-z]/.test(text)) return <>{text}</>;
  // The pieces alternate: text, Latin run, text, ... They never reorder, so their place is a key.
  return <>{latinParts(text).map((part, i) => (i % 2 ? <bdi key={i} lang="en" dir="ltr">{part}</bdi> : part))}</>;
}
