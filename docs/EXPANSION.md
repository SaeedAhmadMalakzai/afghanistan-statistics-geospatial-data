# Expansion: audit, data found, and the order of work

Written on 29 Nov 2026, before the site was widened from population, health and education to geology, water,
agriculture, trade, industry and projects. It records which sources were checked, what has no open source, the rules
the new data follows, and the order the work was done in. Section 7 says what exists today.

Everything in the tables below was fetched and opened on 29 Nov 2026. Where a source could not be reached or has no
usable file, the table says so. Nothing here is taken from memory.

## 1. What the site was on 29 Nov 2026

- 34 provinces and 457 districts, three boundary sets, 94 indicators with 32,535 values from 27 datasets and
  13 publishers.
- 15,850 points (schools, clinics, markets, airports, public buildings, places), 253,822 road segments
  (239,478 km) and 20,759 river, stream and canal segments (68,939 km), earthquakes, disasters, food-security areas.
  *These are the counts of 29 Nov, before the eight steps below. The counts of today are in the README.*
- Every value and point records its dataset, the version of the file, its period and its status (verified,
  provisional, unverified). A changed file is held for review before it replaces published values.
- One rule (`backend/naqsha/ingest/sensitive.py`) keeps military, police, intelligence, prison, embassy and
  consulate sites, substations, power lines and masts out of the database, the search and the basemap.
- A public read-only copy on free hosting: the map tiles are static files, the database has 0.5 GB.

### What the present structure can already carry

| Need | Existing table or mechanism | Change needed |
| --- | --- | --- |
| New point layers (mines, passes, dams, factories) | `geo.feature` (layer, subtype, attrs) | A loader and one entry in the layer list |
| New line layers (railways, canals as their own layer) | `geo.network` | A loader; a tile layer |
| New area layers (basins, land cover, pegmatite fields, plan zones) | `geo.area` | A loader; a tile layer |
| New statistics by province or district | `stat.indicator`, `stat.observation` | A table description in the yearbook loader |
| Province and district profiles, search, export, Sources page | Read the tables above | Nothing: new indicators and points appear by themselves |
| Trade by commodity and partner country | none | New table (section 5) |
| Projects with a status and a funder | none | New table (section 5) |

So most of the expansion is new loaders on the present tables. Two things need new tables: trade flows and projects.

### Weak points found in the audit

All three were fixed in steps 1 and 3.

1. **Publishing took the site down.** The hosted database was dropped before the new one was loaded: about
   25 minutes without data. Now the new copy is loaded beside the live one and the two are swapped (ADR-24).
2. **The hosted database was half full.** Road and river geometry was most of it and the public site does not read
   it, because the tiles are static. It is now left out of the hosted copy.
3. **The layers panel was a fixed list in the page.** It now has groups that can grow, a legend for layers with
   classes, and filters inside a layer.

## 2. Sources checked

Status: **ready** = downloaded and opened, the fields are known. **reachable** = the file answers, not yet opened.
**no** = not usable, with the reason.

### Official Afghan statistics (GSIA, tier 1)

GSIA publishes about 300 spreadsheets. The licence is not stated on the site; the site already uses GSIA yearbooks
under the same note.

| File | What it holds | Level | Status |
| --- | --- | --- | --- |
| Agriculture yearbook 2025-26 (on disk) | Maize, rice, barley; saffron, soybean; vegetables (area, production); pulses; melons and other vine crops; fruit; cooperatives and members | Province | ready; only wheat and five fruits are loaded today |
| Same file | Usable land, crop area, production and yield by year; cereal balance sheet | National series | ready |
| Same file | Cotton area and production | Region | ready (regions are not provinces: national profile only) |
| Industry yearbook 2025-26 | Number of private industries by sector (ISIC); production value by sector; production quantity of 120 products; mining quantity and value (coal, gas, salt, marble and others) | National, three years | ready |
| Value of exports / imports 2025-26 | Commodity with HS code, quantity, value in US$, partner country | National | ready |
| Value of re-exports, duty-free imports | Same layout | National | ready |
| Quantity of transit 2025-26 | Tonnes by commodity, by entry and exit customs post (Hairatan, Torkham, Spin Boldak, Islam Qala, Torghundi, Shir Khan Bandar, Andkhoy and others), by origin and destination country | National, by border post | ready |
| Communication and transport 2025-26 | Vehicles by type, air transport activity, post offices and postal revenue by province, fixed telephones by province | National and province | ready. The sheets counting antennas and towers are left out (see section 4) |
| Investment, enterprises and NGOs 2025-26 | NGO development projects and spending by sector and province (US$); NGOs by province; development projects and spending by sector and by ministry; registered companies and initial investment by sector | National and province | ready |
| First-quarter bulletins 2026 | Mining extraction by product, cooperatives, cotton | National | ready |

### Geology and minerals

