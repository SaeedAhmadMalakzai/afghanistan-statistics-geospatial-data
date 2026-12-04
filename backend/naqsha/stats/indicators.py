"""Indicator catalogue. Connectors register the indicators they load from here.

`preferred` lists datasets in the order the platform uses for a headline value
when several sources report the same indicator. Every other source stays
visible as an alternative estimate; nothing is discarded.
"""
from __future__ import annotations


def _i(iid, domain, name_en, unit, unit_type, name_prs=None, name_ps=None, decimals=0, higher_is="neutral",
       aggregation="none", description=None, preferred=(), is_derived=False, derivation=None):
    return dict(indicator_id=iid, domain=domain, name_en=name_en, name_prs=name_prs, name_ps=name_ps, unit=unit,
                unit_type=unit_type, decimals=decimals, higher_is=higher_is, aggregation=aggregation,
                description=description, preferred=list(preferred), is_derived=is_derived, derivation=derivation)


POP_PREF = ("gsia.pop1405", "codps.pop2027", "wb.wdi", "worldpop.pop")

# ESA WorldCover 2021 v200. The class rules are those of its Product User Manual (v2.0, table 3).
_WC_METHOD = (" A classification of Sentinel-1 and Sentinel-2 images of 2021 on a 10 m grid; ESA's validation gives it an "
              "overall accuracy of 76.7 percent worldwide. Counted by this site over the 10 m cells inside each boundary.")
_WC_CROP = ("Cropland means annual crops, sown and harvestable within the year. Orchards and vineyards count as tree cover "
            "or shrubland, and fields not cropped in 2021 can show as grassland or bare land. GSIA's agricultural area, "
            "which includes fallow land, is a different measure.")
_WC_BUILT = ("Built-up means buildings, roads and other structures, and greenhouses. Parks are not counted, and mines and "
             "dumps count as bare land.")
# The crops of the agriculture yearbook's yield table: (key, English, Dari, Pashto genitive). The names are drafts.
YIELD_CROPS = (
    ("wheat", "Wheat", "گندم", "د غنمو"), ("rice", "Rice", "برنج", "د وریژو"), ("barley", "Barley", "جو", "د اوربشو"),
    ("maize", "Maize", "جواری", "د جوارو"), ("millet", "Millet", "ارزن", "د ږدنو"), ("beans", "Bean", "لوبیا", "د لوبیا"),
    ("peas", "Pea", "مشنگ", "د مټرو"), ("mung_beans", "Mung bean", "ماش", "د ماشو"), ("potato", "Potato", "کچالو", "د کچالو"),
    ("onion", "Onion", "پیاز", "د پیازو"), ("sugar_beet", "Sugar beet", "لبلبو", "د لبلبو"),
    ("sugar_cane", "Sugar cane", "نیشکر", "د ګنیو"), ("cotton", "Cotton", "پنبه", "د پنبې"),
    ("sesame", "Sesame", "کنجد", "د کونجیو"), ("flax", "Flax", "زغر", "د زغرو"), ("mustard", "Mustard", "شرشم", "د شرشمو"),
    ("grape", "Grape", "انگور", "د انګورو"), ("almond", "Almond", "بادام", "د بادامو"),
    ("walnut", "Walnut", "چهارمغز", "د غوزانو"), ("apricot", "Apricot", "زردآلو", "د زردالو"),
)

_WORLDCOVER = (
    ("tree", "Tree cover", "پوشش درختی", "د ونو پوښ", "Orchards and other woody crops count here or as shrubland."),
    ("shrub", "Shrubland", "بته‌زار", "د بوټو ځمکه", "Woody crops such as vineyards count here or as tree cover."),
    ("grass", "Grassland", "علفزار", "د واښو ځمکه", "It can include fields left uncultivated in 2021."),
    ("crop", "Cropland", "زمین زراعتی", "کرنیزه ځمکه", _WC_CROP),
    ("built", "Built-up", "ساحهٔ ساخته‌شده", "جوړه شوې سیمه", _WC_BUILT),
    ("bare", "Bare or sparse vegetation", "زمین بایر یا کم‌پوشش", "شاړه یا لږ بوټي لرونکې ځمکه",
     "Land never more than 10 percent covered by plants at any time of the year."),
    ("snow", "Snow and ice", "برف و یخ", "واوره او یخ", "Snow and glaciers that last through the year."),
    ("water", "Permanent water", "آب دایمی", "تلپاتې اوبه", "Water for more than nine months of the year."),
    ("wetland", "Herbaceous wetland", "تالاب علفی", "واښه لرونکې جبه", "Plants on ground that is flooded for long periods."),
    ("mangrove", "Mangroves", "جنگل حرا", "د مانګرو ځنګل", ""),
    ("moss", "Moss and lichen", "خزه و گلسنگ", "خزه او ګلسنګ", ""),
)

