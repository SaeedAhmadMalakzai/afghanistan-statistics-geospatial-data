# Research and feasibility report

Date: 28 November 2026. Everything below was checked against the live sources or the loaded database on this date. A source is only called "accessed" if its files or API were actually downloaded and parsed. The full record per source is in the database (`meta.source`, `meta.dataset`) and on the Sources page of the app.

**Short answer: yes, it is doable, and a first working version was running on 28 Nov 2026.** The limit is not software. It is data: Afghan ministries publish very little that a machine can read, and the main population figures disagree by more than a third.

## The 14 questions

### 1. What is the best available geographic dataset for Afghanistan?

For administrative units: **OCHA COD-AB v04** (`codab.afg`). It has 34 provinces and 457 Admin-2 units (districts, provincial capitals and temporary districts), with P-codes. Boundaries come from the Afghanistan Land Authority (ARAZI) and GSIA, and the district list comes from the Ministry of Interior. Licence: CC BY-IGO. Every other boundary set is matched against it.

For everything else:
- **OpenStreetMap** through HOT exports: roads, waterways, settlements, health and education points.
- **AWS Terrain Tiles** for elevation.
- A **Protomaps** basemap extract (OSM-derived, 115 MB to zoom 12).

### 2. Can we obtain reliable boundaries for all 34 provinces and their districts?

Yes for provinces. For districts, mostly yes, with a caveat.

COD-AB v04 covers all 34 provinces and 457 Admin-2 units. Two alternative sets are loaded and compared automatically. The results sit as open review items:

| Set | Units | Difference from COD-AB v04 |
|---|---|---|
| geoBoundaries (AIMS/Esri 2014), `gb.afg` | 34 / 398 | All 34 provinces differ in outline (generalisation). 330 districts differ and 40 have no counterpart |
| DHS survey regions (the 2015 DHS boundary file), `dhs.sdr` | 34 | 32 provinces differ in outline. *3 Dec 2026: that count mixed two surveys. Counted per survey, 16 of the 34 DHS 2015 provinces differ in outline from COD-AB v04, and 3 of the 7 provinces SPA 2018 surveyed.* |

The 2018 SPA boundary file has byte-identical geometry to the 2015 DHS one. The 2010 AMS zip uses 3 zones and 7 regions, so it cannot be used for provinces.

"Reliable" has two limits:
- District lists change by decree, so temporary districts appear and disappear.
- Most statistics older than 2023 were published on the 398-district list. The 2014 set is kept as a selectable layer for that reason. It is never silently replaced.

### 3. Which authoritative sources provide Afghanistan's population statistics?

Three sources are loaded, and they do not agree:

| Source | Tier | Afghanistan total | What it is |
|---|---|---|---|
| GSIA, Estimated Population 1405 | 1 | 37.19 M (2026-27) | Projection from the 1979 census and the 2003-05 household listing. Settled population only: 1.5 M Kuchi are not given a province |
| Afghanistan Data Working Group, COD-PS | 2 | 50.49 M (2027) | Interim planning estimate built from settlement assessments (ACVA) and modelling |
| World Bank WDI (UN World Population Prospects) | 2 | 43.84 M (2025) | Modelled national series |
| WorldPop 1 km, UN-adjusted | 3 | 2000 to 2020 grid | Modelled distribution, not counts |

The 36% gap between the national totals is logged as an open conflict. The app never merges these figures. It shows GSIA as the default because it is the official tier-1 figure, puts the others beside it in every place panel, and states the caveat. There has been no census since 1979.

### 4. Which sources provide district-level statistics?

These are loaded at district level:
- GSIA district population.
- DWG COD-PS population by sex and age.
- IOM DTM (returnees, displaced people and arrivals, 2017 to 2026).
- OCHA 3W (humanitarian partners by sector).
- OCHA disaster incidents.

Health, education and agriculture yearbooks (GSIA) and DHS 2015 are province-level only. Facility counts per district can be derived from OSM points, but they show what volunteers have mapped, not official counts. The app labels them that way.

### 5. How much publicly available data can realistically be collected?

What is loaded now: 32,535 statistical values (25 datasets, 13 publishers), 14,384 mapped points, 274,581 line segments, 9,164 earthquakes and 796 disaster incidents.

