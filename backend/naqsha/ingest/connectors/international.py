"""International APIs: World Bank WDI, DHS Program, UNHCR refugee statistics, USGS earthquakes."""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone

from ...stats.indicators import DHS_INDICATORS, INDICATORS, WB_INDICATORS
from ..framework import (Ctx, Fetched, Matcher, assign_admin, connector, ensure_indicators, get_json, raw_path,
                         snapshot_json, year_period)

KNOWN = {i["indicator_id"] for i in INDICATORS}


def _register_extra(ctx: Ctx, rows: list[dict]) -> None:
    """Add catalogue entries for indicators that only this source reports (never overwrite shared ones)."""
    ensure_indicators(ctx.conn, [r for r in rows if r["indicator_id"] not in KNOWN])
    ensure_indicators(ctx.conn, [i for i in INDICATORS if i["indicator_id"] in {r["indicator_id"] for r in rows}])


# ------------------------------------------------------------ World Bank

WB_API = "https://api.worldbank.org/v2/country/AFG/indicator/{code}"


def fetch_worldbank(ctx: Ctx) -> list[Fetched]:
    out = {}
    for code in WB_INDICATORS:
        data = get_json(WB_API.format(code=code), params={"format": "json", "per_page": 100})
        out[code] = data[1] if isinstance(data, list) and len(data) > 1 and data[1] else []
    return [snapshot_json(out, raw_path("worldbank", "wdi_afg.json"))]


@connector("worldbank", fetch_worldbank)
def load_worldbank(ctx: Ctx) -> None:
    rows = []
    for code, (iid, domain, name, unit, unit_type, decimals, higher) in WB_INDICATORS.items():
        rows.append(dict(indicator_id=iid, domain=domain, name_en=name, unit=unit, unit_type=unit_type,
                         decimals=decimals, higher_is=higher, aggregation="sum" if unit_type == "count" else "none",
                         description=f"World Bank WDI series {code}."))
    _register_extra(ctx, rows)
    data = json.loads(ctx.file("wdi_afg.json").read_text())
    for code, series in data.items():
        if code not in WB_INDICATORS:
            # A series taken out of the list. Files fetched before keep it, as an empty list for the two the World
            # Bank deleted or archived (EN.ATM.CO2E.PC, SM.POP.REFG.OR).
            ctx.stats.setdefault("series_not_listed", []).append(code)
            continue
        iid = WB_INDICATORS[code][0]
        points = [p for p in series if p.get("value") is not None]
        if not points:
            # The fetch keeps no reason (an error message and an empty answer both come back as no data).
            ctx.stats.setdefault("series_empty", []).append(code)
            ctx.finding("anomaly", "warning", f"World Bank series {code} ({iid}) came back with no values",
                        indicator_id=iid, series=code)
            continue
        for p in points:
            pl, ps, pe = year_period(int(p["date"]))
            ctx.obs(iid, "AF", p["value"], period_label=pl, period_start=ps, period_end=pe,
                    estimate_type=_wb_estimate(code, p["indicator"]["value"]),
                    confidence="medium", verification_status="verified", boundary_basis="National",
                    methodology=f"World Bank WDI {code}: {p['indicator']['value']}",
                    source_url=f"https://data.worldbank.org/indicator/{code}?locations=AF",
                    notes=_wb_note(code, p))
        ctx.stat("series")


WB_MODELLED_NOTE = "Modelled estimate: the World Bank's own label for this series."


def _wb_modelled(code: str, title: str) -> bool:
    """The ILO labour series, and any series whose World Bank title says it is a modeled estimate."""
    return code.startswith("SL.") or "modeled" in (title or "").lower()


def _wb_estimate(code: str, title: str) -> str:
    return "modeled" if _wb_modelled(code, title) else "international_estimate"


def _wb_note(code: str, p: dict) -> str | None:
    parts = [p.get("obs_status") or None, WB_MODELLED_NOTE if _wb_modelled(code, p["indicator"]["value"]) else None]
    return " ".join(x for x in parts if x) or None


# ------------------------------------------------------------ DHS Program

