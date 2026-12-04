"""Source and dataset registry.

Every source the research phase looked at is listed here, including sources
that could not be used, so the registry doubles as the source inventory.
`accessed_status` records what actually happened when the source was probed
on 2026-11-28 (see docs/research/REPORT.md for the method):

  accessed           data downloaded and parsed by a connector
  reachable_no_data  site answered, but no machine-readable dataset was found
  unreachable        connection failed or timed out (TLS verification on)
  manual_only        data exists only in reports/PDFs that need manual extraction
  not_checked        listed for completeness, not probed in this phase

Tiers follow the brief: 1 Afghan government primary, 2 international
organisations, 3 academic/research, 4 verified open-source geographic data,
5 secondary sources needing verification. Tier is a starting point only:
connectors set confidence per record.
"""
from __future__ import annotations

PROBED = "2026-11-28"

SOURCES: list[dict] = [
    # ---------------------------------------------------------------- Tier 1
    dict(source_id="gsia", name="General Statistics and Information Authority (formerly NSIA)",
         organization="GSIA / اداره عمومی احصائیه و معلومات", tier=1,
         tier_rationale="National statistics office; publishes official population estimates and sector yearbooks.",
         homepage_url="https://gsia.gov.af", api_url="https://gsia.gov.af:8443/wp-json/wp/v2/",
         access_method="download", license="Not stated on site; public official statistics",
         update_frequency="Annual (population estimate, yearbooks)",
         terms_notes="robots.txt on :8443 allows /wp-content/uploads. Old domain nsia.gov.af fails TLS (certificate is for gsia.gov.af).",
         reliability_notes="Official estimates are projections from the 1979 census and the 2003-05 household listing; no census since 1979.",
         accessed_status="accessed"),
    dict(source_id="arazi", name="Afghanistan Land Authority (ARAZI)", organization="ARAZI", tier=1,
         tier_rationale="Government land authority; co-source of the 2026 administrative boundaries (via OCHA COD-AB).",
         homepage_url="https://arazi.gov.af", access_method="manual", accessed_status="not_checked",
         reliability_notes="Boundaries reach this platform through the OCHA COD-AB release, not directly."),
    *[dict(source_id=sid, name=name, organization=name, tier=1,
           tier_rationale="Afghan ministry or agency; primary source for its sector.",
           homepage_url=url, access_method=method, accessed_status=status, reliability_notes=note)
      for sid, name, url, method, status, note in [
          ("moph", "Ministry of Public Health", "https://moph.gov.af", "manual", "unreachable",
           "Timed out after 20 s on 2026-11-28. Facility statistics reach the platform via the GSIA Health Yearbook."),
          ("moe", "Ministry of Education", "https://moe.gov.af", "manual", "reachable_no_data",
           "Home page answers (HTTP 200). No school-level open dataset found; statistics via GSIA Education Yearbook."),
          ("mohe", "Ministry of Higher Education", "https://mohe.gov.af", "manual", "reachable_no_data",
           "Redirects (307). University statistics via GSIA Education Yearbook."),
          ("mail", "Ministry of Agriculture, Irrigation and Livestock", "https://mail.gov.af", "manual", "unreachable",
           "Timed out. Agriculture statistics via GSIA Agriculture Yearbook."),
          ("mew", "Ministry of Energy and Water", "https://mew.gov.af", "manual", "reachable_no_data",
           "Home page answers. No machine-readable water or energy dataset found."),
          ("momp", "Ministry of Mines and Petroleum", "https://momp.gov.af", "manual", "unreachable",
           "Timed out. Mineral occurrence data not available from this source."),
          ("mcit", "Ministry of Communications and IT", "https://mcit.gov.af", "manual", "reachable_no_data",
           "Home page answers. No coverage or subscription dataset published."),
          ("dab", "Da Afghanistan Bank", "https://dab.gov.af", "manual", "unreachable",
           "Timed out on 2026-11-28. Exchange-rate page could not be checked."),
          ("nepa", "National Environmental Protection Agency", "https://nepa.gov.af", "manual", "reachable_no_data",
           "Home page answers. No dataset found."),
          ("mopw", "Ministry of Public Works", "https://mopw.gov.af", "manual", "reachable_no_data",
           "Home page answers. No road inventory or condition dataset published."),
          ("moec", "Ministry of Economy (NGO Directorate at ngo.gov.af)", "https://ngo.gov.af", "manual", "reachable_no_data",
           "ngo.gov.af has a public NGO registry page (HTML). Not ingested in milestone 1."),
          ("mof", "Ministry of Finance", "https://mof.gov.af", "manual", "reachable_no_data",
           "Redirects (307). Budget documents are PDFs."),
          ("km", "Kabul Municipality", "https://km.gov.af", "manual", "reachable_no_data",
           "Home page answers. City plans at kmplan.km.gov.af not reviewed."),
      ]],
    # ---------------------------------------------------------------- Tier 2
    dict(source_id="ocha", name="UN OCHA Afghanistan via Humanitarian Data Exchange", organization="UN OCHA",
         tier=2, tier_rationale="Publishes the Common Operational Datasets endorsed for humanitarian use.",
         homepage_url="https://data.humdata.org/group/afg", api_url="https://data.humdata.org/api/3/action/",
         access_method="api", license="CC BY-IGO / CC BY (per dataset)", update_frequency="Per dataset",
         terms_notes="CKAN API, no key needed.", accessed_status="accessed"),
    dict(source_id="dwg", name="Afghanistan Data Working Group", organization="Humanitarian Data Working Group (OCHA-chaired)",
         tier=2, tier_rationale="Endorsed interim humanitarian planning population baseline (COD-PS).",
         homepage_url="https://data.humdata.org/dataset/cod-ps-afg", access_method="download", license="CC BY",
         update_frequency="Annual", accessed_status="accessed",
         reliability_notes="Interim planning estimate built from key-informant settlement assessments (ACVA) and modelling. Not a census."),
    dict(source_id="worldbank", name="World Bank World Development Indicators", organization="World Bank",
         tier=2, tier_rationale="Harmonised international time series with documented methods.",
         homepage_url="https://data.worldbank.org/country/AF", api_url="https://api.worldbank.org/v2/",
         access_method="api", license="CC BY 4.0", update_frequency="Quarterly database updates",
         accessed_status="accessed",
         reliability_notes="Population series come from UN World Population Prospects; many Afghanistan series stop in 2020-21."),
    dict(source_id="worldbank-projects", name="World Bank Projects and Operations", organization="World Bank",
         tier=2, tier_rationale="The funder's own record of the projects it finances.",
         homepage_url="https://projects.worldbank.org", api_url="https://search.worldbank.org/api/v2/projects",
         access_method="api", license="World Bank Terms of Use for Datasets (CC BY 4.0 unless a dataset says otherwise)",
         update_frequency="Continuous", accessed_status="accessed",
         reliability_notes="A record describes the Bank's financing. Its status is the status of that financing, not of works on the ground."),
    dict(source_id="adb", name="Asian Development Bank", organization="Asian Development Bank", tier=2,
         tier_rationale="UN agency or IFI.", homepage_url="https://data.adb.org", access_method="download",
         license="CC BY (as ADB states for its activity file in the IATI registry)", accessed_status="accessed",
         reliability_notes="The activity file (IATI) lists ADB's grants and loans with what ADB reports of each. "
                           "ADB's Key Indicators are national and are not loaded."),
    dict(source_id="dhs", name="The DHS Program (ICF, USAID-funded)", organization="ICF / The DHS Program",
         tier=2, tier_rationale="Nationally representative household survey with published sampling errors.",
         homepage_url="https://dhsprogram.com", api_url="https://api.dhsprogram.com/rest/dhs/",
         access_method="api", license="Indicator API: free with citation. Spatial Data Repository: ODbL",
         update_frequency="Per survey (Afghanistan: 2015 DHS only)", accessed_status="accessed",
         reliability_notes="2015 fieldwork. The survey was designed to give estimates for each of the 34 provinces, "
                           "but in Zabul it reached only a small part of the province."),
    dict(source_id="usgs", name="USGS Earthquake Hazards Program", organization="U.S. Geological Survey",
         tier=2, tier_rationale="Authoritative global seismic catalogue.",
         homepage_url="https://earthquake.usgs.gov", api_url="https://earthquake.usgs.gov/fdsnws/event/1/",
         access_method="api", license="Public domain", update_frequency="Real time", accessed_status="accessed"),
    dict(source_id="usgs-minerals", name="USGS Mineral Resources Program with the Afghanistan Geological Survey",
         organization="U.S. Geological Survey / Afghanistan Geological Survey", tier=2,
         tier_rationale="Government geological surveys; the published national compilation of mineral records.",
         homepage_url="https://pubs.usgs.gov/of/2007/1214/", access_method="download",
         license="Public domain (U.S. Government work); credit the U.S. Geological Survey",
         update_frequency="Not updated since 2007",
         terms_notes="Metadata: no access constraints; for use at a maximum scale of 1:250,000.",
         reliability_notes="Compiled in 2006-07 from Afghan and Soviet-era survey records. It records geology, not present "
                           "mining activity, licences or ownership. Its size classes are not reserve estimates.",
         accessed_status="accessed"),
    dict(source_id="iom", name="IOM Displacement Tracking Matrix", organization="International Organization for Migration",
         tier=2, tier_rationale="Operational displacement monitoring.", homepage_url="https://dtm.iom.int/afghanistan",
         access_method="download", license="See dataset terms (HDX 'Other')", update_frequency="Rounds, several per year",
         accessed_status="accessed"),
    dict(source_id="wfp", name="WFP VAM market monitoring", organization="World Food Programme",
         tier=2, tier_rationale="Market price monitoring with named markets and coordinates.",
         homepage_url="https://dataviz.vam.wfp.org", access_method="download", license="CC BY-IGO",
         update_frequency="Monthly", accessed_status="accessed"),
    dict(source_id="fewsnet", name="FEWS NET", organization="Famine Early Warning Systems Network",
         tier=2, tier_rationale="IPC-compatible food security classification.", homepage_url="https://fews.net",
         api_url="https://fdw.fews.net/api/", access_method="api", license="CC BY", update_frequency="Every 4 months",
         accessed_status="accessed"),
    dict(source_id="unhcr", name="UNHCR Refugee Data Finder", organization="UNHCR", tier=2,
         tier_rationale="Official refugee statistics.", api_url="https://api.unhcr.org/population/v1/",
         access_method="api", license="CC BY 4.0", accessed_status="accessed"),
    *[dict(source_id=sid, name=name, organization=name, tier=2, tier_rationale="UN agency or IFI.",
           homepage_url=url, access_method=method, accessed_status=status, reliability_notes=note)
      for sid, name, url, method, status, note in [
          ("who", "World Health Organization (GHO)", "https://www.who.int/data/gho", "api", "not_checked",
           "GHO OData API exists; national indicators. Listed on HDX (who-data-for-afg)."),
          ("unicef", "UNICEF (MICS 2022-23)", "https://mics.unicef.org", "manual", "manual_only",
           "MICS 2022-23 provincial tables are in the survey report; microdata needs registration."),
          ("unfpa", "UNFPA", "https://afghanistan.unfpa.org", "manual", "manual_only",
           "Long-term population projection 2017-2030 is a PDF report (used by the DWG)."),
          ("fao", "FAO / FAOSTAT", "https://www.fao.org/faostat", "api", "not_checked",
           "FAOSTAT API has national crop and land series. Not ingested in milestone 1."),
          ("imf", "International Monetary Fund", "https://data.imf.org", "api", "not_checked",
           "IMF has not published Afghanistan Article IV data since 2021."),
          ("ilo", "International Labour Organization (ILOSTAT)", "https://ilostat.ilo.org", "api", "not_checked", "Modelled national labour estimates."),
          ("unesco", "UNESCO Institute for Statistics", "https://uis.unesco.org", "api", "not_checked", "National education series."),
          ("undp", "UNDP", "https://www.undp.org/afghanistan", "manual", "manual_only", "Reports (PDF)."),
          ("hapi", "HDX Humanitarian API (HAPI)", "https://hapi.humdata.org", "api", "not_checked",
           "Requires an app identifier that encodes a contact email; not used to avoid sending personal data."),
      ]],
    # ---------------------------------------------------------------- Tier 3
    dict(source_id="worldpop", name="WorldPop", organization="University of Southampton", tier=3,
         tier_rationale="Peer-reviewed gridded population models.", homepage_url="https://www.worldpop.org",
         api_url="https://hub.worldpop.org/rest/data", access_method="api", license="CC BY 4.0",
         update_frequency="Releases (2000-2020 series)", accessed_status="accessed",
         reliability_notes="Modelled estimates, UN-adjusted variant used. Not counts."),
    dict(source_id="geoboundaries", name="geoBoundaries", organization="William & Mary geoLab", tier=3,
         tier_rationale="Academic boundary archive; Afghanistan layer is the AIMS/Esri 2014 set.",
         homepage_url="https://www.geoboundaries.org", api_url="https://www.geoboundaries.org/api/current/gbOpen/AFG/",
         access_method="api", license="Public domain (per geoBoundaries metadata)", accessed_status="accessed"),
    dict(source_id="jrc", name="EU JRC Global Human Settlement Layer", organization="European Commission JRC",
         tier=3, tier_rationale="Remote-sensing settlement model.", homepage_url="https://human-settlement.emergency.copernicus.eu",
         access_method="download", license="CC BY 4.0", accessed_status="not_checked"),
    # ---------------------------------------------------------------- Tier 4
    dict(source_id="osm", name="OpenStreetMap (via HOT exports and Overpass)", organization="OpenStreetMap contributors / HOT",
         tier=4, tier_rationale="Open crowdsourced geographic database; completeness varies by area.",
         homepage_url="https://www.openstreetmap.org", api_url="https://overpass-api.de/api/interpreter",
         access_method="api", license="ODbL 1.0", update_frequency="HOT exports weekly; OSM continuous",
         terms_notes="Overpass fair-use policy respected (few queries, cached).", accessed_status="accessed",
         reliability_notes="Features are provisional: mapped by volunteers, operating status unknown."),
    dict(source_id="protomaps", name="Protomaps basemap (OSM derived)", organization="Protomaps", tier=4,
         tier_rationale="Basemap tiles built from OSM.", homepage_url="https://protomaps.com",
         access_method="download", license="ODbL (data), BSD (style)", accessed_status="accessed"),
    dict(source_id="aws-terrain", name="Terrain Tiles on AWS (Mapzen terrarium)", organization="AWS Open Data / Mapzen",
         tier=4, tier_rationale="Composite global elevation tiles (SRTM and others).",
         homepage_url="https://registry.opendata.aws/terrain-tiles/", access_method="download",
         license="See attribution list (public domain and open sources)", accessed_status="accessed"),
    dict(source_id="geonames", name="GeoNames gazetteer", organization="GeoNames", tier=4,
         tier_rationale="Open gazetteer that merges national and international name lists; names and positions are "
                        "not surveyed by it.",
         homepage_url="https://www.geonames.org", access_method="download", license="CC BY 4.0",
         update_frequency="Country files rebuilt daily", accessed_status="accessed",
         reliability_notes="A name with one position: a mountain range or a plain is a single point. Many records "
                           "carry no elevation."),
    dict(source_id="hydroatlas", name="HydroATLAS (RiverATLAS and BasinATLAS)", organization="McGill University / WWF",
         tier=3, tier_rationale="Peer-reviewed global hydrography (Linke et al. 2019) on the HydroSHEDS river network and "
                                "basins, which were derived from the SRTM elevation model.",
         homepage_url="https://www.hydrosheds.org/hydroatlas", access_method="download", license="CC BY 4.0",
         update_frequency="Version 1.0, 2019; not updated since", accessed_status="accessed",
         reliability_notes="Modelled: rivers are where water would run on a 450 m elevation model, and discharge is a "
                           "long-term model average, not a gauge reading. Canals and diversions are not in it."),
    dict(source_id="esa-worldcover", name="ESA WorldCover", organization="European Space Agency / WorldCover consortium",
         tier=3, tier_rationale="Global land cover map made under an ESA contract by classifying Sentinel-1 and Sentinel-2 "
                                "images, with a published validation against a global reference sample.",
         homepage_url="https://esa-worldcover.org", access_method="download", license="CC BY 4.0",
         update_frequency="Maps for 2020 (v100) and 2021 (v200)", accessed_status="accessed",
         reliability_notes="A classification, not a survey: ESA's validation gives the 2021 map an overall accuracy of "
                           "76.7 percent worldwide, and some classes are mapped much better than others."),
]


