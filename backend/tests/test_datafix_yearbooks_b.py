"""Data fixes for the GSIA NGO, agriculture, communication, industry and re-export files (package yearbooks_b).

Pure tests: no database, no files."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from naqsha.ingest.connectors import industry, trade
from naqsha.ingest.connectors import yearbooks as yb
from naqsha.ingest.connectors.yearbooks import Col, SeriesSpec, TableSpec
from naqsha.ingest.framework import Ctx
from naqsha.ingest.registry import DATASETS
from naqsha.stats.indicators import INDICATORS

IND = {i["indicator_id"]: i for i in INDICATORS}
DS = {d["dataset_id"]: d for d in DATASETS}
Y = "2025-26"


def _ctx(dataset_id: str = "gsia.ngos") -> Ctx:
    return Ctx(conn=None, dataset={"dataset_id": dataset_id, "methodology": "method", "url": "https://example"},
               run_id=0)


def _sectors(spec: TableSpec, eid: str, values: dict[str, float]) -> list[tuple[Col, str, float]]:
    cols = {(c.indicator, c.disagg): c for c in spec.cols}
    return [(cols[("org.ngo_spending", k)], eid, v) for k, v in values.items()]


def _ngo_sector_spec() -> TableSpec:
    return next(s for s in yb.NGOS if s.sheet == "NGOs by Sector and Province")


# ------------------------------------------------------------------ NGOs


def test_ngo_spending_total_stays_as_printed_and_its_note_names_the_sectors_it_leaves_out():
    spec = _ngo_sector_spec()
    ctx = _ctx()
    row = dict(health=10, agriculture=20, education=0, emergency=0, social_safety_net=0, infrastructure=5,
               governance=3, total=30)
    cells = _sectors(spec, "AF01", row) + _sectors(spec, "AF", row)

    notes = yb._sector_total_notes(ctx, spec, cells, {"AF01": "Kabul"})

    note = notes[("org.ngo_spending", "AF01", "total", Y)]
    assert note.startswith("This is the total the yearbook prints.")
    assert ("In Kabul it is less than the seven sectors added up, because it leaves out the infrastructure and "
            "governance figures printed beside it.") in note
    # The national row says by how much, and that it is the sum of the province totals.
    national = notes[("org.ngo_spending", "AF", "total", Y)]
    assert "US$8 less than the seven sectors together (US$38)" in national
    assert national.endswith("It is the sum of the province totals.")
    assert "province totals" not in note
    # No value is changed: the function only writes notes. A reviewer is told how many totals differ.
    [finding] = ctx.findings
    assert finding["payload"]["check"] == "row_total" and finding["payload"]["rows"] == 2
    assert finding["payload"]["indicator_id"] == "org.ngo_spending"


def test_ngo_total_without_one_explaining_set_of_sectors_only_says_how_far_it_is():
    spec = _ngo_sector_spec()
    ctx = _ctx()
    # 8 is both infrastructure + governance and health alone: no single set explains the gap, so none is named.
    row = dict(health=8, agriculture=20, education=0, emergency=0, social_safety_net=0, infrastructure=5,
               governance=3, total=28)

    notes = yb._sector_total_notes(ctx, spec, _sectors(spec, "AF", row))     # the national total says how far

    note = notes[("org.ngo_spending", "AF", "total", Y)]
    assert "leaves out" not in note
    assert "It is not the sum of the seven sectors printed beside it, which add up to US$36 (US$8 more)." in note


def test_ngo_totals_that_add_up_get_no_note_and_no_review_item():
    spec = _ngo_sector_spec()
    ctx = _ctx()
    row = dict(health=10, agriculture=20, education=0, emergency=0, social_safety_net=0, infrastructure=5,
               governance=3, total=38)

    assert yb._sector_total_notes(ctx, spec, _sectors(spec, "AF03", row)) == {}
    assert ctx.findings == []


def test_left_out_sectors_are_named_in_table_order_and_only_when_unique():
    assert yb._left_out({"infrastructure": 5, "governance": 3, "health": 9}, 8) == ["infrastructure", "governance"]
    assert yb._left_out({"health": 8, "infrastructure": 5, "governance": 3}, 8) is None
    assert yb._left_out({"health": 0, "governance": 3}, 3) == ["governance"]      # a zero sector is never named


def test_ngo_project_counts_carry_a_project_note_and_spending_a_money_note():
    spec = _ngo_sector_spec()
    notes = {c.indicator: c.note for c in spec.cols}

    assert spec.note is None                       # no table note that would land on both indicators
    assert notes["org.ngo_projects"] == yb.NGO_NOTES["org.ngo_projects"]
    assert "US dollars" not in notes["org.ngo_projects"]
    assert "US dollars" in notes["org.ngo_spending"]
    assert set(spec.sector_totals) == {"org.ngo_spending", "org.ngo_projects"}


def test_ngo_count_says_it_counts_each_ngo_in_one_province_not_where_ngos_work():
    spec = next(s for s in yb.NGOS if s.sheet == "NGOs by Province")
    ind = IND["org.ngos"]

    assert spec.note == yb.NGO_BASE_NOTE
    assert "not the number of NGOs that work in the province" in spec.note
    assert "base province" in ind["name_en"]
    assert ind["name_prs"] and ind["name_ps"] and ind["name_prs"] != "موسسات غیر دولتی فعال"
    assert "Maidan Wardak and Paktika" in ind["description"]
    assert "apparently where it is based" in DS["gsia.ngos"]["caveats"]


def test_ngo_spending_texts_say_the_total_is_the_yearbooks_own_column():
    assert "yearbook's own Total column" in IND["org.ngo_spending"]["description"]
    caveats = DS["gsia.ngos"]["caveats"]
    assert "US$268,931,865" in caveats and "US$277,983,197" in caveats
    assert "The project counts add up." in caveats


# ------------------------------------------------------------------ communication


def _fixed_lines_cells(cdma_by_year: dict[str, dict[str, float]]) -> list[tuple[Col, str, float]]:
    return [(Col(0, "telecom.fixed_lines", year, "cdma"), eid, v)
            for eid, by_year in cdma_by_year.items() for year, v in by_year.items()]


def test_cdma_lines_printed_the_same_for_every_year_in_every_province_say_so():
    spec = next(s for s in yb.COMMUNICATION if s.same_every_year)
    flat = {"AF01": {"2023-24": 7, "2024-25": 7, "2025-26": 7}, "AF02": {"2023-24": 0, "2024-25": 0, "2025-26": 0}}

    notes = yb._same_every_year_notes(spec, _fixed_lines_cells(flat))

    assert len(notes) == 6
    note = notes[("telecom.fixed_lines", "AF01", "cdma", "2024-25")]
    assert note.startswith("The table gives this same figure for 2023-24, 2024-25 and 2025-26, and does so in every")
    assert "carried forward" in note


def test_cdma_lines_that_change_in_one_province_get_no_note():
    spec = next(s for s in yb.COMMUNICATION if s.same_every_year)
    changing = {"AF01": {"2023-24": 7, "2024-25": 7, "2025-26": 7}, "AF02": {"2023-24": 1, "2024-25": 2, "2025-26": 2}}

    assert yb._same_every_year_notes(spec, _fixed_lines_cells(changing)) == {}


def test_communication_reads_the_national_2023_24_post_figures_and_never_antennas_or_towers():
    series = {s.sheet.strip(): s for s in yb.COMMUNICATION_SERIES}
    revenue = series["Revenue of  Postal Services"]

    assert series["Telecommunication and Post"].rows == (
        ("Number of post offices at the end of the year", "telecom.post_offices", "total"),)
    # Table 10-10 heads its third column 2024-25 a second time: that column is not read.
    assert revenue.years == ((0, "2023-24"), (1, "2024-25"))
    assert revenue.note.startswith("Thousand afghanis.")
    sheets = " ".join(s.sheet.lower() for s in (*yb.COMMUNICATION, *yb.COMMUNICATION_SERIES))
    assert "antenna" not in sheets and "tower" not in sheets
    assert "2023-24" in IND["telecom.post_offices"]["description"]
    assert "same CDMA count" in IND["telecom.fixed_lines"]["description"]


def test_a_national_column_headed_with_another_year_is_reported_and_not_read():
    ctx = _ctx("gsia.communication")
    spec = SeriesSpec("Revenue of  Postal Services", 5, 3, ((0, "2023-24"), (1, "2024-25"), (2, "2025-26")), ())
    header = [(1402, 1403, 1403, "Indicator"), ("2023-2024", "2024-2025", "2024-2025")]

    years = yb._years_as_headed(ctx, spec, header)

    assert years == ((0, "2023-24"), (1, "2024-25"))
    [finding] = ctx.findings
    assert finding["severity"] == "error" and finding["payload"]["check"] == "header"
    assert finding["payload"]["column"] == 2 and finding["payload"]["headed"] == ["2024-25"]


def test_a_national_column_without_a_year_label_is_read_as_the_spec_says():
    ctx = _ctx("gsia.communication")
    spec = SeriesSpec("x", 1, 0, ((0, "2023-24"), (1, "2024-25")), ())

    assert yb._years_as_headed(ctx, spec, [(1402, 1403)]) == spec.years
    assert ctx.findings == []


# ------------------------------------------------------------------ agriculture


def _add(ctx: Ctx, indicator: str, eid: str, v: float, disagg: str = "total") -> None:
    ctx.obs(indicator, eid, v, Y, date(2025, 3, 21), date(2026, 3, 20), "administrative", "medium", "verified",
            disagg=disagg)


def test_province_production_far_from_its_area_keeps_both_values_and_says_so():
    ctx = _ctx("gsia.agriculture")
    # Province ratios with a harvest: 1.5, 1.6, 2.0 and 10.8 tonnes per hectare, so the median is 1.8.
    for eid, prod, area in (("AF", 2100, 1000), ("AF06", 9000, 830), ("AF26", 0, 130), ("AF01", 2000, 1000),
                            ("AF02", 150, 100), ("AF03", 160, 100)):
        _add(ctx, "agri.barley_prod", eid, prod)
        _add(ctx, "agri.barley_area", eid, area)

    yb._check_province_yields(ctx, {"AF06": "Nangarhar", "AF26": "Zabul"})

    obs = {(o["indicator_id"], o["entity_id"]): o for o in ctx._obs}
    high = obs[("agri.barley_prod", "AF06")]
    assert high["value"] == 9000 and obs[("agri.barley_area", "AF06")]["value"] == 830
    note = ("Production divided by area gives 11 tonnes per hectare in Nangarhar. The yearbook gives a production of 0 "
            "on 130 hectares in Zabul. Half the provinces with a harvest give less than 1.8 tonnes per hectare and "
            "half give more, and the whole country gives 2.1. The production or the area given for Nangarhar and "
            "Zabul may be misprinted in the yearbook, or nothing was harvested in Zabul.")
    # One note on the crop's production and area in every province: the map shows one of them for all.
    assert {o["notes"] for o in ctx._obs if o["entity_id"] != "AF"} == {note}
    assert obs[("agri.barley_prod", "AF")]["notes"] is None
    [finding] = ctx.findings
    assert finding["payload"]["check"] == "province_yield"
    assert {p["entity_id"] for p in finding["payload"]["pairs"]} == {"AF06", "AF26"}
    assert {p["median"] for p in finding["payload"]["pairs"]} == {1.8}


def test_province_yield_check_skips_the_group_sums_this_site_makes():
    ctx = _ctx("gsia.agriculture")
    _add(ctx, "agri.fruit_prod", "AF", 1000)
    _add(ctx, "agri.fruit_area", "AF", 100)
    _add(ctx, "agri.fruit_prod", "AF20", 1)
    _add(ctx, "agri.fruit_area", "AF20", 100)

    yb._check_province_yields(ctx)

    assert ctx.findings == []


def test_agriculture_values_carry_the_method_of_their_own_table():
    assert all(s.methodology for s in yb.AGRICULTURE) and all(s.methodology for s in yb.AGRICULTURE_SERIES)
    coops = next(s for s in yb.AGRICULTURE if s.sheet.startswith("Members of Active Cooperatives"))
    assert coops.methodology == yb.COOP_METHOD
    by_sheet = {s.sheet.strip(): s.methodology for s in yb.AGRICULTURE_SERIES}
    assert by_sheet["Usable Land Area"] == yb.LAND_METHOD
    assert by_sheet["Treatment and Immunization"] == yb.VET_METHOD
    assert "crop" not in yb.COOP_METHOD.lower() and "crop" not in yb.VET_METHOD.lower()


def test_agriculture_reads_the_earlier_years_of_apple_peach_melon_and_watermelon_area_only():
    spec = next(s for s in yb.AGRICULTURE_SERIES if s.sheet.strip() == "Fruits, Oil seed")

    assert {(ind, d) for _, ind, d in spec.rows} == {
        ("agri.fruit_area", "apple"), ("agri.fruit_area", "peach"),
        ("agri.vine_area", "watermelon"), ("agri.vine_area", "melon")}
    assert spec.note == yb._NATIONAL_NOTE


def test_agriculture_dataset_says_which_years_and_tables_it_holds():
    ds = DS["gsia.agriculture"]

    assert ds["temporal_coverage"] == "2023-24 to 2025-26"
    assert "crop area and production estimates" not in ds["methodology"].lower()
    assert "Kandahar has 9,000 tonnes of barley on 830 hectares" in ds["caveats"]
    assert "Not loaded" in ds["caveats"]


# ------------------------------------------------------------------ industry


def test_private_industry_note_dates_the_reporting_rise_as_both_yearbook_tables_do():
    note = industry.REPORTING_NOTE

    assert "1403 (2024-25)" in note and "(9-3) in 2025-26" in note
    assert "16,855" in DS["gsia.industry"]["caveats"] and "29,304" in DS["gsia.industry"]["caveats"]


def test_mining_total_of_a_year_without_some_minerals_says_which_are_missing():
    valued = {"2023-24": {"coal", "salt"},
              "2024-25": {"coal", "salt", "crude_oil", "coal_north_companies"},
              "2025-26": {"coal", "salt", "crude_oil", "coal_north_companies", "lead_zinc"}}

    note = industry._coverage_note("2023-24", valued)

    assert note == ("The table has no 2023-24 value for coal from the northern coal companies, crude oil and lead "
                    "and zinc, though it has one for another year. This total adds only the minerals with a figure, "
                    "so it is not comparable with the totals of other years.")
    assert industry._coverage_note("2025-26", valued) is None
    assert "do not cover the same minerals" in IND["mining.value"]["description"]


# ------------------------------------------------------------------ re-exports


def _pairs_sheet() -> trade.Sheet:
    return trade.Sheet("Value of Re-Exports by Country ", "Table 16", Y, {}, (), [])


def test_reexport_pairs_whose_rows_differ_between_tables_go_to_a_reviewer():
    ctx = _ctx("gsia.reexports")
    known = {("Iran",): Decimal(100), ("Iran", "Iran"): Decimal(50), ("Iran", "Other countries"): Decimal(50),
             ("Uzbekistan",): Decimal(10), ("Uzbekistan", "Pakistan"): Decimal(10)}
    said = {("Iran",): Decimal(100), ("Uzbekistan",): Decimal(10)}
    sums = {("Iran", "Other countries"): Decimal(100), ("Uzbekistan", "Pakistan"): Decimal(10)}

    trade._check_pairs(ctx, _pairs_sheet(), said, sums, known)

    [finding] = ctx.findings
    assert finding["payload"]["check"] == "tables_disagree_pairs"
    assert finding["payload"]["pairs"] == [
        dict(place=["Iran", "Iran"], this_table=None, other_table=50.0),
        dict(place=["Iran", "Other countries"], this_table=100.0, other_table=50.0)]


def test_reexport_pair_check_is_silent_when_tables_agree_or_the_first_was_not_read():
    agree = _ctx("gsia.reexports")
    trade._check_pairs(agree, _pairs_sheet(), {}, {("Iran", "Iraq"): Decimal(5)}, {("Iran", "Iraq"): Decimal(5)})
    unread = _ctx("gsia.reexports")
    trade._check_pairs(unread, _pairs_sheet(), {}, {("Iran", "Iraq"): Decimal(5)}, {})

    assert agree.findings == [] and unread.findings == []


def test_reexport_description_names_table_14_and_the_tables_by_country():
    desc = IND["trade.reexports"]["description"]

    assert "(Table 14)" in desc
    assert "lists with a producing country" not in desc
    assert "by producing country and by country of destination" in desc
    assert "US$86,162" in DS["gsia.reexports"]["caveats"]


# ------------------------------------------------------------------ repair round 1


def test_province_yield_check_uses_the_median_province_not_a_skewed_national_row():
    ctx = _ctx("gsia.agriculture")
    # Cucumber 2025-26 in miniature: three provinces near 100-190 tonnes per hectare hold most of the production and
    # push the national ratio to 45.6, while the usual province gives about 15.
    pairs = (("AF", 280512, 6149), ("AF01", 6948, 36), ("AF11", 84574, 862), ("AF33", 91840, 820),
             ("AF17", 311, 148), ("AF29", 126, 42), ("AF02", 1450, 100), ("AF03", 1500, 100), ("AF04", 1400, 100),
             ("AF05", 1550, 100), ("AF08", 1480, 100), ("AF09", 1420, 100), ("AF10", 1500, 100))
    for eid, prod, area in pairs:
        _add(ctx, "agri.vine_prod", eid, prod, "cucumber")
        _add(ctx, "agri.vine_area", eid, area, "cucumber")

    yb._check_province_yields(ctx, {"AF01": "Kabul", "AF11": "Ghazni", "AF33": "Farah"})

    [finding] = ctx.findings
    # The high provinces are judged on the same rule as the low ones; 2.1 and 3.0 are not far from 14.9.
    assert {p["entity_id"] for p in finding["payload"]["pairs"]} == {"AF01", "AF11", "AF33"}
    assert "median ratio of the provinces" in finding["title"]
    obs = {(o["indicator_id"], o["entity_id"]): o for o in ctx._obs}
    note = obs[("agri.vine_prod", "AF01")]["notes"]
    assert note.startswith("Production divided by area gives 112 tonnes per hectare in Farah, 98 in Ghazni and 193 in "
                           "Kabul. Half the provinces")
    assert "and the whole country gives 46." in note
    # Provinces that are not far apart carry the same note, which names the others, never 'here'.
    assert obs[("agri.vine_prod", "AF17")]["notes"] == obs[("agri.vine_area", "AF29")]["notes"] == note
    assert " here" not in note
    # Values stay as printed.
    assert obs[("agri.vine_prod", "AF01")]["value"] == 6948 and obs[("agri.vine_area", "AF01")]["value"] == 36


def test_yield_note_without_a_national_row_names_only_the_median_province():
    note = yb._yield_note([("Herat", 12.0, 50)], 2.0, None, "tonnes per hectare")

    assert note == ("Production divided by area gives 12 tonnes per hectare in Herat. Half the provinces with a harvest "
                    "give less than 2.0 tonnes per hectare and half give more. The production or the area given for "
                    "Herat may be misprinted in the yearbook.")
    zero = yb._yield_note([("Zabul", 0, 130)], 1.6, 2.1, "tonnes per hectare")
    assert "in the same table" not in zero and " here" not in zero      # 'there' names Zabul, just before it
    assert zero.endswith("The production or the area given for Zabul may be misprinted in the yearbook, or nothing was "
                         "harvested there.")


def test_national_ngo_count_gets_its_own_note_and_provinces_keep_the_base_province_note():
    spec = next(s for s in yb.NGOS if s.sheet == "NGOs by Province")
    sectors = _ngo_sector_spec()

    assert yb._table_note(spec, "AF") == yb.NGO_NATIONAL_NOTE
    assert "province" not in yb.NGO_NATIONAL_NOTE
    assert yb._table_note(spec, "AF14") == yb.NGO_BASE_NOTE
    # A table without a national note gives its own note to every row, the total row included.
    cotton = next(s for s in yb.AGRICULTURE if s.provinces == 18)
    assert yb._table_note(cotton, "AF") == cotton.note == yb._table_note(cotton, "AF05")
    assert yb._table_note(sectors, "AF") is None


def test_one_left_out_sector_is_called_a_figure_not_figures():
    spec = _ngo_sector_spec()
    ctx = _ctx()
    row = dict(health=10, agriculture=20, education=0, emergency=0, social_safety_net=0, infrastructure=0,
               governance=3, total=30)

    national = yb._sector_total_notes(ctx, spec, _sectors(spec, "AF", row))[("org.ngo_spending", "AF", "total", Y)]
    province = yb._sector_total_notes(ctx, spec, _sectors(spec, "AF04", row), {"AF04": "Maidan Wardak"})[
        ("org.ngo_spending", "AF04", "total", Y)]

    assert "It leaves out the governance figure printed beside it, so it is US$3 less" in national
    assert "because it leaves out the governance figure printed beside it." in province


def test_fruit_area_series_says_when_its_newest_year_is_far_from_the_year_before():
    spec = next(s for s in yb.AGRICULTURE_SERIES if s.sheet.strip() == "Fruits, Oil seed")
    years = ["2025-26", "2024-25", "2023-24"]

    apple = yb._jump_note(spec, "agri.fruit_area", years, {"2025-26": 71356, "2024-25": 32465, "2023-24": 31228})
    peach = yb._jump_note(spec, "agri.fruit_area", years, {"2025-26": 14827, "2024-25": 9000, "2023-24": 8997})
    melon = yb._jump_note(spec, "agri.vine_area", years, {"2025-26": 60576, "2024-25": 77934, "2023-24": 64944})

    assert apple == ("This table gives 71,356 hectares for 2025-26, 2.2 times the 32,465 it gives for 2024-25. The "
                     "yearbook does not say whether what it covers changed between these years.")
    assert peach.startswith("This table gives 14,827 hectares for 2025-26, 65% more than the 9,000 it gives for 2024-25.")
    assert melon is None
    fall = yb._jump_note(spec, "agri.vine_area", years, {"2025-26": 10, "2024-25": 40})
    assert "75% less than the 40" in fall
    # Other national tables have no such check: their rows swing with the harvest.
    crops = next(s for s in yb.AGRICULTURE_SERIES if s.sheet.strip() == "Agricultural production")
    assert crops.jump is None and yb._jump_note(crops, "agri.barley_prod", years, {"2025-26": 9, "2024-25": 1}) is None


def test_health_table_6_2_reads_years_headed_2023_2024():
    ctx = _ctx("gsia.health")
    rows = [("Table 6-2: hospitals and doctors by year", None, None, None, None),
            (None, None, "2022-2023", "2023-2024", "2024/25"),
            ("1", "Total number of hospitals ", 732, 768, 792),
            ("1-1", "   Emirate Hospitals ", 203, 204, 208),
            ("1-2", "   Private hospitals", 529, 564, 584)]

    yb.load_health_national(ctx, rows)

    got = {(o["indicator_id"], o["disagg"], o["period_label"]): o["value"] for o in ctx._obs}
    assert got[("health.hospitals_all", "total", "2022-23")] == 732
    assert got[("health.hospitals_all", "private", "2023-24")] == 564
    assert got[("health.hospitals_all", "government", "2024-25")] == 208
    checks = {f["payload"]["check"] for f in ctx.findings}
    assert "header" not in checks and "total_mismatch" not in checks
    assert checks == {"series_rows"}                # the fixture leaves out the other rows of the table


def test_health_table_6_2_without_year_labels_is_reported_and_not_read():
    ctx = _ctx("gsia.health")

    yb.load_health_national(ctx, [("Table 6-2: by year",), (None, None, 1401, 1402, 1403), ("1", "Total", 1, 2, 3)])

    assert ctx._obs == [] and ctx.findings[0]["payload"]["check"] == "header"


def test_reexport_pair_sums_are_compared_exactly_and_the_title_names_both_kinds_of_pair():
    ctx = _ctx("gsia.reexports")
    known = {("Other countries",): Decimal(19252), ("Other countries", "Bahrain"): Decimal(19250),
             ("Other countries", "Belgium"): Decimal(2)}
    said = {("Other countries",): Decimal(19252)}
    sums = {("Other countries", "Bahrain"): Decimal(19252)}

    trade._check_pairs(ctx, _pairs_sheet(), said, sums, known, "Table 15")

    [finding] = ctx.findings
    assert finding["title"] == ("Table 16: 1 pair of places adds up to a different figure than Table 15, and 1 pair "
                                "of Table 15 has no rows here; both kept as listed")
    assert finding["payload"]["pairs"] == [
        dict(place=["Other countries", "Bahrain"], this_table=19252.0, other_table=19250.0),
        dict(place=["Other countries", "Belgium"], this_table=None, other_table=2.0)]
    assert finding["payload"]["compared_with"] == "Table 15"


def test_reexport_pair_within_half_a_dollar_is_not_listed():
    ctx = _ctx("gsia.reexports")

    trade._check_pairs(ctx, _pairs_sheet(), {}, {("Iran", "Iraq"): Decimal("10.40")}, {("Iran", "Iraq"): Decimal(10)})

    assert ctx.findings == []


def test_reexport_pairs_title_counts_each_kind():
    title = trade._pairs_title("Table 16", "Table 15", 3, 4, 0)
    only_here = trade._pairs_title("Table 16", "the table without commodities", 0, 0, 2)

    assert title == ("Table 16: 3 pairs of places add up to a different figure than Table 15, and 4 pairs of Table 15 "
                     "have no rows here; both kept as listed")
    assert only_here == ("Table 16: 2 pairs listed here are not in the table without commodities; both kept as listed")


def test_mining_caveat_lists_the_missing_minerals_in_two_plain_sentences():
    caveats = DS["gsia.industry"]["caveats"]

    assert industry.MINERAL_NAMES["coal_north_companies"] == "coal from the northern coal companies"
    assert ("2023-24 has no figure for crude oil, coal from the northern coal companies, rukham stone, lapis lazuli, "
            "emerald, talc and chromite.") in caveats
    assert "so the 2023-24 and 2024-25 totals both leave them out" in caveats
    assert "coal of the companies of the north" not in caveats


def test_agriculture_caveats_name_the_median_rule_the_fruit_area_jump_and_the_hidden_animals_table():
    caveats = DS["gsia.agriculture"]["caveats"]
    animals = IND["agri.animals_treated"]["description"]

    assert "median province" in caveats and "against about 2.1" not in caveats
    assert "Ghazni and Farah" in caveats and "46 tonnes per hectare" in caveats
    assert "71,356" in caveats and "14,827" in caveats
    assert "the site does not show them yet" in caveats
    assert "in its own unit" not in animals and "counted in animals" in animals


# ------------------------------------------------------------------ repair round 2: one note per map


def _ngo_row(rest: float, emergency: float, infrastructure: float, governance: float, total: float) -> dict:
    return dict(health=rest, agriculture=0, education=0, emergency=emergency, social_safety_net=0,
                infrastructure=infrastructure, governance=governance, total=total)


NAMES = {"AF01": "Kabul", "AF02": "Kapisa", "AF03": "Parwan", "AF04": "Maidan Wardak", "AF05": "Logar",
         "AF32": "Herat"}


def test_ngo_spending_map_note_is_the_same_for_every_province_and_never_gives_one_provinces_gap():
    # Kabul, Herat and Parwan as the 2025-26 file prints them (health stands for the four sectors it always counts).
    spec = _ngo_sector_spec()
    ctx = _ctx()
    rows = {"AF01": _ngo_row(42551437, 2307692, 715768, 1045121, 44859129),
            "AF32": _ngo_row(19171398, 2217666, 555680, 16603, 19727078),
            "AF03": _ngo_row(3110036, 117385, 0, 0, 3227421)}
    national = {k: sum(r[k] for r in rows.values()) for k in rows["AF01"]}
    cells = [c for eid, row in {**rows, "AF": national}.items() for c in _sectors(spec, eid, row)]

    notes = yb._sector_total_notes(ctx, spec, cells, NAMES)

    province = {notes[("org.ngo_spending", eid, "total", Y)] for eid in rows}
    assert province == {
        "This is the total the yearbook prints. In Herat and Kabul it is less than the seven sectors added up, because "
        "it leaves out one or more of the emergency, infrastructure and governance figures printed beside it. In the "
        "other province it is the sum of the sectors. For the whole country the yearbook prints US$67,813,628, while "
        "the sectors add up to US$71,808,786."}
    # Parwan's total adds up, and its note says so by naming the others; Kabul's gap is not shown on Herat.
    [note] = province
    assert "US$1,760,889" not in note and "US$2,234,269" not in note
    # The national total keeps its own note: it is never on the province map.
    assert notes[("org.ngo_spending", "AF", "total", Y)].endswith("It is the sum of the province totals.")
    # The review item still lists each total with its gap.
    [finding] = ctx.findings
    assert {(r["entity_id"], tuple(r["left_out"] or ())) for r in finding["payload"]["sample"]} == {
        ("AF", ()), ("AF01", ("infrastructure", "governance")), ("AF32", ("emergency", "governance"))}


def test_ngo_map_note_names_where_totals_add_up_when_most_provinces_differ():
    spec = _ngo_sector_spec()
    rows = {"AF01": _ngo_row(100, 0, 5, 3, 100), "AF02": _ngo_row(100, 0, 0, 4, 100),
            "AF04": _ngo_row(100, 0, 6, 0, 100), "AF05": _ngo_row(100, 0, 7, 2, 100),
            "AF03": _ngo_row(100, 9, 0, 0, 109)}
    cells = [c for eid, row in rows.items() for c in _sectors(spec, eid, row)]

    notes = yb._sector_total_notes(_ctx(), spec, cells, NAMES)

    assert {notes[("org.ngo_spending", eid, "total", Y)] for eid in rows} == {
        "This is the total the yearbook prints. In 4 of the 5 provinces it is less than the seven sectors added up, "
        "because it leaves out one or more of the infrastructure and governance figures printed beside it. It is the "
        "sum of the sectors only in Parwan."}


def test_ngo_map_note_without_one_explaining_set_of_sectors_says_only_that_totals_differ():
    spec = _ngo_sector_spec()
    # Kabul's gap of 8 is infrastructure + governance and also health alone, so no sector is named.
    rows = {"AF01": dict(health=8, agriculture=20, education=0, emergency=0, social_safety_net=0, infrastructure=5,
                         governance=3, total=28),
            "AF02": _ngo_row(10, 0, 0, 0, 10)}
    cells = [c for eid, row in rows.items() for c in _sectors(spec, eid, row)]

    notes = yb._sector_total_notes(_ctx(), spec, cells, NAMES)

    assert notes[("org.ngo_spending", "AF02", "total", Y)] == notes[("org.ngo_spending", "AF01", "total", Y)] == (
        "This is the total the yearbook prints. In Kabul it is not the sum of the seven sectors printed beside it. "
        "In the other province it is the sum of the sectors.")


def test_crop_map_note_stands_on_every_province_of_that_crop_only_and_names_the_places():
    ctx = _ctx("gsia.agriculture")
    for eid, prod, area in (("AF01", 150, 100), ("AF02", 160, 100), ("AF03", 170, 100), ("AF04", 9000, 830)):
        _add(ctx, "agri.barley_prod", eid, prod)
        _add(ctx, "agri.barley_area", eid, area)
        _add(ctx, "agri.maize_prod", eid, 200)                   # maize: every province alike, no note
        _add(ctx, "agri.maize_area", eid, 100)
    _add(ctx, "agri.barley_area", "AF05", 40)                    # an area without a production is on the map too

    yb._check_province_yields(ctx, NAMES)

    barley = {o["notes"] for o in ctx._obs if o["indicator_id"].startswith("agri.barley")}
    assert barley == {"Production divided by area gives 11 tonnes per hectare in Maidan Wardak. Half the provinces "
                      "with a harvest give less than 1.6 tonnes per hectare and half give more. The production or the "
                      "area given for Maidan Wardak may be misprinted in the yearbook."}
    assert {o["notes"] for o in ctx._obs if o["indicator_id"].startswith("agri.maize")} == {None}
    assert [p["entity_id"] for p in ctx.findings[0]["payload"]["pairs"]] == ["AF04"]


def test_province_names_are_read_only_when_a_note_needs_them(monkeypatch):
    calls = []
    monkeypatch.setattr(yb, "_place_names", lambda ctx: calls.append(ctx) or {"AF04": "Maidan Wardak"})
    quiet = _ctx("gsia.agriculture")
    for eid in ("AF01", "AF02", "AF03"):
        _add(quiet, "agri.barley_prod", eid, 150)
        _add(quiet, "agri.barley_area", eid, 100)

    yb._check_province_yields(quiet)
    assert calls == [] and quiet.findings == []

    loud = _ctx("gsia.agriculture")
    for eid, prod in (("AF01", 150), ("AF02", 160), ("AF04", 9000)):
        _add(loud, "agri.barley_prod", eid, prod)
        _add(loud, "agri.barley_area", eid, 100)
    yb._check_province_yields(loud)
    assert calls == [loud] and "in Maidan Wardak" in loud._obs[0]["notes"]


def test_place_names_without_a_database_fall_back_to_nothing():
    assert yb._place_names(_ctx()) == {}


def test_ngo_and_agriculture_texts_point_to_the_one_note_per_map():
    ngos = DS["gsia.ngos"]["caveats"]
    assert "adds up only where those figures are zero" in ngos
    assert "Herat (US$2,234,269), Kabul (US$1,760,889) and Nangarhar (US$993,451)" in ngos
    assert "Each such total says so in its note" not in ngos
    spending = IND["org.ngo_spending"]["description"]
    assert "the notes on each total say by how much" not in spending
    assert "names the sectors it leaves out and the provinces where it adds up" in spending
    agri = DS["gsia.agriculture"]["caveats"]
    assert "each such value says so in its note" not in agri
    assert "in every province, names such provinces and their figures" in agri