DHS_API = "https://api.dhsprogram.com/rest/dhs/data"
DHS_SURVEY = "AF2015DHS"
DHS_FIELDWORK = (date(2015, 6, 15), date(2016, 2, 23))
DHS_PERIOD = "2015"
# A figure with a breakdown label in the file covers a period before the survey: so many years before each interview.
DHS_WINDOWS = {"Two years preceding the survey": 2, "Three years preceding the survey": 3,
               "Five years preceding the survey": 5, "Ten years preceding the survey": 10}
_YEARS = {2: "two", 3: "three", 5: "five", 10: "ten"}
# The DHS Program gives province mortality rates only for the ten years before the survey. Those rates, and the
# national rate for the same ten years, have a period of their own. The national five-year rate, the DHS Program's
# main national figure, keeps the survey's period. So a province map is never set beside the five-year rate.
DHS_TEN_YEAR_PERIOD = "10 years before the 2015 survey"
# Whom the figures for births in a recent period are about (the base of the DHS indicator).
DHS_BASES = {"RH_ANCP_W_SKP": "Women with a live birth in the {w} before the survey.",
             "RH_DELP_C_DHF": "Live births in the {w} before the survey.",
             "RH_DELA_C_SKP": "Live births in the {w} before the survey."}
# The DHS Program treats a value from fewer cases than this (unweighted) as less reliable.
DHS_FEW_CASES = 50
# In Zabul the survey reached only a small part of the province. The counts are those of the file (version 24).
DHS_ZABUL = "AF26"
DHS_ZABUL_NOTE = ("In Zabul the survey reached only a small part of the province: 169 households, against 606 to 875 "
                  "in each other province. With the survey's weights they stand for less than 0.1 percent of the "
                  "country's households, far less than Zabul's share of the population. This value may describe "
                  "only that part of Zabul, not the whole province.")
DHS_DESCRIPTIONS = {
    "health.imr": "Chance of dying before age one, per 1,000 live births (DHS Program survey of 2015). Province rates "
                  "cover the ten years before the survey. The national rate is given for the same ten years and for "
                  "the five years before the survey, which is the DHS Program's main national figure.",
    "health.anc_skilled": "Women with a live birth in the two years before the survey who had antenatal care from a "
                          "skilled provider, in percent (DHS Program survey of 2015).",
    "health.facility_delivery": "Live births in the two years before the survey that took place in a health "
                                "facility, in percent (DHS Program survey of 2015).",
    "health.skilled_birth": "Live births in the two years before the survey that a skilled provider assisted, in "
                            "percent (DHS Program survey of 2015).",
}


def fetch_dhs(ctx: Ctx) -> list[Fetched]:
    out = {}
    for breakdown in ("national", "subnational"):
        data = get_json(DHS_API, params={"surveyIds": DHS_SURVEY, "indicatorIds": ",".join(DHS_INDICATORS),
                                         "breakdown": breakdown, "f": "json", "perpage": 5000})
        out[breakdown] = data.get("Data", [])
    return [snapshot_json(out, raw_path("dhs", "af2015dhs_api.json"))]


def _dhs_keep(r: dict, breakdown: str) -> bool:
    """The figure the DHS Program prefers, and the national ten-year mortality rate: the one to set beside provinces."""
    if r.get("IsPreferred") or not r.get("ByVariableLabel"):
        return True
    return (breakdown == "national" and r["IndicatorId"].startswith("CM_ECMR")
            and DHS_WINDOWS.get(r["ByVariableLabel"]) == 10)


def _dhs_period(r: dict) -> tuple[str, date, date]:
    """Period label, first and last day. A figure for the N years before the survey starts N years before fieldwork."""
    start, end = DHS_FIELDWORK
    years = DHS_WINDOWS.get(r.get("ByVariableLabel") or "")
    if not years:
        return DHS_PERIOD, start, end
    label = DHS_TEN_YEAR_PERIOD if r["IndicatorId"].startswith("CM_ECMR") and years == 10 else DHS_PERIOD
    return label, start.replace(year=start.year - years), end


def _dhs_bound(v):
    """A confidence bound as published. The file writes a missing bound as an empty string; 0 is a real bound."""
    return None if v is None or v == "" else v


