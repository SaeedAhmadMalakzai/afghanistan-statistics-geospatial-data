"""GSIA statistical yearbooks: province tables for health, education, agriculture, communication and NGOs.

Each table is described by explicit column positions (checked against the
published workbook). A row labelled 'Total' is stored for Afghanistan, and the
province rows are checked against it: a gap of more than 1% becomes a review
finding instead of being hidden.

The agriculture yearbook also has national tables by year (one row per crop). They
give the two years before the province tables. Those rows are stored for Afghanistan
only, and their newest year is checked against the total of the province table.

The health yearbook's province tables count only the Ministry of Public Health (and private pharmacies). Its
national table 6-2, which adds other ministries and private providers, is read into indicators of its own.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from itertools import combinations
from statistics import median

from ...stats.indicators import INDICATORS
from ..framework import Ctx, Fetched, Matcher, connector, download, ensure_indicators, parse_number, raw_path, solar_year_period
from ..sheets import load_rows

COMMON = dict(estimate_type="administrative", confidence="medium", verification_status="verified",
              boundary_basis="GSIA provinces (34)")
NATIONAL = {**COMMON, "boundary_basis": "National"}       # a row of a table that has no provinces
MISMATCH_TOLERANCE = 0.01


@dataclass(frozen=True)
class Col:
    col: int
    indicator: str
    period: str
    disagg: str = "total"
    note: str | None = None      # a note for this column only, after the table's note


@dataclass(frozen=True)
class TableSpec:
    sheet: str
    first_row: int
    label_cols: tuple[int, ...]
    cols: tuple[Col, ...]
    note: str | None = None
    provinces: int = 34          # how many provinces the table lists (cotton: only those that grow it)
    skip: str | None = None      # labels that are neither a province nor the total (region subtotals)
    # (year, other year): when the year's columns print exactly the other year's figures in every row, both years'
    # values say so in their note and a reviewer is told. The values stay as printed (see _repeated_years).
    repeats: tuple[tuple[str, str], ...] = ()
    methodology: str | None = None              # the method of these values; None: the dataset's
    # Indicators whose 'total' column should be the sum of the sector columns beside it, row by row. A total that is
    # not stays as printed, and its note says so (see _sector_total_notes).
    sector_totals: tuple[str, ...] = ()
    # (indicator, breakdown) columns that may print one figure for every year: if every row does, each value says so
    # in its note (see _same_every_year_notes).
    same_every_year: tuple[tuple[str, str], ...] = ()
    # The note of the total row (Afghanistan) in place of `note`, when `note` speaks of provinces only.
    national_note: str | None = None


@dataclass(frozen=True)
class SeriesSpec:
    """A national table by year: one row per item, one column per year. Stored for Afghanistan only."""
    sheet: str
    first_row: int
    label_col: int
    years: tuple[tuple[int, str], ...]              # (column, period), newest first as in the sheet
    rows: tuple[tuple[str, str, str], ...]          # (row label, indicator, breakdown)
    note: str | None = None
    basis: str = COMMON["boundary_basis"]           # NATIONAL's when the item has no province table at all
    methodology: str | None = None                  # the method of these values; None: the dataset's
    # When a row's newest figure is more than `jump` times the one of the year before, or less than 1/jump of it, the
    # values this series stores for that row say so in their note (see _jump_note). None: no such check.
    jump: float | None = None


def _years(indicator: str, first_col: int, years: tuple[str, ...], step: int = 1, disagg: str = "total") -> list[Col]:
    return [Col(first_col + i * step, indicator, y, disagg) for i, y in enumerate(years)]


Y3 = ("2022-23", "2023-24", "2024-25")

HEALTH = (
    TableSpec("6-3", 3, (1, 0), tuple(_years("health.labs", 2, Y3) + _years("health.beds", 5, Y3)
                                      + _years("health.hospitals", 8, Y3))),
    TableSpec("6-4", 4, (1, 0), tuple(
        c for i, y in enumerate(Y3) for c in (Col(2 + 3 * i, "health.shc", y), Col(3 + 3 * i, "health.bhc", y),
                                              Col(4 + 3 * i, "health.chc", y)))),
    TableSpec("6-6", 3, (1, 0), tuple(_years("health.pharmacies", 2, Y3, disagg="public")
                                      + _years("health.pharmacies", 5, Y3, disagg="private")
                                      + _years("health.pharmacies", 8, Y3))),
    # The 2022-23 columns of this table repeat the 2023-24 columns in every row (the 2024-25 yearbook).
    TableSpec("6-8", 3, (1, 0), tuple(
        c for i, y in enumerate(("2024-25", "2023-24", "2022-23"))
        for c in (Col(2 + 3 * i, "health.doctors", y, "f"), Col(3 + 3 * i, "health.doctors", y, "m"),
                  Col(4 + 3 * i, "health.doctors", y))), repeats=(("2022-23", "2023-24"),)),
)

# Table 6-2 of the health yearbook: national figures by year that include other ministries and administrations, and
# private providers. The province tables above count only the Ministry of Public Health (and private pharmacies), so
# these rows are indicators of their own, for Afghanistan only. A row is found by its number in column A, and its
# label must still say what the row is. Row number -> (label, indicator, breakdown).
HEALTH_NATIONAL_SHEET = "6-2"
HEALTH_NATIONAL_ROWS = {
    "1": ("total number of hospitals", "health.hospitals_all", "total"),
    "1-1": ("emirate hospitals", "health.hospitals_all", "government"),
    "1-2": ("private hospitals", "health.hospitals_all", "private"),
    "2": ("bed in public hospitals", "health.beds_gov", "total"),
    "3": ("doctors", "health.doctors_gov", "total"),
    "3-1": ("male", "health.doctors_gov", "m"),
    "3-2": ("female", "health.doctors_gov", "f"),
    "11": ("pharmacies", "health.pharmacies_all", "total"),
    "11-1": ("emirate pharmacies", "health.pharmacies_all", "government"),
    "11-2": ("private pharmacies", "health.pharmacies_all", "private"),
    "12": ("total laboratories", "health.labs_all", "total"),
    "12-1": ("emirate laboratories", "health.labs_all", "government"),
    "12-2": ("private laboratories", "health.labs_all", "private"),
}
_ALL_PROVIDERS = ("Yearbook table 6-2, for Afghanistan only. 'government' counts the {0} of all ministries and "
                  "administrations, 'private' the private {0}.")
HEALTH_NATIONAL_NOTES = {
    "health.hospitals_all": _ALL_PROVIDERS.format("hospitals"),
    "health.labs_all": _ALL_PROVIDERS.format("laboratories"),
    "health.pharmacies_all": _ALL_PROVIDERS.format("pharmacies"),
    "health.beds_gov": "Yearbook table 6-2, for Afghanistan only: beds in the hospitals of all ministries and "
                       "administrations. Beds in private hospitals are not given.",
    "health.doctors_gov": "Yearbook table 6-2, for Afghanistan only. Its 2024-25 total is the total of table 6-7, "
                          "which counts doctors by ministry and administration. The yearbook does not say if private "
                          "doctors are counted.",
}

EDUCATION = (
    TableSpec("4-2-", 2, (1,), (Col(2, "edu.gpi_primary", "2024-25"), Col(3, "edu.ger_primary", "2024-25", "f"),
                                Col(4, "edu.ger_primary", "2024-25", "m"), Col(5, "edu.ger_primary", "2024-25"))),
    TableSpec("4-8", 4, (5,), (Col(6, "edu.students", "2024-25", "public_f"), Col(7, "edu.students", "2024-25", "public_m"),
                               Col(8, "edu.students", "2024-25", "public"), Col(9, "edu.students", "2024-25", "private_f"),
                               Col(10, "edu.students", "2024-25", "private_m"), Col(11, "edu.students", "2024-25", "private"),
                               Col(12, "edu.students", "2024-25"))),
    TableSpec("4-9", 4, (5,), (Col(6, "edu.teachers", "2024-25", "public_f"), Col(7, "edu.teachers", "2024-25", "public_m"),
                               Col(8, "edu.teachers", "2024-25", "public"), Col(9, "edu.teachers", "2024-25", "private_f"),
                               Col(10, "edu.teachers", "2024-25", "private_m"), Col(11, "edu.teachers", "2024-25", "private"),
                               Col(12, "edu.teachers", "2024-25"))),
    TableSpec("4-11", 4, (1,), (Col(2, "edu.schools", "2024-25", "public_primary"),
                                Col(3, "edu.schools", "2024-25", "public_lower_secondary"),
                                Col(4, "edu.schools", "2024-25", "public_upper_secondary"),
                                Col(5, "edu.schools", "2024-25", "public"),
                                Col(6, "edu.schools", "2024-25", "private_primary"),
                                Col(7, "edu.schools", "2024-25", "private_lower_secondary"),
                                Col(8, "edu.schools", "2024-25", "private_upper_secondary"),
                                Col(9, "edu.schools", "2024-25", "private"),
                                Col(10, "edu.schools", "2024-25"))),
)

FRUITS = ("peach", "almond", "pomegranate", "apple", "grape")
VEGETABLES = ("okra", "tomato", "eggplant", "carrot", "onion", "potato")
PULSES = ("mung_beans", "peas", "beans")
VINE_CROPS = ("cucumber", "melon", "watermelon")
Y = "2025-26"

# What each agriculture table reports. The yearbook's source line names the Ministry of Agriculture, Irrigation and
# Livestock (MAIL) under every table. The crop text is the one these values always carried.
CROP_METHOD = "Crop area and production estimates from MAIL reported to GSIA."
COOP_METHOD = ("Counts of active agricultural cooperatives and their members, as the Ministry of Agriculture, "
               "Irrigation and Livestock reported them to GSIA.")
LAND_METHOD = ("Land-use estimates of the Ministry of Agriculture, Irrigation and Livestock reported to GSIA, in "
               "thousand hectares.")
VET_METHOD = ("Animals treated or vaccinated by veterinary services, as the Ministry of Agriculture, Irrigation and "
              "Livestock reported them to GSIA.")
BALANCE_METHOD = ("Cereal balance sheet of the Ministry of Agriculture, Irrigation and Livestock reported to GSIA: "
                  "what the country needs, grows and imports, in thousand tonnes.")


def _pairs(prod: str, area: str, first_col: int, items: tuple[str, ...]) -> tuple[Col, ...]:
    """Production then area, side by side, for each item of a group."""
    return tuple(c for i, item in enumerate(items)
                 for c in (Col(first_col + 2 * i, prod, Y, item), Col(first_col + 2 * i + 1, area, Y, item)))


AGRICULTURE = (
    TableSpec("Irrigated and Rain-fed Wheat", 3, (1,), (
        Col(2, "agri.wheat_prod", Y, "irrigated"), Col(3, "agri.wheat_area", Y, "irrigated"),
        Col(4, "agri.wheat_prod", Y, "rainfed"), Col(5, "agri.wheat_area", Y, "rainfed"),
        Col(6, "agri.wheat_prod", Y), Col(7, "agri.wheat_area", Y)), methodology=CROP_METHOD),
    # The sheet heads the area columns "Production Hectar". They are areas: their totals are the ones the
    # national area table gives for grape and almond.
    TableSpec(" Production of major fruits", 3, (1,), _pairs("agri.fruit_prod", "agri.fruit_area", 2, FRUITS),
              methodology=CROP_METHOD),
    TableSpec(" Area and Production of Maize", 3, (1,), (
        Col(2, "agri.barley_prod", Y), Col(3, "agri.barley_area", Y), Col(4, "agri.rice_prod", Y),
        Col(5, "agri.rice_area", Y), Col(6, "agri.maize_prod", Y), Col(7, "agri.maize_area", Y)), methodology=CROP_METHOD),
    TableSpec("Saffron and Soybean", 3, (1,), (
        Col(2, "agri.soybean_prod", Y), Col(3, "agri.soybean_area", Y),
        Col(4, "agri.saffron_prod", Y), Col(5, "agri.saffron_area", Y)), methodology=CROP_METHOD),
    # Cotton is listed by region, with the provinces that grow it under each region.
    TableSpec("Production of Cotton ", 3, (1,), tuple(_years("agri.cotton_prod", 2, ("2025-26", "2024-25", "2023-24"))
                                                      + _years("agri.cotton_area", 5, ("2025-26", "2024-25", "2023-24"))),
              provinces=18, skip=r"\bregion$",
              note="The table lists only the 18 provinces where cotton is grown.", methodology=CROP_METHOD),
    TableSpec("Area of \u200b\u200bmajor vegetable", 2, (1,), tuple(
        Col(2 + i, "agri.veg_area", Y, v) for i, v in enumerate(VEGETABLES)), methodology=CROP_METHOD),
    TableSpec("Production of vegetables", 2, (1,), tuple(
        Col(2 + i, "agri.veg_prod", Y, v) for i, v in enumerate(VEGETABLES)), methodology=CROP_METHOD),
    TableSpec("Area and amount of pulses", 3, (1,), _pairs("agri.pulses_prod", "agri.pulses_area", 2, PULSES),
              methodology=CROP_METHOD),
    TableSpec("Area of  vine crops", 3, (1,), _pairs("agri.vine_prod", "agri.vine_area", 2, VINE_CROPS),
              methodology=CROP_METHOD),
    TableSpec("Members of Active Cooperatives ", 3, (1,), tuple(
        _years("agri.coop_members", 2, ("2025-26", "2024-25", "2023-24"))
        + _years("agri.coops", 5, ("2025-26", "2024-25", "2023-24"))), methodology=COOP_METHOD),
)

# Rows of the national tables. Some continue an indicator of the province tables into earlier years. The others
# (cereals as a group, millet, sugar crops, oil seeds, walnut, apricot, land use) have no province table at all.
# The yield table is read as it is given, for Afghanistan only, and each yield is checked against the production and
# area tables of the same yearbook (_check_yields). The animals treated are a count of treatments, not of livestock.
# The table's measurement column says heads, number (camels), collar (dogs and cats) and birds, but every row counts
# animals. It gives no total, and a reviewer withdrew the sum this site once made, so the kinds are kept apart and no
# total is made. The site's indicator list shows only indicators with a total, so these values are stored but not
# yet shown (a change to the API, not to this loader).
# The area table of fruits, oil seeds and vegetables is read only for the earlier years of apple, peach, melon and
# watermelon, which the province tables give for 2025-26.
# Not read: the tables of vaccines produced and of plant protection (they count the ministry's work, in units that
# change from row to row), the rest of the fruit, oil seed and vegetable area table, and the national table of
# cooperatives (capital and land; its 2025-26 member figure, 1,506 thousand, does not match the province table's 15,064).
_BY_YEAR = ((2, "2025-26"), (3, "2024-25"), (4, "2023-24"))
_NATIONAL_NOTE = "National table by year. The yearbook gives no province figures for this year."
_NATIONAL_ONLY_NOTE = "National table by year. The yearbook has no province table for this."
# An orchard area more than 1.5 times the year before, or under two thirds of it, is unusual: the rows say so (_jump_note).
FRUIT_AREA_JUMP = 1.5
OIL_SEEDS = ("sesame", "flax", "mustard")
SUGAR_CROPS = ("sugar_beet", "sugar_cane")
# The yield table's rows: (row label, crop key of YIELD_CROPS, production indicator, breakdown). The crop's area
# indicator is its production indicator with _area for _prod.
YIELDS = (
    ("Wheat", "wheat", "agri.wheat_prod", "total"), ("Rice", "rice", "agri.rice_prod", "total"),
    ("Barley", "barley", "agri.barley_prod", "total"), ("Corn", "maize", "agri.maize_prod", "total"),
    ("Millet", "millet", "agri.millet_prod", "total"), ("Bean", "beans", "agri.pulses_prod", "beans"),
    ("Pease", "peas", "agri.pulses_prod", "peas"), ("Mung bean", "mung_beans", "agri.pulses_prod", "mung_beans"),
    ("Potato", "potato", "agri.veg_prod", "potato"), ("Onion", "onion", "agri.veg_prod", "onion"),
    ("Sugar beet", "sugar_beet", "agri.sugar_prod", "sugar_beet"),
    ("Sugar cane", "sugar_cane", "agri.sugar_prod", "sugar_cane"), ("Cotton", "cotton", "agri.cotton_prod", "total"),
    ("Sesame seed", "sesame", "agri.oilseed_prod", "sesame"), ("Common flax", "flax", "agri.oilseed_prod", "flax"),
    ("Mustard", "mustard", "agri.oilseed_prod", "mustard"), ("Grape", "grape", "agri.fruit_prod", "grape"),
    ("Almond", "almond", "agri.fruit_prod", "almond"), ("Walnut", "walnut", "agri.walnut_prod", "total"),
    ("Apricot", "apricot", "agri.apricot_prod", "total"),
)
AGRICULTURE_SERIES = (
    SeriesSpec(" Agricultural production", 2, 1, _BY_YEAR, (
        ("Wheat", "agri.wheat_prod", "total"), ("Rice", "agri.rice_prod", "total"),
        ("Barley", "agri.barley_prod", "total"), ("Corn", "agri.maize_prod", "total"),
        ("Beans", "agri.pulses_prod", "beans"), ("Pease", "agri.pulses_prod", "peas"),
        ("Mung bean", "agri.pulses_prod", "mung_beans"), ("Potatoes", "agri.veg_prod", "potato"),
        ("Onions", "agri.veg_prod", "onion"), ("Grape", "agri.fruit_prod", "grape"),
        ("Almond", "agri.fruit_prod", "almond")), _NATIONAL_NOTE, methodology=CROP_METHOD),
    SeriesSpec("Crops Cultivated Area", 2, 1, _BY_YEAR, (
        ("Wheat", "agri.wheat_area", "total"), ("Rice", "agri.rice_area", "total"),
        ("Barley", "agri.barley_area", "total"), ("Corn", "agri.maize_area", "total"),
        ("Bean", "agri.pulses_area", "beans"), ("Pease", "agri.pulses_area", "peas"),
        ("Mung bean", "agri.pulses_area", "mung_beans"), ("Potato", "agri.veg_area", "potato"),
        ("Onion", "agri.veg_area", "onion"), ("Grape", "agri.fruit_area", "grape"),
        ("Almond", "agri.fruit_area", "almond")), _NATIONAL_NOTE, methodology=CROP_METHOD),
    # Its 2025-26 apple area is 2.2 times the 2024-25 one, and its peach area 1.6 times: the earlier years say so.
    SeriesSpec(" Fruits, Oil seed", 2, 1, _BY_YEAR, (
        ("Apple", "agri.fruit_area", "apple"), ("Peache", "agri.fruit_area", "peach"),
        ("Watermelon", "agri.vine_area", "watermelon"), ("Melon", "agri.vine_area", "melon")), _NATIONAL_NOTE,
        methodology=CROP_METHOD, jump=FRUIT_AREA_JUMP),
    SeriesSpec(" Agricultural production", 2, 1, _BY_YEAR, (
        ("Cereals", "agri.cereals_prod", "total"), ("Millet", "agri.millet_prod", "total"),
        ("Sugar beet", "agri.sugar_prod", "sugar_beet"), ("Sugar cane", "agri.sugar_prod", "sugar_cane"),
        ("Sesame seed", "agri.oilseed_prod", "sesame"), ("Common flax", "agri.oilseed_prod", "flax"),
        ("Mustard", "agri.oilseed_prod", "mustard"), ("Walnut", "agri.walnut_prod", "total"),
        ("Apricot", "agri.apricot_prod", "total")), _NATIONAL_ONLY_NOTE, NATIONAL["boundary_basis"], CROP_METHOD),
    SeriesSpec("Crops Cultivated Area", 2, 1, _BY_YEAR, (
        ("Cereals", "agri.cereals_area", "total"), ("Millet", "agri.millet_area", "total"),
        ("Sugar beet", "agri.sugar_area", "sugar_beet"), ("Sugar cane", "agri.sugar_area", "sugar_cane"),
        ("Sesame seed", "agri.oilseed_area", "sesame"), ("Common flax", "agri.oilseed_area", "flax"),
        ("Mustard", "agri.oilseed_area", "mustard"), ("Walnut", "agri.walnut_area", "total"),
        ("Apricot", "agri.apricot_area", "total")), _NATIONAL_ONLY_NOTE, NATIONAL["boundary_basis"], CROP_METHOD),
    SeriesSpec("Usable Land Area", 2, 1, _BY_YEAR, (
        ("Agricultural area", "agri.land_area", "total"), ("Forests and woodland", "agri.land_area", "forests_and_woodland"),
        ("Fallow land", "agri.land_area", "fallow_land"),
        ("Land area under rain-fed cultivation", "agri.land_area", "rain_fed_cultivation"),
        ("Land area under irrigated cultivation", "agri.land_area", "irrigated_cultivation"),
        ("Permanent crops area", "agri.permanent_crops_area", "total"),
        ("Permanent pasture area", "agri.pasture_area", "total")), _NATIONAL_ONLY_NOTE, NATIONAL["boundary_basis"],
        LAND_METHOD),
    SeriesSpec(" Crops yield", 2, 1, _BY_YEAR, tuple((label, f"agri.{key}_yield", "total") for label, key, _, _ in YIELDS),
               _NATIONAL_ONLY_NOTE, NATIONAL["boundary_basis"], CROP_METHOD),
    SeriesSpec(" Treatment and Immunization ", 2, 1, ((3, "2025-26"), (4, "2024-25"), (5, "2023-24")), (
        ("Cattle& buffaloes", "agri.animals_treated", "cattle_buffaloes"), ("Goat", "agri.animals_treated", "goats"),
        ("Sheep", "agri.animals_treated", "sheep"), ("Horse", "agri.animals_treated", "horses"),
        ("Camel", "agri.animals_treated", "camels"), ("Donkey & mule", "agri.animals_treated", "donkeys_mules"),
        ("Dog & cat", "agri.animals_treated", "dogs_cats"), ("Domestic birds", "agri.animals_treated", "domestic_birds")),
        _NATIONAL_ONLY_NOTE, NATIONAL["boundary_basis"], VET_METHOD),
)

# Province production and area pairs whose ratio is far from the median ratio of the provinces that give a harvest of
# the crop that year: more than YIELD_HIGH times it, or less than 1/YIELD_LOW of it, or no production on some area.
# The median, not the national row: a few provinces with very high figures can pull the national ratio far from the
# usual one (cucumber 2025-26: 46 tonnes per hectare for the country, 14.5 for the median province). The values stay
# as printed; a note naming such provinces stands on that crop's values in every province, and a reviewer is told
# (_check_province_yields).
YIELD_HIGH = 5
YIELD_LOW = 10

# The cereal balance sheet: one year, a row per line of the balance, a column per cereal. The row of domestic
# production is not read; it repeats the production tables in thousands.
BALANCE_SHEET = "Cereal Balance Shee"
BALANCE_ROWS = {
    "total requirement": "agri.cereal_requirement", "import requirements": "agri.cereal_import_need",
    "commercial import": "agri.cereal_commercial_import", "deficit /surplus": "agri.cereal_balance",
}
BALANCE_COLUMNS = {"wheat": "wheat", "rice": "rice", "maize": "maize", "barley": "barley", "total": "total"}
BALANCE_NOTE = "Cereal balance sheet of the yearbook, in thousand tonnes."

# A group indicator's total is the sum of the items its table lists, and says so. It is written only where the
# table lists every item for that place and year. A cell the table leaves blank adds nothing, as in the table's own
# total row, and the note of the sum names it. Two items of a national table are never passed off as a total.
GROUP_SUMS = {
    "agri.fruit_prod": (FRUITS, "Sum of peach, almond, pomegranate, apple and grape production in the GSIA table."),
    "agri.fruit_area": (FRUITS, "Sum of the peach, almond, pomegranate, apple and grape areas in the GSIA table."),
    "agri.veg_prod": (VEGETABLES, "Sum of okra, tomato, eggplant, carrot, onion and potato production in the GSIA table."),
    "agri.veg_area": (VEGETABLES, "Sum of the okra, tomato, eggplant, carrot, onion and potato areas in the GSIA table."),
    "agri.pulses_prod": (PULSES, "Sum of mung bean, pea and bean production in the GSIA table."),
    "agri.pulses_area": (PULSES, "Sum of the mung bean, pea and bean areas in the GSIA table."),
    "agri.vine_prod": (VINE_CROPS, "Sum of cucumber, melon and watermelon production in the GSIA table."),
    "agri.vine_area": (VINE_CROPS, "Sum of the cucumber, melon and watermelon areas in the GSIA table."),
    "agri.sugar_prod": (SUGAR_CROPS, "Sum of sugar beet and sugar cane production in the GSIA table."),
    "agri.sugar_area": (SUGAR_CROPS, "Sum of the sugar beet and sugar cane areas in the GSIA table."),
    "agri.oilseed_prod": (OIL_SEEDS, "Sum of sesame, flax and mustard production in the GSIA table."),
    "agri.oilseed_area": (OIL_SEEDS, "Sum of the sesame, flax and mustard areas in the GSIA table."),
}

# The communication and transport yearbook: three province tables. Its tables of operational antennas and erected
# towers are never read (security rule, docs/EXPANSION.md section 4). Of its national tables, only the rows that give
# an earlier year of a province table are read (COMMUNICATION_SERIES).
COMMUNICATION = (
    TableSpec("Number of Post Offices", 5, (2,), (Col(0, "telecom.post_offices", "2024-25"),
                                                  Col(1, "telecom.post_offices", "2025-26"))),
    TableSpec("Postal Revenue by Province", 5, (2,), (Col(0, "telecom.postal_revenue", "2024-25"),
                                                      Col(1, "telecom.postal_revenue", "2025-26")),
              note="Thousand afghanis."),
    # The CDMA columns print one figure for all three years in every province: each such value says so.
    TableSpec(" Number of Fixed  Telephones", 5, (9,), tuple(
        Col(first + i, "telecom.fixed_lines", year, part)
        for first, year in ((0, "2023-24"), (3, "2024-25"), (6, "2025-26"))
        for i, part in enumerate(("digf", "cdma", "total"))), same_every_year=(("telecom.fixed_lines", "cdma"),)),
)
# National tables 10-8 and 10-10 give 2023-24 as well, for the whole country. Table 10-10 heads its third column
# 1403 (2024-25) a second time, but its figures are the province table's 2025-26 ones, so that column is not read.
COMMUNICATION_SERIES = (
    SeriesSpec("Telecommunication and Post", 5, 4, ((0, "2023-24"), (1, "2024-25"), (2, "2025-26")), (
        ("Number of post offices at the end of the year", "telecom.post_offices", "total"),), _NATIONAL_NOTE),
    SeriesSpec("Revenue of  Postal Services", 5, 3, ((0, "2023-24"), (1, "2024-25")), (
        ("Total", "telecom.postal_revenue", "total"),), "Thousand afghanis. " + _NATIONAL_NOTE),
)

# The investment, enterprises and NGOs yearbook: its two NGO tables by province. Its tables of state enterprises,
# development projects by ministry and registered companies are national and are not read yet.
NGO_SECTORS = ("health", "agriculture", "education", "emergency", "social_safety_net", "infrastructure", "governance",
               "total")
NGO_NOTES = {"org.ngo_spending": "Spending that NGOs reported to the Ministry of Economy, in US dollars.",
             "org.ngo_projects": "Development projects that NGOs reported to the Ministry of Economy."}
# The NGO table places each NGO in one province: Maidan Wardak and Paktika list no NGO, yet the sector table gives
# 100 and 108 NGO projects there. So it does not count the NGOs that work in a province.
NGO_BASE_NOTE = ("Each NGO is counted in one province, apparently where it is based. This is not the number of NGOs "
                 "that work in the province.")
NGO_NATIONAL_NOTE = "Active NGOs that the Ministry of Economy lists for the whole country."
NGOS = (
    TableSpec("NGOs by Province", 3, (9,), tuple(
        Col(first + i, "org.ngos", year, part)
        for first, year in ((0, "2025-26"), (3, "2024-25"), (6, "2023-24"))
        for i, part in enumerate(("total", "international", "domestic"))), note=NGO_BASE_NOTE,
              national_note=NGO_NATIONAL_NOTE),
    TableSpec("NGOs by Sector and Province", 3, (19,), tuple(
        Col(2 * i + j, indicator, "2025-26", sector, NGO_NOTES[indicator])
        for i, sector in enumerate(NGO_SECTORS)
        for j, indicator in enumerate(("org.ngo_spending", "org.ngo_projects"))),
              skip=r"^province$",                      # the table's header, printed again where it runs on
              sector_totals=("org.ngo_spending", "org.ngo_projects")),
)

# health.doctors is defined once, in stats/indicators.py: a second copy here would overwrite its description on
# every yearbook load.
EXTRA_INDICATORS = [
    dict(indicator_id="edu.gpi_primary", domain="education", name_en="Gender parity index, primary enrolment",
         unit="index", unit_type="index", decimals=2, higher_is="better",
         description="Female gross enrolment ratio divided by the male ratio. 1.0 means parity."),
]

FILES = {
    "gsia.communication": "Communication-Transport_2025-26.xlsx",
    "gsia.ngos": "Investment-Emirati-Enterprises-and-NGOs-2025-26.xlsx",
    "gsia.health": "Health-Statistical-Yearbook-2024-25-1.xlsx",
    "gsia.education": "Education-Statistical-Yearbook-_2024-25-1.xlsx",
    "gsia.agriculture": "Agriculture-Statistical-Yearbook-Data_2025-26.xlsx",
}
STOP = re.compile(r"^(source|note|منبع|\*)", re.I)


def _fetch(ctx: Ctx) -> list[Fetched]:
    return [download(ctx.dataset["url"], raw_path("gsia", FILES[ctx.dataset_id]),
                     refresh=bool(ctx.dataset.get("refresh")))]


def _label(row: tuple, cols: tuple[int, ...]) -> str:
    for c in cols:
        v = row[c] if c < len(row) else None
        if isinstance(v, str) and v.strip() and not v.strip().isdigit():
            return " ".join(v.split())
    return ""


def load_tables(ctx: Ctx, specs: tuple[TableSpec, ...], series: tuple[SeriesSpec, ...] = ()) -> None:
    ensure_indicators(ctx.conn, INDICATORS + EXTRA_INDICATORS)
    m = Matcher(ctx.conn)
    path = ctx.file(".xlsx")
    blank: dict[tuple, set[str]] = {}       # (indicator, place, period) -> items whose cell is empty
    names = _place_names(ctx) if any(s.sector_totals for s in specs) else {}    # for notes that name provinces
    for spec in specs:
        rows = load_rows(path, spec.sheet)
        totals: dict[tuple, float] = {}
        sums: dict[tuple, float] = {}
        seen: set[str] = set()
        skip = re.compile(spec.skip, re.I) if spec.skip else None
        cells: list[tuple[Col, str, float]] = []    # (column, place, value), stored once the whole table is read
        for r in rows[spec.first_row:spec.first_row + 45]:
            label = _label(r, spec.label_cols)
            if not label:
                continue
            if STOP.match(label):
                break
            if skip and skip.search(label):
                continue
            if label.lower().startswith("total"):
                eid = "AF"
            else:
                eid = m.province(label)
                if not eid:
                    ctx.stats.setdefault("unmatched", []).append(f"{spec.sheet}:{label}")
                    continue
            if eid in seen:  # a repeated block further down the sheet
                break
            seen.add(eid)
            for c in spec.cols:
                v = parse_number(r[c.col]) if c.col < len(r) else None
                if v is None:
                    if c.indicator in GROUP_SUMS:
                        blank.setdefault((c.indicator, eid, solar_year_period(c.period)[0]), set()).add(c.disagg)
                    continue
                cells.append((c, eid, v))
            ctx.stat(f"rows:{spec.sheet.strip()}")
        year_notes = _repeated_years(ctx, spec, cells)
        cell_notes = {**_sector_total_notes(ctx, spec, cells, names), **_same_every_year_notes(spec, cells)}
        for c, eid, v in cells:
            pl, ps, pe = solar_year_period(c.period)
            ctx.obs(c.indicator, eid, v, period_label=pl, period_start=ps, period_end=pe, disagg=c.disagg,
                    notes=_join(_table_note(spec, eid), c.note, year_notes.get(c.period),
                                cell_notes.get((c.indicator, eid, c.disagg, c.period))),
                    methodology=spec.methodology, **COMMON)
            k = (c.indicator, c.disagg, pl)
            if eid == "AF":
                totals[k] = v
            else:
                sums[k] = sums.get(k, 0.0) + v
        provinces = len(seen - {"AF"})
        if provinces != spec.provinces:
            ctx.finding("anomaly", "warning",
                        f"Sheet {spec.sheet.strip()!r} matched {provinces} of {spec.provinces} provinces",
                        check="coverage", sheet=spec.sheet.strip(), unmatched=ctx.stats.get("unmatched", []))
        for k, total in totals.items():
            if k[0] in ("edu.ger_primary", "edu.gpi_primary") or k not in sums or not total:
                continue
            gap = abs(sums[k] - total) / abs(total)
            if gap > MISMATCH_TOLERANCE:
                ctx.finding("anomaly", "warning",
                            f"{k[0]} ({k[1]}, {k[2]}): provinces sum to {sums[k]:,.0f}, table total says {total:,.0f}",
                            check="total_mismatch", indicator_id=k[0], entity_id="AF", sheet=spec.sheet.strip(),
                            province_sum=sums[k],
                            table_total=total)
    for spec in series:
        _load_series(ctx, path, spec)
    _group_totals(ctx, blank)


def _join(*notes: str | None) -> str | None:
    return " ".join(n for n in notes if n) or None


def _table_note(spec: TableSpec, eid: str) -> str | None:
    """The table's note for a row: the total row (Afghanistan) gets spec.national_note when the table has one."""
    return spec.national_note if eid == "AF" and spec.national_note else spec.note


