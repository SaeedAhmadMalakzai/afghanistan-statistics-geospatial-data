# Roadmap

What is live, what is open, and where help is most useful. The counts are in the [README](../README.md).

## Live

- 211 statistics with 43,846 values from 44 datasets and 20 sources, for the country, 34 provinces and 457 districts.
- Map layers for health, education, markets, airports, settlements, roads, waterways, rivers and basins, minerals, mountain passes, land cover, earthquakes, disaster incidents and food-insecurity areas.
- Trade and transit tables, and the project lists of two funders.
- English, Dari and Pashto, with a right-to-left layout.
- A review step before official and spatial data is published, with a history of every changed value.
- The public site, republished from the working copy on 3 Dec 2026.

## Open

Language

1. Review of all Dari and Pashto interface text by native speakers. Both are drafts.
2. Pashto names for the 101 provinces and districts that have none yet. The other 390 are volunteer spellings from OpenStreetMap and should be checked too.

Data

3. National series from WHO GHO, FAOSTAT and UNESCO UIS. All three have an API.
4. UNICEF MICS 2022-23 provincial tables, entered from the report and reviewed by hand.
5. A built-up area layer from JRC GHSL.
6. The ninth step of the expansion plan ([EXPANSION.md](EXPANSION.md)): subjects whose files have not been obtained yet.
7. Ministries are listed as sources, but none of them publishes a file that could be loaded. If you know of one, open a "Suggest a dataset" issue.

Site

8. A check with a screen reader, and in Safari and Firefox. So far the site was checked in Chrome only.
9. Dark mode, built from the same colour tokens.
10. Move to MapLibre GL 6 and repeat the browser checks.
11. Refresh the public site on a schedule. Today it changes only when someone publishes by hand.

Running it

12. Nightly backups of the working database to another place, a rehearsed restore, and an uptime check.
13. A container image, so the working copy can run on a server and not only on a Mac.
14. Build the basemap from an OpenStreetMap download with the project's own layer rules. Today a downloaded basemap is filtered before it is served.

## Not planned

- Data that no publisher has released openly. The site does not estimate, scrape private systems or fill gaps.
- Locations of the kinds the sensitive-site rule excludes.