def _dhs_cases(r: dict) -> int | None:
    return _int(r.get("DenominatorUnweighted"))


def _dhs_note(r: dict, eid: str) -> str | None:
    iid, label = r["IndicatorId"], r.get("ByVariableLabel") or ""
    years = DHS_WINDOWS.get(label)
    parts = []
    if years:
        w = f"{_YEARS[years]} years"
        if iid.startswith("CM_ECMR"):
            parts.append(f"Rate for the {w} before the survey.")
            if eid != "AF":
                parts.append("The DHS Program gives province rates only for ten years. Compare them with the national "
                             "rate for the same ten years, not with the five-year rate.")
            elif years == 10:
                parts.append("It covers the same ten years as the province rates. The DHS Program's main national "
                             "figure is the rate for the five years before the survey.")
            else:
                parts.append("This is the DHS Program's main national figure. Province rates cover ten years: compare "
                             "them with the national ten-year rate.")
        else:
            parts.append(DHS_BASES.get(iid, "Period: the {w} before the survey.").format(w=w))
            parts.append("The DHS Program also publishes this figure for other periods, which can differ.")
    elif label:
        parts.append(f"Period: {label}.")
    n = _dhs_cases(r)
    if n is not None and n < DHS_FEW_CASES:
        parts.append(f"Based on {n} cases in the survey sample (unweighted). The DHS Program treats a value from fewer "
                     f"than {DHS_FEW_CASES} cases as less reliable.")
    if eid == DHS_ZABUL:
        parts.append(DHS_ZABUL_NOTE)
    return " ".join(parts) or None


@connector("dhs", fetch_dhs)
def load_dhs(ctx: Ctx) -> None:
    rows = []
    for _, (iid, name, unit, higher) in DHS_INDICATORS.items():
        domain = iid.split(".")[0]
        domain = {"edu": "education", "pop": "population", "econ": "economy"}.get(domain, domain)
        # The DHS Program publishes its mortality rates (per 1,000) as whole numbers, and the rest to one decimal.
        rows.append(dict(indicator_id=iid, domain=domain, name_en=name, unit=unit,
                         unit_type="rate" if "per 1,000" in unit else ("ratio" if "per woman" in unit else "percent"),
                         decimals=0 if "per 1,000" in unit else 1, higher_is=higher,
                         description=DHS_DESCRIPTIONS.get(iid, "DHS Program indicator.")))
    _register_extra(ctx, rows)
    m = Matcher(ctx.conn)
    data = json.loads(ctx.file("af2015dhs_api.json").read_text())
    for breakdown, items in data.items():
        for r in items:
            if not _dhs_keep(r, breakdown):
                continue
            iid = DHS_INDICATORS[r["IndicatorId"]][0]
            if breakdown == "national":
                if r.get("CharacteristicCategory") != "Total" and not r.get("IsTotal"):
                    continue
                eid = "AF"
            else:
                eid = m.province(r["CharacteristicLabel"])
                if not eid:
                    ctx.stats.setdefault("unmatched", []).append(r["CharacteristicLabel"])
                    continue
            label, start, end = _dhs_period(r)
            n = _dhs_cases(r)
            thin = eid == DHS_ZABUL or (n is not None and n < DHS_FEW_CASES)
            ctx.obs(iid, eid, r["Value"], value_low=_dhs_bound(r.get("CILow")), value_high=_dhs_bound(r.get("CIHigh")),
                    period_label=label, period_start=start, period_end=end, estimate_type="survey",
                    confidence="low" if thin else "medium", verification_status="verified",
                    boundary_basis="DHS 2015 survey regions (34 provinces)" if eid != "AF" else "National",
                    methodology=f"DHS indicator {r['IndicatorId']}: {r['Indicator']}",
                    source_url=f"https://www.statcompiler.com/en/?surveyIds={DHS_SURVEY}",
                    notes=_dhs_note(r, eid))
            ctx.stat(breakdown)


# ------------------------------------------------------------ UNHCR

UNHCR_API = "https://api.unhcr.org/population/v1/population/"


