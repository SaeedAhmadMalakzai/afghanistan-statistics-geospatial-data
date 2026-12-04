"""Data fixes for the UNHCR and USGS loaders and the earthquake counts (audit of 30 Nov 2026). Pure: no database.

The loaders run on small files written like the archived ones, with the database connection replaced by a stand-in
that answers the few queries they make.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from naqsha.ingest import framework as fw
from naqsha.ingest import registry
from naqsha.ingest.connectors import international as intl
from naqsha.stats import derive
from naqsha.stats.indicators import INDICATORS

CATALOGUE = {i["indicator_id"]: i for i in INDICATORS}
DATASETS = {d["dataset_id"]: d for d in registry.DATASETS}


# ------------------------------------------------------------------ UNHCR

def _nat(year: int, refugees, asylum, returned, idps, oip="-") -> dict:
    return dict(year=year, coo_iso="AFG", coa_iso="-", coa_name="-", refugees=refugees, asylum_seekers=asylum,
                returned_refugees=returned, idps=idps, oip=oip)


def _coa(year: int, iso: str, name: str, refugees, oip="-") -> dict:
    return dict(year=year, coo_iso="AFG", coa_iso=iso, coa_name=name, refugees=refugees, oip=oip)


def _unhcr_file() -> dict:
    """Rows as the UNHCR population API gives them (values from the archived file of 28 Nov 2026)."""
    return dict(
        national=[_nat(2024, 5766586, 384732, 364443, 3199710),
                  _nat(2025, 2671560, 270007, 1947183, 3199023, oip=1030958),
                  _nat(2026, 2362041, 227739, 396477, 3253295, oip=947855)],
        by_country=[_coa(2024, "IRN", "Iran (Islamic Rep. of)", 3477082),
                    _coa(2025, "IRN", "Iran (Islamic Rep. of)", 758339, oip=879500),
                    _coa(2026, "IRN", "Iran (Islamic Rep. of)", 757788, oip=797000),
                    _coa(2026, "DEU", "Germany", 306121),
                    _coa(2026, "AFG", "Afghanistan", "0")])


def _by_key(obs: list[dict]) -> dict[tuple, dict]:
    return {(o["indicator_id"], o["disagg"], o["period_label"]): o for o in obs}


def test_unhcr_newest_year_of_a_file_fetched_before_it_ended_is_mid_year():
    obs = _by_key(intl.unhcr_observations(_unhcr_file(), date(2026, 11, 28)))

    mid = obs[("disp.refugees_abroad", "total", "2026 (mid-year)")]
    full = obs[("disp.refugees_abroad", "total", "2025")]

    assert ("disp.refugees_abroad", "total", "2026") not in obs
    assert (mid["value"], mid["period_start"], mid["period_end"]) == (2362041, date(2026, 1, 1), date(2026, 6, 30))
    assert (full["period_start"], full["period_end"]) == (date(2025, 1, 1), date(2025, 12, 31))


@pytest.mark.parametrize("fetched, label", [(date(2027, 3, 1), "2026 (mid-year)"), (date(2027, 5, 31), "2026 (mid-year)"),
                                            (date(2027, 8, 1), "2026")])
def test_unhcr_newest_year_stays_mid_year_until_the_end_year_release(fetched, label):
    obs = _by_key(intl.unhcr_observations(_unhcr_file(), fetched))

    assert ("disp.refugees_abroad", "total", label) in obs
    assert ("disp.refugees_abroad", "total", "2025") in obs


def test_unhcr_mid_year_notes_do_not_say_end_of_year_or_full_year():
    obs = [o for o in intl.unhcr_observations(_unhcr_file(), date(2026, 11, 28)) if "mid-year" in o["period_label"]]

    assert len(obs) == 8  # national: refugees, asylum-seekers, returns, IDPs, oip; Iran and Germany refugees, Iran oip
    for o in obs:
        assert ("30 June 2026" in o["notes"] or "January to June 2026" in o["notes"]), o
        assert "provisional" in o["notes"], o
        assert "End-year" not in o["notes"] and "end of year" not in o["notes"] and "during the year" not in o["notes"]
    returns = next(o for o in obs if o["indicator_id"] == "disp.returnees")
    assert "January to June 2026" in returns["notes"]


def test_unhcr_refugee_returns_are_the_statistic_total():
    obs = [o for o in intl.unhcr_observations(_unhcr_file(), date(2026, 11, 28)) if o["indicator_id"] == "disp.returnees"]

    assert {o["disagg"] for o in obs} == {"total"}
    assert {o["period_label"]: o["value"] for o in obs} == {"2024": 364443, "2025": 1947183, "2026 (mid-year)": 396477}


def test_unhcr_oip_is_loaded_where_reported_and_named_on_refugee_figures():
    obs = _by_key(intl.unhcr_observations(_unhcr_file(), date(2026, 11, 28)))

    oip = {k: o["value"] for k, o in obs.items() if k[0] == "disp.oip_abroad"}
    assert oip == {("disp.oip_abroad", "total", "2025"): 1030958, ("disp.oip_abroad", "total", "2026 (mid-year)"): 947855,
                   ("disp.oip_abroad", "coa:IRN", "2025"): 879500,
                   ("disp.oip_abroad", "coa:IRN", "2026 (mid-year)"): 797000}
    assert "1,030,958 other people in need of international protection" in obs[
        ("disp.refugees_abroad", "total", "2025")]["notes"]
    assert obs[("disp.refugees_abroad", "coa:IRN", "2025")]["notes"].startswith("Iran (Islamic Rep. of). Not counted")
    assert obs[("disp.refugees_abroad", "total", "2024")]["notes"] == (
        "End-year stock of refugees of Afghan origin in all countries of asylum.")
    assert obs[("disp.refugees_abroad", "coa:IRN", "2024")]["notes"] == "Iran (Islamic Rep. of)"


def test_unhcr_values_are_the_file_values_and_afghanistan_as_asylum_country_is_skipped():
    obs = intl.unhcr_observations(_unhcr_file(), date(2026, 11, 28))

    assert not any(o["disagg"] == "coa:AFG" for o in obs)
    nat = {r["year"]: r for r in _unhcr_file()["national"]}
    for o in obs:
        if o["disagg"] == "total":
            assert o["value"] == nat[int(o["period_label"][:4])][intl.UNHCR_FIELDS[o["indicator_id"]]]


def test_unhcr_earlier_keys_cover_the_plain_year_and_the_old_returns_breakdown():
    o = dict(indicator_id="disp.returnees", entity_id="AF", disagg="total", period_label="2026 (mid-year)")

    assert intl.unhcr_earlier_keys(o) == {("disp.returnees", "AF", "refugee_returns", "2026 (mid-year)"),
                                          ("disp.returnees", "AF", "refugee_returns", "2026"),
                                          ("disp.returnees", "AF", "total", "2026")}
    plain = dict(indicator_id="disp.idps", entity_id="AF", disagg="total", period_label="2025")
    assert intl.unhcr_earlier_keys(plain) == set()


class _Result:
    def __init__(self, rows):
        self.rows = rows

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows


class _UnhcrConn:
    """Answers load_unhcr's queries: the version's fetch time, the current values, the questions already asked."""

    def __init__(self, current: list[dict], asked: list[int]):
        self.current, self.asked = current, asked

    def execute(self, sql, params=None):
        if "meta.dataset_version" in sql and "fetched_at" in sql:
            return _Result([dict(fetched_at=datetime(2026, 11, 28, 14, 7, 49, tzinfo=timezone.utc))])
        if "FROM stat.observation" in sql:
            return _Result(self.current)
        if "meta.review_item" in sql:
            return _Result([dict(payload=dict(obs_ids=self.asked))])
        raise AssertionError(sql)


def _ctx(tmp_path: Path, name: str, payload, dataset_id: str, conn) -> fw.Ctx:
    path = tmp_path / name
    path.write_text(json.dumps(payload))
    return fw.Ctx(conn=conn, dataset=dict(dataset_id=dataset_id), run_id=0, version_id=25,
                  files=[fw.Fetched(path=path, sha256="test")])


def test_load_unhcr_puts_values_stored_under_old_keys_to_the_reviewer_once(tmp_path, monkeypatch):
    monkeypatch.setattr(intl, "ensure_indicators", lambda conn, rows: None)
    row = lambda i, iid, dis, pl, v: dict(obs_id=i, indicator_id=iid, entity_id="AF", disagg=dis, period_label=pl, value=v)
    current = [row(1, "disp.refugees_abroad", "total", "2026", 2362041.0),
               row(2, "disp.refugees_abroad", "coa:IRN", "2026", 757788.0),
               row(3, "disp.returnees", "refugee_returns", "2025", 1947183.0),
               row(4, "disp.returnees", "refugee_returns", "2026", 396477.0),
               row(5, "disp.refugees_abroad", "total", "2025", 2671560.0),
               row(6, "disp.idps", "total", "2026", 3253295.0)]
    ctx = _ctx(tmp_path, "afg_origin.json", _unhcr_file(), "unhcr.refugees", _UnhcrConn(current, asked=[6]))

    intl.load_unhcr(ctx)

    [f] = ctx.findings
    assert f["kind"] == "missing_value" and f["payload"]["obs_ids"] == [1, 2, 3, 4]
    assert {(s["period"], s["now_period"], s["disagg"], s["now_disagg"]) for s in f["payload"]["sample"]} >= {
        ("2026", "2026 (mid-year)", "total", "total"), ("2025", "2025", "refugee_returns", "total")}
    assert ctx.stats["mid_year"] == ["2026 (mid-year)"] and ctx.stats["obs_moved"] == 5
    assert all(o["source_url"] == "https://www.unhcr.org/refugee-statistics/download" for o in ctx._obs)


def test_displacement_names_do_not_credit_a_source_that_does_not_supply_the_values():
    for iid in ("disp.idps", "disp.returnees", "disp.refugees_abroad", "disp.oip_abroad"):
        i = CATALOGUE[iid]
        assert "IOM" not in i["name_en"] and i["name_prs"] and i["name_ps"], iid
        assert i["domain"] == "displacement" and i["description"], iid
    assert CATALOGUE["disp.returnees"]["name_en"] == "Refugees returned to Afghanistan"
    assert "UNHCR" in CATALOGUE["disp.idps"]["description"] and "IOM" in CATALOGUE["disp.idps"]["description"]


def test_unhcr_dataset_explains_mid_year_figures_and_the_new_group():
    d = DATASETS["unhcr.refugees"]

    assert "mid-year" in d["methodology"] and "1 June" in d["methodology"]
    assert "other people in need of international protection" in d["caveats"]
    assert "January to June" in d["caveats"]


# ------------------------------------------------------------------ USGS

def test_usgs_status_check_ignores_case():
    assert intl._usgs_status({"status": "REVIEWED"}) == "verified"
    assert intl._usgs_status({"status": "reviewed"}) == "verified"
    assert intl._usgs_status({"status": "automatic"}) == "provisional"
    assert intl._usgs_status({"status": None}) == "provisional"


def test_usgs_titles_use_the_files_own_spelling_only_when_exactly_one_fits():
    places = ["14 km NW of Ashk?sham, Afghanistan", "3 km S of Ashkāsham, Afghanistan",
              "20 km E of Z?bol, Iran", "5 km N of P?r?n, Afghanistan", "9 km W of Pārūn, Afghanistan",
              "7 km N of B?b, Iran", "1 km N of Bāb, Iran", "2 km N of Bīb, Iran", "Hindu Kush region, Afghanistan",
              None]

    titles = intl.usgs_titles(places)

    assert titles == {"14 km NW of Ashk?sham, Afghanistan": "14 km NW of Ashkāsham, Afghanistan",
                      "5 km N of P?r?n, Afghanistan": "5 km N of Pārūn, Afghanistan"}


class _Cursor:
    def __init__(self):
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params):
        self.calls.append((sql, params))


class _UsgsConn:
    def __init__(self):
        self.cur = _Cursor()

    def cursor(self):
        return self.cur


def _event(eid: str, place: str, status: str = "reviewed", mag: float = 4.5, t: int = 1792950264239) -> dict:
    return dict(id=eid, mag=mag, time=t, place=place, url=f"https://earthquake.usgs.gov/earthquakes/eventpage/{eid}",
                status=status, felt=None, alert=None, tsunami=0, magType="mb", coords=[71.1, 36.2, 117.0])


def test_load_usgs_writes_revised_times_pages_titles_and_status(tmp_path, monkeypatch):
    monkeypatch.setattr(intl, "assign_admin", lambda conn, table, version_id: 0)
    conn = _UsgsConn()
    rows = [_event("usb000k75h", "14 km NW of Ashk?sham, Afghanistan", status="REVIEWED"),
            _event("us6000u4va", "60 km SW of Ashkāsham, Afghanistan")]
    ctx = _ctx(tmp_path, "quakes.json", rows, "usgs.quakes", conn)

    intl.load_usgs(ctx)

    sql, params = conn.cur.calls[0]
    assert "occurred_at=EXCLUDED.occurred_at" in sql and "source_url=EXCLUDED.source_url" in sql
    assert params[0] == "usgs:usb000k75h" and params[4] == "14 km NW of Ashkāsham, Afghanistan"
    assert json.loads(params[5])["usgs_place"] == "14 km NW of Ashk?sham, Afghanistan"
    assert params[-1] == "verified" and params[-2].endswith("usb000k75h")
    assert "usgs_place" not in json.loads(conn.cur.calls[1][1][5])
    assert ctx.stats["titles_respelled"] == 1 and ctx.stats["titles_with_question_mark"] == 0
    assert ctx.stats["below_m4"] == 0 and not ctx.findings


def test_load_usgs_holds_a_list_that_may_be_cut_short(tmp_path, monkeypatch):
    monkeypatch.setattr(intl, "assign_admin", lambda conn, table, version_id: 0)
    monkeypatch.setattr(intl, "USGS_LIMIT", 2)
    ctx = _ctx(tmp_path, "quakes.json", [_event("a", "x"), _event("b", "y")], "usgs.quakes", _UsgsConn())

    intl.load_usgs(ctx)

    assert [f["severity"] for f in ctx.findings] == ["critical"]


def test_usgs_box_holds_the_whole_country():
    # Extent of the primary COD-AB v04 districts, as stored in geo.boundary.
    lon_min, lon_max, lat_min, lat_max = 60.4758, 74.8896, 29.3771, 38.4909
    b = intl.BBOX
    assert b["minlongitude"] < lon_min and b["maxlongitude"] > lon_max
    assert b["minlatitude"] < lat_min and b["maxlatitude"] > lat_max


def test_quake_counts_give_every_unit_a_value_with_zero_where_none_is_recorded():
    rows = [dict(unit="AF", n=3, mx=6.1), dict(unit="AF17", n=3, mx=6.1), dict(unit="AF1723", n=3, mx=6.1)]

    values = derive.quake_values(rows, ["AF17", "AF23", "AF1723", "AF2301"])

    assert values == [("AF", 3, "Largest: M6.1"), ("AF17", 3, "Largest: M6.1"), ("AF23", 0, derive.QUAKE_NONE),
                      ("AF1723", 3, "Largest: M6.1"), ("AF2301", 0, derive.QUAKE_NONE)]
    assert "recorded" in derive.QUAKE_METHOD and "0 means none is recorded" in derive.QUAKE_METHOD


def test_quake_dataset_title_and_method_match_what_is_loaded():
    d = DATASETS["usgs.quakes"]
    i = CATALOGUE["hazard.quakes_m4"]

    assert "2.5" not in d["title"] and "M4+" in d["title"]
    assert "2.5 or more in the last 30 days" in d["methodology"] and "hold none" in d["methodology"]
    assert d["caveats"] and d["temporal_coverage"]
    assert i["description"] and i["derivation"] and "0" in i["derivation"]


# ------------------------------------------------------------------ repair round 1

def _cur(i: int, iid: str, dis: str, pl: str, v: float) -> dict:
    return dict(obs_id=i, indicator_id=iid, entity_id="AF", disagg=dis, period_label=pl, value=v)


def test_unhcr_mid_year_rows_are_found_once_the_end_year_figure_of_that_year_is_loaded():
    loaded = {("disp.refugees_abroad", "AF", "total", "2026"): dict(disagg="total", period_label="2026", value=2400000),
              ("disp.refugees_abroad", "AF", "total", "2027 (mid-year)"): dict(disagg="total",
                                                                               period_label="2027 (mid-year)", value=1)}
    current = [_cur(1, "disp.refugees_abroad", "total", "2026 (mid-year)", 2362041.0),
               _cur(2, "disp.refugees_abroad", "coa:XYZ", "2026 (mid-year)", 5.0),
               _cur(3, "disp.refugees_abroad", "total", "2027 (mid-year)", 1.0),
               _cur(4, "disp.refugees_abroad", "total", "2025 (mid-year)", 9.0),
               _cur(5, "disp.refugees_abroad", "total", "2026", 2362041.0)]

    found = intl.unhcr_replaced_mid_year(current, loaded)

    assert [(r["obs_id"], r["now"] and r["now"]["value"]) for r in found] == [(1, 2400000), (2, None)]


class _UnhcrConnEndYearOut(_UnhcrConn):
    """The same file, fetched after UNHCR's end-year release: 2026 is an end-year figure."""

    def execute(self, sql, params=None):
        if "meta.dataset_version" in sql and "fetched_at" in sql:
            return _Result([dict(fetched_at=datetime(2027, 8, 1, 9, 0, tzinfo=timezone.utc))])
        return super().execute(sql, params)