| Source | What it holds | Licence | Status |
| --- | --- | --- | --- |
| USGS Open-File Report 2007-1214, "Non-Fuel Mineral Resource Assessment GIS of Afghanistan", with the Afghanistan Geological Survey (file `min.exe`, 113 MB) | 907 non-fuel mineral records and 82 coal, oil, gas and peat records, each with name, province, coordinates, deposit type, commodities, a size class and a reference number; 89 records with a published resource figure as text; 23 pegmatite fields (areas); 7 placer stretches (lines); zones and halos of metals | US government work, no access limits; "for use at a maximum scale of 1:250,000"; credit USGS | ready |
| Same report, other files | Geologic map (`geol.exe`, 142 MB), assessment tracts (`asmttrks.exe`, 132 MB), hydrology (15 MB), transport (9 MB), 198 mountain passes (`geog.exe`, ready) | same | reachable; passes ready |
| USGS Mineral Resources Data System | 33 records for Afghanistan | public domain | ready; superseded by the report above |
| Ministry of Mines and Petroleum (contracts, licences, active mines) | No machine-readable file found | | no |

Size classes in the 2007 database, as written there: occurrence 455, showing 233, small 123, medium 4, large 9,
not stated 83. For coal, oil and gas: mineral occurrence 65, small deposit 15, middle deposit 2.

### Terrain, water, land

| Source | What it holds | Size | Status |
| --- | --- | --- | --- |
| GeoNames gazetteer for Afghanistan (from the US NGA names server), CC BY 4.0 | Named mountains, peaks, passes, valleys, streams, lakes, with coordinates and elevation | 4.9 MB | reachable |
| Terrain tiles already used for the 3D view | Elevation; enough for mean elevation and elevation bands per district | on demand | in use for display only |
| Natural Earth | Named mountain ranges and physical regions (few, coarse) | 2 MB | reachable |
| OpenStreetMap waterways (already loaded) | 3,492 river, 12,045 stream and 5,222 canal segments; 3,571 named | on disk | in use; canals are not yet a layer of their own |
| HydroRIVERS (Asia) | River network with stream order and upstream area: the basis for tracing a river | 90 MB | reachable |
| HydroBASINS (Asia), HydroLAKES | Basins and sub-basins; lakes | 376 MB, 820 MB | reachable; large, so basins need a cut-down copy |
| OpenStreetMap dams (37 already on the map) | | | in use |
| ESA WorldCover 10 m | Land cover in 11 classes | about 156 MB a tile, 20 tiles | reachable; only as statistics per district |
| Copernicus GHSL built-up (HDX) | Built-up area | 1 file | reachable |
| UNEP protected areas (HDX) | Protected areas | small | reachable; licence "Other", to be read first |
| FAO AQUASTAT dams, FAO land cover 2010 for Afghanistan | | | no: the files tried do not exist at the addresses published |

### Trade, projects, energy

| Source | What it holds | Status |
| --- | --- | --- |
| World Bank projects API | 196 projects for Afghanistan (127 closed, 45 active, 19 dropped, 5 pipeline) with status, amounts, dates, agency. No map coordinates | ready |
| Asian Development Bank, IATI file | 49 activities; 867 locations, 289 with coordinates and a precision code | ready |
| FAOSTAT bulk files | Crop and livestock production; crop and livestock trade | reachable (5 MB, 15 MB) |
| World Bank WITS, UN Comtrade | Trade reported by Afghanistan to 2019; partner-reported after | reachable |
| WRI Global Power Plant Database (CC BY 4.0) | Power plants with fuel and capacity | reachable. Power plants are already shown from OpenStreetMap (5). Substations and lines stay excluded |
| Global Wind Atlas, Global Solar Atlas | Wind speed raster (38 MB) is reachable; the solar download address tried does not exist | wind reachable; solar no |

## 3. What has no open source today

These were asked for. No source was found that can be cited, so they are **not built and not simulated**:

- Crop production **by district**. GSIA publishes by province only.
- Imports and exports **by province**. Official trade is national, by commodity, partner and (for transit) customs post.
- **Individual factories** with location, operating status or output. GSIA gives counts and value by sector for the
  whole country. A company registration is not proof that a factory operates.
- **Mining licences, contracts and which mines work today.** The 2007 database records geology, not present activity.
- **Reserve estimates** in the reporting-code sense. The 2007 database has resource figures quoted from older
  reports for 89 places; they are shown as the source wrote them and are never called reserves.
- **City master plans and zoning** as map files. Kabul's and other plans exist as documents and images.
- **Groundwater, irrigation command areas, water tables** as open national files.
- **Present livestock numbers by province** (the last livestock census is 2002-03).
- **Operating status** of dams, plants and industrial parks.

Each of these can be added when a file is supplied. The site will then show them through the same review path.

## 4. Rules for the new data

These follow the site's existing rules.