INDICATORS = [
    # population
    _i("pop.total", "population", "Population", "people", "count", "نفوس", "نفوس", aggregation="sum",
       preferred=("gsia.pop1405", "codps.pop2027", "wb.wdi", "worldpop.pop"),
       description="Total population. Sources differ in method: see the population comparison."),
    _i("pop.settled", "population", "Settled population (excl. nomadic Kuchi)", "people", "count",
       "نفوس مسکون", "میشته نفوس", aggregation="sum", preferred=("gsia.pop1405",)),
    _i("pop.nomadic", "population", "Nomadic (Kuchi) population", "people", "count", "نفوس کوچی", "کوچي نفوس",
       aggregation="sum"),
    _i("pop.female", "population", "Female population", "people", "count", "نفوس اناث", "ښځینه نفوس", aggregation="sum",
       preferred=("gsia.pop1405", "codps.pop2027"),
       description="In GSIA's figures, the national value includes the nomadic (Kuchi) population, and province and "
                   "district values are settled population only."),
    _i("pop.male", "population", "Male population", "people", "count", "نفوس ذکور", "نارینه نفوس", aggregation="sum",
       preferred=("gsia.pop1405", "codps.pop2027"),
       description="In GSIA's figures, the national value includes the nomadic (Kuchi) population, and province and "
                   "district values are settled population only."),
    _i("pop.urban", "population", "Urban population", "people", "count", "نفوس شهری", "ښاري نفوس", aggregation="sum",
       preferred=("gsia.pop1405", "codps.pop2027", "wb.wdi"),
       description="Each source defines urban areas in its own way, so compare urban figures only within one source. "
                   "GSIA uses the urban areas on its records. DWG uses 66 towns and cities it picked from built-up land "
                   "and population density, not official boundaries."),
    _i("pop.rural", "population", "Rural population", "people", "count", "نفوس دهاتی", "کلیوالي نفوس", aggregation="sum",
       preferred=("gsia.pop1405", "codps.pop2027"),
       description="Everyone outside a source's urban areas, so rural figures differ between sources as their urban "
                   "areas do: compare them only within one source. GSIA's rural figures are settled population only. "
                   "DWG counts everyone outside 66 towns and cities it picked from built-up land and population "
                   "density."),
    _i("pop.age_0_17", "population", "Children (0-17)", "people", "count", "اطفال (۰-۱۷)", "ماشومان (۰-۱۷)",
       aggregation="sum", preferred=("codps.pop2027",)),
    _i("pop.age_60p", "population", "Older people (60+)", "people", "count", "سالمندان (۶۰+)", "زاړه خلک (۶۰+)",
       aggregation="sum", preferred=("codps.pop2027",)),
    _i("pop.by_age_sex", "population", "Population by age group and sex", "people", "count", aggregation="sum",
       preferred=("codps.pop2027",)),
    _i("pop.households", "population", "Households", "households", "count", "خانوار", "کورنۍ", aggregation="sum",
       description="GSIA's estimate: population divided by average household size. It is not a count of households."),
    _i("pop.hh_size", "population", "Average household size", "people", "ratio", "اندازه متوسط خانوار",
       "د کورنۍ منځنۍ کچه", decimals=1, description="Average number of people per household, as GSIA estimates it."),
    _i("pop.density", "population", "Population density", "people per km²", "density", "تراکم نفوس", "د نفوسو ګڼوالی",
       decimals=1, is_derived=True, preferred=("derived",),
       derivation="Headline population divided by geodesic area of the COD-AB v04 polygon."),
    _i("pop.urban_share", "population", "Urban share of population", "%", "percent", "سهم نفوس شهری", "د ښاري نفوسو برخه",
       decimals=1, is_derived=True, preferred=("derived",),
       derivation="GSIA and COD-PS values: urban population / total population of the same dataset, computed by this "
                  "site. World Bank values are not computed here: they are its own published series SP.URB.TOTL.IN.ZS."),
    _i("pop.growth", "population", "Population growth (annual)", "%", "percent", "رشد نفوس", "د نفوسو وده", decimals=2),
    _i("pop.modeled", "population", "Modelled population (WorldPop)", "people", "count", aggregation="sum",
       preferred=("worldpop.pop",)),
    # Reported by two sources (the DHS survey and the World Bank). Defined here once, so that neither
    # loader rewrites the other's definition on every load.
    _i("pop.tfr", "population", "Total fertility rate", "children per woman", "ratio", decimals=1,
       description="Reported by two sources: the DHS Program survey of 2015 and the World Bank WDI series "
                   "SP.DYN.TFRT.IN. Each value names its dataset."),
    # health
    _i("health.u5mr", "health", "Under-five mortality rate", "per 1,000 live births", "rate", decimals=1,
       higher_is="worse",
       description="Reported by two sources: the DHS Program survey of 2015 and the World Bank WDI series "
                   "SH.DYN.MORT. Each value names its dataset. DHS province rates cover the ten years before the "
                   "survey. Its national rate is given for the same ten years and for the five years before the "
                   "survey. The DHS Program publishes these rates as whole numbers."),
    _i("health.hospitals", "health", "Hospitals (Ministry of Public Health)", "facilities", "count",
       "شفاخانه ها (وزارت صحت عامه)", "روغتونونه (د عامې روغتیا وزارت)", aggregation="sum", preferred=("gsia.health",),
       description="Hospitals of the Ministry of Public Health, by province (GSIA Health Statistical Yearbook, table "
                   "6-3). Hospitals of other ministries and administrations, and private hospitals, are not counted. "
                   "For all hospitals in Afghanistan, see 'Hospitals, government and private'."),
    _i("health.beds", "health", "Hospital beds (Ministry of Public Health)", "beds", "count", "بستر (وزارت صحت عامه)",
       "بسترې (د عامې روغتیا وزارت)", aggregation="sum", preferred=("gsia.health",),
       description="Beds in the hospitals of the Ministry of Public Health, by province (GSIA Health Statistical "
                   "Yearbook, table 6-3). Beds in hospitals of other ministries and administrations, and in private "
                   "hospitals, are not counted. For all government hospitals, see 'Hospital beds, all government "
                   "hospitals'."),
    _i("health.labs", "health", "Laboratories (Ministry of Public Health)", "facilities", "count",
       "لابراتوار ها (وزارت صحت عامه)", "لابراتوارونه (د عامې روغتیا وزارت)", aggregation="sum",
       description="Laboratories of the Ministry of Public Health, by province (GSIA Health Statistical Yearbook, "
                   "table 6-3). Laboratories of other ministries and administrations, and private laboratories, are "
                   "not counted. For all laboratories in Afghanistan, see 'Laboratories, government and private'."),
    _i("health.chc", "health", "Comprehensive health centres (Ministry of Public Health)", "facilities", "count",
       "کلینیک های جامع صحی (وزارت صحت عامه)", "جامع روغتیايي مرکزونه (د عامې روغتیا وزارت)", aggregation="sum",
       description="Comprehensive health centres of the Ministry of Public Health, by province (GSIA Health "
                   "Statistical Yearbook, table 6-4). Centres of other ministries and administrations are not counted."),
    _i("health.bhc", "health", "Basic health centres (Ministry of Public Health)", "facilities", "count",
       "کلینیک های صحی اساسی (وزارت صحت عامه)", "اساسي روغتیايي مرکزونه (د عامې روغتیا وزارت)", aggregation="sum",
       description="Basic health centres of the Ministry of Public Health, by province (GSIA Health Statistical "
                   "Yearbook, table 6-4). Centres of other ministries and administrations are not counted."),
    _i("health.shc", "health", "Sub health centres (Ministry of Public Health)", "facilities", "count",
       "کلینیک های فرعی صحی (وزارت صحت عامه)", "فرعي روغتیايي مرکزونه (د عامې روغتیا وزارت)", aggregation="sum",
       description="Sub health centres of the Ministry of Public Health, by province (GSIA Health Statistical "
                   "Yearbook, table 6-4). Centres of other ministries and administrations are not counted."),
    _i("health.pharmacies", "health", "Pharmacies (Ministry of Public Health and private)", "pharmacies", "count",
       "دواخانه ها (وزارت صحت عامه و خصوصی)", "درملتونونه (د عامې روغتیا وزارت او خصوصي)", aggregation="sum",
       description="Pharmacies by province (GSIA Health Statistical Yearbook, table 6-6). The 'public' breakdown is "
                   "the table's column of government pharmacies, but its figures are the Ministry of Public Health's "
                   "own count (139 in 2024-25, as in table 6-7). Table 6-2 counts 347 government pharmacies of all "
                   "ministries that year. 'private' is private pharmacies. The total is the two together. For all "
                   "pharmacies in Afghanistan, see 'Pharmacies, government and private'."),
    _i("health.facilities_osm", "health", "Mapped health facilities (OSM)", "features", "count", aggregation="sum",
       description="Count of OpenStreetMap health features. Completeness varies."),
    _i("health.beds_per_10k", "health", "Hospital beds per 10,000 people (Ministry of Public Health)", "per 10,000",
       "rate", "بستر برای هر ۱۰٬۰۰۰ نفر (وزارت صحت عامه)", "په هرو ۱۰٬۰۰۰ تنو کې بسترې (د عامې روغتیا وزارت)",
       decimals=1, higher_is="better", is_derived=True, preferred=("derived",),
       derivation="Beds in Ministry of Public Health hospitals 2024-25 (GSIA table 6-3) / GSIA settled population "
                  "2024-25 x 10,000. The yearbook's table 6-2 prints 3.9 beds per 10,000 people, from the beds of all "
                  "government hospitals."),
    _i("health.facilities_per_100k", "health", "Hospitals and health centres per 100,000 people (Ministry of Public Health)",
       "per 100,000", "per_100k", "شفاخانه ها و مراکز صحی برای هر ۱۰۰٬۰۰۰ نفر (وزارت صحت عامه)",
       "په هرو ۱۰۰٬۰۰۰ تنو کې روغتونونه او روغتیايي مرکزونه (د عامې روغتیا وزارت)",
       decimals=1, higher_is="better", is_derived=True, preferred=("derived",),
       derivation="(Ministry of Public Health hospitals + CHC + BHC + SHC, GSIA 2024-25) / GSIA settled population "
                  "2024-25 x 100,000. Facilities of other ministries and private hospitals are not counted."),
    _i("health.public_facilities", "health", "Hospitals and health centres (Ministry of Public Health)", "facilities",
       "count", "شفاخانه ها و مراکز صحی (وزارت صحت عامه)", "روغتونونه او روغتیايي مرکزونه (د عامې روغتیا وزارت)",
       aggregation="sum", is_derived=True,
       derivation="Hospitals + comprehensive + basic + sub health centres of the Ministry of Public Health (GSIA "
                  "2024-25, tables 6-3 and 6-4). Facilities of other ministries and private hospitals are not counted."),
    _i("health.doctors", "health", "Medical doctors (Ministry of Public Health)", "doctors", "count",
       "داکتران (وزارت صحت عامه)", "ډاکټران (د عامې روغتیا وزارت)", aggregation="sum", higher_is="better",
       description="Doctors of the Ministry of Public Health, by province and sex (GSIA Health Statistical Yearbook, "
                   "table 6-8). Doctors of other ministries and administrations are not counted. The yearbook gives "
                   "two totals for the ministry in 2024-25: 4,748 in table 6-8 and 8,078 in table 6-7. Table 6-8 "
                   "prints exactly the same figures for 2022-23 as for 2023-24, in every province."),
    _i("health.doctors_per_100k", "health", "Doctors per 100,000 people (Ministry of Public Health)", "per 100,000",
       "per_100k", "داکتران برای هر ۱۰۰٬۰۰۰ نفر (وزارت صحت عامه)", "په هرو ۱۰۰٬۰۰۰ تنو کې ډاکټران (د عامې روغتیا وزارت)",
       decimals=1, higher_is="better", is_derived=True,
       derivation="Ministry of Public Health doctors 2024-25 (GSIA table 6-8) / GSIA settled population 2024-25 x "
                  "100,000. Doctors of other ministries are not counted. The yearbook's table 6-2 prints 3 doctors "
                  "per 10,000 people, counting the doctors of all ministries and administrations."),
    # Table 6-2 of the health yearbook: national figures that include other ministries and private providers.
    _i("health.hospitals_all", "health", "Hospitals, government and private", "facilities", "count",
       "شفاخانه ها، دولتی و خصوصی", "روغتونونه، دولتي او خصوصي", aggregation="sum",
       description="All hospitals in Afghanistan, from the national table 6-2 of the GSIA Health Statistical "
                   "Yearbook. 'government' is the hospitals of all ministries and administrations, 'private' the "
                   "private hospitals. National only: the yearbook gives no province figures."),
    _i("health.labs_all", "health", "Laboratories, government and private", "facilities", "count",
       "لابراتوار ها، دولتی و خصوصی", "لابراتوارونه، دولتي او خصوصي", aggregation="sum",
       description="All laboratories in Afghanistan, from the national table 6-2 of the GSIA Health Statistical "
                   "Yearbook. 'government' is the laboratories of all ministries and administrations, 'private' the "
                   "private laboratories. National only: the yearbook gives no province figures."),
    _i("health.pharmacies_all", "health", "Pharmacies, government and private", "pharmacies", "count",
       "دواخانه ها، دولتی و خصوصی", "درملتونونه، دولتي او خصوصي", aggregation="sum",
       description="All pharmacies in Afghanistan, from the national table 6-2 of the GSIA Health Statistical "
                   "Yearbook. 'government' is the pharmacies of all ministries and administrations, 'private' the "
                   "private pharmacies. National only: the yearbook gives no province figures."),
    _i("health.beds_gov", "health", "Hospital beds, all government hospitals", "beds", "count",
       "بستر شفاخانه های دولتی", "د دولتي روغتونونو بسترې", aggregation="sum",
       description="Beds in the hospitals of all ministries and administrations, from the national table 6-2 of the "
                   "GSIA Health Statistical Yearbook. Beds in private hospitals are not given. National only."),
    _i("health.doctors_gov", "health", "Medical doctors, all ministries and administrations", "doctors", "count",
       "داکتران (همه وزارت ها و ادارات)", "ډاکټران (ټول وزارتونه او ادارې)", aggregation="sum", higher_is="better",
       description="Doctors by sex, from the national table 6-2 of the GSIA Health Statistical Yearbook. Its 2024-25 "
                   "total is the total of table 6-7, which counts doctors by ministry and administration. The "
                   "yearbook does not say if private doctors are counted. National only."),
    # education
    _i("edu.schools", "education", "Schools (government and private)", "schools", "count", "مکاتب (دولتی و خصوصی)",
       "ښوونځي (دولتي او خصوصي)", aggregation="sum", preferred=("gsia.education",),
       description="General education schools by province, 2024-25 (GSIA Education Statistical Yearbook, table 4-11). "
                   "The total counts government and private schools. Breakdowns that start with 'public' are "
                   "government schools, those that start with 'private' are private schools, each also by level: "
                   "primary, lower secondary and upper secondary."),
    _i("edu.students", "education", "School students (government and private)", "students", "count",
       "شاگردان مکاتب (دولتی و خصوصی)", "د ښوونځیو زده کوونکي (دولتي او خصوصي)", aggregation="sum",
       description="Students of general education schools by province, 2024-25 (GSIA Education Statistical Yearbook, "
                   "table 4-8). The total is the table's Total column: government and private schools together. "
                   "Breakdowns that start with 'public' are government schools only, those that start with 'private' "
                   "are private schools; 'f' is girls and 'm' is boys."),
    _i("edu.students_female_share", "education", "Girls' share of students, government schools", "%", "percent",
       "سهم دختران از شاگردان مکاتب دولتی", "په دولتي ښوونځیو کې د نجونو برخه", decimals=1,
       is_derived=True, preferred=("derived",),
       derivation="Girls / all students in government schools x 100 (GSIA 2024-25, table 4-8). Private schools are "
                  "not counted."),
    _i("edu.teachers", "education", "School teachers (government and private)", "teachers", "count",
       "معلمان مکاتب (دولتی و خصوصی)", "د ښوونځیو ښوونکي (دولتي او خصوصي)", aggregation="sum",
       description="Teachers of general education schools by province, 2024-25 (GSIA Education Statistical Yearbook, "
                   "table 4-9). The total is the table's Total column: government and private schools together. "
                   "Breakdowns that start with 'public' are government schools only, those that start with 'private' "
                   "are private schools; 'f' is women and 'm' is men. Panjsher, Nuristan and Urozgan print a dash for "
                   "private teachers, so they have no private figure."),
    _i("edu.pupil_teacher", "education", "Students per teacher, government schools", "ratio", "ratio",
       "شاگرد برای هر معلم، مکاتب دولتی", "د هر ښوونکي زده کوونکي، دولتي ښوونځي", decimals=1, higher_is="worse",
       is_derived=True,
       derivation="Government school students / government school teachers (GSIA 2024-25, tables 4-8 and 4-9). "
                  "Private schools are not counted. The yearbook's table 4-10 gives the same ratio."),
    _i("edu.ger_primary", "education", "Gross enrolment ratio, primary", "%", "percent", decimals=1, higher_is="better"),
    _i("edu.schools_per_100k", "education", "Schools per 100,000 people", "per 100,000", "per_100k", decimals=1,
       higher_is="better", is_derived=True, preferred=("derived",),
       derivation="GSIA schools 2024-25 / GSIA settled population 2024-25 x 100,000."),
    _i("edu.facilities_osm", "education", "Mapped education facilities (OSM)", "features", "count", aggregation="sum",
       description="Schools, kindergartens, colleges and universities mapped in OpenStreetMap (HOT export). A building "
                   "on grounds that are also mapped is part of that site and is not counted again, and neither is a "
                   "school mapped a second time inside its own grounds with no other name. Two schools with "
                   "different names on one compound count as two. A school mapped only as separate buildings counts "
                   "once for each building. What volunteers have mapped, not an official count of schools."),
    _i("edu.literacy_15_49_f", "education", "Literacy, women 15-49", "%", "percent", decimals=1, higher_is="better"),
    _i("edu.literacy_15_49_m", "education", "Literacy, men 15-49", "%", "percent", decimals=1, higher_is="better"),
    # agriculture
    _i("agri.wheat_prod", "agriculture", "Wheat production", "tonnes", "mass", "تولید گندم", "د غنمو تولید",
       aggregation="sum"),
    _i("agri.wheat_area", "agriculture", "Wheat area", "hectares", "area", "ساحه گندم", "د غنمو ساحه", aggregation="sum"),
    _i("agri.wheat_irrigated_share", "agriculture", "Irrigated share of wheat production", "%", "percent", decimals=1,
       is_derived=True, preferred=("derived",), derivation="Irrigated / total wheat production (GSIA 2025-26)."),
    _i("agri.fruit_prod", "agriculture", "Major fruit production (grape, apple, pomegranate, almond, peach)", "tonnes",
       "mass", aggregation="sum"),
    _i("agri.fruit_area", "agriculture", "Major fruit area (grape, apple, pomegranate, almond, peach)", "hectares",
       "area", aggregation="sum"),
    _i("agri.barley_prod", "agriculture", "Barley production", "tonnes", "mass", "تولید جو", "د اوربشو تولید",
       aggregation="sum"),
    _i("agri.barley_area", "agriculture", "Barley area", "hectares", "area", "ساحه جو", "د اوربشو ساحه", aggregation="sum"),
    _i("agri.rice_prod", "agriculture", "Rice production", "tonnes", "mass", "تولید برنج", "د وریژو تولید",
       aggregation="sum"),
    _i("agri.rice_area", "agriculture", "Rice area", "hectares", "area", "ساحه برنج", "د وریژو ساحه", aggregation="sum"),
    _i("agri.maize_prod", "agriculture", "Maize production", "tonnes", "mass", "تولید جواری", "د جوارو تولید",
       aggregation="sum"),
    _i("agri.maize_area", "agriculture", "Maize area", "hectares", "area", "ساحه جواری", "د جوارو ساحه", aggregation="sum"),
    _i("agri.cotton_prod", "agriculture", "Cotton production", "tonnes", "mass", "تولید پنبه", "د پنبې تولید",
       aggregation="sum"),
    _i("agri.cotton_area", "agriculture", "Cotton area", "hectares", "area", "ساحه پنبه", "د پنبې ساحه", aggregation="sum"),
    _i("agri.soybean_prod", "agriculture", "Soybean production", "tonnes", "mass", "تولید سویابین", "د سویابین تولید",
       aggregation="sum"),
    _i("agri.soybean_area", "agriculture", "Soybean area", "hectares", "area", "ساحه سویابین", "د سویابین ساحه", aggregation="sum"),
    _i("agri.saffron_prod", "agriculture", "Saffron production", "kg", "mass", "تولید زعفران", "د زعفرانو تولید",
       aggregation="sum"),
    _i("agri.saffron_area", "agriculture", "Saffron area", "hectares", "area", "ساحه زعفران", "د زعفرانو ساحه",
       aggregation="sum"),
    _i("agri.veg_prod", "agriculture", "Major vegetable production (potato, onion, tomato, carrot, eggplant, okra)",
       "tonnes", "mass", aggregation="sum"),
    _i("agri.veg_area", "agriculture", "Major vegetable area (potato, onion, tomato, carrot, eggplant, okra)",
       "hectares", "area", aggregation="sum"),
    _i("agri.pulses_prod", "agriculture", "Pulses production (beans, mung beans, peas)", "tonnes", "mass",
       aggregation="sum"),
    _i("agri.pulses_area", "agriculture", "Pulses area (beans, mung beans, peas)", "hectares", "area", aggregation="sum"),
    _i("agri.vine_prod", "agriculture", "Melon, watermelon and cucumber production", "tonnes", "mass",
       aggregation="sum"),
    _i("agri.vine_area", "agriculture", "Melon, watermelon and cucumber area", "hectares", "area", aggregation="sum"),
    _i("agri.coops", "agriculture", "Active agricultural cooperatives", "cooperatives", "count",
       "کوپراتیف های فعال زراعتی", "فعال کرنیز کوپراتیفونه", aggregation="sum"),
    _i("agri.coop_members", "agriculture", "Members of active agricultural cooperatives", "people", "count",
       "اعضای کوپراتیف های زراعتی", "د کرنیزو کوپراتیفونو غړي", aggregation="sum"),
    # National tables of the agriculture yearbook: no province table exists for these.
    _i("agri.cereals_prod", "agriculture", "Cereal production (wheat, rice, barley, maize, millet)", "tonnes", "mass",
       "تولید غله‌جات", "د غلو دانو تولید", aggregation="sum"),
    _i("agri.cereals_area", "agriculture", "Cereal area (wheat, rice, barley, maize, millet)", "hectares", "area",
       "ساحه غله‌جات", "د غلو دانو ساحه", aggregation="sum"),
    _i("agri.millet_prod", "agriculture", "Millet production", "tonnes", "mass", "تولید ارزن", "د ږدنو تولید",
       aggregation="sum"),
    _i("agri.millet_area", "agriculture", "Millet area", "hectares", "area", "ساحه ارزن", "د ږدنو ساحه", aggregation="sum"),
    _i("agri.sugar_prod", "agriculture", "Sugar crop production (sugar beet, sugar cane)", "tonnes", "mass",
       "تولید لبلبو و نیشکر", "د لبلبو او ګنیو تولید", aggregation="sum"),
    _i("agri.sugar_area", "agriculture", "Sugar crop area (sugar beet, sugar cane)", "hectares", "area",
       "ساحه لبلبو و نیشکر", "د لبلبو او ګنیو ساحه", aggregation="sum"),
    _i("agri.oilseed_prod", "agriculture", "Oil seed production (sesame, flax, mustard)", "tonnes", "mass",
       "تولید دانه‌های روغنی", "د غوړیو دانو تولید", aggregation="sum"),
    _i("agri.oilseed_area", "agriculture", "Oil seed area (sesame, flax, mustard)", "hectares", "area",
       "ساحه دانه‌های روغنی", "د غوړیو دانو ساحه", aggregation="sum"),
    _i("agri.walnut_prod", "agriculture", "Walnut production", "tonnes", "mass", "تولید چهارمغز", "د غوزانو تولید",
       aggregation="sum"),
    _i("agri.walnut_area", "agriculture", "Walnut area", "hectares", "area", "ساحه چهارمغز", "د غوزانو ساحه",
       aggregation="sum"),
    _i("agri.apricot_prod", "agriculture", "Apricot production", "tonnes", "mass", "تولید زردآلو", "د زردالو تولید",
       aggregation="sum"),
    _i("agri.apricot_area", "agriculture", "Apricot area", "hectares", "area", "ساحه زردآلو", "د زردالو ساحه",
       aggregation="sum"),
    _i("agri.land_area", "agriculture", "Agricultural area (forest, fallow, rain-fed and irrigated land)",
       "thousand hectares", "area", "ساحه زراعتی", "کرنیزه ساحه", aggregation="sum",
       description="As the yearbook's land table groups it: forests and woodland, fallow land, and land under "
                   "rain-fed and irrigated cultivation. Permanent pasture is listed apart."),
    _i("agri.permanent_crops_area", "agriculture", "Permanent crops area", "thousand hectares", "area",
       "ساحه نباتات دایمی", "د دایمي نباتاتو ساحه", aggregation="sum",
       description="Listed in the yearbook under irrigated land."),
    _i("agri.pasture_area", "agriculture", "Permanent pasture", "thousand hectares", "area", "چراگاه‌های دایمی",
       "دایمي څړځایونه", aggregation="sum"),
    _i("agri.cereal_requirement", "agriculture", "Cereal requirement (food, feed, seed and losses)", "thousand tonnes",
       "mass", "نیازمندی به غله‌جات", "د غلو دانو اړتیا", aggregation="sum",
       description="From the yearbook's cereal balance sheet: wheat, rice, maize and barley."),
    _i("agri.cereal_import_need", "agriculture", "Cereal import requirement", "thousand tonnes", "mass",
       "نیازمندی به واردات غله‌جات", "د غلو دانو د واردولو اړتیا", aggregation="sum", higher_is="worse",
       description="Requirement less domestic production, in the yearbook's cereal balance sheet."),
    _i("agri.cereal_commercial_import", "agriculture", "Commercial cereal imports", "thousand tonnes", "mass",
       "واردات تجارتی غله‌جات", "د غلو دانو سوداګریز واردات", aggregation="sum",
       description="From the yearbook's cereal balance sheet."),
    _i("agri.cereal_balance", "agriculture", "Cereal surplus or deficit after commercial imports", "thousand tonnes",
       "mass", "مازاد یا کمبود غله‌جات", "د غلو دانو زیاتوالی یا کمښت", aggregation="sum",
       description="The balance sheet's last row: commercial imports less the import requirement. Above zero is a "
                   "surplus, below zero a deficit."),
    # The yearbook's national yield table: one figure per crop, as the table gives it. Yields are never added up.
    *(_i(f"agri.{key}_yield", "agriculture", f"{name} yield", "kg per hectare", "rate", f"حاصل {prs} فی هکتار",
         f"{ps} حاصل په هکتار کې", higher_is="better",
         description="From the yearbook's national yield table. The yearbook has no yields by province.")
      for key, name, prs, ps in YIELD_CROPS),
    _i("agri.animals_treated", "agriculture", "Animals treated or vaccinated by veterinary services", "animals", "count",
       "حیوانات تداوی یا واکسین‌شده", "درملنه یا واکسین شوي حیوانات", aggregation="sum",
       description="Livestock, pets and poultry treated or vaccinated in the year, from the yearbook's national table. "
                   "It counts treatments, not the number of animals kept. The table's measurement column says heads, "
                   "number, collars (dogs and cats) or birds, but every kind is counted in animals. The table gives "
                   "no total, so none is made here."),
    # transport, infrastructure
    _i("transport.road_km", "transport", "Mapped road length (OSM)", "km", "length", "طول سرک", "د سړک اوږدوالی",
       decimals=0, aggregation="sum", is_derived=True, preferred=("derived",),
       derivation="Sum of the lengths of OpenStreetMap roads (motorway to track, with residential streets) inside the "
                  "unit. A road that crosses a province boundary is cut there, so each province counts the part inside "
                  "it. The national figure is the sum of the provinces."),
    _i("transport.main_road_km", "transport", "Mapped main roads, trunk to secondary (OSM)", "km", "length",
       decimals=0, aggregation="sum", is_derived=True, preferred=("derived",),
       derivation="Sum of the lengths of OpenStreetMap trunk, primary and secondary roads, with their links (and "
                  "motorways, if any are mapped), inside the unit. Roads are cut at province boundaries, as for "
                  "mapped road length."),
    _i("transport.road_density", "transport", "Road density (OSM)", "km per 100 km²", "density", decimals=1,
       is_derived=True, preferred=("derived",), derivation="Mapped road km / area x 100."),
    # land and water
    _i("land.elevation_mean", "land", "Mean elevation (terrain model)", "m", "length", "ارتفاع اوسط (مدل زمین)",
       "منځنی لوړوالی (د ځمکې ماډل)", decimals=0,
       description="Area-weighted mean of the cells, about 500 m across, of the SRTM-based terrain tiles inside the "
                   "boundary. A modelled figure: it is not the height of the highest or the lowest point."),
    _i("land.canal_km", "land", "Mapped canal length (OSM)", "km", "length", "طول کانال‌های نقشه‌شده",
       "د نقشه شویو کانالونو اوږدوالی", decimals=0, aggregation="sum", is_derived=True, preferred=("derived",),
       derivation="Sum of the lengths of OpenStreetMap canals inside the unit. A canal that crosses a province boundary "
                  "is cut there, so each province counts the part inside it. The national figure is the sum of the "
                  "provinces. Many irrigation canals are not mapped."),
    # land cover, ESA WorldCover 2021 (expansion step 7): one share per class, and two areas
    *(_i(f"land.cover_{key}_pct", "land", f"{name}, share of area (WorldCover)", "%", "percent",
         f"{prs}، سهم از مساحت (WorldCover)", f"{ps}، د مساحت برخه (WorldCover)", decimals=1,
         description=f"Share of the classified area that ESA WorldCover 2021 maps as {name.lower()}. {extra}".rstrip()
         + _WC_METHOD)
      for key, name, prs, ps, extra in _WORLDCOVER),
    _i("land.cropland_km2", "land", "Cropland area (WorldCover)", "km²", "area", "مساحت زمین زراعتی (WorldCover)",
       "د کرنیزې ځمکې مساحت (WorldCover)", decimals=0, aggregation="sum",
       description="Area that ESA WorldCover 2021 maps as cropland. " + _WC_CROP + _WC_METHOD),
    _i("land.builtup_km2", "land", "Built-up area (WorldCover)", "km²", "area", "مساحت ساخته‌شده (WorldCover)",
       "د جوړې شوې سیمې مساحت (WorldCover)", decimals=1, aggregation="sum",
       description="Area that ESA WorldCover 2021 maps as built-up. " + _WC_BUILT + _WC_METHOD),
    # organisations, displacement, hazards, food security
    # GSIA yearbook of communication and transport: province tables. The tables of antennas and towers are not loaded.
    _i("telecom.post_offices", "telecom", "Post offices", "post offices", "count", "دفاتر پستی", "پوستي دفترونه",
       aggregation="sum", description="Post offices of the Ministry of Communication and Information Technology, by "
                                       "province, as the yearbook lists them. For 2023-24 the yearbook gives only "
                                       "the national figure."),
    _i("telecom.postal_revenue", "telecom", "Postal revenue", "thousand AFN", "currency", "عواید پستی", "پوستي عواید",
       decimals=1, aggregation="sum", description="Revenue of the postal services by province, from the yearbook. "
                                                   "For 2023-24 the yearbook gives only the national figure."),
    _i("telecom.fixed_lines", "telecom", "Fixed telephone lines (government and private)", "lines", "count",
       "خطوط تلفون ثابت", "د ثابت تلیفون لینونه", aggregation="sum",
       description="Government and private fixed telephones by province. The yearbook splits them into DIGF and CDMA "
                   "lines and does not say more about the two. It gives the same CDMA count for 2023-24, 2024-25 and "
                   "2025-26 in every province, so changes in the total come from DIGF lines only. Its national table "
                   "calls the total fixed line and wireless, so the CDMA lines are probably wireless, not wired."),
    # GSIA yearbook of investment, enterprises and NGOs (Ministry of Economy): province tables.
    _i("org.ngos", "organizations", "Active NGOs by base province (Ministry of Economy)", "organisations", "count",
       "موسسات غیر دولتی فعال به تفکیک ولایت محل استقرار", "فعالې نادولتي موسسې د استقرار د ولایت له مخې",
       aggregation="sum",
       description="Active domestic and international non-governmental organisations, as the Ministry of Economy "
                   "lists them in the yearbook. The table counts each NGO in one province, apparently where it is "
                   "based. It is not the number of NGOs that work in a province: Maidan Wardak and Paktika have no "
                   "NGO in this table, yet the yearbook lists 100 and 108 NGO projects there."),
    _i("org.ngo_projects", "organizations", "NGO development projects", "projects", "count",
       "پروژه‌های انکشافی موسسات غیر دولتی", "د نادولتي موسسو پراختیایي پروژې", aggregation="sum",
       description="Development projects of NGOs by sector and province, as reported to the Ministry of Economy."),
    _i("org.ngo_spending", "organizations", "NGO development project spending", "US$", "currency",
       "مصارف پروژه‌های انکشافی موسسات غیر دولتی", "د نادولتي موسسو د پراختیایي پروژو لګښت", aggregation="sum",
       description="What NGOs reported to the Ministry of Economy as spent on their development projects, by sector "
                   "and province, in US dollars. It is spending reported, not a budget or a pledge. The total is the "
                   "yearbook's own Total column. In 28 of the 34 provinces, and for the whole country, it is less than "
                   "the sectors printed beside it add up to. The note on the totals names the sectors it leaves out "
                   "and the provinces where it adds up; a province's gap is its sectors added up, minus its total."),
    _i("org.partners", "organizations", "Humanitarian partners present (3W)", "organisations", "count",
       "شرکای بشردوستانه", "بشردوستانه شریکان", is_derived=True, preferred=("derived",)),
    _i("disp.idps", "displacement", "Internally displaced persons", "people", "count", "بیجاشدگان داخلی",
       "کورني بې ځایه شوي", aggregation="sum", preferred=("iom.dtm", "unhcr.refugees"),
       description="People displaced inside Afghanistan, from two sources kept side by side, each named on its "
                   "values. IOM's Displacement Tracking Matrix (baseline assessment, 2017 to December 2022) counts all "
                   "IDPs present in each place, whatever the reason they left home. UNHCR counts conflict-related IDPs "
                   "under its mandate, for the whole country, each year from 1990; its newest year is a mid-year "
                   "figure. They measure different things, so the two series are not one trend."),
    _i("disp.idps_cma", "displacement", "IDPs present (IOM Climate and Mobility assessment)", "people", "count",
       "بیجاشدگان داخلی (ارزیابی اقلیم و تحرک IOM)", "کورني بې ځایه شوي (د IOM د اقلیم او خوځښت ارزونه)",
       aggregation="sum", preferred=("iom.dtm",),
       description="People displaced inside Afghanistan and present in each place, as counted by the Climate and "
                   "Mobility assessment of IOM's Displacement Tracking Matrix (rounds of January 2025, May 2025 and "
                   "January 2026). It counts IDPs whatever the reason they left home: in January 2026, 69 percent "
                   "nationally gave no reason and 16 percent named a natural disaster. So it is not a count of people "
                   "displaced by climate. It is a separate IOM operation from the baseline assessment behind "
                   "'Internally displaced persons' (IOM DTM baseline series), which ends in December 2022, so the two "
                   "series are not one trend."),
    _i("disp.returnees", "displacement", "Refugees returned to Afghanistan", "people", "count",
       "مهاجرین عودت‌کننده به افغانستان", "افغانستان ته راستانه شوي کډوال", aggregation="sum",
       description="Refugees from Afghanistan who came back during the year, as UNHCR counts them (its 'returned "
                   "refugees'). It counts only people UNHCR held as refugees, so it is not a count of every Afghan who "
                   "came back. UNHCR's newest year is a mid-year figure: returns from January to June only."),
    _i("disp.refugees_abroad", "displacement", "Refugees from Afghanistan abroad", "people", "count",
       "مهاجرین افغان در خارج", "په بهر کې افغان کډوال", aggregation="sum",
       description="Refugees from Afghanistan in other countries, as UNHCR counts them, in total and by country of "
                   "asylum. From 2025 UNHCR also reports 'other people in need of international protection' from "
                   "Afghanistan, apart from refugees (a statistic of its own). In 2025, the year that group first "
                   "appears, the refugee figure fell by more than half, most of it in Iran. UNHCR's file does not say "
                   "how many people it moved from one group to the other. UNHCR's newest year is a mid-year figure."),
    _i("disp.oip_abroad", "displacement", "Other people in need of international protection from Afghanistan abroad",
       "people", "count", "سایر افغان‌های نیازمند حمایت بین‌المللی در خارج",
       "په بهر کې نور افغانان چې نړیوالې ساتنې ته اړتیا لري", aggregation="sum",
       description="People from Afghanistan outside the country who likely need international protection but whom "
                   "UNHCR does not count as refugees or asylum-seekers, in total and by country of asylum. UNHCR "
                   "reports this group for Afghans from 2025; the file has no figure for earlier years. They are not "
                   "part of the refugee figures. UNHCR's newest year is a mid-year figure."),
    _i("disp.asylum_seekers_abroad", "displacement", "Asylum-seekers from Afghanistan abroad", "people", "count",
       aggregation="sum"),
    _i("hazard.quakes_m4", "hazards", "Earthquakes M4+ since 1990", "events", "count", is_derived=True,
       preferred=("derived",),
       description="Earthquakes of magnitude 4.0 or more since 1990 whose epicentre lies in the place, as recorded in "
                   "the USGS ComCat catalogue. 0 means none is recorded. The epicentre is where the rupture began: the "
                   "count says nothing about damage, and strong shaking can reach places with no epicentre.",
       derivation="Count of the USGS ComCat earthquakes of magnitude 4.0 or more since 1 January 1990 whose epicentre "
                  "lies inside the unit (COD-AB v04 districts; provinces and the country add up their districts). "
                  "Every unit gets a value: the USGS query covers the whole country, so a unit with no epicentre "
                  "gets 0."),
    _i("hazard.disaster_incidents", "hazards", "Natural disaster incidents", "incidents", "count", aggregation="sum"),
    _i("hazard.disaster_affected", "hazards", "People affected by natural disasters", "people", "count", aggregation="sum"),
    _i("food.ipc_phase", "food_security", "Acute food insecurity phase (area-weighted, FEWS NET)", "IPC phase", "index",
       decimals=1, higher_is="worse",
       description="FEWS NET's map of the current situation on the IPC scale (1 Minimal to 5 Famine), laid over "
                   "each province and district. 'Total' is the mean phase weighted by area, not by population. "
                   "'Worst' is, for a district, the highest phase that covers at least 1 percent of it, not counting "
                   "thin strips less than 2 km wide, and for a province, the highest of its districts' worst phases. "
                   "FEWS NET's projections are not included."),
]