def _repeated_years(ctx: Ctx, spec: TableSpec, cells: list[tuple[Col, str, float]]) -> dict[str, str]:
    """The note for each year of spec.repeats whose columns print exactly the other year's figures in every row.

    Such a block looks like a copy, but the file cannot show which year the figures belong to. So both years keep
    the values as printed, their notes say what the table does, and a reviewer is told. A later file that gives the
    year its own figures gets no note."""
    notes: dict[str, str] = {}
    sheet = spec.sheet.strip()
    for year, other in spec.repeats:
        this = {(c.indicator, c.disagg, eid): v for c, eid, v in cells if c.period == year}
        that = {(c.indicator, c.disagg, eid): v for c, eid, v in cells if c.period == other}
        if not this or this != that:
            continue
        notes[year] = (f"Table {sheet} prints exactly these figures for {other} as well, in every row. They look like "
                       f"a copy of {other}, so they may not be the {year} figures.")
        notes[other] = f"Table {sheet} prints exactly the same figures for {year}, in every row."
        ctx.finding("anomaly", "warning", f"Sheet {sheet!r}: the {year} columns repeat the {other} columns in all "
                    f"{len(this)} cells", check="repeated_year", sheet=sheet, period=year, same_as=other,
                    cells=len(this))
    return notes