def _int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _unhcr_year_to(today: date | None = None) -> int:
    """The last year to ask for: the current one, so a new year's figures are fetched once UNHCR has them."""
    return (today or datetime.now(timezone.utc).date()).year


def fetch_unhcr(ctx: Ctx) -> list[Fetched]:
    year_to = _unhcr_year_to()
    national = get_json(UNHCR_API, params={"limit": 1000, "yearFrom": 1990, "yearTo": year_to, "coo": "AFG"})["items"]
    by_country = []
    page = 1
    while True:
        d = get_json(UNHCR_API, params={"limit": 1000, "yearFrom": 2015, "yearTo": year_to, "coo": "AFG",
                                        "coa_all": "true", "page": page})
        by_country += d["items"]
        if page >= int(d.get("maxPages") or 1):
            break
        page += 1
    return [snapshot_json({"national": national, "by_country": by_country}, raw_path("unhcr", "afg_origin.json"))]


# UNHCR gives end-year figures (31 December) in its Global Trends report, in mid-June of the next year, and mid-year
# figures (30 June) late in the same year. The file does not say which is which: until the end-year figures are out,
# the newest year holds the mid-year figures. So the newest year counts as mid-year when the file was fetched before
# this day (month, day) of the next year. Earlier years are end-year figures.
UNHCR_END_YEAR_OUT = (6, 1)
UNHCR_MID_LABEL = "{} (mid-year)"
_UNHCR_MID_RE = re.compile(r"(\d{4}) \(mid-year\)")
UNHCR_MID_NOTE = "UNHCR's mid-year figure. It is provisional and can change when UNHCR publishes the end-year figure."
UNHCR_OIP = ("Other people from Afghanistan in need of international protection, in all countries of asylum. UNHCR "
             "counts them apart from refugees and asylum-seekers.")
# The field of the UNHCR file behind each statistic.
UNHCR_FIELDS = {"disp.refugees_abroad": "refugees", "disp.asylum_seekers_abroad": "asylum_seekers",
                "disp.returnees": "returned_refugees", "disp.idps": "idps", "disp.oip_abroad": "oip"}


def _unhcr_mid_year(year: int, newest: int | None, fetched_on: date) -> bool:
    """True when this year's figures are UNHCR's mid-year figures (see UNHCR_END_YEAR_OUT)."""
    return year == newest and fetched_on < date(year + 1, *UNHCR_END_YEAR_OUT)


def _unhcr_period(year: int, mid: bool) -> tuple[str, date, date]:
    """End-year figures cover the calendar year. Mid-year figures end on 30 June: stocks are counted on that day,
    returns from January to June."""
    if mid:
        return UNHCR_MID_LABEL.format(year), date(year, 1, 1), date(year, 6, 30)
    return year_period(year)


def _join(*parts: str | None) -> str | None:
    return " ".join(p for p in parts if p) or None


def _unhcr_oip_note(oip: int | None) -> str | None:
    """Said on refugee figures of a year and place for which UNHCR also reports the separate 'oip' group."""
    if not oip:
        return None
    return (f"Not counted here: {oip:,} other people in need of international protection, a group UNHCR reports apart "
            f"from refugees.")