# Industry and mining: national tables of the GSIA industry yearbook. The quantity of each mineral is an indicator of
# its own, in the unit the table gives. The names keep the table's words; where its English spelling is read as a
# mineral name ("Nephrid", "Fluoride"), the description says so.
_MINING = (  # key, name, unit, unit type, Dari, Pashto, description
    ("coal", "Coal extracted", "thousand tonnes", "mass", "استخراج زغال سنگ", "د ډبرو سکرو استخراج",
     "The table lists coal in two rows. This figure adds them; the breakdown shows each."),
    ("natural_gas", "Natural gas extracted", "million m³", "other", "استخراج گاز طبیعی", "د طبیعي ګاز استخراج", None),
    ("crude_oil", "Crude oil extracted", "thousand tonnes", "mass", "استخراج نفت خام", "د خامو تېلو استخراج", None),
    ("salt", "Salt extracted", "tonnes", "mass", "استخراج نمک", "د مالګې استخراج", None),
    ("plaster_stone", "Plaster stone extracted", "tonnes", "mass", "استخراج سنگ گچ", "د ګچ ډبرې استخراج",
     "\"Plaster Stone\" in the yearbook's table."),
    ("limestone", "Limestone extracted", "tonnes", "mass", "استخراج سنگ چونه", "د چونې ډبرې استخراج", None),
    ("marble", "Marble extracted", "tonnes", "mass", "استخراج سنگ مرمر", "د مرمر ډبرې استخراج", None),
    ("rukham_stone", "Rukham stone extracted", "tonnes", "mass", "استخراج سنگ رخام", "د رخام ډبرې استخراج",
     "\"Rukhm Stone\" in the yearbook's table, listed apart from marble."),
    ("building_stone", "Building stone extracted", "thousand m³", "other", "استخراج سنگ تعمیراتی",
     "د ودانیزې ډبرې استخراج", None),
    ("sand_grit", "Sand and grit extracted", "thousand m³", "other", "استخراج ریگ و جغل", "د شګې او جغل استخراج", None),
    ("lapis_lazuli", "Lapis lazuli extracted", "tonnes", "mass", "استخراج لاجورد", "د لاجوردو استخراج", None),
    ("emerald", "Emerald extracted", "carats", "other", "استخراج زمرد", "د زمردو استخراج", None),
    ("talc", "Talc extracted", "tonnes", "mass", "استخراج تالک", "د تالک استخراج", None),
    ("lead_zinc", "Lead and zinc extracted", "tonnes", "mass", "استخراج سرب و جست", "د سرپو او جستو استخراج", None),
    ("nephrite", "Nephrite extracted", "tonnes", "mass", "استخراج نفرایت", "د نفرایټ استخراج",
     "The yearbook's English table writes \"Nephrid\"; read here as nephrite."),
    ("fluorite", "Fluorite extracted", "tonnes", "mass", "استخراج فلورایت", "د فلورایټ استخراج",
     "The yearbook's English table writes \"Fluoride\"; read here as fluorite."),
    ("serpentine", "Serpentine extracted", "tonnes", "mass", "استخراج سرپنتین", "د سرپنتین استخراج", None),
    ("chromite", "Chromite extracted", "tonnes", "mass", "استخراج کرومایت", "د کرومایټ استخراج", None),
)
INDICATORS += [
    _i("mining.value", "industry", "Value of mining output", "million AFN", "currency", "ارزش تولیدات معادن",
       "د کانونو د تولیداتو ارزښت", decimals=0, aggregation="sum",
       description="Value of what was mined in the year, by mineral, as reported to GSIA. It is not a figure of "
                   "reserves, and the table does not say which mines the output came from. The totals of different "
                   "years do not cover the same minerals; the notes on each total say which are missing."),
    *(_i(f"mining.{key}", "industry", name, unit, unit_type, prs, ps, decimals=0, aggregation="sum", description=desc)
      for key, name, unit, unit_type, prs, ps, desc in _MINING),
    _i("industry.private_value", "industry", "Production value of private industry (companies that reported)",
       "million AFN", "currency", "ارزش تولیدات صنایع خصوصی", "د خصوصي صنایعو د تولیداتو ارزښت", decimals=1,
       aggregation="sum",
       description="By ISIC division. Only companies that gave their figures to GSIA are counted, so a change "
                   "between years is partly a change in who reported."),
    _i("industry.private_companies", "industry", "Private industrial companies that reported to GSIA", "companies",
       "count", "شرکت‌های صنعتی خصوصی گزارش‌دهنده", "راپور ورکوونکي خصوصي صنعتي شرکتونه", aggregation="sum",
       description="By ISIC division. This is the number of companies in the yearbook's table, not a register of "
                   "factories, and it does not show whether a company not listed is working."),
]