def test_load_unhcr_asks_once_about_mid_year_rows_the_end_year_figures_replace(tmp_path, monkeypatch):
    monkeypatch.setattr(intl, "ensure_indicators", lambda conn, rows: None)
    current = [_cur(11, "disp.refugees_abroad", "total", "2026 (mid-year)", 2362041.0),
               _cur(12, "disp.returnees", "total", "2026 (mid-year)", 396477.0),
               _cur(13, "disp.refugees_abroad", "coa:XYZ", "2026 (mid-year)", 5.0),
               _cur(14, "disp.idps", "total", "2026 (mid-year)", 3253295.0)]
    ctx = _ctx(tmp_path, "afg_origin.json", _unhcr_file(), "unhcr.refugees", _UnhcrConnEndYearOut(current, asked=[14]))

    intl.load_unhcr(ctx)

    [f] = ctx.findings
    assert f["kind"] == "missing_value" and f["payload"]["obs_ids"] == [11, 12, 13]
    assert f["title"] == ("3 values of unhcr.refugees published before are replaced by UNHCR's end-year figure "
                          "for the same year")
    assert f["payload"]["reason"] == "replaced by UNHCR's end-year figure for the same year"
    assert "provisional" in f["payload"]["why"]
    now = {(s["indicator_id"], s["disagg"], s["period"]): (s["now_period"], s["now_value"])
           for s in f["payload"]["sample"]}
    assert now == {("disp.refugees_abroad", "total", "2026 (mid-year)"): ("2026", 2362041.0),
                   ("disp.returnees", "total", "2026 (mid-year)"): ("2026", 396477.0),
                   ("disp.refugees_abroad", "coa:XYZ", "2026 (mid-year)"): (None, None)}
    assert ctx.stats["obs_mid_year_replaced"] == 4 and "obs_moved" not in ctx.stats
    assert "mid_year" not in ctx.stats