NUMBER_WORDS = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten"}
MONEY = {"org.ngo_spending": "US$"}             # indicators whose figures a note writes as money
ROUNDING = 0.5                                  # two printed whole numbers that differ by less are the same
# The map of an indicator, breakdown and year shows the note of one of its province values for every province, and
# beside the national figure (the choropleth's provenance). So a note about one province names it, and every
# province value of that indicator, breakdown and year carries the same note: whichever value the map takes, the
# note is true for every place (see _sector_total_notes and _check_province_yields).
NAMED_PLACES = 3        # the totals note names the provinces that differ when this few, or fewer than those that add up


def _place_names(ctx: Ctx) -> dict[str, str]:
    """The site's English name of each province, for notes that name the province they speak of."""
    if ctx.conn is None:
        return {}
    return {r["entity_id"]: r["name_en"] for r in ctx.conn.execute(
        "SELECT entity_id, name_en FROM geo.entity WHERE level = 1")}


def _and(items: list[str]) -> str:
    """'a', 'a and b', 'a, b and c'."""
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def _amount(indicator: str, v: float) -> str:
    return f"{MONEY.get(indicator, '')}{v:,.0f}"


def _left_out(sectors: dict[str, float], gap: float) -> list[str] | None:
    """The one set of sectors (with a figure other than zero) that adds up to the gap, or None if no set or several do."""
    named = [k for k, v in sectors.items() if v]           # in the table's order
    found = [list(c) for n in range(1, len(named) + 1) for c in combinations(named, n)
             if abs(sum(sectors[k] for k in c) - gap) < ROUNDING]
    return found[0] if len(found) == 1 else None


