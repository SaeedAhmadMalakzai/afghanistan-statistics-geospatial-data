# Afghanistan Statistics and Geospatial Data

https://afghanistan-statistics.vercel.app
Developed by Saeed Malakzai

A plain description of the site and what is in it. The numbers were counted on 3 Dec 2026 on the working copy, after the data-accuracy pass of 30 Nov to 3 Dec 2026. That pass is not on the public site yet: the public site shows the data of 30 Nov 2026 and the counts of that day (42,699 values, 202 indicators, 35,036 points).

Everything below is on the working copy. The public site has all of it except the corrections of the data-accuracy pass, which wait for the next publication. The geology and terrain records, the rivers, basins and land cover, the trade tables, the funders' lists, the new crop, industry and province tables, and the Compare and Coverage views were added on 29 Nov 2026 and published on 30 Nov 2026.

## What it is

A website that puts Afghanistan's public statistics and maps in one place. You open a map of the country, pick a topic, and see the figure for every province or district. Every figure names its publisher, its dataset, the period it covers and whether it has been verified. The site works in English, Dari and Pashto. It is an independent project, not a government website.

## What it includes

### 1. Geography

- 34 provinces and 457 districts, with boundaries from UN OCHA.
- Names in English and Dari for all of them. Pashto names for every province and for 356 districts.
- The 2014 district boundaries as an extra layer, to compare with today's.

### 2. Statistics: 211 indicators, 43,846 values, 44 datasets, 20 publishers

- **Population (18):** total, male and female, urban and rural, settled and nomadic (Kuchi), households and household size, children and older people, density, growth, birth and death rates. Three population totals disagree: GSIA says 37.19 million, the Data Working Group 50.49 million, the World Bank 43.84 million. The site shows all three side by side and never merges them. GSIA's national total, female, male and household figures include the 1.5 million nomads; its province, district, rural and urban figures count the settled population only. So the national urban share is 26.3 percent of everyone and 27.4 percent of the settled. GSIA's national households (4,791,154) are not the sum of its provinces (4,901,216); both are kept as published. The Data Working Group's age and sex figures are regional averages applied to each district, and its "urban" means 66 towns picked from built-up land and density.
- **Health (27):** hospitals, health centres, beds, doctors, pharmacies, laboratories, child and maternal mortality, life expectancy, vaccination, births in a health facility. GSIA's province figures for hospitals, health centres, beds, doctors and laboratories count the Ministry of Public Health only (174 of the 792 hospitals the yearbook lists nationally), and their names say so. Five national series from its table 6-2 (2022-23 to 2024-25) add the other ministries and private providers: hospitals, laboratories and pharmacies (government and private), beds in government hospitals, and doctors of all ministries. The World Bank's maternal mortality ratio is a modelled estimate. DHS 2015 province mortality rates cover the ten years before the survey; the national ten-year rate is the one to compare them with. The 68 older province rows labelled "2015" stay public until the owner decides on them.
- **Economy (14):** GDP, GDP per person, growth, inflation, exports and imports, exchange rate, aid received, unemployment, poverty.
- **Education (13):** schools, students, teachers, girls' share of students, students per teacher, literacy of men and women, primary enrolment. Students and teachers are government and private together, and the "public" part is government schools. The girls' share and students per teacher are for government schools only.
- **Agriculture (5):** wheat production and area, irrigated share, fruit production, farm land.
- **Agriculture by province (21 more):** for 2025-26, from the GSIA agriculture yearbook: production and area of barley, rice, maize, cotton, saffron and soybean; of potato, onion, tomato, carrot, eggplant and okra; of beans, mung beans and peas; of melon, watermelon and cucumber; the area of the five major fruits; agricultural cooperatives and their members. Cotton is given for the 18 provinces that grow it. Cotton and the cooperative tables also give 2023-24 and 2024-25 by province. For the country as a whole, wheat, rice, barley, maize, pulses, potato, onion, grape and almond, and the areas of apple, peach, melon and watermelon, also have 2023-24 and 2024-25. Where a province's production and area are far from the median province for that crop, the note says so and the values stay as printed.
- **Mining and industry (21), for the country as a whole:** the quantity extracted of 18 minerals and the value of mining output, for 2023-24 to 2025-26; the production value of private industry and the number of companies by branch, counting only the companies that reported to GSIA. These are output figures, not a list of mines or factories.
- **Farm figures for the country only (39 more):** agricultural area and its parts, pasture, permanent crops, all cereals, millet, sugar crops, oil seeds, walnut, apricot, the cereal balance of 2025-26, and the yields of 20 crops. For peas, mung beans and onion the yield table and production divided by area disagree: the table's figure is shown as printed, and the difference waits in the review queue. The yearbook's table of animals treated (eight kinds, 2023-24 to 2025-26) is stored by kind but not yet listed, because the table gives no total and the site lists only indicators that have one.
- **Trade and transit (5, with 12,602 table rows under them):** exports, imports, duty-free imports and re-exports of 2025-26 by commodity and by country, and goods in transit by commodity, country and customs post. From GSIA's own tables, for the country only: the source has no trade by province.
- **Funders' lists (2, with 245 records under them):** the World Bank's 196 projects and ADB's 49 grants and loans for Afghanistan, each with the funder's own status, dates, amount and agency, and a link to the funder's page. They are financing records. A status does not say that anything was built, and nothing of them is on the map.
- **Land and terrain (14):** for every district and province, the land cover of 2021 from ESA WorldCover at 10 m (the share of each of the ten classes found in the country, and the area of cropland and of built-up land) and the mean elevation from the terrain model; for every province, the length of the canals mapped in OpenStreetMap. WorldCover's cropland is annual crops in one year, not GSIA's agricultural area, and a mean elevation is not the highest or lowest point.
- **Telecom and post (8):** internet use, mobile subscriptions, households with a phone, a radio or a television; and, by province from GSIA, fixed telephone lines for 2023-24 to 2025-26, and post offices and postal revenue for 2024-25 and 2025-26, with national figures of both for 2023-24.
- **Organisations (4):** humanitarian partners by district (OCHA); and, from GSIA by province, active NGOs as the Ministry of Economy counts them (each NGO in one province, apparently where it is based, not where it works) for 2023-24 to 2025-26, and their development projects and what the projects spent for 2025-26. The spending total is the yearbook's own Total column, which leaves out some sectors in 28 provinces (US$268,931,865 nationally, against US$277,983,197 for the sectors added up).
- **Smaller topics:** water and sanitation (4), energy (3), transport (3), displacement (5: displaced people inside the country, refugees, returned refugees, asylum-seekers, and other people in need of international protection), natural hazards (3), forest area (1), food insecurity (1).