def test_load_unhcr_moved_question_carries_a_true_public_reason(tmp_path, monkeypatch):
    monkeypatch.setattr(intl, "ensure_indicators", lambda conn, rows: None)
    current = [_cur(1, "disp.refugees_abroad", "total", "2026", 2362041.0)]
    ctx = _ctx(tmp_path, "afg_origin.json", _unhcr_file(), "unhcr.refugees", _UnhcrConn(current, asked=[]))

    intl.load_unhcr(ctx)

    [f] = ctx.findings
    assert f["title"] == "1 value of unhcr.refugees published before is now stored under a new period or breakdown"
    assert f["payload"]["reason"] == "now stored under a new period or breakdown"
    assert f["payload"]["sample"][0]["now_period"] == "2026 (mid-year)"
    assert f["payload"]["sample"][0]["now_value"] == 2362041.0
    assert "obs_mid_year_replaced" not in ctx.stats


def test_unhcr_newest_year_is_the_newest_with_a_figure_and_a_dash_is_no_zero():
    data = _unhcr_file()
    data["national"].append(_nat(2027, "-", "-", "-", "-"))
    data["by_country"].append(_coa(2027, "IRN", "Iran (Islamic Rep. of)", "-"))

    obs = _by_key(intl.unhcr_observations(data, date(2027, 1, 10)))

    assert obs[("disp.refugees_abroad", "total", "2026 (mid-year)")]["value"] == 2362041
    assert ("disp.refugees_abroad", "total", "2026") not in obs
    assert all(o["value"] is None for k, o in obs.items() if k[2].startswith("2027"))