# Grand totals of GSIA's trade and transit tables. The rows behind each total are in stat.trade_flow.
_TRADE_PARTS = "The rows of its tables are listed under the figure."
INDICATORS += [
    _i("trade.exports", "economy", "Exports of goods (GSIA trade tables)", "US$", "currency", "صادرات اموال",
       "د توکو صادرات", aggregation="sum",
       description="Grand total of GSIA's table of exports by sector and commodity for the solar year. " + _TRADE_PARTS
                   + " It is not the World Bank's figure of exports of goods and services."),
    _i("trade.imports", "economy", "Imports of goods (GSIA trade tables)", "US$", "currency", "واردات اموال",
       "د توکو واردات", aggregation="sum",
       description="Grand total of GSIA's table of imports by sector and commodity for the solar year. " + _TRADE_PARTS
                   + " The file does not say whether it includes the duty-free imports, which GSIA lists apart."),
    _i("trade.duty_free_imports", "economy", "Duty-free imports (GSIA trade tables)", "US$", "currency",
       "واردات معاف از محصول", "له محصول څخه معاف واردات", aggregation="sum",
       description="Grand total of GSIA's table of duty-free imports by commodity for the solar year. " + _TRADE_PARTS
                   + " The file does not say whether the imports table already includes these."),
    _i("trade.reexports", "economy", "Re-exports (GSIA trade tables)", "US$", "currency", "صادرات مجدد",
       "بیا صادرات", aggregation="sum",
       description="Grand total of GSIA's table of re-exports by commodity (Table 14) for the solar year. The file's "
                   "other two tables give the same total by producing country and by country of destination. "
                   + _TRADE_PARTS),
    _i("trade.transit", "economy", "Goods in transit (GSIA transit tables)", "tonnes", "mass", "اموال ترانزیتی",
       "ترانزیتي توکي", aggregation="sum",
       description="Grand total of GSIA's table of transit by commodity for the solar year, in tonnes. The file "
                   "gives no value. " + _TRADE_PARTS),
]