### 3. Places: 33,688 points

- 2,089 education facilities: 1,963 schools, 75 universities, 38 colleges, 10 kindergartens, 3 other. A building on the grounds of a mapped school is not counted again.
- 561 health facilities: 221 hospitals, 161 clinics, 85 pharmacies, 39 dentists, 30 laboratories.
- 9,866 named places. The 35 cities, 289 towns and 3,241 villages are drawn on the map. The 6,301 hamlets and single dwellings are found by search.
- 457 provincial and district centres.
- 140 food markets with their prices.
- 52 airports.
- 871 marketplaces, 307 government offices, 76 mosques, 42 border crossings, 36 dams, 5 power plants.
- The records of part 4: 988 minerals, 197 passes, 17,925 named landforms and 76 water bodies.

### 4. Geology and terrain

- 988 mineral records from the USGS and the Afghanistan Geological Survey, published in 2007 from older surveys: copper (210), industrial minerals (179), tin and tungsten (90), gold (86), iron (74), stone and building materials (59), lead and zinc (58), lithium and other rare metals (52), coal (48), mercury (32), gemstones (32), oil and gas (25), chromite (17), other metals (10), peat (9), bauxite (7).
- Each record keeps the class its source gives it: 520 occurrences, 233 showings, 138 small deposits, 6 medium, 9 large, 82 with no class. Every province has records.
- This is not a list of working mines, and no class is a reserve estimate. Where the source quotes a tonnage or grade (81 records), the site shows it as the source's own words. The 2007 table keeps 26 characters of each figure, so 57 figures that reach or nearly reach that width are marked as possibly cut.
- 23 pegmatite fields, drawn as areas.
- 197 mountain passes.
- 17,925 named landforms from the GeoNames gazetteer: 12,851 mountains, 1,460 hills, 1,044 ranges, 816 plains, 600 valleys, 515 ridges, 433 peaks, 144 gorges, 30 depressions, 26 deserts and 6 plateaus. A range or a plain is one point with its name, not an outline. The gazetteer's own height is kept apart from the terrain model's height at the point. A gazetteer height below 150 m or above 7,600 m is kept but not shown as the height: today that is one place, Shin Ghar, at 3 m.
- 76 lakes, reservoirs and glaciers from the same gazetteer. The landforms and water bodies are marked provisional.

### 5. Roads, rivers and areas

- 254,151 road segments (239,522 km).
- 20,759 rivers, streams and canals from OpenStreetMap (68,938 km). The 5,222 canals (5,279 km) have a layer of their own; many irrigation canals are not mapped.
- 31,821 river reaches (158,951 km) and 145 basins (17 river basins and 128 sub-basins) from HydroATLAS. A reach is where water would run on the elevation model, and its discharge is a long-term model average, not a gauge reading. 2,902 reaches carry the name of the OpenStreetMap river they follow. The source keeps a stream with at least 10 km2 upstream or an average flow of 0.1 m3/s, so 257 headwater reaches have less than 10 km2 upstream. On the map a reach or a basin can be traced upstream and downstream.
- Food insecurity areas from FEWS NET, starting October 2026, from the map of the current situation only. A district's "worst" phase is the highest phase that covers at least 1 percent of it, not counting strips less than 2 km wide.
- Hillshade and 3D terrain.

