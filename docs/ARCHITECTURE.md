# Architecture

The site, Afghanistan Statistics and Geospatial Data (code name `naqsha`, see the README), is one PostgreSQL + PostGIS database, one Python service and one static web app. The design follows from one rule: every number must trace back to the file it came from, and nothing published is ever silently changed.

```
  publishers ──► connectors ──► raw store (data/raw, by hash) ──► dataset_version ──► observations / features
  (GSIA, OCHA,    (ingest/        (never overwritten)                 │                  (superseded, not deleted)
   USGS, OSM…)     connectors)                                         ▼
                                                     checks ──► review_item ──► admin decision ──► audit_log
                                                                                         │
  browser ◄── React + MapLibre (web/dist) ◄── FastAPI: JSON API, vector tiles, asset proxy ◄┘
```

## Components

| Part | Where | Notes |
|---|---|---|
| Database | `db/migrations/*.sql`, container `naqsha-db` | PostgreSQL 16, PostGIS 3.4, 127.0.0.1:5470 only |
| API and web server | `backend/naqsha/api/` | FastAPI. JSON under `/api`, OpenAPI at `/api/docs`, vector tiles under `/tiles`, serves `web/dist` |
| Vector tiles | `api/tiles.py` | `ST_AsMVT` straight from PostGIS, cached on disk by dataset version, so a new version gets new tiles |
| Asset proxy | `api/proxy.py` | Terrain, glyphs and sprites fetched once and cached locally, so the browser only talks to this server (strict CSP) |
| Ingestion | `ingest/framework.py`, `ingest/connectors/`, `ingest/registry.py` | One connector per source. The registry is the code copy of the source list and syncs into `meta.*` |
| Geology and terrain | `ingest/connectors/minerals.py`, `/api/layer/{mineral,terrain,pegmatite}.geojson` | Mineral records, pegmatite fields and passes from one USGS report, drawn from GeoJSON with a legend and a filter (ADR-23) |
| Trade and transit | `ingest/connectors/trade.py`, `stat.trade_flow`, `/api/trade`, `/api/trade/{flow}` | GSIA's trade tables for one solar year, one stored row per row of a source table, all national (ADR-27) |
| Industry and mining | `ingest/connectors/industry.py` | Three national tables of the GSIA industry yearbook as values of `stat.observation` for Afghanistan |
| Funders' lists | `ingest/connectors/projects.py`, `org.project`, `/api/projects`, `/api/projects/{dataset_id}` | The World Bank's project list and ADB's IATI activity file, one stored row per record, with no place and no person (ADR-28) |
| Update engine | `ingest/scheduler.py` | Runs due datasets, one at a time, under a Postgres advisory lock |
| Derived statistics | `stats/derive.py` | Rates and densities computed from loaded values, each stating its formula and inputs |
| Search | `search/` | Folded names (Arabic/Persian letter forms, diacritics, transliteration keys) over places, indicators, features and organisations |
| Assistant | `assistant/engine.py` | Deterministic: finds place and indicator, queries the database, answers with citations. No language model |
| Web app | `web/src/` | React 19, MapLibre GL 5, PMTiles basemap, d3 scales for charts |
| Public copy | `deploy/vercel/`, `scripts/publish.sh`, `backend/naqsha/publish/`, `db/public/` | A read-only build on Vercel: static page, the API as one function, map tiles as static archives, a scrubbed database copy (ADR-20 to ADR-22). Replaced by loading a second database and swapping it in (ADR-24) |

## Database

| Schema | Tables | Purpose |
|---|---|---|
| `meta` | `source`, `dataset`, `dataset_version`, `ingestion_run`, `review_item`, `audit_log`, `row_history`, `admin_session` | Provenance, versions, runs, the review queue, every admin action, earlier rows of tables that are updated in place, and admin sessions |
| `geo` | `entity`, `entity_name`, `boundary`, `feature`, `network`, `area`, `event` | Admin hierarchy (national, province, district) with names in three languages and every known spelling. Boundaries per source. Points, lines, areas (IPC, pegmatite fields) and events (earthquakes, incidents) |
| `stat` | `indicator`, `observation`, `price`, `trade_flow`, views `v_obs`, `v_headline` | One row per value with period start and end, estimate type, confidence, verification status, method, boundary basis, publication date and dataset version. `trade_flow` (migration 010): one row per row of a national trade or transit table |
| `org` | `organization`, `presence`, `project` | Humanitarian partners by district and sector. `project` (migration 011): one row per record of a funder's list, national, with no geometry |