# Counts of the records in two funders' own lists. The records are in org.project.
_FINANCING = (" The records are listed under the figure. It counts financing records, not works built, and no "
              "money is added up.")
INDICATORS += [
    _i("dev.wb_projects", "economy", "World Bank projects listed for Afghanistan", "projects", "count",
       "پروژه‌های بانک جهانی برای افغانستان", "د افغانستان لپاره د نړیوال بانک پروژې",
       description="Number of records in the World Bank's projects list for Afghanistan, whatever their status: "
                   "pipeline, active, closed or dropped." + _FINANCING),
    _i("dev.adb_activities", "economy", "Asian Development Bank grants and loans listed for Afghanistan", "records",
       "count", "کمک‌های بلاعوض و قرضه‌های بانک انکشاف آسیایی برای افغانستان",
       "د افغانستان لپاره د آسیا پرمختیایي بانک بلاعوضه مرستې او پورونه",
       description="Number of grant and loan records in the Asian Development Bank's activity file for Afghanistan, "
                   "whatever their status. One project can have several records." + _FINANCING),
]

DHS_INDICATORS = {
    # DHS indicator id -> (our id, name, unit, higher_is)
    "CM_ECMR_C_U5M": ("health.u5mr", "Under-five mortality rate", "per 1,000 live births", "worse"),
    "CM_ECMR_C_IMR": ("health.imr", "Infant mortality rate", "per 1,000 live births", "worse"),
    "FE_FRTR_W_TFR": ("pop.tfr", "Total fertility rate", "children per woman", "neutral"),
    "RH_DELP_C_DHF": ("health.facility_delivery", "Births in a health facility", "%", "better"),
    "RH_DELA_C_SKP": ("health.skilled_birth", "Births assisted by a skilled provider", "%", "better"),
    "CH_VACC_C_BAS": ("health.vacc_basic", "Children 12-23 months with all basic vaccinations", "%", "better"),
    "ED_LITR_W_LIT": ("edu.literacy_15_49_f", "Literacy, women 15-49", "%", "better"),
    "ED_LITR_M_LIT": ("edu.literacy_15_49_m", "Literacy, men 15-49", "%", "better"),
    "ED_EDUC_W_NED": ("edu.no_education_f", "Women 15-49 with no education", "%", "worse"),
    "HC_ELEC_H_ELC": ("energy.electricity_hh", "Households with electricity", "%", "better"),
    "WS_SRCE_H_IMP": ("water.improved_source_hh", "Households using an improved water source", "%", "better"),
    "WS_TLET_H_IMP": ("water.improved_sanitation_hh", "Households using improved sanitation", "%", "better"),
    "HC_HEFF_H_MPH": ("telecom.mobile_phone_hh", "Households with a mobile phone", "%", "better"),
    "HC_HEFF_H_RDO": ("telecom.radio_hh", "Households with a radio", "%", "better"),
    "HC_HEFF_H_TLV": ("telecom.tv_hh", "Households with a television", "%", "better"),
    "FP_CUSM_W_MOD": ("health.modern_contraception", "Modern contraceptive use, married women", "%", "neutral"),
    "RH_ANCP_W_SKP": ("health.anc_skilled", "Antenatal care from a skilled provider", "%", "better"),
    "HC_WIXQ_P_LOW": ("econ.wealth_lowest_quintile", "Population in the lowest wealth quintile", "%", "worse"),
}