def unhcr_observations(data: dict, fetched_on: date) -> list[dict]:
    """The figures load_unhcr stores, as keyword arguments for Ctx.obs (without the parts common to all)."""
    # The newest year is the newest one with a figure: a year the file lists without any number has no figures yet.
    years = [int(r["year"]) for r in data["national"] + data["by_country"]
             if any(_int(r.get(f)) is not None for f in UNHCR_FIELDS.values())]
    newest = max(years) if years else None
    out: list[dict] = []

    def add(iid: str, value, year: int, notes: Callable[[int, bool], str | None], disagg: str = "total") -> None:
        """notes(year, mid) words the note for the period the figure turns out to have."""
        mid = _unhcr_mid_year(year, newest, fetched_on)
        pl, ps, pe = _unhcr_period(year, mid)
        out.append(dict(indicator_id=iid, entity_id="AF", value=value, disagg=disagg, period_label=pl,
                        period_start=ps, period_end=pe, notes=notes(year, mid),
                        methodology=f"UNHCR population statistics: '{UNHCR_FIELDS[iid]}', country of origin "
                                    f"Afghanistan."))

    for r in data["national"]:
        y, oip = int(r["year"]), _int(r.get("oip"))
        add("disp.refugees_abroad", _int(r["refugees"]), y, lambda y, mid: _join(
            f"Refugees of Afghan origin in all countries of asylum on 30 June {y}. {UNHCR_MID_NOTE}" if mid
            else "End-year stock of refugees of Afghan origin in all countries of asylum.", _unhcr_oip_note(oip)))
        add("disp.asylum_seekers_abroad", _int(r["asylum_seekers"]), y, lambda y, mid: (
            f"Asylum-seekers of Afghan origin in all countries of asylum on 30 June {y}. {UNHCR_MID_NOTE}"
            if mid else None))
        # Refugee returns are the statistic's total: UNHCR's count of refugees who came back to Afghanistan.
        add("disp.returnees", _int(r["returned_refugees"]), y, lambda y, mid: (
            f"Refugees returned from January to June {y}, half a year only. {UNHCR_MID_NOTE}" if mid
            else "Refugees returned during the year (UNHCR)."))
        add("disp.idps", _int(r["idps"]), y, lambda y, mid: (
            f"Conflict-related IDPs under UNHCR mandate on 30 June {y}. {UNHCR_MID_NOTE}" if mid
            else "Conflict-related IDPs under UNHCR mandate, end of year."))
        if oip is not None:
            # '-' before 2025: UNHCR did not report this group for Afghans. No value, not a zero.
            add("disp.oip_abroad", oip, y, lambda y, mid: _join(
                UNHCR_OIP, f"On 30 June {y}. {UNHCR_MID_NOTE}" if mid else "End of year."))
    seen = set()
    for r in data["by_country"]:
        iso = r.get("coa_iso")
        if not iso or iso in ("-", "AFG"):
            continue
        y = int(r["year"])
        if (iso, y) in seen:
            continue
        seen.add((iso, y))
        name, oip = r.get("coa_name"), _int(r.get("oip"))
        # A '-' is no figure, not a zero (Ctx.obs skips a missing value).
        add("disp.refugees_abroad", _int(r.get("refugees")), y,
            lambda y, mid: _unhcr_country_note(name, y, mid, _unhcr_oip_note(oip)), disagg=f"coa:{iso}")
        if oip is not None:
            add("disp.oip_abroad", oip, y, lambda y, mid: _unhcr_country_note(name, y, mid), disagg=f"coa:{iso}")
    return out


def _unhcr_country_note(name: str | None, year: int, mid: bool, extra: str | None = None) -> str | None:
    """The country of asylum's name (as UNHCR writes it), then what else the figure needs."""
    if mid:
        head = f"{name + ', on' if name else 'On'} 30 June {year}. {UNHCR_MID_NOTE}"
    else:
        head = f"{name}." if name and extra else name
    return _join(head, extra)


def unhcr_earlier_keys(o: dict) -> set[tuple]:
    """Keys under which the loader stored this figure before: the plain year, until mid-year figures got a label of
    their own, and the breakdown 'refugee_returns', until refugee returns became their statistic's total."""
    labels, disaggs = {o["period_label"]}, {o["disagg"]}
    m = _UNHCR_MID_RE.fullmatch(o["period_label"])
    if m:
        labels.add(m.group(1))
    if o["indicator_id"] == "disp.returnees" and o["disagg"] == "total":
        disaggs.add("refugee_returns")
    own = (o["indicator_id"], o["entity_id"], o["disagg"], o["period_label"])
    return {(o["indicator_id"], o["entity_id"], d, p) for d in disaggs for p in labels} - {own}


def _key(r: dict) -> tuple:
    return r["indicator_id"], r["entity_id"], r["disagg"], r["period_label"]