def _ds(dataset_id, source_id, title, domain, connector, resolution, **kw):
    return dict(dataset_id=dataset_id, source_id=source_id, title=title, domain=domain,
                connector=connector, geographic_resolution=resolution, **kw)


_VALUE_TABLES = ("Three tables for the solar year: value in US dollars and quantity by commodity (HS code), value by "
                 "country, and value and quantity by country and commodity.")
_ROWS_AS_GIVEN = "Each row is kept as its table gives it, and the tables are not added to one another."
# dataset, title, file, methodology, caveat
_GSIA_TRADE = (
    ("gsia.exports", "Value of exports 2025-26", "Value-of-Exports2025-2026.xlsx",
     _VALUE_TABLES + " The commodity table groups its rows by sector.", _ROWS_AS_GIVEN),
    ("gsia.imports", "Value of imports 2025-26", "Value-of-Imports2025-2026.xlsx",
     _VALUE_TABLES + " The commodity table groups its rows by sector.",
     _ROWS_AS_GIVEN + " The file does not say whether its tables include the duty-free imports, which GSIA lists "
     "in a file of their own."),
    ("gsia.duty_free_imports", "Value of duty-free imports 2025-26", "Value-of-Duty-free-Imports2025-2026.xlsx",
     _VALUE_TABLES, _ROWS_AS_GIVEN + " The file does not say whether the imports tables already include these."),
    ("gsia.reexports", "Value of re-exports 2025-26", "Value-of-Re-Exports2025-2026.xlsx",
     "Three tables for the solar year: value in US dollars and quantity by commodity (HS code), value by producing "
     "country and country of destination, and value and quantity by both and commodity.",
     _ROWS_AS_GIVEN + " Tables 15 and 16 place US$86,162 under different destinations. Table 15 lists re-exports "
     "from Iran to Iran (US$12,547), from the United Arab Emirates to the United Arab Emirates (US$16,176) and from "
     "Uzbekistan to Uzbekistan (US$57,437). Table 16 has no rows for these and puts the goods under 'Other "
     "countries', so its 'Other countries' rows for these three producing countries add up to more than Table 15 "
     "says. Table 15 lists US$2 from other countries to Belgium; Table 16 prints that row with no destination, so "
     "here it falls under Bahrain."),
    ("gsia.transit", "Quantity of transit 2025-26", "Quantity-of-Transit2025-2026.xlsx",
     "Three tables for the solar year, in tonnes: by commodity (HS code), by commodity and the customs posts of "
     "entry and exit, and by commodity and the countries of origin and destination.",
     _ROWS_AS_GIVEN + " Tonnes only: the file gives no value for goods in transit."),
)