Rules enforced in the schema:
- **History of values.** An observation is never updated in place. A changed value inserts a new row and marks the old one `is_current = false, superseded_by = new id` (migration 003). A value a reviewer withdraws keeps its row with `withdrawn_at` and a reason (migration 007). A CHECK refuses a non-current row that has neither. A file is stored once per content hash, `UNIQUE (dataset_id, content_sha256)`.
- **History of everything else.** Places, names, boundaries, point features, IPC areas, events, organisations, partner presence, prices and indicator definitions are updated in place by their loaders. A trigger copies the row as it was into `meta.row_history` before every update or delete (migration 007). A new version stamp alone is not a change, and a loader that deletes rows and inserts identical ones in the same transaction leaves no history.
- **Who changed a row.** Each history row holds the dataset and version the old row came from, and the dataset and version whose load changed it (`changed_by_dataset_id`, `replaced_by_version_id`, migration 008). The two differ when one dataset changes another's row: OSM names set the Pashto name of a COD-AB place. A load names itself to the triggers with `set_config('naqsha.dataset_id', …, true)` and `naqsha.version_id` for the length of its transaction. A change made outside a load leaves `changed_by_dataset_id` empty, meaning not recorded.
- **Append-only logs.** `meta.row_history` and `meta.audit_log` refuse UPDATE, DELETE and TRUNCATE. The application role owns both tables, so this guards against mistakes, not against someone with database access.
- **Dates.** Publication date, period (start and end), ingestion time and verification time are separate columns. The UI shows them separately.
- **Status.** `verified`, `provisional` or `unverified` on every value and feature. The map draws provisional areas hatched and unverified areas dotted.
- **One published version per dataset.** On publish, earlier published versions become `superseded`. A partial unique index enforces it (migration 006).

## How a run works

`run_dataset(dataset_id, trigger)` in `ingest/framework.py`:

1. Take a per-dataset Postgres advisory lock. If another run of the same dataset holds it, return `busy`. A run still marked `running` for this dataset belongs to a process that died, and is closed as failed.
2. Fetch with the connector and hash the files. If the hash matches the current version, record `no_change` and stop. If it matches a version that was rejected, approved, or still waiting with open review items, also stop: the same file is not filed for review twice.
3. Copy the files to `data/raw/_versions/<dataset>/<hash>/` (once per hash) and insert a `dataset_version` with that path, the working path of each file, the hash, source URL, ETag and source modification time. Later downloads replace the working copies under `data/raw/`, never the archived ones.
4. In one transaction, load the files, then run checks: range, outliers, high-impact changes, source conflicts, values the dataset published before that the new file no longer has, and (OpenStreetMap layers) a sharp drop in size.
5. Publish only if the dataset is auto-publish, or this is its first load from the command line, and no critical finding was raised. Otherwise roll back the load, keep the version as `pending_review` and write review items. Publishing a version closes older versions of the same dataset that were still waiting, with a note.

### Review decisions

A note is required for every decision and lands in `audit_log`.

- **On a held version**, a decision is about the version. Rejecting any finding rejects the version and closes its other findings. Accepting the last open finding sets the version to `approved`.
- **`approved` is a state in the database, not a background job.** The API publishes it at once in a thread, and the scheduler publishes any approved version at the start of every tick, so a restart between the decision and the load loses nothing. Either way the archived files of that version are first put back at their working paths, and exactly those bytes are loaded.
- **A version without an archive** (loaded before 28 Nov 2026) is fetched again instead. If the bytes differ from the reviewed ones, nothing is published, the version is closed as `failed` with "source changed since review", and the new file is held on its next run.
- **An approval is checked against what is public now.** A version is reviewed against the data published at that time. If another version of the dataset was published in between, the approval run can meet critical changes or dropped values the reviewer never saw. It then publishes nothing, puts the version back to `pending_review` with only the new findings, and waits for a second decision.
- **An approved version that fails** is closed as `failed` with the error, so no worker retries it forever. This includes a failure before the load starts, such as an archive that cannot be restored.
- **One lock order everywhere:** dataset versions, then review items, then values. A decision locks the version before the item, and a publishing run locks the dataset's versions before it touches review items. Two decisions on one version, or a decision and a publish at the same moment, wait for each other instead of deadlocking.
- **`ingest --force` from the command line** publishes whatever the working copy holds, records the actor as `cli`, and closes the open notices of that version as decided by `cli`.

### Values a source drops

