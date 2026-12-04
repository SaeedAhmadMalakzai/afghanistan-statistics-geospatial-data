// Build-time switches for the public copy (deploy/vercel, scripts/publish.sh). With none of them set the page
// reads everything from the local API, as it always did.

/** True in the public copy: it is read-only, so the admin page is not part of it. */
export const PUBLIC_SITE = import.meta.env.VITE_PUBLIC_SITE === "1";

/** Layer name to the path of its static tile archive, e.g. { roads: "/tiles/roads-1a2b3c4d5e6f.pmtiles" }. */
const ARCHIVES: Record<string, string> = (() => {
  try { return JSON.parse(import.meta.env.VITE_TILE_ARCHIVES || "{}") as Record<string, string>; } catch { return {}; }
})();

const origin = () => window.location.origin;

/** A vector source for one of our layers: its static archive when the build names one, else tiles from the API. */
export function layerSource(layer: string, minzoom: number, maxzoom: number, extra: Record<string, unknown> = {}) {
  const archive = ARCHIVES[layer];
  // An archive carries its own zoom range in its header; MapLibre reads it from there.
  return archive
    ? { type: "vector" as const, url: `pmtiles://${origin()}${archive}`, ...extra }
    : { type: "vector" as const, tiles: [`${origin()}/tiles/${layer}/{z}/{x}/{y}.mvt`], minzoom, maxzoom, ...extra };
}

/** Where the basemap archive is read from. */
export const basemapUrl = () => `pmtiles://${origin()}${ARCHIVES.basemap || "/basemap.pmtiles"}`;