DATASETS: list[dict] = [
    _ds("codab.afg", "ocha", "Afghanistan subnational administrative boundaries (COD-AB v04)", "boundaries",
        "codab", "adm2", url="https://data.humdata.org/dataset/cod-ab-afg", format="GeoJSON+XLSX",
        license="CC BY-IGO", publication_date="2026-07-26", update_frequency="When boundaries change",
        methodology="Boundaries from the Afghanistan Land Authority (ARAZI) and GSIA, released by OCHA. 34 provinces, 457 Admin-2 units incl. provincial capitals and temporary districts. "
                    "Each capital and district centre point is filed under the district the file names for it, not under the outline it falls in. "
                    "The file's older name for a district is stored as another name of that district, except when the district was split from one that still exists: then it is the other district's name and is not stored. "
                    "Areas shown on this site are measured from the boundaries.",
        caveats="District list provided by the Ministry of Interior via MoFA for planning use. Boundaries are not an endorsement of any border. "
                "The file gives Pul-e-Khumri (AF0901) the Dari name بغلان مرکزی, which is the Dari name of its neighbour Baghlan-e-Markazi (AF0905). "
                "That name is not used for Pul-e-Khumri, so its English name is shown in its place. GSIA's 1405 population table writes it پلخمری. "
                "The file marks Kabul as the national capital and has no separate province capital point for Kabul, Kapisa, Maidan Wardak or Panjsher. It marks the centres of Kapisa, Maidan Wardak and Panjsher as district centres. "
                "Four district centres in the file (Achin, Pashtun Kot, Nahr-e-Shahi, Waza Zadran) lie just outside their own district's outline. "
                "The file's area column for provinces holds square metres, not square kilometres.",
        schedule_minutes=1440),
    _ds("codps.gazetteer", "ocha", "Afghanistan gazetteer with name variants (Aug 2026)", "boundaries",
        "codps_gazetteer", "adm2", url="https://data.humdata.org/dataset/cod-ps-afg", format="XLSX",
        license="CC BY", publication_date="2026-10-21",
        methodology="For each current district, the file gives an older name and pcode, and the spellings and pcodes that GSIA and ARAZI use. "
                    "When the older pcode belongs to another district that still exists, the district was split from it (57 districts). That district's name and pcode are recorded with the district, not stored as one of its names. "
                    "Any other older name is stored as a former name. Two districts that swapped pcodes (AF2506 and AF2507) keep the older pcode. "
                    "GSIA and ARAZI spellings are stored when they spell the district itself. ARAZI often gives a temporary district the name and pcode of the district it was split from; those names are left out. "
                    "A label such as 'Provincial Capital (Herat)' is stored as the name in brackets. "
                    'A label with a second name in quote marks, as in Provincial Capital (Khost "Matun"), gives both names. '
                    "Labels that only say a district is its province's centre, such as 'Kapisa Centre', are left out. "
                    "Also left out: a name that differs from the official one, or from another stored name, only in capital letters, spaces or punctuation; spreadsheet errors such as '#REF!'; and hidden format characters."),
    _ds("codps.pop2027", "dwg", "Interim population estimates 2027 (DWG, July 2026)", "population",
        "codps_pop", "adm2", url="https://data.humdata.org/dataset/cod-ps-afg", format="CSV",
        license="CC BY", publication_date="2026-10-21", temporal_coverage="2027",
        methodology="UNFPA 2017-2030 national projection, ACVA Round 3 settlement assessment (Nov-Dec 2025, ~63,000 settlements), modelled estimates for outlier districts (±15% rule), cross-border movement adjustment. Age/sex from WoAA 2026.",
        caveats="Interim planning estimate. Not a census. Not comparable with earlier estimates. "
                "Age and sex figures are not local: DWG took the shares from the Whole of Afghanistan Assessment 2026, "
                "a needs assessment and not a demographic survey, averaged them for each of 8 regions, and applied them "
                "to the rural and urban population of every district. Within a region, differences between districts "
                "come only from their mix of rural and urban people. Urban means 66 towns, cities and provincial "
                "capitals that DWG picked from 1 km² areas where built-up land is the main cover and density is over "
                "15 people per km² (the figure DWG gives). These are not official urban boundaries, so DWG's urban "
                "and rural figures are not comparable with GSIA's.",
        schedule_minutes=1440),
    _ds("gsia.pop1405", "gsia", "Estimated Population of Afghanistan 1405 (2026-27)", "population",
        "gsia_pop", "adm2", url="https://gsia.gov.af:8443/wp-content/uploads/2023/01/Estimated-Population-of-Afghanistan-2026.xlsx",
        format="XLSX", publication_date="2026-08-04", temporal_coverage="1403-1405 (2024-25 to 2026-27)",
        methodology="Official GSIA projection of settled population (rural/urban, sex) plus a fixed 1.5 million nomadic (Kuchi) population.",
        caveats="Projection; Afghanistan has not held a census since 1979. The national total, female, male and "
                "household figures include the 1.5 million nomadic (Kuchi) population. Province and district figures, "
                "and the national rural and urban figures, are settled population only: GSIA counts the nomads as "
                "neither rural nor urban. National female and male figures are from Table 4; for 2024-25, GSIA's "
                "Table 2 gives one more woman and one fewer man, and those values say so in a note. Households and "
                "average household size are from Table 76 (2026-27). GSIA works out households as population divided "
                "by average household size; the file holds fractions, and this site stores the whole number the table "
                "shows. Each province's household size in the file is a figure with one decimal, such as 6.9 for "
                "Kabul, multiplied by the same factor of about 1.0058. Provinces with the same one-decimal figure "
                "therefore have the same size: Kabul and Jawzjan, Kapisa and Ghazni, Parwan and Takhar, Laghman and "
                "Balkh, Baghlan and Ghor, Paktika and Kunduz, Samangan and Badghis, and Faryab and Farah. Badakhshan "
                "has the same size as the nomads. GSIA's national household figures are not the sum of its provinces. "
                "The 34 province figures add up to 4,901,216 households, or 7.28 people per household. GSIA's own "
                "total for the provinces is 4,592,052 households (7.77 people per household). That total plus the "
                "198,856 nomadic households comes to 4,790,908, which is 246 fewer than GSIA's national figure of "
                "4,791,154. The national household size of 7.76 is GSIA's own figure and does not follow from the "
                "provinces. These values are shown as GSIA published them. For Panjsher, Nuristan and Daykundi, GSIA "
                "notes that it has not yet officially received the urban areas, so their urban figure is 0 and all "
                "their people count as rural: 0 means none on record, not that there are no towns. Seven pairs of "
                "districts in "
                "different provinces have exactly the same figures in GSIA's district tables: Guldara (Kabul) and "
                "Rukha (Panjsher), Goshta (Nangarhar) and Sarkani (Kunar), Darah (Panjsher) and Eshkashem "
                "(Badakhshan), Abshar (Panjsher) and Wama (Nuristan), Yakawlang Dowm (Bamyan) and Dand-e-Patan "
                "(Paktya), Raghestan (Badakhshan) and Shortepa (Balkh), and Chesht-e-Sharif (Herat) and Chakhansur "
                "(Nimroz). GSIA's rural district figures take a limited set of values, so such matches can happen by "
                "chance, but they may also be copying errors. The values are shown as GSIA published them, and GSIA's "
                "province totals include them.",
        schedule_minutes=1440),
    _ds("gsia.health", "gsia", "Health Statistical Yearbook 2024-25", "health", "gsia_health", "adm1",
        url="https://gsia.gov.af:8443/wp-content/uploads/2022/12/Health-Statistical-Yearbook-2024-25-1.xlsx",
        format="XLSX", publication_date="2026-02-25", temporal_coverage="2022-23 to 2024-25",
        methodology="Administrative counts reported by the Ministry of Public Health to GSIA. The province tables "
                    "(6-3, 6-4, 6-6 and 6-8) count the ministry's own hospitals, beds, laboratories, health centres, "
                    "pharmacies and doctors, and private pharmacies. The national table 6-2 adds the facilities and "
                    "doctors of other ministries and administrations, and private hospitals, laboratories and "
                    "pharmacies.",
        caveats="The province figures cover the Ministry of Public Health only. Hospitals, beds, laboratories, health "
                "centres and doctors of other ministries and administrations, and private hospitals and laboratories, "
                "are not in them. The yearbook's national table 6-2 gives the wider totals for 2024-25: 792 hospitals "
                "(208 government, 584 private), 3,622 laboratories, 14,405 pharmacies, 14,808 beds in government "
                "hospitals and 9,296 doctors. These are shown as national figures of their own. Table 6-7 counts 457 "
                "comprehensive, 1,208 basic and 1,490 sub health centres for all ministries together. The yearbook "
                "gives two Ministry of Public Health doctor totals for 2024-25: 4,748 in table 6-8 and 8,078 in table "
                "6-7. Table 6-8 prints exactly the same doctor figures for 2022-23 as for 2023-24, in every "
                "province. The 2022-23 figures look like a copy, and each of them says so in its note. The pharmacy "
                "table's column of government pharmacies matches the Ministry of Public Health's own count (139 in "
                "2024-25), while table 6-2 counts 347 government pharmacies.",
        schedule_minutes=1440),
    _ds("gsia.education", "gsia", "Education Statistical Yearbook 2024-25", "education", "gsia_education", "adm1",
        url="https://gsia.gov.af:8443/wp-content/uploads/2022/12/Education-Statistical-Yearbook-_2024-25-1.xlsx",
        format="XLSX", publication_date="2025-11-19", temporal_coverage="2024-25",
        methodology="Administrative counts from the Ministry of Education to GSIA.",
        caveats="Schools, students and teachers: the total is the yearbook's Total column, government and private "
                "general education schools together. The 'public' breakdowns are government schools only. Students "
                "per teacher and the girls' share are computed for government schools only; the yearbook's own "
                "ratio table 4-10 also covers government schools only. Panjsher, Nuristan and Urozgan print a dash "
                "for private teachers, so no private teacher figure is stored for them.",
        schedule_minutes=1440),
    _ds("gsia.agriculture", "gsia", "Agriculture Statistical Yearbook 2025-26", "agriculture", "gsia_agriculture", "adm1",
        url="https://gsia.gov.af:8443/wp-content/uploads/2008/02/Agriculture-Statistical-Yearbook-Data_2025-26.xlsx",
        format="XLSX", publication_date="2026-10-31", temporal_coverage="2023-24 to 2025-26",
        methodology="Tables of the Ministry of Agriculture, Irrigation and Livestock (MAIL) reported to GSIA: crop "
                    "area and production by province, national tables by year of crop production, area and yield, "
                    "land use, the cereal balance sheet, active cooperatives and their members, and animals treated or "
                    "vaccinated. Each value carries the method of its own table.",
        caveats="The province tables are for 2025-26; the cotton and cooperative tables also give 2024-25 and "
                "2023-24 by province. The national tables by year add 2024-25 and 2023-24 for Afghanistan only. "
                "Some province figures of production and area are far apart for the crop, compared with the median "
                "province (half the provinces with a harvest give less, half more). For example, Kandahar has 9,000 "
                "tonnes of barley on 830 hectares and Samangan 347 tonnes of pomegranates on 2,044 hectares, where the "
                "median province has about 1.6 and 8.6 tonnes per hectare. Ghazni and Farah give about 100 tonnes of "
                "cucumber per hectare, against 14.5 for the median province; together they hold 63% of the country's "
                "cucumber production, so the national figure of 46 tonnes per hectare is high as well. These figures "
                "are shown as printed. The note on that crop's production and area, in every province, names such "
                "provinces and their figures. The national table of fruit areas "
                "gives apple 32,465 hectares for 2024-25 and 71,356 for 2025-26, and peach 9,000 and 14,827. The "
                "yearbook does not say whether what it covers changed, and the earlier years say so in their note. "
                "The animals treated are stored by kind, because the table gives no total; the site does not show them "
                "yet. Not loaded: the tables of vaccines produced and of plant protection, the national table of "
                "cooperative capital and land, and the table of fruit, oil seed and vegetable areas, except its "
                "earlier years of apple, peach, melon and watermelon.",
        schedule_minutes=1440),
    _ds("gsia.industry", "gsia", "Industry Statistical Yearbook 2025-26", "industry", "gsia_industry", "adm0",
        url="https://gsia.gov.af:8443/wp-content/uploads/2010/03/Industry-Yearbook-Data_-2025-26.xlsx",
        format="XLSX", publication_date="2026-10-31", temporal_coverage="2023-24 to 2025-26",
        methodology="National tables by year. Mining quantity and value from the Ministry of Mines and Petroleum, the Afghan Gas company and the coal companies of the north; private industry from the companies that reported to GSIA.",
        caveats="National figures only. The private-industry tables cover only the companies that gave their figures "
                "to GSIA, so a change between years is partly a change in who reported. The yearbook says production "
                "value rose because of better reporting and more companies giving data. Its value table (9-4) puts "
                "that rise in 1403 (2024-25), its quantity table (9-3) in 2025-26. The figures rose most in 2024-25: "
                "production value from 16,855 to 29,304 million afghanis, and the companies that reported from 560 to "
                "667. The mining value total of each year adds only the minerals that have a figure that year. "
                "2023-24 has no figure for crude oil, coal from the northern coal companies, rukham stone, lapis "
                "lazuli, emerald, talc and chromite. Lead and zinc, nephrite, fluorite and serpentine have a figure "
                "only in 2025-26, so the 2023-24 and 2024-25 totals both leave them out. Because of this, the totals "
                "of different years are not comparable; each total says what it lacks. The product tables (9-1 to "
                "9-4) are not loaded.",
        schedule_minutes=1440),
    _ds("gsia.communication", "gsia", "Communication and Transport Statistical Yearbook 2025-26", "telecom",
        "gsia_communication", "adm1",
        url="https://gsia.gov.af:8443/wp-content/uploads/2010/01/Communication-Transport_2025-26.xlsx",
        format="XLSX", publication_date="2026-10-31", temporal_coverage="2023-24 to 2025-26",
        methodology="Tables of the Ministry of Communication and Information Technology reported to GSIA: post "
                    "offices, postal revenue and government and private fixed telephone lines by province, and the "
                    "national number of post offices and postal revenue for 2023-24.",
        caveats="Only these three province tables are loaded, with the national 2023-24 figures of post offices "
                "(table 10-8) and postal revenue (table 10-10). Table 10-10 heads its third column 2024-25 a second "
                "time, but its figures are the province table's 2025-26 ones; that column is not loaded. The yearbook "
                "gives the same CDMA line count for 2023-24, 2024-25 and 2025-26 in every province, so it looks "
                "carried forward, and any change in the total comes from DIGF lines only. Table 10-12 calls the total "
                "fixed line and wireless, so the CDMA lines are probably wireless, not wired. The tables of operational "
                "antennas and erected towers are not loaded: the site's security rule keeps them out. The national "
                "tables of vehicles, air transport and telephone numbers are not loaded yet.",
        schedule_minutes=1440),
    _ds("gsia.ngos", "gsia", "Investment, Enterprises and NGOs Statistical Yearbook 2025-26", "organizations",
        "gsia_ngos", "adm1",
        url="https://gsia.gov.af:8443/wp-content/uploads/2018/12/Investment-Emirati-Enterprises-and-NGOs-2025-26.xlsx",
        format="XLSX", publication_date="2026-10-31", temporal_coverage="2023-24 to 2025-26",
        methodology="Province tables of the Ministry of Economy reported to GSIA: active domestic and international "
                    "NGOs, and the development projects of NGOs and what they spent, by sector.",
        caveats="Only the two NGO tables are loaded. Spending is what NGOs reported as spent, in US dollars; it is not "
                "a budget or a pledge. The NGO count puts each NGO in one province, apparently where it is based; "
                "the yearbook does not say. It is not the number of NGOs working in a province: Maidan Wardak and "
                "Paktika list no NGO in any year, yet NGOs reported 100 and 108 projects there in 2025-26, and Kabul "
                "lists 1,854 of the 2,639 NGOs but only 817 of the 6,224 projects. The spending total is the "
                "yearbook's own Total column, and in 28 provinces it is not the sum of the seven sectors printed "
                "beside it. From Kabul to Ghor it leaves out infrastructure and governance, from Daykundi to Nimroz "
                "emergency and governance, so it adds up only where those figures are zero: in Parwan, Panjsher, "
                "Nuristan, Sar-e-Pul, Ghor and Nimroz. A province's gap is its seven sector figures added up, minus its "
                "total. The largest are Herat (US$2,234,269), Kabul (US$1,760,889) and Nangarhar (US$993,451). The "
                "national total, US$268,931,865, is the sum of the province totals; the seven national sector figures "
                "add up to US$277,983,197. The note on the totals says this too. The project counts add up. The national tables of state enterprises, development projects by ministry "
                "and registered companies are not loaded yet.",
        schedule_minutes=1440),
    *(_ds(dataset_id, "gsia", title, "economy", "gsia_trade", "adm0",
          url=f"https://gsia.gov.af:8443/wp-content/uploads/2022/03/{file}", format="XLSX",
          publication_date="2026-06-17", temporal_coverage="2025-26", methodology=method,
          caveats="National figures only: the source has no trade by province. " + caveat, schedule_minutes=10080)
      for dataset_id, title, file, method, caveat in _GSIA_TRADE),
    _ds("wb.wdi", "worldbank", "World Development Indicators: Afghanistan", "economy", "worldbank", "adm0",
        url="https://api.worldbank.org/v2/country/AFG", format="JSON API", license="CC BY 4.0",
        temporal_coverage="1960-2025",
        caveats="National figures only. Maternal mortality, unemployment and women's labour force participation are "
                "modelled estimates, as the World Bank labels them. CO2 emissions per capita (EN.ATM.CO2E.PC) and "
                "refugees by origin (SM.POP.REFG.OR) are not loaded: the World Bank API no longer finds either series "
                "and says they may have been deleted or archived. Refugee figures come from UNHCR directly. A value "
                "that did not change since an earlier fetch keeps the version of that fetch.",
        schedule_minutes=1440, auto_publish=True),
    _ds("wb.projects", "worldbank-projects", "World Bank projects for Afghanistan", "economy", "wb_projects", "adm0",
        url="https://search.worldbank.org/api/v2/projects?format=json&countrycode_exact=AF", format="JSON API",
        license="World Bank Terms of Use for Datasets (CC BY 4.0 unless a dataset says otherwise)",
        temporal_coverage="Projects approved from 1964 on, and those not yet approved",
        methodology="The World Bank's own list of its projects for Afghanistan, read from its projects API: one record "
                    "per project with the status, the approval and closing dates, the total commitment in US dollars, "
                    "the sectors, the financing instrument and the implementing agency the list gives. The statuses "
                    "are the Bank's: Pipeline, Active, Closed, Dropped. A dropped project was never approved; its "
                    "amount, like a pipeline project's, is kept as proposed and not as a commitment.",
        caveats="National list: it has no coordinates, so nothing is drawn on the map. A status describes the Bank's "
                "financing, not works on the ground: Active does not say that anything is being built, and Closed "
                "does not say that it was finished. A zero amount in the list is treated as not given. Amounts of "
                "different records are not added together: additional financing is listed as a record of its own.",
        schedule_minutes=10080),
    _ds("adb.iati", "adb", "Asian Development Bank grants and loans for Afghanistan (IATI activity file)", "economy",
        "adb_iati", "adm0", url="https://www.adb.org/iati/iati-activities-af.xml", format="XML (IATI 2.03)",
        license="CC BY (as ADB states for this file in the IATI registry)",
        temporal_coverage="Grants and loans that started from 2005 on",
        methodology="ADB's activity file for Afghanistan: one record per grant or loan with the status, the planned "
                    "and actual dates, the commitment and the disbursements in US dollars, the sector codes (OECD "
                    "DAC) and the implementing agencies ADB reports. The commitment is the sum of the record's "
                    "commitment entries. Disbursed is the sum of its disbursement entries, refunds taken off. "
                    "Interest and loan repayments are not read.",
        caveats="National list. The places in the file are approximate and are not read, so nothing is drawn on the "
                "map; the contact names in the file are not read either. A status is ADB's own: Implementation "
                "describes the financing record and does not say that work is going on. The date of the last "
                "disbursement that is not zero is kept with each record. Some records carry only zero disbursement "
                "entries: that is shown as the file gives it and is not proof that nothing was paid. One project "
                "can have several records: a grant and a loan, or one per tranche. Amounts of different records "
                "are not added together.",
        schedule_minutes=10080),
    _ds("dhs.af2015", "dhs", "Afghanistan Demographic and Health Survey 2015", "demographics", "dhs", "adm1",
        url="https://api.dhsprogram.com/rest/dhs/data?surveyIds=AF2015DHS", format="JSON API",
        temporal_coverage="2015-06 to 2016-02 fieldwork; mortality rates cover up to 10 years before",
        publication_date="2017-01-15",
        methodology="Two-stage stratified household survey (24,395 households), designed to be representative by "
                    "province. Values are the DHS Program's published figures, read from its indicator API. Some "
                    "figures cover a period before the survey, named on each value: ten years for province "
                    "mortality rates, five and ten years for the national rate, two years for antenatal care and "
                    "delivery.",
        caveats="Ten years old; the population has changed substantially since fieldwork. Province mortality rates "
                "cover the ten years before the survey: compare them with the national ten-year rate, not with the "
                "five-year rate. In Zabul the survey reached only 169 households, against 606 to 875 in each other "
                "province, so Zabul's figures may describe only part of the province."),
    _ds("dhs.sdr", "dhs", "DHS Spatial Data Repository boundaries (DHS 2015, SPA 2018, AMS 2010)", "boundaries",
        "dhs_sdr", "adm1", url="https://spatialdata.dhsprogram.com", format="Shapefile", license="ODbL",
        methodology="Survey-region boundaries downloaded from the DHS Spatial Data Repository on 2026-11-28.",
        caveats="SPA 2018 covered 7 provinces: Balkh, Herat, Kabul, Kandahar, Kunduz, Nangarhar and Paktya. "
                "Its file also holds the outlines of the other 27 provinces, marked as excluded from the survey. Those are not stored, because they are not survey regions. "
                "The 7 SPA 2018 outlines are identical to the DHS 2015 outlines of the same provinces (DHS 2015 covers all 34). AMS 2010 uses 3 zones and 7 regions. "
                "Differences in outline from COD-AB are counted for each survey on its own."),
    _ds("gb.afg", "geoboundaries", "geoBoundaries Afghanistan ADM1/ADM2 (AIMS/Esri 2014)", "boundaries",
        "geoboundaries", "adm2", url="https://www.geoboundaries.org/api/current/gbOpen/AFG/", format="GeoJSON",
        temporal_coverage="2014", methodology="Older 398-district set from AIMS (2014). Kept as an alternative boundary version.",
        schedule_minutes=10080),
    _ds("hot.health", "osm", "Health facilities (OSM export by HOT)", "health", "hot_points", "point",
        url="https://data.humdata.org/dataset/hotosm_afg_health_facilities", format="GeoJSON", license="ODbL",
        methodology="OpenStreetMap health facilities from the country export that HOT publishes on HDX. Each facility "
                    "is one point, inside its outline if it is mapped as a shape. Its kind is its healthcare tag, or its "
                    "amenity tag when healthcare is missing or only says 'yes'. 'doctor' and 'doctors' are one kind, "
                    "shown as 'doctors'. A facility whose kind is not stated is shown as 'health facility'. Counts by "
                    "district and province are the facilities whose point lies inside the COD-AB v04 boundary, dated "
                    "by the export's snapshot date. When OpenStreetMap gives no English name, none is shown: the "
                    "export's automatic transliteration is not a name and is not used.",
        caveats="This is what volunteers have mapped, not every facility, and a mapped facility may have closed. "
                "Military and police hospitals are never shown.",
        schedule_minutes=10080, auto_publish=True),
    _ds("hot.education", "osm", "Education facilities (OSM export by HOT)", "education", "hot_points", "point",
        url="https://data.humdata.org/dataset/hotosm_afg_education_facilities", format="GeoJSON", license="ODbL",
        methodology="OpenStreetMap schools, kindergartens, colleges and universities from the country export that "
                    "HOT publishes on HDX. The export lists a school's grounds and, as separate features, the "
                    "buildings on them. A building whose point lies inside grounds the export also lists, or that "
                    "stands at least half on them, is part of that school: it is not stored or counted again. Some "
                    "schools are listed twice, once as grounds and once as a point or a building tagged as a school "
                    "inside them. Such a pair counts once when both are of the same kind and at most one has a name, "
                    "or when the inner one carries the name of the grounds. The one with a name is kept, otherwise "
                    "the grounds. A faculty or kindergarten with a name of its own inside a university, and two "
                    "schools with different names on one compound, count separately. A building mapped with no "
                    "grounds around it counts as one facility, of the kind its building tag gives. Counts by district and province are "
                    "the facilities whose point lies inside the COD-AB v04 boundary, dated by the export's snapshot "
                    "date. When OpenStreetMap gives no English name, none is shown: the export's automatic "
                    "transliteration is not a name and is not used.",
        caveats="This is what volunteers have mapped, not every school, and it is not the Ministry of Education's "
                "count. A school mapped only as several buildings, with no grounds, counts once for each building. "
                "Military and police academies are never shown.",
        schedule_minutes=10080, auto_publish=True),
    _ds("hot.airports", "osm", "Airports and airstrips (OSM export by HOT)", "transport", "hot_points", "point",
        url="https://data.humdata.org/dataset/hotosm_afg_airports", format="GeoJSON", license="ODbL",
        methodology="Aerodromes, airports and airstrips in OpenStreetMap, from the country export that HOT publishes on "
                    "HDX. Runways, aprons and other parts of an airfield are not stored. When OpenStreetMap gives no "
                    "English name, none is shown: the export's automatic transliteration is not a name and is not used.",
        caveats="Military airfields are never shown. In OpenStreetMap an airstrip in Panjab district carries the name "
                "'Bamyan Airport'. Bamyan airport is 86.6 km away, near Bamyan city, so the Panjab airstrip is shown "
                "without a name.",
        schedule_minutes=10080, auto_publish=True),
    _ds("hot.places", "osm", "Populated places (OSM export by HOT)", "settlements", "hot_points", "point",
        url="https://data.humdata.org/dataset/hotosm_afg_populated_places", format="GeoJSON", license="ODbL",
        methodology="Cities, towns, villages and other named places in OpenStreetMap, from the country export that HOT "
                    "publishes on HDX. When OpenStreetMap gives no English name, none is shown and the map shows the "
                    "Dari or Pashto name. The export adds an automatic letter-by-letter transliteration without "
                    "vowels; it is not a name and is not used.",
        caveats="Names and kinds of place are as volunteers mapped them. Some places carry a population figure in "
                "OpenStreetMap. It has no date and is often many years old, so it is kept as an undated "
                "OpenStreetMap tag and is not shown as the population. For population, see the official estimates.",
        schedule_minutes=10080, auto_publish=True),
    _ds("hot.waterways", "osm", "Rivers, streams and canals (OSM export by HOT)", "water", "hot_lines", "line",
        url="https://data.humdata.org/dataset/hotosm_afg_waterways", format="GeoJSON", license="ODbL",
        methodology="OpenStreetMap rivers, canals and streams from the country export that HOT publishes on HDX. Each "
                    "line is one OpenStreetMap way, and its length is measured on the earth's surface. Canal length by "
                    "province cuts each canal at the COD-AB v04 province boundary, so a canal that crosses it counts in "
                    "each province for the part inside it. The export reaches 10 km past the border, and what lies "
                    "outside the provinces is not counted. Figures are dated by the export's snapshot date.",
        caveats="This is what volunteers have mapped, not every river or canal. Many irrigation canals are not mapped.",
        schedule_minutes=10080, auto_publish=True),
    _ds("hot.roads", "osm", "Road network (OSM export by HOT)", "transport", "hot_lines", "line",
        url="https://data.humdata.org/dataset/hotosm_afg_roads", format="GeoPackage", license="ODbL",
        methodology="OpenStreetMap roads from the country export that HOT publishes on HDX: motorway to track, residential "
                    "and living streets, and the links between main roads. Each line is one OpenStreetMap way, and its "
                    "length is measured on the earth's surface. The export writes a closed way, such as a roundabout, "
                    "as a shape; its outline is kept as the road line. Road length by province cuts each road at the "
                    "COD-AB v04 province boundary, so a road that crosses it counts in each province for the part "
                    "inside it. The export reaches 10 km past the border, and what lies outside the provinces is not "
                    "counted. Figures are dated by the export's snapshot date.",
        caveats="Mapped roads are not evidence that a road is open or passable. Coverage depends on where volunteers "
                "have mapped.", schedule_minutes=10080, auto_publish=True),
    _ds("osm.infra", "osm", "Public infrastructure from OSM (government offices, power plants, dams, border crossings, markets, mosques)",
        "infrastructure", "overpass_infra", "point", url="https://overpass-api.de/api/interpreter", license="ODbL",
        methodology="Read from OpenStreetMap through the Overpass API, one query for each kind: town halls and "
                    "government offices, courthouses, border controls, marketplaces, named dams, named power plants, "
                    "named mosques and universities. No courthouse was mapped in the snapshot of 29 November 2026; "
                    "court offices mapped as government offices are shown as government offices. Universities are "
                    "shown once, in the education layer, which holds the same OpenStreetMap objects. A border control "
                    "more than 3 km from the national boundary stands at no crossing: it is treated as a checkpoint "
                    "and left out. Some elements were checked by hand and left out because their tags are wrong: "
                    "wedding halls and a commercial site tagged as registry offices, a road tagged as a dam, and "
                    "travellers' notes or bare village names typed as the names of offices.",
        caveats="Substations, transmission lines and telecom masts are deliberately excluded (critical infrastructure "
                "policy). Military, police, intelligence, prison and diplomatic sites are never shown, and neither "
                "is an office with no name and no stated kind. This is what volunteers have mapped: an office may "
                "have moved or closed.",
        schedule_minutes=10080, auto_publish=True),
    _ds("osm.names", "osm", "Pashto and Dari names of provinces and districts (OSM)", "boundaries", "overpass_names",
        "adm2", url="https://overpass-api.de/api/interpreter", license="ODbL",
        methodology="Province and district boundaries in OpenStreetMap, with their name tags, read through the Overpass "
                    "API. An OpenStreetMap unit is used only when its name matches a COD-AB v04 unit and its centre lies "
                    "inside that unit. Its Pashto, Dari and English names are kept as other names of the unit, for "
                    "search, and its Pashto name without the word for district or province becomes the Pashto label. "
                    "Each name tag is checked first. A tag that is the name of a different unit is left out, unless the "
                    "OpenStreetMap unit lists it among its own other or former names. A Dari tag that is one or two "
                    "letters short of the unit's own name is left out as cut off, unless it was checked by hand and "
                    "is a real spelling (the Dari spelling of Lalpur).",
        caveats="The Pashto names are spellings by OpenStreetMap volunteers, not official ones, and need a check by a "
                "native speaker. When a unit's Pashto tag is left out, Pashto mode shows its Dari name. A wrong tag that "
                "these checks do not catch can still show.",
        schedule_minutes=43200),
    _ds("ocha.3w", "ocha", "Operational presence (3W), April-June 2026", "organizations", "ocha_3w", "adm2",
        url="https://data.humdata.org/dataset/afghanistan-operational-presence", format="CSV", license="CC BY-IGO",
        temporal_coverage="2026-04 to 2026-06",
        methodology="Partners self-report activities to clusters; compiled by OCHA. OCHA gives each district by its "
                    "code from before COD-AB v04; this site matches it to COD-AB v04 by code and name.",
        caveats="Self-reported, not verified on the ground. Covers humanitarian partners only. OCHA lists districts on "
                "the list used before COD-AB v04 (401 units). Where COD-AB v04 split a district, the count covers the "
                "whole former district and is shown on the v04 district that kept its code; its note names the "
                "districts it now covers. OCHA's codes for Chinarto and Gizab are matched to their v04 codes by "
                "name. Sharak-e-Hayratan has no district in COD-AB v04, so its partners count only in Balkh and in "
                "the country total.", schedule_minutes=1440),
    _ds("wfp.prices", "wfp", "Food prices and markets", "economy", "wfp_prices", "point",
        url="https://data.humdata.org/dataset/wfp-food-prices-for-afghanistan", format="CSV", license="CC BY-IGO",
        temporal_coverage="2000-2026",
        methodology="WFP's market monitoring: monthly prices of food, fuel and daily wages in markets across the "
                    "country, as WFP publishes them on HDX. Each price is stored as published, in the currency WFP "
                    "gives, with WFP's US dollar figure beside it. Each market is a point at WFP's coordinates and "
                    "is placed in the COD-AB v04 district that point lies in. Charts, lists and the market panel "
                    "show retail prices in afghanis (AFN) only.",
        caveats="The afghani changed in 2002: one new afghani (AFN) replaced 1,000 old afghanis (AFA). WFP's file "
                "labels every price AFN, but its prices of diesel, of a day's wage for non-qualified, "
                "non-agricultural labour and of a sheep from 2000 to 2002 are still in old afghanis (Kabul diesel: "
                "14,800 a litre in December 2002, 14 in January 2003). They are kept as published and marked AFA, "
                "so they are never shown as new afghanis or compared with them. WFP's US dollar figure for them "
                "uses the new afghani's rate (about 47.5 to the dollar), so it is about 1,000 times too high. "
                "WFP's other prices from 2000 to 2002 (bread, wheat, wheat flour) are already in new afghanis. "
                "Four market points lie 0.1 to 2.2 km outside the district WFP names for them, so the site lists "
                "them in the next district: Khost (Matun), Takhar (Taloqan), Sharwali Market (Mehtarlam) and "
                "Asmar Market (Dangam). WFP's own province and district names are kept with each market.",
        schedule_minutes=1440, auto_publish=True),
    _ds("fews.ipc", "fewsnet", "Acute food insecurity classification, October 2026", "food_security", "fews_ipc", "polygon",
        url="https://fdw.fews.net/api/ipcphasemap/country/AF/2026-10-01.geojson", format="GeoJSON", license="CC BY",
        temporal_coverage="2026-10 (current situation)",
        methodology="FEWS NET's map of acute food insecurity, analysis of 1 October 2026, on the IPC 3.1 scale "
                    "(1 Minimal, 2 Stressed, 3 Crisis, 4 Emergency, 5 Famine). The file has three maps: the current "
                    "situation (October 2026) and two projections of the most likely outcome (October 2026 to "
                    "January 2027, and February to May 2027). Only the current situation is drawn on the map and "
                    "used for the values. For each province and district this site lays that map over the COD-AB "
                    "v04 boundary. 'Total' is the mean phase weighted by area. 'Worst' is, for a district, the "
                    "highest phase that covers at least 1 percent of it, not counting thin strips less than 2 km "
                    "wide, and for a province, the highest of its districts' worst phases.",
        caveats="A mean such as 2.4 is not a phase: it says that part of the place is in Phase 2 and part in "
                "Phase 3. The map rounds it to the nearest phase. It is weighted by area, not by population. "
                "FEWS NET's area outlines do not follow the COD-AB v04 boundaries exactly, so thin strips of a "
                "neighbouring area fall inside many districts. A phase that covers less than 1 percent of a "
                "district, or reaches 1 percent only with strips less than 2 km wide, is not counted as its worst "
                "phase. A worst phase can still come from a small part of a district: each value's note gives "
                "the area when it is under half the place, and a province's note names the district it comes "
                "from. The two projections are kept with the dataset but are not drawn or used for any value.",
        schedule_minutes=1440),
    _ds("iom.dtm", "iom", "Displacement Tracking Matrix (admin 0-2)", "displacement", "iom_dtm", "adm2",
        url="https://data.humdata.org/dataset/afg-iom-dtm-from-api", format="CSV", temporal_coverage="2017-2026",
        methodology="IOM's Displacement Tracking Matrix counts internally displaced people (IDPs) present in each "
                    "place, round by round. Two IOM operations are kept apart: the baseline assessment ('Returns and "
                    "displacement', rounds from 2017 to December 2022) and the Climate and Mobility assessment "
                    "(rounds of January 2025, May 2025 and January 2026), which is its own indicator. Country and "
                    "province figures are IOM's own; district figures are IOM's district rows. IOM gives each "
                    "district by its code from before COD-AB v04; this site matches it to COD-AB v04 by code and "
                    "name.",
        # True only of version 30 (IOM's file of 28 November 2026, loaded by code alone). sync_registry puts it in
        # front of the caveats while version 30 is the published one; once version 117 (IOM's file of 30 November
        # 2026, review items 104 to 106) or a later one is published, the figures follow the caveats below.
        caveats_while_version=dict(
            versions=(30,),
            text="The figures shown now come from IOM's file of 28 November 2026, loaded before the matching "
                 "described below. In them, the district figures of Gizab and Chinarto are swapped, Chahi shows "
                 "Sharak-e-Hayratan's figure, Khulm has no district figure before January 2026, the notes do not "
                 "name the districts a split district now covers, and the Climate and Mobility rounds appear as a "
                 "'climate mobility' breakdown of internally displaced persons. A load of IOM's file of 30 November "
                 "2026 with that matching waits for review."),
        caveats="IOM lists districts on the list used before COD-AB v04. Where COD-AB v04 split a district, the "
                "figure covers the whole former district and is shown on the v04 district that kept its code; its "
                "note names the districts it now covers. IOM's codes for Chinarto and Gizab are matched to their v04 "
                "codes by name, and Khulm's older code (AF2110, under Balkh) to Khulm in Samangan. In those rounds "
                "IOM's Balkh figure includes Khulm. Sharak-e-Hayratan has no district in COD-AB v04, so it counts "
                "only in IOM's Balkh figure. In some rounds IOM's names for the two Darwaz districts do not match "
                "their codes; those figures stay on the code IOM gives.",
        schedule_minutes=1440),
    _ds("ocha.disasters", "ocha", "Natural disaster incidents 2025-2026", "hazards", "ocha_disasters", "adm2",
        url="https://data.humdata.org/dataset/afghanistan-natural-disaster-incidents", format="CSV", license="CC BY",
        methodology="Incidents reported by humanitarian partners and authorities. Incidents are counted by district, "
                    "province and year. Each incident is drawn at a point inside its district, not where it happened. "
                    "OCHA gives each district by its code from before COD-AB v04; this site matches it to COD-AB v04 "
                    "by code and name.",
        caveats="OCHA lists districts on the list used before COD-AB v04. Where COD-AB v04 split a district, its "
                "figures cover the whole former district and are shown on the v04 district that kept its code. The "
                "2025 file lists the Khulm earthquake of 3 November 2025 under Balkh with an older code; it is "
                "counted in Khulm, Samangan, where COD-AB v04 places it. One 2026 flood has no province or district "
                "and counts only in the country total. Two 2026 incidents in the Darwaz districts have a name that "
                "belongs to the other Darwaz district's code. The file does not show whether the name or the code is "
                "wrong, so they are shown under the code OCHA gives. The 2026 file writes dates "
                "month first in its first part and day first in the rest; a date that reads both ways is read like "
                "the dates around it.", schedule_minutes=1440),
    _ds("usgs.quakes", "usgs", "Earthquakes M4+ since 1990 (USGS ComCat)", "hazards", "usgs", "point",
        url="https://earthquake.usgs.gov/fdsnws/event/1/query", format="GeoJSON API", license="Public domain",
        temporal_coverage="1 January 1990 to the latest fetch",
        methodology="Two queries to the USGS ComCat catalogue every 15 minutes, for a box around Afghanistan (latitude "
                    "29.3 to 38.6, longitude 60.4 to 75.0) that holds the whole country: every earthquake of "
                    "magnitude 4.0 or more since 1 January 1990, and every earthquake of magnitude 2.5 or more in the "
                    "last 30 days. USGS lists few earthquakes below magnitude 4 in this region, and the files fetched "
                    "in November 2026 hold none, so the map shows earthquakes of magnitude 4.0 or more. Each event is "
                    "placed in the COD-AB v04 district that holds its epicentre. Times, places and magnitudes are as "
                    "USGS gives them in the latest fetch: a revised event replaces the earlier one. The counts by "
                    "place count the earthquakes recorded; a place with none recorded gets 0.",
        caveats="A catalogue lists the earthquakes that seismic networks recorded. Some earthquakes near magnitude 4, "
                "more in the early years, may be missing. Magnitudes are of mixed types, most of them body-wave "
                "magnitude (mb), so two events with the same number are not always the same size. The epicentre is "
                "where the rupture began: it says nothing about damage, and strong shaking can reach far from it. In "
                "the place names of older events USGS has '?' where a letter with an accent was lost ('Ashk?sham'). "
                "Where the same file spells the name in full in newer events ('Ashkāsham'), the title uses that "
                "spelling; the other names are shown as USGS gives them. A count that did not change since an earlier "
                "fetch keeps the date and version of that fetch.",
        schedule_minutes=15, auto_publish=True),
    _ds("usgs.minerals", "usgs-minerals", "Mineral occurrences and deposits (USGS and Afghanistan Geological Survey, 2007)",
        "minerals", "usgs_minerals", "point", url="https://pubs.usgs.gov/of/2007/1214/min.exe", format="Shapefile (RAR archive)",
        license="Public domain (U.S. Government work); credit the U.S. Geological Survey", publication_date="2007-07-01",
        temporal_coverage="Records compiled to 2006",
        methodology="The Afghan mineral deposit database in USGS Open-File Report 2007-1214: non-fuel minerals, and coal, oil, gas "
                    "and peat. Each record keeps the size class the database gives it (occurrence, showing, small, medium or "
                    "large deposit). A commodity group is added here from the first commodity each record lists. Pegmatite "
                    "fields are the areas mapped in the same database. A resource figure from the database's table of "
                    "known resources is shown with the record that has the same id. A figure the table gives without an "
                    "id is shown only with a record of the same name, at the same place and of the same deposit type. "
                    "A cell that holds only '?' (Jawkhar) is not shown as a figure.",
        caveats="A historical geological record, not a list of working mines. No class here is a reserve estimate. A quoted "
                "resource figure is the source's text from older reports and was not checked. The table keeps at most 26 "
                "characters of each figure, so many stop in the middle of a word or a number. A figure that reaches the "
                "end of the 26 characters, or stops one place short of it (the file cannot show a space in the last "
                "place), may be missing the rest. Such a figure is kept exactly as the file gives it, with nothing added, "
                "and is marked in the data as possibly cut. Seven "
                "figures in the table have no id and match no record of the same name, place and deposit type, so they "
                "are not shown: the gold figures for the Zarkashan placer and for Anjir, Nooraba and Khasar, and the "
                "figures for Bini-Kama (marble), Haji-alam (Kandahar) and an unnamed chromite site in Logar. Six of the "
                "seven also have no position. The database also maps 7 placer stretches in river sand and gravel (5 "
                "gold, 2 tin) as lines. It rates 4 of them as deposits and 3 as occurrences, and Anjir, Nooraba and "
                "Khasar are one stretch. That layer is not loaded here, so they are not on the map. Positions are for "
                "use at 1:250,000 or smaller scales."),
    _ds("usgs.passes", "usgs-minerals", "Mountain passes (USGS Open-File Report 2007-1214)", "terrain", "usgs_passes", "point",
        url="https://pubs.usgs.gov/of/2007/1214/geog.exe", format="Shapefile (RAR archive)",
        license="Public domain (U.S. Government work); credit the U.S. Geological Survey", publication_date="2007-07-01",
        methodology="198 named passes taken by USGS from the index of the 1:250,000 map series. Names are written as in "
                    "the source, with the generic word (Kowtal-e) moved to the front.",
        caveats="Names only: the file gives no elevation and does not say whether a pass carries a road."),
    _ds("geonames.af", "geonames", "Named mountains, valleys, plains and lakes (GeoNames)", "terrain", "geonames_terrain",
        "point", url="https://download.geonames.org/export/dump/AF.zip", format="Tab-separated text (zip archive)",
        license="CC BY 4.0; credit GeoNames (geonames.org)",
        temporal_coverage="Names as the gazetteer lists them when fetched; each record keeps the day it was last changed",
        methodology="The GeoNames country file for Afghanistan. Kept: mountain ranges, mountains, peaks, hills, ridges, "
                    "valleys, plains, plateaus, deserts, gorges and depressions, and lakes, reservoirs and glaciers. The "
                    "gazetteer's own elevation is shown where it gives one, unless no ground in Afghanistan is that low "
                    "or that high. The value the gazetteer takes from a terrain model at the point is shown apart and "
                    "marked as modelled.",
        caveats="A name with one position, not an outline: a range or a plain is one point. Positions are as precise as "
                "the name lists the gazetteer draws on, and were not checked here. Many mountains carry no elevation. "
                "An elevation below 150 m or above 7,600 m is an error in the gazetteer, because no ground in "
                "Afghanistan is that low or that high. Such a value is kept with the record, with a note, but it is not "
                "shown as the elevation. In the file loaded in November 2026 this is one record: the range Shin Ghar in "
                "Kandahar, listed at 3 m. "
                "Names in Arabic script are alternate names; the gazetteer does not say which language they are in. "
                "Passes come from the USGS list instead.",
        schedule_minutes=43200),
    _ds("aws.elevation", "aws-terrain", "Mean elevation of districts and provinces (terrain tiles, SRTM)", "land",
        "terrain_elevation", "adm2", url="https://registry.opendata.aws/terrain-tiles/",
        format="PNG tiles, terrarium encoding, zoom 8",
        license="SRTM and GMTED2010 terrain data courtesy of the U.S. Geological Survey (public domain); tiles by Mapzen",
        temporal_coverage="SRTM was flown in February 2000; GMTED2010 fills its gaps",
        methodology="The zoom-8 terrain tiles over Afghanistan, about 500 m a cell, decoded to metres. Each district's "
                    "value is the mean of the cells whose centres lie inside its COD-AB polygon, weighted by the ground "
                    "area of each cell. Province and national values are taken over the same cells. Computed by this "
                    "site.",
        caveats="Modelled. A mean over 500 m cells hides peaks and gorges: it is not the highest or lowest point. The "
                "range of cell values is in each value's note. The tiles are the ones the map's relief is drawn with."),
    _ds("hydroatlas.rivers", "hydroatlas", "River network (modelled, HydroATLAS)", "land", "hydroatlas_rivers", "line",
        url="https://ndownloader.figshare.com/files/20087486", format="Shapefile in a zip archive (read in part)",
        license="CC BY 4.0; RiverATLAS v1.0, Linke et al. (2019), on HydroSHEDS (Lehner and Grill 2013)",
        temporal_coverage="Network from SRTM elevation (February 2000); discharge is a model average for 1971-2000",
        methodology="The members of RiverATLAS v1.0 for the two HydroSHEDS regions that cover Afghanistan (Europe and "
                    "Middle East, and Asia), read from the published archive with range requests. Kept: every reach "
                    "whose line touches the COD-AB country outline, and the reaches just outside it that join two of "
                    "those (a border river that leaves the outline and comes back), with its id, the next reach downstream, "
                    "length, upstream area, own catchment, long-term average discharge and the lowest and highest monthly "
                    "means (WaterGAP model), stream order, distance to the system's end and to its farthest source, and "
                    "the share of the area upstream under glaciers and equipped for irrigation. This site numbers each "
                    "system depth first so that what lies upstream and downstream of a reach can be drawn, and adds up "
                    "the length of river upstream and downstream inside the area. Each reach is placed in a district and "
                    "province by a point on its line. A reach with at least 100 km2 upstream takes the name of a named "
                    "OpenStreetMap river when at least 60 percent of its length lies within about 500 m of it; where the "
                    "OpenStreetMap name lists several spellings, the first is used.",
        caveats="Modelled from elevation data, not surveyed: in flat land and deltas a line can be hundreds of metres "
                "from the real channel. Discharge, its monthly range and the glacier and irrigation shares are model "
                "values. A stream is in the network only if at least 10 km2 drains to it or its average flow is at least "
                "0.1 m3/s, so some short headwater reaches have less than 10 km2 upstream. Canals, diversions and dams "
                "are not in it, so the flow shown is the natural flow. Names are matched, not given by the source."),
    _ds("hydroatlas.basins", "hydroatlas", "River basins and sub-basins (modelled, HydroATLAS)", "land",
        "hydroatlas_basins", "polygon", url="https://ndownloader.figshare.com/files/20087237",
        format="Shapefile in a zip archive (read in part)",
        license="CC BY 4.0; BasinATLAS v1.0, Linke et al. (2019), on HydroBASINS (Lehner and Grill 2013)",
        temporal_coverage="Basins from SRTM elevation (February 2000); discharge is a model average for 1971-2000",
        methodology="Levels 4 (river basins) and 6 (sub-basins) of BasinATLAS v1.0, read from the published archive "
                    "with range requests. Kept: every basin of the two HydroSHEDS regions that cover Afghanistan that "
                    "touches the COD-AB country outline, cut to the outline, with its Pfafstetter code, the next basin "
                    "downstream, its own and upstream area, whether it drains inland, discharge at its outlet (model), "
                    "runoff, mean elevation and the glacier and "
                    "irrigation shares upstream. The share of each basin inside the outline is computed by this site. "
                    "A basin is labelled with the matched name of the largest named river in it, if that river drains "
                    "at least half as much land as the basin's largest river (the reach at an outlet in flat land is "
                    "often unnamed).",
        caveats="Modelled from elevation data. The areas are those of the whole basin, including any part outside "
                "Afghanistan; the map draws only the part inside. Basin lines do not follow the national watershed "
                "atlas, which has its own five basins and 41 sub-basins."),
    _ds("esa.worldcover", "esa-worldcover", "Land cover of districts and provinces, 2021 (ESA WorldCover 10 m)", "land",
        "esa_worldcover", "adm2", url="https://doi.org/10.5281/zenodo.7254221", publication_date="2022-10-28",
        format="Cloud-optimised GeoTIFF tiles of 3 by 3 degrees (read in part, over HTTP)",
        license="CC BY 4.0; \u00a9 ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) "
                "processed by ESA WorldCover consortium. Zanaga et al. (2022), ESA WorldCover 10 m 2021 v200",
        temporal_coverage="Images taken in 2021; one map for the year",
        methodology="The 15 WorldCover 2021 v200 tiles that cover Afghanistan, on a grid of 1/12,000 of a degree (about "
                    "10 m). Only the blocks of the files that touch a district are read, with range requests, and no part "
                    "of the map is kept: each tile's version, year and place are checked, then the ground area of each "
                    "class is added up over the cells whose centres lie inside each COD-AB district polygon, with each "
                    "cell's area computed on the WGS84 ellipsoid from its latitude. The files' overviews are not used, "
                    "because they overstate the commonest class. Shares are of the classified area; province and "
                    "national values add up the same cells. Computed by this site.",
        caveats="Modelled: about three cells in four are classed correctly worldwide, and errors are larger where "
                "classes mix, such as small fields among bare land. Cropland means annual crops sown in 2021: "
                "orchards and vineyards count as tree cover or shrubland, and fallow fields as grassland or bare land, "
                "so it is not GSIA's agricultural area. Built-up includes greenhouses and leaves out parks; mines and "
                "dumps count as bare land. One year only: ESA made its 2020 map with an earlier version of the method "
                "and warns that differences between the two maps are not all real change, so the 2020 map is not used."),
    _ds("worldpop.pop", "worldpop", "WorldPop 1 km population, UN-adjusted, 2000-2020", "population", "worldpop", "raster",
        url="https://data.worldpop.org/GIS/Population/Global_2000_2020_1km_UNadj/", format="GeoTIFF", license="CC BY 4.0",
        temporal_coverage="2000, 2005, 2010, 2015, 2020",
        methodology="Random-forest dasymetric model, adjusted to UN WPP totals. District sums computed by this site (zonal statistics on COD-AB v04).",
        caveats="Modelled. District sums inherit model error; boundary changes after 2020 are not reflected in the model. "
                "The national figure is the sum of the whole WorldPop grid, which follows WorldPop's own outline of "
                "the country. Province and district figures count only the cells whose centre lies inside COD-AB "
                "boundaries, so the 34 provinces add up to 0.35 to 0.39 percent fewer people than the national "
                "figure (150,520 fewer in 2020). Those people are in grid cells just outside the COD-AB border line. "
                "The national density divides the whole-grid figure by the COD-AB area, so it is slightly higher "
                "than the provinces' figures imply."),
    _ds("unhcr.refugees", "unhcr", "UNHCR figures for Afghanistan: refugees, asylum-seekers, returns and IDPs",
        "displacement", "unhcr", "adm0", url="https://api.unhcr.org/population/v1/population/", format="JSON API",
        license="CC BY 4.0",
        temporal_coverage="National figures from 1990 and figures by country of asylum from 2015, to UNHCR's newest "
                          "year, which can be a mid-year figure",
        methodology="UNHCR's population statistics for people from Afghanistan, read from its population API. By "
                    "country of asylum, from 2015: refugees and, from 2025, other people in need of international "
                    "protection. For the whole country, from 1990: refugees and asylum-seekers abroad, refugees who "
                    "returned, and conflict-related IDPs. Values are as UNHCR gives them. Each year is an end-year "
                    "figure (31 December), except the newest year before UNHCR's end-year release: it holds UNHCR's "
                    "mid-year figures (30 June) and has the label 'YEAR (mid-year)'. UNHCR publishes end-year figures "
                    "in mid-June of the next year, so the newest year counts as mid-year when the file was fetched "
                    "before 1 June of the next year.",
        caveats="Mid-year figures are provisional and can change when UNHCR publishes the end-year figures. Refugee "
                "returns for a mid-year period count January to June only, so they cannot be set beside a full year. "
                "From 2025 UNHCR reports 'other people in need of international protection' from Afghanistan apart "
                "from refugees, almost all of them in Iran and Pakistan. In 2025, the year that group first appears, "
                "the refugee figure fell by more than half, most of it in Iran. The file does not say how many people "
                "UNHCR moved from one group to the other. Refugee returns count only people UNHCR held as refugees. "
                "UNHCR's IDP figures count conflict-related IDPs, and IOM's count all IDPs present whatever the "
                "reason, so the two differ.",
        schedule_minutes=10080, auto_publish=True),
]
