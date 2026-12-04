// Reads every tile of a basemap archive with the MapLibre tile decoder and prints what it holds, as JSON:
// per layer the number of features, their kinds, a checksum of their geometry, every distinct name and
// every other distinct text value.
// Used to check the filtered archive (backend/naqsha/ingest/basemap.py) with code that did not write it.
//
//   node scripts/basemap-audit.mjs <archive.pmtiles> > summary.json
import fs from "node:fs";
import { PMTiles } from "pmtiles";
import { VectorTile } from "@mapbox/vector-tile";
import Pbf from "pbf";

const file = process.argv[2];
if (!file) {
  console.error("usage: node scripts/basemap-audit.mjs <archive.pmtiles>");
  process.exit(2);
}

class FileSource {
  constructor(path) { this.path = path; this.fd = fs.openSync(path, "r"); }
  getKey() { return this.path; }
  async getBytes(offset, length) {
    const buf = Buffer.alloc(length);
    fs.readSync(this.fd, buf, 0, length, offset);
    return { data: buf.buffer.slice(buf.byteOffset, buf.byteOffset + length) };
  }
}

const NAME_KEY = /^(?:pgf:)?name\d*(?::.+)?$/;
const archive = new PMTiles(new FileSource(file));
const head = await archive.getHeader();
const column = (lon, z) => Math.floor(((lon + 180) / 360) * 2 ** z);
const row = (lat, z) => {
  const r = (lat * Math.PI) / 180;
  return Math.floor(((1 - Math.log(Math.tan(r) + 1 / Math.cos(r)) / Math.PI) / 2) * 2 ** z);
};

const layers = {};
const names = {};
const other = {};   // text in fields that are not names (kind, kind_detail, ref ...)
let tiles = 0;
for (let z = head.minZoom; z <= head.maxZoom; z++) {
  const n = 2 ** z;
  const x0 = Math.max(0, column(head.minLon, z) - 1), x1 = Math.min(n - 1, column(head.maxLon, z) + 1);
  const y0 = Math.max(0, row(head.maxLat, z) - 1), y1 = Math.min(n - 1, row(head.minLat, z) + 1);
  for (let x = x0; x <= x1; x++) {
    for (let y = y0; y <= y1; y++) {
      const tile = await archive.getZxy(z, x, y);
      if (!tile) continue;
      tiles++;
      const decoded = new VectorTile(new Pbf(new Uint8Array(tile.data)));
      for (const [id, layer] of Object.entries(decoded.layers)) {
        const sum = (layers[id] ??= { features: 0, points: 0, checksum: 0, kinds: {} });
        const seen = (names[id] ??= new Map());
        for (let i = 0; i < layer.length; i++) {
          const feature = layer.feature(i);
          const props = feature.properties;
          sum.features++;
          const kind = `${props.kind ?? ""}${props.kind_detail ? "/" + props.kind_detail : ""}`;
          if (id === "landuse" || id === "roads" || id === "pois") sum.kinds[kind] = (sum.kinds[kind] || 0) + 1;
          for (const ring of feature.loadGeometry()) {
            for (const p of ring) {
              sum.points++;
              sum.checksum = (sum.checksum + ((p.x * 31 + p.y * 17 + z) % 1000003)) % 2147483647;
            }
          }
          for (const [k, v] of Object.entries(props)) {
            if (typeof v !== "string") continue;
            if (NAME_KEY.test(k)) seen.set(v, feature.type);
            else (other[id] ??= new Set()).add(v);
          }
        }
      }
    }
  }
}
process.stdout.write(JSON.stringify({
  tiles, minZoom: head.minZoom, maxZoom: head.maxZoom, layers,
  names: Object.fromEntries(Object.entries(names).map(([id, seen]) => [id, [...seen.entries()]])),
  otherText: Object.fromEntries(Object.entries(other).map(([id, seen]) => [id, [...seen]])),
}));
