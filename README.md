# Afghanistan Statistics and Geospatial Data

Afghanistan's public statistics and maps in one place, in English, Dari and Pashto. Every number on the map links back to the dataset, publisher, period and verification state it came from.

**Live site: https://afghanistan-statistics.vercel.app**

Developed by [Saeed Malakzai](https://github.com/SaeedAhmadMalakzai). Independent, and not a government website. Free to use, to run yourself and to build on (MIT licence).

![Population by province, with the ranking beside the map](docs/images/population-by-province.png)

![One province: Kabul, with its key figures and their sources](docs/images/kabul-province.png)

## What it does

- Shows 211 statistics for the country, all 34 provinces and 457 districts, on a map and as rankings, charts and downloads.
- Keeps competing figures side by side. Three sources give Afghanistan's population as 37.2, 43.8 and 50.5 million; all three are shown, each with its source and year.
- Holds every changed file for review before it replaces published values, and keeps the history of every value.
- Leaves out sensitive sites by one rule (below).
- Works in English, Dari and Pashto, right to left where the language needs it, on a phone and on a desktop.

The working name of the code is **naqsha** (Dari for "map"). It is the name of the Python package, the database and the settings. Readers of the site never see it.

## What is in it (3 Dec 2026)

| Topic | Contents | Source |
|---|---|---|
| Boundaries | 34 provinces, 457 Admin-2 units (COD-AB v04). The 2014 AIMS set and the DHS survey regions are kept for comparison | OCHA, geoBoundaries, DHS |
| Names | English and Dari for every unit (COD-AB). Pashto for 390 of 491 units (34 provinces, 356 districts), taken from OpenStreetMap and marked as volunteer spellings | OCHA, OSM |
| Statistics | 43,846 values from 30 datasets and 15 publishers: population (three competing estimates), health, education, agriculture, DHS 2015, World Bank series, displacement, humanitarian partners, disasters. From the GSIA yearbooks: crops by province (barley, rice, maize, cotton, saffron, soybean, vegetables, pulses, melons, fruit area, cooperatives); post offices, postal revenue, fixed telephone lines and NGOs by province; and, for the country only, mining output, private industry, land use, the yields of 20 crops and the cereal balance. Land cover and built-up area in 2021, and the mean elevation, of every district and province. GSIA's health figures by province count the Ministry of Public Health only; five national series add the other ministries and private providers | GSIA, DWG, World Bank, DHS, IOM, OCHA, UNHCR, WorldPop, ESA WorldCover, Terrain Tiles on AWS |
| Points | 640 health facilities, 2,192 schools, universities, colleges and kindergartens (a building on the grounds of a mapped school is not counted again), 140 WFP markets with prices, 56 airports, 10,073 settlements. Of these, 561, 2,089, 140, 52 and 9,866 lie inside the boundaries and are the ones shown and counted on the site | OSM (HOT exports), WFP |
| Mapped places | 1,341 features: 872 marketplaces, 307 government offices, 77 mosques, 44 border crossings, 36 dams, 5 power plants. Universities are in the education layer only | OSM (Overpass) |
| Lines | 254,151 road segments, 20,759 waterways (the 5,222 canals are a layer of their own) | OSM (HOT exports) |
| Rivers and basins | 31,821 river reaches (158,951 km) and 145 basins (17 river basins, 128 sub-basins). Modelled on the elevation model, not surveyed; 2,902 reaches take the name of the OpenStreetMap river they follow; a reach can be traced up and down on the map | HydroATLAS 1.0 (CC BY 4.0) |
| Geology and terrain | 988 mineral records with the class the source gives (occurrence, showing, small, medium or large deposit), 23 pegmatite fields, 197 mountain passes. Recorded up to 2007; not a list of working mines and not reserve estimates. 17,931 named landforms and 77 lakes, reservoirs and glaciers, all `provisional`; 42 names are left out by the sensitive-site rule | USGS with the Afghanistan Geological Survey (OFR 2007-1214); GeoNames (CC BY 4.0) |
| Trade and transit | 12,602 rows of GSIA's tables for 2025-26: exports, imports, duty-free imports and re-exports by commodity and country, transit by commodity, country and customs post. National only: the source has no trade by province | GSIA |
| Funders' lists | 196 World Bank records and 49 ADB grants and loans, each with the funder's own status, dates, amount (and what the amount is), sectors and agency. Financing records, not works on the ground; no places, no map layer | World Bank, ADB |
| Hazards | 8,371 earthquakes in a box around the country, 4,930 of them inside Afghanistan (magnitude 4.0 and above since 1990; the data hold nothing smaller), 798 disaster incidents (Jan 2025 to Aug 2026; 797 are on the map, one has no province or district), IPC food-insecurity areas (the current-situation map only) | USGS, OCHA, FEWS NET |
| Relief | Hillshade and 3D terrain | AWS Terrain Tiles |

Sensitive sites are excluded by one rule (`backend/naqsha/ingest/sensitive.py`): no substations, power lines or masts, and no military, police, intelligence, prison, embassy or consulate locations. The rule reads the OpenStreetMap tags and every name in English, Dari and Pashto, because many such sites are tagged only as an office, a clinic or an airfield. It prefers leaving out a civil site to showing a security site.

- A matching point is never stored, and one stored by an earlier load is deleted, also when the new file is held for review.
- A road or river named after such a site keeps its line and loses the name.
- A government office with neither a name nor a stated kind is not stored, because nothing can say what it is.
- When the rule changes, the published OpenStreetMap files are loaded again from their archived copies (on scheduler start, or `reapply-rule`).
- The basemap that is served is a filtered copy of the downloaded one: no points-of-interest layer, no military or airfield areas, no runways, and no label, road name or other text the rule matches. The downloaded file is never served.

Limits: a site that mappers neither tagged nor named for what it is cannot be recognised, and a word list is never complete. Named power plants and dams are public and stay. If you find such a site on the map, report it privately ([SECURITY.md](SECURITY.md)). The details are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## How it is built

| Part | What |
|---|---|
| Database | PostgreSQL 16 with PostGIS 3.4 (`db/migrations/`) |
| Backend | Python 3.12, FastAPI, psycopg 3: ingestion, review, API, vector tiles (`backend/naqsha/`) |
| Web app | React 19, MapLibre GL 5, PMTiles, d3 (`web/`) |
| Public site | The same code in a read-only mode, with static tile archives and a scrubbed copy of the database (`deploy/vercel/`, `scripts/publish.sh`, `db/public/`) |

There are two copies. The **working copy** runs on your own computer: it downloads the sources, holds changes for review and has the admin page. The **public site** is a read-only snapshot published from it. The public site has no admin page, no ingestion code and a database login that can only read.

## Run it on your computer

You need Python 3.12, Node.js 22.18 or newer (the web tests run TypeScript files directly), and Docker. These steps were run on a clean copy on 4 Dec 2026 (macOS, Apple Silicon).

```bash
git clone https://github.com/SaeedAhmadMalakzai/afghanistan-statistics-geospatial-data.git
cd afghanistan-statistics-geospatial-data

# 1. Settings. Open .env and choose a database password (it appears twice).
cp .env.example .env && chmod 600 .env

# 2. The database: PostGIS in Docker, on 127.0.0.1:5470 only.
docker compose -f deploy/docker-compose.db.yml up -d

# 3. The backend and the tables.
python3.12 -m venv .venv
.venv/bin/pip install -e "backend[dev]"
cd backend && set -a; . ../.env; set +a
../.venv/bin/python -m naqsha.cli migrate

# 4. Data. Boundaries first; every other dataset needs them. Then anything you like.
../.venv/bin/python -m naqsha.cli ingest codab.afg usgs.quakes
../.venv/bin/python -m naqsha.cli derive

# 5. The web app.
cd ../web && npm ci && npm run build

# 6. Start it, then open http://127.0.0.1:8740
cd .. && scripts/run-service.sh api
```

After step 4 the map shows the provinces, the districts and the earthquakes. To load everything:

```bash
cd backend && set -a; . ../.env; set +a
../.venv/bin/python -m naqsha.cli ingest all --keep-going   # every dataset, in dependency order
../.venv/bin/python -m naqsha.cli derive                    # rates and densities from the loaded values
```

The full load downloads a few gigabytes and takes hours on a slow line. It was not repeated from an empty database for this README; single datasets were. The two USGS datasets (`usgs.minerals`, `usgs.passes`) need the `unar` command, because the report is published as self-extracting archives (`brew install unar`). Nothing in the archives is run.

**The background map.** Without it the map shows the data on an empty ground. To add it, install the [`pmtiles`](https://docs.protomaps.com/pmtiles/cli) command and run:

```bash
mkdir -p data/raw/basemap
pmtiles extract https://build.protomaps.com/20261127.pmtiles data/raw/basemap/afghanistan-z12.pmtiles --bbox=59.5,28.8,75.8,39.2 --maxzoom=12
cd backend && ../.venv/bin/python -m naqsha.cli basemap     # writes the filtered copy that is served
```

The downloaded file is never served. What is served is a filtered copy without points of interest, military and airfield areas, runways, and any label the sensitive-site rule matches.

**The admin page.** It needs a password hash and a session secret in `.env`:

```bash
cd backend
../.venv/bin/python -c "import getpass; from naqsha.api.security import hash_password; print(hash_password(getpass.getpass('Admin password: ')))"
../.venv/bin/python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Put the first line in `.env` as `NAQSHA_ADMIN_HASH='...'` and keep the single quotes, because the value contains `$` signs. Put the second in as `NAQSHA_SESSION_SECRET=...`. Start the site with `scripts/run-service.sh api`, which reads `.env` the way the quotes need. Without the two values nobody can sign in.

**Keeping it running on a Mac.** `deploy/launchd/` has two LaunchAgents: one for the site and one for the scheduler that runs each dataset when it is due. Replace `/path/to/afghanistan-statistics` in both files with the folder of your clone, copy them to `~/Library/LaunchAgents/` and load them with `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/af.naqsha.api.plist` (and the same for `af.naqsha.scheduler.plist`). On a server, run `scripts/run-service.sh api` and `scripts/run-service.sh scheduler` under systemd or in a container.

## Admin

http://127.0.0.1:8740/?page=admin (the working copy only) has five tabs:

| Tab | What it shows |
|---|---|
| Reviews | Findings that need a decision. Every decision needs a note and goes into the audit log |
| Runs | Every ingestion attempt and its outcome |
| Audit | Sign-ins, decisions and publications. Append-only |
| Changes | Rows that a load changed or removed in boundaries, names, places, events, partners and prices, with the row as it was |
| Ingest | A "Run now" button for each dataset |

A changed source file waits in Reviews unless its dataset is set to auto-publish. What the buttons do:

- **Accept / Reject version** (a held file): nothing from the file is public until every finding on it is accepted. Rejecting one rejects the file. An accepted file is published from the archived copy that was reviewed, even if the source has changed since.
- **A file can come back.** If another version of the same dataset was published between the review and the approval, and that brings up changes nobody was shown, the file returns to Reviews with the new findings instead of being published.
- **Withdraw values / Keep values** (a value the source dropped): withdraw takes the values off the map and keeps them in each place's history as withdrawn. Keep leaves them public and the question is not asked again. If the source publishes one of the values again, the question closes by itself. Rates and densities computed from a withdrawn value are withdrawn with it. The same question is asked when a loader moves values to another statistic, breakdown or period: the old copies stay public until a reviewer decides, and the withdrawal reason is the loader's own.
- **Anomaly** (an OpenStreetMap layer that came back more than 30% smaller): usually a cut-short answer from the server. Reject it unless the loss is real.

Sign-out ends the session on the server.

Keyboard: the first Tab stop on every page is a skip link. Tabs and option groups answer to the arrow keys, Home and End as well as Tab. After a decision the focus moves to the line that says what happened.

## Publishing a public site of your own

`scripts/publish.sh` builds the read-only site from a working copy: it draws the map tiles into static archives, makes a scrubbed copy of the database, uploads both, swaps the new database in and deploys the page. It was written for Vercel (page and one Python function), a Vercel Blob store (tile archives) and a hosted PostgreSQL with PostGIS.

```bash
cp deploy/vercel/.env.site.example deploy/vercel/.env.site   # your site address, your tile store, your Keychain item
scripts/publish.sh            # lists the steps
scripts/publish.sh rehearse   # tries the load, the swap and the rollback on the local database server; touches nothing hosted
scripts/publish.sh all        # tiles, database, upload, restore, site, deploy, check, prune: stops at the first failure
scripts/publish.sh rollback   # puts the database copy that was live before the last restore back
```

- The script reads the read-only login's password from the macOS Keychain, so it runs on a Mac as written.
- Before anything is sent, the tile archives are compared with the database and the read-only API tests run against the scrubbed copy, as a login with exactly the rights of the public one.
- A guard refuses to send builds that were made under an older sensitive-site rule.
- The live database is never closed for a swap. A swap that fails changes nothing.

What never leaves the working copy: the downloaded basemap, the row history (it holds every row the sensitive-site rule removed), the audit log, admin sessions, error texts of failed runs, and `.env`.

## Working on it

```bash
# Backend tests. The ones that write create a scratch database naqsha_test in the same server and drop it afterwards.
# tests/test_api.py reads a fully loaded database; run the rest with --ignore tests/test_api.py if yours is not.
cd backend && set -a; . ../.env; set +a; ../.venv/bin/python -m pytest -q

# Frontend: typecheck, tests, build (the API serves web/dist)
cd web && npx tsc --noEmit && npm test && npm run build

# Frontend dev server with hot reload (proxies the API)
cd web && npm run dev

# Ingestion
cd backend && set -a; . ../.env; set +a
../.venv/bin/python -m naqsha.cli ingest usgs.quakes          # one dataset
../.venv/bin/python -m naqsha.cli ingest osm.names --force    # publish a held file from the command line (recorded as actor "cli")
../.venv/bin/python -m naqsha.cli reload gsia.agriculture     # load the published file again, after its loader learned to read more of it
../.venv/bin/python -m naqsha.cli migrate                     # apply new files in db/migrations (each runs once)
../.venv/bin/python -m naqsha.cli reapply-rule                # after changing sensitive.py: load the published OpenStreetMap files again and rebuild the basemap
```

## Layout

```
backend/naqsha/   api/ (FastAPI), assistant/, ingest/ (framework, registry, connectors, scheduler), publish/, stats/, search/, core/
backend/tests/    unit tests, API tests, and tests that write to a scratch database
db/migrations/    the PostGIS schema, one numbered file per change: provenance and review (meta), geography (geo), statistics (stat), organisations and projects (org)
db/public/        what turns a copy of the database into the public copy: the scrub, the read-only login and its rights, the swap of two databases
web/              the React and MapLibre app
deploy/           the database compose file, the launchd agents, and vercel/ (the public site's settings and entry point)
scripts/          the service runner, publish.sh and the checks of a published site
docs/             architecture and decisions, design, roadmap, sources checked, research report, a plain description of the site
data/             downloads, builds, caches and logs. Never committed
```

## Documents

- [What the site is, in plain words](docs/ABOUT.md)
- [Architecture and decisions](docs/ARCHITECTURE.md)
- [Design](docs/DESIGN.md)
- [Roadmap: what is open](docs/ROADMAP.md)
- [Sources checked, and what has no open source](docs/EXPANSION.md)
- [Research and feasibility report](docs/research/REPORT.md)

## Contributing

Corrections to the data are as welcome as code. Start with [CONTRIBUTING.md](CONTRIBUTING.md). The most useful help right now is a review of the Dari and Pashto text by native speakers, and openly published datasets the site does not have yet.

Security problems go through a private report, not a public issue: see [SECURITY.md](SECURITY.md).

## Data and licences

The code is under the [MIT licence](LICENSE). This repository holds no data: every dataset is downloaded from its publisher when you run the ingestion, and stays under that publisher's own terms. The Sources page of the site lists each one with its licence. Map data is © OpenStreetMap contributors (ODbL). Notices for software and fonts that ship with the web app are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Credit

Developed by Saeed Malakzai. If you use the code or the site in your own work, please name the project and link to it:

> Afghanistan Statistics and Geospatial Data, by Saeed Malakzai. https://afghanistan-statistics.vercel.app

GitHub's "Cite this repository" button gives the same in citation formats ([CITATION.cff](CITATION.cff)).