### 6. Events, prices and organisations

- 8,371 earthquakes in a box around the country, 4,930 of them inside Afghanistan: magnitude 4.0 and above since 1990. The site also asks USGS for smaller ones from the last 30 days, but USGS listed none below magnitude 4 for this region in the files of November 2026. Every province and district has a count; 0 means USGS has recorded no such epicentre there since 1990.
- 798 natural disaster incidents, January 2025 to August 2026. One flood has no province or district: it counts only in the national total and has no point on the map.
- 45,737 food price records from WFP. 598 prices of 2000 to 2002 are in old afghanis, which WFP labels AFN; they are stored as AFA and never charted or compared with AFN.
- 283 humanitarian organisations and the provinces where they work.

### 7. What a visitor can do

- Colour the map by any indicator, by province or by district, with a ranking beside it.
- Step through the periods of a statistic on the map with a time slider, where one source gives several. Another source is picked from the list and never joined into the same run.
- Open a page for any province or district: its figures, their history and their sources.
- Compare two places side by side: every statistic either of them has, each value with its own source and period, marked where the two come from different sources or periods. A comparison has its own address and can be shared.
- Open the Coverage page: what is held for each subject and each place, and which statistics do not cover every place, are more than five years old, hold provisional figures, have several sources or an open disagreement. It counts what is there and fills no gap.
- Search in three languages for places, facilities, indicators, organisations and minerals: "copper", "مس" or "سره زر" lists the mineral records, deposits first.
- Ask a question in plain words, such as "population of Herat" or "compare Kabul and Kandahar". The answer is read from the database and comes with its source. No AI model writes it, so it cannot make up a number.
- Download any indicator as a CSV file. The source is in the file.
- Turn layers on and off, in groups: roads, rivers, canals, river reaches and basins, health, education, markets, airports, places, mineral records (with a filter by commodity and a "deposits only" switch), pegmatite fields, passes, landforms, water bodies, earthquakes, disasters, food insecurity. The statistic and the filled areas (food insecurity, pegmatite fields) have an opacity control, and layers draw in a fixed order, points over lines over areas, so no layer hides a point or a boundary.
- Read the Sources page. It lists every publisher and dataset, the licence, and the date it was last checked.
- Open it on a phone. Dari and Pashto are laid out right to left.

### 8. Where the data comes from

GSIA (the national statistics authority), UN OCHA, the World Bank (its indicators and its project list), the Asian Development Bank, the DHS Program, IOM, UNHCR, WFP, FEWS NET, USGS (earthquakes, and the mineral database it prepared with the Afghanistan Geological Survey), the Afghanistan Data Working Group, WorldPop, geoBoundaries, OpenStreetMap, GeoNames, HydroATLAS, ESA WorldCover and the Terrain Tiles on AWS.

### 9. How it is kept honest and safe

- When a source changes a figure, the old value is kept. The history of every figure can be seen. When only the wording or the labels of a figure are corrected (its notes, period dates, kind of estimate or boundary), the figure keeps its place in the history and the earlier wording is kept in the private audit log.
- A changed file waits in a review queue before it is published.
- Military, police, intelligence, prison and embassy sites are left out. So are substations, power lines and masts, and GSIA's counts of antennas and towers by province.
- The same rule reads the names of mountains, lakes and other natural features. It left out 42 of them.
- Airports and border crossings are shown, also where OpenStreetMap maps military land around them.
- The review queue, the audit log and the change history are in a private admin area. They are not on the public site.

### 10. How it is built

PostgreSQL with PostGIS, Python (FastAPI), React and MapLibre. The public site runs on Vercel and its database on Neon. The code is open source under the MIT licence: https://github.com/SaeedAhmadMalakzai/afghanistan-statistics-geospatial-data

## Not in it yet

- Data from the ministries themselves: Public Health, Education, Finance, Mines and the others. Only the GSIA yearbooks are loaded.
- WHO, FAO, UNESCO and UNICEF figures. The Sources page lists 25 more publishers whose data is not loaded.
- Climate and rainfall, working mines and mining licences, customs revenue, elections. Factories, city master plans, mining licences and crops by district have no open source yet and wait for files.
- Some GSIA tables: vehicles, air transport and telephone numbers; state enterprises, development projects by ministry and registered companies; the industry yearbook's product tables; vaccines produced and plant protection, the national cooperative table and most of the table of fruit, oil seed and vegetable areas from the agriculture yearbook (the national areas of apple, peach, melon and watermelon for 2023-24 and 2024-25 are read); and the first-quarter bulletin, whose quarter has no dates.
- Projects on the map, and projects of any funder other than the World Bank and ADB. Trade by province: no source gives it.
- Two years side by side in one view. The time slider steps through them on the map instead.
- Dark mode, user accounts, a public API with documentation.
- Pashto names for 101 districts. The Dari and Pashto wording is a draft and no native speaker has reviewed it.
- Automatic updates of the public site. It shows the data as it was on the day it was last published.