def unhcr_replaced_mid_year(current: list[dict], loaded: dict[tuple, dict]) -> list[dict]:
    """Current rows of a mid-year period ('2026 (mid-year)') whose year this load gives as an end-year figure (plain
    '2026'), and which this load no longer has. Once UNHCR's end-year figures are out, the file holds no mid-year
    figure for that year, so these rows would stay current, still called provisional. Each comes back with the
    end-year figure under the same statistic and breakdown, or None if the file has none."""
    plain = {k[3] for k in loaded if k[3].isdigit()}
    out = []
    for r in current:
        m = _UNHCR_MID_RE.fullmatch(r["period_label"])
        if m and m.group(1) in plain and _key(r) not in loaded:
            out.append(dict(r, now=loaded.get((r["indicator_id"], r["entity_id"], r["disagg"], m.group(1)))))
    return out


def _fetched_on(ctx: Ctx) -> date:
    """The day this version's file was fetched (kept as it was when a published version is loaded again)."""
    row = ctx.conn.execute("SELECT fetched_at FROM meta.dataset_version WHERE version_id=%s",
                           (ctx.version_id,)).fetchone()
    return row["fetched_at"].astimezone(timezone.utc).date() if row and row["fetched_at"] else date.today()


def _ask_about_moved(ctx: Ctx, earlier: Callable[[dict], set[tuple]], why: str) -> None:
    """Put the values this load now stores under a new key to the reviewer, once, as a missing-value question.

    _check_missing does not see them: the slice they sit in (old period label or breakdown) is not in the new load,
    and such a slice counts as a period the file no longer covers. Without a question they would stay current beside
    the same figure under its new key. Approving the question withdraws the old rows; nothing is withdrawn here."""
    loaded = {_key(o): o for o in ctx._obs}
    old = {k: o for o in ctx._obs for k in earlier(o) if k not in loaded}
    if not old:
        return
    rows = [dict(r, now=old[_key(r)]) for r in _current_rows(ctx) if _key(r) in old]
    _ask(ctx, rows, why, stat="obs_moved", what="now stored under a new period or breakdown")


def _ask_about_replaced_mid_year(ctx: Ctx) -> None:
    """Once UNHCR's end-year figures are loaded, put the mid-year rows of the same year to the reviewer, once
    (unhcr_replaced_mid_year). _check_missing does not see them either: their period is gone from the file."""
    loaded = {_key(o): o for o in ctx._obs}
    if not any(k[3].isdigit() for k in loaded):
        return
    rows = unhcr_replaced_mid_year(_current_rows(ctx), loaded)
    _ask(ctx, rows, "UNHCR's end-year figures for this year are now loaded under the plain year. These rows hold its "
                    "earlier mid-year figures (stocks on 30 June, returns from January to June only), which the file "
                    "no longer has. Their note still says they are provisional.",
         stat="obs_mid_year_replaced", what="replaced by UNHCR's end-year figure for the same year")


def _current_rows(ctx: Ctx) -> list[dict]:
    return ctx.conn.execute(
        "SELECT obs_id, indicator_id, entity_id, disagg, period_label, value::float8 AS value FROM stat.observation "
        "WHERE dataset_id=%s AND is_current ORDER BY indicator_id, period_label, entity_id, disagg",
        (ctx.dataset_id,)).fetchall()


def _ask(ctx: Ctx, rows: list[dict], why: str, stat: str, what: str) -> None:
    """One missing-value question about these current rows (each with 'now', the figure loaded in its place, or None),
    leaving out the rows a reviewer was asked about already. 'reason' in the payload is a short public reason for a
    withdrawal, in place of 'no longer in the source', which is not true of a value that moved."""
    if not rows:
        return
    # Asked already: the same rule as _check_missing in the framework.
    known = {i for r in ctx.conn.execute(
        "SELECT r.payload FROM meta.review_item r LEFT JOIN meta.dataset_version v USING (version_id) "
        "WHERE r.dataset_id=%s AND r.kind='missing_value' AND r.decided_by IS DISTINCT FROM 'pipeline' AND ("
        "r.status='acknowledged' OR (r.status='open' AND v.status IN ('published','superseded')) "
        "OR r.version_id=%s)", (ctx.dataset_id, ctx.version_id)).fetchall()
        for i in (r["payload"] or {}).get("obs_ids", [])}
    unasked = [r for r in rows if r["obs_id"] not in known]
    ctx.stats[stat] = len(rows)
    if not unasked:
        return
    n = len(unasked)
    ctx.finding("missing_value", "warning",
                f"{n} value{'s' if n != 1 else ''} of {ctx.dataset_id} published before "
                f"{'are' if n != 1 else 'is'} {what}",
                count=n, obs_ids=[r["obs_id"] for r in unasked], why=why, reason=what,
                sample=[dict(indicator_id=r["indicator_id"], entity_id=r["entity_id"], disagg=r["disagg"],
                             period=r["period_label"], value=r["value"],
                             now_disagg=now and now["disagg"], now_period=now and now["period_label"],
                             now_value=None if not now or now["value"] is None else float(now["value"]))
                        for r in unasked[:25] for now in [r["now"]]])