def _sector_total_notes(ctx: Ctx, spec: TableSpec, cells: list[tuple[Col, str, float]],
                        names: dict[str, str] | None = None) -> dict[tuple, str]:
    """The notes on the totals of spec.sector_totals that are not the sum of the sectors printed beside them.

    The totals stay as the table prints them: they are the source's own figures. The national total's note says how
    far it is from its sectors, names the sectors it leaves out when exactly one set of them explains the gap, and says
    whether it is the sum of the province totals. The province totals of a year share one note (see NAMED_PLACES): how
    many differ from their sectors, which sectors they leave out, and where they add up. `names`: province names for
    that note. A reviewer gets each total that differs, with its gap."""
    names = names or {}
    notes: dict[tuple, str] = {}
    for indicator in spec.sector_totals:
        order = [c.disagg for c in spec.cols if c.indicator == indicator and c.disagg != "total"]
        rows: dict[tuple[str, str], dict[str, float]] = {}
        for c, eid, v in cells:
            if c.indicator == indicator:
                rows.setdefault((eid, c.period), {})[c.disagg] = v
        provinces: dict[str, float] = {}             # period -> sum of the province totals
        for (eid, period), parts in rows.items():
            if eid != "AF" and "total" in parts:
                provinces[period] = provinces.get(period, 0.0) + parts["total"]
        off = []
        compared: dict[str, list[str]] = {}         # period -> the provinces whose total was compared with its sectors
        differ: dict[str, list[dict]] = {}          # period -> those whose total is not the sum
        national: dict[str, tuple[float, float]] = {}   # period -> (national total, its sectors added up)
        for (eid, period), parts in sorted(rows.items()):
            sectors = {k: v for k, v in parts.items() if k != "total"}
            total = parts.get("total")
            if total is None or len(sectors) < 2:
                continue
            summed = sum(sectors.values())
            if eid == "AF":
                national[period] = (total, summed)
            else:
                compared.setdefault(period, []).append(eid)
            if abs(summed - total) < ROUNDING:
                continue
            left = _left_out(sectors, summed - total) if summed > total else None
            row = dict(entity_id=eid, period=period, total=total, sectors=summed, left_out=left)
            off.append(row)
            if eid != "AF":
                differ.setdefault(period, []).append(row)
                continue
            words = NUMBER_WORDS.get(len(sectors), str(len(sectors)))
            gap = _amount(indicator, abs(summed - total))
            note = "This is the total the yearbook prints."
            if left:
                figures = "figure" if len(left) == 1 else "figures"
                note += (f" It leaves out the {_and([k.replace('_', ' ') for k in left])} {figures} printed beside it, "
                         f"so it is {gap} less than the {words} sectors together ({_amount(indicator, summed)}).")
            else:
                note += (f" It is not the sum of the {words} sectors printed beside it, which add up to "
                         f"{_amount(indicator, summed)} ({gap} {'more' if summed > total else 'less'}).")
            if abs(provinces.get(period, 0.0) - total) < ROUNDING:
                note += " It is the sum of the province totals."
            notes[(indicator, eid, "total", period)] = note
        for period, rows_off in differ.items():
            note = _province_totals_note(indicator, order, compared[period], rows_off, national.get(period), names)
            for eid in compared[period]:                 # every province of the map, also those that add up
                notes[(indicator, eid, "total", period)] = note
        if off:
            sheet = spec.sheet.strip()
            ctx.finding("anomaly", "warning",
                        f"Sheet {sheet!r}: {len(off)} {indicator} totals are not the sum of their sectors; kept as printed",
                        check="row_total", sheet=sheet, indicator_id=indicator, rows=len(off), sample=off[:40])
    return notes