Realistic ceiling:
- National series: decades deep (World Bank from 1960).
- Province level: a few hundred indicators per year, from the GSIA yearbooks and DHS.
- District level: population, displacement, humanitarian presence and disasters, and little else.

Anything finer than district comes from OSM or modelled grids.

### 6. Which Afghan government websites publish usable datasets?

Only one, **GSIA** (gsia.gov.af). It publishes Excel files for the population estimate and the health, education and agriculture yearbooks, and all four are loaded. Results for the other 14 government sites checked on 28 November 2026:

| Result | Sites |
|---|---|
| Timed out | MoPH, MAIL, MoMP, Da Afghanistan Bank |
| Home page loads, no machine-readable data found | MoE, MoHE, MoF, MEW, MCIT, MoPW, NEPA, Kabul Municipality |
| Public HTML register | ngo.gov.af (NGO registry); not ingested |
| Not checked directly | ARAZI; its boundaries arrive through COD-AB |

Ministry figures mostly reach the public through GSIA yearbooks, so GSIA is the realistic channel.

### 7. Which international organisations offer downloadable datasets or APIs?

**Accessed and loaded:**
- OCHA / HDX (boundaries, 3W, disasters, gazetteer)
- DWG (COD-PS)
- World Bank WDI API
- DHS Program API
- IOM DTM
- UNHCR Refugee Data Finder API
- WFP VAM market prices
- FEWS NET (IPC)
- USGS earthquake API
- WorldPop
- geoBoundaries

**Exist but not loaded yet:**
- FAOSTAT, WHO GHO, UNESCO UIS and ILOSTAT. They have APIs but publish national series only.
- ADB Key Indicators.
- JRC GHSL.
- HDX HAPI. It needs an app identifier that encodes a contact email, so it was skipped to avoid sending personal data.

**PDF only:** UNDP, UNFPA, and UNICEF MICS 2022-23 (provincial tables are in the report; microdata needs registration).

### 8. What information can be updated automatically?

Anything with a stable URL or API. 23 datasets have a schedule. These publish without review:

| Dataset | Schedule |
|---|---|
| USGS earthquakes | every 15 min |
| World Bank | daily |
| WFP prices | daily |
| UNHCR | weekly |
| OSM layers | weekly |

These are re-checked daily but held for review when their content changes: GSIA files, COD-PS, COD-AB, OCHA, IOM and FEWS NET.

### 9. What information requires manual verification?

Anything official, anything that moves a headline number, and anything spatial:
- A new GSIA file.
- A change in district boundaries or district lists.
- A national total that moves by more than a set threshold.
- Values that fail range or outlier checks.
- New names for places.

All of these become review items with a severity. 69 anomaly flags from the first load have been acknowledged; 4 items are open. Translations of place names into Pashto also need people (see gaps).

### 10. What are the biggest data gaps?

1. **No census since 1979.** Every population figure is a projection or model, and they disagree by 36%.
2. **Pashto names.** 0 of 491 provinces and districts have a Pashto name in any open source. Dari names cover all of them. Pashto mode falls back to Dari and says so.
3. **Ministries do not publish data.** No school list, facility register, road inventory, budget execution or mining cadastre in machine-readable form.
4. **Economic statistics below national level** are absent. IMF publications stopped in 2021, and many World Bank series stop in 2020-21.
5. **Infrastructure layer.** The Overpass query for public buildings and works failed on 28 Nov (server disconnects). The scheduler retries every 6 hours.
6. **Facility status.** OSM points show what was mapped, not whether a clinic is open.
7. **Health facility register.** MoPH did not respond, so facility counts come from GSIA yearbooks (province totals) and OSM (points).

### 11. What architecture would support this platform for the next 5 to 10 years?

The one built here. It is described in [ARCHITECTURE.md](../ARCHITECTURE.md):
- One PostgreSQL + PostGIS database. It holds an explicit provenance chain (source, dataset, version, observation) and history that is never overwritten.
- One Python service for the API, vector tiles, ingestion connectors and the scheduler.
- A static React + MapLibre front end.

This is a modular monolith on boring, long-lived tools. It splits cleanly later: tiles behind a CDN, read replicas, object storage for raw files.

