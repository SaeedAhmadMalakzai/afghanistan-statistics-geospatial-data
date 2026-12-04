import { defineConfig, loadEnv, type HtmlTagDescriptor, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

const api = "http://127.0.0.1:8741";
const NAME = "Afghanistan Statistics and Geospatial Data";
const SUMMARY = "A centralized, independent collection of Afghanistan's public statistics and maps: every province and district, with the source of every number. Developed by Saeed Malakzai.";

// Link previews (LinkedIn, WhatsApp, X) need the page's full public address, so these tags are written only
// when a build names one: VITE_SITE_URL, set by scripts/publish.sh for the public copy.
function sharePreview(site: string | undefined): Plugin {
  return {
    name: "share-preview",
    transformIndexHtml(): HtmlTagDescriptor[] {
      if (!site) return [];
      const base = site.replace(/\/+$/, "");
      const og = (property: string, content: string): HtmlTagDescriptor => ({ tag: "meta", attrs: { property, content }, injectTo: "head" });
      return [
        { tag: "link", attrs: { rel: "canonical", href: `${base}/` }, injectTo: "head" },
        og("og:type", "website"), og("og:site_name", NAME), og("og:title", NAME), og("og:description", SUMMARY),
        og("og:url", `${base}/`), og("og:image", `${base}/og.png`), og("og:image:width", "1200"), og("og:image:height", "627"),
        og("og:image:alt", "Map of Afghanistan with its provinces shaded by population"),
        { tag: "meta", attrs: { name: "twitter:card", content: "summary_large_image" }, injectTo: "head" },
      ];
    },
  };
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, ".", "VITE_");
  return {
    plugins: [react(), sharePreview(env.VITE_SITE_URL)],
    build: {
      target: "es2022", chunkSizeWarningLimit: 1100, sourcemap: false,
      // MapLibre changes rarely; a separate chunk keeps it cached across app releases.
      rollupOptions: { output: { manualChunks: (id: string) => (id.includes("node_modules/maplibre-gl") ? "maplibre" : id.includes("node_modules") ? "vendor" : undefined) } },
    },
    server: {
      port: 5180,
      proxy: Object.fromEntries(["/api", "/tiles", "/terrain", "/glyphs", "/sprites", "/basemap.pmtiles"].map((p) => [p, api])),
    },
  };
});
