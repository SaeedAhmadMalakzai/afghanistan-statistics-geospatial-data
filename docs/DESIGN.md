# Design

## Direction as built

The look is a working cartographic tool, not a marketing page. On a desktop the window is split in two: the data panel takes just under half of it (48%, at most 800 px, never under 372 px) and the map takes the rest (never under 400 px). The line between them can be dragged, or moved with the arrow keys, and the width is kept for the next visit; a double click or Enter returns to the default. A statistic, a place, a comparison, a point and an answer all open in the same panel, with a Back bar.

The panel measures itself (a CSS container, `side`), so its content follows the divider as well as the window. From 560 px the start links and a place's "At a glance" stand in three columns, a topic's key figures two to a row, and its charts side by side. From 600 px the statistic view puts the ranking beside the controls and the key, so the list and the map are read together. Under 560 px everything is one column, as on a phone. The numbers are in `web/src/panelWidth.ts` and in the `--side` rule of `web/src/styles.css`; change both together.

- **Ground and ink.** White paper (`--paper #fff`), a cool grey field (`--field #f2f4f5`) and near-black ink (`--ink #12171c`) with three lighter steps for secondary text. No cream, no warm paper.
- **One accent.** Deep teal `#0b5d5b`, used for links, focus rings, the selected state and the single-series chart line. Everything else is ink or the data's own colour.
- **Data colour.** Choropleths use quantile classes on one teal ramp. Indicators marked higher-is-worse use a red ramp. IPC uses the official IPC phase colours, and turning it on hides the choropleth so two scales never mix.
- **Provenance is visible.** Provisional areas are hatched and unverified areas dotted, on the map and in the legend. Every value carries a source chip: a five-bar tier mark, the short publisher name, the period and the status. The chip opens the full record.
- **Relief.** Hillshade under the basemap. A faint shadow-only hillshade over the choropleth keeps mountains readable through the colours. "Flat" removes both for exact colours, and "3D" tilts into the Hindu Kush with real terrain.
- **Type.** Archivo (variable width axis) for Latin and Vazirmatn for Dari and Pashto, both SIL OFL and self-hosted. Numbers use tabular figures.
- **The legend as a strip plot.** Above the colour scale, every province or district is a mark at its value. Hovering a mark highlights the unit on the map, so the distribution and the classes are read together.
- **Languages.** English, Dari and Pashto. RTL mirrors the layout with logical properties, and map labels are shaped with the MapLibre RTL plugin. Protomaps has no Pashto names, so Pashto mode uses Dari basemap labels. Our own province and district labels fall back from Pashto to Dari to English.

## Rules for future changes

- No gradients, glass, card grids, boxed sections or round icon chips. Separate with whitespace and hairline rules (`--rule`, `--rule-2`).
- The data is never one narrow strip beside an oversized map. That layout was tried and dropped on 3 Dec 2026: at 1440 px the panel was 372 px wide and the map 1,068 px, and the data could not be read comfortably. Anything added to the panel is laid out for the roomy width and for the narrow one, and looked at in both.
- No CSS columns (`columns`) around anything that holds a source chip. A record that opens from inside a column is cut in pieces. Use a grid.
- No `·` meta strings, all-caps eyebrows or decorative numbering. Write metadata as plain phrases with commas.
- Text is always a text colour. A coloured swatch next to it carries the identity.
- Status colours (hatch, dots, severity) are never reused as series colours.
- Every interactive control has a visible focus ring and an accessible name, and is at least 24 px tall (measured on 29 Nov 2026 on the map, a place page, Sources and Admin at 1440 px and 390 px). Links inside a sentence are exempt. Every page starts with a skip link, and tabs and option groups answer to the arrow keys, Home and End (left and right swap in Dari and Pashto).
- `prefers-reduced-motion` stops the pin pulse and map easing, and `forced-colors` adds borders back to chips and toggles.
- Look at every change at 1440 px and 390 px. For the panel, look at 1280 px and 1024 px too: 1280 is just over the two-column width and 1024 is under the roomy one.

## Phone layout

Under 760 px the map fills the screen and the panel becomes a bottom sheet with three heights (a strip, half, nearly full). One row on top holds the mark, the search box and the menu. There is no divider, and the panel's content is one column. Zoom buttons are hidden (pinch instead).
