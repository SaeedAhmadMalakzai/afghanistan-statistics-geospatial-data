"""Data fixes for FEWS NET IPC and WFP prices. Pure tests: no database, no archived files.

The feature properties copy the layout of FEWS NET's file of 1 October 2026 (CS, ML1 and ML2, each in Phase 2 and
Phase 3). The price rows copy WFP's layout and real rows: Kabul diesel across the 2002 currency change, a wage
series that resumes only in 2014, the sheep series that stops in 2002, and wheat, which WFP already gives in new
afghanis for 2000 to 2002."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from naqsha.ingest import registry
from naqsha.ingest.connectors import humanitarian as h
from naqsha.stats.indicators import INDICATORS

DASHES = ("—", "–")


def _props(scenario: str, value: int, start: str, end: str) -> dict:
    return {"projection_start": start, "projection_end": end, "reporting_date": "2026-10-01",
            "classification_scale": "IPC 3.1", "scenario": scenario, "value": value, "unit_type": "fsc_admin_lhz",
            "country_code": "AF"}


FEATURES = [{"properties": _props("CS", 2, "2026-10-01", "2026-10-31")},
            {"properties": _props("CS", 3, "2026-10-01", "2026-10-31")},
            {"properties": _props("ML1", 2, "2026-10-01", "2027-01-31")},
            {"properties": _props("ML1", 3, "2026-10-01", "2027-01-31")},
            {"properties": _props("ML2", 2, "2027-02-01", "2027-05-31")},
            {"properties": _props("ML2", 3, "2027-02-01", "2027-05-31")}]


# ------------------------------------------------------------ IPC: the current situation only

def test_only_the_current_situation_goes_on_the_ipc_map_layer():
    layers = [h.ipc_layer(f["properties"]) for f in FEATURES]
    assert layers == ["ipc", "ipc", "ipc_projection", "ipc_projection", "ipc_projection", "ipc_projection"]


def test_a_projection_is_labelled_with_its_own_period():
    assert h.ipc_label(FEATURES[1]["properties"]) == "IPC Phase 3"
    assert h.ipc_label(FEATURES[5]["properties"]) == "IPC Phase 3, projection for 2027-02-01 to 2027-05-31"


def test_the_period_is_the_current_situation_period_whatever_the_feature_order():
    label, start, end, analysis = h.ipc_current_period(list(reversed(FEATURES)))
    assert (label, start, end, analysis) == ("2026-10", date(2026, 10, 1), date(2026, 10, 31), date(2026, 10, 1))


def test_a_current_situation_over_several_months_gets_a_range_label():
    feats = [{"properties": _props("CS", 2, "2026-10-01", "2027-01-31")}]
    assert h.ipc_current_period(feats)[0] == "2026-10 to 2027-01"


def test_a_file_without_a_current_situation_is_refused():
    with pytest.raises(ValueError):
        h.ipc_current_period(FEATURES[2:])


def test_two_current_situation_periods_are_refused():
    feats = FEATURES[:1] + [{"properties": _props("CS", 3, "2026-06-01", "2026-06-30")}]
    with pytest.raises(ValueError):
        h.ipc_current_period(feats)


def test_bamyan_is_phase_2_when_only_the_current_situation_counts():
    # Bamyan (AF10): the current situation is Phase 2 on all but 0.04 percent; ML1 and ML2 are Phase 3. The old
    # loader averaged all six polygons and stored 2.67 (drawn as Phase 3, 'Crisis').
    cs = [(2.0, 17_982.0), (3.0, 7.03)]
    mean, worst, left_out = h.ipc_summary(cs)
    assert round(mean, 2) == 2.0
    assert worst == 2 and left_out == [3]


def test_the_mean_is_weighted_by_area_and_adds_up_split_polygons():
    mean, worst, left_out = h.ipc_summary([(2, 30.0), (3, 50.0), (3, 20.0)])
    assert mean == pytest.approx((2 * 30 + 3 * 70) / 100)
    assert worst == 3 and left_out == []


def test_worst_ignores_a_phase_below_one_percent_and_keeps_one_at_or_above():
    assert h.ipc_summary([(2, 99.5), (3, 0.5)])[1] == 2
    assert h.ipc_summary([(2, 99.0), (3, 1.0)])[1] == 3
    # A polygon that only touches the place has no area and never counts.
    assert h.ipc_summary([(2, 50.0), (3, 0.0)])[1:] == (2, [])


def test_values_that_are_not_ipc_phases_are_left_out():
    assert h.ipc_summary([(2, 10.0), (99, 90.0)])[:2] == (2.0, 2)
    assert h.ipc_summary([(99, 10.0)]) is None
    assert h.ipc_summary([]) is None


# (entity_id, level, parent_id, phase, km2) rows as the loader's overlay query gives them. Herat (AF32): the city
# district AF3201 is Phase 3, which is 0.39 percent of the province. Karukh (AF3204) has a 0.16 km2 Phase 3 strip.
# Badghis (AF31) has only strips of Phase 3, none of them 1 percent of a district.
OVERLAY = [
    ("AF32", 1, "AF", 2, 61_160.0), ("AF32", 1, "AF", 3, 237.04),
    ("AF3201", 2, "AF32", 2, 9.70), ("AF3201", 2, "AF32", 3, 231.6),
    ("AF3204", 2, "AF32", 2, 2_124.6), ("AF3204", 2, "AF32", 3, 0.16),
    ("AF31", 1, "AF", 2, 18_000.0), ("AF31", 1, "AF", 3, 1.68),
    ("AF3104", 2, "AF31", 2, 2_962.4), ("AF3104", 2, "AF31", 3, 0.011),
    ("AF3110", 2, "AF31", 2, 1_847.4), ("AF3110", 2, "AF31", 3, 0.37),
]
OCT = (date(2026, 10, 1), date(2026, 10, 31), date(2026, 10, 1))


def test_a_province_takes_the_worst_phase_of_its_districts():
    v = h.ipc_values(OVERLAY)
    assert (v["AF3201"].worst, v["AF3204"].worst) == (3, 2)
    assert v["AF3204"].left_out == (3,) and not v["AF3204"].from_districts
    # Herat city's Phase 3 is under 1 percent of the province, yet it is the province's worst phase.
    assert v["AF32"].worst == 3 and v["AF32"].from_districts and v["AF32"].left_out == ()
    # Badghis: Phase 3 only in strips under 1 percent of a district.
    assert v["AF31"].worst == 2 and v["AF31"].left_out == (3,)
    assert round(v["AF31"].mean, 2) == 2.0


def test_a_province_without_district_values_uses_its_own_area():
    v = h.ipc_values([("AF31", 1, "AF", 2, 99.0), ("AF31", 1, "AF", 3, 1.0)])
    assert v["AF31"].worst == 3 and not v["AF31"].from_districts


def test_notes_say_current_situation_period_and_threshold():
    v = h.ipc_values(OVERLAY)
    total, worst = h.ipc_notes(*OCT, v["AF3204"])
    assert "current situation, October 2026 (analysis of 1 October 2026)" in total
    assert "Projections are not included" in total and "not by population" in total
    assert "at least 1 percent" in worst
    assert worst.endswith("Phase 3 covers less than 1 percent of this place and is not counted.")
    _, worst2 = h.ipc_notes(*OCT, h.IpcValue(2.0, 2, (3, 4), False))
    assert worst2.endswith("Phase 3 and 4 cover less than 1 percent of this place and are not counted.")
    _, worst3 = h.ipc_notes(*OCT, v["AF3201"])
    assert "not counted" not in worst3
    _, herat = h.ipc_notes(*OCT, v["AF32"])
    assert herat.startswith("Highest of the worst phases of this province's districts")
    assert "not counted" not in herat
    _, badghis = h.ipc_notes(*OCT, v["AF31"])
    assert badghis.endswith("Phase 3 reaches this province only in strips under 1 percent of a district and is "
                            "not counted.")
    assert not any(d in total + worst + worst2 + herat + badghis for d in DASHES)


# ------------------------------------------------------------ WFP: old afghanis

HEAD = ("date", "commodity", "unit", "pricetype", "currency", "price", "usdprice")


def _rows(*rows: tuple) -> list[dict]:
    return [dict(zip(HEAD, r)) for r in rows]


DIESEL = ("Fuel (diesel)", "L", "Retail")
WAGE = ("Wage (non-qualified labour, non-agricultural)", "Day", "Retail")
SHEEP = ("Livestock (sheep, one-year-old alive female)", "Unit", "Retail")
WHEAT = ("Wheat", "KG", "Retail")

PRICES = _rows(
    ("2002-11-15", *DIESEL, "AFN", "18225", "383.68"),
    ("2002-12-15", *DIESEL, "AFN", "14800", "311.58"),     # Kabul, 15 December 2002
    ("2003-01-15", *DIESEL, "AFN", "14", "0.33"),          # Kabul, 15 January 2003
    ("2003-02-15", *DIESEL, "AFN", "15", "0.35"),
    ("2000-01-15", *WAGE, "AFN", "24000", "512.82"),
    ("2002-12-15", *WAGE, "AFN", "77917", "1640.36"),
    ("2014-02-15", *WAGE, "AFN", "250", "4.42"),           # the series resumes 11 years later
    ("2000-05-15", *SHEEP, "AFN", "168889", "3555.56"),
    ("2002-12-15", *SHEEP, "AFN", "5833333", "122807.01"),  # no row after 2002
    ("2000-01-15", *WHEAT, "AFN", "13.75", "0.29"),        # already in new afghanis
    ("2002-12-15", *WHEAT, "AFN", "8.07", "0.17"),
    ("2003-01-15", *WHEAT, "AFN", "7", "0.16"),
)


def test_diesel_wage_and_sheep_before_2003_are_old_afghanis_and_wheat_is_not():
    marked, series, problems = h.old_afghani_rows(PRICES)
    assert marked == {0, 1, 4, 5, 7, 8}
    assert problems == []
    by = {(s.commodity, s.unit, s.pricetype): s for s in series}
    assert set(by) == {DIESEL, WAGE, SHEEP}
    assert by[DIESEL].rows == 2 and by[DIESEL].evidence == "median 14,800 in 2002-12, 14 in 2003-01"
    assert by[WAGE].evidence == "median 77,917 in 2002-12, 250 in 2014-02"
    assert (by[SHEEP].low, by[SHEEP].high) == (Decimal("168889"), Decimal("5833333"))


def test_rows_from_2003_on_are_never_marked():
    marked, _, _ = h.old_afghani_rows(PRICES)
    assert all(PRICES[i]["date"] < "2003-01-01" for i in marked)


def test_the_price_and_the_dollar_figure_are_never_changed():
    before = [dict(r) for r in PRICES]
    h.old_afghani_rows(PRICES)
    assert PRICES == before


def test_a_series_wfp_has_rebased_is_left_alone():
    rebased = _rows(("2002-12-15", *DIESEL, "AFN", "14.8", "0.31"), ("2003-01-15", *DIESEL, "AFN", "14", "0.33"),
                    ("2002-12-15", *SHEEP, "AFN", "5833.33", "122.81"), ("2003-06-15", *SHEEP, "AFN", "5900", "126"))
    marked, series, problems = h.old_afghani_rows(rebased)
    assert marked == set() and series == []
    assert len(problems) == 1 and problems[0].startswith("Livestock (sheep")


def test_a_listed_series_without_sequel_that_wfp_has_rebased_is_left_alone():
    rebased = _rows(("2000-05-15", *SHEEP, "AFN", "168.889", "3.56"), ("2002-12-15", *SHEEP, "AFN", "5833.333", "122.81"))
    marked, series, problems = h.old_afghani_rows(rebased)
    assert marked == set() and series == []
    assert len(problems) == 1 and "about 1,000 times lower" in problems[0]


def test_a_row_already_in_new_afghanis_inside_an_old_series_is_not_marked():
    mixed = _rows(("2002-10-15", *DIESEL, "AFN", "12500", "263.16"), ("2002-11-15", *DIESEL, "AFN", "18", "0.38"),
                  ("2002-12-15", *DIESEL, "AFN", "14800", "311.58"), ("2003-01-15", *DIESEL, "AFN", "14", "0.33"))
    marked, _, problems = h.old_afghani_rows(mixed)
    assert marked == {0, 2}
    assert problems and "1 price(s) before 2003 look like new afghanis" in problems[0]


def test_rows_in_another_currency_or_without_a_price_are_ignored():
    rows = _rows(("2002-12-15", *DIESEL, "USD", "300", "300"), ("2002-12-15", *DIESEL, "AFN", "", ""),
                 ("bad-date", *DIESEL, "AFN", "14800", ""))
    assert h.old_afghani_rows(rows) == (set(), [], [])


def test_the_old_afghani_code_fits_the_currency_column():
    assert h.OLD_AFGHANI == "AFA" and len(h.OLD_AFGHANI) == 3


# ------------------------------------------------------------ what readers are told

def _ds(dataset_id: str) -> dict:
    return next(d for d in registry.DATASETS if d["dataset_id"] == dataset_id)


def test_ipc_metadata_says_current_situation_only_and_the_worst_rule():
    ds = _ds("fews.ipc")
    assert "Only the current situation is drawn on the map and used for the values" in ds["methodology"]
    assert "at least 1 percent" in ds["methodology"] and "not by population" in ds["caveats"]
    ind = next(i for i in INDICATORS if i["indicator_id"] == "food.ipc_phase")
    assert "projections are not included" in ind["description"]
    for text in (ds["methodology"], ds["caveats"], ind["description"]):
        assert not any(d in text for d in DASHES)


def test_wfp_metadata_explains_the_old_afghanis():
    ds = _ds("wfp.prices")
    assert "marked AFA" in ds["caveats"] and "1,000 times too high" in ds["caveats"]
    assert "AFN" in ds["methodology"]
    for text in (ds["methodology"], ds["caveats"]):
        assert not any(d in text for d in DASHES)


# ------------------------------------------------------------ IOM DTM: the same figures give the same notes

class _OfflineConn:
    """Takes the SQL a loader writes and refuses every read: the loader must not need the database here."""

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        if sql.lstrip().upper().startswith("SELECT"):
            raise AssertionError("no database in these tests")
        return self


DTM_UNITS = {"AF": (None, "Afghanistan", 0), "AF20": ("AF", "Samangan", 1), "AF2008": ("AF20", "Khulm", 2),
             "AF21": ("AF", "Balkh", 1), "AF2101": ("AF21", "Mazar-e-Sharif", 2), "AF2116": ("AF21", "Chahi", 2)}
DTM_COLUMNS = ("id,operation,admin0Name,admin0Pcode,admin1Name,admin1Pcode,admin2Name,admin2Pcode,adminLevel,"
               "numPresentIdpInd,reportingDate,yearReportingDate,monthReportingDate,roundNumber,displacementReason,"
               "numberMales,numberFemales,idpOriginAdmin1Name,idpOriginAdmin1Pcode,assessmentType,operationStatus")
BASELINE = "Returns and displacement in Afghanistan"


def _dtm_line(a1: str, p1: str, a2: str, p2: str, level: int, n: int) -> str:
    return (f",{BASELINE},Afghanistan,AFG,{a1},{p1},{a2},{p2},{level},{n},2022-12-31T00:00:00,2022,12,16,"
            "Conflict,,,,,BA,Active")


def _balkh_note(tmp_path, monkeypatch, lines: list[str]) -> str:
    from naqsha.ingest.framework import Ctx, Fetched
    monkeypatch.setattr(h, "_v04_units", lambda ctx: DTM_UNITS)
    monkeypatch.setattr(h, "_indicators", lambda ctx, *d: None)
    path = tmp_path / "dtm_admin0-2.csv"
    path.write_text("\n".join([DTM_COLUMNS, *lines]) + "\n", encoding="utf-8")
    ctx = Ctx(conn=_OfflineConn(), dataset=dict(dataset_id="iom.dtm", url="https://example.invalid", methodology=None),
              run_id=0, files=[Fetched(path=path, sha256="x")], version_id=0)
    h.load_dtm(ctx)
    return next(o["notes"] for o in ctx._obs if o["entity_id"] == "AF21" and o["indicator_id"] == "disp.idps")


def test_dtm_province_note_does_not_depend_on_iom_row_order(tmp_path, monkeypatch):
    # IOM's file of 30 November 2026 has the same figures as the published one of 28 November, but lists
    # Khulm (AF2110) and Sharak-e-Hayratan (AF2116) in another order in two rounds. The Balkh note must not change.
    lines = [_dtm_line("Balkh", "AF21", "", "", 1, 500),
             _dtm_line("Balkh", "AF21", "Khulm", "AF2110", 2, 70),
             _dtm_line("Balkh", "AF21", "Sharak-e-Hayratan", "AF2116", 2, 30)]
    first = _balkh_note(tmp_path, monkeypatch, lines)
    second = _balkh_note(tmp_path, monkeypatch, [lines[0], lines[2], lines[1]])
    assert first == second
    assert "Sharak-e-Hayratan (code AF2116)" in first and "includes Khulm (IOM code AF2110)" in first
    assert not any(d in first for d in DASHES)


# ------------------------------------------------------------ IPC: thin strips do not set 'worst' (repair 2)

# (entity_id, level, parent_id, phase, km2, km2 without strips less than 2 km wide), from the overlay of FEWS NET's
# map of 1 October 2026 on COD-AB v04. Want (AF1610) and Jabal Saraj (AF0305) have Phase 3 only in thin strips over
# 1 percent of the district; Gizab (AF2506) has a solid area of it, 4.9 percent of the district.
STRIPS = [
    ("AF03", 1, "AF", 2, 5_552.28, 5_523.09), ("AF03", 1, "AF", 3, 1.89, 0.0),
    ("AF0305", 2, "AF03", 2, 101.26, 99.0), ("AF0305", 2, "AF03", 3, 1.40, 0.0),
    ("AF0301", 2, "AF03", 2, 258.06, 257.0),
    ("AF16", 1, "AF", 2, 9_527.11, 9_501.77), ("AF16", 1, "AF", 3, 152.33, 133.67),
    ("AF1610", 2, "AF16", 2, 317.32, 316.0), ("AF1610", 2, "AF16", 3, 3.71, 0.0),
    ("AF1606", 2, "AF16", 2, 1_453.0, 1_440.0), ("AF1606", 2, "AF16", 3, 137.45, 133.39),
    ("AF25", 1, "AF", 2, 13_101.23, 13_057.50), ("AF25", 1, "AF", 3, 128.66, 118.13),
    ("AF2506", 2, "AF25", 2, 2_498.7, 2_490.0), ("AF2506", 2, "AF25", 3, 128.04, 118.25),
    ("AF2503", 2, "AF25", 2, 1_295.0, 1_290.0), ("AF2503", 2, "AF25", 3, 0.06, 0.0),
]
NAMES = {"AF0305": "Jabal Saraj", "AF1610": "Want", "AF1606": "Kamdesh", "AF2506": "Gizab"}


def test_a_phase_over_one_percent_only_in_thin_strips_is_not_the_worst():
    want = h.ipc_place([(2, 317.32, 316.0), (3, 3.71, 0.0)])
    assert (want.worst, want.left_out, want.strips) == (2, (3,), (3,))
    gizab = h.ipc_place([(2, 2_498.7, 2_490.0), (3, 128.04, 118.25)])
    assert (gizab.worst, gizab.left_out, gizab.strips) == (3, (), ())


def test_the_strip_test_does_not_change_the_mean():
    with_strips = h.ipc_place([(2, 317.32, 316.0), (3, 3.71, 0.0)])
    without = h.ipc_place([(2, 317.32), (3, 3.71)])
    assert with_strips.mean == without.mean
    assert without.worst == 3        # the area-only rule, as before


def test_a_place_too_narrow_for_the_strip_test_falls_back_to_whole_areas():
    narrow = h.ipc_place([(2, 1.5, 0.0), (3, 0.5, 0.0)])
    assert narrow.worst == 3 and narrow.left_out == ()


def test_provinces_lose_a_worst_phase_set_only_by_strips_and_keep_one_set_by_a_solid_area():
    v = h.ipc_values(STRIPS)
    assert (v["AF0305"].worst, v["AF1610"].worst, v["AF2506"].worst, v["AF1606"].worst) == (2, 2, 3, 3)
    assert v["AF03"].worst == 2 and v["AF03"].left_out == (3,) and [p for p, _, _ in v["AF03"].strips] == [3]
    assert v["AF16"].worst == 3 and v["AF16"].set_by[0][0] == "AF1606"
    assert v["AF25"].worst == 3 and [d for d, _, _ in v["AF25"].set_by] == ["AF2506"]
    assert v["AF25"].districts == 2
    assert round(v["AF25"].mean, 2) == round(h.ipc_values([r[:5] for r in STRIPS])["AF25"].mean, 2)


def test_worst_notes_give_the_area_and_name_the_district_that_sets_a_province():
    v = h.ipc_values(STRIPS)
    _, want = h.ipc_notes(*OCT, v["AF1610"], NAMES)
    assert "Thin strips less than 2 km wide do not count." in want
    assert want.endswith("Phase 3 covers 3.7 km2 here (1.1 percent of this place), but without thin strips less "
                         "than 2 km wide it covers less than 1 percent, so it is not counted.")
    _, gizab = h.ipc_notes(*OCT, v["AF2506"], NAMES)
    assert gizab.endswith("Phase 3 covers 128 km2 here, 4.8 percent of this place.")
    _, uruzgan = h.ipc_notes(*OCT, v["AF25"], NAMES)
    assert uruzgan.endswith("Phase 3 comes from Gizab district (128 km2, 4.8 percent of it).")
    _, parwan = h.ipc_notes(*OCT, v["AF03"], NAMES)
    assert parwan.endswith("Phase 3 reaches this province only in thin strips or in areas under 1 percent of a "
                           "district, and is not counted.")
    for text in (want, gizab, uruzgan, parwan):
        assert not any(d in text for d in DASHES)


def test_a_province_note_counts_its_districts_when_many_set_its_worst():
    many = h.IpcValue(3.0, 3, (), True, set_by=tuple((f"AF17{i:02d}", 100.0, 1.0) for i in range(1, 6)),
                      districts=29)
    _, note = h.ipc_notes(*OCT, many)
    assert note.endswith("Phase 3 is the worst phase of 5 of its 29 districts.")
    every = h.IpcValue(3.0, 3, (), True, set_by=(("AF1701", 630.0, 1.0),), districts=1)
    assert "comes from" not in h.ipc_notes(*OCT, every)[1]


def test_percentages_in_notes_never_read_higher_than_they_are():
    assert (h._percent(0.9996), h._percent(0.04874), h._percent(0.0115)) == ("99", "4.8", "1.1")
    assert (h._km2(1_440.4), h._km2(37.6), h._km2(3.71)) == ("1,440", "38", "3.7")


def test_ipc_metadata_states_the_strip_rule():
    ds = _ds("fews.ipc")
    ind = next(i for i in INDICATORS if i["indicator_id"] == "food.ipc_phase")
    assert "thin strips less than 2 km wide" in ds["methodology"] and "less than 2 km wide" in ds["caveats"]
    assert "thin strips less than 2 km wide" in ind["description"]
    assert h.IPC_STRIP_WIDTH_M == 2000


# ------------------------------------------------------------ values a load now files under another name

def _cur(obs_id: int, ind: str, eid: str, disagg: str, period: str, value: float) -> dict:
    return dict(obs_id=obs_id, indicator_id=ind, entity_id=eid, disagg=disagg, period_label=period, value=value)


OLD_WASH = "sector:Operatioanl Presence: Water, Sanitation & Hygiene"
WASH = "sector:Water, Sanitation & Hygiene"


def test_replaced_values_are_those_whose_breakdown_the_load_no_longer_gives_for_its_period():
    current = [_cur(1, "org.partners", "AF2116", OLD_WASH, "2026-Q2", 1),
               _cur(2, "org.partners", "AF01", OLD_WASH, "2026-Q2", 5),
               _cur(3, "org.partners", "AF01", WASH, "2026-Q2", 5),
               _cur(4, "org.partners", "AF01", "sector:Health", "2026-Q2", 3),     # dropped: _check_missing's job
               _cur(5, "org.partners", "AF01", OLD_WASH, "2026-Q1", 4)]            # an older quarter stays
    loaded = [("org.partners", "AF01", WASH, "2026-Q2"), ("org.partners", "AF02", "sector:Health", "2026-Q2")]
    assert [r["obs_id"] for r in h.replaced_values(current, loaded)] == [1, 2]
    assert h.replaced_values(current, []) == []


class _ReplayConn:
    """Answers the two reads of _ask_about_replaced with fixed rows and takes every write."""

    def __init__(self, current: list[dict], asked: list[int] = ()):
        self.current, self.asked, self.reads = current, list(asked), []

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        text = " ".join(sql.split())
        if text.upper().startswith("SELECT"):
            self.reads.append(text)
            rows = self.current if "FROM stat.observation" in text else [dict(payload=dict(obs_ids=self.asked))]
            return type("R", (), {"fetchall": lambda _self: rows})()
        return self


def _dtm_ctx(tmp_path, monkeypatch, conn, current_version: int | None):
    from naqsha.ingest.framework import Ctx, Fetched
    monkeypatch.setattr(h, "_v04_units", lambda ctx: DTM_UNITS)
    monkeypatch.setattr(h, "_indicators", lambda ctx, *d: None)
    cma = "Climate and mobility in Afghanistan"
    lines = [_dtm_line("Balkh", "AF21", "", "", 1, 500),
             _dtm_line("Balkh", "AF21", "Mazar-e-Sharif", "AF2101", 2, 400),
             _dtm_line("Balkh", "AF21", "", "", 1, 900).replace(BASELINE, cma).replace("2022-12-31", "2026-01-31"),
             _dtm_line("Balkh", "AF21", "Sharak-e-Hayratan", "AF2116", 2, 874).replace(BASELINE, cma)
             .replace("2022-12-31", "2026-01-31")]
    path = tmp_path / "dtm_admin0-2.csv"
    path.write_text("\n".join([DTM_COLUMNS, *lines]) + "\n", encoding="utf-8")
    return Ctx(conn=conn, dataset=dict(dataset_id="iom.dtm", url="https://example.invalid", methodology=None,
                                       current_version_id=current_version),
               run_id=0, files=[Fetched(path=path, sha256="x")], version_id=7)


def test_a_reload_asks_about_climate_mobility_values_now_under_their_own_indicator(tmp_path, monkeypatch):
    current = [_cur(11, "disp.idps", "AF21", "climate_mobility", "2026-01", 900),
               _cur(12, "disp.idps", "AF2116", "climate_mobility", "2026-01", 874),   # Sharak-e-Hayratan's, on Chahi
               _cur(13, "disp.idps", "AF21", "total", "2022-12", 500)]
    ctx = _dtm_ctx(tmp_path, monkeypatch, _ReplayConn(current), current_version=7)
    h.load_dtm(ctx)
    asked = [f for f in ctx.findings if f["kind"] == "missing_value"]
    assert len(asked) == 1
    p = asked[0]["payload"]
    assert p["obs_ids"] == [11, 12] and ctx.stats["obs_replaced"] == 2
    assert "disp.idps_cma" in asked[0]["title"] and "disp.idps_cma" in p["reason"]
    assert p["differ"] == [dict(indicator_id="disp.idps", entity_id="AF2116", disagg="climate_mobility",
                                period="2026-01", value=874, now_indicator_id="disp.idps_cma", now_disagg="total",
                                now_value=None)]


def test_values_asked_about_already_are_not_asked_again(tmp_path, monkeypatch):
    current = [_cur(11, "disp.idps", "AF21", "climate_mobility", "2026-01", 900)]
    ctx = _dtm_ctx(tmp_path, monkeypatch, _ReplayConn(current, asked=[11]), current_version=7)
    h.load_dtm(ctx)
    assert not [f for f in ctx.findings if f["kind"] == "missing_value"] and ctx.stats["obs_replaced"] == 1


def test_a_new_or_held_version_never_asks(tmp_path, monkeypatch):
    # An approval of a held version (published version 3, this one 7): a new missing-value finding would hold it
    # again, so nothing is read or asked.
    conn = _ReplayConn([_cur(11, "disp.idps", "AF21", "climate_mobility", "2026-01", 900)])
    ctx = _dtm_ctx(tmp_path, monkeypatch, conn, current_version=3)
    h.load_dtm(ctx)
    assert conn.reads == [] and not ctx.findings and "obs_replaced" not in ctx.stats


def test_the_3w_question_maps_the_misspelt_wash_label_to_its_clean_name():
    assert f"sector:{h.sector_label(OLD_WASH[7:], '')}" == WASH


# ------------------------------------------------------------ IOM: the indicator other chains share

def test_disp_idps_still_says_which_iom_series_it_holds():
    # disp.idps is shared with UNHCR now; its description must still say that IOM's values are the baseline
    # assessment, which ends in December 2022, and the Climate and Mobility series must point back to it.
    ind = {i["indicator_id"]: i for i in INDICATORS}
    assert "baseline assessment, 2017 to December 2022" in ind["disp.idps"]["description"]
    assert "iom.dtm" in ind["disp.idps"]["preferred"]
    assert "not one trend" in ind["disp.idps_cma"]["description"]
