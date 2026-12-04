"""Data fixes for the DHS 2015 survey and the World Bank WDI loaders (audit of 30 Nov 2026). Pure: no database.

The loaders run on small files written like the archived ones, with the catalogue upsert and the place matcher
replaced by stand-ins.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from naqsha.ingest import framework as fw
from naqsha.ingest.connectors import international as intl
from naqsha.stats.indicators import INDICATORS, WB_INDICATORS

FIVE, TEN, TWO, THREE = ("Five years preceding the survey", "Ten years preceding the survey",
                         "Two years preceding the survey", "Three years preceding the survey")


def _dhs_row(ind: str, label: str, value, *, window: str = "", preferred: int = 1, low="", high="",
             unweighted="", indicator: str = "x") -> dict:
    return dict(IndicatorId=ind, Indicator=indicator, ByVariableLabel=window, IsPreferred=preferred, IsTotal=1,
                CharacteristicCategory="Total" if label == "Total" else "Region", CharacteristicLabel=label,
                Value=value, CILow=low, CIHigh=high, DenominatorUnweighted=unweighted, DenominatorWeighted="")


class _Matcher:
    NAMES = {"Zabul": "AF26", "Helmand": "AF30", "Herat": "AF32"}

    def __init__(self, conn):
        pass

    def province(self, name):
        return self.NAMES.get(name)


@pytest.fixture()
def catalogue(monkeypatch) -> dict[str, dict]:
    """The catalogue rows a load would upsert, by indicator id (last write wins, as in the database)."""
    seen: dict[str, dict] = {}
    monkeypatch.setattr(intl, "ensure_indicators", lambda conn, rows: seen.update({r["indicator_id"]: r for r in rows}))
    monkeypatch.setattr(intl, "Matcher", _Matcher)
    return seen


def _ctx(tmp_path: Path, name: str, payload: dict, dataset_id: str) -> fw.Ctx:
    path = tmp_path / name
    path.write_text(json.dumps(payload))
    return fw.Ctx(conn=None, dataset=dict(dataset_id=dataset_id), run_id=0,
                  files=[fw.Fetched(path=path, sha256="test")])


def _dhs_file() -> dict:
    """Rows as the DHS indicator API gives them for AF2015DHS (values from the archived file)."""
    return dict(
        national=[
            _dhs_row("CM_ECMR_C_IMR", "Total", 45, window=FIVE, low=39, high=51),
            _dhs_row("CM_ECMR_C_IMR", "Total", 50, window=TEN, preferred=0, low=45, high=54),
            _dhs_row("RH_DELP_C_DHF", "Total", 51.8, window=THREE, preferred=0, unweighted=19391),
            _dhs_row("RH_DELP_C_DHF", "Total", 48.1, window=FIVE, preferred=0, unweighted=32712),
            _dhs_row("RH_DELP_C_DHF", "Total", 54.3, window=TWO, unweighted=12291),
            _dhs_row("RH_ANCP_W_SKP", "Total", 61, window=TWO, unweighted=11762),
            _dhs_row("CH_VACC_C_BAS", "Total", 45.7, unweighted=5820),
        ],
        subnational=[
            _dhs_row("CM_ECMR_C_IMR", "Zabul", 17, window=TEN, low=0, high=34),
            _dhs_row("CM_ECMR_C_IMR", "Helmand", 3, window=TEN, low=0, high=5),
            _dhs_row("CM_ECMR_C_IMR", "Herat", 49, window=TEN, low=31, high=67),
            _dhs_row("RH_DELP_C_DHF", "Zabul", 39.4, window=TWO, unweighted=69),
            _dhs_row("RH_DELP_C_DHF", "Zabul", 26, window=FIVE, preferred=0, unweighted=215),
            _dhs_row("CH_VACC_C_BAS", "Zabul", 19.7, unweighted=25),
            _dhs_row("CH_VACC_C_BAS", "Herat", 50.1, unweighted=200),
        ])


def _load_dhs(tmp_path) -> dict[tuple, dict]:
    ctx = _ctx(tmp_path, "af2015dhs_api.json", _dhs_file(), "dhs.af2015")
    intl.load_dhs(ctx)
    return {(o["indicator_id"], o["entity_id"], o["period_label"]): o for o in ctx._obs}


# ------------------------------------------------------------ DHS: confidence bounds

@pytest.mark.parametrize("raw, stored", [(0, 0), (0.0, 0.0), (34, 34), ("", None), (None, None)])
def test_a_published_bound_of_zero_is_kept_and_an_empty_one_is_not(raw, stored):
    assert intl._dhs_bound(raw) == stored
    assert (intl._dhs_bound(raw) is None) == (stored is None)


def test_the_two_infant_mortality_intervals_that_start_at_zero_keep_their_lower_bound(tmp_path, catalogue):
    obs = _load_dhs(tmp_path)
    zabul = obs[("health.imr", "AF26", intl.DHS_TEN_YEAR_PERIOD)]
    helmand = obs[("health.imr", "AF30", intl.DHS_TEN_YEAR_PERIOD)]
    assert (zabul["value_low"], zabul["value_high"]) == (0, 34)
    assert (helmand["value_low"], helmand["value_high"]) == (0, 5)
    assert all((o["value_low"] is None) == (o["value_high"] is None) for o in obs.values())


# ------------------------------------------------------------ DHS: mortality windows

def test_province_mortality_rates_share_their_period_only_with_the_national_ten_year_rate(tmp_path, catalogue):
    obs = _load_dhs(tmp_path)
    imr = [o for o in obs.values() if o["indicator_id"] == "health.imr"]
    provinces = [o for o in imr if o["entity_id"] != "AF"]
    assert {o["period_label"] for o in provinces} == {intl.DHS_TEN_YEAR_PERIOD}
    # The map's national figure is the AF value of the same dataset, period and breakdown.
    comparator = obs[("health.imr", "AF", intl.DHS_TEN_YEAR_PERIOD)]
    assert comparator["value"] == 50 and (comparator["value_low"], comparator["value_high"]) == (45, 54)
    five_year = obs[("health.imr", "AF", "2015")]
    assert five_year["value"] == 45
    assert five_year["period_label"] != comparator["period_label"]


def test_each_mortality_value_records_its_reference_window(tmp_path, catalogue):
    obs = _load_dhs(tmp_path)
    ten = obs[("health.imr", "AF", intl.DHS_TEN_YEAR_PERIOD)]
    five = obs[("health.imr", "AF", "2015")]
    herat = obs[("health.imr", "AF32", intl.DHS_TEN_YEAR_PERIOD)]
    assert (ten["period_start"], ten["period_end"]) == (date(2005, 6, 15), date(2016, 2, 23))
    assert (five["period_start"], five["period_end"]) == (date(2010, 6, 15), date(2016, 2, 23))
    assert ten["notes"].startswith("Rate for the ten years before the survey.")
    assert five["notes"].startswith("Rate for the five years before the survey.")
    assert herat["notes"].startswith("Rate for the ten years before the survey.")
    assert "not with the five-year rate" in herat["notes"]


def test_other_non_preferred_windows_are_still_skipped(tmp_path, catalogue):
    obs = _load_dhs(tmp_path)
    delivery = [o for o in obs.values() if o["indicator_id"] == "health.facility_delivery"]
    assert sorted((o["entity_id"], o["value"]) for o in delivery) == [("AF", 54.3), ("AF26", 39.4)]


def test_infant_mortality_is_shown_as_whole_numbers_like_the_source(tmp_path, catalogue):
    _load_dhs(tmp_path)
    assert catalogue["health.imr"]["decimals"] == 0
    assert catalogue["health.facility_delivery"]["decimals"] == 1
    # Under-five mortality is shared with the World Bank, which publishes one decimal: its central entry stays.
    u5mr = next(i for i in INDICATORS if i["indicator_id"] == "health.u5mr")
    assert u5mr["decimals"] == 1 and "whole numbers" in u5mr["description"]


# ------------------------------------------------------------ DHS: two-year windows

def test_births_figures_name_their_two_year_window_and_their_base(tmp_path, catalogue):
    obs = _load_dhs(tmp_path)
    delivery = obs[("health.facility_delivery", "AF", "2015")]
    anc = obs[("health.anc_skilled", "AF", "2015")]
    assert delivery["notes"].startswith("Live births in the two years before the survey.")
    assert anc["notes"].startswith("Women with a live birth in the two years before the survey.")
    assert delivery["period_start"] == date(2013, 6, 15)
    for iid in ("health.anc_skilled", "health.facility_delivery", "health.skilled_birth"):
        assert "two years before the survey" in intl.DHS_DESCRIPTIONS[iid]
    assert catalogue["health.facility_delivery"]["description"] == intl.DHS_DESCRIPTIONS["health.facility_delivery"]


# ------------------------------------------------------------ DHS: Zabul and small samples

def test_every_zabul_value_says_the_survey_reached_only_part_of_the_province(tmp_path, catalogue):
    obs = _load_dhs(tmp_path)
    zabul = [o for o in obs.values() if o["entity_id"] == intl.DHS_ZABUL]
    assert len(zabul) == 3
    assert all(intl.DHS_ZABUL_NOTE in o["notes"] for o in zabul)
    assert {o["confidence"] for o in zabul} == {"low"}
    others = [o for o in obs.values() if o["entity_id"] not in (intl.DHS_ZABUL,)]
    assert all(intl.DHS_ZABUL_NOTE not in (o["notes"] or "") for o in others)
    assert {o["confidence"] for o in others} == {"medium"}


def test_a_value_from_fewer_than_fifty_cases_says_so(tmp_path, catalogue):
    obs = _load_dhs(tmp_path)
    vacc = obs[("health.vacc_basic", "AF26", "2015")]
    assert vacc["value"] == 19.7
    assert vacc["notes"].startswith("Based on 25 cases in the survey sample (unweighted).")
    assert obs[("health.vacc_basic", "AF32", "2015")]["notes"] is None


def test_values_are_the_published_ones(tmp_path, catalogue):
    obs = _load_dhs(tmp_path)
    published = {(r["IndicatorId"], r["CharacteristicLabel"], r["ByVariableLabel"]): r["Value"]
                 for rows in _dhs_file().values() for r in rows}
    assert obs[("health.imr", "AF26", intl.DHS_TEN_YEAR_PERIOD)]["value"] == published[("CM_ECMR_C_IMR", "Zabul", TEN)]
    assert obs[("health.facility_delivery", "AF", "2015")]["value"] == published[("RH_DELP_C_DHF", "Total", TWO)]


# ------------------------------------------------------------ World Bank

def _wb_point(code: str, title: str, year: int, value) -> dict:
    return dict(indicator=dict(id=code, value=title), date=str(year), value=value, obs_status="")


def _load_wb(tmp_path, payload: dict) -> fw.Ctx:
    ctx = _ctx(tmp_path, "wdi_afg.json", payload, "wb.wdi")
    intl.load_worldbank(ctx)
    return ctx


def test_maternal_mortality_is_a_modelled_estimate(tmp_path, catalogue):
    title = "Maternal mortality ratio (modeled estimate, per 100,000 live births)"
    ctx = _load_wb(tmp_path, {"SH.STA.MMRT": [_wb_point("SH.STA.MMRT", title, 2023, 521)],
                              "SP.POP.TOTL": [_wb_point("SP.POP.TOTL", "Population, total", 2023, 41454761)]})
    mmr = next(o for o in ctx._obs if o["indicator_id"] == "health.mmr")
    pop = next(o for o in ctx._obs if o["indicator_id"] == "pop.total")
    assert (mmr["value"], mmr["estimate_type"]) == (521, "modeled")
    assert mmr["notes"] == intl.WB_MODELLED_NOTE
    assert (pop["estimate_type"], pop["notes"]) == ("international_estimate", None)
    assert "modelled estimate" in catalogue["health.mmr"]["name_en"]


def test_ilo_series_stay_modelled(tmp_path, catalogue):
    title = "Unemployment, total (% of total labor force) (modeled ILO estimate)"
    ctx = _load_wb(tmp_path, {"SL.UEM.TOTL.ZS": [_wb_point("SL.UEM.TOTL.ZS", title, 2024, 13.3)]})
    assert ctx._obs[0]["estimate_type"] == "modeled"


def test_the_two_series_the_world_bank_withdrew_are_not_listed_and_old_files_still_load(tmp_path, catalogue):
    assert "EN.ATM.CO2E.PC" not in WB_INDICATORS
    assert "SM.POP.REFG.OR" not in WB_INDICATORS
    ctx = _load_wb(tmp_path, {"EN.ATM.CO2E.PC": [], "SM.POP.REFG.OR": [],
                              "SP.POP.TOTL": [_wb_point("SP.POP.TOTL", "Population, total", 2023, 41454761)]})
    assert ctx.stats["series_not_listed"] == ["EN.ATM.CO2E.PC", "SM.POP.REFG.OR"]
    assert ctx.stats["series"] == 1 and len(ctx._obs) == 1
    assert ctx.findings == []
    assert "env.co2_pc" not in catalogue


def test_a_listed_series_that_comes_back_empty_is_reported(tmp_path, catalogue):
    ctx = _load_wb(tmp_path, {"SP.POP.TOTL": [], "SP.POP.GROW": [_wb_point("SP.POP.GROW", "x", 2023, None)]})
    assert ctx._obs == []
    assert ctx.stats["series_empty"] == ["SP.POP.TOTL", "SP.POP.GROW"]
    assert [f["severity"] for f in ctx.findings] == ["warning", "warning"]
    assert "SP.POP.TOTL" in ctx.findings[0]["title"]


def test_the_urban_share_text_says_the_world_bank_values_are_its_own_series():
    urban = next(i for i in INDICATORS if i["indicator_id"] == "pop.urban_share")
    assert "SP.URB.TOTL.IN.ZS" in urban["derivation"]
    assert "not computed here" in urban["derivation"]


def test_the_world_bank_description_builder_is_unchanged(tmp_path, catalogue):
    _load_wb(tmp_path, {})
    assert catalogue["health.mmr"]["description"] == "World Bank WDI series SH.STA.MMRT."