If a new file still covers an indicator, breakdown and period but no longer has a place that had a value there, the old value is not retired by the pipeline. A `missing_value` finding lists every such value (the screen shows the first 25). A whole period that disappears is a rolling window and is not flagged.

- **Withdraw values** marks them `withdrawn_at` with the reason. They leave the map and stay in each place's history, labelled as withdrawn. The public reason is a fixed sentence with the review number; the reviewer's note stays in the audit log.
- **Keep values** leaves them public. The same gap is not asked about again on later versions.
- **Each value is asked about once.** A new finding lists only values nobody has been asked about yet, however many there are.
- **The source can answer the question itself.** If a later file has one of the listed values again, the pipeline closes the open question. Whatever is still missing is asked about afresh. A question the pipeline closed counts as nobody's decision.
- **A withdrawal never removes a value the source confirmed after the question was asked.** It applies only to values last seen in a file before the question's date.
- **Derived values follow their inputs.** Each rebuild of the derived statistics withdraws a rate, total or density that it could no longer compute, with the reason "an input of this derived value was withdrawn or is no longer current".

### A layer that shrinks

A cut-short answer from a source looks like a deletion. If a reload of the OpenStreetMap infrastructure layer or of the OpenStreetMap names brings less than 70% of what is published, and at least 20 rows were published, the run raises a critical `anomaly` finding. The version is held even for an auto-publish layer, and a reviewer can still accept it.

### OpenStreetMap through Overpass