1. **A mineral record keeps the class its source gives it**: occurrence, showing, deposit (small, medium, large),
   or not stated. The word "reserve" is not used. A "mine" is shown only where a source says extraction takes place.
   The date of the record (2007 database, older fieldwork) is shown with it.
2. **A project keeps its source's status**: pipeline, active, closed, dropped. Planned and proposed work is never
   drawn like completed work. An amount is shown as "committed" or "disbursed" as the source words it.
3. **National totals stay national.** A national trade or industry figure appears on the country profile only.
4. **Two sources that disagree are both kept**, each with its period, as population already is.
5. **Security rule unchanged.** No substations, lines, masts, or military, police, intelligence, prison, embassy or
   consulate sites. Every new point or line layer with names passes `sensitive.py`. GSIA's province counts of
   telecom antennas and towers are statistics, not locations, but they are left out as well.
6. **Review path unchanged.** A first load from the command line publishes; any later change to the file is held
   for review. A loader that learns to read more tables from a file that is already published loads that same
   published file again (`reload`), so no unseen bytes are published.
7. **Status of new records.** Records from USGS, GSIA, the World Bank and ADB are stored as `verified` (published
   by the responsible institution), as the site already does for GSIA, WFP and USGS earthquakes. Records from
   OpenStreetMap and GeoNames are `provisional`.
8. No paid service is added.

## 5. Where each subject goes

| Subject | Storage | Shown as |
| --- | --- | --- |
| Minerals and energy minerals | `geo.feature`, layer `mineral`; subtype = commodity group; `attrs` = class, deposit type, commodities, quoted resource, reference | Point layer with a filter by commodity group and a legend by class; counts in the province profile |
| Pegmatite fields | `geo.area`, layer `pegmatite` | Area layer |
| Mountain passes, peaks | `geo.feature`, layer `terrain` | Point layer |
| Crops, vegetables, pulses, saffron, cooperatives | `stat.observation` | Indicators (map, ranking, profile, export) |
| Industry and mining output | `stat.observation` on Afghanistan | Country profile |
| Trade by commodity and partner; transit by customs post | New table `stat.trade_flow` (flow, commodity, HS code, partner, post, period, quantity, unit, value) | Country profile tables; later, lines from the border crossings already on the map |
| Projects | New table `org.project` (built in step 4; the plan first named `dev.project` and `dev.project_location`) | A list of each funder's records under a national count. No points: a record is financing, not a work on the ground (ADR-28) |
| Canals as their own layer, railways | `geo.network` | Line layers |
| Elevation, land cover per district | `stat.observation` computed from rasters | Indicators |

## 6. Order of work

Ordered by: data in hand, usefulness, effort. Each step ends with tests and a look at the working copy.

| Step | Content | Data in hand | Effort |
| --- | --- | --- | --- |
| 1 | Layer list with groups; minerals, pegmatite fields and passes on the map; mineral counts in profiles. **Built on 29 Nov 2026; on the public copy since 30 Nov 2026** | yes | medium |
| 2 | Official crop tables by province (about 25 new indicators). **Built on 29 Nov 2026; on the public copy since 30 Nov 2026** | yes | small |
| 3 | Publishing without downtime; road and river geometry left out of the hosted copy; review findings fixed. **Built on 29 Nov 2026; the new restore was rehearsed locally, then first run on the hosted database on 30 Nov 2026, when steps 1 to 8 were published** | n/a | medium |
| 4 | Industry and mining series; the national-only rows of the agriculture yearbook (land use, yields, millet, sugar, oil seeds, walnut, apricot, livestock treatment, cereal balance); trade and transit tables; projects (World Bank, ADB). **Built on 29 Nov 2026; on the public copy since 30 Nov 2026.** The yield and livestock-treatment tables were added later that night, with the province tables of two more GSIA chapters | yes | medium |
| 5 | Peaks and named mountains (GeoNames); canals as a layer; elevation per district. **Built on 29 Nov 2026; on the public copy since 30 Nov 2026** | reachable | medium |
| 6 | Rivers that can be traced, basins. **Built on 29 Nov 2026 from HydroATLAS; on the public copy since 30 Nov 2026**: HydroRIVERS and HydroBASINS may not be passed on outside a product with its own end-user terms | large downloads | large |
| 7 | Land cover and built-up area per district. **Built on 29 Nov 2026; on the public copy since 30 Nov 2026** | large downloads | large |
| 8 | Compare places, coverage view (what is missing where), time slider for indicators with several years. **Built on 29 Nov 2026; on the public copy since 30 Nov 2026** | n/a | medium |
| 9 | Factories, master plans, mining licences, district crops | **no source**: waits for files | |

## 7. What is built

Steps 1 to 8 are built and have been on the public site since 30 Nov 2026. Step 9 waits for files: when a publisher
releases one, it goes through the same review path as everything else. What each layer and table holds today is in
the [README](../README.md) and in [ABOUT.md](ABOUT.md); the decisions behind them are in
[ARCHITECTURE.md](ARCHITECTURE.md).