@connector("unhcr", fetch_unhcr)
def load_unhcr(ctx: Ctx) -> None:
    ensure_indicators(ctx.conn, [i for i in INDICATORS if i["domain"] == "displacement"])
    data = json.loads(ctx.file("afg_origin.json").read_text())
    common = dict(estimate_type="administrative", confidence="medium", verification_status="verified",
                  boundary_basis="National", source_url="https://www.unhcr.org/refugee-statistics/download")
    obs = unhcr_observations(data, _fetched_on(ctx))
    for o in obs:
        ctx.obs(**o, **common)
    ctx.stat("countries", len({o["disagg"] for o in obs if o["indicator_id"] == "disp.refugees_abroad"} - {"total"}))
    mid = sorted({o["period_label"] for o in obs if _UNHCR_MID_RE.fullmatch(o["period_label"])})
    if mid:
        ctx.stats["mid_year"] = mid
    _ask_about_moved(ctx, unhcr_earlier_keys,
                     "UNHCR's newest year holds mid-year figures and now has the label 'YEAR (mid-year)', not the "
                     "plain year. Refugee returns are now their statistic's total, not the breakdown "
                     "'refugee_returns'. The same figures are loaded under the new keys; these rows are the old "
                     "copies.")
    _ask_about_replaced_mid_year(ctx)


# ------------------------------------------------------------ USGS

USGS_API = "https://earthquake.usgs.gov/fdsnws/event/1/query"
# The box holds the whole country (COD-AB v04 reaches 29.38 to 38.49 N and 60.48 to 74.89 E), so a place with no
# epicentre in the file has none in the catalogue: its count is a true 0 (stats/derive.py quakes).
BBOX = dict(minlatitude=29.3, maxlatitude=38.6, minlongitude=60.4, maxlongitude=75.0)
# Most events one answer may hold. An answer of this size may be cut short, and the counts would then be too low.
USGS_LIMIT = 20000
# USGS place names of older events have '?' where a letter with an accent was lost ('14 km NW of Ashk?sham').
_USGS_NEAR = re.compile(r"(\d+(?:\.\d+)?\s*km\s+[NSEW]{1,3}\s+of\s+)(.+)")


def _usgs_name(place: str) -> tuple[str, str]:
    """'14 km NW of Ashkāsham, Afghanistan' -> ('14 km NW of ', 'Ashkāsham, Afghanistan')."""
    m = _USGS_NEAR.fullmatch(place)
    return (m.group(1), m.group(2)) if m else ("", place)


def usgs_titles(places: list[str | None]) -> dict[str, str]:
    """Titles for place strings with '?' in place of a lost letter, spelled as USGS spells the same name elsewhere in
    the file ('Ashk?sham' -> 'Ashkāsham'). A name is respelled only when exactly one spelling in the file fits it,
    letter for letter, with a non-ASCII letter at each '?'. Returns {place as given: title}; other places keep their
    own text."""
    spelled = {name for p in places if p and "?" not in p for name in [_usgs_name(p)[1]] if not name.isascii()}
    out = {}
    for place in sorted({p for p in places if p and "?" in p}):
        head, name = _usgs_name(place)
        fit = re.compile("".join(r"[^\x00-\x7f]" if c == "?" else re.escape(c) for c in name))
        found = [s for s in spelled if fit.fullmatch(s)]
        if len(found) == 1:
            out[place] = head + found[0]
    return out