def _province_totals_note(indicator: str, order: list[str], compared: list[str], off: list[dict],
                          national: tuple[float, float] | None, names: dict[str, str]) -> str:
    """The one note on every province total of a year when some are not the sum of their sectors (_sector_total_notes).

    It names the provinces that differ when they are few, and otherwise the ones that add up, so each province can
    tell which it is. It ends with the national figures, because the map shows this note beside the national total.
    `order`: the sector columns in table order; `off`: the rows that differ, as the review item lists them."""
    words = NUMBER_WORDS.get(len(order), str(len(order)))
    off_ids = {r["entity_id"] for r in off}
    differ = sorted(names.get(e, e) for e in off_ids)
    add_up = sorted(names.get(e, e) for e in compared if e not in off_ids)
    named = len(differ) <= NAMED_PLACES or len(differ) <= len(add_up)
    where = (f"In {_and(differ)}" if named else f"In {len(differ)} of the {len(compared)} provinces" if add_up
             else f"In all {len(compared)} provinces")
    lefts = [r["left_out"] for r in off]
    if all(lefts) and all(r["sectors"] > r["total"] for r in off):
        sectors = [s.replace("_", " ") for s in order if any(s in left for left in lefts)]
        figures = "figure" if len(sectors) == 1 else "figures"
        which = (f"the {_and(sectors)} {figures}" if all(left == lefts[0] for left in lefts)
                 else f"one or more of the {_and(sectors)} figures")
        note = f" {where} it is less than the {words} sectors added up, because it leaves out {which} printed beside it."
    else:
        note = f" {where} it is not the sum of the {words} sectors printed beside it."
    if named and add_up:
        note += (f" In the other {len(add_up)} provinces it is the sum of the sectors." if len(add_up) > 1
                 else " In the other province it is the sum of the sectors.")
    elif add_up:
        note += f" It is the sum of the sectors only in {_and(add_up)}."
    if national:
        total, summed = national
        if abs(summed - total) < ROUNDING:
            note += f" For the whole country it is the sum of the sectors, {_amount(indicator, total)}."
        else:
            note += (f" For the whole country the yearbook prints {_amount(indicator, total)}, while the sectors add up "
                     f"to {_amount(indicator, summed)}.")
    return "This is the total the yearbook prints." + note