WB_INDICATORS = {
    # World Bank code -> (our id, domain, name, unit, unit_type, decimals, higher_is)
    "SP.POP.TOTL": ("pop.total", "population", "Population", "people", "count", 0, "neutral"),
    "SP.POP.GROW": ("pop.growth", "population", "Population growth (annual)", "%", "percent", 2, "neutral"),
    "SP.URB.TOTL.IN.ZS": ("pop.urban_share", "population", "Urban share of population", "%", "percent", 1, "neutral"),
    "SP.DYN.LE00.IN": ("health.life_expectancy", "health", "Life expectancy at birth", "years", "years", 1, "better"),
    "SP.DYN.TFRT.IN": ("pop.tfr", "population", "Total fertility rate", "children per woman", "ratio", 2, "neutral"),
    "SP.DYN.CBRT.IN": ("pop.birth_rate", "population", "Crude birth rate", "per 1,000 people", "rate", 1, "neutral"),
    "SP.DYN.CDRT.IN": ("pop.death_rate", "population", "Crude death rate", "per 1,000 people", "rate", 1, "worse"),
    "SH.DYN.MORT": ("health.u5mr", "health", "Under-five mortality rate", "per 1,000 live births", "rate", 1, "worse"),
    "SH.STA.MMRT": ("health.mmr", "health", "Maternal mortality ratio (modelled estimate)", "per 100,000 live births", "rate", 0, "worse"),
    "NY.GDP.MKTP.CD": ("econ.gdp_usd", "economy", "GDP (current US$)", "US$", "currency", 0, "neutral"),
    "NY.GDP.PCAP.CD": ("econ.gdp_pc_usd", "economy", "GDP per capita (current US$)", "US$", "currency", 0, "better"),
    "NY.GDP.MKTP.KD.ZG": ("econ.gdp_growth", "economy", "GDP growth (annual)", "%", "percent", 1, "better"),
    "FP.CPI.TOTL.ZG": ("econ.inflation", "economy", "Inflation, consumer prices", "%", "percent", 1, "worse"),
    "NE.EXP.GNFS.CD": ("econ.exports_usd", "economy", "Exports of goods and services", "US$", "currency", 0, "neutral"),
    "NE.IMP.GNFS.CD": ("econ.imports_usd", "economy", "Imports of goods and services", "US$", "currency", 0, "neutral"),
    "NV.AGR.TOTL.ZS": ("econ.agri_share_gdp", "economy", "Agriculture, value added (% of GDP)", "%", "percent", 1, "neutral"),
    "NV.IND.TOTL.ZS": ("econ.industry_share_gdp", "economy", "Industry, value added (% of GDP)", "%", "percent", 1, "neutral"),
    "PA.NUS.FCRF": ("econ.fx_afn_usd", "economy", "Official exchange rate (AFN per US$, period average)", "AFN", "currency", 2, "neutral"),
    "DT.ODA.ODAT.CD": ("econ.oda_usd", "economy", "Net official development assistance received", "US$", "currency", 0, "neutral"),
    "SL.UEM.TOTL.ZS": ("econ.unemployment", "economy", "Unemployment (modelled ILO estimate)", "%", "percent", 1, "worse"),
    "SL.TLF.CACT.FE.ZS": ("econ.lfp_female", "economy", "Female labour force participation (modelled ILO)", "%", "percent", 1, "better"),
    "EG.ELC.ACCS.ZS": ("energy.electricity_access", "energy", "Access to electricity", "% of population", "percent", 1, "better"),
    "EG.ELC.RNEW.ZS": ("energy.renewable_electricity", "energy", "Renewable electricity output", "% of total", "percent", 1, "better"),
    "IT.NET.USER.ZS": ("telecom.internet_users", "telecom", "Individuals using the internet", "% of population", "percent", 1, "better"),
    "IT.CEL.SETS.P2": ("telecom.mobile_subs", "telecom", "Mobile cellular subscriptions", "per 100 people", "rate", 1, "better"),
    "SE.ADT.LITR.ZS": ("edu.literacy_adult", "education", "Adult literacy rate (15+)", "%", "percent", 1, "better"),
    "SE.PRM.ENRR": ("edu.ger_primary", "education", "Gross enrolment ratio, primary", "%", "percent", 1, "better"),
    "SH.H2O.BASW.ZS": ("water.basic_water", "water", "People using at least basic drinking water", "%", "percent", 1, "better"),
    "SH.STA.BASS.ZS": ("water.basic_sanitation", "water", "People using at least basic sanitation", "%", "percent", 1, "better"),
    "AG.LND.AGRI.ZS": ("agri.land_share", "agriculture", "Agricultural land (% of land area)", "%", "percent", 1, "neutral"),
    "AG.LND.FRST.ZS": ("env.forest_share", "environment", "Forest area (% of land area)", "%", "percent", 2, "better"),
    "SI.POV.NAHC": ("econ.poverty_national", "economy", "Poverty headcount, national poverty line", "%", "percent", 1, "worse"),
    # Not listed: EN.ATM.CO2E.PC (CO2 per capita) and SM.POP.REFG.OR (refugees by origin). On 30 Nov 2026 the API
    # answered that both were deleted or archived. Refugees come from UNHCR directly (unhcr.refugees).
}