- The country is named by its area id, not looked up by tag, which the public servers answer much faster.
- Three public servers are tried in turn. A reply without an element list, or with a `remark` (the server's way of reporting a timeout or memory limit inside an HTTP 200), is treated as a failure, not as data.
- The infrastructure layer is nine queries. Each answer is kept in `data/cache/overpass/` for 12 hours, so a failed run is continued by the next one instead of started again. A run stops asking after three unanswered queries in a row.

### Points and the boundaries

- A stored point gets its district and province by point-in-polygon against the primary district boundaries. A point inside no district has no province: the OpenStreetMap extract reaches a few kilometres past the border, so most of these are in a neighbouring country. Such a point is not drawn, not counted and not returned by search.
- Border crossings are the exception. A post stands on the border itself and the boundary file draws that line a few metres to one side, so a crossing within 250 m of a district (`BORDER_POST_M`, `place_border_posts` in `ingest/connectors/osm.py`) is placed in the nearest one. Farther out it stays unplaced.

### Known limits of the history model

- **Row history starts on 29 Nov 2026.** Rows changed in place before migration 007 cannot be recovered from the database. The archived file of each version still allows an audit.
- **Road and river segments have no row history.** `geo.network` holds about 275,000 OpenStreetMap segments per load. OpenStreetMap keeps their history itself.
- **Archived files start on 28 Nov 2026.** Versions loaded before the archive existed point at working copies that later downloads may replace.
- **The missing-value check covers statistics only.** A point feature or event that disappears from a source is handled by its loader (marked not current, or removed with a history row), without a review question. Only a large loss in an OpenStreetMap layer is held (see "A layer that shrinks").
- **391 history rows written before migration 008 name the wrong source.** They record the Pashto names that `osm.names` version 41 set on COD-AB places, but say "codab.afg version 1 replaced by version 1" and have no `changed_by_dataset_id`. The log is append-only and was not rewritten. Rows written from 29 Nov 2026 05:43 UTC on are attributed correctly.
- **Indicator definitions written by the derived-statistics rebuild are not attributed.** The rebuild runs outside a load, so those history rows have an empty `changed_by_dataset_id`.

## Security

- The working copy binds to 127.0.0.1 only. Secrets live in `.env` (mode 600), never in the repository.
- Admin login checks an scrypt hash. The session cookie (HttpOnly, SameSite=Strict, 8 hours) is HMAC-signed and carries a random session id. The database stores only the SHA-256 of that id in `meta.admin_session`. Sign-out sets `revoked_at`, so a copied cookie stops working too. Every admin write also needs the `x-naqsha: 1` header (CSRF guard). The signature is compared as bytes, so a cookie with non-ASCII text counts as not signed in instead of causing a server error.
- The cookie is not marked `Secure` because the local server speaks plain HTTP. Behind HTTPS, set `secure=True` in `api/admin.py`.
- Rate limits per IP: login 8 per 5 minutes, ask 40 per minute, export 30 per minute, API 900 per minute, tiles 6,000, terrain 3,000, glyphs 600 and sprites 120 per minute.
- The asset proxy serves each file under one address (ADR-26): plain numbers for terrain, the four fonts the map style names, glyph blocks of 256, five sprite names. It checks that every cached path stays inside its cache folder. Empty vector tiles are kept in memory only, so requests outside Afghanistan cannot fill the disk.
- A GET under `/api`, `/terrain`, `/glyphs` or `/sprites` with a query parameter its route does not read gets 400 (`api/security.py`, `declared_query_only`).
- CSP is `default-src 'self'` with no third-party origins. `'wasm-unsafe-eval'` is allowed only so the RTL text shaper (WebAssembly) can compile.
- SQL uses bound parameters. The two places that build SQL from text (`tiles.LAYERS`, `public.POINT_SQL`) choose from fixed dictionaries keyed by a validated name.
- Sensitive sites are never stored. `ingest/sensitive.py` holds one rule for everything taken from OpenStreetMap: a tag list (substations, power lines, masts, military, police, intelligence, prisons, embassies and consulates) and words in English, Dari and Pashto that name such a site, read from every name key and from the operator, description and note keys. A point that matches is skipped. One that an earlier load stored is deleted, also when the new file is held for review; the deleted row stays in the append-only change log, which only a signed-in reviewer can list, without its geometry. A road or river with such a name keeps its line and loses the name. A government office with neither a name nor a stated kind is not stored. Settlements are judged by a shorter word list, because villages carry names such as Zandan (prison). The rule has limits: see "What the rule cannot do" below.
- Every OpenStreetMap load records the id of the rule it ran under (a hash of `sensitive.py`). When the rule changes, `ingest/reapply.py` loads each published file again from its archived copy and rebuilds the basemap. It runs when the scheduler starts.
- The basemap is a Protomaps extract of OpenStreetMap. The API serves a filtered copy, `data/build/basemap-public.pmtiles`, never the downloaded file: no points-of-interest layer, no military or airfield areas, no runways or taxiways, no place label or building the rule matches, and no such name or other text on a road or river (ADR-19). The style leaves the same layers undrawn, so another archive would not show them either.
- The public feature endpoint serves current rows only. Cached vector tiles of a layer's earlier versions are deleted when the first tile of a new version is written.
- Point layers are limited to features inside Afghanistan.
- The public copy (https://afghanistan-statistics.vercel.app) runs the same API with `NAQSHA_PUBLIC=1`. In that mode the admin and tile-drawing routes are not registered, the API docs and schema are off, and the ingestion, command-line and admin code is not in the deployed folder at all. Its database login can only read, and the database it reads holds no row history, audit log or sessions (ADR-20, ADR-22).
- Behind Vercel the caller's address is taken from `x-real-ip`, which the platform sets and overwrites. Locally that header is ignored, because any client could write it. The rate-limit table drops callers that have been quiet for five minutes once it holds 20,000 of them, at most once every five seconds, so a flood of addresses can neither grow it without bound nor make every request scan it. An IPv6 caller is counted by its /64 network, because one subscriber holds a whole /64.
- The static page of the public copy carries the same five security headers as the API (`deploy/vercel/vercel.template.json`); a unit test compares the two.
- *Added on 29 Nov 2026 (ADR-24, ADR-25):*
  - A request whose path or query holds a control character is answered 400 before any route sees it; the same in an assistant question is answered 422. Paths are logged with `%r`.
  - The asset proxy of the public copy writes nothing to disk. Terrain tiles are served to zoom 12, and above zoom 5 only inside a box around the country. The same limits hold locally.
  - On the public copy a successful GET under `/api/` may be kept by the CDN for five minutes (`s-maxage=300, stale-while-revalidate=600`); `/api/health` is never kept. A request that finds every database connection busy waits five seconds, then gets 503 with `Retry-After`.
  - `/api/feature/{id}` does not answer for a point with no province, as search and the counts already did not.
  - The deployed function is an allow-list of 11 files (`deploy/vercel/package.txt`). A unit test fails when the list and the modules the public app imports differ.
  - The reader's grants are a list of tables, and the scrub leaves less in the copy (amendment to ADR-22).
  - No stored value and no request header of the proxy carries the project's working name. The scrub refuses a copy whose statistics or registry do.
- *Added on 29 Nov 2026 (ADR-27, ADR-28):*
  - A funder's list is stored without a place and without a person. The loader never reads the contact block, the locations, the descriptions or the borrower of ADB's activity file, and asks the World Bank only for fields that hold none of them. The downloaded XML is deleted after reading; what is archived is a reduced copy.
  - The XML reader refuses a file over 64 MiB, a file that is not UTF-8, and a file that declares a document type or an entity. A test builds each case.
  - A record's link is shown only if it is an `https` address of the funder's own page pattern, and the page checks the scheme again before it makes a link.
  - The read-only login of the public copy is granted `stat.trade_flow` and `org.project`; both hold published rows only, because an unpublished load is rolled back.

### What the rule cannot do

A site that mappers neither tagged nor named for what it is cannot be recognised, and a word list is never complete. The rule is therefore a floor, not a guarantee. If you find such a site on the map, in the API or in the tiles, report it privately (see [SECURITY.md](../SECURITY.md)); please do not describe it in a public issue.

Elements that were checked by hand and left out are not listed in the source code. Each working copy keeps its own list in `data/review/osm_infra_reviewed.json`, which is never committed (`ingest/connectors/osm.py`).

## Decisions

Each line is a decision that shapes the code, in the order it was taken (28 Nov to 3 Dec 2026). The number is the one used in code comments and tests.

| No. | Decision |
|---|---|
| ADR-1 | One PostgreSQL + PostGIS database for everything. |
| ADR-2 | Vector tiles come from PostGIS at request time and are cached by dataset version. |
| ADR-3 | The basemap is a single PMTiles extract served by the API. |
| ADR-4 | Competing sources stay side by side. A default is chosen by rule: the highest source tier, then the newest period. Every alternative stays one click away, and a conflict above a threshold becomes a review item. |
| ADR-5 | The assistant is deterministic. It uses no language model. |
| ADR-6 | Official and spatial data pass a human review gate. Only feeds publish themselves. |
| ADR-7 | COD-AB v04 is the reference geography. |
| ADR-8 | A modular monolith in Python, with a React front end. |
| ADR-9 | On a Mac the two services run under launchd (`deploy/launchd/`). On a server the same script runs under systemd or in a container. |
| ADR-10 | Row history is written by database triggers: one generic trigger per table copies the previous row to `meta.row_history`. |
| ADR-11 | An approval is a state of a version that any worker can publish. Publishing restores the archived files, so what is loaded is what was reviewed. |
| ADR-12 | Only a reviewer retires a value that a source dropped. The pipeline asks one question per gap; a withdrawn value keeps its row and is labelled. |
| ADR-13 | Pashto display names come from OpenStreetMap where a unit matches by name and location, and are marked with their origin. A Pashto name from any other dataset is never replaced. |
| ADR-14 | A load names itself to the history triggers through transaction settings. |
| ADR-15 | An approval that meets a changed baseline is held again, with only the new findings. |
| ADR-16 | One lock order everywhere: versions, then review items, then values. |
| ADR-17 | A derived value is withdrawn when it can no longer be computed. |
| ADR-18 | Sensitive sites are recognised by tag and by name in three languages, are never stored, and are deleted if an earlier load stored them (`ingest/sensitive.py`). |
| ADR-19 | The basemap that is served is a filtered copy of the downloaded one (`ingest/basemap.py`). The downloaded file is never served. |
| ADR-20 | The public copy is the same code in a read-only mode: no admin routes, no tile drawing, no ingestion code in the deployed folder. |
| ADR-21 | The map tiles of the public copy are static archives, one per layer, each named after a hash of its contents (`publish/tile_archives.py`). |
| ADR-22 | The public database is a scrubbed copy, read through a login that can only read named tables. Row history, the audit log and admin sessions never leave the working copy (`db/public/`). |
| ADR-23 | New subjects go into the tables that exist. A mineral record keeps the words of its source. |
| ADR-24 | The public database is replaced by loading a second one beside it and swapping the two names in one transaction. A swap that fails changes nothing. |
| ADR-25 | A note or method text may be corrected in place; the value under it may not. Each rewording is counted and written to the audit log. |
| ADR-26 | An answer the CDN may keep has exactly one address. A request with a query parameter its route does not read gets 400. |
| ADR-27 | Trade and transit rows get a table of their own and stay national, because the source has no trade by province. |
| ADR-28 | A funder's list is stored record by record, with the funder's own status, no place and no person. |
| ADR-29 | A source too large to keep is read in part, and only what is loaded is kept. |
| ADR-30 | The coverage page counts what is held and fills nothing in. |
| ADR-31 | Layers draw in a fixed order: points over lines over areas. A reader changes opacity, not order. |
| ADR-34 | A label may be corrected in place like a note; an interval may not. A statistic a loader stops producing is asked about. |