def _same_every_year_notes(spec: TableSpec, cells: list[tuple[Col, str, float]]) -> dict[tuple, str]:
    """A note on each value of a spec.same_every_year column when every row of it gives one figure for every year.

    Such a column looks carried forward from one year, not counted again each year. The values stay as printed. A row
    whose figure changes, or a year without a figure, means the column is counted, and no note is written."""
    notes: dict[tuple, str] = {}
    for indicator, disagg in spec.same_every_year:
        places: dict[str, dict[str, float]] = {}
        for c, eid, v in cells:
            if c.indicator == indicator and c.disagg == disagg:
                places.setdefault(eid, {})[c.period] = v
        years = sorted({p for by_year in places.values() for p in by_year})
        if len(years) < 2 or any(len(by_year) != len(years) or len(set(by_year.values())) != 1
                                 for by_year in places.values()):
            continue
        note = (f"The table gives this same figure for {_and(years)}, and does so in every province. It looks carried "
                "forward from one year, not counted again each year.")
        for eid, by_year in places.items():
            for period in by_year:
                notes[(indicator, eid, disagg, period)] = note
    return notes


YEAR_LABEL = re.compile(r"^\d{4}\s*[-/]\s*\d{2,4}$")


def _years_as_headed(ctx: Ctx, spec: SeriesSpec, header: list[tuple]) -> tuple[tuple[int, str], ...]:
    """spec.years without a column whose header names another year: that column is reported and not read.

    A column whose header gives no year label (or only the solar year as a number) is read as spec.years says."""
    keep = []
    for col, year in spec.years:
        said = {solar_year_period(t.replace("/", "-"))[0] for r in header
                for t in (_bare(r[col]) if col < len(r) else "",) if YEAR_LABEL.match(t)}
        if said and solar_year_period(year)[0] not in said:
            sheet = spec.sheet.strip()
            ctx.finding("anomaly", "error", f"Sheet {sheet!r}: column {col} is headed {', '.join(sorted(said))}, not "
                        f"{year}, so it is not read", check="header", sheet=sheet, column=col, expected=year,
                        headed=sorted(said))
            continue
        keep.append((col, year))
    return tuple(keep)


def _jump_note(spec: SeriesSpec, indicator: str, years: list[str], printed: dict[str, float]) -> str | None:
    """The note on a row of a national table whose newest figure is far from the year before (see SeriesSpec.jump).

    `years` is newest first. Both figures stay as printed: the yearbook does not say why they differ so much."""
    if not spec.jump or len(years) < 2:
        return None
    newest, before = years[0], years[1]
    new, old = printed.get(newest), printed.get(before)
    if not new or not old or 1 / spec.jump <= new / old <= spec.jump:
        return None
    factor = new / old
    how = (f"{factor:.1f} times" if factor >= 2 else f"{(factor - 1) * 100:.0f}% more than" if factor > 1
           else f"{(1 - factor) * 100:.0f}% less than")
    unit = next((f" {i['unit']}" for i in INDICATORS if i["indicator_id"] == indicator), "")
    return (f"This table gives {new:,.0f}{unit} for {newest}, {how} the {old:,.0f} it gives for {before}. The "
            "yearbook does not say whether what it covers changed between these years.")


