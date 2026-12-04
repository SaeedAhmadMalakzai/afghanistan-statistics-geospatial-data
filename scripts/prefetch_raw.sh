#!/bin/bash
# Prefetch large public source files into data/raw/<source>/ so the ingestion
# connectors find them in their download cache. Resumable (curl -C -).
# Every URL here is also registered in backend/naqsha/ingest/registry.py.
set -u
cd "$(dirname "$0")/../data/raw"
H="https://data.humdata.org/api/3/action"
get() { # dir url [name]
  local dir="$1" url="$2" name="${3:-$(basename "${2%%\?*}")}"
  mkdir -p "$dir"
  for i in 1 2 3 4 5 6; do
    curl -sSL -C - --retry 3 --connect-timeout 30 -o "$dir/$name" "$url" && { echo "ok $dir/$name $(stat -f%z "$dir/$name")"; return 0; }
    echo "retry $i $url"; sleep 5
  done
  echo "FAILED $url"
}
hdx_url() { # package resource-name-substring format
  curl -s -m 60 "$H/package_show?id=$1" | python3 -c "
import sys,json
d=json.load(sys.stdin)['result']
for r in d['resources']:
  if '$2'.lower() in r['name'].lower() and r.get('format','').lower()=='$3'.lower():
    print(r['url']); break"
}
get cod_ab "$(hdx_url cod-ab-afg geojson geojson)" afg_admin_boundaries.geojson.zip
for t in health_facilities education_facilities airports populated_places; do
  get hot "$(hdx_url hotosm_afg_$t GeoJSON GeoJSON)" "hotosm_afg_${t}_geojson.zip"
done
get ocha "$(hdx_url afghanistan-operational-presence operational-presence-april-june-2026 csv)" 3w_presence_2026q2.csv
get ocha "$(hdx_url afghanistan-operational-presence 3w-april-june-2026 xlsx)" 3w_2026q2.xlsx
get wfp "$(hdx_url wfp-food-prices-for-afghanistan Markets csv)" wfp_markets_afg.csv
get wfp "$(hdx_url wfp-food-prices-for-afghanistan "Food Prices" csv)" wfp_food_prices_afg.csv
get fews "https://fdw.fews.net/api/ipcphasemap/country/AF/2026-10-01.geojson" ipc_af_2026-10-01.geojson
get iom "$(hdx_url afg-iom-dtm-from-api admin csv)" dtm_admin0-2.csv
get ocha "$(hdx_url afghanistan-natural-disaster-incidents january-to-August-2026 csv)" disasters_2026.csv
get ocha "$(hdx_url afghanistan-natural-disaster-incidents january-to-december-2025 csv)" disasters_2025.csv
get ocha "$(hdx_url afghanistan-humanitarian-needs afg_hpc_needs_2024.xlsx xlsx)" hno_pin_2024.xlsx
for y in 2000 2005 2010 2015 2020; do
  get worldpop "https://data.worldpop.org/GIS/Population/Global_2000_2020_1km_UNadj/$y/AFG/afg_ppp_${y}_1km_Aggregated_UNadj.tif"
done
get worldpop "https://data.worldpop.org/GIS/Population/Global_2000_2020_Constrained/2020/BSGM/AFG/afg_ppp_2020_UNadj_constrained.tif"
for l in ADM0 ADM1 ADM2; do
  u=$(curl -s -m 60 "https://www.geoboundaries.org/api/current/gbOpen/AFG/$l/" | python3 -c "import sys,json; print(json.load(sys.stdin)['gjDownloadURL'])")
  get geoboundaries "$u" "geoBoundaries-AFG-$l.geojson"
done
get hot "$(hdx_url hotosm_afg_waterways GeoJSON GeoJSON)" hotosm_afg_waterways_geojson.zip
get hot "$(hdx_url hotosm_afg_roads GeoPackage Geopackage)" hotosm_afg_roads_gpkg.zip
# The download is never served. The API serves a filtered copy (data/build/basemap-public.pmtiles), built by
# `python -m naqsha.cli basemap` or by the scheduler when it starts. See docs/ARCHITECTURE.md, ADR-19.
mkdir -p basemap
[ -s basemap/afghanistan-z12.pmtiles ] || pmtiles extract https://build.protomaps.com/20261127.pmtiles basemap/afghanistan-z12.pmtiles --bbox=59.5,28.8,75.8,39.2 --maxzoom=12 2>&1 | tail -2
echo PREFETCH_DONE