### 12. What would the initial infrastructure cost?

Measured footprint today:
- Database: 452 MB.
- Raw downloads: 315 MB.
- Basemap: 115 MB.
- Working files: 247 MB.

The API answers most requests in 10 to 150 ms on this laptop.

One virtual machine with 2 to 4 vCPU, 8 GB of RAM and 80 GB of disk runs all of it, plus a domain and TLS (free with Let's Encrypt). Providers were not priced. Check current rates before budgeting.

Software licences cost nothing: everything is open source. The real cost is people: a data steward for reviews and a native Pashto reviewer.

### 13. What can we build using open-source software?

All of it. In use:
- Data and server: PostgreSQL, PostGIS, FastAPI, psycopg, GeoPandas, GDAL/pyogrio, rasterio.
- Front end: MapLibre GL JS, PMTiles, Protomaps basemaps, React, d3.
- Fonts: Vazirmatn and Archivo (SIL OFL).

The assistant is deterministic rule-based code over the database, not a language model, so it cannot invent a number. An LLM could later rephrase questions, but answers would still come only from database rows with citations.

### 14. What is the best way to keep the platform continuously updated?

Treat every source as a connector with a schedule (`backend/naqsha/ingest/scheduler.py`, running as a launchd service). Each run does the following:
1. Fetches the source and hashes it.
2. Stores the raw file under its hash.
3. Skips the rest if the file is unchanged.
4. Otherwise creates a new dataset version and loads it inside one transaction.
5. Runs range, outlier and conflict checks.
6. Publishes automatically only for datasets marked safe, and otherwise holds the version for a human decision in the admin page.

Old values are superseded, not deleted, so any past view can be rebuilt. Publication, observation, ingestion and verification dates are stored separately.

## Source inventory

40 sources are registered:

| Tier | Meaning | Sources | Accessed and loaded |
|---|---|---|---|
| 1 | Afghan government | 15 | 1 (GSIA) |
| 2 | UN and multilateral | 19 | 9 |
| 3 | Research and modelled | 3 | 2 |
| 4 | Open and volunteer | 3 | 3 |

Tiers rank how directly a figure comes from an accountable publisher. They do not rank accuracy.

## Dataset availability matrix

| Domain | National | Province | District | Point / line | Loaded from |
|---|---|---|---|---|---|
| Boundaries | yes | yes | yes | | COD-AB v04, geoBoundaries 2014, DHS regions |
| Population | yes (3 sources) | yes | yes | 1 km grid | GSIA, DWG, World Bank, WorldPop |
| Health | yes | yes | from points | 643 facilities | GSIA yearbook, DHS 2015, OSM |
| Education | yes | yes | from points | 3,459 schools and universities | GSIA yearbook, OSM |
| Agriculture | yes | yes | no | | GSIA yearbook |
| Economy | yes | no | no | 140 markets with prices | World Bank, WFP |
| Displacement | yes | yes | yes | | IOM DTM, UNHCR |
| Humanitarian presence | | yes | yes | | OCHA 3W |
| Food security | | | | IPC areas | FEWS NET |
| Hazards | | yes | yes | 9,164 earthquakes, 796 incidents | USGS, OCHA |
| Transport | | | | 253,822 road segments, 64 airports | OSM |
| Water | | | | 20,759 waterways | OSM |
| Infrastructure | | | | not loaded (Overpass failed) | OSM |

## Licences

| Licence | Datasets |
|---|---|
| CC BY / CC BY-IGO | OCHA, DWG, FEWS NET, WFP |
| CC BY 4.0 | World Bank, UNHCR, WorldPop |
| ODbL | OSM, DHS SDR boundaries (per the citation file in the zip) |
| Public domain | USGS |
| No licence statement | GSIA files, IOM DTM, DHS 2015 API values |

The datasets without a licence statement are published openly for public use, and the app attributes them on every value. Check their terms before any commercial reuse.

## First milestone (built)

Scope:
- Map, statistics panel, place profiles and comparison of sources.
- Layers, search in three languages, assistant, public API and CSV export.
- Admin review and the audit log.
- Scheduler.

What is open is in [ROADMAP.md](../ROADMAP.md).