def _load_series(ctx: Ctx, path, spec: SeriesSpec) -> None:
    """The years a national table adds to what the province tables gave, for Afghanistan only."""
    have = {(o["indicator_id"], o["disagg"], o["period_label"]): float(o["value"])
            for o in ctx._obs if o["entity_id"] == "AF"}
    wanted = {label.lower(): (indicator, disagg) for label, indicator, disagg in spec.rows}
    found: set[str] = set()
    sheet = spec.sheet.strip()
    rows = load_rows(path, spec.sheet)
    years = _years_as_headed(ctx, spec, rows[:spec.first_row])
    for r in rows[spec.first_row:]:
        label = _label(r, (spec.label_col,))
        if not label:
            continue
        if STOP.match(label):
            break
        key = label.lower()
        if key not in wanted or key in found:
            continue
        found.add(key)
        indicator, disagg = wanted[key]
        printed: dict[str, float] = {}
        for col, year in years:
            v = parse_number(r[col]) if col < len(r) else None
            if v is not None:
                printed[year] = v
        note = _join(spec.note, _jump_note(spec, indicator, [year for _, year in years], printed))
        for year, v in printed.items():
            pl, ps, pe = solar_year_period(year)
            known = have.get((indicator, disagg, pl))
            if known is None:
                ctx.obs(indicator, "AF", v, period_label=pl, period_start=ps, period_end=pe, disagg=disagg,
                        notes=note, methodology=spec.methodology, **{**COMMON, "boundary_basis": spec.basis})
                ctx.stat(f"national:{sheet}")
            elif known and abs(v - known) / abs(known) > MISMATCH_TOLERANCE:
                # The province table's own total stays; the other figure is shown to a reviewer, not dropped.
                ctx.finding("anomaly", "warning",
                            f"{indicator} ({disagg}, {pl}): the national table says {v:,.0f}, "
                            f"the province table's total says {known:,.0f}",
                            check="tables_disagree", indicator_id=indicator, entity_id="AF", sheet=sheet,
                            national_table=v, province_table_total=known, period=pl)
    missing = sorted(set(wanted) - found)
    if missing:
        ctx.finding("anomaly", "warning", f"Sheet {sheet!r} no longer has the rows: {', '.join(missing)}",
                    check="series_rows", sheet=sheet, missing=missing)


def load_balance(ctx: Ctx, rows: list[tuple]) -> None:
    """The cereal balance sheet, for Afghanistan. The year stands in the title, the cereals in the header."""
    sheet = BALANCE_SHEET.strip()
    title = next((" ".join(c.split()) for r in rows[:2] for c in r if isinstance(c, str) and c.strip()), "")
    year = re.search(r"\b(\d{4}-\d{2})\b", title)
    columns: dict[int, str] = {}
    first_row = 0
    for i, r in enumerate(rows[:4]):
        found = {c: BALANCE_COLUMNS[_bare(v)] for c, v in enumerate(r) if _bare(v) in BALANCE_COLUMNS}
        if len(found) == len(BALANCE_COLUMNS):
            columns, first_row = found, i + 1
            break
    if not year or not columns:
        ctx.finding("anomaly", "error", f"Sheet {sheet!r}: its year or its cereal columns were not found",
                    check="header", sheet=sheet, sheet_title=title)
        return
    pl, ps, pe = solar_year_period(year.group(1))
    found_rows: set[str] = set()
    for r in rows[first_row:]:
        label = _label(r, (1,)).lower()
        if STOP.match(label) or STOP.match(_label(r, (0,))):
            break
        indicator = BALANCE_ROWS.get(label)
        if not indicator or label in found_rows:
            continue
        found_rows.add(label)
        for col, cereal in columns.items():
            v = parse_number(r[col]) if col < len(r) else None
            if v is not None:
                ctx.obs(indicator, "AF", v, period_label=pl, period_start=ps, period_end=pe, disagg=cereal,
                        notes=BALANCE_NOTE, methodology=BALANCE_METHOD, **NATIONAL)
        ctx.stat("balance_rows")
    missing = sorted(set(BALANCE_ROWS) - found_rows)
    if missing:
        ctx.finding("anomaly", "warning", f"Sheet {sheet!r} no longer has the rows: {', '.join(missing)}",
                    check="series_rows", sheet=sheet, missing=missing)


def _bare(v: object) -> str:
    """A header cell without the spaces and invisible joiners the workbook pads it with."""
    return re.sub(r"[\s\u200b\u200c]+", " ", v).strip().lower() if isinstance(v, str) else ""


def _row_number(v: object) -> str:
    """The number a table prints before a row's label: '1-1', '12', or 2 as a number."""
    if isinstance(v, (int, float)) and not isinstance(v, bool) and float(v).is_integer():
        return str(int(v))
    return _bare(v)


def load_health_national(ctx: Ctx, rows: list[tuple]) -> None:
    """Table 6-2 of the health yearbook, for Afghanistan (see HEALTH_NATIONAL_ROWS). The years stand in the header,
    as '2024-25', '2024-2025' or '2024/25' (other GSIA yearbooks use each of these)."""
    sheet = HEALTH_NATIONAL_SHEET
    years: dict[int, str] = {}
    first_row = 0
    for i, r in enumerate(rows[:4]):
        found = {c: solar_year_period(_bare(v).replace("/", "-"))[0] for c, v in enumerate(r)
                 if YEAR_LABEL.match(_bare(v))}
        if found:
            years, first_row = found, i + 1
            break
    if not years:
        ctx.finding("anomaly", "error", f"Sheet {sheet!r}: its year columns were not found", check="header", sheet=sheet)
        return
    got: dict[tuple[str, str, str], float] = {}
    read: set[str] = set()
    for r in rows[first_row:]:
        if STOP.match(_label(r, (0,))):
            break
        number = _row_number(r[0]) if r else ""
        if number not in HEALTH_NATIONAL_ROWS or number in read:
            continue
        label, indicator, disagg = HEALTH_NATIONAL_ROWS[number]
        printed = r[1] if len(r) > 1 else None
        if _bare(printed) != label:
            ctx.finding("anomaly", "warning", f"Sheet {sheet!r}: row {number} is labelled {printed!r}, not {label!r}, "
                        "so it is not read", check="row_label", sheet=sheet, row=number)
            continue
        read.add(number)
        for col, year in years.items():
            v = parse_number(r[col]) if col < len(r) else None
            if v is None:
                continue
            pl, ps, pe = solar_year_period(year)
            ctx.obs(indicator, "AF", v, period_label=pl, period_start=ps, period_end=pe, disagg=disagg,
                    notes=HEALTH_NATIONAL_NOTES[indicator], **NATIONAL)
            got[(indicator, disagg, pl)] = v
        ctx.stat(f"national:{sheet}")
    missing = sorted(set(HEALTH_NATIONAL_ROWS) - read)
    if missing:
        ctx.finding("anomaly", "warning", f"Sheet {sheet!r} no longer has the rows: {', '.join(missing)}",
                    check="series_rows", sheet=sheet, missing=missing)
    # A total that is not the sum of its parts is shown to a reviewer. Both stay as the table prints them.
    for (indicator, disagg, pl), total in sorted(got.items()):
        parts = [v for (i, d, p), v in got.items() if i == indicator and p == pl and d != "total"]
        if disagg != "total" or not parts or not total:
            continue
        if abs(sum(parts) - total) / abs(total) > MISMATCH_TOLERANCE:
            ctx.finding("anomaly", "warning",
                        f"{indicator} ({pl}): its parts add up to {sum(parts):,.0f}, table 6-2's total says {total:,.0f}",
                        check="total_mismatch", indicator_id=indicator, entity_id="AF", sheet=sheet,
                        parts_sum=sum(parts), table_total=total, period=pl)


def _group_totals(ctx: Ctx, blank: dict[tuple, set[str]]) -> None:
    """The total of a group indicator: the sum of its listed items (see GROUP_SUMS)."""
    parts: dict[tuple, dict[str, float]] = {}
    span: dict[tuple, tuple] = {}
    basis: dict[tuple, set] = {}
    method: dict[tuple, set] = {}
    for o in ctx._obs:
        group = GROUP_SUMS.get(o["indicator_id"])
        if group and o["disagg"] in group[0]:
            k = (o["indicator_id"], o["entity_id"], o["period_label"])
            parts.setdefault(k, {})[o["disagg"]] = float(o["value"])
            span[k] = (o["period_start"], o["period_end"])
            basis.setdefault(k, set()).add(o["boundary_basis"])
            method.setdefault(k, set()).add(o["methodology"])
    for k, got in parts.items():
        indicator, eid, pl = k
        items, note = GROUP_SUMS[indicator]
        empty = [i for i in items if i not in got]
        if any(i not in blank.get(k, ()) for i in empty):
            ctx.stat("group_totals_not_listed")       # the table does not list every item for this place and year
            continue
        if empty:
            note += f" The table has no figure for {', '.join(i.replace('_', ' ') for i in empty)} here."
        ps, pe = span[k]
        common = NATIONAL if basis[k] == {NATIONAL["boundary_basis"]} else COMMON     # a sum of national rows is national
        same = method[k].pop() if len(method[k]) == 1 else None                       # the method of its parts
        ctx.obs(indicator, eid, sum(got.values()), period_label=pl, period_start=ps, period_end=pe, notes=note,
                methodology=same, **common)