def _usgs_status(e: dict) -> str:
    """USGS marks a checked event 'reviewed' (one event in the file has 'REVIEWED')."""
    return "verified" if str(e.get("status") or "").strip().lower() == "reviewed" else "provisional"


def fetch_usgs(ctx: Ctx) -> list[Fetched]:
    hist = get_json(USGS_API, params={"format": "geojson", "starttime": "1990-01-01", "minmagnitude": 4,
                                      "orderby": "time", "limit": USGS_LIMIT, **BBOX})
    since = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%d")
    recent = get_json(USGS_API, params={"format": "geojson", "starttime": since, "minmagnitude": 2.5,
                                        "orderby": "time", **BBOX})
    feats = {f["id"]: f for f in hist["features"] + recent["features"]}
    slim = [dict(id=k, mag=f["properties"]["mag"], time=f["properties"]["time"], place=f["properties"]["place"],
                 url=f["properties"]["url"], status=f["properties"]["status"], felt=f["properties"].get("felt"),
                 alert=f["properties"].get("alert"), tsunami=f["properties"].get("tsunami"),
                 magType=f["properties"].get("magType"), coords=f["geometry"]["coordinates"])
            for k, f in sorted(feats.items())]
    return [snapshot_json(slim, raw_path("usgs", "quakes.json"))]


@connector("usgs", fetch_usgs)
def load_usgs(ctx: Ctx) -> None:
    rows = json.loads(ctx.file("quakes.json").read_text())
    m4 = sum(1 for e in rows if e.get("mag") is not None and e["mag"] >= 4)
    if m4 >= USGS_LIMIT:
        ctx.finding("anomaly", "critical", f"usgs.quakes: {m4:,} events of M4+, the most one answer holds: the list "
                    "may be cut short, so counts by place could be too low", events=m4, limit=USGS_LIMIT)
    titles = usgs_titles([e["place"] for e in rows])
    with ctx.conn.cursor() as cur:
        for e in rows:
            lon, lat, depth = (e["coords"] + [None, None, None])[:3]
            attrs = {k: e[k] for k in ("status", "felt", "alert", "tsunami", "magType")}
            title = titles.get(e["place"], e["place"])
            if title != e["place"]:
                attrs["usgs_place"] = e["place"]  # the place as USGS wrote it, kept beside the respelled title
            # A revised event replaces every field USGS gives, its time and page included.
            cur.execute(
                """INSERT INTO geo.event (event_id, kind, occurred_at, magnitude, depth_km, title, attrs, geom,
                     dataset_id, version_id, source_url, verification_status)
                   VALUES (%s,'earthquake',to_timestamp(%s/1000.0),%s,%s,%s,%s,ST_SetSRID(ST_MakePoint(%s,%s),4326),
                     %s,%s,%s,%s)
                   ON CONFLICT (event_id) DO UPDATE SET occurred_at=EXCLUDED.occurred_at,
                     magnitude=EXCLUDED.magnitude, depth_km=EXCLUDED.depth_km, title=EXCLUDED.title,
                     attrs=EXCLUDED.attrs, geom=EXCLUDED.geom, version_id=EXCLUDED.version_id,
                     source_url=EXCLUDED.source_url, verification_status=EXCLUDED.verification_status""",
                (f"usgs:{e['id']}", e["time"], e["mag"], depth, title, json.dumps(attrs), lon, lat,
                 ctx.dataset_id, ctx.version_id, e["url"], _usgs_status(e)))
    ctx.stats["events"] = len(rows)
    ctx.stats["below_m4"] = sum(1 for e in rows if e.get("mag") is not None and e["mag"] < 4)
    ctx.stats["titles_respelled"] = sum(1 for e in rows if e["place"] in titles)
    ctx.stats["titles_with_question_mark"] = sum(1 for e in rows
                                                 if e["place"] and "?" in titles.get(e["place"], e["place"]))
    ctx.stats["in_afghanistan"] = assign_admin(ctx.conn, "geo.event", ctx.version_id)