def test_unhcr_fetch_asks_up_to_the_current_year():
    assert intl._unhcr_year_to(date(2027, 1, 3)) == 2027
    assert intl._unhcr_year_to(date(2026, 11, 30)) == 2026


def test_unhcr_temporal_coverage_names_no_fetch_date_that_will_go_stale():
    cov = DATASETS["unhcr.refugees"]["temporal_coverage"]

    assert "November 2026" not in cov and "mid-2026" not in cov and "mid-year" in cov


@pytest.mark.parametrize("placed, events, current, skip", [
    (0, 8370, 4929.0, True),      # events lost their province: every count would become 0
    (0, 0, None, True),           # nothing placed at all
    (3000, 8370, 4929.0, True),   # the national count would fall below 70 percent
    (4929, 8370, 4929.0, False),
    (4935, 8380, 4929.0, False),  # new earthquakes
    (3500, 8370, 4929.0, False),  # 71 percent: kept
    (4929, 8370, None, False),    # first run
])
def test_quake_counts_are_not_rewritten_from_events_that_lost_their_place(placed, events, current, skip):
    assert (derive.quake_skip_reason(placed, events, current) is not None) is skip


def test_idps_cma_description_quotes_the_current_name_of_the_idp_statistic():
    d = CATALOGUE["disp.idps_cma"]["description"]

    assert "'Internally displaced persons (IOM DTM)'" not in d
    assert f"'{CATALOGUE['disp.idps']['name_en']}' (IOM DTM baseline series)" in d


def test_wdi_caveats_say_what_the_api_said_and_how_unchanged_values_keep_their_version():
    c = DATASETS["wb.wdi"]["caveats"]

    assert "the World Bank has deleted" not in c and "no longer finds either series" in c and "may have been" in c
    assert "A value that did not change since an earlier fetch keeps the version of that fetch." in c


def test_idp_statistic_has_one_name_for_both_sources_and_its_description_names_both():
    # IOM DTM and UNHCR values both sit under disp.idps, each under its own dataset, so the name credits neither.
    # tests/test_datafix_humanitarian_a.py:427 still expects the old name; that line is the one to change.
    i = CATALOGUE["disp.idps"]

    assert i["name_en"] == "Internally displaced persons"
    assert "IOM" in i["description"] and "UNHCR" in i["description"]
    assert not any(s in f"{i['name_prs']} {i['name_ps']}" for s in ("IOM", "UNHCR", "DTM"))