@connector("gsia_health", _fetch)
def load_health(ctx: Ctx) -> None:
    load_tables(ctx, HEALTH)
    load_health_national(ctx, load_rows(ctx.file(".xlsx"), HEALTH_NATIONAL_SHEET))


@connector("gsia_education", _fetch)
def load_education(ctx: Ctx) -> None:
    load_tables(ctx, EDUCATION)


def _check_yields(ctx: Ctx) -> None:
    """A yield the table gives that is not the production divided by the area in the same yearbook is shown to a
    reviewer. Both figures stay as the yearbook prints them."""
    af = {(o["indicator_id"], o["disagg"], o["period_label"]): float(o["value"]) for o in ctx._obs if o["entity_id"] == "AF"}
    for _, key, prod, disagg in YIELDS:
        indicator = f"agri.{key}_yield"
        for (iid, _, pl), given in sorted(af.items()):
            if iid != indicator:
                continue
            tonnes, hectares = af.get((prod, disagg, pl)), af.get((prod.replace("_prod", "_area"), disagg, pl))
            if not tonnes or not hectares:
                continue
            ratio = tonnes * 1000 / hectares
            if abs(given - ratio) / ratio > MISMATCH_TOLERANCE:
                ctx.finding("anomaly", "warning",
                            f"{indicator} ({pl}): the yield table says {given:,.0f} kg per hectare, production "
                            f"divided by area in the same yearbook gives {ratio:,.0f}",
                            check="yield_not_production_by_area", indicator_id=indicator, entity_id="AF", period=pl,
                            yield_table=given, production_by_area=round(ratio))


def _ratio_text(v: float) -> str:
    """A ratio to about two significant figures: 11, 2.1, 0.12, 0.015."""
    return f"{v:,.0f}" if v >= 10 else f"{v:.1f}" if v >= 1 else f"{v:.2f}" if v >= 0.1 else f"{v:.3f}"


def _yield_note(flagged: list[tuple[str, float, float]], middle: float, national: float | None, per: str) -> str:
    """The note on every province's production and area of a crop and year in which some provinces have figures far
    apart (see _check_province_yields). `flagged`: (province name, production / area, area) of those provinces. The
    note names them, because it stands on the values of every province (see NAMED_PLACES)."""
    flagged = sorted(flagged)
    ratios = [(name, ratio) for name, ratio, _ in flagged if ratio]
    zeros = [(name, area) for name, ratio, area in flagged if not ratio]
    out = []
    if ratios:
        said = [f"{_ratio_text(r)} {per} in {name}" if i == 0 else f"{_ratio_text(r)} in {name}"
                for i, (name, r) in enumerate(ratios)]
        out.append(f"Production divided by area gives {_and(said)}.")
    if zeros:
        out.append(f"The yearbook gives a production of 0 on {_and([f'{a:,.0f} hectares in {n}' for n, a in zeros])}.")
    usual = f"Half the provinces with a harvest give less than {_ratio_text(middle)} {per} and half give more"
    out.append(usual + (f", and the whole country gives {_ratio_text(national)}." if national else "."))
    places = _and([name for name, _, _ in flagged])
    end = f"The production or the area given for {places} may be misprinted in the yearbook"
    if zeros:
        end += f", or nothing was harvested {'in ' + _and([n for n, _ in zeros]) if ratios else 'there'}"
    out.append(end + ".")
    return " ".join(out)


def _check_province_yields(ctx: Ctx, names: dict[str, str] | None = None) -> None:
    """A province's production and area that are far apart for the crop (see YIELD_HIGH, YIELD_LOW) keep the figures
    the yearbook prints. One note names such provinces and stands on the production and area of the crop and year in
    every province (see NAMED_PLACES), and a reviewer gets the list. A pair is measured against the median ratio of the
    provinces that give a harvest of the crop that year, not against the national row, which a few very high or low
    provinces can pull away from the usual figure. Sums this site makes (GROUP_SUMS totals) are not checked: their items
    are. `names`: province names for the note; None reads them from the database when a pair is found."""
    units = {i["indicator_id"]: i["unit"] for i in INDICATORS}
    obs = {(o["indicator_id"], o["entity_id"], o["disagg"], o["period_label"]): o for o in ctx._obs}
    crops: dict[tuple, list[tuple[dict, dict, float]]] = {}     # (production id, breakdown, period) -> pairs
    for (prod_id, eid, disagg, pl), prod in sorted(obs.items()):
        if eid == "AF" or not prod_id.endswith("_prod") or (prod_id in GROUP_SUMS and disagg == "total"):
            continue
        area = obs.get((prod_id[:-len("_prod")] + "_area", eid, disagg, pl))
        if area and float(area["value"]):
            crops.setdefault((prod_id, disagg, pl), []).append(
                (prod, area, float(prod["value"]) / float(area["value"])))
    flagged = []
    for (prod_id, disagg, pl), pairs in sorted(crops.items()):
        harvests = [ratio for _, _, ratio in pairs if ratio > 0]
        if not harvests:
            continue
        middle = median(harvests)
        area_id = prod_id[:-len("_prod")] + "_area"
        nat_prod, nat_area = obs.get((prod_id, "AF", disagg, pl)), obs.get((area_id, "AF", disagg, pl))
        national = (float(nat_prod["value"]) / float(nat_area["value"])
                    if nat_prod and nat_area and float(nat_area["value"]) else None)
        far = [(prod, area, ratio) for prod, area, ratio in pairs
               if not (ratio and middle / YIELD_LOW <= ratio <= YIELD_HIGH * middle)]
        if not far:
            continue
        if names is None:
            names = _place_names(ctx)
        named = [(names.get(p["entity_id"], p["entity_id"]), ratio, float(a["value"])) for p, a, ratio in far]
        note = _yield_note(named, middle, national, f"{units.get(prod_id, 'tonnes')} per hectare")
        for o in ctx._obs:                               # every province of the two maps, also those not far apart
            if (o["entity_id"] != "AF" and o["indicator_id"] in (prod_id, area_id) and o["disagg"] == disagg
                    and o["period_label"] == pl):
                o["notes"] = _join(o["notes"], note)
        flagged += [dict(entity_id=prod["entity_id"], crop=f"{prod_id}/{disagg}", period=pl,
                         production=float(prod["value"]), area=float(area["value"]), ratio=round(ratio, 3),
                         median=round(middle, 3), national=round(national, 3) if national else None)
                    for prod, area, ratio in far]
    if flagged:
        ctx.finding("anomaly", "warning", f"{len(flagged)} province production and area pairs are far from the "
                    "median ratio of the provinces for their crop; kept as printed", check="province_yield",
                    pairs=flagged)


@connector("gsia_communication", _fetch)
def load_communication(ctx: Ctx) -> None:
    load_tables(ctx, COMMUNICATION, COMMUNICATION_SERIES)


@connector("gsia_ngos", _fetch)
def load_ngos(ctx: Ctx) -> None:
    load_tables(ctx, NGOS)


@connector("gsia_agriculture", _fetch)
def load_agriculture(ctx: Ctx) -> None:
    load_tables(ctx, AGRICULTURE, AGRICULTURE_SERIES)
    _check_yields(ctx)
    _check_province_yields(ctx)
    load_balance(ctx, load_rows(ctx.file(".xlsx"), BALANCE_SHEET))
